# session_analytics.relational.store — idempotent session persistence.
#
# Idempotency (AC): the natural key is ``(copilot, session_id)``. A session
# upsert is INSERT … ON CONFLICT DO UPDATE RETURNING id; its children
# (turns, tool calls/results, file access, errors, heuristic labels, kpi)
# are delete-then-reinsert scoped to that session id inside one transaction.
# Re-ingesting an unchanged session converges to the identical row set; a
# re-ingested-and-grown session converges to the correct larger set — never
# duplicated, never orphaned.
#
# file_access and copilot_error are DERIVED here from each turn's tool calls
# (the adapter stays format-focused; derivation lives in one place).

from __future__ import annotations

import json
import logging
from typing import Any, Iterable, Mapping, Optional

from agentic_records import compat, vocab
from agentic_records.model import AgentRecord, Step, StepType, to_dict

from .. import constants as C
from ..config import PricingConfig
from ..contracts import RawSession, RawTurn
from ..cost import UnpricedStats, compute_turn_cost
from ..ingest import redaction
from ..normalize import files as files_norm
from ..normalize import tool_names
from .db import Database

_log = logging.getLogger(__name__)

# Normalized tool id → file access type.
_ACCESS_BY_TOOL = {
    "file_read": C.ACCESS_READ,
    "file_search": C.ACCESS_READ,
    "file_write": C.ACCESS_WRITE,
    "file_edit": C.ACCESS_WRITE,
}

# A tool result's reported outcome → copilot_tool_result.status.
_RESULT_STATUS = {
    True: C.STATUS_ERROR,
    False: C.STATUS_SUCCESS,
    None: C.STATUS_COMPLETED,
}


# Module-level so the dialect test exercises the REAL statement, not a copy
# (PR #188 review B-9).
UPSERT_DEVELOPER_SQL = """
    INSERT INTO developer (developer_id, display_name)
    VALUES (?, ?)
    ON CONFLICT (developer_id) DO UPDATE SET
        display_name=COALESCE(excluded.display_name, developer.display_name)
    RETURNING id
"""


def upsert_developer(
    db: Database,
    developer_id: str,
    display_name: Optional[str] = None,
) -> int:
    """Idempotently register a developer (E1 registry; Slice B1, #187).

    First code path that WRITES the ``developer`` table. ``display_name``
    only ever fills in or updates to a non-NULL value — an upsert without
    one never erases an existing name. Returns the row id.
    """
    return db.insert_returning_id(
        UPSERT_DEVELOPER_SQL, (developer_id, display_name)
    )


def upsert_session(
    db: Database,
    raw: RawSession,
    *,
    developer_id: str = C.DEFAULT_DEVELOPER_ID,
    redaction_mode: str = C.REDACT_CODE,
    pricing: Optional[PricingConfig] = None,
    unpriced: Optional[UnpricedStats] = None,
    commit: bool = True,
) -> int:
    """Idempotently persist ``raw`` and its children. Returns the session id.

    Commits on success unless ``commit`` is False, which leaves the commit
    to the caller so that more rows can join the same transaction.

    ``pricing`` is the E5 price table (``None`` — the default — leaves every
    turn's ``cost_usd`` NULL, matching pre-E5 behavior). When given, a turn
    whose model isn't in the table also stays NULL but is tallied in
    ``unpriced`` when the caller passes one (for end-of-ingest reporting).
    """
    turn_count = len(raw.turns)
    tool_call_count = sum(len(t.tool_calls) for t in raw.turns)
    error_count = sum(
        1 for t in raw.turns for tc in t.tool_calls if tc.result_is_error
    )
    duration = _duration_seconds(raw.started_at, raw.ended_at)
    content_redacted = redaction.content_is_redacted(redaction_mode)

    session_id = _upsert_session_row(
        db,
        raw,
        developer_id=developer_id,
        redaction_mode=redaction_mode,
        content_redacted=content_redacted,
        turn_count=turn_count,
        tool_call_count=tool_call_count,
        error_count=error_count,
        duration=duration,
    )

    _delete_children(db, session_id)

    for turn in raw.turns:
        _insert_turn_tree(db, session_id, turn, redaction_mode, pricing, unpriced)

    if commit:
        db.commit()
    return session_id


