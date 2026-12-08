# session_analytics.relational.records — stored agent records, read back.
#
# The reverse of store.upsert_agent_record (#583): an AgentRecord built from
# the agent_record and agent_step rows of one stored session plus its
# copilot_session row. These are the STORED values, i.e. after redaction
# (rule 7): a step's text and output are what was written, and its input
# is parsed back only for a session stored under `none` — under any other
# mode the column holds a redaction marker, not the input, so it reads as
# None (not provided).

from __future__ import annotations

import json
from typing import Any, Iterator, Optional

from agentic_records.model import (
    ActorType,
    AgentRecord,
    ArtifactRef,
    Capabilities,
    Driver,
    HarnessStamp,
    Kind,
    LineageRef,
    Step,
    StepType,
    TimeBasis,
    Usage,
    from_dict,
)

from .. import constants as C
from .db import Database

_RECORD_SQL = f"""
    SELECT s.copilot, s.session_id, s.model, s.project_path, s.started_at,
           s.ended_at, s.redaction_mode,
           r.kind, r.kind_basis, r.driver, r.role, r.agent, r.effort, r.engine,
           r.status, r.stop_reason, r.run_key, r.capabilities_json, r.usage_json,
           r.harness_json, r.artifacts_json, r.lineage_json, r.attributes_json
    FROM {C.TBL_AGENT_RECORD} r
    JOIN copilot_session s ON s.id = r.session_ref
    WHERE r.session_ref = ?
"""

_STEPS_SQL = f"""
    SELECT seq, step_type, actor, ts, ts_basis, text, tool_name_raw, call_id,
           input, output, exit_status, is_error, duration_ms, parent_seq,
           usage_json, attributes_json
    FROM {C.TBL_AGENT_STEP}
    WHERE session_ref = ?
    ORDER BY seq
"""


def _loads(text: Optional[str], default: Any = None) -> Any:
    return default if text is None else json.loads(text)


def _record_of(cls: type, text: Optional[str]) -> Any:
    return None if text is None else from_dict(cls, json.loads(text))


def _bool(value: Any) -> Optional[bool]:
    return None if value is None else bool(value)


def iter_session_refs(db: Database) -> Iterator[int]:
    """The ``copilot_session.id`` of every session with a stored record,
    in id order."""
    for (session_ref,) in db.query(
        f"SELECT session_ref FROM {C.TBL_AGENT_RECORD} ORDER BY session_ref"
    ):
        yield int(session_ref)


def load_agent_record(db: Database, session_ref: int) -> AgentRecord:
    """The stored record of session ``session_ref``. ``LookupError`` when
    the session has no stored record."""
    row = db.query_one(_RECORD_SQL, (int(session_ref),))
    if row is None:
        raise LookupError(f"no agent record stored for session {session_ref}")
    (copilot, native_id, model, project, started_at, ended_at, mode,
     kind, kind_basis, driver, role, agent, effort, engine, status, stop_reason,
     run_key, caps_json, usage_json, harness_json, artifacts_json, lineage_json,
     attributes_json) = row
    parse_input = mode == C.REDACT_NONE
    steps = tuple(
        Step(
            seq=int(seq),
            type=StepType(step_type),
            actor=ActorType(actor),
            ts=ts,
            ts_basis=TimeBasis(ts_basis),
            text=text,
            tool_name_raw=tool_name_raw,
            call_id=call_id,
            input=_loads(step_input) if parse_input else None,
            output=output,
            exit_status=exit_status,
            is_error=_bool(is_error),
            duration_ms=duration_ms,
            parent_seq=parent_seq,
            usage=_record_of(Usage, step_usage),
            attributes=_loads(step_attrs, {}),
        )
        for (seq, step_type, actor, ts, ts_basis, text, tool_name_raw, call_id,
             step_input, output, exit_status, is_error, duration_ms, parent_seq,
             step_usage, step_attrs) in db.query(_STEPS_SQL, (int(session_ref),))
    )
    return AgentRecord(
        source_id=copilot,
        native_id=native_id,
        kind=Kind(kind),
        kind_basis=kind_basis,
        driver=Driver(driver),
        capabilities=from_dict(Capabilities, json.loads(caps_json)),
        steps=steps,
        role=role,
        agent=agent,
        model=model,
        effort=effort,
        engine=engine,
        harness=_record_of(HarnessStamp, harness_json),
        project=project,
        started_at=started_at,
        ended_at=ended_at,
        status=status,
        stop_reason=stop_reason,
        run_key=run_key,
        usage=_record_of(Usage, usage_json),
        artifacts=tuple(from_dict(ArtifactRef, a) for a in _loads(artifacts_json, [])),
        lineage=tuple(from_dict(LineageRef, link) for link in _loads(lineage_json, [])),
        attributes=_loads(attributes_json, {}),
    )
