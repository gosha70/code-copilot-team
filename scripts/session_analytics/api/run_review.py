# session_analytics.api.run_review — the review record of one auto-build run (#532).
#
# One read-only record per run, derived on each request from the run's
# ledger directory, the feature's specs/<feature-id>/ directory and git,
# and stored nowhere. It answers three questions: where the run stands
# (every gate in one of seven states, FR-3), what changed since a person
# last looked (FR-6 to FR-8), and what the run is waiting for (FR-9). It
# shows what the driver recorded; it decides and enforces nothing.
#
# The Session Analytics store adds nothing here (FR-1): the run is found
# by scanning the ledgers, without the verdict or session joins.

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from .. import constants as C
from ..config import AutoBuildConfig, load_map
from . import auto_build as AB

_FEATURE_ID_RE = re.compile(C.FEATURE_ID_PATTERN)
_COMMIT_RE = re.compile(C.GIT_COMMIT_ID_PATTERN)
_NAME_RE = re.compile(C.EVIDENCE_NAME_PATTERN)
_EVENT_PHASE_RE = re.compile(C.LEDGER_EVENT_PHASE_PATTERN)
_EVENT_RC_RE = re.compile(C.LEDGER_EVENT_RC_PATTERN)
_PHASE_DIR_RE = re.compile(rf"{re.escape(C.LEDGER_PHASE_DIR_PREFIX)}({C.PHASE_KEY_PATTERN})")


# ── finding the run ────────────────────────────────────────────────────

@dataclass
class _Run:
    run: dict[str, Any]
    project: Path
    ledger: Path
    spec_dir: Optional[Path]
    spec_reason: Optional[str]
    state: dict[str, Any]
    events: list[dict[str, Any]]
    phases: dict[str, Any]
    unread_keys: int


def _find(cfg: AutoBuildConfig, key: str, now: datetime) -> Optional[_Run]:
    """The run whose attempt id is `key`, read from its ledger alone. The
    project is the parent of the ledger root: the driver writes
    <project>/.cct/auto-build/<feature-id>/."""
    root = AB.resolve_root(cfg)
    scan = AB.scan_runs(root, now=now, active_window_seconds=cfg.active_window_seconds)
    run = next((r for r in scan.runs if r["key"] == key), None)
    if run is None:
        return None
    ledger = root / run["ledger"]
    state = _json_inside(ledger, C.LEDGER_STATE_FILE)
    if not isinstance(state, dict):
        return None
    project = root.parent
    feature_id = run.get("feature_id")
    spec_dir: Optional[Path] = None
    spec_reason: Optional[str] = None
    if isinstance(feature_id, str) and _FEATURE_ID_RE.fullmatch(feature_id):
        spec_dir = project / C.SPECS_DIR / feature_id
    else:
        spec_reason = f"the feature id {feature_id!r} is not a directory name; the spec directory is not read"
    # FR-9: a phase key reaches a path only when it is ASCII digits; the
    # others are left out once, here, and counted for a notice.
    raw = state.get("phases") if isinstance(state.get("phases"), dict) else {}
    phases = {k: v for k, v in raw.items() if AB.phase_key_readable(k)}
    return _Run(run=run, project=project, ledger=ledger, spec_dir=spec_dir, spec_reason=spec_reason,
                state=state, events=_events_inside(ledger, C.LEDGER_EVENTS_FILE),
                phases=phases, unread_keys=len(raw) - len(phases))


# ── the one way to open a file below the ledger or the spec directory (FR-6)

def _open_inside(base: Path, rel: str) -> Optional[tuple[int, os.stat_result]]:
    """An open descriptor and its fstat for the regular file `rel` below
    `base`, or None. The base is opened at its real path (it may sit under
    a symlink its owner made); every component below it is opened in turn
    from its parent's descriptor with O_NOFOLLOW, so a symlink at any
    component — also one pointing inside the base — is refused, and no
    path is resolved twice. The file is accepted only when it is a regular
    file with exactly one link. Anything else gives None, also on a
    platform without dir_fd or O_NOFOLLOW (fail closed)."""
    parts = rel.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return None
    nofollow = getattr(os, "O_NOFOLLOW", None)
    directory = getattr(os, "O_DIRECTORY", None)
    if nofollow is None or directory is None or os.open not in os.supports_dir_fd:
        return None
    try:
        fd = os.open(os.path.realpath(base), os.O_RDONLY | directory)
    except OSError:
        return None
    try:
        for part in parts[:-1]:
            child = os.open(part, os.O_RDONLY | directory | nofollow, dir_fd=fd)
            fd, parent = child, fd
            os.close(parent)
        last = os.open(parts[-1], os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | nofollow, dir_fd=fd)
    except OSError:
        os.close(fd)
        return None
    try:
        os.close(fd)
        info = os.fstat(last)
    except OSError:
        os.close(last)
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        os.close(last)
        return None
    return last, info


def _exists_inside(base: Optional[Path], rel: str) -> bool:
    opened = _open_inside(base, rel) if base is not None else None
    if opened is None:
        return False
    os.close(opened[0])
    return True


def _text_file_inside(base: Path, rel: str):
    """The file opened through _open_inside as a text file object, or None."""
    opened = _open_inside(base, rel)
    if opened is None:
        return None
    try:
        return os.fdopen(opened[0], encoding="utf-8")
    except OSError:
        os.close(opened[0])
        return None


def _json_inside(base: Path, rel: str) -> Optional[Any]:
    """The parsed JSON of a file opened through _open_inside; None for a
    refused, missing or unreadable file, as the Runs list reads one."""
    fh = _text_file_inside(base, rel)
    if fh is None:
        return None
    try:
        with fh:
            return json.load(fh)
    except (OSError, ValueError, RecursionError):  # the last: nested too deep
        return None