def resolve_selection(
    db: Database, refs: Iterable[str]
) -> tuple[list[int], list[str]]:
    """Map selected copilot session ids to store ids, and report misses.

    Returns ``(ids, missing)``. A non-empty ref set with no ids is a
    REFUSAL for the caller — never "the whole store". A scoped run that
    silently widens would spend model calls on everything the user
    explicitly did not select.
    """
    unique = list(dict.fromkeys(r for r in refs if r))
    if not unique:
        return [], []
    marks = ",".join("?" for _ in unique)
    rows = db.query(
        f"SELECT session_id, id FROM copilot_session "
        f"WHERE session_id IN ({marks})",
        tuple(unique),
    )
    by_ref = {str(r[0]): int(r[1]) for r in rows}
    ids = sorted(by_ref[r] for r in unique if r in by_ref)
    missing = [r for r in unique if r not in by_ref]
    return ids, missing


def resolve_session_refs(db: Database, refs: Iterable[str]) -> list[int]:
    """The store ids only; see ``resolve_selection`` for the misses."""
    return resolve_selection(db, refs)[0]


# ── session metadata (FU-1) ─────────────────────────────────────────────

# Per-value length cap (bounded, like every other stored string).
_MAX_METADATA_VALUE = 4096
_MAX_METADATA_KEY = 100


def upsert_session_metadata(
    db: Database, session_id: int, metadata: Optional[Mapping[str, Any]]
) -> None:
    """Adapter-neutral persistence of ``RawSession.metadata`` (FU-1).

    FULL REPLACEMENT per session (delete-then-insert), so a key omitted by a
    later re-ingest leaves no stale row. A plain string is stored verbatim
    (``value_json = FALSE``, clean to query); anything else is ``json.dumps``'d
    (``value_json = TRUE``, consumers ``json.loads``). Values are bounded to
    ``_MAX_METADATA_VALUE``.

    Redaction boundary: adapters neutralize/redact metadata BEFORE it reaches the
    store; this bounds + persists it — it is NOT a second redaction engine. Does
    not commit (caller-owned transaction).
    """
    db.execute(
        f"DELETE FROM {C.TBL_SESSION_METADATA} WHERE session_id = ?", (session_id,)
    )
    if not metadata:
        return
    for key, val in metadata.items():
        if isinstance(val, str):
            # A truncated string is still a valid string (value_json=false).
            value, is_json = val[:_MAX_METADATA_VALUE], False
        else:
            value, is_json = json.dumps(val, sort_keys=True), True
            if len(value) > _MAX_METADATA_VALUE:
                # Never store a blindly-sliced JSON blob (it would be unparsable
                # while value_json=true). Replace with a VALID truncated envelope
                # so consumers can always json.loads it.
                value = json.dumps({"_truncated": True, "bytes": len(value)})
        db.execute(
            f"INSERT INTO {C.TBL_SESSION_METADATA} "
            "(session_id, key, value, value_json) VALUES (?, ?, ?, ?)",
            (session_id, str(key)[:_MAX_METADATA_KEY], value, is_json),
        )


# ── session row ────────────────────────────────────────────────────────


