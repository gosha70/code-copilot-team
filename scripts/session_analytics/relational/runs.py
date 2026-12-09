# session_analytics.relational.runs — stored runs and observations (#583).
#
# upsert_run stores a Run (the run row, its agents, subjects, expectations
# and the observations it carries) and load_run reads it back equal.
# add_observation records an Observation made later, on a stored run or on
# any other EntityRef; observations_for / delete_observations address them
# by target. The two kinds of observation row — carried by a run and added
# afterwards — are told apart by ``ordinal`` alone (see 016_run.sql): the
# functions here never let one stand in for the other.
#
# Nothing here commits: the transaction belongs to the caller.

from __future__ import annotations

import json
import math
from typing import Any, Iterable, Mapping, Optional, Union

from agentic_records.model import (
    ENTITY_RUN,
    AgentSlot,
    ArtifactRef,
    Authority,
    EntityRef,
    Expectation,
    ExpectationState,
    HarnessStamp,
    Observation,
    Run,
    Subject,
    Usage,
    Value,
    from_dict,
    to_dict,
)

from .. import constants as C
from .db import Database, now_iso

RunRef = Union[int, tuple[str, str], EntityRef]

_OBSERVATION_COLUMNS = (
    "target_type, target_source_id, target_key, name, value_type, value_bool, "
    "value_num, value_text, authority, observed_at, final, expectation_id, "
    "state, evidence_json, attributes_json"
)
_OBSERVATION_ASSIGNMENTS = ", ".join(f"{c.strip()} = ?" for c in _OBSERVATION_COLUMNS.split(","))


def _dumps(value: Any) -> Optional[str]:
    return None if value is None else json.dumps(to_dict(value), sort_keys=True)


def _dumps_plain(value: Any) -> str:
    """A tuple of records or a mapping of values as JSON text."""
    plain = [to_dict(v) for v in value] if isinstance(value, (list, tuple)) else dict(value)
    return json.dumps(plain, sort_keys=True)


def _record_of(cls: type, text: Optional[str]) -> Any:
    return None if text is None else from_dict(cls, json.loads(text))


# ── observation values ─────────────────────────────────────────────────


def _split_value(value: Value) -> tuple[str, Any, Any, Any]:
    """``(value_type, value_bool, value_num, value_text)`` of ``value``:
    exactly one of the three holds it, none for ``None`` (rule 1)."""
    if value is None:
        return C.OBS_VALUE_NULL, None, None, None
    if isinstance(value, bool):
        return C.OBS_VALUE_BOOL, value, None, None
    if isinstance(value, int):
        if abs(value) <= C.OBS_INT_EXACT_IN_DOUBLE_MAX:
            return C.OBS_VALUE_INT, None, float(value), None
        return C.OBS_VALUE_INT, None, None, str(value)
    if isinstance(value, float):
        if math.isfinite(value):
            return C.OBS_VALUE_FLOAT, None, value, None
        return C.OBS_VALUE_FLOAT, None, None, repr(value)
    if isinstance(value, str):
        return C.OBS_VALUE_STR, None, None, value
    raise TypeError(f"an observation value is bool, int, float, str or None, got {type(value).__name__}")


def _join_value(value_type: str, value_bool: Any, value_num: Any, value_text: Any) -> Value:
    if value_type == C.OBS_VALUE_NULL:
        return None
    if value_type == C.OBS_VALUE_BOOL:
        return bool(value_bool)
    if value_type == C.OBS_VALUE_STR:
        return value_text
    if value_type == C.OBS_VALUE_INT:
        return int(value_text) if value_num is None else int(value_num)
    if value_type == C.OBS_VALUE_FLOAT:
        return float(value_text) if value_num is None else float(value_num)
    raise ValueError(f"unknown observation value_type {value_type!r}")


# ── writing ────────────────────────────────────────────────────────────


