# session_analytics.expectations — #371 A5: what a run was required to
# achieve, and how it came out.
#
# An unattended auto-build run is admitted only after
# `validate-spec.sh --unattended` proves every FR-N in spec.md maps to an
# executable verifier; the driver freezes each requirement's
# `statement_sha` into the ledger and records per-verifier outcomes at
# the landing gate. This module reads those artifacts so they outlive
# the ledger directory, which is archived and pruned.
#
# Four things here are load-bearing, and each exists because the ledger
# is thinner than it looks:
#
# * `run_fingerprint` — `attempt_id` is the driver's `$$-$RANDOM$RANDOM`,
#   so two runs of one feature can share it, and with an unchanged spec
#   they share a contract digest too. Only immutable per-run facts tell
#   them apart.
# * `recover_statements` — the frozen contract carries `statement_sha`
#   but NOT the requirement text. It is recovered from spec.md at the
#   run's `branch_base_ref` and accepted only on a hash match, because
#   the working tree may have changed since admission.
# * `normalize_state` — the driver's `green` collapses in both
#   directions: a bound that was hit reads false, and a WAIVED visual
#   entry reads true though it was never verified.
# * unevaluated — an expectation with no result row has no recoverable
#   consolidated result. That is not "no verifier ran": an unwaived
#   visual skip aborts the gate before anything is written.

from __future__ import annotations

import dataclasses
import hashlib
import json
import logging
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from agentic_records.model import AgentSlot, EntityRef, Expectation, ExpectationState, Observation, Run

from . import constants as C
from .relational import runs
from .relational.db import DIALECT_POSTGRES

_log = logging.getLogger(__name__)

#: The repository this package ships in — the source of the ONE FR
#: parser. A ledger may belong to another project, so the spec text is
#: read from that project while the parser always comes from here.
_PACKAGE_REPO = Path(__file__).resolve().parents[2]
_VERIFICATION_LIB = _PACKAGE_REPO / "scripts" / "lib" / "verification-common.sh"

#: The ONLY shapes that mean "this requirement was really not met".
#: Everything else a driver might write — a bound that was hit, a run
#: that could not be bounded, `unreached`, a malformed detail, or any
#: future wording this code has never seen — normalizes to `unknown`.
#:
#: The default is deliberately conservative and the inversion matters:
#: matching "inconclusive" shapes and defaulting the rest to `not_met`
#: would mean a reword in `auto-build-loop.sh` silently turns "we could
#: not tell" into "it failed", reporting a failure that never happened.
#: Defaulting to `unknown` makes the same drift show up as missing
#: coverage instead, which is visible and harmless.
_NEGATIVE_CONFORMANCE_DETAIL = "fail"
#: The run attributes ``list_runs`` reads; a stored auto-build run without
#: one of them was not written by this module and is not listed.
_RUN_ATTRIBUTES = (
    C.AB_ATTR_FEATURE_ID, C.AB_ATTR_ATTEMPT_ID, C.AB_ATTR_RUN_FINGERPRINT,
    C.AB_ATTR_CONTRACT_FINGERPRINT, C.AB_ATTR_BRANCH_BASE_REF, C.AB_ATTR_LEDGER_PATH,
    C.AB_ATTR_LEDGER_ROOT, C.AB_ATTR_STATUS, C.AB_ATTR_EVALUATED_AT,
)

#: The driver writes `exit $rc` where $rc is a shell exit status, so a
#: leading sign is not a shape it produces; anything else falls through
#: to `unknown` rather than being read as a failure.
_EXIT_DETAIL_RE = re.compile(r"^exit\s+(\d+)$")


@dataclass(frozen=True)
class LedgerRun:
    """One run's ledger, as far as A5 reads it."""

    feature_id: str
    attempt_id: str
    ledger_path: Path
    ledger_root: str
    branch_base_ref: Optional[str]
    status: Optional[str]
    outcome: Optional[str]
    contract: dict[str, Any]
    results: dict[str, Any]
    init_event: Optional[dict[str, Any]]
    evaluated_at: Optional[str]
    sessions: tuple[tuple[str, Optional[int]], ...] = ()