def _upsert_session_row(
    db: Database,
    raw: RawSession,
    *,
    developer_id: str,
    redaction_mode: str,
    content_redacted: bool,
    turn_count: int,
    tool_call_count: int,
    error_count: int,
    duration: Optional[int],
) -> int:
    sql = """
        INSERT INTO copilot_session
            (copilot, session_id, project_path, model, agent_profile, phase,
             developer_id, turn_count, tool_call_count, error_count,
             started_at, ended_at, duration_seconds,
             redaction_mode, content_redacted, source,
             cli_version, cct_version, cct_sha, instructions_digest,
             providers_digest, harness_mixed)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'local', ?, ?, ?, ?, ?, ?)
        ON CONFLICT (copilot, session_id) DO UPDATE SET
            project_path=excluded.project_path,
            model=excluded.model,
            agent_profile=excluded.agent_profile,
            phase=excluded.phase,
            developer_id=excluded.developer_id,
            turn_count=excluded.turn_count,
            tool_call_count=excluded.tool_call_count,
            error_count=excluded.error_count,
            started_at=excluded.started_at,
            ended_at=excluded.ended_at,
            duration_seconds=excluded.duration_seconds,
            redaction_mode=excluded.redaction_mode,
            content_redacted=excluded.content_redacted,
            cli_version=COALESCE(copilot_session.cli_version, excluded.cli_version),
            cct_version=COALESCE(copilot_session.cct_version, excluded.cct_version),
            cct_sha=COALESCE(copilot_session.cct_sha, excluded.cct_sha),
            instructions_digest=COALESCE(copilot_session.instructions_digest, excluded.instructions_digest),
            providers_digest=COALESCE(copilot_session.providers_digest, excluded.providers_digest),
            harness_mixed=CASE
                WHEN copilot_session.harness_mixed THEN copilot_session.harness_mixed
                WHEN excluded.harness_mixed THEN excluded.harness_mixed
                WHEN (copilot_session.cli_version IS NOT NULL AND excluded.cli_version IS NOT NULL
                      AND copilot_session.cli_version <> excluded.cli_version)
                  OR (copilot_session.cct_version IS NOT NULL AND excluded.cct_version IS NOT NULL
                      AND copilot_session.cct_version <> excluded.cct_version)
                  OR (copilot_session.cct_sha IS NOT NULL AND excluded.cct_sha IS NOT NULL
                      AND copilot_session.cct_sha <> excluded.cct_sha)
                  OR (copilot_session.instructions_digest IS NOT NULL AND excluded.instructions_digest IS NOT NULL
                      AND copilot_session.instructions_digest <> excluded.instructions_digest)
                  OR (copilot_session.providers_digest IS NOT NULL AND excluded.providers_digest IS NOT NULL
                      AND copilot_session.providers_digest <> excluded.providers_digest)
                  THEN TRUE
                ELSE COALESCE(excluded.harness_mixed, copilot_session.harness_mixed) END
        RETURNING id
    """
    # #371 A4: the stamp is a session-time fact, and the STORE is where
    # the earliest one lives once ingested. On re-ingest a fact already
    # stored is kept — never replaced by the incoming value and never by
    # NULL — so a ledger that was pruned, rotated or redirected to one
    # holding only a later line cannot relabel the session; an incoming
    # value that differs from the stored one marks the session mixed
    # (the same rule the ledger reader applies between lines), and
    # mixed, once true, stays true. A NULL already stored is filled by
    # an incoming value: a line that arrived after the first ingest.
    h = raw.harness
    return db.insert_returning_id(
        sql,
        (
            raw.copilot,
            raw.native_session_id,
            raw.project_path,
            raw.model,
            raw.agent_profile,
            raw.phase,
            developer_id,
            turn_count,
            tool_call_count,
            error_count,
            raw.started_at,
            raw.ended_at,
            duration,
            redaction_mode,
            content_redacted,
            h.cli_version if h else None,
            h.cct_version if h else None,
            h.cct_sha if h else None,
            h.instructions_digest if h else None,
            h.providers_digest if h else None,
            h.mixed if h else None,
        ),
    )


# ── child deletion (dependency order) ──────────────────────────────────


def _delete_children(db: Database, session_id: int) -> None:
    # Delete in strict dependency order (referrers before referents) so the
    # SQLite FK enforcement (PRAGMA foreign_keys=ON) and Postgres both accept
    # it. file_access + error reference tool_call, so they go before it.
    turn_subq = "SELECT id FROM copilot_turn WHERE session_id = ?"
    tcall_subq = f"SELECT id FROM copilot_tool_call WHERE turn_id IN ({turn_subq})"
    db.execute(f"DELETE FROM {C.TBL_AGENT_STEP} WHERE session_ref = ?", (session_id,))
    db.execute(
        f"DELETE FROM heuristic_label WHERE turn_id IN ({turn_subq})", (session_id,)
    )
    db.execute(
        f"DELETE FROM {C.TBL_HEURISTIC_CLAIM_LABEL} WHERE turn_id IN ({turn_subq})", (session_id,)
    )
    db.execute(
        f"DELETE FROM copilot_tool_result WHERE tool_call_id IN ({tcall_subq})",
        (session_id,),
    )
    db.execute("DELETE FROM copilot_file_access WHERE session_id = ?", (session_id,))
    db.execute("DELETE FROM copilot_error WHERE session_id = ?", (session_id,))
    db.execute(
        f"DELETE FROM copilot_tool_call WHERE turn_id IN ({turn_subq})", (session_id,)
    )
    db.execute("DELETE FROM session_kpi WHERE session_id = ?", (session_id,))
    db.execute(f"DELETE FROM {C.TBL_SESSION_ACTIVITY} WHERE session_id = ?", (session_id,))
    db.execute("DELETE FROM copilot_turn WHERE session_id = ?", (session_id,))