def _observation_params(obs: Observation) -> tuple:
    value_type, value_bool, value_num, value_text = _split_value(obs.value)
    return (
        obs.target.type, obs.target.source_id, obs.target.key, obs.name,
        value_type, value_bool, value_num, value_text,
        obs.authority.value, obs.observed_at, bool(obs.final), obs.expectation_id,
        None if obs.state is None else obs.state.value,
        _dumps(obs.evidence), _dumps_plain(obs.attributes),
    )


def _require_unique(what: str, keys: Iterable[Any]) -> None:
    seen: set[Any] = set()
    for key in keys:
        if key in seen:
            raise ValueError(f"a run names {what} {key!r} twice")
        seen.add(key)


def _run_id(db: Database, source_id: str, run_key: str) -> Optional[int]:
    row = db.query_one(
        f"SELECT id FROM {C.TBL_RUN} WHERE source_id = ? AND run_key = ?", (source_id, run_key)
    )
    return None if row is None else int(row[0])


def _identities(keys: Iterable[tuple]) -> list[tuple]:
    """Each key with its occurrence index among the equal keys before it, in
    order: the identity of a carried observation."""
    seen: dict[tuple, int] = {}
    out = []
    for key in keys:
        out.append(key + (seen.get(key, 0),))
        seen[key] = seen.get(key, 0) + 1
    return out


def _identity_value(value: Any) -> tuple:
    """A hashable identity for an attribute value. A scalar is its type name
    and value, so ``7`` and ``7.0``, ``True`` and ``1`` stay different (NaN, which
    is not equal to itself, is its own marker). A list or dict (a producer
    defect: attributes are scalars) is its deterministic JSON text; a value that
    cannot be serialised has one shared identity, so such observations are told
    apart by their order only. Never raises."""
    if value is None or isinstance(value, (bool, int, str)):
        return (type(value).__name__, value)
    if isinstance(value, float):
        return ("float", "nan" if value != value else value)
    try:
        return ("json", json.dumps(value, sort_keys=True, allow_nan=False))
    except (TypeError, ValueError, RecursionError):
        return ("unserialisable",)


def _identity_attributes(attributes: Mapping[str, Any]) -> tuple:
    return tuple(_identity_value(attributes.get(key)) for key in C.CARRIED_IDENTITY_ATTRIBUTES)


def _obs_key(obs: Observation) -> tuple:
    return (obs.target.type, obs.target.source_id, obs.target.key, obs.name, obs.expectation_id,
            _identity_attributes(obs.attributes))


def _keep_carried(db: Database, run_id: int, observations: tuple) -> dict[int, int]:
    """Prepare the stored carried observations of a run for a re-store and
    return ``{new ordinal: row id}`` of those that are kept.

    A stored row is the same observation as a new one only when its identity
    matches: target, name, expectation id, the values of the attributes in
    ``C.CARRIED_IDENTITY_ATTRIBUTES``, and, as the tie-break among observations
    equal on all of those, its occurrence index. Rows whose identity the run no longer
    carries are deleted; the kept rows' ordinals are moved to negative values
    (``-ordinal - 1``, all distinct, none equal to a final ordinal) in one
    statement, so the final ordinals assigned afterwards, row by row, never meet
    another row's value in the unique index on ``(run_ref, ordinal)``, whatever
    the order the dialect checks it in."""
    rows = list(db.query(
        f"SELECT id, target_type, target_source_id, target_key, name, expectation_id, attributes_json "
        f"FROM {C.TBL_OBSERVATION} WHERE run_ref = ? AND ordinal IS NOT NULL ORDER BY ordinal",
        (run_id,)))
    stored = {
        identity: int(row[0])
        for row, identity in zip(rows, _identities(
            tuple(row[1:6]) + (_identity_attributes(json.loads(row[6] or "{}")),) for row in rows))
    }
    wanted = _identities(_obs_key(o) for o in observations)
    for identity, row_id in stored.items():
        if identity not in set(wanted):
            db.execute(f"DELETE FROM {C.TBL_OBSERVATION} WHERE id = ?", (row_id,))
    db.execute(
        f"UPDATE {C.TBL_OBSERVATION} SET ordinal = -ordinal - 1 "
        "WHERE run_ref = ? AND ordinal IS NOT NULL",
        (run_id,),
    )
    return {ordinal: stored[identity] for ordinal, identity in enumerate(wanted) if identity in stored}


