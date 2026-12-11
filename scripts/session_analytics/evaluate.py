# session_analytics.evaluate — `session-analytics evaluate` (#583, FR-24).
#
# Runs every registered evaluator through agentic_records.run_evaluator over
# the stored agent records and runs, stores each result as the current
# evaluation of its (evaluator, target), and appends the judge output as
# evaluations (FR-21). Records are read as STORED (after redaction, rule 7);
# no source file is read.
#
# Floors (#487), applied as every other read of the store applies them: a
# session of a project now configured `ingest: off` is skipped whole (nothing
# is computed, stored or returned about it); a session recorded under a
# looser mode than its project's current one is evaluated as its text would
# leave the machine (text marked, tool input withheld, capabilities
# recomputed).
#
# One evaluator that fails, or one record that cannot be read, never stops
# the pass: that pair's result is an Evaluation with status `failed` naming
# only the exception's class.

from __future__ import annotations

import dataclasses
import logging
from typing import Any, Iterator, Mapping, Optional, Union

from agentic_records import registry
from agentic_records.model import (
    CONTRACT_VERSION,
    ENTITY_AGENT_RECORD,
    ENTITY_RUN,
    EVAL_KIND_FACTS,
    EVALUATION_KINDS,
    EVALUATION_STATUSES,
    EVAL_STATUS_FAILED,
    AgentRecord,
    EntityRef,
    Evaluation,
    Run,
    ref_of,
)
from agentic_records.protocols import CTX_CLOCK, run_evaluator

from . import constants as C
from .ingest.redaction import OutboundPolicy, capabilities_after
from .judge.evaluations import judge_evaluations
from .relational.db import Database, apply_ddl, now_iso
from .relational.evaluations import require_text, stored_payload, upsert_evaluation
from .relational.records import iter_session_refs, load_agent_record
from .relational.runs import load_run

_log = logging.getLogger(__name__)


def _session_ids(db: Database, session: Optional[int]) -> list[int]:
    stored = list(iter_session_refs(db))
    if session is None:
        return stored
    if int(session) not in stored:
        raise LookupError(f"no agent record stored for session {session}")
    return [int(session)]


def _run_refs(db: Database, run_key: Optional[str]) -> list[tuple[str, str]]:
    sql = f"SELECT source_id, run_key FROM {C.TBL_RUN}"
    params: tuple = ()
    if run_key is not None:
        sql += " WHERE run_key = ?"
        params = (run_key,)
    refs = [(source_id, key) for source_id, key in db.query(sql + " ORDER BY source_id, run_key", params)]
    if run_key is not None and not refs:
        raise LookupError(f"no run stored with key {run_key!r}")
    return refs


def as_it_leaves(record: AgentRecord, session_ref: int, policy: OutboundPolicy) -> AgentRecord:
    """``record`` as its text may leave the machine under the project's
    current mode, when that is stricter than the one it was stored under."""
    if not policy.floors(session_ref):
        return record
    mode = policy.leaving_mode(session_ref, policy.recorded_mode(session_ref))

    def text(value: Optional[str]) -> Optional[str]:
        return policy.text(session_ref, value)

    def attributes(values: Mapping[str, Any]) -> dict[str, Any]:
        return {k: text(v) if isinstance(v, str) else v for k, v in values.items()}

    steps = tuple(
        dataclasses.replace(
            step, text=text(step.text), output=text(step.output), input=None,
            attributes=attributes(step.attributes),
        )
        for step in record.steps
    )
    return dataclasses.replace(
        record, steps=steps, capabilities=capabilities_after(record.capabilities, mode),
        attributes=attributes(record.attributes),
    )


def _failed(evaluator_id: str, evaluator: Any, target: EntityRef, exc: Exception, clock: Optional[str]) -> Evaluation:
    kind = getattr(evaluator, "kind", None)
    version = getattr(evaluator, "version", None)
    return Evaluation(
        evaluator_id=evaluator_id,
        evaluator_version=version if isinstance(version, str) else CONTRACT_VERSION,
        kind=kind if kind in EVALUATION_KINDS else EVAL_KIND_FACTS,
        target=target,
        status=EVAL_STATUS_FAILED,
        inputs_seen={C.EVALUATE_INPUT_ERROR_TYPE: type(exc).__name__},
        created_at=clock,
    )


def _clock_of(ctx: Mapping[str, object]) -> Optional[str]:
    clock = ctx.get(CTX_CLOCK)
    return clock if isinstance(clock, str) else None


