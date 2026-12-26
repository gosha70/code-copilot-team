# session_analytics.api.auto_build — the auto-build run surface (#190 §12).
#
# One read-only view over the ledgers scripts/auto-build-loop.sh writes
# (state.json, events.jsonl, termination.json, verification-results.json,
# phase-N/review/loop-summary.json), derived per request and stored
# nowhere; plus the one fact the ledger cannot write — the human
# verdict on the PR a run produced — kept as a change.verdict observation
# so it outlives the ledger directory.
#
# The outcome is the driver's word, verbatim: "landed", "terminated_policy",
# or nothing yet. Nothing here maps it onto pass/fail.

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from agentic_records.model import ENTITY_RUN, Authority, EntityRef, Observation

from .. import constants as C
from ..config import REPO_ROOT, AutoBuildConfig
from ..mcp.tools import _parse_ts
from ..relational import runs as runs_store
from ..relational.db import Database, now_iso
from ..sources.auto_build import ledger_run_key
from . import completion_claims

_PHASE_KEY_RE = re.compile(C.PHASE_KEY_PATTERN)


@dataclass
class ScanResult:
    root: Path
    is_dir: bool
    runs: list[dict[str, Any]] = field(default_factory=list)
    skipped: list[dict[str, str]] = field(default_factory=list)
    duplicates: int = 0


def resolve_root(cfg: AutoBuildConfig) -> Path:
    """The ledger root: absolute as given, otherwise under the repository."""
    root = Path(cfg.ledger_root)
    return root if root.is_absolute() else REPO_ROOT / root