def upsert_run(db: Database, run: Run) -> int:
    """Store ``run`` and return its row id. Idempotent on ``(source_id,
    run_key)``: the run row is updated and its agents, subjects,
    expectations are replaced wholesale and the carried observations are
    kept by identity, so the stored facts always equal what the source
    yielded. To keep its identity (and the feedback on it) an observation
    needs a name, a target and an expectation id that tell it from its siblings,
    or a value for one of ``C.CARRIED_IDENTITY_ATTRIBUTES`` (auto-build: the
    verifier); siblings equal on all of those are told apart by their order
    only. A carried observation keeps its row id across a re-store (it is
    updated in place when the run still carries an observation of the same
    identity: target, name, expectation id and occurrence among those; and
    deleted only when it no longer does), because feedback on an
    observation names that id; the ordinal column still gives the run's order. Observations added afterwards
    (``add_observation``) are kept. Does not commit.

    ``ValueError`` when the run names an agent ``seq``, a subject or an
    expectation id twice."""
    _require_unique("agent seq", (slot.seq for slot in run.agents))
    _require_unique("subject", ((s.type, s.key) for s in run.subjects))
    _require_unique("expectation id", (e.id for e in run.expectations))
    fields = (
        run.workflow, run.job_type, run.trigger, _dumps(run.harness), run.started_at,
        run.ended_at, run.outcome, _dumps(run.usage), _dumps_plain(run.artifacts),
        _dumps_plain(run.attributes), now_iso(),
    )
    run_id = _run_id(db, run.source_id, run.run_key)
    if run_id is None:
        run_id = db.insert_returning_id(
            f"INSERT INTO {C.TBL_RUN} (source_id, run_key, workflow, job_type, trigger, "
            "harness_json, started_at, ended_at, outcome, usage_json, artifacts_json, "
            "attributes_json, ingested_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "RETURNING id",
            (run.source_id, run.run_key) + fields,
        )
        # Observations added before the run was stored now have a run.
        db.execute(
            f"UPDATE {C.TBL_OBSERVATION} SET run_ref = ? WHERE run_ref IS NULL "
            "AND ordinal IS NULL AND target_type = ? AND target_source_id = ? AND target_key = ?",
            (run_id, ENTITY_RUN, run.source_id, run.run_key),
        )
    else:
        db.execute(
            f"UPDATE {C.TBL_RUN} SET workflow = ?, job_type = ?, trigger = ?, harness_json = ?, "
            "started_at = ?, ended_at = ?, outcome = ?, usage_json = ?, artifacts_json = ?, "
            "attributes_json = ?, ingested_at = ? WHERE id = ?",
            fields + (run_id,),
        )
        for table in (C.TBL_RUN_AGENT, C.TBL_RUN_SUBJECT, C.TBL_RUN_EXPECTATION):
            db.execute(f"DELETE FROM {table} WHERE run_ref = ?", (run_id,))
    carried = _keep_carried(db, run_id, run.observations)
    for slot in run.agents:
        db.execute(
            f"INSERT INTO {C.TBL_RUN_AGENT} (run_ref, seq, role, record_type, "
            "record_source_id, record_key) VALUES (?, ?, ?, ?, ?, ?)",
            (run_id, slot.seq, slot.role, slot.record.type, slot.record.source_id,
             slot.record.key),
        )
    for subject in run.subjects:
        db.execute(
            f"INSERT INTO {C.TBL_RUN_SUBJECT} (run_ref, type, key, url) VALUES (?, ?, ?, ?)",
            (run_id, subject.type, subject.key, subject.url),
        )
    for exp in run.expectations:
        db.execute(
            f"INSERT INTO {C.TBL_RUN_EXPECTATION} (run_ref, expectation_id, source, "
            "statement_digest, statement, authority) VALUES (?, ?, ?, ?, ?, ?)",
            (run_id, exp.id, exp.source, exp.statement_digest, exp.statement,
             exp.authority.value),
        )
    for ordinal, obs in enumerate(run.observations):
        row_id = carried.get(ordinal)
        if row_id is not None:
            db.execute(
                f"UPDATE {C.TBL_OBSERVATION} SET ordinal = ?, {_OBSERVATION_ASSIGNMENTS} WHERE id = ?",
                (ordinal,) + _observation_params(obs) + (row_id,),
            )
            continue
        db.execute(
            f"INSERT INTO {C.TBL_OBSERVATION} (run_ref, ordinal, {_OBSERVATION_COLUMNS}) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (run_id, ordinal) + _observation_params(obs),
        )
    return run_id