@dataclass
class SkipReason:
    """A ledger directory A5 declined to store, and why. Never silent."""

    path: str
    reason: str


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _digest(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


# ── fingerprints ───────────────────────────────────────────────────────


def contract_fingerprint(contract: dict[str, Any]) -> str:
    """A digest over the frozen contract's ordered ``(fr, statement_sha)``
    pairs: what this run was required to satisfy."""
    pairs = [
        f"{v.get('fr')}\t{v.get('statement_sha')}"
        for v in verifier_set(contract)
    ]
    return _digest("\n".join(sorted(pairs)))


def run_fingerprint(run: "LedgerRun") -> Optional[str]:
    """Identity for one RUN, not one contract.

    Two runs of the same feature can share `attempt_id` (it is
    `$$-$RANDOM$RANDOM`), and if neither the spec nor the verifiers
    changed they share a contract digest too — so comparing contracts
    alone would merge two real runs and overwrite the first's results.
    This digests facts that differ between two real runs in every case
    but one: the first `init` event's timestamp and detail (which
    carries profile, branch and base), the base commit, and the
    contract digest. NOT a guarantee of uniqueness — two runs that
    collide on `attempt_id`, start in the same second, branch from the
    same commit and carry an identical contract are indistinguishable
    here. That residual is accepted rather than solved; what this does
    guarantee is that a DIFFERING run is never silently merged.

    None when the ledger has no readable `init` event: the caller skips
    such a run rather than storing it under a weaker identity.
    """
    if not run.init_event:
        return None
    parts = (
        str(run.init_event.get("ts") or ""),
        str(run.init_event.get("detail") or ""),
        str(run.branch_base_ref or ""),
        contract_fingerprint(run.contract),
    )
    if not parts[0] and not parts[1]:
        return None
    return _digest("\u0000".join(parts))


def verifier_set(contract: dict[str, Any]) -> list[dict[str, Any]]:
    entries = ((contract.get("verifiers") or {}).get("set"))
    return [e for e in entries if isinstance(e, dict)] if isinstance(entries, list) else []


# ── reading a ledger ───────────────────────────────────────────────────


def read_ledger(ledger: Path, ledger_root: str) -> tuple[Optional[LedgerRun], Optional[SkipReason]]:
    """One run, or the reason it is not storable. Never raises."""
    state = _read_json(ledger / C.LEDGER_STATE_FILE)
    if not isinstance(state, dict):
        return None, SkipReason(str(ledger), f"no readable {C.LEDGER_STATE_FILE}")
    attempt_id = state.get("attempt_id")
    feature_id = state.get("feature_id") or ledger.name
    if not isinstance(attempt_id, str) or not attempt_id:
        return None, SkipReason(str(ledger), "no attempt_id")

    contract = ((state.get("preflight") or {}).get("contract")) or {}
    if not verifier_set(contract):
        frozen = _read_json(ledger / C.LEDGER_FROZEN_CONTRACT_FILE)
        contract = frozen if isinstance(frozen, dict) else {}
    if not verifier_set(contract):
        # A refused admission never created a ledger, so this is a run
        # that was never admitted against a contract: nothing to store.
        return None, SkipReason(str(ledger), "no frozen contract")

    events = _read_events(ledger)
    init_event = next((e for e in events if e.get("event") == C.LEDGER_EVENT_INIT), None)
    gate = next(
        (e for e in reversed(events) if e.get("event") == C.LEDGER_EVENT_VERIFIER_GATE), None
    )
    results = _read_json(ledger / C.LEDGER_VERIFICATION_FILE)
    return (
        LedgerRun(
            feature_id=str(feature_id),
            attempt_id=attempt_id,
            ledger_path=ledger,
            ledger_root=ledger_root,
            branch_base_ref=_opt_str(state.get("branch_base_ref")),
            status=_opt_str(state.get("status")),
            outcome=_opt_str(state.get("outcome")),
            contract=contract,
            results=results if isinstance(results, dict) else {},
            init_event=init_event,
            # Journalled ONLY after an all-green gate: a run with any
            # failing requirement legitimately has none. Never a proxy
            # for "was this evaluated", never defaulted to ingest time.
            evaluated_at=_opt_str(gate.get("ts")) if gate else None,
            sessions=tuple(_discover_sessions(ledger)),
        ),
        None,
    )


def _read_events(ledger: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    try:
        with (ledger / C.LEDGER_EVENTS_FILE).open("r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(obj, dict):
                    out.append(obj)
    except OSError:
        return []
    return out


def _discover_sessions(ledger: Path) -> list[tuple[str, Optional[int]]]:
    """Every session id the ledger's phase results recorded, with the
    phase directory it was found under (provenance, never a key).

    The id is the driver's own — the `system`/`init` event of a
    `build-result-*.json` — not a guess from timing or project."""
    found: dict[str, Optional[int]] = {}
    for phase_dir in sorted(ledger.glob(f"{C.LEDGER_PHASE_DIR_PREFIX}*")):
        if not phase_dir.is_dir():
            continue
        try:
            phase_num: Optional[int] = int(phase_dir.name[len(C.LEDGER_PHASE_DIR_PREFIX):])
        except ValueError:
            phase_num = None
        for result in sorted(phase_dir.glob(C.LEDGER_BUILD_RESULT_GLOB)):
            payload = _read_json(result)
            events = payload if isinstance(payload, list) else [payload]
            for event in events:
                if not isinstance(event, dict):
                    continue
                sid = event.get("session_id")
                if isinstance(sid, str) and sid and sid not in found:
                    found[sid] = phase_num
    return list(found.items())


def _opt_str(value: Any) -> Optional[str]:
    return value if isinstance(value, str) and value else None


# ── the admitted statement ─────────────────────────────────────────────


def recover_statements(
    project_dir: Path, feature_id: str, branch_base_ref: Optional[str]
) -> dict[str, str]:
    """``{FR-N: statement}`` as spec.md read at ``branch_base_ref``.

    The frozen contract carries no statement text, and the working
    tree's may have changed since admission — presenting that as what
    was admitted is the history-rewriting admission exists to prevent.
    So the text is read at the run's base commit and the caller accepts
    an entry ONLY when its recomputed hash equals the frozen
    `statement_sha` (see `accept_statement`).

    The parser is `vc_extract_frs` from this package's own repository —
    the one extractor admission itself used, never a second
    implementation that could disagree with it. An unreachable commit,
    an absent file, a missing bash or a missing library all yield an
    empty mapping, and every statement is then recorded as unavailable.
    """
    if not branch_base_ref or not _VERIFICATION_LIB.is_file():
        return {}
    try:
        spec = subprocess.run(
            ["git", "-C", str(project_dir), "show",
             f"{branch_base_ref}:specs/{feature_id}/spec.md"],
            capture_output=True, text=True, timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    if spec.returncode != 0 or not spec.stdout:
        return {}
    try:
        parsed = subprocess.run(
            ["bash", "-c",
             f'source {_shell_quote(str(_VERIFICATION_LIB))} && vc_extract_frs /dev/stdin'],
            input=spec.stdout, capture_output=True, text=True, timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    if parsed.returncode != 0:
        return {}
    out: dict[str, str] = {}
    for line in parsed.stdout.splitlines():
        fr, _, statement = line.partition("\t")
        if fr and statement:
            out[fr] = statement
    return out


def statement_sha(fr: str, statement: str) -> str:
    """The admission primitive: sha256 over ``"FR-N: <statement>"``.
    Reimplemented here only as the hash of a string the bash library
    already normalized — the NORMALIZATION is never duplicated."""
    return _digest(f"{fr}: {statement}")


def accept_statement(fr: str, statement: Optional[str], frozen_sha: str) -> tuple[Optional[str], str]:
    """``(statement, source)``: the text only when it hashes to the sha
    frozen at admission, else ``(None, 'unavailable')``. A mismatch is
    not a smaller problem than an absence — it means the recovered text
    is not what was admitted."""
    if statement is None:
        return None, C.STATEMENT_SOURCE_UNAVAILABLE
    if statement_sha(fr, statement) != frozen_sha:
        return None, C.STATEMENT_SOURCE_UNAVAILABLE
    return statement[: C.EXPECTATION_STATEMENT_MAX_CHARS], C.STATEMENT_SOURCE_RECOVERED


def _shell_quote(value: str) -> str:
    return "'" + value.replace("'", "'\\''") + "'"


# ── normalization ──────────────────────────────────────────────────────


def normalize_state(
    *, kind: str, green: Optional[bool], waived: Optional[bool], detail: Optional[str]
) -> str:
    """One verifier's outcome as ``met`` / ``not_met`` / ``unknown``.

    Reads exactly three raw fields, in this order, and the order is the
    definition:

    1. ``waived`` — WAIVED IS TESTED BEFORE ``green``. The driver writes
       a waived visual entry ``green: true``, while its own comment is
       that a waived invocation is never indistinguishable from full
       verification. Waived means *not verified*, so it is ``unknown``;
       trusting ``green`` first would report it as ``met``.
    2. ``green`` true — ``met``.
    3. Otherwise ``not_met`` ONLY for a shape known to mean a real
       negative: a deterministic ``exit <nonzero>``, or a conformance or
       visual verdict of ``fail``. Everything else is ``unknown`` — a
       bound that was hit, a run that could not be bounded, a visual
       ``unreached``, a missing or malformed ``detail``, an unfamiliar
       verifier kind, and any wording a future driver invents.

    The conservative default is the point. The exit code is not stored,
    so step 3 reads prose; if this matched "inconclusive" wording and
    defaulted the rest to ``not_met``, a reword in ``auto-build-loop.sh``
    would silently report requirements as failed that were never
    judged. Defaulting to ``unknown`` turns the same drift into visible
    missing coverage instead. The raw ``green`` and ``detail`` are
    stored beside the state so the derivation stays auditable.

    An expectation with no result row at all is UNEVALUATED, which this
    function never returns: the absence of rows is the fact.
    """
    if waived:
        return C.EXPECTATION_UNKNOWN
    if green:
        return C.EXPECTATION_MET
    text = (detail or "").strip().lower()
    if kind == C.VERIFIER_KIND_DETERMINISTIC:
        match = _EXIT_DETAIL_RE.match(text)
        if match and int(match.group(1)) != 0:
            return C.EXPECTATION_NOT_MET
    elif kind in (C.VERIFIER_KIND_CONFORMANCE, C.VERIFIER_KIND_VISUAL):
        if text == _NEGATIVE_CONFORMANCE_DETAIL:
            return C.EXPECTATION_NOT_MET
    return C.EXPECTATION_UNKNOWN


def roll_up(states: list[str]) -> Optional[str]:
    """One expectation's state from its verifiers'.

    ``met`` only when every verifier is ``met`` — the driver's own rule
    (an FR is green iff all its verifiers are). ``not_met`` when any is;
    ``unknown`` when results exist and none failed but at least one
    established nothing. ``None`` means UNEVALUATED: no recoverable
    consolidated result, which is not the same as a verifier that ran
    and told us nothing.
    """
    if not states:
        return None
    if any(s == C.EXPECTATION_NOT_MET for s in states):
        return C.EXPECTATION_NOT_MET
    if any(s == C.EXPECTATION_UNKNOWN for s in states):
        return C.EXPECTATION_UNKNOWN
    return C.EXPECTATION_MET


# ── the results file ───────────────────────────────────────────────────


@dataclass
class ResultRow:
    kind: str
    verifier: Optional[str]
    green: Optional[bool]
    waived: Optional[bool]
    state: str
    detail: Optional[str]
    evidence: Optional[str]
    log_path: Optional[str]


def results_for(run: LedgerRun, fr: str) -> list[ResultRow]:
    """Every recorded verifier outcome for one requirement; empty when
    the run has no recoverable consolidated result for it."""
    entry = (run.results.get("frs") or {}).get(fr) if isinstance(run.results, dict) else None
    verifiers = (entry or {}).get("verifiers") if isinstance(entry, dict) else None
    if not isinstance(verifiers, list):
        return []
    rows: list[ResultRow] = []
    for raw in verifiers:
        if not isinstance(raw, dict):
            continue
        kind = str(raw.get("kind") or "")
        green = raw.get("green")
        waived = raw.get("waived")
        detail = raw.get("detail")
        rows.append(
            ResultRow(
                kind=kind,
                verifier=_cap(raw.get("verifier"), C.EXPECTATION_VERIFIER_MAX_CHARS),
                green=bool(green) if isinstance(green, bool) else None,
                waived=bool(waived) if isinstance(waived, bool) else None,
                state=normalize_state(
                    kind=kind,
                    green=green if isinstance(green, bool) else None,
                    waived=bool(waived) if isinstance(waived, bool) else None,
                    detail=detail if isinstance(detail, str) else None,
                ),
                detail=_cap(detail, C.EXPECTATION_DETAIL_MAX_CHARS),
                evidence=_cap(raw.get("evidence"), C.EXPECTATION_EVIDENCE_MAX_CHARS),
                log_path=_cap(raw.get("log"), C.EXPECTATION_LOG_PATH_MAX_CHARS),
            )
        )
    return rows


def _cap(value: Any, limit: int) -> Optional[str]:
    if not isinstance(value, str) or not value:
        return None
    return value[:limit]


# ── the pass ───────────────────────────────────────────────────────────


@dataclass
class IngestStats:
    """What one pass did, reported in full — a skipped run is never
    silent, and an unresolved session is a counted fact, not a gap."""

    runs_seen: int = 0
    runs_stored: int = 0
    runs_skipped: int = 0
    expectations_stored: int = 0
    results_stored: int = 0
    statements_recovered: int = 0
    statements_unavailable: int = 0
    sessions_recorded: int = 0
    sessions_resolved: int = 0
    sessions_unresolved: int = 0
    skipped: list[SkipReason] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        out = {k: v for k, v in self.__dict__.items() if k != "skipped"}
        out["skipped"] = [{"path": s.path, "reason": s.reason} for s in self.skipped]
        return out


def ingest_runs(db, ledger_root: Path, *, project_dir: Optional[Path] = None) -> IngestStats:
    """Store every storable run under ``ledger_root``'s two subdirs, read
    through the auto-build ledger source (#583) into the run tables.

    Idempotent on the run key. Three things it refuses to do: store a run
    whose identity it cannot establish (no `attempt_id`, no frozen
    contract, no `init` event — the source raises ``LedgerSkipped``);
    overwrite a stored run whose `run_fingerprint` differs from the one on
    disk (an `attempt_id` collision — reported, never merged); and invent a
    session link for a transcript the store does not hold (the slot is
    stored regardless, and `list_runs` resolves it against the sessions
    stored by then).
    """
    from .sources.auto_build import AutoBuildLedgerSource, LedgerSkipped

    stats = IngestStats()
    project = project_dir or ledger_root.parent
    source = AutoBuildLedgerSource()
    for ref in source.discover(ledger_root):
        stats.runs_seen += 1
        try:
            run, ledger_run = source.read(ref)
        except LedgerSkipped as skipped:
            stats.runs_skipped += 1
            stats.skipped.append(SkipReason(skipped.path, skipped.reason))
            continue
        if not _store_run(db, run, _entries_per_fr(ledger_run.contract), project, stats):
            stats.runs_skipped += 1
            continue
        stats.runs_stored += 1
    db.commit()
    return stats


def _entries_per_fr(contract: dict[str, Any]) -> dict[str, int]:
    """How many verifier entries the frozen contract lists for each
    requirement (one per test is the normal shape). The statement counters
    count entries, as they always have."""
    counted: dict[str, int] = {}
    for entry in verifier_set(contract):
        fr = entry.get("fr")
        if isinstance(fr, str) and isinstance(entry.get("statement_sha"), str):
            counted[fr] = counted.get(fr, 0) + 1
    return counted


def _store_run(
    db, run: Run, entries: dict[str, int], project: Path, stats: IngestStats
) -> bool:
    ledger_path = str(run.attributes[C.AB_ATTR_LEDGER_PATH])
    existing = db.query_one(
        f"SELECT id, attributes_json, ingested_at FROM {C.TBL_RUN} "
        "WHERE source_id = ? AND run_key = ?",
        (run.source_id, run.run_key),
    )
    stored_expectations: dict[str, Optional[str]] = {}
    stored_results: dict[str, int] = {}
    stored_agents: list[AgentSlot] = []
    first_ingested_at: Optional[str] = None
    if existing is not None:
        run_id, first_ingested_at = int(existing[0]), existing[2]
        stored_fingerprint = json.loads(existing[1]).get(C.AB_ATTR_RUN_FINGERPRINT)
        if stored_fingerprint != run.attributes[C.AB_ATTR_RUN_FINGERPRINT]:
            # Two different runs answering to one attempt_id. Storing the
            # second over the first would destroy its results silently.
            stats.skipped.append(
                SkipReason(
                    ledger_path,
                    f"attempt_id {run.attributes[C.AB_ATTR_ATTEMPT_ID]!r} already stored for "
                    f"{run.attributes[C.AB_ATTR_FEATURE_ID]!r} with a different "
                    "run_fingerprint; refusing to overwrite",
                )
            )
            return False
        stored_expectations = dict(db.query(
            f"SELECT expectation_id, statement FROM {C.TBL_RUN_EXPECTATION} WHERE run_ref = ?",
            (run_id,),
        ))
        stored_results = {
            eid: int(n) for eid, n in db.query(
                f"SELECT expectation_id, COUNT(*) FROM {C.TBL_OBSERVATION} "
                "WHERE run_ref = ? AND ordinal IS NOT NULL GROUP BY expectation_id", (run_id,)
            )
        }
        stored_agents = [
            AgentSlot(record=EntityRef(rtype, rsource, rkey), role=role, seq=int(seq))
            for seq, role, rtype, rsource, rkey in db.query(
                "SELECT seq, role, record_type, record_source_id, record_key "
                f"FROM {C.TBL_RUN_AGENT} WHERE run_ref = ? ORDER BY seq", (run_id,)
            )
        ]

    # Recovery shells out to `git show` plus the parser, so a rescan of
    # a large archive would pay that per run every pass. A run whose
    # statements are ALL already recovered can never gain from another
    # attempt — they are never demoted — so it is skipped.
    expected = len(run.expectations)
    already_recovered = expected > 0 and sum(
        1 for text in stored_expectations.values() if text is not None
    ) == expected
    statements: dict[str, str] = {}
    if not already_recovered:
        statements = recover_statements(
            project, run.attributes[C.AB_ATTR_FEATURE_ID],
            run.attributes[C.AB_ATTR_BRANCH_BASE_REF],
        )
    filled: list[Expectation] = []
    for expectation in run.expectations:
        text, source = accept_statement(
            expectation.id, statements.get(expectation.id), expectation.statement_digest
        )
        if already_recovered:
            # Nothing was re-read; the stored text stands and is counted
            # as held, which the preserve branch below does anyway.
            text, source = None, C.STATEMENT_SOURCE_UNAVAILABLE
        entry_count = entries.get(expectation.id, 1)
        if source == C.STATEMENT_SOURCE_RECOVERED:
            stats.statements_recovered += entry_count
        else:
            stats.statements_unavailable += entry_count
        held = stored_expectations.get(expectation.id)
        # A RECOVERED statement is never demoted to unavailable. The
        # base commit can be garbage-collected, the pass can be run
        # with the wrong --project-dir, or the parser can go missing;
        # any of those makes a later recovery fail, and overwriting
        # with NULL would erase the durable record this store exists
        # to keep. Only unavailable -> recovered, or one verified
        # recovery replaced by another.
        if source == C.STATEMENT_SOURCE_UNAVAILABLE and held is not None:
            text = held
            stats.statements_unavailable -= entry_count
            stats.statements_recovered += entry_count
        filled.append(dataclasses.replace(expectation, statement=text))
    run = dataclasses.replace(run, expectations=tuple(filled))

    new_results: dict[str, int] = {}
    for obs in run.observations:
        new_results[obs.expectation_id] = new_results.get(obs.expectation_id, 0) + 1
    stats.expectations_stored += sum(1 for e in run.expectations if e.id not in stored_expectations)
    # Results are keyed by position: only those beyond what was stored
    # are new.
    stats.results_stored += sum(
        max(0, count - stored_results.get(eid, 0)) for eid, count in new_results.items()
    )

    # A session the ledger recorded once is kept: a later scan can lose it
    # (a phase directory pruned, a build result rewritten on resume), and
    # recorded sessions only ever accumulated.
    # A session already recorded keeps the role (its phase) it was recorded
    # with: a rescan never changed an existing session's phase.
    recorded_roles = {slot.record.key: slot.role for slot in stored_agents}
    discovered = tuple(
        dataclasses.replace(slot, role=recorded_roles[slot.record.key])
        if slot.record.key in recorded_roles else slot
        for slot in run.agents
    )
    seen = {slot.record.key for slot in discovered}
    kept = [slot for slot in stored_agents if slot.record.key not in seen]
    run = dataclasses.replace(run, agents=discovered + tuple(
        dataclasses.replace(slot, seq=len(discovered) + offset)
        for offset, slot in enumerate(kept)
    ))
    run_id = runs.upsert_run(db, run)
    if first_ingested_at is not None:
        # The first ingest time stands: it orders a run that was never
        # evaluated, and a rescan must not move it.
        db.execute(
            f"UPDATE {C.TBL_RUN} SET ingested_at = ? WHERE id = ?", (first_ingested_at, run_id)
        )
    stored_keys = {slot.record.key for slot in stored_agents}
    for slot in discovered:
        resolved = _session_ref(db, slot) is not None
        stats.sessions_resolved += resolved
        stats.sessions_unresolved += not resolved
        stats.sessions_recorded += slot.record.key not in stored_keys
    return True


def _session_ref(db, slot: AgentSlot) -> Optional[int]:
    """The stored session a slot's record is, or None when the store does
    not hold that transcript (yet)."""
    match = db.query_one(
        "SELECT id FROM copilot_session WHERE copilot = ? AND session_id = ?",
        (slot.record.source_id, slot.record.key),
    )
    return None if match is None else int(match[0])


# ── reading ────────────────────────────────────────────────────────────


def list_runs(
    db, *, feature_id: Optional[str] = None, attempt_id: Optional[str] = None,
    limit: Optional[int] = 50,
) -> list[dict[str, Any]]:
    """Stored runs with their expectations, results and coverage.

    Every figure a caller needs to judge how much of a run was actually
    established is here: `unknown` and `unevaluated` are counted
    separately and are in neither side of `rate`, which is exactly
    `met / evaluated` and None when nothing was evaluated (never 0.0).

    ``limit=None`` returns EVERY stored run, with no cap. An aggregate
    defined over all runs must ask for all of them: a cap there would
    drop later runs out of the row totals AND out of the exclusion
    counters, so the omission would not even show up as missing
    coverage. The HTTP and MCP surfaces keep an explicit, bounded limit
    — they page for a reader, not for a total.

    Most recently evaluated first (a run that was never evaluated by
    when it was ingested), the newest stored first among equals. The
    order is applied here because `evaluated_at` is an attribute of the
    stored run, not a column.

    A stored run this module did not write is not listed and is not an
    error: each one is logged once per call, by row id and reason only.
    """
    candidates = []
    for run_id, attributes_json, ingested_at in db.query(
        f"SELECT id, attributes_json, ingested_at FROM {C.TBL_RUN} WHERE source_id = ?",
        (C.SOURCE_AUTO_BUILD,),
    ):
        attributes = json.loads(attributes_json)
        missing = [key for key in _RUN_ATTRIBUTES if key not in attributes]
        if missing:
            _log.warning("expectations: the run row %s is not listed (missing attributes: %s)",
                         run_id, ", ".join(missing))
            continue
        if feature_id and attributes.get(C.AB_ATTR_FEATURE_ID) != feature_id:
            continue
        if attempt_id and attributes.get(C.AB_ATTR_ATTEMPT_ID) != attempt_id:
            continue
        candidates.append((
            attributes.get(C.AB_ATTR_EVALUATED_AT) or ingested_at or "", int(run_id),
            ingested_at,
        ))
    candidates.sort(reverse=True)
    if limit is not None:
        candidates = candidates[: int(limit)]
    out: list[dict[str, Any]] = []
    for _, run_id, ingested_at in candidates:
        run = runs.load_run(db, run_id)
        try:
            expectations = _expectations_for_run(run)
        except (KeyError, AttributeError) as exc:  # an observation this module did not write
            _log.warning("expectations: the run row %s is not listed (unreadable observation: %s)",
                         run_id, type(exc).__name__)
            continue
        out.append({
            "feature_id": run.attributes[C.AB_ATTR_FEATURE_ID],
            "attempt_id": run.attributes[C.AB_ATTR_ATTEMPT_ID],
            "run_fingerprint": run.attributes[C.AB_ATTR_RUN_FINGERPRINT],
            "contract_fingerprint": run.attributes[C.AB_ATTR_CONTRACT_FINGERPRINT],
            "branch_base_ref": run.attributes[C.AB_ATTR_BRANCH_BASE_REF],
            "ledger_path": run.attributes[C.AB_ATTR_LEDGER_PATH],
            "ledger_root": run.attributes[C.AB_ATTR_LEDGER_ROOT],
            "status": run.attributes[C.AB_ATTR_STATUS],
            "outcome": run.outcome,
            "evaluated_at": run.attributes[C.AB_ATTR_EVALUATED_AT],
            "ingested_at": ingested_at,
            "expectations": expectations,
            "sessions": _sessions_for_run(db, run),
            **summarize(expectations),
        })
    return out


def _result_of(obs: Observation) -> dict[str, Any]:
    """One verifier result as `list_runs` has always shown it. The
    waived state reads back as `unknown` beside `waived: true` — what the
    value was before runs carried it (plan D37)."""
    state = obs.state.value
    return {
        "kind": obs.name[len(C.OBS_VERIFIER_PREFIX):],
        "verifier": obs.attributes[C.AB_OBS_ATTR_VERIFIER],
        "green": obs.value,
        "waived": obs.attributes[C.AB_OBS_ATTR_WAIVED],
        "state": C.EXPECTATION_UNKNOWN if obs.state is ExpectationState.WAIVED else state,
        "detail": obs.attributes[C.AB_OBS_ATTR_DETAIL],
        "evidence": obs.attributes[C.AB_OBS_ATTR_EVIDENCE],
        "log_path": None if obs.evidence is None else obs.evidence.path,
    }


def _expectations_for_run(run: Run) -> list[dict[str, Any]]:
    verifier_results: dict[str, list[Observation]] = {}
    for obs in run.observations:
        if obs.expectation_id is not None and obs.name.startswith(C.OBS_VERIFIER_PREFIX):
            verifier_results.setdefault(obs.expectation_id, []).append(obs)
    out: list[dict[str, Any]] = []
    for expectation in sorted(run.expectations, key=lambda e: e.id):
        results = [
            _result_of(obs) for obs in sorted(
                verifier_results.get(expectation.id, []),
                key=lambda o: o.attributes[C.AB_OBS_ATTR_ORDINAL],
            )
        ]
        out.append({
            "fr": expectation.id, "statement_sha": expectation.statement_digest,
            "statement": expectation.statement,
            "statement_source": (
                C.STATEMENT_SOURCE_UNAVAILABLE if expectation.statement is None
                else C.STATEMENT_SOURCE_RECOVERED
            ),
            "verifier_count": len(results),
            # None = UNEVALUATED: no recoverable consolidated result.
            "state": roll_up([r["state"] for r in results]),
            "results": results,
        })
    return out


def _sessions_for_run(db, run: Run) -> list[dict[str, Any]]:
    sessions = []
    for slot in run.agents:
        role = slot.role or ""
        phase = role[len(C.LEDGER_PHASE_DIR_PREFIX):] if role.startswith(C.LEDGER_PHASE_DIR_PREFIX) else None
        sessions.append({
            "copilot": slot.record.source_id, "session_id": slot.record.key,
            "session_ref": _session_ref(db, slot),
            "phase_num": None if phase is None else int(phase),
        })
    # Phase order, then session id; a session with no phase sorts where
    # the store's own NULL ordering put it (first on SQLite, last on
    # Postgres), as `ORDER BY phase_num, session_id` always answered.
    none_last = db.dialect == DIALECT_POSTGRES
    sessions.sort(key=lambda s: (
        (s["phase_num"] is None) if none_last else (s["phase_num"] is not None),
        s["phase_num"] or 0, s["session_id"],
    ))
    return sessions


def summarize(expectations: list[dict[str, Any]]) -> dict[str, Any]:
    """Counts and the rate for one run's expectations.

    `rate` is exactly met / evaluated over the states `met` and
    `not_met`; `unknown` and `unevaluated` are in NEITHER side and are
    reported beside it, so the gap between what was required and what
    was established stays visible. None — never 0.0 — when nothing was
    evaluated."""
    states = [e["state"] for e in expectations]
    met = sum(1 for s in states if s == C.EXPECTATION_MET)
    not_met = sum(1 for s in states if s == C.EXPECTATION_NOT_MET)
    unknown = sum(1 for s in states if s == C.EXPECTATION_UNKNOWN)
    unevaluated = sum(1 for s in states if s is None)
    evaluated = met + not_met
    return {
        "expectations_total": len(states),
        "expectations_met": met,
        "expectations_not_met": not_met,
        "expectations_evaluated": evaluated,
        "expectations_unknown": unknown,
        "expectations_unevaluated": unevaluated,
        "rate": (met / evaluated) if evaluated else None,
    }
