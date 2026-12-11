"""The default projector: records to an object-centric event log (FR-25).

Every step of every ``AgentRecord`` and every observation of every ``Run``
becomes exactly one ``LogEvent``. Activities come from
``vocab/activities.json`` through canonical tool names (rule 6); a step or
observation without a time yields ``ts=None`` with ``ts_basis``
``order_only`` and is never given one (rule 3).

An event carries ids and closed vocabulary only: the canonical tool name,
``is_error``, ``exit_status`` and the native status of a step; the name,
authority and state of an observation. It never carries a step's text,
input or output, nor an observation's value.

Ids (plan D26a): ``"<source_id>:<native_id>#<seq>"`` for a step event,
``"<source_id>:<run_key>@obs<ordinal>"`` for an observation event (the
ordinal counts from 0 in the run's own order). An ``EventObject`` is a
``type`` and a ``key``: ``agent_record`` / ``"<source_id>:<native_id>"``,
``run`` / ``"<source_id>:<run_key>"``, ``subject:<type>`` / ``<key>``; the
sink forms an object's id as ``"<type>:<key>"``.
"""

from __future__ import annotations

from typing import Iterable, Mapping, Optional, Union

from ..model import (
    ENTITY_AGENT_RECORD,
    ENTITY_RUN,
    LIFECYCLE_COMPLETE,
    LIFECYCLE_INSTANT,
    ActorType,
    AgentRecord,
    Authority,
    EntityRef,
    EventObject,
    LogEvent,
    ProcessDefinition,
    Run,
    Step,
    StepType,
    TimeBasis,
    Value,
    step_key,
)
from ..vocab import (
    ACTIVITIES_PROCESSES_KEY,
    PROCESS_ACTIVITIES_KEY,
    PROCESS_CASE_OBJECT_TYPE_KEY,
    activity_for_observation,
    activity_for_step,
    canonical_tool_name,
    load_activities,
)

PROJECTOR_ID = "default"

#: ``EventObject.type`` of a subject is this prefix plus ``Subject.type``.
SUBJECT_TYPE_PREFIX = "subject:"
#: The separator inside an ``EventObject.key`` of ``"<source_id>:<native>"``.
OBJECT_KEY_SEP = ":"
OBSERVATION_ID_INFIX = "@obs"

#: ``EventObject.qualifier`` values: the role of the object in the event.
QUALIFIER_RECORD = "record"
QUALIFIER_RUN = "run"
QUALIFIER_SUBJECT = "subject"
QUALIFIER_TARGET = "target"

#: Event attribute names.
ATTR_TOOL = "tool"
ATTR_IS_ERROR = "is_error"
ATTR_EXIT_STATUS = "exit_status"
ATTR_STATUS = "status"
ATTR_OBSERVATION = "observation"
ATTR_AUTHORITY = "authority"
ATTR_STATE = "state"
#: The key of a step's own attributes that holds the source's native status.
STEP_ATTR_NATIVE_STATUS = "status"

_AUTHORITY_ACTOR = {
    Authority.PIPELINE: ActorType.PIPELINE,
    Authority.AGENT: ActorType.AGENT,
    Authority.HUMAN: ActorType.HUMAN,
    Authority.JUDGE: ActorType.MODEL_CALL,
    Authority.CODE: ActorType.SCRIPT,
}


def _qualified(source_id: str, key: str) -> str:
    return f"{source_id}{OBJECT_KEY_SEP}{key}"


def _record_object(record: AgentRecord) -> EventObject:
    return EventObject(ENTITY_AGENT_RECORD, _qualified(record.source_id, record.native_id), QUALIFIER_RECORD)


def _run_object(source_id: str, run_key: str) -> EventObject:
    return EventObject(ENTITY_RUN, _qualified(source_id, run_key), QUALIFIER_RUN)


def _subject_objects(run: Optional[Run]) -> tuple[EventObject, ...]:
    if run is None:
        return ()
    return tuple(
        EventObject(SUBJECT_TYPE_PREFIX + s.type, s.key, QUALIFIER_SUBJECT) for s in run.subjects
    )


def _time(ts: Optional[str], basis: TimeBasis) -> tuple[Optional[str], TimeBasis]:
    if ts is None or ts == "":
        return None, TimeBasis.ORDER_ONLY
    return ts, basis


def _resolve_run(record: AgentRecord, runs: Mapping[tuple[str, str], Run]) -> Optional[Run]:
    """The run among the items that ``record.run_key`` names: the one whose
    agent slots hold the record, else the one of the record's own source,
    else the only run with that key, when that run names no agents."""
    if not record.run_key:
        return None
    named = [run for (_, key), run in runs.items() if key == record.run_key]
    me = EntityRef(ENTITY_AGENT_RECORD, record.source_id, record.native_id)
    for run in named:
        if any(slot.record == me for slot in run.agents):
            return run
    for run in named:
        if run.source_id == record.source_id:
            return run
    # The sole run with the key counts only when it names no agent: one whose
    # slots name other records argues against the link (rule 5).
    return named[0] if len(named) == 1 and not named[0].agents else None