# ── child insertion ────────────────────────────────────────────────────


def _insert_turn_tree(
    db: Database,
    session_id: int,
    turn: RawTurn,
    redaction_mode: str,
    pricing: Optional[PricingConfig] = None,
    unpriced: Optional[UnpricedStats] = None,
) -> None:
    preview = redaction.redact_text(turn.text, redaction_mode)[: C.CONTENT_PREVIEW_CHARS]
    cost = compute_turn_cost(
        pricing,
        turn.model,
        tokens_input=turn.tokens_input,
        tokens_output=turn.tokens_output,
        cache_read_tokens=turn.cache_read_tokens,
        cache_write_tokens=turn.cache_write_tokens,
        unpriced=unpriced,
    )
    turn_id = db.insert_returning_id(
        """
        INSERT INTO copilot_turn
            (session_id, sequence_num, role, content_preview, content_length,
             has_tool_use, uuid, parent_uuid, is_sidechain, slash_command,
             tokens_input, tokens_output, cache_read_tokens, cache_write_tokens,
             model, cost_usd, cost_price_version, timestamp)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        RETURNING id
        """,
        (
            session_id,
            turn.sequence_num,
            turn.role,
            preview,
            turn.content_length,
            bool(turn.tool_calls),
            turn.uuid,
            turn.parent_uuid,
            turn.is_sidechain,
            turn.slash_command,
            turn.tokens_input,
            turn.tokens_output,
            turn.cache_read_tokens,
            turn.cache_write_tokens,
            turn.model,
            cost.cost_usd,
            cost.price_version,
            turn.timestamp,
        ),
    )

    for tc in turn.tool_calls:
        norm = tool_names.normalize(tc.name_raw)
        input_preview = redaction.redact_tool_input(tc.input_obj, redaction_mode)
        tool_call_id = db.insert_returning_id(
            """
            INSERT INTO copilot_tool_call
                (turn_id, tool_use_id, tool_name, tool_name_raw, input_preview,
                 sequence_num)
            VALUES (?, ?, ?, ?, ?, ?)
            RETURNING id
            """,
            (turn_id, tc.tool_use_id, norm, tc.name_raw, input_preview, tc.sequence_num),
        )

        if tc.result_is_error is not None or tc.result_text is not None:
            # None is an outcome that was not reported (#583 defect 2): the
            # row is kept with is_error NULL, never invented as a success.
            status = _RESULT_STATUS[tc.result_is_error]
            db.execute(
                """
                INSERT INTO copilot_tool_result
                    (tool_call_id, status, is_error, output_length, error_message,
                     completed_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    tool_call_id,
                    status,
                    tc.result_is_error,
                    len(tc.result_text or "") if tc.result_text is not None else None,
                    # Tool output is redacted before storage (privacy AC) — raw
                    # output can carry secrets/file contents. True length is
                    # kept above as separate metadata.
                    redaction.redact_result(tc.result_text, redaction_mode, limit=1000)
                    if tc.result_is_error
                    else None,
                    tc.result_timestamp,
                ),
            )

        # Derived: file access.
        path = files_norm.path_from_input(tc.input_obj)
        if path:
            db.execute(
                """
                INSERT INTO copilot_file_access
                    (session_id, turn_id, tool_call_id, file_path, access_type,
                     language)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    turn_id,
                    tool_call_id,
                    path[:1000],
                    _ACCESS_BY_TOOL.get(norm),
                    files_norm.language_for(path),
                ),
            )

        # Derived: error. Both the message and the derived error_type pass
        # through redaction so neither leaks raw content under code/
        # metadata-only modes (error_type keeps only a recognized exception
        # class for grouping; everything else collapses to "redacted").
        if tc.result_is_error:
            raw = tc.result_text or ""
            db.execute(
                """
                INSERT INTO copilot_error
                    (session_id, turn_id, tool_call_id, error_type, error_message,
                     tool_name, is_recovered)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    turn_id,
                    tool_call_id,
                    redaction.safe_error_type(raw, redaction_mode),
                    redaction.redact_result(raw, redaction_mode),
                    norm,
                    False,
                ),
            )


# ── record contract: agent_record + agent_step (#583) ──────────────────

# Steps whose text is a turn's visible text (redact_text); any other step
# text (permission questions, errors) is redacted as tool output (plan D24).
_TURN_TEXT_STEP_TYPES = frozenset(
    {StepType.PROMPT, StepType.HUMAN_INPUT, StepType.MESSAGE, StepType.THOUGHT}
)

UPSERT_AGENT_RECORD_SQL = f"""
    INSERT INTO {C.TBL_AGENT_RECORD}
        (session_ref, kind, kind_basis, driver, role, agent, effort, engine,
         status, stop_reason, run_key, capabilities_json, usage_json,
         harness_json, artifacts_json, lineage_json, attributes_json)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    ON CONFLICT (session_ref) DO UPDATE SET
        kind=excluded.kind,
        kind_basis=excluded.kind_basis,
        driver=excluded.driver,
        role=excluded.role,
        agent=excluded.agent,
        effort=excluded.effort,
        engine=excluded.engine,
        status=excluded.status,
        stop_reason=excluded.stop_reason,
        run_key=excluded.run_key,
        capabilities_json=excluded.capabilities_json,
        usage_json=excluded.usage_json,
        harness_json=excluded.harness_json,
        artifacts_json=excluded.artifacts_json,
        lineage_json=excluded.lineage_json,
        attributes_json=excluded.attributes_json
"""

INSERT_AGENT_STEP_SQL = f"""
    INSERT INTO {C.TBL_AGENT_STEP}
        (session_ref, seq, step_type, actor, ts, ts_basis, text,
         tool_name_raw, tool_name, call_id, input, output, exit_status,
         is_error, duration_ms, parent_seq, turn_seq, usage_json,
         attributes_json)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


def _json_or_none(value: Any) -> Optional[str]:
    return None if value is None else json.dumps(to_dict(value), sort_keys=True)


def _redacted_attribute(value: Any, mode: str) -> Any:
    if value is None or isinstance(value, (bool, int, float)) or mode == C.REDACT_NONE:
        return value
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True, default=str)
    return redaction.redact_text(text, mode)