def _events_inside(base: Path, rel: str) -> list[dict[str, Any]]:
    """events.jsonl through _open_inside, parsed as the Runs list parses it."""
    fh = _text_file_inside(base, rel)
    if fh is None:
        return []
    with fh:
        return AB.parse_events(fh)


# ── evidence (FR-10) ───────────────────────────────────────────────────

def _evidence_id(area: str, rel: str) -> str:
    return C.EVIDENCE_ID_SEPARATOR.join([area, *rel.split("/")])


def _real(path: Path) -> Optional[str]:
    try:
        return os.path.realpath(path)
    except OSError:
        return None


def _listed(rel: str) -> bool:
    return all(_NAME_RE.fullmatch(part) for part in rel.split("/"))


def evidence_entries(project: Path, ledger: Path, spec_dir: Optional[Path]) -> list[dict[str, Any]]:
    """The closed list of a run's evidence files, from the patterns in
    config_data/run-evidence.json. A named file is listed whether or not
    it exists; a glob lists what it matches. A file whose path has a
    character outside [A-Za-z0-9._-] is not listed. `exists` is the answer
    of _open_inside for the file's path below its area (the ledger or the
    spec directory) — the only files the evidence route will read."""
    return [entry for entry, _, _ in _evidence_files(project, ledger, spec_dir)]


def _evidence_files(project: Path, ledger: Path,
                    spec_dir: Optional[Path]) -> list[tuple[dict[str, Any], Path, str]]:
    """Each entry of evidence_entries with its area's base and its path
    below that base: what _open_inside is given, so the route never
    re-derives a path from an id."""
    areas = load_map(C.RUN_EVIDENCE_SPEC_FILE)["areas"]
    out: list[tuple[dict[str, Any], Path, str]] = []
    seen: set[str] = set()

    def add(area: str, area_base: Path, base: Path, prefix: str, label: str, spec: dict[str, Any]) -> None:
        rels: list[str] = list(spec.get("files") or [])
        for pattern in spec.get("globs") or []:
            try:
                rels.extend(sorted(p.relative_to(base).as_posix() for p in base.glob(pattern)))
            except OSError:
                continue
        for rel in rels:
            if not _listed(rel):
                continue
            ident = _evidence_id(area, prefix + rel)
            if ident in seen:
                continue
            seen.add(ident)
            path = base / rel
            out.append(({
                "id": ident,
                "label": f"{label}: {rel}",
                "path": path.relative_to(project).as_posix(),
                "exists": _exists_inside(area_base, prefix + rel),
            }, area_base, prefix + rel))

    if spec_dir is not None:
        add(C.EVIDENCE_AREA_SPEC, spec_dir, spec_dir, "", areas["spec"]["label"], areas["spec"])
    add(C.EVIDENCE_AREA_LEDGER, ledger, ledger, "", areas["ledger"]["label"], areas["ledger"])
    try:
        phase_dirs = [p for p in ledger.iterdir() if p.is_dir() and _PHASE_DIR_RE.fullmatch(p.name)]
    except OSError:
        phase_dirs = []
    for phase_dir in sorted(phase_dirs, key=lambda p: int(_PHASE_DIR_RE.fullmatch(p.name).group(1))):
        n = _PHASE_DIR_RE.fullmatch(phase_dir.name).group(1)
        add(C.EVIDENCE_AREA_LEDGER, ledger, phase_dir, f"{phase_dir.name}/",
            f"{areas['phase']['label']} {n}", areas["phase"])
    return out


class _Links:
    """Resolves a file a record item stands on to its evidence id, or to
    the project-relative path of a file that is missing."""

    def __init__(self, ctx: _Run, entries: list[dict[str, Any]]) -> None:
        self._ctx = ctx
        self._by_id = {e["id"]: e for e in entries}

    def __call__(self, *refs: tuple[str, str]) -> dict[str, list[str]]:
        evidence: list[str] = []
        missing: list[str] = []
        for area, rel in refs:
            ident = _evidence_id(area, rel)
            entry = self._by_id.get(ident)
            if entry is not None and entry["exists"]:
                if ident not in evidence:
                    evidence.append(ident)
                continue
            base = self._ctx.spec_dir if area == C.EVIDENCE_AREA_SPEC else self._ctx.ledger
            if base is None or any(part in ("", ".", "..") for part in rel.split("/")):
                continue
            path = (base / rel).relative_to(self._ctx.project).as_posix()
            if path not in missing:
                missing.append(path)
        return {"evidence": evidence, "missing": missing}


def _ledger(rel: str) -> tuple[str, str]:
    return (C.EVIDENCE_AREA_LEDGER, rel)


def _phase(n: str, rel: str) -> tuple[str, str]:
    return (C.EVIDENCE_AREA_LEDGER, f"{C.LEDGER_PHASE_DIR_PREFIX}{n}/{rel}")


def _spec(rel: str) -> tuple[str, str]:
    return (C.EVIDENCE_AREA_SPEC, rel)


# ── no absolute path in a payload ──────────────────────────────────────

def _relativizer(project: Path):
    """A function that drops the project directory's own absolute prefix
    from a string (both spellings, as written and real), so no payload
    carries an absolute path (FR-10). Nothing else in a string changes."""
    prefixes = sorted({str(project), _real(project) or str(project)}, key=len, reverse=True)
    pattern = re.compile("|".join(rf"{re.escape(p)}(?:/|(?![\w.-]))" for p in prefixes))

    def fix(text: str) -> str:
        return pattern.sub(lambda m: "" if m.group(0).endswith("/") else ".", text)

    return fix


def _scrub(value: Any, fix) -> Any:
    if isinstance(value, str):
        return fix(value)
    if isinstance(value, list):
        return [_scrub(v, fix) for v in value]
    if isinstance(value, dict):
        return {k: _scrub(v, fix) for k, v in value.items()}
    return value