def add_observation(db: Database, observation: Observation) -> int:
    """Record an observation made after its run, on any ``EntityRef``
    target, and return its row id. ``run_ref`` is the target run's row
    when the target is a stored run; the row carries no ordinal, so it is
    never confused with an observation a run carried. Does not commit."""
    target = observation.target
    run_id = (
        _run_id(db, target.source_id, target.key) if target.type == ENTITY_RUN else None
    )
    return db.insert_returning_id(
        f"INSERT INTO {C.TBL_OBSERVATION} (run_ref, ordinal, {_OBSERVATION_COLUMNS}) "
        "VALUES (?, NULL, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
        (run_id,) + _observation_params(observation),
    )


def delete_observations(db: Database, target: EntityRef, name: str) -> int:
    """Delete the observations ``name`` added after the fact to ``target``
    (``add_observation``) and return how many. One a run carried is part of
    that run's stored form and is only replaced by ``upsert_run``. Does
    not commit."""
    cur = db.execute(
        f"DELETE FROM {C.TBL_OBSERVATION} WHERE ordinal IS NULL AND target_type = ? "
        "AND target_source_id = ? AND target_key = ? AND name = ?",
        (target.type, target.source_id, target.key, name),
    )
    return int(cur.rowcount)


# ── reading ────────────────────────────────────────────────────────────


def _observation_of(row: tuple) -> Observation:
    (target_type, target_source_id, target_key, name, value_type, value_bool, value_num,
     value_text, authority, observed_at, final, expectation_id, state, evidence_json,
     attributes_json) = row
    return Observation(
        target=EntityRef(target_type, target_source_id, target_key),
        name=name,
        value=_join_value(value_type, value_bool, value_num, value_text),
        authority=Authority(authority),
        observed_at=observed_at,
        final=bool(final),
        expectation_id=expectation_id,
        state=None if state is None else ExpectationState(state),
        evidence=_record_of(ArtifactRef, evidence_json),
        attributes=json.loads(attributes_json),
    )


def observations_for(db: Database, target: EntityRef, name: Optional[str] = None) -> list[Observation]:
    """Every stored observation of ``target`` (carried by a run or added
    afterwards), in the order stored; only those called ``name`` when
    given."""
    sql = (
        f"SELECT {_OBSERVATION_COLUMNS} FROM {C.TBL_OBSERVATION} "
        "WHERE target_type = ? AND target_source_id = ? AND target_key = ?"
    )
    params: list[Any] = [target.type, target.source_id, target.key]
    if name is not None:
        sql += " AND name = ?"
        params.append(name)
    return [_observation_of(row) for row in db.query(sql + " ORDER BY id", params)]