def _redacted_attributes(attributes: Mapping[str, Any], mode: str, *, keep_compat: bool) -> str:
    """Attributes as JSON, every string value through ``redact_text`` and
    every other non-scalar value through it as its JSON text.
    ``compat.`` keys are left out of the record's own attributes: their
    content is already in copilot_session and its metadata."""
    out = {
        str(key): _redacted_attribute(value, mode)
        for key, value in attributes.items()
        if keep_compat or not str(key).startswith(compat.COMPAT_PREFIX)
    }
    return json.dumps(out, sort_keys=True)


def _step_input(step: Step, mode: str) -> Optional[str]:
    if step.input is None:
        return None
    if mode == C.REDACT_NONE:
        # The whole input, as JSON, so a reader can parse it back.
        return json.dumps(step.input, sort_keys=True, ensure_ascii=False, default=str)
    return redaction.redact_tool_input(step.input, mode)


def _step_text(step: Step, mode: str) -> Optional[str]:
    if step.text is None:
        return None
    if step.type in _TURN_TEXT_STEP_TYPES:
        return redaction.redact_text(step.text, mode)
    return redaction.redact_result(step.text, mode)


def turn_seqs(record: AgentRecord) -> dict[int, int]:
    """Step seq → the ``copilot_turn.sequence_num`` it was written under,
    for every step the Studio rule puts in a turn. A legacy record's turn
    steps carry their own ``compat.sequence_num``; a native record's turns
    are numbered in ``compat.group_turns`` order, as ``to_raw_session``
    numbers them."""
    out: dict[int, int] = {}
    if compat.ATTR_METADATA_JSON in record.attributes:
        for step in record.steps:
            if compat.ATTR_ROLE in step.attributes:
                out[step.seq] = int(step.attributes[compat.ATTR_SEQUENCE_NUM])
            elif step.type in (StepType.TOOL_CALL, StepType.TOOL_RESULT):
                if step.parent_seq in out:
                    out[step.seq] = out[step.parent_seq]
        return out
    for index, group in enumerate(compat.group_turns(record)):
        if group.step is not None:
            out[group.step.seq] = index
        for call, result in group.tools:
            out[call.seq] = index
            if result is not None:
                out[result.seq] = index
    return out