# ── git (FR-5, FR-7) ───────────────────────────────────────────────────

def _git(project: Path, *args: str) -> tuple[Optional[str], Optional[str]]:
    """Run one read-only git command with fixed arguments, never through
    a shell. (stdout, None) on success, (None, reason) otherwise. The
    ceiling stops git at the project directory: a repository above it is
    not the project's, and no GIT_* variable of the caller's (a hook's
    GIT_DIR, say) points git at another repository. log.showSignature is
    off for every command, so git never starts the repository's
    gpg.program and `git log` stays one line per commit (FR-11)."""
    real = _real(project) or str(project)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update({"GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0",
                "GIT_CEILING_DIRECTORIES": os.path.dirname(real)})
    try:
        proc = subprocess.run(
            ["git", "-c", "log.showSignature=false", "-C", real, *args], capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=C.REVIEW_GIT_TIMEOUT_SEC, env=env, check=False,
        )
    except FileNotFoundError:
        return None, "git is not installed"
    except subprocess.TimeoutExpired:
        return None, f"git {args[0]} took longer than {C.REVIEW_GIT_TIMEOUT_SEC}s"
    except OSError as exc:
        return None, f"git could not run ({exc.strerror or exc})"
    if proc.returncode != 0:
        return None, f"git {args[0]} exited {proc.returncode}"
    return proc.stdout, None


def _work_tree(project: Path) -> Optional[str]:
    """None when the project directory is the top of a git work tree,
    otherwise why it is not."""
    out, why = _git(project, "rev-parse", "--show-toplevel")
    if why is not None:
        return "the project directory is not a git work tree"
    if _real(Path(out.strip())) != _real(project):
        return "the project directory is not the top of its git work tree"
    return None


def _commit(ref: Any) -> Optional[str]:
    """A ref from the ledger, only when it is a hex commit id."""
    return ref if isinstance(ref, str) and _COMMIT_RE.fullmatch(ref) else None


def _has_commit(project: Path, sha: str) -> bool:
    return _git(project, "cat-file", "-e", f"{sha}^{{commit}}")[1] is None


def _changed_files(project: Path, git_reason: Optional[str], base: Any, head: Any,
                   spec_prefix: Optional[str]) -> tuple[Optional[list[dict[str, Any]]], Optional[str]]:
    if base is None or head is None:
        return None, "no commit was recorded after the phase's base" if base else "the phase has no recorded base"
    b, h = _commit(base), _commit(head)
    if b is None or h is None:
        bad = base if b is None else head
        return None, f"the recorded ref {bad!r} is not a commit id; git was not asked"
    if git_reason is not None:
        return None, git_reason
    for sha in (b, h):
        if not _has_commit(project, sha):
            return None, f"commit {sha} is not in this checkout"
    out, why = _git(project, "diff", "--name-status", "--no-renames", "-z", b, h, "--")
    if why is not None:
        return None, why
    parts = out.split("\0")
    files: list[dict[str, Any]] = []
    for i in range(0, len(parts) - 1, 2):
        status, path = parts[i], parts[i + 1]
        if not status:
            break
        files.append({"status": status, "path": path,
                      "spec": bool(spec_prefix) and path.startswith(spec_prefix)})
    return files, None


def _branch_staleness(ctx: _Run, git_reason: Optional[str]) -> dict[str, Any]:
    """FR-5 rule 2: commits on the run's branch after the newest reviewed
    commit of a done phase whose subject does not carry the driver's tag."""
    out: dict[str, Any] = {"checked": False, "reason": None, "stale": False, "reference": None,
                           "reference_phase": None, "branch": AB._str(ctx.state.get("branch")),
                           "commits_after": []}
    run = ctx.run
    if not (run["concluded"] or run["status"] == C.STATUS_MILESTONE_PAUSED):
        out["reason"] = "the run has not concluded or paused at a milestone; its evidence is still being written"
        return out
    done = [(AB._int(k), v) for k, v in ctx.phases.items()
            if isinstance(v, dict) and v.get("status") == "done" and v.get("last_reviewed_ref")]
    done = [(n, v) for n, v in done if n is not None]
    if not done:
        out["reason"] = "no done phase records a reviewed commit"
        return out
    n, entry = max(done, key=lambda item: item[0])
    out["reference_phase"] = n
    ref = _commit(entry.get("last_reviewed_ref"))
    if ref is None:
        out["reason"] = f"the recorded ref {entry.get('last_reviewed_ref')!r} is not a commit id; git was not asked"
        return out
    out["reference"] = ref
    branch = out["branch"]
    if branch is None:
        out["reason"] = "the run records no branch"
        return out
    if git_reason is not None:
        out["reason"] = git_reason
        return out
    head = f"refs/heads/{branch}"
    if _git(ctx.project, "check-ref-format", head)[1] is not None:
        out["reason"] = f"the recorded branch {branch!r} is not a valid branch name; git was not asked"
        return out
    if _git(ctx.project, "rev-parse", "--verify", "--quiet", head)[1] is not None:
        out["reason"] = f"branch {branch} is not in this checkout"
        return out
    if not _has_commit(ctx.project, ref):
        out["reason"] = f"commit {ref} is not in this checkout"
        return out
    log, why = _git(ctx.project, "log", "--format=%H%x09%s", f"{ref}..{head}", "--")
    if why is not None:
        out["reason"] = why
        return out
    for line in log.splitlines():
        sha, _, subject = line.partition("\t")
        if sha and C.AUTO_BUILD_COMMIT_TAG not in subject:
            out["commits_after"].append({"sha": sha, "subject": subject})
    out["checked"] = True
    out["stale"] = bool(out["commits_after"])
    return out


