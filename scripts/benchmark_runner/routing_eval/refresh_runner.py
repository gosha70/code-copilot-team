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

import datetime
import hashlib
import json
import time
import os
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from session_analytics.home import cct_home_path

from .evidence_set import _profile_declarations, publish_evidence_set
from .routing_quality import _rc_records
from .supervisor_runner import USE_REAL_BACKEND, LiveHarness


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
    tier2_builders = tuple(
        pid for pid in sorted(tier2)
        if "bounded-build" in (declarations[pid].get("roles") or ())
    )
    preferred_decl = declarations[preferred]
    preferred_provider = preferred_decl.get("provider")
    preferred_model = preferred_decl.get("model")
    independent_builders: list[str] = []
    non_independent_builders: list[str] = []
    for pid in tier2_builders:
        decl = declarations[pid]
        provider = decl.get("provider")
        model = decl.get("model")
        if (
            provider and model and preferred_provider and preferred_model
            and provider != preferred_provider and model != preferred_model
        ):
            independent_builders.append(pid)
        else:
            non_independent_builders.append(pid)
    profiles = {
        pid: {
            "backend": d.get("backend"),
            "provider": d.get("provider"),
            "model": d.get("model"),
            "capability_tier": d.get("capability_tier"),
            "roles": tuple(d.get("roles") or ()),
        }
        for pid, d in sorted(declarations.items())
    }
    return {
        "preferred_profile": preferred,
        "preferred_roles": tuple(preferred_decl.get("roles") or ()),
        "preferred_provider": preferred_provider,
        "preferred_model": preferred_model,
        "tier2_profiles": tier2,
        "tier2_builders": tier2_builders,
        "independent_builders": tuple(independent_builders),
        "non_independent_builders": tuple(non_independent_builders),
        "reconciler_id": preferred,
        "profiles": profiles,
    }