def _evaluate_pair(evaluator_id: str, target: Union[AgentRecord, Run], ctx: Mapping[str, object]) -> Optional[Evaluation]:
    """The evaluation of ``target`` by ``evaluator_id``, ``None`` when the
    evaluator does not apply, a ``failed`` one when it raised or returned
    something that is not an evaluation of this pair."""
    evaluator = None
    try:
        evaluator = registry.get_evaluator(evaluator_id)
        if not evaluator.applies_to(target):
            return None
        result = run_evaluator(evaluator, target, ctx)
        if (not isinstance(result, Evaluation) or result.evaluator_id != evaluator_id
                or result.target != ref_of(target)):
            raise ValueError("the evaluator returned something other than its evaluation of the target")
        if result.kind not in EVALUATION_KINDS or result.status not in EVALUATION_STATUSES:
            raise ValueError("the evaluation's kind or status is not in the contract's sets")
        require_text(result)            # what the store will write must be writable, as it writes it
        stored_payload(result)
        return result
    except Exception as exc:  # noqa: BLE001 — one evaluator must not stop the pass
        _log.warning("evaluator %s failed on %s: %s", evaluator_id, type(target).__name__, type(exc).__name__)
        return _failed(evaluator_id, evaluator, ref_of(target), exc, _clock_of(ctx))


def _store(db: Database, results: list[Evaluation]) -> None:
    """The evaluations of one target, in one transaction."""
    try:
        for evaluation in results:
            upsert_evaluation(db, evaluation)
        db.commit()
    except Exception:
        db.rollback()
        raise


def _iter_targets(db: Database, sessions: list[int], runs: list[tuple[str, str]],
                  policy: OutboundPolicy, clock: Optional[str]) -> Iterator[tuple[Union[AgentRecord, Run, None], Optional[Evaluation]]]:
    for session_ref in sessions:
        if not policy.keeps(session_ref):
            continue
        try:
            record = as_it_leaves(load_agent_record(db, session_ref), session_ref, policy)
        except Exception as exc:  # noqa: BLE001 — one unreadable record must not stop the pass
            try:
                row = db.query_one("SELECT copilot, session_id FROM copilot_session WHERE id = ?", (session_ref,))
            except Exception:  # noqa: BLE001
                row = None
            if row is None:
                _log.warning("the record of session row %s is unreadable and has no reference", session_ref)
                yield None, None
            else:
                ref = EntityRef(ENTITY_AGENT_RECORD, row[0], row[1])
                yield None, _failed(C.EVALUATOR_LOAD, None, ref, exc, clock)
            continue
        yield record, None
    for source_id, run_key in runs:
        try:
            stored = load_run(db, (source_id, run_key))
        except Exception as exc:  # noqa: BLE001
            yield None, _failed(C.EVALUATOR_LOAD, None, EntityRef(ENTITY_RUN, source_id, run_key), exc, clock)
            continue
        yield stored, None


def evaluate_store(
    dsn: str,
    *,
    session: Optional[int] = None,
    run: Optional[str] = None,
    clock: Optional[str] = None,
    cfg: Any = None,
    stats: Optional[dict[str, int]] = None,
) -> list[Evaluation]:
    """Evaluate the stored records and runs and return the results.

    With neither ``session`` (a ``copilot_session`` row id) nor ``run`` (a
    run key) every stored record and run is in scope; with either, only what
    is named. Each registered evaluator whose ``applies_to`` is true runs
    through ``run_evaluator``; its result is stored as the current evaluation
    of its (evaluator, target), and the judge evaluations of the sessions in
    scope follow, not stored (they are views of rows already stored).
    ``clock`` is the ISO-8601 time stamped on each result (now, when
    omitted). ``LookupError`` when ``session`` or ``run`` names nothing
    stored. ``stats``, when given, receives the number of stored records
    that could not be read and have no reference to fail under
    (``C.EVALUATE_UNREADABLE``).
    """
    stamp = clock if clock is not None else now_iso()
    ctx = {CTX_CLOCK: stamp}
    db = Database.connect(dsn)
    try:
        apply_ddl(db)
        everything = session is None and run is None
        sessions = _session_ids(db, session) if (session is not None or everything) else []
        runs = _run_refs(db, run) if (run is not None or everything) else []
        policy = OutboundPolicy.load(db, cfg)
        results: list[Evaluation] = []
        unreadable = 0
        for target, failure in _iter_targets(db, sessions, runs, policy, stamp):
            if target is None:
                if failure is None:
                    unreadable += 1
                else:
                    results.append(failure)
                continue
            mine = [e for e in (_evaluate_pair(i, target, ctx) for i in registry.list_evaluator_ids())
                    if e is not None]
            _store(db, mine)
            results.extend(mine)
        for session_ref in sessions:
            if policy.keeps(session_ref):
                results.extend(judge_evaluations(db, session_ref))
        if stats is not None:
            stats[C.EVALUATE_UNREADABLE] = unreadable
        return results
    finally:
        db.close()