# ── ledger reading ─────────────────────────────────────────────────────

def _escalations(ctx: _Run) -> list[dict[str, Any]]:
    """Every escalation the state lists, oldest first, with `open` set
    unless the record says resolved — an unreadable record is open, as
    the driver treats it (fail closed)."""
    out: list[dict[str, Any]] = []
    entries = ctx.state.get("escalations") or []
    if not isinstance(entries, list):
        return out
    for entry in entries:
        if isinstance(entry, dict):
            data, ident = entry, AB._str(entry.get("id"))
        elif isinstance(entry, str) and _NAME_RE.fullmatch(entry) and entry not in (".", ".."):
            data, ident = _json_inside(ctx.ledger, f"{C.LEDGER_ESCALATIONS_DIR}/{entry}.json"), entry
        else:
            continue
        if not isinstance(data, dict):
            out.append({"id": ident, "reason": None, "detail": "the escalation file is unreadable",
                        "phase": None, "created": None, "open": True, "raw": {}})
            continue
        out.append({
            "id": ident,
            "reason": AB._str(data.get("reason")),
            "detail": AB._str(data.get("detail")),
            "phase": AB._int(data.get("phase")),
            "created": AB._str(data.get("created")),
            "open": data.get("resolved") is not True,
            "raw": data,
        })
    return out


def _phase_events(events: list[dict[str, Any]], names: Iterable[str], n: int) -> list[dict[str, Any]]:
    """The events of these names whose detail starts with 'phase <n>'."""
    names = set(names)
    out = []
    for e in events:
        if e["event"] not in names or not isinstance(e.get("detail"), str):
            continue
        m = _EVENT_PHASE_RE.match(e["detail"])
        if m and int(m.group(1)) == n:
            out.append(e)
    return out


def _newest_ts(events: list[dict[str, Any]]) -> Optional[str]:
    return AB._str(events[-1].get("ts")) if events else None


def _bypass_decision(ctx: _Run, esc: Optional[dict[str, Any]], ident: Optional[str], links: _Links,
                     *, decision_file: bool) -> dict[str, Any]:
    """Who resolved the escalation a bypass stands on, when, and in what
    words — linked to the escalation and, for /review-decide, the kept
    decision file."""
    raw = (esc or {}).get("raw") or {}
    refs = []
    if ident:
        refs.append(_ledger(f"{C.LEDGER_ESCALATIONS_DIR}/{ident}.json"))
        if decision_file:
            refs.append(_ledger(f"{C.LEDGER_ESCALATIONS_DIR}/{C.LEDGER_DECISION_FILE_PREFIX}{ident}.json"))
    return {
        "escalation": ident,
        "reason": (esc or {}).get("reason"),
        "resolved_by": AB._str(raw.get("resolved_by")),
        "resolved_at": AB._str(raw.get("resolved_at")),
        "resolution": AB._str(raw.get("resolution")),
        **links(*refs),
    }


def _gate(gate_id: str, phase: Optional[int], kind: str, state: str, recorded: Optional[str],
          at: Optional[str], detail: Optional[str], link: dict[str, list[str]]) -> dict[str, Any]:
    return {"id": gate_id, "phase": phase, "kind": kind, "state": state, "recorded": recorded,
            "at": at, "detail": detail, **link, "escalation": None, "decision": None, "prior_state": None}


def _park(gate: dict[str, Any], esc: Optional[dict[str, Any]], links: _Links) -> None:
    """An open escalation whose reason is this gate's own stop reason."""
    if esc is None:
        return
    gate["state"] = C.GATE_PARKED
    gate["escalation"] = esc["id"]
    gate["at"] = esc["created"] or gate["at"]
    gate["detail"] = esc["detail"] or gate["detail"]
    extra = links(_ledger(f"{C.LEDGER_ESCALATIONS_DIR}/{esc['id']}.json")) if esc["id"] else {"evidence": [], "missing": []}
    gate["evidence"] = [*gate["evidence"], *(i for i in extra["evidence"] if i not in gate["evidence"])]
    gate["missing"] = [*gate["missing"], *(p for p in extra["missing"] if p not in gate["missing"])]


def _open_for(escs: list[dict[str, Any]], reason: str, phase: Optional[int], *, landing: bool) -> Optional[dict[str, Any]]:
    """The newest open escalation with this reason (and phase, for a
    phase gate). A test_failure whose history carries landing_rc belongs
    to the landing tests, any other to the phase's tests."""
    for esc in reversed(escs):
        if not esc["open"] or esc["reason"] != reason:
            continue
        history = esc["raw"].get("history")
        is_landing = isinstance(history, dict) and C.ESC_HISTORY_LANDING_RC_KEY in history
        if reason == C.GATE_STOP_REASONS[C.GATE_KIND_TESTS] and is_landing != landing:
            continue
        if not landing and esc["phase"] != phase:
            continue
        return esc
    return None


def _tests_gate(ctx: _Run, key: str, n: int, entry: dict[str, Any], escs, links: _Links) -> dict[str, Any]:
    rc = AB._int(entry.get("test_rc"))
    log = entry.get("test_log")
    log_name = os.path.basename(log) if isinstance(log, str) else None
    link = links(_phase(key, log_name)) if log_name and _NAME_RE.fullmatch(log_name) else {"evidence": [], "missing": []}
    at = _newest_ts(_phase_events(ctx.events, [C.LEDGER_EVENT_PHASE_TESTS], n))
    gid = f"{C.LEDGER_PHASE_DIR_PREFIX}{key}/{C.GATE_KIND_TESTS}"
    if rc is None:
        gate = _gate(gid, n, C.GATE_KIND_TESTS, C.GATE_MISSING, None, None,
                     f"no test_rc recorded for phase {n}: its tests have not run", link)
    else:
        state = C.GATE_PASSED if rc == 0 else C.GATE_FAILED
        gate = _gate(gid, n, C.GATE_KIND_TESTS, state, f"test_rc={rc}", at,
                     f"the last test run of phase {n} exited {rc}", link)
    _park(gate, _open_for(escs, C.GATE_STOP_REASONS[C.GATE_KIND_TESTS], n, landing=False), links)
    return gate


