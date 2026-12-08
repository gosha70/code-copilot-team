# session_analytics.judge.evaluations — judge output as Evaluations (#583, FR-21).
#
# The stored heuristic_label and session_analysis rows read as
# Evaluation(kind="judge") records (plan D29). Reading only: neither table
# changes, and no result text is copied.

from __future__ import annotations

from typing import Any, Optional

from agentic_records.model import (
    ENTITY_AGENT_RECORD,
    ENTITY_STEP,
    EVAL_KIND_JUDGE,
    EVAL_STATUS_COMPLETED,
    EVAL_STATUS_FAILED,
    EntityRef,
    Evaluation,
    Metric,
    step_key,
)

from .. import constants as C
from ..feedback import turn_step
from ..relational.db import Database
from .contracts import PARSE_OK


def _status(parse_status: Optional[str]) -> str:
    return EVAL_STATUS_COMPLETED if parse_status == PARSE_OK else EVAL_STATUS_FAILED


def _evaluator_id(judge_id: Optional[str]) -> str:
    return f"{C.JUDGE_EVALUATOR_PREFIX}{judge_id or C.JUDGE_UNKNOWN}"


def _label_metrics(row: tuple) -> tuple[Metric, ...]:
    values = list(zip(C.LABEL_BOOL_NAMES, row[:len(C.LABEL_BOOL_NAMES)]))
    values += [(C.LABEL_METRIC_SENTIMENT, row[-2]), (C.LABEL_METRIC_QUALITY, row[-1])]
    return tuple(
        Metric(name, bool(value) if name in C.LABEL_BOOL_NAMES else value)
        for name, value in values if value is not None
    )


def judge_evaluations(db: Database, session_ref: int) -> list[Evaluation]:
    """One ``Evaluation`` per stored ``heuristic_label`` row of the
    session's turns (targeting the turn's ``step``; the session's
    ``agent_record`` when no step stands for the turn, saying so in
    ``inputs_seen``), in turn order,
    then one per stored ``session_analysis`` row (targeting the
    ``agent_record``). ``status`` is ``failed`` unless the row's parse
    succeeded. Empty for a session that is not stored."""
    session = db.query_one(
        "SELECT copilot, session_id FROM copilot_session WHERE id = ?", (session_ref,)
    )
    if session is None:
        return []
    copilot, native_id = session
    record = EntityRef(ENTITY_AGENT_RECORD, copilot, native_id)
    out: list[Evaluation] = []
    bool_cols = ", ".join(f"h.{name}" for name in C.LABEL_BOOL_NAMES)
    for row in db.query(
        f"SELECT {bool_cols}, h.sentiment, h.interaction_quality, h.judge_id, h.rubric_name, "
        f"h.judge_model, h.parse_status, h.created_at, t.sequence_num "
        f"FROM {C.TBL_HEURISTIC_LABEL} h JOIN copilot_turn t ON t.id = h.turn_id "
        "WHERE t.session_id = ? ORDER BY t.sequence_num, h.id",
        (session_ref,),
    ):
        *head, judge_id, rubric, model, parse_status, created_at, turn_seq = row
        seq = turn_step(db, session_ref, int(turn_seq))
        out.append(Evaluation(
            evaluator_id=_evaluator_id(judge_id),
            evaluator_version=rubric,
            kind=EVAL_KIND_JUDGE,
            target=record if seq is None else EntityRef(ENTITY_STEP, copilot, step_key(native_id, seq)),
            status=_status(parse_status),
            metrics=_label_metrics(tuple(head)),
            inputs_seen={} if seq is not None else {C.JUDGE_INPUT_TURN_SEQ: int(turn_seq)},
            rubric_id=rubric,
            judge_model=model,
            created_at=created_at,
        ))
    for kind, judge_id, model, version, source, chars, truncated, parse_status, created_at, mode in db.query(
        "SELECT a.kind, a.judge_id, a.judge_model, a.prompt_version, a.transcript_source, "
        "a.transcript_chars, a.truncated, a.parse_status, a.created_at, m.redaction_mode "
        f"FROM {C.TBL_SESSION_ANALYSIS} a LEFT JOIN {C.TBL_SESSION_ANALYSIS_MODE} m "
        "ON m.session_ref = a.session_ref AND m.kind = a.kind "
        "WHERE a.session_ref = ? ORDER BY a.id",
        (session_ref,),
    ):
        seen: dict[str, Any] = {
            C.JUDGE_INPUT_TRANSCRIPT_SOURCE: source,
            C.JUDGE_INPUT_TRANSCRIPT_CHARS: chars,
            C.JUDGE_INPUT_TRUNCATED: None if truncated is None else bool(truncated),
            C.JUDGE_INPUT_MODE: mode,
        }
        out.append(Evaluation(
            evaluator_id=_evaluator_id(judge_id),
            evaluator_version=version or C.JUDGE_UNKNOWN,
            kind=EVAL_KIND_JUDGE,
            target=record,
            status=_status(parse_status),
            rubric_id=kind if version is None else f"{kind}:{version}",
            judge_model=model,
            inputs_seen={k: v for k, v in seen.items() if v is not None},
            created_at=created_at,
        ))
    return out
