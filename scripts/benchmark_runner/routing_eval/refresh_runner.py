"""Production glue for a routing-evaluation refresh (#574).

Derives the parameters ``publish_evidence_set`` needs from the operator's
registry and the benchmark adapter — preferred profile, tier-2 profiles,
task-set revision, toolchain digest — prepares a fresh throwaway baseline
worktree, and calls the existing entrypoint. Nothing here changes the
evidence-set contract; the manifest fingerprint it produces carries the
provider/model identity (``execution_identity``) and the harness identity
(``toolchain_digest``).
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from session_analytics.home import cct_home_path

from .evidence_set import _profile_declarations, publish_evidence_set
from .routing_quality import _rc_records
from .supervisor_runner import USE_REAL_BACKEND


def _canonical_sha256(doc: Any) -> str:
    text = json.dumps(doc, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def derive_evaluation_params(registry_path: Path) -> Mapping[str, Any]:
    """Derive the scenario parameters from the VALIDATED registry, never a
    caller-fabricated value: the preferred profile is the policy's
    ``preferred_profile``; tier-2 profiles are those declaring
    ``capability_tier = tier2``; the preferred profile reconciles."""
    records = _rc_records(Path(registry_path))
    preferred: Optional[str] = None
    for ctx, key, _typ, value in records:
        if ctx == "policy" and key == "preferred_profile":
            preferred = value
            break
    declarations = _profile_declarations(Path(registry_path), records)
    if not preferred:
        raise ValueError(
            "the routing registry declares no [policy] preferred_profile"
        )
    if preferred not in declarations:
        raise ValueError(
            f"[policy] preferred_profile {preferred!r} is not a declared profile"
        )
    tier2 = frozenset(
        pid for pid, d in declarations.items()
        if d.get("capability_tier") == "tier2"
    )
    profiles = {
        pid: {
            "backend": d.get("backend"),
            "provider": d.get("provider"),
            "model": d.get("model"),
            "capability_tier": d.get("capability_tier"),
        }
        for pid, d in sorted(declarations.items())
    }
    return {
        "preferred_profile": preferred,
        "tier2_profiles": tier2,
        "reconciler_id": preferred,
        "profiles": profiles,
    }


def _adapter_revision(adapter: Any) -> Optional[str]:
    """The adapter's pinned dataset revision, when it publishes one as a
    ``REVISION`` file beside its package (aider-polyglot and the dogfood
    adapter do). Absent means the task ids alone define the revision."""
    module = sys.modules.get(type(adapter).__module__)
    module_file = getattr(module, "__file__", None)
    if not module_file:
        return None
    revision_file = Path(module_file).resolve().parent / "REVISION"
    try:
        text = revision_file.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return text or None


def derive_task_set_revision(
    benchmark_id: str, tasks: Sequence[str], adapter: Any
) -> str:
    """Deterministic revision identity of the evaluated task set: the
    benchmark id, the sorted task ids, and the adapter's pinned revision
    when it has one."""
    return _canonical_sha256({
        "benchmark": benchmark_id,
        "revision": _adapter_revision(adapter),
        "tasks": sorted(str(t) for t in tasks),
    })


def _read_checkout_version(repo_root: Path) -> tuple[Optional[str], Optional[str]]:
    version: Optional[str] = None
    try:
        data = json.loads((repo_root / "package.json").read_text(encoding="utf-8"))
        value = data.get("version")
        if isinstance(value, str) and value:
            version = value
    except (OSError, ValueError, AttributeError):
        pass
    sha: Optional[str] = None
    try:
        proc = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=5,
        )
        if proc.returncode == 0:
            candidate = proc.stdout.strip()
            if candidate:
                sha = candidate
    except (OSError, subprocess.TimeoutExpired):
        pass
    return version, sha


def harness_identity(repo_root: Path) -> dict[str, Optional[str]]:
    """The harness identity: the installed harness stamp
    (``harness.json`` in the CCT home), falling back per field to the
    checkout's ``package.json`` version and git commit. Never fabricated."""
    version: Optional[str] = None
    sha: Optional[str] = None
    stamp = cct_home_path("harness.json")
    if stamp.is_file():
        try:
            data = json.loads(stamp.read_text(encoding="utf-8"))
            if isinstance(data, Mapping):
                if isinstance(data.get("cct_version"), str) and data["cct_version"]:
                    version = data["cct_version"]
                if isinstance(data.get("cct_sha"), str) and data["cct_sha"]:
                    sha = data["cct_sha"]
        except (OSError, ValueError):
            pass
    if version is None or sha is None:
        co_version, co_sha = _read_checkout_version(Path(repo_root))
        version = version or co_version
        sha = sha or co_sha
    return {"harness_version": version, "harness_sha": sha}