def _tasks_gate(ctx: _Run, key: str, n: int, entry: dict[str, Any], escs, links: _Links) -> dict[str, Any]:
    word = AB._str(entry.get("task_check"))
    gid = f"{C.LEDGER_PHASE_DIR_PREFIX}{key}/{C.GATE_KIND_TASKS}"
    link = links(_ledger(C.LEDGER_STATE_FILE), _spec("tasks.md"))
    events = _phase_events(ctx.events, C.LEDGER_EVENT_TASK_CHECKS, n)
    state = C.TASK_CHECK_STATES.get(word) if word else None
    if word is None:
        gate = _gate(gid, n, C.GATE_KIND_TASKS, C.GATE_MISSING, None, None,
                     f"no task_check recorded for phase {n}", link)
    elif state is None:
        gate = _gate(gid, n, C.GATE_KIND_TASKS, C.GATE_INCONCLUSIVE, word, None,
                     f"the task check word {word!r} is not one the view knows", link)
    else:
        detail = AB._str(events[-1].get("detail")) if events else None
        if state == C.GATE_FAILED and ctx.run.get("profile") == C.PROFILE_ADVISORY:
            detail = (detail + "; " if detail else "") + "under the advisory profile a task gap is noted and does not stop the run"
        gate = _gate(gid, n, C.GATE_KIND_TASKS, state, word, _newest_ts(events), detail, link)
    if word == C.TASK_CHECK_OWNER_RESOLVED:
        reason = C.GATE_STOP_REASONS[C.GATE_KIND_TASKS]
        esc = next((e for e in reversed(escs) if not e["open"] and e["reason"] == reason and e["phase"] == n), None)
        gate["decision"] = _bypass_decision(ctx, esc, esc["id"] if esc else None, links, decision_file=False)
        gate["at"] = gate["decision"]["resolved_at"] or gate["at"]
        gate["detail"] = f"the owner resumed phase {n} after {reason}; the task check did not pass"
    _park(gate, _open_for(escs, C.GATE_STOP_REASONS[C.GATE_KIND_TASKS], n, landing=False), links)
    return gate


def _review_gate(ctx: _Run, key: str, n: int, entry: dict[str, Any], escs, links: _Links) -> dict[str, Any]:
    gid = f"{C.LEDGER_PHASE_DIR_PREFIX}{key}/{C.GATE_KIND_REVIEW}"
    summary_rel = f"{C.LEDGER_PHASE_DIR_PREFIX}{key}/{C.LEDGER_REVIEW_SUMMARY}"
    summary = _json_inside(ctx.ledger, summary_rel)
    link = links(_phase(key, C.LEDGER_REVIEW_SUMMARY))
    if AB.phase_bypassed(entry, summary):
        ident = AB._str(entry.get(C.STATE_BYPASS_APPROVED_KEY))
        reason = C.GATE_STOP_REASONS[C.GATE_KIND_REVIEW]
        esc = next((e for e in escs if e["id"] == ident), None) if ident else next(
            (e for e in reversed(escs) if not e["open"] and e["reason"] == reason and e["phase"] == n), None)
        decision = _bypass_decision(ctx, esc, ident or (esc["id"] if esc else None), links, decision_file=True)
        at = _newest_ts(_phase_events(ctx.events, [C.LEDGER_EVENT_REVIEW_BYPASS], n)) or decision["resolved_at"]
        detail = f"phase {n} was accepted on a human bypass, not on a reviewer verdict"
        if ident and esc is None:
            detail += f"; the escalation {ident!r} it names is not in the ledger"
        gate = _gate(gid, n, C.GATE_KIND_REVIEW, C.GATE_BYPASSED, C.SUMMARY_BYPASS_KEY, at, detail, link)
        gate["decision"] = decision
    elif not _exists_inside(ctx.ledger, summary_rel):
        gate = _gate(gid, n, C.GATE_KIND_REVIEW, C.GATE_MISSING, None, None,
                     f"no review summary for phase {n}: its review has not finished", link)
    elif not isinstance(summary, dict) or not AB._str(summary.get("verdict")):
        gate = _gate(gid, n, C.GATE_KIND_REVIEW, C.GATE_INCONCLUSIVE, None, None,
                     "the review summary is unreadable" if not isinstance(summary, dict)
                     else "the review summary records no verdict", link)
    else:
        verdict = AB._str(summary.get("verdict"))
        rounds = AB._int(summary.get("rounds_completed"))
        state = C.GATE_PASSED if verdict == C.REVIEW_VERDICT_PASS else C.GATE_FAILED
        at = _newest_ts(_phase_events(ctx.events, [C.LEDGER_EVENT_REVIEW_PASS], n)) if state == C.GATE_PASSED else None
        detail = f"the reviewer's verdict after {rounds} round(s)" if rounds is not None else "the reviewer's verdict"
        gate = _gate(gid, n, C.GATE_KIND_REVIEW, state, verdict, at, detail, link)
    _park(gate, _open_for(escs, C.GATE_STOP_REASONS[C.GATE_KIND_REVIEW], n, landing=False), links)
    return gate


