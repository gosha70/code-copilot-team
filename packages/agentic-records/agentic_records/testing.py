"""agentic_records.testing — the conformance kit and sample records.

``assert_source_conforms(source, root)`` discovers and loads everything a
``RecordSource`` yields under ``root`` and checks it against the contract;
each violation is an ``AssertionError`` whose message starts with the
rule's name in brackets (the ``RULE_*`` constants). A source's
``contract_version`` is compatible when it is ``MAJOR.MINOR.PATCH`` with
the kit's major and, while the major is 0, the kit's minor too.
``sample_records()``
holds one instance of every top-level record type, for schema checks and
for consumers' own tests.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import Any, Mapping, Optional, Union

from .model import (
    CONFIDENCE_EXACT,
    CONTRACT_VERSION,
    ENTITY_AGENT_RECORD,
    ENTITY_RUN,
    ENTITY_STEP,
    EVAL_KIND_FACTS,
    EVAL_STATUS_COMPLETED,
    FEEDBACK_SOURCE_HUMAN,
    LINEAGE_RESUMED_FROM,
    MEASURABLE_LOWER_BOUND,
    SEVERITY_LOW,
    ActorType,
    AgentRecord,
    AgentSlot,
    ArtifactRef,
    Authority,
    Capabilities,
    Driver,
    EntityRef,
    Evaluation,
    EventObject,
    Expectation,
    ExpectationState,
    Feedback,
    Finding,
    HarnessStamp,
    Kind,
    LineageRef,
    LogEvent,
    Metric,
    Observation,
    ProcessDefinition,
    Run,
    Step,
    StepType,
    Subject,
    TimeBasis,
    Usage,
    from_dict,
    ref_of,
    step_key,
    to_dict,
)
from .builtin.ocel import _iso_utc
from .protocols import RecordRef, RecordSource

# ── rule names (the bracketed prefix of every failure message) ─────────

RULE_PROTOCOL = "RecordSource protocol"
RULE_SOURCE_ID = "source_id declared"
RULE_CONTRACT_VERSION = "contract_version compatible"
RULE_CAPABILITIES = "Capabilities declared"
RULE_CAPABILITY_VALUE = "capability value True/False/None"
RULE_REF = "RecordRef of this source"
RULE_REF_FILES = "RecordRef files exist"
RULE_ITEM_TYPE = "item is AgentRecord or Run"
RULE_ITEM_SOURCE_ID = "item carries the source's id"
RULE_CAPABILITY_CEILING = "record capability within the source's"
RULE_STEP_SEQ_REPEATED = "step seq not repeated"
RULE_STEP_SEQ_ORDER = "step seq strictly increasing"
RULE_PARENT_SEQ = "parent_seq names an earlier step"
RULE_TIMESTAMP_BASIS = "timestamp matches ts_basis"
#: The same reading as the OCEL sink's, which can write no other time.
RULE_TIMESTAMP_TIME = "timestamp is an ISO-8601 time with a time of day"
RULE_TOOL_RESULT_PAIRED = "tool_result has a matching tool_call"
#: A CONFORMING source yields at most one ``tool_result`` per ``tool_call``. A
#: consumer tolerates a second (``compat.group_turns`` pairs the first and
#: leaves the rest unpaired), so this rule holds a source to more than a
#: consumer needs: that is intended.
RULE_TOOL_RESULT_UNIQUE = "tool_call has at most one tool_result"
RULE_ENUM_MEMBER = "enum field holds an enum member"
RULE_ATTRIBUTE_VALUE = "attribute value is a scalar"
RULE_OBSERVATION_EXPECTATION = "observation expectation_id names an expectation"
RULE_ROUND_TRIP = "to_dict/from_dict round trip"

_CAPABILITY_FIELDS = tuple(f.name for f in dataclasses.fields(Capabilities))
_CAPABILITY_VALUES = (True, False, None)
_SCALAR_TYPES = (bool, int, float, str)


def _fail(rule: str, detail: str) -> None:
    raise AssertionError(f"[{rule}] {detail}")


def _check(ok: bool, rule: str, detail: str) -> None:
    if not ok:
        _fail(rule, detail)


# ── conformance ────────────────────────────────────────────────────────


def _version_parts(version: Any) -> Optional[tuple[int, int]]:
    parts = str(version).split(".")
    if len(parts) != 3 or not all(p.isdigit() for p in parts):
        return None
    return int(parts[0]), int(parts[1])


def _check_capabilities(caps: Any, where: str) -> None:
    _check(isinstance(caps, Capabilities), RULE_CAPABILITIES,
           f"{where} has no Capabilities (got {type(caps).__name__})")
    for name in _CAPABILITY_FIELDS:
        value = getattr(caps, name)
        _check(any(value is v for v in _CAPABILITY_VALUES), RULE_CAPABILITY_VALUE,
               f"{where} capability {name}={value!r}")


def _check_enums(obj: Any, fields: Mapping[str, type], where: str, *, optional: tuple[str, ...] = ()) -> None:
    """Each named field holds a member of its enum, not the member's value
    (``"tool_result"`` is not ``StepType.TOOL_RESULT``: every rule that
    compares members would silently skip it)."""
    for name, enum_type in fields.items():
        value = getattr(obj, name)
        _check(isinstance(value, enum_type) or (name in optional and value is None),
               RULE_ENUM_MEMBER, f"{where} {name}={value!r} is not a {enum_type.__name__} member")


def _check_attributes(attributes: Mapping[str, Any], where: str) -> None:
    for key, value in attributes.items():
        _check(value is None or isinstance(value, _SCALAR_TYPES), RULE_ATTRIBUTE_VALUE,
               f"{where} attribute {key!r} is {type(value).__name__}")


def _check_round_trip(item: Any, where: str) -> None:
    try:
        back = from_dict(type(item), to_dict(item))
    except (TypeError, ValueError) as exc:
        _fail(RULE_ROUND_TRIP, f"{where}: {exc}")
    _check(back == item, RULE_ROUND_TRIP, f"{where} does not read back equal")


def _check_source(source: Any) -> None:
    # Capabilities first: a source without them is that violation, not
    # merely a missing protocol member.
    _check_capabilities(getattr(source, "capabilities", None),
                        f"source {getattr(source, 'source_id', type(source).__name__)!r}")
    _check(isinstance(source, RecordSource), RULE_PROTOCOL,
           f"{type(source).__name__} lacks a RecordSource member")
    _check(isinstance(source.source_id, str) and bool(source.source_id), RULE_SOURCE_ID,
           f"source_id is {source.source_id!r}")
    theirs, ours = _version_parts(source.contract_version), _version_parts(CONTRACT_VERSION)
    compatible = theirs is not None and theirs[0] == ours[0] and (ours[0] != 0 or theirs[1] == ours[1])
    _check(compatible, RULE_CONTRACT_VERSION,
           f"{source.contract_version!r} is not compatible with {CONTRACT_VERSION}")


def _check_ref(ref: Any, source_id: str) -> None:
    _check(isinstance(ref, RecordRef) and ref.source_id == source_id, RULE_REF,
           f"{ref!r} is not a RecordRef of {source_id!r}")
    for path in ref.source_files:
        _check(Path(path).exists(), RULE_REF_FILES, f"{ref.native_id}: {path} does not exist")


def _check_steps(record: AgentRecord, where: str) -> None:
    seen: dict[int, Step] = {}
    call_ids: set[str] = set()
    call_seq_of: dict[str, int] = {}
    resulted: set[int] = set()
    last: Optional[int] = None
    for step in record.steps:
        here = f"{where} step {step.seq}"
        _check_enums(step, {"type": StepType, "actor": ActorType, "ts_basis": TimeBasis}, here)
        _check(step.seq not in seen, RULE_STEP_SEQ_REPEATED, f"{here} repeats seq {step.seq}")
        _check(last is None or step.seq > last, RULE_STEP_SEQ_ORDER,
               f"{here} follows step {last}")
        last = step.seq
        _check(step.parent_seq is None or step.parent_seq in seen, RULE_PARENT_SEQ,
               f"{here} parent_seq {step.parent_seq} names no earlier step")
        order_only = step.ts_basis is TimeBasis.ORDER_ONLY
        _check(order_only == (step.ts is None), RULE_TIMESTAMP_BASIS,
               f"{here} has ts={step.ts!r} with ts_basis {step.ts_basis.value}")
        _check(order_only or _iso_utc(step.ts) is not None, RULE_TIMESTAMP_TIME,
               f"{here} has ts={step.ts!r} with ts_basis {step.ts_basis.value}")
        if step.type is StepType.TOOL_RESULT:
            parent = seen.get(step.parent_seq) if step.parent_seq is not None else None
            parent_call = parent is not None and parent.type is StepType.TOOL_CALL
            paired = parent_call or (step.call_id is not None and step.call_id in call_ids)
            _check(paired, RULE_TOOL_RESULT_PAIRED,
                   f"{here} (call_id {step.call_id!r}) has no matching tool_call")
            if parent_call and step.call_id is not None and parent.call_id is not None:
                _check(step.call_id == parent.call_id, RULE_TOOL_RESULT_PAIRED,
                       f"{here} has call_id {step.call_id!r}; its parent tool_call "
                       f"{step.parent_seq} has {parent.call_id!r}")
            call_seq = parent.seq if parent_call else call_seq_of[step.call_id]
            _check(call_seq not in resulted, RULE_TOOL_RESULT_UNIQUE,
                   f"{here} is a second tool_result for tool_call {call_seq}")
            resulted.add(call_seq)
        if step.type is StepType.TOOL_CALL and step.call_id is not None:
            call_ids.add(step.call_id)
            call_seq_of[step.call_id] = step.seq
        _check_attributes(step.attributes, here)
        seen[step.seq] = step


def _check_record(record: AgentRecord, source: Any) -> None:
    where = f"record {record.native_id!r}"
    _check(record.source_id == source.source_id, RULE_ITEM_SOURCE_ID,
           f"{where} has source_id {record.source_id!r}")
    _check_enums(record, {"kind": Kind, "driver": Driver}, where)
    _check_capabilities(record.capabilities, where)
    for name in _CAPABILITY_FIELDS:
        declared = getattr(source.capabilities, name)
        _check(not (getattr(record.capabilities, name) is True and declared is False),
               RULE_CAPABILITY_CEILING, f"{where} declares {name}=True; its source declares False")
    _check_steps(record, where)
    _check_attributes(record.attributes, where)


def _check_run(run: Run, source: Any) -> None:
    where = f"run {run.run_key!r}"
    _check(run.source_id == source.source_id, RULE_ITEM_SOURCE_ID,
           f"{where} has source_id {run.source_id!r}")
    expectation_ids = {e.id for e in run.expectations}
    for expectation in run.expectations:
        _check_enums(expectation, {"authority": Authority}, f"{where} expectation {expectation.id!r}")
    for index, obs in enumerate(run.observations):
        _check_enums(obs, {"authority": Authority, "state": ExpectationState},
                     f"{where} observation {index}", optional=("state",))
        _check(obs.expectation_id is None or obs.expectation_id in expectation_ids,
               RULE_OBSERVATION_EXPECTATION,
               f"{where} observation {index} ({obs.name}) names {obs.expectation_id!r}")
        _check_attributes(obs.attributes, f"{where} observation {index}")
    _check_attributes(run.attributes, where)


def assert_source_conforms(source: Any, root: Optional[Path]) -> dict[str, Any]:
    """Check ``source`` and everything it yields under ``root``.

    Raises ``AssertionError`` naming the violated rule; returns a summary
    ``{"source_id", "refs", "agent_records", "runs", "steps"}``.
    """
    _check_source(source)
    refs = source.discover(root)
    counts = {"refs": 0, "agent_records": 0, "runs": 0, "steps": 0}
    for ref in refs:
        _check_ref(ref, source.source_id)
        counts["refs"] += 1
        for item in source.load(ref):
            if isinstance(item, AgentRecord):
                _check_record(item, source)
                counts["agent_records"] += 1
                counts["steps"] += len(item.steps)
                where = f"record {item.native_id!r}"
            elif isinstance(item, Run):
                _check_run(item, source)
                counts["runs"] += 1
                where = f"run {item.run_key!r}"
            else:
                _fail(RULE_ITEM_TYPE, f"{ref.native_id} yielded a {type(item).__name__}")
            _check_round_trip(item, where)
    return {"source_id": source.source_id, **counts}


# ── samples ────────────────────────────────────────────────────────────

SAMPLE_SOURCE_ID = "sample"
SAMPLE_NATIVE_ID = "sample-record-1"
SAMPLE_RUN_KEY = "sample-run-1"
_T0 = "2026-12-07T10:00:00Z"
_T1 = "2026-12-07T10:00:05Z"
_T2 = "2026-12-07T10:01:00Z"


def sample_capabilities() -> Capabilities:
    """Every field set, each of True, False and None present."""
    return Capabilities(
        human_turns=True, prompt=True, tool_input=True, tool_output=True,
        tool_exit_status=True, tool_duration=None, thinking=False, tokens=True,
        cost=True, timestamps=True, turn_identity=None, delegation=False,
    )


def sample_agent_record() -> AgentRecord:
    """An ``AgentRecord`` holding one step of every ``StepType``."""
    usage = Usage(tokens_input=12, tokens_output=0, cache_read_tokens=None,
                  cache_write_tokens=0, cost=0.25, cost_unit="credits")
    steps = (
        Step(0, StepType.LIFECYCLE, ActorType.SCRIPT, ts=_T0, ts_basis=TimeBasis.OBSERVED,
             attributes={"event": "run_started"}),
        Step(1, StepType.PROMPT, ActorType.HUMAN, ts=_T0, ts_basis=TimeBasis.RUNNER,
             text="List the files."),
        Step(2, StepType.THOUGHT, ActorType.AGENT, text="I should run ls."),
        Step(3, StepType.TOOL_CALL, ActorType.AGENT, tool_name_raw="execute", call_id="c1",
             input={"command": "ls", "args": ["-l"]}),
        Step(4, StepType.PERMISSION, ActorType.AGENT, call_id="c1", text="Allow ls?"),
        Step(5, StepType.HUMAN_INPUT, ActorType.HUMAN, text="yes"),
        Step(6, StepType.TOOL_RESULT, ActorType.AGENT, ts=_T1, ts_basis=TimeBasis.BRACKETED,
             call_id="c1", output="a.txt", exit_status=0, is_error=False, duration_ms=0,
             parent_seq=3),
        Step(7, StepType.DELEGATION, ActorType.AGENT, text="ask the reviewer",
             attributes={"delegate": "reviewer"}),
        Step(8, StepType.MESSAGE, ActorType.AGENT, text="One file: a.txt."),
        Step(9, StepType.ERROR, ActorType.SCRIPT, text="minor warning", is_error=True),
        Step(10, StepType.USAGE, ActorType.SCRIPT, usage=usage),
        Step(11, StepType.LIFECYCLE, ActorType.SCRIPT, ts=_T2, ts_basis=TimeBasis.OBSERVED,
             duration_ms=60000, attributes={"event": "run_finished", "ok": True, "n": 1.5}),
    )
    return AgentRecord(
        source_id=SAMPLE_SOURCE_ID,
        native_id=SAMPLE_NATIVE_ID,
        kind=Kind.HEADLESS,
        kind_basis="sample: started without a terminal",
        driver=Driver.AUTOMATION,
        capabilities=sample_capabilities(),
        steps=steps,
        role="producer",
        agent="sample-agent",
        model="sample-model",
        effort="high",
        engine="v3",
        harness=HarnessStamp(harness_id="other", version="1.0", cli="sample-cli",
                             cli_version="3.8.1", mixed=False),
        project="/work/sample",
        started_at=_T0,
        ended_at=_T2,
        status="success",
        stop_reason="end_turn",
        run_key=SAMPLE_RUN_KEY,
        usage=usage,
        artifacts=(ArtifactRef(kind="events", path="events.jsonl",
                               digest="sha256:" + "0" * 64, bytes=0, media_type="application/x-ndjson"),),
        lineage=(LineageRef(relation=LINEAGE_RESUMED_FROM,
                            target=EntityRef(ENTITY_AGENT_RECORD, SAMPLE_SOURCE_ID, "sample-record-0"),
                            basis="sessionId", confidence=CONFIDENCE_EXACT),),
        source_files=("events.jsonl",),
        attributes={"title": "sample", "retries": 0, "flag": False, "none": None},
    )


def sample_run() -> Run:
    """A ``Run`` with agents, subjects, expectations and observations."""
    record_ref = ref_of(sample_agent_record())
    run_ref = EntityRef(ENTITY_RUN, SAMPLE_SOURCE_ID, SAMPLE_RUN_KEY)
    return Run(
        source_id=SAMPLE_SOURCE_ID,
        run_key=SAMPLE_RUN_KEY,
        workflow="sample-workflow",
        agents=(AgentSlot(record=record_ref, role="producer", seq=0),
                AgentSlot(record=EntityRef(ENTITY_AGENT_RECORD, SAMPLE_SOURCE_ID, "x"),
                          role=None, seq=1)),
        job_type="build",
        trigger="schedule",
        subjects=(Subject("ticket", "T-1", url="https://example.invalid/T-1"),
                  Subject("change", "42")),
        harness=HarnessStamp(harness_id="cct", version="2.1.0", sha="abc", config_digest="d"),
        started_at=_T0,
        ended_at=_T2,
        outcome="partial",
        expectations=(Expectation("FR-1", "spec", statement_digest="sha256:" + "1" * 64,
                                  statement="It works.", authority=Authority.HUMAN),
                      Expectation("AC-2", "ticket")),
        observations=(
            Observation(run_ref, "verifier.test", True, Authority.PIPELINE, observed_at=_T1,
                        expectation_id="FR-1", state=ExpectationState.MET,
                        evidence=ArtifactRef(kind="log", path="fr1.log"),
                        attributes={"ordinal": 0}),
            Observation(run_ref, "change.merged", False, Authority.CODE, final=True),
            Observation(run_ref, "check.lint", 0, Authority.PIPELINE,
                        expectation_id="AC-2", state=ExpectationState.UNKNOWN),
        ),
        usage=Usage(cost=1.5, cost_unit="usd"),
        artifacts=(ArtifactRef(kind="report"),),
        attributes={"attempt_id": "a1"},
    )


def sample_records() -> list[Union[AgentRecord, Run, Observation, Feedback, Evaluation,
                                   LogEvent, ProcessDefinition]]:
    """One instance of every top-level record type (the seven with a schema)."""
    record = sample_agent_record()
    run = sample_run()
    step_ref = EntityRef(ENTITY_STEP, SAMPLE_SOURCE_ID, step_key(SAMPLE_NATIVE_ID, 6))
    return [
        record,
        run,
        Observation(ref_of(run), "change.verdict", "approved", Authority.HUMAN,
                    observed_at=_T2, attributes={"note": "fine"}),
        Feedback(target=step_ref, name="helpful", value=True, source=FEEDBACK_SOURCE_HUMAN,
                 source_id="reviewer-1", rationale="clear", supersedes=None),
        Evaluation(
            evaluator_id="headless.trajectory",
            evaluator_version=CONTRACT_VERSION,
            kind=EVAL_KIND_FACTS,
            target=ref_of(record),
            status=EVAL_STATUS_COMPLETED,
            metrics=(Metric("repeated_commands", 0),
                     Metric("failures_observed", 1, measurable=MEASURABLE_LOWER_BOUND,
                            reason="one result reports no outcome")),
            findings=(Finding("TOOL_FAILURE", SEVERITY_LOW, evidence=(step_ref,), count=1),),
            rubric_id=None,
            judge_model=None,
            inputs_seen={"tool_input": True, "steps": 12},
            created_at=_T2,
        ),
        LogEvent(
            event_id=f"{SAMPLE_SOURCE_ID}:{SAMPLE_NATIVE_ID}#6",
            activity="run command",
            ts=_T1,
            ts_basis=TimeBasis.BRACKETED,
            actor_type=ActorType.AGENT,
            objects=(EventObject("agent_record", f"{SAMPLE_SOURCE_ID}:{SAMPLE_NATIVE_ID}"),
                     EventObject("run", f"{SAMPLE_SOURCE_ID}:{SAMPLE_RUN_KEY}", qualifier="part_of")),
            actor_id="sample-agent",
            attributes={"tool": "bash", "exit_status": 0},
        ),
        ProcessDefinition(process_key="agent", case_object_type="agent_record",
                          activity_set="agent", case_attributes=("project",)),
    ]
