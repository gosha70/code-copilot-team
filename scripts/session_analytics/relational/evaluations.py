# session_analytics.relational.evaluations — stored evaluations (#583, FR-24).
#
# One current Evaluation per (evaluator_id, target): upsert_evaluation
# replaces it, list_evaluations reads them back equal. The nested values are
# held as agentic_records.model.to_dict JSON, so a metric's 0, 0.0, False,
# "" and None come back as what they were (rule 1).
#
# Nothing here commits: the transaction belongs to the caller. A failure
# before or inside the one UPDATE or INSERT leaves the previous evaluation
# as it was.

from __future__ import annotations

import json
from typing import Any, Optional

from agentic_records.model import (
    EntityRef,
    Evaluation,
    Finding,
    Metric,
    from_dict,
    to_dict,
)

from .. import constants as C
from .db import Database

_COLUMNS = (
    "evaluator_id, evaluator_version, kind, target_type, target_source_id, target_key, "
    "status, metrics_json, findings_json, rubric_id, rubric_digest, judge_model, "
    "inputs_seen_json, created_at"
)
_KEY_WHERE = "evaluator_id = ? AND target_type = ? AND target_source_id = ? AND target_key = ?"


_REQUIRED_TEXT = ("evaluator_id", "evaluator_version", "kind", "status")
_OPTIONAL_TEXT = ("rubric_id", "rubric_digest", "judge_model", "created_at")


def stored_json(value: Any) -> str:
    """The JSON text ``value`` is stored as. The one serialiser of this
    table: whatever must be known to be storable is run through it. NaN and
    the infinities are not JSON (and not a number a metric can hold, rule 1):
    ``ValueError``."""
    return json.dumps(value, sort_keys=True, allow_nan=False)


def require_text(evaluation: Evaluation) -> None:
    """``TypeError`` when a text column of the row would hold something
    that is not text (a driver would refuse it, or store it as text). The
    pre-store check of ``evaluate``; the store itself leaves a bad row to
    the database's own constraints."""
    for name in _REQUIRED_TEXT:
        if not isinstance(getattr(evaluation, name), str):
            raise TypeError(f"an evaluation's {name} is text")
    for name in _OPTIONAL_TEXT:
        value = getattr(evaluation, name)
        if value is not None and not isinstance(value, str):
            raise TypeError(f"an evaluation's {name} is text or None")
    target = evaluation.target
    if not all(isinstance(part, str) for part in (target.type, target.source_id, target.key)):
        raise TypeError("an evaluation's target is text")


def stored_payload(evaluation: Evaluation) -> tuple[str, str, str]:
    """The ``(metrics, findings, inputs_seen)`` JSON texts of
    ``evaluation`` as ``upsert_evaluation`` writes them. Raises what the
    serialiser raises for a value that cannot be stored."""
    return (
        stored_json([to_dict(m) for m in evaluation.metrics]),
        stored_json([to_dict(f) for f in evaluation.findings]),
        stored_json(dict(evaluation.inputs_seen)),
    )


def upsert_evaluation(db: Database, evaluation: Evaluation) -> None:
    """Store ``evaluation`` as the current one of its ``(evaluator_id,
    target)``, replacing any earlier. Does not commit."""
    target = evaluation.target
    key = (evaluation.evaluator_id, target.type, target.source_id, target.key)
    metrics_json, findings_json, inputs_json = stored_payload(evaluation)
    fields = (
        evaluation.evaluator_version, evaluation.kind, evaluation.status,
        metrics_json, findings_json,
        evaluation.rubric_id, evaluation.rubric_digest, evaluation.judge_model,
        inputs_json, evaluation.created_at,
    )
    updated = db.execute(
        f"UPDATE {C.TBL_EVALUATION} SET evaluator_version = ?, kind = ?, status = ?, "
        "metrics_json = ?, findings_json = ?, rubric_id = ?, rubric_digest = ?, "
        f"judge_model = ?, inputs_seen_json = ?, created_at = ? WHERE {_KEY_WHERE}",
        fields + key,
    )
    if updated.rowcount:
        return
    db.execute(
        f"INSERT INTO {C.TBL_EVALUATION} ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        key[:1] + fields[:2] + key[1:] + fields[2:],
    )


def list_evaluations(db: Database, target: Optional[EntityRef] = None) -> list[Evaluation]:
    """The stored evaluations, of ``target`` only when given, ordered by
    target and evaluator id."""
    sql = f"SELECT {_COLUMNS} FROM {C.TBL_EVALUATION}"
    params: tuple = ()
    if target is not None:
        sql += " WHERE target_type = ? AND target_source_id = ? AND target_key = ?"
        params = (target.type, target.source_id, target.key)
    sql += " ORDER BY target_type, target_source_id, target_key, evaluator_id"
    return [_evaluation_of(row) for row in db.query(sql, params)]


def _evaluation_of(row: tuple) -> Evaluation:
    (evaluator_id, version, kind, target_type, target_source_id, target_key, status,
     metrics_json, findings_json, rubric_id, rubric_digest, judge_model, inputs_json,
     created_at) = row
    return Evaluation(
        evaluator_id=evaluator_id,
        evaluator_version=version,
        kind=kind,
        target=EntityRef(target_type, target_source_id, target_key),
        status=status,
        metrics=tuple(from_dict(Metric, m) for m in json.loads(metrics_json)),
        findings=tuple(from_dict(Finding, f) for f in json.loads(findings_json)),
        rubric_id=rubric_id,
        rubric_digest=rubric_digest,
        judge_model=judge_model,
        inputs_seen=json.loads(inputs_json),
        created_at=created_at,
    )