def upsert_agent_record(
    db: Database, session_pk: int, record: AgentRecord, redaction_mode: str
) -> None:
    """Persist ``record`` as its ``agent_record`` row and one ``agent_step``
    row per step, for the session row ``session_pk``.

    Rule 7: everything is redacted under ``redaction_mode`` before it is
    written (plan D24) and the stored capabilities are recomputed after
    redaction (``redaction.capabilities_after``). ``kind_basis``,
    ``status`` and ``stop_reason`` are the source's own words (rule 4).
    Idempotent: the record row is upserted, the step rows deleted and
    re-inserted. Does not commit (caller-owned transaction).
    """
    capabilities = redaction.capabilities_after(record.capabilities, redaction_mode)
    db.execute(
        UPSERT_AGENT_RECORD_SQL,
        (
            session_pk,
            record.kind.value,
            record.kind_basis,
            record.driver.value,
            record.role,
            record.agent,
            record.effort,
            record.engine,
            record.status,
            record.stop_reason,
            record.run_key,
            json.dumps(to_dict(capabilities), sort_keys=True),
            _json_or_none(record.usage),
            _json_or_none(record.harness),
            json.dumps([to_dict(a) for a in record.artifacts], sort_keys=True),
            json.dumps([to_dict(link) for link in record.lineage], sort_keys=True),
            _redacted_attributes(record.attributes, redaction_mode, keep_compat=False),
        ),
    )
    db.execute(f"DELETE FROM {C.TBL_AGENT_STEP} WHERE session_ref = ?", (session_pk,))
    turns = turn_seqs(record)
    for step in record.steps:
        db.execute(
            INSERT_AGENT_STEP_SQL,
            (
                session_pk,
                step.seq,
                step.type.value,
                step.actor.value,
                step.ts,
                step.ts_basis.value,
                _step_text(step, redaction_mode),
                step.tool_name_raw,
                vocab.canonical_tool_name(step.tool_name_raw) if step.tool_name_raw else None,
                step.call_id,
                _step_input(step, redaction_mode),
                redaction.redact_result(step.output, redaction_mode),
                step.exit_status,
                step.is_error,
                step.duration_ms,
                step.parent_seq,
                turns.get(step.seq),
                _json_or_none(step.usage),
                _redacted_attributes(step.attributes, redaction_mode, keep_compat=True),
            ),
        )


# ── helpers ────────────────────────────────────────────────────────────


def link_benchmark_run(db: Database, copilot: str, session_id: str, run_dir: str) -> bool:
    """E9 (#91): stamp ``benchmark_run_dir`` on the matching session row.

    A parameterized, idempotent UPDATE on the natural key ``(copilot,
    session_id)`` — no value is ever string-interpolated into the SQL.
    Re-running with the same ``run_dir`` sets the identical value (idempotent
    by construction). Returns whether a row was affected: ``False`` means no
    session with that ``(copilot, session_id)`` exists yet (counted as
    ``unmatched`` by the caller — see ``correlate.correlate_links``).

    Transaction ownership (E9 outcomes, #92 / FR-4): this does NOT commit —
    the caller owns the transaction and commits once per scan (``_cmd_
    correlate``), not once per record.
    """
    cur = db.execute(
        f"UPDATE copilot_session SET {C.COL_BENCHMARK_RUN_DIR} = ? "
        "WHERE copilot = ? AND session_id = ?",
        (run_dir, copilot, session_id),
    )
    return cur.rowcount > 0