def _read_json(path: Path) -> Optional[Any]:
    try:
        with path.open(encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def parse_events(fh) -> list[dict[str, Any]]:
    """The events of an open events.jsonl in append order; a malformed
    line is dropped, not fatal. Shared with run_review, which opens the
    file its own way."""
    out: list[dict[str, Any]] = []
    try:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get("event"):
                out.append({"ts": row.get("ts"), "event": str(row["event"]), "detail": row.get("detail")})
    except (OSError, ValueError):  # ValueError: a line that is not UTF-8
        pass
    return out


def _read_events(path: Path) -> list[dict[str, Any]]:
    """events.jsonl in append order; a malformed line is dropped, not fatal."""
    try:
        with path.open(encoding="utf-8") as fh:
            return parse_events(fh)
    except OSError:
        return []


def _iso(epoch: Any) -> Optional[str]:
    try:
        return datetime.fromtimestamp(int(epoch), tz=timezone.utc).isoformat().replace("+00:00", "Z")
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _aware(value: Any) -> Optional[datetime]:
    parsed = _parse_ts(value)
    if parsed is None:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _float(value: Any) -> Optional[float]:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if out == out else None


def _int(value: Any) -> Optional[int]:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _str(value: Any) -> Optional[str]:
    """A string field of the record, or None. A non-string in the ledger
    is never coerced: the API declares these `string | null`, and the
    repr of a dict is not a provider name or a verdict."""
    return value if isinstance(value, str) and value else None


def phase_key_readable(key: Any) -> bool:
    """A state.json phase key is used to build a path only when the whole
    key is ASCII digits (#532 follow-up, FR-9): `1/../../x` reads nothing."""
    return isinstance(key, str) and _PHASE_KEY_RE.fullmatch(key) is not None


def _phase_order(key: str) -> tuple[int, int, str]:
    """One order for every per-phase list: numeric keys in numeric order,
    any other key after all of them in name order — a key that is not a
    number is not phase 0."""
    n = _int(key)
    return (1, 0, key) if n is None else (0, n, "")


def _result_documents(path: Path) -> list[Any]:
    """Every JSON document in a result file, arrays flattened — the same
    reading as the driver's session_result_obj (jq -s over the file)."""
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    decoder = json.JSONDecoder()
    docs: list[Any] = []
    i = 0
    n = len(text)
    while i < n:
        while i < n and text[i].isspace():
            i += 1
        if i >= n:
            break
        try:
            doc, end = decoder.raw_decode(text, i)
        except json.JSONDecodeError:
            break
        i = end
        if isinstance(doc, list):
            docs.extend(doc)
        else:
            docs.append(doc)
    return docs


def _phase_session(ledger: Path, key: str) -> Optional[dict[str, Any]]:
    """#415: the native session id the driver read from the launcher's
    result for this phase. None when the phase wrote no result file; a
    record with session_id None when it did but named no session (a
    backend whose result carries none). The newest result file that
    names a session wins — a max-turns continuation resumes the same
    session, so build-result-2.json agrees with build-result-1.json."""
    phase_dir = ledger / f"{C.LEDGER_PHASE_DIR_PREFIX}{key}"
    files = sorted(phase_dir.glob(C.LEDGER_BUILD_RESULT_GLOB))
    if not files:
        return None
    session_id: Optional[str] = None
    for path in reversed(files):
        docs = [d for d in _result_documents(path) if isinstance(d, dict)]
        # codex writes its raw event stream to the result file and the
        # driver derives the session id from the last thread.started
        # event (codex_result_obj); claude and pi write a result element
        # that carries session_id. Read each the way the driver does.
        threads = [d for d in docs if d.get("type") == C.CODEX_THREAD_STARTED_EVENT]
        if threads:
            sid = _str(threads[-1].get(C.CODEX_THREAD_ID_KEY))
        else:
            results = [d for d in docs if d.get("type") == "result"]
            obj = results[-1] if results else (docs[-1] if docs else {})
            sid = _str(obj.get("session_id"))
        if sid:
            session_id = sid
            break
    return {"copilot": None, "session_id": session_id, "store_id": None}


def _routed_backend(state: dict[str, Any]) -> Optional[str]:
    """The backend a routed run recorded in its state, None when unrouted."""
    identity = state.get(C.STATE_ROUTING_IDENTITY_KEY)
    if not isinstance(identity, dict):
        return None
    backend = identity.get(C.ROUTING_IDENTITY_BACKEND_KEY)
    return str(backend) if backend else None


def _session_copilots(run: dict[str, Any]) -> tuple[str, ...]:
    """Which store copilots a run's sessions can be under: for a routed
    run, the one its recorded backend maps to (none for codex, which the
    store does not ingest); for an unrouted run, whose backend the ledger
    does not record, every auto-build copilot in order."""
    backend = run.get("backend")
    if backend is None:
        return C.RUN_SESSION_COPILOTS
    copilot = C.RUN_BACKEND_COPILOTS.get(backend)
    return (copilot,) if copilot else ()


def _attach_sessions(runs: list[dict[str, Any]], db: Database) -> None:
    """#415: resolve each phase's native session id to a store session
    when it is loaded. Matched WITH the copilot, never on the id alone."""
    for run in runs:
        copilots = _session_copilots(run)
        for phase in run["phases"]["items"]:
            session = phase.get("session")
            if not session or not session.get("session_id"):
                continue
            for copilot in copilots:
                row = db.query_one(
                    "SELECT id FROM copilot_session WHERE copilot = ? AND session_id = ?",
                    (copilot, session["session_id"]),
                )
                if row is not None:
                    session["store_id"] = int(row[0])
                    session["copilot"] = copilot
                    break


def phase_bypassed(entry: dict[str, Any], summary: Any) -> bool:
    """A phase's review stands on a human bypass: the state names the
    approving escalation, or the archived review summary says bypass."""
    return bool(_str(entry.get(C.STATE_BYPASS_APPROVED_KEY))) or (
        isinstance(summary, dict) and summary.get(C.SUMMARY_BYPASS_KEY) is True
    )


def _phases(state: dict[str, Any], ledger: Path) -> list[dict[str, Any]]:
    """Per-phase facts from the state plus each phase's review summary."""
    from . import run_review

    out: list[dict[str, Any]] = []
    raw = state.get("phases") or {}
    if not isinstance(raw, dict):
        return out
    # What a completion claim stands on (#649) is read through the review
    # view's opener, so nothing outside the ledger can make a check hold.
    events = run_review._events_inside(ledger, C.LEDGER_EVENTS_FILE)
    stops = _stop_records(state, ledger)
    for key in sorted(raw, key=_phase_order):
        entry = raw.get(key) or {}
        if not isinstance(entry, dict):
            continue
        # A key that is not a number keeps its row and reads no file.
        readable = phase_key_readable(key)
        summary = _read_json(ledger / f"{C.LEDGER_PHASE_DIR_PREFIX}{key}" / C.LEDGER_REVIEW_SUMMARY) if readable else None
        rounds = review_verdict = None
        if isinstance(summary, dict):
            rounds = _int(summary.get("rounds_completed"))
            verdict = summary.get("verdict")
            review_verdict = str(verdict) if verdict else None
        # FR-4 (#532): a phase accepted on a human bypass was not reviewed
        # to a verdict, so no surface may print the summary's word for it.
        if phase_bypassed(entry, summary):
            review_verdict = C.REVIEW_VERDICT_BYPASSED
        first_round = run_review._json_inside(
            ledger, f"{C.LEDGER_PHASE_DIR_PREFIX}{key}/{C.LEDGER_FIRST_FINDINGS}") if readable else None
        commits = entry.get("commits") or []
        out.append({
            "n": _int(key),
            "title": entry.get("title"),
            "status": entry.get("status"),
            "rounds": rounds,
            "review_verdict": review_verdict,
            "fix_sessions": _int(entry.get("fix_sessions")) or 0,
            "commits": len(commits) if isinstance(commits, list) else 0,
            "session": _phase_session(ledger, key) if readable else None,
            "claim": completion_claims.classify(key if readable else None, entry, events, stops, first_round),
        })
    return out


def _planned_phases(ledger: Path) -> Optional[int]:
    """phases.tsv is the plan the driver wrote (n, title, milestone flag)."""
    try:
        with (ledger / "phases.tsv").open(encoding="utf-8") as fh:
            return sum(1 for line in fh if line.strip())
    except OSError:
        return None


def _verifiers(state: dict[str, Any], ledger: Path) -> dict[str, Any]:
    contract = ((state.get("preflight") or {}).get("contract") or {})
    verifier_set = ((contract.get("verifiers") or {}).get("set"))
    if verifier_set is None:
        frozen = _read_json(ledger / "frozen-contract.json")
        if isinstance(frozen, dict):
            verifier_set = ((frozen.get("verifiers") or {}).get("set"))
    admission_mapped = len(verifier_set) if isinstance(verifier_set, list) else None
    results = None
    raw = _read_json(ledger / C.LEDGER_VERIFICATION_FILE)
    if isinstance(raw, dict) and isinstance(raw.get("frs"), dict):
        frs = [{"fr": fr, "green": bool((entry or {}).get("green"))} for fr, entry in sorted(raw["frs"].items())]
        results = {"green": sum(1 for f in frs if f["green"]), "total": len(frs), "frs": frs}
    return {"admission_mapped": admission_mapped, "results": results}


def _escalation(state: dict[str, Any], ledger: Path) -> dict[str, Any]:
    """The newest escalation a park recorded (escalations/esc-N.json:
    reason, detail, phase). The state lists ids in order; an entry that
    is already a dict is taken as it is."""
    entries = state.get("escalations") or []
    if not isinstance(entries, list) or not entries:
        return {}
    return _escalation_record(entries[-1], ledger) or {}


def _escalation_record(entry: Any, ledger: Path) -> Optional[dict[str, Any]]:
    """One entry of the state's escalation list as its record, or None."""
    if isinstance(entry, dict):
        return entry
    if not isinstance(entry, str) or "/" in entry or entry in (".", ".."):
        return None
    # A parked run's disposition is shown on its review page, so this one
    # read goes through the review view's opener: a symlinked or
    # hard-linked escalation adds nothing from outside the ledger (SC-5).
    from . import run_review

    data = run_review._json_inside(ledger, f"{C.LEDGER_ESCALATIONS_DIR}/{entry}.json")
    return data if isinstance(data, dict) else None


def _stop_records(state: dict[str, Any], ledger: Path) -> completion_claims.StopRecords:
    """Every record of a stop in the ledger, whole: the escalations the
    state lists, termination.json and the kept terminations."""
    from . import run_review

    def inside(name: str) -> Optional[dict[str, Any]]:
        data = run_review._json_inside(ledger, name)
        return data if isinstance(data, dict) else None

    entries = state.get("escalations")
    return completion_claims.StopRecords(
        escalations=[_escalation_record(e, ledger) for e in entries] if isinstance(entries, list) else [],
        kept_terminations=[inside(path.name) for path, _ in _kept_terminations(ledger)],
        termination=inside(C.LEDGER_TERMINATION_FILE),
    )


def _probe(ledger: Path) -> Optional[dict[str, Any]]:
    """FR-1: the reviewer readiness probe preflight ran (#334), or None
    when the ledger has no readable reviewer-probe.json — a run from
    before the probe existed, or one that never reached preflight."""
    raw = _read_json(ledger / C.LEDGER_PROBE_FILE)
    if not isinstance(raw, dict):
        return None
    return {
        "provider": _str(raw.get("provider")),
        "requested_provider": _str(raw.get("requested_provider")),
        "verdict": _str(raw.get("verdict")),
        "parseable": bool(raw.get("parseable")),
        "duration_sec": _int(raw.get("duration_sec")),
        "invocation_cost_usd": _float(raw.get("invocation_cost_usd")),
        "error": _str(raw.get("error")),
    }


def _kept_terminations(ledger: Path) -> list[tuple[Path, int]]:
    """The termination-<epoch>.json files with their epoch. A file that
    merely starts with the prefix carries no epoch and is not one."""
    try:
        kept = list(ledger.glob(C.LEDGER_KEPT_TERMINATION_GLOB))
    except OSError:
        return []
    dated = ((path, _int(path.stem[len(C.LEDGER_KEPT_TERMINATION_PREFIX):])) for path in kept)
    return [(path, epoch) for path, epoch in dated if epoch is not None]


def _earlier_terminations(ledger: Path) -> list[dict[str, Any]]:
    """FR-2: the terminations this run already had, oldest first. The
    driver moves termination.json aside under a dated name when the run
    is resumed or terminates a second time (#190 D2), so a landing after
    one of these is not a plain landing. The CURRENT disposition still
    comes from termination.json; these are the ones before it.

    Ordered by `created` ascending, with the epoch the driver stamped
    into the file name standing in when a record does not carry one —
    otherwise a record without `created` sorts before every dated one
    and reads as the oldest."""
    rows: list[tuple[str, int, dict[str, Any]]] = []
    for path, epoch in _kept_terminations(ledger):
        data = _read_json(path)
        if not isinstance(data, dict):
            continue
        rows.append((_str(data.get("created")) or _iso(epoch) or "", epoch, {
            "reason": _str(data.get("reason")),
            "detail": _str(data.get("detail")),
            "phase": _int(data.get("phase")),
            "created": _str(data.get("created")),
            "file": path.name,
        }))
    rows.sort(key=lambda row: (row[0], row[1]))
    return [row[2] for row in rows]


def _fallbacks(state: dict[str, Any], ledger: Path) -> list[dict[str, Any]]:
    """FR-3: per phase, the reviewer fallback its NEWEST review round
    took (#190 D1) — what the phase ended on, not every fallback it ever
    took: a later round gated by one reviewer means the phase no longer
    stands on a fallback. A round that fell back ran twice: `from`
    produced no review, and `to` — the round's reviewer_provider — gated
    it. The round number comes from the file name, which the driver
    writes as findings-round-<n>.json; a name that carries no number is
    not a round of this phase and is skipped."""
    out: list[dict[str, Any]] = []
    raw = state.get("phases") or {}
    if not isinstance(raw, dict):
        return out
    for key in sorted(raw, key=_phase_order):
        if not phase_key_readable(key):
            continue
        review = ledger / f"{C.LEDGER_PHASE_DIR_PREFIX}{key}" / C.LEDGER_REVIEW_DIR
        try:
            candidates = list(review.glob(C.LEDGER_FINDINGS_GLOB))
        except OSError:
            continue
        newest: Optional[int] = None
        path: Optional[Path] = None
        for candidate in candidates:
            n = _int(candidate.stem[len(C.LEDGER_FINDINGS_PREFIX):])
            if n is not None and (newest is None or n > newest):
                newest, path = n, candidate
        if path is None:
            continue
        data = _read_json(path)
        fallback = data.get("fallback") if isinstance(data, dict) else None
        if not isinstance(fallback, dict):
            continue
        out.append({
            "phase": _int(key),
            "round": newest,
            "from": _str(fallback.get("from")),
            "error": _str(fallback.get("error")),
            "to": _str(data.get("reviewer_provider")),
        })
    return out


def read_run(ledger: Path, root: Path, *, now: datetime, active_window_seconds: int) -> Optional[dict[str, Any]]:
    """One run record from one ledger directory, or None when its
    state.json is unreadable or names no attempt."""
    state = _read_json(ledger / C.LEDGER_STATE_FILE)
    if not isinstance(state, dict) or not state.get("attempt_id"):
        return None
    events = _read_events(ledger / C.LEDGER_EVENTS_FILE)
    termination = _read_json(ledger / C.LEDGER_TERMINATION_FILE)
    if not isinstance(termination, dict):
        termination = {}
    status = str(state.get("status") or "")
    updated = _aware(state.get("updated"))
    totals = state.get("totals") or {}
    caps = state.get("caps") or {}
    started = _aware(_iso(totals.get("started_epoch")))
    concluded = status in C.LEDGER_TERMINAL_STATUSES
    live = (
        not concluded
        and updated is not None
        and (now - updated).total_seconds() <= active_window_seconds
    )
    # An unconcluded run's clock is still running, whether or not the
    # driver wrote its state within the window.
    end = updated if concluded else now
    elapsed = int((end - started).total_seconds()) if (started and end and end >= started) else None
    outcome = state.get("outcome")
    # Where the run said why it stopped: the state and termination.json
    # for an unattended termination; the newest escalation for a park.
    stop = termination if termination.get("reason") else {}
    if not stop and status == "parked":
        stop = _escalation(state, ledger)
    reason = state.get("disposition_reason") or stop.get("reason")
    pr = state.get("pr") or {}
    phases = _phases(state, ledger)
    return {
        "key": str(state["attempt_id"]),
        "feature_id": state.get("feature_id"),
        "profile": state.get("profile"),
        "backend": _routed_backend(state),
        "branch": state.get("branch"),
        "base_ref": (str(state.get("branch_base_ref") or "")[:12] or None),
        "status": status or None,
        "outcome": str(outcome) if outcome else None,
        "disposition": {
            "reason": str(reason) if reason else None,
            "detail": stop.get("detail"),
            "phase": _int(stop.get("phase")),
        },
        # What the ledger records about the attempt BEFORE this state:
        # the preflight probe, the terminations already survived, and the
        # rounds that changed reviewer mid-round.
        "probe": _probe(ledger),
        "earlier_terminations": _earlier_terminations(ledger),
        "fallbacks": _fallbacks(state, ledger),
        # concluded: the driver writes nothing more (done, terminated,
        # parked, aborted). live: it wrote within the window. A build
        # phase can run longer than the window between two state
        # writes, so an unconcluded run is polled whether or not it is
        # live — freshness and "still needs watching" are two facts.
        "concluded": concluded,
        "live": live,
        "started_at": started.isoformat().replace("+00:00", "Z") if started else None,
        "updated_at": state.get("updated"),
        "elapsed_sec": elapsed,
        "caps": {
            "phases": _int(caps.get("max_phases")),
            "fix_sessions_per_phase": _int(caps.get("max_fix_sessions_per_phase")),
            "wall_clock_sec": _int(caps.get("max_wall_clock_sec")),
            "cost_usd": _float(caps.get("max_cost_usd")),
        },
        "cost": {
            "metered_usd": _float(totals.get("cost_usd")) or 0.0,
            "estimated_usd": _float(totals.get("cost_estimated_usd")) or 0.0,
        },
        "phases": {
            "planned": _planned_phases(ledger),
            "done": sum(1 for p in phases if p["status"] == "done"),
            "current": _int(state.get("current_phase")),
            "items": phases,
        },
        "completion_claims": completion_claims.count(p["claim"] for p in phases),
        "verifiers": _verifiers(state, ledger),
        "policy_decisions": [e for e in events if e["event"] in C.POLICY_EVENTS],
        "escalations": len(state.get("escalations") or []),
        "scores": None,
        "pr": {"number": _int(pr.get("number")), "url": pr.get("url") or None},
        "ledger": ledger.relative_to(root).as_posix(),
        "verdict": None,
    }


def ledger_read_paths(root: Path) -> list[Path]:
    """Every path an export reads from the root's ledgers: the ledger
    directories, the files inside them, and the target of any symlink (a
    linked ledger directory or an individual linked ledger file)."""
    paths: list[Path] = []
    for sub in C.AUTO_BUILD_SUBDIRS:
        base = root / sub
        if not base.is_dir():
            continue
        try:
            entries = list(base.iterdir())
        except OSError:
            continue
        for ledger in entries:
            if not ledger.is_dir():
                continue
            paths.append(ledger)
            resolved = Path(os.path.realpath(ledger))
            paths.append(resolved)
            try:
                for dirpath, dirnames, filenames in os.walk(resolved, followlinks=False):
                    for name in [*dirnames, *filenames]:
                        p = Path(dirpath) / name
                        paths.append(p)
                        try:
                            paths.append(Path(os.path.realpath(p)))
                        except OSError:
                            pass
            except OSError:
                pass
    return paths


def scan_runs(root: Path, *, now: datetime, active_window_seconds: int) -> ScanResult:
    """Every run under the two fixed subdirectories of the root, newest
    first. A directory without a readable state is listed under skipped;
    a second directory carrying an attempt id already seen is counted."""
    result = ScanResult(root=root, is_dir=root.is_dir())
    if not result.is_dir:
        return result
    seen: set[str] = set()
    for sub in C.AUTO_BUILD_SUBDIRS:
        base = root / sub
        if not base.is_dir():
            continue
        for ledger in sorted(p for p in base.iterdir() if p.is_dir()):
            run = read_run(ledger, root, now=now, active_window_seconds=active_window_seconds)
            if run is None:
                result.skipped.append({
                    "ledger": ledger.relative_to(root).as_posix(),
                    "reason": f"no readable {C.LEDGER_STATE_FILE} with an attempt_id",
                })
                continue
            if run["key"] in seen:
                result.duplicates += 1
                continue
            seen.add(run["key"])
            result.runs.append(run)
    result.runs.sort(key=lambda r: r["started_at"] or "", reverse=True)
    return result


# ── verdicts ───────────────────────────────────────────────────────────

def _verdict_target(run: dict[str, Any], key: str) -> EntityRef:
    """The run a verdict is about, addressed as the ledger source does."""
    return EntityRef(
        ENTITY_RUN, C.SOURCE_AUTO_BUILD,
        ledger_run_key(run["feature_id"], key, Path(run["ledger"]).name),
    )


def _verdict_rows(db: Database) -> dict[str, dict[str, Any]]:
    """The current verdict of every auto-build run, keyed by attempt id."""
    rows: dict[str, dict[str, Any]] = {}
    for obs in runs_store.observations_named(
        db, ENTITY_RUN, C.SOURCE_AUTO_BUILD, C.OBS_CHANGE_VERDICT, added_only=True
    ):
        if obs.authority is not Authority.HUMAN:
            continue
        attempt_id = obs.attributes.get(C.OBS_ATTR_ATTEMPT_ID)
        if attempt_id is None:
            continue
        rows[str(attempt_id)] = {
            "verdict": obs.value,
            "note": obs.attributes.get(C.OBS_ATTR_NOTE),
            "set_at": obs.observed_at,
            "feature_id": obs.attributes.get(C.OBS_ATTR_FEATURE_ID),
        }
    return rows


def _attach_verdicts(runs: list[dict[str, Any]], verdicts: dict[str, dict[str, Any]]) -> int:
    """Join verdicts onto runs; returns how many verdicts have no ledger."""
    keys = set()
    for run in runs:
        keys.add(run["key"])
        row = verdicts.get(run["key"])
        run["verdict"] = (
            {"verdict": row["verdict"], "note": row["note"], "set_at": row["set_at"]} if row else None
        )
    return sum(1 for k in verdicts if k not in keys)


def list_runs(db: Database, cfg: AutoBuildConfig, *, now: Optional[datetime] = None) -> dict[str, Any]:
    """The FR-5 list payload."""
    now = now or datetime.now(timezone.utc)
    scan = scan_runs(resolve_root(cfg), now=now, active_window_seconds=cfg.active_window_seconds)
    orphaned = _attach_verdicts(scan.runs, _verdict_rows(db))
    _attach_sessions(scan.runs, db)
    by_outcome: dict[str, int] = {}
    no_outcome = 0
    by_verdict: dict[str, int] = {v: 0 for v in C.VERDICTS}
    unlabelled = 0
    for run in scan.runs:
        if run["outcome"]:
            by_outcome[run["outcome"]] = by_outcome.get(run["outcome"], 0) + 1
        else:
            no_outcome += 1
        if run["verdict"]:
            by_verdict[run["verdict"]["verdict"]] = by_verdict.get(run["verdict"]["verdict"], 0) + 1
        else:
            unlabelled += 1
    return {
        "root": {
            "path": cfg.ledger_root,
            "is_dir": scan.is_dir,
            "subdirs": list(C.AUTO_BUILD_SUBDIRS),
        },
        "active_window_seconds": cfg.active_window_seconds,
        "runs": scan.runs,
        "summary": {
            "total": len(scan.runs),
            "live": sum(1 for r in scan.runs if r["live"]),
            "by_outcome": by_outcome,
            "no_outcome": no_outcome,
            "by_verdict": by_verdict,
            "unlabelled": unlabelled,
            "completion_claims": completion_claims.total(r["completion_claims"] for r in scan.runs),
        },
        "skipped": scan.skipped,
        "duplicates": scan.duplicates,
        "verdicts_without_ledger": orphaned,
        "verdicts": list(C.VERDICTS),
    }


def _find_run(db: Database, cfg: AutoBuildConfig, key: str, now: datetime) -> Optional[dict[str, Any]]:
    scan = scan_runs(resolve_root(cfg), now=now, active_window_seconds=cfg.active_window_seconds)
    for run in scan.runs:
        if run["key"] == key:
            _attach_verdicts([run], _verdict_rows(db))
            _attach_sessions([run], db)
            return run
    return None


def run_detail(db: Database, cfg: AutoBuildConfig, key: str, *, now: Optional[datetime] = None) -> Optional[dict[str, Any]]:
    """The record plus every ledger event and the triage report text."""
    now = now or datetime.now(timezone.utc)
    run = _find_run(db, cfg, key, now)
    if run is None:
        return None
    ledger = resolve_root(cfg) / run["ledger"]
    run["events"] = _read_events(ledger / C.LEDGER_EVENTS_FILE)
    try:
        run["triage_report"] = (ledger / C.LEDGER_TRIAGE_FILE).read_text(encoding="utf-8")
    except OSError:
        run["triage_report"] = None
    run["expectations"] = _stored_expectations(db, run)
    return run


def _stored_expectations(db: Database, run: dict[str, Any]) -> Optional[dict[str, Any]]:
    """#371 A5: the requirement TEXT and its three-state outcome, from
    the store — an ENRICHMENT of a run whose ledger is still here.

    Everything else in this module is derived from the ledger on each
    request, and the counts under `verifiers` still are. This one part
    is read from the store because the frozen contract never carried the
    statement text: it is recovered at ingest from spec.md at the run's
    base commit and hash-verified there.

    None means exactly one thing — this run was never ingested by
    `session-analytics expectations`. It is NOT an error channel: the
    tables exist by the time the API serves (create_app applies the DDL),
    so a database failure or a defect here is a real fault and is left
    to surface rather than being flattened into the same `null` a
    never-ingested run produces.

    The DURABLE post-pruning surface is `GET /api/expectations`, which
    reads the store alone. This function cannot serve that role: the run
    detail is found by scanning ledgers, so it is unreachable once the
    directory is gone.
    """
    from .. import expectations as exp

    feature_id, attempt_id = run.get("feature_id"), run.get("key")
    if not isinstance(feature_id, str) or not isinstance(attempt_id, str):
        return None
    runs = exp.list_runs(db, feature_id=feature_id, attempt_id=attempt_id, limit=1)
    return runs[0] if runs else None


def set_verdict(
    db: Database, cfg: AutoBuildConfig, key: str, verdict: str, note: Optional[str], *, now: Optional[datetime] = None,
) -> dict[str, Any]:
    """Record the human verdict on a run's PR; returns the run.
    LookupError for a key no ledger carries, ValueError for a verdict
    outside the three."""
    if verdict not in C.VERDICTS:
        raise ValueError(f"unknown verdict {verdict!r}; one of: {', '.join(C.VERDICTS)}")
    note = (note or "").strip() or None
    if note and len(note) > C.VERDICT_NOTE_MAX_CHARS:
        raise ValueError(f"note longer than {C.VERDICT_NOTE_MAX_CHARS} characters")
    now = now or datetime.now(timezone.utc)
    run = _find_run(db, cfg, key, now)
    if run is None:
        raise LookupError(f"no auto-build run {key!r} under the ledger root")
    stamp = now_iso()
    target = _verdict_target(run, key)
    attributes: dict[str, Any] = {C.OBS_ATTR_ATTEMPT_ID: key, C.OBS_ATTR_FEATURE_ID: run["feature_id"]}
    if note:
        attributes[C.OBS_ATTR_NOTE] = note
    runs_store.delete_observations(db, target, C.OBS_CHANGE_VERDICT)
    runs_store.add_observation(db, Observation(
        target=target, name=C.OBS_CHANGE_VERDICT, value=verdict, authority=Authority.HUMAN,
        observed_at=stamp, attributes=attributes,
    ))
    db.commit()
    run["verdict"] = {"verdict": verdict, "note": note, "set_at": stamp}
    return run


def clear_verdict(db: Database, cfg: AutoBuildConfig, key: str, *, now: Optional[datetime] = None) -> dict[str, Any]:
    """Remove the verdict; returns the run. LookupError for an unknown key."""
    now = now or datetime.now(timezone.utc)
    run = _find_run(db, cfg, key, now)
    if run is None:
        raise LookupError(f"no auto-build run {key!r} under the ledger root")
    try:
        target = _verdict_target(run, key)
    except ValueError:
        # An attempt id with the key separator has no run key, so no
        # verdict can have been stored for it: clearing is a no-op.
        pass
    else:
        runs_store.delete_observations(db, target, C.OBS_CHANGE_VERDICT)
    db.commit()
    run["verdict"] = None
    return run


# ── terminal rendering (CLI) ───────────────────────────────────────────

def _usd(value: Optional[float]) -> str:
    return "—" if value is None else f"${value:.2f}"


def _cost_line(run: dict[str, Any]) -> str:
    cost, cap = run["cost"], run["caps"]["cost_usd"]
    line = f"metered {_usd(cost['metered_usd'])}"
    if cost["estimated_usd"]:
        line += f" + estimated {_usd(cost['estimated_usd'])}"
    return line + (f" of cap {_usd(cap)}" if cap is not None else " (no cap recorded)")


def _verifier_line(run: dict[str, Any]) -> str:
    ver = run["verifiers"]
    mapped = ver["admission_mapped"]
    head = f"{mapped} requirement(s) mapped at admission" if mapped is not None else "no admission contract"
    res = ver["results"]
    if res is None:
        return head + "; verifiers not run"
    return head + f"; {res['green']} of {res['total']} green"


def _probe_line(run: dict[str, Any]) -> str:
    """FR-4. A probe that answered nothing still says who was asked and
    what came back instead — the reason a run never reached phase 1."""
    p = run["probe"]
    if p is None:
        return "probe: none recorded"
    who = p["provider"] or p["requested_provider"] or "the gating reviewer"
    verdict = p["verdict"] or "no parseable verdict"
    # An unrecorded duration is said, not drawn as 0s: "in 0s" reads as
    # "answered instantly", which is the opposite of "never timed".
    took = "unrecorded time" if p["duration_sec"] is None else f"{p['duration_sec']}s"
    cost = "unmetered" if p["invocation_cost_usd"] is None else _usd(p["invocation_cost_usd"])
    line = f"probe: {who} answered {verdict} in {took}, {cost}"
    return line + (f" — {p['error']}" if p["error"] else "")


def _termination_line(entry: dict[str, Any]) -> str:
    where = f" (phase {entry['phase']})" if entry["phase"] is not None else ""
    detail = f" — {entry['detail']}" if entry["detail"] else ""
    return (f"earlier termination: {entry['reason'] or 'unknown reason'} at "
            f"{entry['created'] or 'an unrecorded time'}{where}{detail} [{entry['file']}]")


def _fallback_line(entry: dict[str, Any]) -> str:
    error = f" ({entry['error']})" if entry["error"] else ""
    phase = "?" if entry["phase"] is None else entry["phase"]
    return (f"fallback in phase {phase} round {entry['round']}: "
            f"{entry['from'] or 'the reviewer'} produced no review{error}; "
            f"{entry['to'] or 'a fallback'} gated the round")


def render_list(payload: dict[str, Any]) -> list[str]:
    root = payload["root"]
    lines = [f"Auto-build runs under {root['path']} ({', '.join(root['subdirs'])})"]
    if not root["is_dir"]:
        lines.append("  the ledger root is not a directory: nothing has run here, or the root is set elsewhere")
        return lines
    s = payload["summary"]
    parts = [f"{k}: {v}" for k, v in sorted(s["by_outcome"].items())]
    parts.append(f"no outcome yet: {s['no_outcome']}")
    lines.append(f"  {s['total']} run(s) — " + ", ".join(parts) + f"; live: {s['live']}")
    lines.append(f"  {completion_claims.rate_line(s['completion_claims'])}")
    lines.append(f"  {completion_claims.checks_line(s['completion_claims'])}")
    for run in payload["runs"]:
        verdict = run["verdict"]["verdict"] if run["verdict"] else "no verdict"
        earlier = len(run["earlier_terminations"])
        lines.append(
            f"  {run['key']}  {run['feature_id']}  {run['profile']}  "
            f"outcome={run['outcome'] or 'none'}  status={run['status']}"
            + (f"  reason={run['disposition']['reason']}" if run["disposition"]["reason"] else "")
            + f"  {_cost_line(run)}  claims={completion_claims.short(run['completion_claims'])}  verdict={verdict}"
            + (f"  resumed after {earlier} termination{'' if earlier == 1 else 's'}" if earlier else "")
        )
    if payload["skipped"]:
        lines.append(f"  skipped {len(payload['skipped'])} director(ies) without a readable state")
    if payload["verdicts_without_ledger"]:
        lines.append(f"  {payload['verdicts_without_ledger']} verdict(s) whose ledger is gone")
    return lines


def render_run(run: dict[str, Any]) -> list[str]:
    d = run["disposition"]
    lines = [
        f"Run {run['key']} — {run['feature_id']} ({run['profile']}) on {run['branch']} from {run['base_ref']}",
        f"  ledger: {run['ledger']}",
        f"  status: {run['status']}; outcome: {run['outcome'] or 'none yet'}" + (
            f"; reason: {d['reason']}" if d["reason"] else ""),
    ]
    if d["detail"]:
        lines.append(f"  detail: {d['detail']}")
    for entry in run["earlier_terminations"]:
        lines.append(f"  {_termination_line(entry)}")
    lines.append(f"  started: {run['started_at']}; last update: {run['updated_at']}; "
                 f"elapsed: {run['elapsed_sec']}s of cap {run['caps']['wall_clock_sec']}s" + ("; live" if run["live"] else ""))
    lines.append(f"  cost: {_cost_line(run)}")
    ph = run["phases"]
    lines.append(f"  phases: {ph['done']} done of {ph['planned']} planned (cap {run['caps']['phases']})")
    for p in ph["items"]:
        rounds = f"{p['rounds']} round(s), review {p['review_verdict']}" if p["rounds"] is not None else "no review yet"
        lines.append(f"    phase {p['n']}: {p['title']} — {p['status']}; {rounds}; "
                     f"{p['fix_sessions']} fix session(s); {p['commits']} commit(s); "
                     f"{completion_claims.phase_text(p['claim'])}")
    for entry in run["fallbacks"]:
        lines.append(f"  {_fallback_line(entry)}")
    lines.append(f"  {_probe_line(run)}")
    lines.append(f"  verifiers: {_verifier_line(run)}")
    if run["policy_decisions"]:
        lines.append(f"  policy decisions ({len(run['policy_decisions'])}):")
        for e in run["policy_decisions"]:
            lines.append(f"    {e['ts']}  {e['event']}: {e['detail']}")
    else:
        lines.append("  policy decisions: none")
    lines.append("  scores: none recorded")
    if run["pr"]["number"]:
        lines.append(f"  PR #{run['pr']['number']}: {run['pr']['url']}")
    lines.append(f"  {completion_claims.rate_line(run['completion_claims'])}")
    v = run["verdict"]
    lines.append(f"  verdict: {v['verdict']} ({v['set_at']})" + (f" — {v['note']}" if v["note"] else "") if v else "  verdict: none")
    return lines