def _step_attributes(step: Step, tool: str) -> dict[str, Value]:
    attributes: dict[str, Value] = {}
    if tool:
        attributes[ATTR_TOOL] = tool
    if step.is_error is not None:
        attributes[ATTR_IS_ERROR] = step.is_error
    if step.exit_status is not None:
        attributes[ATTR_EXIT_STATUS] = step.exit_status
    native = step.attributes.get(STEP_ATTR_NATIVE_STATUS)
    if isinstance(native, str):
        attributes[ATTR_STATUS] = native
    return attributes


def _step_events(record: AgentRecord, run: Optional[Run]) -> Iterable[LogEvent]:
    run_objects = ()
    if record.run_key:
        run_source = run.source_id if run is not None else record.source_id
        run_objects = (_run_object(run_source, record.run_key),)
    objects = (_record_object(record),) + run_objects + _subject_objects(run)
    called = {s.call_id: s for s in record.steps if s.call_id and s.type is StepType.TOOL_CALL}
    for step in record.steps:
        tool = ""
        if step.type in (StepType.TOOL_CALL, StepType.TOOL_RESULT):
            raw = step.tool_name_raw
            if not raw and step.call_id and step.call_id in called:
                raw = called[step.call_id].tool_name_raw
            tool = canonical_tool_name(raw or "")
        ts, basis = _time(step.ts, step.ts_basis)
        yield LogEvent(
            event_id=f"{record.source_id}{OBJECT_KEY_SEP}{step_key(record.native_id, step.seq)}",
            activity=activity_for_step(step.type, tool or None),
            ts=ts,
            ts_basis=basis,
            actor_type=step.actor,
            objects=objects,
            lifecycle=LIFECYCLE_INSTANT if step.duration_ms is None else LIFECYCLE_COMPLETE,
            attributes=_step_attributes(step, tool),
        )


def _observation_events(run: Run) -> Iterable[LogEvent]:
    me = EntityRef(ENTITY_RUN, run.source_id, run.run_key)
    base = (_run_object(run.source_id, run.run_key),) + _subject_objects(run)
    for ordinal, obs in enumerate(run.observations):
        objects = base
        if obs.target != me:
            objects = base + (EventObject(
                obs.target.type, _qualified(obs.target.source_id, obs.target.key), QUALIFIER_TARGET),)
        ts, basis = _time(obs.observed_at, TimeBasis.OBSERVED)
        attributes: dict[str, Value] = {ATTR_OBSERVATION: obs.name, ATTR_AUTHORITY: obs.authority.value}
        if obs.state is not None:
            attributes[ATTR_STATE] = obs.state.value
        yield LogEvent(
            event_id=f"{_qualified(run.source_id, run.run_key)}{OBSERVATION_ID_INFIX}{ordinal}",
            activity=activity_for_observation(obs.name),
            ts=ts,
            ts_basis=basis,
            actor_type=_AUTHORITY_ACTOR[obs.authority],
            objects=objects,
            lifecycle=LIFECYCLE_INSTANT,
            attributes=attributes,
        )


class DefaultProjector:
    """Projects ``AgentRecord`` and ``Run`` items to ``LogEvent`` rows."""

    projector_id = PROJECTOR_ID

    def project(self, items: Iterable[Union[AgentRecord, Run]]) -> Iterable[LogEvent]:
        stored = list(items)
        runs = {(i.source_id, i.run_key): i for i in stored if isinstance(i, Run)}
        events: list[LogEvent] = []
        for item in stored:
            if isinstance(item, AgentRecord):
                events.extend(_step_events(item, _resolve_run(item, runs)))
            elif isinstance(item, Run):
                events.extend(_observation_events(item))
            else:
                raise TypeError(f"cannot project a {type(item).__name__}")
        return events


def default_process_definitions() -> dict[str, ProcessDefinition]:
    """One ``ProcessDefinition`` per process of ``activities.json``, by key."""
    processes = load_activities()[ACTIVITIES_PROCESSES_KEY]
    return {
        key: ProcessDefinition(
            process_key=key,
            case_object_type=process[PROCESS_CASE_OBJECT_TYPE_KEY],
            activity_set=key,
        )
        for key, process in sorted(processes.items())
    }


def select_process(events: Iterable[LogEvent], definition: ProcessDefinition) -> list[LogEvent]:
    """The events of ``definition``'s case notion: ``ts_basis`` in
    ``include_ts_basis``, ``activity`` in the definition's activity set, and
    an object of ``case_object_type``. ``ValueError`` when ``activity_set``
    names no process of ``activities.json``."""
    processes = load_activities()[ACTIVITIES_PROCESSES_KEY]
    if definition.activity_set not in processes:
        raise ValueError(
            f"unknown activity set {definition.activity_set!r}; known: {', '.join(sorted(processes))}"
        )
    allowed = frozenset(processes[definition.activity_set][PROCESS_ACTIVITIES_KEY])
    return [
        e for e in events
        if e.ts_basis in definition.include_ts_basis
        and e.activity in allowed
        and any(o.type == definition.case_object_type for o in e.objects)
    ]