def toolchain_digest_of(
    identity: Mapping[str, Optional[str]],
    python_version: Optional[str] = None,
) -> str:
    """The evidence-set ``toolchain_digest``: binds the harness identity
    (version + commit) and the Python runtime."""
    return _canonical_sha256({
        "harness_version": identity.get("harness_version"),
        "harness_sha": identity.get("harness_sha"),
        "python": python_version or platform.python_version(),
    })


def prepare_baseline_worktree(path: Path) -> Path:
    """A fresh git worktree the trial runner can clone. The benchmark task
    worktrees are generated per task from the adapter; this is the clean
    baseline every trial clones from."""
    path = Path(path)
    path.mkdir(parents=True, exist_ok=True)
    (path / "README.md").write_text("cct routing-eval baseline\n", encoding="utf-8")
    for cmd in (
        ["git", "init", "-q", str(path)],
        ["git", "-C", str(path), "config", "user.email", "refresh@cct"],
        ["git", "-C", str(path), "config", "user.name", "cct-refresh"],
        ["git", "-C", str(path), "add", "-A"],
        ["git", "-C", str(path), "commit", "-qm", "baseline"],
    ):
        proc = subprocess.run(cmd, capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(
                f"could not prepare the baseline worktree: "
                f"{proc.stderr[-200:]!r}"
            )
    return path


def live_harness_command(repo_root: Path, *, stdin: bool = False) -> str:
    """The real-backend child command for the supervisor. ``stdin=True``
    for the roles whose prompt the supervisor supplies on stdin
    (delegate/reconcile); otherwise the harness reads the worktree's
    ``specs/*/benchmark-prompt.md``."""
    import shlex

    repo_root = Path(repo_root)
    py = sys.executable or "python3"
    argv = [py, "-m", "benchmark_runner.routing_eval.live_harness"]
    if stdin:
        argv.append("--stdin")
    pythonpath = os.pathsep.join([str(repo_root / "scripts"), str(repo_root)])
    return shlex.join(["env", f"PYTHONPATH={pythonpath}", *argv])


def publish_routing_set(
    *,
    scenario: Any,
    registry_path: Path,
    output_root: Path,
    repo_root: Path,
    benchmark_id: str,
    preferred_profile: str,
    tier2_profiles: frozenset,
    reconciler_id: str,
    task_set_revision: str,
    toolchain_digest: str,
    workdir: Path,
    baseline_worktree: Path,
    ordinary_harness_cmd: Optional[str] = None,
    sweep_harness_cmd: Optional[str] = None,
    budget: Any = None,
    sleep_cmd: str = "sleep",
):
    """Call the existing production entrypoint with the live harness for
    the ordinary/sweep roles. Delegate/reconcile pass no override: the
    supervisor's own real packet branch executes the backend."""
    return publish_evidence_set(
        scenario, registry_path, output_root,
        repo_root=repo_root,
        baseline_worktree=baseline_worktree,
        benchmark_id=benchmark_id,
        preferred_profile=preferred_profile,
        tier2_profiles=tier2_profiles,
        task_set_revision=task_set_revision,
        toolchain_digest=toolchain_digest,
        workdir=workdir,
        reconciler_id=reconciler_id,
        ordinary_harness_cmd=ordinary_harness_cmd,
        delegate_harness_cmd=None,
        reconcile_harness_cmd=None,
        sweep_harness_cmd=sweep_harness_cmd,
        sweep_delegate_harness_cmd=None,
        sweep_reconcile_harness_cmd=None,
        budget=budget,
        sleep_cmd=sleep_cmd,
    )


__all__ = [
    "USE_REAL_BACKEND",
    "derive_evaluation_params",
    "derive_task_set_revision",
    "harness_identity",
    "live_harness_command",
    "prepare_baseline_worktree",
    "publish_routing_set",
    "toolchain_digest_of",
]