def _verifier_gates(ctx: _Run, links: _Links) -> list[dict[str, Any]]:
    preflight = ctx.state.get("preflight")
    contract = preflight.get("contract") if isinstance(preflight, dict) else None
    verifiers = contract.get("verifiers") if isinstance(contract, dict) else None
    vset = verifiers.get("set") if isinstance(verifiers, dict) else None
    if vset is None:
        frozen = _json_inside(ctx.ledger, C.LEDGER_FROZEN_CONTRACT_FILE)
        verifiers = frozen.get("verifiers") if isinstance(frozen, dict) else None
        vset = verifiers.get("set") if isinstance(verifiers, dict) else None
    mapped: list[str] = []
    for item in vset if isinstance(vset, list) else []:
        fr = AB._str(item.get("fr")) if isinstance(item, dict) else None
        if fr and fr not in mapped:
            mapped.append(fr)
    raw = _json_inside(ctx.ledger, C.LEDGER_VERIFICATION_FILE)
    results = raw.get("frs") if isinstance(raw, dict) and isinstance(raw.get("frs"), dict) else {}
    green_at = next((AB._str(e.get("ts")) for e in reversed(ctx.events)
                     if e["event"] == C.LEDGER_EVENT_VERIFIER_GATE), None)
    gates = []
    for fr in [*mapped, *sorted(k for k in results if k not in mapped)]:
        gid = f"{C.GATE_RUN_PREFIX}/{C.GATE_KIND_VERIFIER}/{fr}"
        if fr in results:
            green = isinstance(results[fr], dict) and results[fr].get("green") is True
            gates.append(_gate(gid, None, C.GATE_KIND_VERIFIER, C.GATE_PASSED if green else C.GATE_FAILED,
                               f"green={'true' if green else 'false'}", green_at if green else None,
                               f"the verifiers mapped to {fr}", links(_ledger(C.LEDGER_VERIFICATION_FILE))))
        else:
            gates.append(_gate(gid, None, C.GATE_KIND_VERIFIER, C.GATE_MISSING, None, None,
                               f"{fr} was mapped at admission and has no result",
                               links(_ledger(C.LEDGER_VERIFICATION_FILE))))
    return gates


def _landing_gate(ctx: _Run, escs, links: _Links) -> dict[str, Any]:
    gid = f"{C.GATE_RUN_PREFIX}/{C.GATE_KIND_LANDING}"
    events = [e for e in ctx.events if e["event"] == C.LEDGER_EVENT_LANDING_TESTS]
    link = links(_ledger(C.LEDGER_LANDING_LOG_FILE))
    if not events:
        gate = _gate(gid, None, C.GATE_KIND_LANDING, C.GATE_MISSING, None, None,
                     "no landing_tests event: the run has not reached its landing tests", link)
    else:
        newest = events[-1]
        m = _EVENT_RC_RE.search(newest["detail"]) if isinstance(newest.get("detail"), str) else None
        if m is None:
            gate = _gate(gid, None, C.GATE_KIND_LANDING, C.GATE_INCONCLUSIVE, None, AB._str(newest.get("ts")),
                         "the landing_tests event has no readable rc", link)
        else:
            rc = int(m.group(1))
            gate = _gate(gid, None, C.GATE_KIND_LANDING, C.GATE_PASSED if rc == 0 else C.GATE_FAILED,
                         f"rc={rc}", AB._str(newest.get("ts")), f"the test command on the final head exited {rc}", link)
    _park(gate, _open_for(escs, C.GATE_STOP_REASONS[C.GATE_KIND_LANDING], None, landing=True), links)
    return gate


# ── checkpoints, phases and findings (FR-6 to FR-8) ────────────────────

def _checkpoints(ctx: _Run, links: _Links) -> list[dict[str, Any]]:
    init = next((e for e in ctx.events if e["event"] == C.LEDGER_EVENT_INIT), None)
    start_at = ctx.run.get("started_at") or (AB._str(init.get("ts")) if init else None)
    out = [{"id": C.CHECKPOINT_START, "at": start_at,
            "text": "the run was started under an approved plan",
            **links(_ledger(C.LEDGER_STATE_FILE), _spec("plan.md"))}]
    k = 0
    for e in ctx.events:
        if e["event"] != C.LEDGER_EVENT_RESUMED:
            continue
        k += 1
        out.append({"id": f"{C.CHECKPOINT_RESUME_PREFIX}{k}", "at": AB._str(e.get("ts")),
                    "text": AB._str(e.get("detail")), **links(_ledger(C.LEDGER_EVENTS_FILE))})
    return out


def _findings(key: str, ledger: Path, links: _Links) -> Optional[dict[str, Any]]:
    review = ledger / f"{C.LEDGER_PHASE_DIR_PREFIX}{key}" / C.LEDGER_REVIEW_DIR
    newest: Optional[int] = None
    try:
        for candidate in review.glob(C.LEDGER_FINDINGS_GLOB):
            n = AB._int(candidate.stem[len(C.LEDGER_FINDINGS_PREFIX):])
            if n is not None and (newest is None or n > newest):
                newest = n
    except OSError:
        return None
    if newest is None:
        return None
    rel = f"{C.LEDGER_REVIEW_DIR}/{C.LEDGER_FINDINGS_PREFIX}{newest}.json"
    data = _json_inside(ledger, f"{C.LEDGER_PHASE_DIR_PREFIX}{key}/{rel}")
    out: dict[str, Any] = {"round": newest, "readable": isinstance(data, dict), "reviewer_provider": None,
                           "verdict": None, "items": [], "counts": {}, **links(_phase(key, rel))}
    if not isinstance(data, dict):
        return out
    out["reviewer_provider"] = AB._str(data.get("reviewer_provider"))
    out["verdict"] = AB._str(data.get("verdict"))
    for f in data.get("findings") or []:
        if not isinstance(f, dict):
            continue
        disposition = AB._str(f.get("disposition"))
        out["items"].append({
            "id": AB._str(f.get("id")), "severity": AB._str(f.get("severity")), "file": AB._str(f.get("file")),
            "line_hint": AB._str(f.get("line_hint")), "description": AB._str(f.get("description")),
            "disposition": disposition,
        })
        word = disposition or C.FINDING_OPEN_DISPOSITION
        out["counts"][word] = out["counts"].get(word, 0) + 1
    return out