def observations_named(
    db: Database, target_type: str, source_id: str, name: str, *, added_only: bool = False
) -> list[Observation]:
    """Every observation called ``name`` on a target of ``target_type``
    from ``source_id``, whatever its key, in the order stored. With
    ``added_only``, only those added afterwards (``add_observation``), never one
    a run carried: a reader that takes an observation as authoritative (a
    human verdict) asks for those."""
    return [
        _observation_of(row) for row in db.query(
            f"SELECT {_OBSERVATION_COLUMNS} FROM {C.TBL_OBSERVATION} "
            "WHERE target_type = ? AND target_source_id = ? AND name = ?"
            + (" AND ordinal IS NULL" if added_only else "") + " ORDER BY id",
            (target_type, source_id, name),
        )
    ]


def _resolve(db: Database, ref_or_key: RunRef) -> Optional[int]:
    if isinstance(ref_or_key, int):
        row = db.query_one(f"SELECT id FROM {C.TBL_RUN} WHERE id = ?", (ref_or_key,))
        return None if row is None else int(row[0])
    if isinstance(ref_or_key, EntityRef):
        if ref_or_key.type != ENTITY_RUN:
            raise ValueError(f"load_run needs a run reference, got a {ref_or_key.type}")
        return _run_id(db, ref_or_key.source_id, ref_or_key.key)
    source_id, run_key = ref_or_key
    return _run_id(db, source_id, run_key)


def load_run(db: Database, ref_or_key: RunRef) -> Run:
    """The stored run: by row id, by ``(source_id, run_key)`` or by its
    ``EntityRef``. Equal to the ``Run`` that was stored; its observations
    are the ones it carried, in order — never one added afterwards.
    ``LookupError`` when there is no such run."""
    run_id = _resolve(db, ref_or_key)
    if run_id is None:
        raise LookupError(f"no run stored for {ref_or_key!r}")
    (source_id, run_key, workflow, job_type, trigger, harness_json, started_at, ended_at,
     outcome, usage_json, artifacts_json, attributes_json) = db.query_one(
        "SELECT source_id, run_key, workflow, job_type, trigger, harness_json, started_at, "
        f"ended_at, outcome, usage_json, artifacts_json, attributes_json FROM {C.TBL_RUN} "
        "WHERE id = ?",
        (run_id,),
    )
    agents = tuple(
        AgentSlot(record=EntityRef(rtype, rsource, rkey), role=role, seq=int(seq))
        for seq, role, rtype, rsource, rkey in db.query(
            "SELECT seq, role, record_type, record_source_id, record_key "
            f"FROM {C.TBL_RUN_AGENT} WHERE run_ref = ? ORDER BY id", (run_id,))
    )
    subjects = tuple(
        Subject(type=stype, key=skey, url=url)
        for stype, skey, url in db.query(
            f"SELECT type, key, url FROM {C.TBL_RUN_SUBJECT} WHERE run_ref = ? ORDER BY id",
            (run_id,))
    )
    expectations = tuple(
        Expectation(id=eid, source=source, statement_digest=digest, statement=statement,
                    authority=Authority(authority))
        for eid, source, digest, statement, authority in db.query(
            "SELECT expectation_id, source, statement_digest, statement, authority "
            f"FROM {C.TBL_RUN_EXPECTATION} WHERE run_ref = ? ORDER BY id", (run_id,))
    )
    observations = tuple(
        _observation_of(row) for row in db.query(
            f"SELECT {_OBSERVATION_COLUMNS} FROM {C.TBL_OBSERVATION} "
            "WHERE run_ref = ? AND ordinal IS NOT NULL ORDER BY ordinal", (run_id,))
    )
    return Run(
        source_id=source_id,
        run_key=run_key,
        workflow=workflow,
        agents=agents,
        job_type=job_type,
        trigger=trigger,
        subjects=subjects,
        harness=_record_of(HarnessStamp, harness_json),
        started_at=started_at,
        ended_at=ended_at,
        outcome=outcome,
        expectations=expectations,
        observations=observations,
        usage=_record_of(Usage, usage_json),
        artifacts=tuple(from_dict(ArtifactRef, a) for a in json.loads(artifacts_json)),
        attributes=json.loads(attributes_json),
    )