def upsert_benchmark_result(
    db: Database,
    run_dir: str,
    score,  # correlate.Score (duck-typed to avoid a store→correlate import)
    *,
    copilot: Optional[str] = None,
    session_id: Optional[str] = None,
    ingested_at: Optional[str] = None,
) -> None:
    """E9 outcomes (#92): upsert one attempt's outcome row.

    Keyed by ``UNIQUE(run_dir)`` (D-upsert-key — the same resolve()d attempt
    dir the link stamps); re-running a scan updates the row in place, never
    duplicates it. ``session_ref`` is resolved here via the SAME
    ``(copilot, session_id)`` equi-join the link uses — NULL when either part
    is absent (organic / out-of-scope-backend / unmatched attempts). Fully
    parameterized; does NOT commit (caller-owned transaction, FR-4).
    """
    session_ref = None
    if copilot and session_id:
        row = db.query_one(
            "SELECT id FROM copilot_session WHERE copilot = ? AND session_id = ?",
            (copilot, session_id),
        )
        session_ref = row[0] if row else None
    db.execute(
        f"""
        INSERT INTO {C.TBL_BENCHMARK_RESULT}
            (run_dir, benchmark_id, task_id, backend_id, run_id, attempt,
             result, tests_passed, lint_passed, typecheck_passed,
             elapsed_seconds, files_changed, lines_added, lines_removed,
             session_ref, ingested_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (run_dir) DO UPDATE SET
            benchmark_id=excluded.benchmark_id,
            task_id=excluded.task_id,
            backend_id=excluded.backend_id,
            run_id=excluded.run_id,
            attempt=excluded.attempt,
            result=excluded.result,
            tests_passed=excluded.tests_passed,
            lint_passed=excluded.lint_passed,
            typecheck_passed=excluded.typecheck_passed,
            elapsed_seconds=excluded.elapsed_seconds,
            files_changed=excluded.files_changed,
            lines_added=excluded.lines_added,
            lines_removed=excluded.lines_removed,
            session_ref=excluded.session_ref,
            ingested_at=excluded.ingested_at
        """,
        (
            run_dir,
            score.benchmark_id,
            score.task_id,
            score.backend_id,
            score.run_id,
            score.attempt,
            score.result,
            score.tests_passed,
            score.lint_passed,
            score.typecheck_passed,
            score.elapsed_seconds,
            score.files_changed,
            score.lines_added,
            score.lines_removed,
            session_ref,
            ingested_at,
        ),
    )


def upsert_trace_document(
    db: Database,
    *,
    session_ref: int,
    sequence_num: int,
    source_kind: str,
    content: Optional[str],
    content_hash: Optional[str],
    source_path: Optional[str],
    redaction_mode: str,
    archived_at: Optional[str],
) -> None:
    """E10 Slice A (#98): upsert one archived (REDACTED) trace row.

    ``content`` MUST already have passed ``redact_text`` — this helper never
    redacts and callers never bypass it (`archive.py` is the only writer).
    Anchored by (session_ref, sequence_num) — NOT a copilot_turn.id FK,
    which re-ingest would invalidate (see the DDL note). Keyed by
    UNIQUE(session_ref, sequence_num, source_kind); re-archiving updates in
    place. Fully parameterized; does NOT commit (caller-owned transaction,
    the settled #92 convention).
    """
    db.execute(
        f"""
        INSERT INTO {C.TBL_TRACE_DOCUMENT}
            (session_ref, sequence_num, source_kind, content, content_hash,
             source_path, redaction_mode, archived_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (session_ref, sequence_num, source_kind) DO UPDATE SET
            content=excluded.content,
            content_hash=excluded.content_hash,
            source_path=excluded.source_path,
            redaction_mode=excluded.redaction_mode,
            archived_at=excluded.archived_at
        """,
        (
            session_ref,
            sequence_num,
            source_kind,
            content,
            content_hash,
            source_path,
            redaction_mode,
            archived_at,
        ),
    )


def _duration_seconds(started_at: Optional[str], ended_at: Optional[str]) -> Optional[int]:
    if not started_at or not ended_at:
        return None
    from datetime import datetime

    try:
        a = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
        b = datetime.fromisoformat(ended_at.replace("Z", "+00:00"))
    except ValueError:
        return None
    delta = (b - a).total_seconds()
    return int(delta) if delta >= 0 else None