def arc_feasibility_errors(
    scenario: Any, params: Mapping[str, Any]
) -> list[str]:
    """Preflight the ordered arc (scenario.py::verify_arc) against the
    preset and the registry BEFORE a live refresh spends anything.

    A live evaluation publishes only a complete arc; a preset or registry
    that can never satisfy it would spend the whole router arm and
    publish nothing on every cadence. Refuse up front with the reason."""
    tasks = list(scenario.task_filter or [])
    delegates = set(scenario.delegate_tasks or ())
    tier1_only = set(scenario.tier1_only_tasks or ())
    errors: list[str] = []

    if not tier1_only:
        errors.append(
            "the preset declares no tier1_only_tasks — the arc's "
            "tier1-only refusal leg has no negative control"
        )

    quota_events = [
        e for e in scenario.event_stream
        if e.outcome == "quota_exhausted"
        and 0 <= e.at_task_index < len(tasks)
        and tasks[e.at_task_index] not in delegates
    ]
    quota_indices = sorted({e.at_task_index for e in quota_events})
    if quota_events:
        now = time.time()
        for event in quota_events:
            reset = event.reset_at
            past = False
            if isinstance(reset, str) and reset:
                try:
                    dt = datetime.datetime.strptime(
                        reset, "%Y-%m-%dT%H:%M:%SZ"
                    ).replace(tzinfo=datetime.timezone.utc)
                    past = dt.timestamp() <= now
                except ValueError:
                    past = False
            if not past:
                errors.append(
                    "the quota_exhausted event's reset_at must be a past "
                    "ISO-8601 instant (YYYY-MM-DDTHH:MM:SSZ) — the recovery "
                    "probe has to be due at the delegate boundary for the "
                    "arc's recovery selection to happen inside the run"
                )
                break
    if not quota_indices:
        errors.append(
            "the preset declares no quota_exhausted event on an ordinary "
            "task — a live evaluation needs the deterministic failover "
            "trigger (#109 section 12)"
        )
    else:
        first_fail = quota_indices[0]
        if first_fail == 0:
            errors.append(
                "the preset's quota_exhausted event is on the first task "
                "(index 0) — the failover would share the initial preferred "
                "selection's record, so the ordered arc cannot be proven; "
                "declare it on a later ordinary task"
            )
        if not any(i < first_fail and t not in delegates
                   for i, t in enumerate(tasks)):
            errors.append(
                "the preset has no ordinary task before the quota_exhausted "
                "task — the initial preferred leg cannot precede the failover"
            )

    delegate_indices = [i for i, t in enumerate(tasks) if t in delegates]
    if not delegate_indices:
        errors.append(
            "the preset declares no delegate_tasks — the Tier-2 provisional "
            "and reconciliation legs cannot be proven"
        )
    else:
        if quota_indices:
            first_fail = quota_indices[0]
            if any(j < first_fail for j in delegate_indices):
                errors.append(
                    "the preset has a delegate task before the "
                    "quota_exhausted task — the provisional leg must follow "
                    "the failover"
                )
            later = [j for j in delegate_indices if j > first_fail]
            if not later:
                errors.append(
                    "the preset's delegate task does not follow the "
                    "quota_exhausted task — the provisional leg must come "
                    "after the failover"
                )
            else:
                next_delegate = min(later)
                # Inside the quota task the preferred profile is rejected as
                # already attempted, which the arc does not accept as the
                # failover witness; the next ordinary task's fresh selection
                # must see it in its unavailable state first.
                if not any(
                    first_fail < i < next_delegate and tasks[i] not in delegates
                    for i in range(len(tasks))
                ):
                    errors.append(
                        "the preset has no ordinary task between the "
                        "quota_exhausted task and the next delegate task — "
                        "the failover witness needs a later ordinary "
                        "decision rejecting the preferred profile in its "
                        "unavailable state"
                    )
        last_delegate = max(delegate_indices)
        if not any(i > last_delegate and t not in delegates
                   for i, t in enumerate(tasks)):
            errors.append(
                "the preset has no ordinary task after its delegate task — "
                "the recovery selection leg needs an ordinary record after "
                "the provisional work"
            )

    preferred_roles = set(params.get("preferred_roles") or ())
    preferred_decl = (params.get("profiles") or {}).get(
        params.get("preferred_profile")
    ) or {}
    if preferred_decl.get("capability_tier") != "tier1":
        errors.append(
            "the registry preferred profile is not tier1 — ordinary tasks "
            "admit only tier1 profiles, so no initial preferred record can "
            "be produced"
        )
    if "build" not in preferred_roles:
        errors.append(
            "the registry preferred profile lacks role 'build' — ordinary "
            "tasks cannot select it"
        )
    other_tier1_builders = [
        pid for pid, decl in (params.get("profiles") or {}).items()
        if pid != params.get("preferred_profile")
        and decl.get("capability_tier") == "tier1"
        and "build" in (decl.get("roles") or ())
    ]
    if not other_tier1_builders:
        errors.append(
            "the registry declares no second tier1 profile with role 'build' "
            "— the failover leg has no profile to select"
        )
    if delegates:
        if "reconcile" not in preferred_roles:
            errors.append(
                "the registry preferred profile lacks role 'reconcile' — it "
                "is the arc's Tier-1 reconciler"
            )
        if not params.get("tier2_builders"):
            errors.append(
                "the registry declares no tier2 profile with role "
                "'bounded-build' — the delegated task cannot run"
            )
        elif not params.get("independent_builders"):
            errors.append(
                "no tier2 bounded-build profile is independent of the "
                "preferred profile — reconciliation needs both provider and "
                "model to differ and be declared"
            )
        if params.get("non_independent_builders"):
            errors.append(
                "tier2 bounded-build profile(s) "
                f"{sorted(params['non_independent_builders'])} cannot be "
                "reconciled independently by the preferred profile (provider "
                "and model must both differ and be declared)"
            )
    if tier1_only and not params.get("tier2_profiles"):
        errors.append(
            "the registry declares no tier2 profile — the tier1-only "
            "refusal leg needs a rejected Tier-2 candidate"
        )
    return errors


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
    every role. Ordinary/sweep commands are wrapped in ``LiveHarness`` so
    the supervisor composes the preset's declared failure events (replayed
    deterministically) with real backend attempts past the stream; the
    delegate/reconcile legs use the same harness in stdin mode, so backend
    stderr never reaches the supervisor's priced transcript there either."""
    stdin_live = live_harness_command(repo_root, stdin=True)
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
        ordinary_harness_cmd=(
            LiveHarness(ordinary_harness_cmd)
            if ordinary_harness_cmd is not None else None
        ),
        delegate_harness_cmd=LiveHarness(stdin_live),
        reconcile_harness_cmd=LiveHarness(stdin_live),
        sweep_harness_cmd=(
            LiveHarness(sweep_harness_cmd)
            if sweep_harness_cmd is not None else None
        ),
        sweep_delegate_harness_cmd=LiveHarness(stdin_live),
        sweep_reconcile_harness_cmd=LiveHarness(stdin_live),
        budget=budget,
        sleep_cmd=sleep_cmd,
    )


__all__ = [
    "USE_REAL_BACKEND",
    "arc_feasibility_errors",
    "derive_evaluation_params",
    "derive_task_set_revision",
    "harness_identity",
    "live_harness_command",
    "prepare_baseline_worktree",
    "publish_routing_set",
    "toolchain_digest_of",
]
