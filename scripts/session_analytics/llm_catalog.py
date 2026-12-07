# session_analytics.llm_catalog — the LLM catalog for Studio's LLMs tab
# (#400 FR-26, D14; slice S9, #567).
#
# Everything comes from the `cct` command line, which is authoritative: the
# targets and their states from `cct llm list --json`, their compatibility
# records from `cct llm compatibility --json`, a launch's plan from `cct
# harness explain --json`, and the fields Studio may change, with the
# catalog's hash, from `cct llm edit --json`. An edit goes through `cct llm
# edit`, which changes only those fields, in place, checks the result with
# the validator and replaces the catalog atomically (the owner's rulings of
# 2026-12-03). Studio never starts a harness: no `cct llm test` and no
# launcher runs from here, and the commands below run a harness only as
# `<harness> --version`. A credential appears as its variable's name, and an
# endpoint as its origin; the home directory is shown as `~`.

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Optional

_REPO_ROOT = Path(__file__).resolve().parents[2]
_CCT = _REPO_ROOT / "scripts" / "cct"
#: Each command reads the catalog and asks each harness for its version.
_TIMEOUT = 60
_OUTPUT_CAP = 4000

HARNESSES = ("claude-code", "codex", "pi", "kiro")
_TARGET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*(@[A-Za-z0-9][A-Za-z0-9_-]*)?$")
_PATH_RE = re.compile(r"^(providers|llms|bindings)\.[A-Za-z0-9][A-Za-z0-9_-]*\.[a-z_]+$")
_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_VALUE_MAX = 200
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


class CctError(Exception):
    """A `cct` command that could not run, or printed no JSON."""


def _home_shown(value: Any) -> Any:
    """Every string, with the home directory shown as `~`."""
    home = str(Path.home())
    if not home or home == "/":
        return value
    if isinstance(value, str):
        return value.replace(home, "~")
    if isinstance(value, list):
        return [_home_shown(v) for v in value]
    if isinstance(value, dict):
        return {k: _home_shown(v) for k, v in value.items()}
    return value


def _run(args: list[str], cwd: Optional[str] = None) -> tuple[int, dict[str, Any]]:
    """`cct <args> --json`: its exit code and its JSON document."""
    try:
        proc = subprocess.run(
            ["bash", str(_CCT), *args, "--json"],
            capture_output=True,
            text=True,
            timeout=_TIMEOUT,
            cwd=cwd,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise CctError(f"`cct {' '.join(args[:2])}` could not run: {exc}") from None
    try:
        doc = json.loads(proc.stdout)
    except ValueError:
        said = (proc.stderr or proc.stdout).strip()[:_OUTPUT_CAP]
        raise CctError(f"`cct {' '.join(args[:2])}` printed no JSON (exit {proc.returncode}): {_home_shown(said)}") from None
    if not isinstance(doc, dict):
        raise CctError(f"`cct {' '.join(args[:2])}` printed JSON that is not an object")
    return proc.returncode, _home_shown(doc)


def catalog_view() -> dict[str, Any]:
    """The catalog, its targets and their states, and the fields Studio
    may change, or why there is nothing to show."""
    view: dict[str, Any] = {
        "catalog": None,
        "exists": False,
        "error": None,
        "sha256": None,
        "valid": False,
        "fields": [],
        "targets": [],
        "compatibility": [],
        "rule_version": None,
    }
    # The three read the same file; each takes seconds (a harness version
    # query per harness), so they run side by side.
    with ThreadPoolExecutor(max_workers=3) as pool:
        runs = [pool.submit(_run, ["llm", c]) for c in ("edit", "list", "compatibility")]
        (_, edit), (_, listed), (_, compat) = (r.result() for r in runs)
    view["catalog"] = edit.get("catalog")
    if edit.get("error"):
        view["error"] = edit["error"]
        view["exists"] = edit["error"] != "no LLM catalog"
        return view
    view.update(
        exists=True,
        sha256=edit.get("sha256"),
        valid=bool(edit.get("valid")),
        fields=edit.get("fields") or [],
    )
    if listed.get("error"):
        view["error"] = listed["error"]
        return view
    view["targets"] = listed.get("targets") or []
    if not compat.get("error"):
        view["compatibility"] = compat.get("targets") or []
        view["rule_version"] = compat.get("rule_version")
    return view


def explain(harness: str, target: str) -> dict[str, Any]:
    """`cct harness explain <harness> --llm <target>`, outside any project:
    from a private empty directory, so no project's allow-list applies."""
    if harness not in HARNESSES:
        raise ValueError(f"unknown harness {harness!r} (one of: {', '.join(HARNESSES)})")
    if not _TARGET_RE.match(target):
        raise ValueError("a target is <llm> or <llm>@<binding>: letters, digits, '_' and '-'")
    with tempfile.TemporaryDirectory(prefix="cct-studio-explain.") as project:
        _, doc = _run(["harness", "explain", harness, "--llm", target, "--project", project], cwd=project)
    return doc


def edit(sha256: str, edits: list[dict[str, Any]]) -> tuple[int, dict[str, Any]]:
    """`cct llm edit --expect <sha256> <path>=<value>...`: its exit code (0
    written, 1 the edited catalog would have violations, 2 a request that
    cannot be applied, 3 refused: the catalog changed since it was read) and
    its JSON document. A value of None or "" removes an optional field."""
    if not isinstance(sha256, str) or not _SHA_RE.match(sha256):
        raise ValueError("sha256 is the catalog's hash, 64 hex digits, as the catalog view gave it")
    if not isinstance(edits, list) or not edits:
        raise ValueError("an edit needs at least one field")
    args = ["llm", "edit", "--expect", sha256]
    for item in edits:
        path = item.get("path") if isinstance(item, dict) else None
        value = item.get("value") if isinstance(item, dict) else None
        if not isinstance(path, str) or not _PATH_RE.match(path):
            raise ValueError("a field is <table>.<id>.<key>, as the catalog view lists it")
        if value is None:
            value = ""
        if not isinstance(value, str) or len(value) > _VALUE_MAX or _CONTROL_RE.search(value):
            raise ValueError(f"{path}: a value is one line of at most {_VALUE_MAX} characters")
        args.append(f"{path}={value}")
    return _run(args)