def _phases(ctx: _Run, checkpoint_at: Optional[datetime], git_reason: Optional[str],
            links: _Links) -> list[dict[str, Any]]:
    raw = ctx.phases
    feature_id = ctx.run.get("feature_id")
    spec_prefix = f"{C.SPECS_DIR}/{feature_id}/" if ctx.spec_dir is not None else None
    out = []
    for key in sorted(raw, key=AB._phase_order):
        entry = raw.get(key)
        if not isinstance(entry, dict):
            continue
        done = entry.get("status") == "done"
        finished = entry.get("finished")
        finished_at = AB._iso(finished.get("epoch")) if isinstance(finished, dict) else None
        if not done:
            since = True
        elif finished_at is None or checkpoint_at is None:
            since = True
        else:
            since = AB._aware(finished_at) > checkpoint_at
        commits = entry.get("commits") if isinstance(entry.get("commits"), list) else []
        base = AB._str(entry.get("phase_base_ref"))
        head = AB._str(entry.get("last_reviewed_ref")) or (AB._str(commits[-1]) if commits else None)
        files, why = _changed_files(ctx.project, git_reason, base, head, spec_prefix)
        out.append({
            "n": AB._int(key), "title": AB._str(entry.get("title")), "status": AB._str(entry.get("status")),
            "since_checkpoint": since, "finished_at": finished_at, "finish_recorded": finished_at is not None or not done,
            "base": base, "head": head, "changed_files": files, "changed_files_reason": why,
            "findings": _findings(key, ctx.ledger, links),
        })
    return out


# ── the decision panel (FR-9) ──────────────────────────────────────────

def _decision(ctx: _Run, escs: list[dict[str, Any]], links: _Links) -> Optional[dict[str, Any]]:
    run, status = ctx.run, ctx.run["status"]
    d = run["disposition"]
    feature_id = run.get("feature_id") or ""
    if status == C.STATUS_PARKED:
        kind = C.DECISION_PARKED
    elif status == C.STATUS_MILESTONE_PAUSED:
        kind = C.DECISION_MILESTONE
    elif status == C.STATUS_TERMINATED or run.get("outcome") == C.STATUS_TERMINATED:
        kind = C.DECISION_TERMINATED
    else:
        return None
    opened = [e for e in escs if e["open"]]
    out: dict[str, Any] = {"kind": kind, "reason": d["reason"], "detail": d["detail"], "phase": d["phase"],
                           "at": None, "escalations": [], "signoff": None, "resumable": None,
                           "resume_command": None, **links(_ledger(C.LEDGER_RUN_REPORT_FILE))}
    for esc in opened:
        actions = esc["raw"].get("human_actions")
        resumable = esc["raw"].get("resumable")
        out["escalations"].append({
            "id": esc["id"], "reason": esc["reason"], "detail": esc["detail"], "phase": esc["phase"],
            "created": esc["created"],
            "human_actions": [a for a in actions if isinstance(a, str)] if isinstance(actions, list) else [],
            "resumable": resumable if isinstance(resumable, bool) else None,
            "review_decide": ({"command": C.REVIEW_DECIDE_COMMAND, "choices": list(C.REVIEW_DECIDE_CHOICES)}
                              if esc["reason"] == C.GATE_STOP_REASONS[C.GATE_KIND_REVIEW] else None),
            **(links(_ledger(f"{C.LEDGER_ESCALATIONS_DIR}/{esc['id']}.json")) if esc["id"]
               else {"evidence": [], "missing": []}),
        })
    if kind == C.DECISION_PARKED:
        out["at"] = opened[-1]["created"] if opened else None
    elif kind == C.DECISION_MILESTONE:
        event = next((e for e in reversed(ctx.events) if e["event"] == C.LEDGER_EVENT_MILESTONE), None)
        milestones = ctx.state.get("milestones") if isinstance(ctx.state.get("milestones"), dict) else {}
        out["reason"] = C.LEDGER_EVENT_MILESTONE
        out["detail"] = AB._str(event.get("detail")) if event else None
        out["phase"] = AB._int(milestones.get("last_paused_after_phase"))
        out["at"] = AB._str(event.get("ts")) if event else None
        out["signoff"] = {"line": C.MILESTONE_SIGNOFF_LINE,
                          "file": f"{C.SPECS_DIR}/{feature_id}/{C.SPEC_SUMMARY_FILE}",
                          **links(_spec(C.SPEC_SUMMARY_FILE))}
        out["resume_command"] = C.RESUME_COMMAND_TEMPLATE.format(feature_id=feature_id)
    else:
        term = _json_inside(ctx.ledger, C.LEDGER_TERMINATION_FILE)
        term = term if isinstance(term, dict) else {}
        out["at"] = AB._str(term.get("created"))
        out["resumable"] = term.get("resumable") if isinstance(term.get("resumable"), bool) else None
        extra = links(_ledger(C.LEDGER_TERMINATION_FILE))
        out["evidence"] += extra["evidence"]
        out["missing"] += extra["missing"]
    return out


# ── the record ─────────────────────────────────────────────────────────

def _notices(ctx: _Run) -> list[str]:
    """What the page must say above its first section (FR-10): a run in
    the archive, a state file in a version the view does not know, and
    phase keys it did not read. Only counts and version numbers, never a
    key's text."""
    out: list[str] = []
    if Path(ctx.run["ledger"]).parts[0] == C.AUTO_BUILD_ARCHIVE_DIR:
        where = ctx.ledger.parent.relative_to(ctx.project).as_posix()
        out.append(f"This run is archived: its ledger is under {where}/. /review-decide, a sign-off line and "
                   f"--resume act on the project's current run, not on this one; where this page shows them, "
                   f"they are what was recorded for this run.")
    version = ctx.state.get(C.STATE_SCHEMA_VERSION_KEY)
    known = ", ".join(str(v) for v in C.STATE_SCHEMA_VERSIONS_KNOWN)
    is_number = isinstance(version, int) and not isinstance(version, bool)
    if not (is_number and version in C.STATE_SCHEMA_VERSIONS_KNOWN):
        if version is None:
            found = f"{C.LEDGER_STATE_FILE} has no {C.STATE_SCHEMA_VERSION_KEY}"
        elif is_number:
            found = f"{C.LEDGER_STATE_FILE} has {C.STATE_SCHEMA_VERSION_KEY} {version}"
        else:
            found = f"the {C.STATE_SCHEMA_VERSION_KEY} of {C.LEDGER_STATE_FILE} is not a version number"
        out.append(f"{found}; this view knows version {known}. A state shown as missing may be "
                   f"this view not understanding the file.")
    if ctx.unread_keys:
        out.append(f"{ctx.unread_keys} phase key(s) of {C.LEDGER_STATE_FILE} are not numbers; "
                   f"those phases were not read and are not shown.")
    return out


def review_record(cfg: AutoBuildConfig, key: str, *, now: Optional[datetime] = None) -> Optional[dict[str, Any]]:
    """The review record of the run whose attempt id is `key`, or None."""
    now = now or datetime.now(timezone.utc)
    ctx = _find(cfg, key, now)
    if ctx is None:
        return None
    entries = evidence_entries(ctx.project, ctx.ledger, ctx.spec_dir)
    links = _Links(ctx, entries)
    escs = _escalations(ctx)
    git_reason = _work_tree(ctx.project)

    checkpoints = _checkpoints(ctx, links)
    last = checkpoints[-1]
    phases = _phases(ctx, AB._aware(last["at"]), git_reason, links)

    gates: list[dict[str, Any]] = []
    for key_n in sorted(ctx.phases, key=AB._phase_order):
        entry, n = ctx.phases.get(key_n), AB._int(key_n)
        if not isinstance(entry, dict) or n is None:
            continue
        gates.append(_tests_gate(ctx, key_n, n, entry, escs, links))
        gates.append(_tasks_gate(ctx, key_n, n, entry, escs, links))
        gates.append(_review_gate(ctx, key_n, n, entry, escs, links))
    gates.extend(_verifier_gates(ctx, links))
    gates.append(_landing_gate(ctx, escs, links))

    branch = _branch_staleness(ctx, git_reason)
    if branch["stale"]:
        for gate in gates:
            if gate["state"] in C.GATE_STALEABLE:
                gate["prior_state"] = gate["state"]
                gate["state"] = C.GATE_STALE

    run = ctx.run
    updated = AB._aware(run.get("updated_at"))
    status = {
        "stale": not run["concluded"] and not run["live"],
        "last_write_at": run.get("updated_at"),
        "seconds_since_write": (int((now - updated).total_seconds())
                                if updated is not None and not run["concluded"] else None),
        "window_seconds": cfg.active_window_seconds,
    }
    record = {
        "key": run["key"],
        "feature_id": run.get("feature_id"),
        "page": f"{C.REVIEW_PAGE_PREFIX}{run['key']}",
        "spec_dir": (ctx.spec_dir.relative_to(ctx.project).as_posix() if ctx.spec_dir else None),
        "spec_reason": ctx.spec_reason,
        "run": run,
        "staleness": {"status": status, "branch": branch},
        "checkpoints": checkpoints,
        "last_checkpoint": last["id"],
        "phases": phases,
        "gates": gates,
        "decision": _decision(ctx, escs, links),
        "evidence": entries,
        "notices": _notices(ctx),
    }
    return _scrub(record, _relativizer(ctx.project))


def evidence_text(cfg: AutoBuildConfig, key: str, evidence_id: str, *,
                  now: Optional[datetime] = None) -> Optional[dict[str, Any]]:
    """The text of one listed evidence file, found by id in the run's
    closed list and never by a path from the request; None for an id not
    in the list, or a file _open_inside refuses (missing, a symlink at any
    component below the ledger or the spec directory, more than one hard
    link, not a regular file). Text past auto_build.evidence_max_bytes is
    cut and marked. The one change made to the text is that the project
    directory's own absolute prefix is dropped (FR-10)."""
    now = now or datetime.now(timezone.utc)
    ctx = _find(cfg, key, now)
    if ctx is None:
        return None
    found = next((f for f in _evidence_files(ctx.project, ctx.ledger, ctx.spec_dir) if f[0]["id"] == evidence_id),
                 None)
    if found is None or not found[0]["exists"]:
        return None
    entry, base, rel = found
    opened = _open_inside(base, rel)
    if opened is None:
        return None
    fd, info = opened
    limit = cfg.evidence_max_bytes
    try:
        chunks: list[bytes] = []
        remaining = limit
        while remaining > 0:
            chunk = os.read(fd, remaining)
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        more = remaining == 0 and bool(os.read(fd, 1))
    except OSError:
        return None
    finally:
        os.close(fd)
    data = b"".join(chunks)
    text = data.decode("utf-8", errors="replace")
    return {
        "id": entry["id"],
        "label": entry["label"],
        "path": entry["path"],
        "text": _relativizer(ctx.project)(text),
        "bytes": info.st_size,
        "truncated": more or info.st_size > len(data),
    }
