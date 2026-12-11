"""agentic_records.model — the records of the contract (draft 0.1).

Every enum and frozen dataclass below is the origin issue's draft
(gosha70/code-copilot-team#583), field for field: names, order,
annotations and defaults. The one deviation is ``LogEvent.ts``, which is
``Optional[str]`` because a step without a timestamp has none (rule 3).

Beside the records this module holds ``to_dict`` / ``from_dict`` (a
lossless plain-data form that keeps ``None`` apart from ``0``, ``False``
and ``""``), ``ref_of`` and ``step_key`` (how records are addressed), and
named constants for every closed string set the draft writes as ``str``.
"""

from __future__ import annotations

import collections.abc
import dataclasses
import functools
import typing
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Mapping, Optional, Union

CONTRACT_VERSION = "0.1.0"
Value = Union[bool, int, float, str, None]


class Kind(str, Enum):            # how the agent was started
    INTERACTIVE = "interactive"
    HEADLESS = "headless"
    SUBAGENT = "subagent"
    UNKNOWN = "unknown"


class Driver(str, Enum):          # who supplied the input turns
    HUMAN = "human"
    AUTOMATION = "automation"
    AGENT = "agent"
    UNKNOWN = "unknown"


class ActorType(str, Enum):       # who performed one step or observation
    HUMAN = "human"
    AGENT = "agent"
    MODEL_CALL = "model_call"
    PIPELINE = "pipeline"
    SCRIPT = "script"
    UNKNOWN = "unknown"


class StepType(str, Enum):
    PROMPT = "prompt"
    MESSAGE = "message"
    THOUGHT = "thought"
    TOOL_CALL = "tool_call"
    TOOL_RESULT = "tool_result"
    DELEGATION = "delegation"
    PERMISSION = "permission"
    HUMAN_INPUT = "human_input"
    USAGE = "usage"
    LIFECYCLE = "lifecycle"
    ERROR = "error"


class TimeBasis(str, Enum):       # where a timestamp came from; never fabricated
    OBSERVED = "observed"         # the source wrote it on the record
    RUNNER = "runner"             # the process that captured the stream stamped it on receipt
    BRACKETED = "bracketed"       # derived from neighbouring stamped records
    ORDER_ONLY = "order_only"     # no time; sequence only


class Authority(str, Enum):       # who asserts an observation
    PIPELINE = "pipeline"
    AGENT = "agent"
    HUMAN = "human"
    JUDGE = "judge"
    CODE = "code"


class ExpectationState(str, Enum):
    MET = "met"
    NOT_MET = "not_met"
    UNKNOWN = "unknown"
    WAIVED = "waived"
    UNEVALUATED = "unevaluated"


@dataclass(frozen=True)
class Capabilities:
    """What a source CAN provide. None = unknown, which evaluators treat as not measurable.
    Declared by every source; there is no default that answers 'no' on a source's behalf."""
    human_turns: Optional[bool]
    prompt: Optional[bool]
    tool_input: Optional[bool]
    tool_output: Optional[bool]
    tool_exit_status: Optional[bool]
    tool_duration: Optional[bool]
    thinking: Optional[bool]
    tokens: Optional[bool]
    cost: Optional[bool]
    timestamps: Optional[bool]
    turn_identity: Optional[bool]     # replaces SessionAdapter.exposes_turn_identity
    delegation: Optional[bool]


@dataclass(frozen=True)
class HarnessStamp:                   # generalises today's HarnessStamp
    harness_id: Optional[str] = None  # "cct", or another harness's id
    version: Optional[str] = None
    sha: Optional[str] = None
    instructions_digest: Optional[str] = None
    config_digest: Optional[str] = None
    cli: Optional[str] = None
    cli_version: Optional[str] = None
    mixed: bool = False


@dataclass(frozen=True)
class Usage:
    tokens_input: Optional[int] = None
    tokens_output: Optional[int] = None
    cache_read_tokens: Optional[int] = None
    cache_write_tokens: Optional[int] = None
    cost: Optional[float] = None
    cost_unit: Optional[str] = None    # "usd", "credits", ... ; never converted here


@dataclass(frozen=True)
class EntityRef:                       # addresses anything below, for feedback, observations, evaluations, links
    type: str                          # one of ENTITY_TYPES
    source_id: str
    key: str                           # native id; for a step "<native_id>#<seq>" (step_key)


@dataclass(frozen=True)
class ArtifactRef:
    kind: str                          # source-defined, e.g. "prompt", "events", "diff", "report", "verdict"
    path: Optional[str] = None
    digest: Optional[str] = None       # "sha256:<hex>"
    bytes: Optional[int] = None
    media_type: Optional[str] = None


@dataclass(frozen=True)
class Step:
    seq: int
    type: StepType
    actor: ActorType
    ts: Optional[str] = None           # ISO-8601 UTC
    ts_basis: TimeBasis = TimeBasis.ORDER_ONLY
    text: Optional[str] = None
    tool_name_raw: Optional[str] = None
    call_id: Optional[str] = None      # pairs TOOL_CALL with TOOL_RESULT
    input: Optional[Mapping[str, Any]] = None
    output: Optional[str] = None
    exit_status: Optional[int] = None
    is_error: Optional[bool] = None    # None = outcome not reported (fixes the "completed, no exit status" case)
    duration_ms: Optional[int] = None
    parent_seq: Optional[int] = None   # nesting: a tool result under its call, a delegated record under its step
    usage: Optional[Usage] = None
    attributes: Mapping[str, Value] = field(default_factory=dict)


@dataclass(frozen=True)
class LineageRef:
    relation: str                      # one of LINEAGE_RELATIONS
    target: EntityRef
    basis: str                         # which native field or record established it
    confidence: str                    # one of LINEAGE_CONFIDENCES


@dataclass(frozen=True)
class AgentRecord:                     # one agent execution: replaces RawSession
    source_id: str
    native_id: str
    kind: Kind
    kind_basis: str
    driver: Driver
    capabilities: Capabilities
    steps: tuple[Step, ...]
    role: Optional[str] = None         # source-defined: "reviewer", "producer", "critic", ...
    agent: Optional[str] = None
    model: Optional[str] = None
    effort: Optional[str] = None
    engine: Optional[str] = None
    harness: Optional[HarnessStamp] = None
    project: Optional[str] = None
    started_at: Optional[str] = None
    ended_at: Optional[str] = None
    status: Optional[str] = None       # native, verbatim
    stop_reason: Optional[str] = None  # native, verbatim
    run_key: Optional[str] = None
    usage: Optional[Usage] = None      # totals when the source reports only totals
    artifacts: tuple[ArtifactRef, ...] = ()
    lineage: tuple[LineageRef, ...] = ()
    source_files: tuple[str, ...] = ()
    attributes: Mapping[str, Value] = field(default_factory=dict)


@dataclass(frozen=True)
class Subject:                         # what a run worked on
    type: str                          # "ticket" | "change" | "repository" | "task" | "benchmark_task"
    key: str
    url: Optional[str] = None


@dataclass(frozen=True)
class Expectation:                     # generalises expectation / expectation_result
    id: str                            # e.g. "AC-1", "FR-3"
    source: str                        # "ticket" | "spec" | "request" | "prompt"
    statement_digest: Optional[str] = None
    statement: Optional[str] = None    # only when it can be recovered and matches the digest
    authority: Authority = Authority.HUMAN


@dataclass(frozen=True)
class Observation:                     # a fact about the work, at a time, from an authority
    target: EntityRef
    name: str                          # source vocabulary: "check.unit_tests", "change.merged", "finding.accepted"
    value: Value
    authority: Authority
    observed_at: Optional[str] = None
    final: bool = False                # no later observation can change it
    expectation_id: Optional[str] = None
    state: Optional[ExpectationState] = None
    evidence: Optional[ArtifactRef] = None
    attributes: Mapping[str, Value] = field(default_factory=dict)


@dataclass(frozen=True)
class AgentSlot:
    record: EntityRef
    role: Optional[str]
    seq: int


@dataclass(frozen=True)
class Run:                             # a unit of work over one or more agent records
    source_id: str
    run_key: str
    workflow: str
    agents: tuple[AgentSlot, ...]
    job_type: Optional[str] = None
    trigger: Optional[str] = None
    subjects: tuple[Subject, ...] = ()
    harness: Optional[HarnessStamp] = None
    started_at: Optional[str] = None
    ended_at: Optional[str] = None
    outcome: Optional[str] = None      # the producer's own word, verbatim; never collapsed to pass/fail
    expectations: tuple[Expectation, ...] = ()
    observations: tuple[Observation, ...] = ()
    usage: Optional[Usage] = None
    artifacts: tuple[ArtifactRef, ...] = ()
    attributes: Mapping[str, Value] = field(default_factory=dict)


@dataclass(frozen=True)
class Feedback:                        # generalises feedback.py: any EntityRef is a target
    target: EntityRef
    name: str
    value: Value
    source: str                        # one of FEEDBACK_SOURCES
    source_id: Optional[str] = None
    rationale: Optional[str] = None
    supersedes: Optional[str] = None


@dataclass(frozen=True)
class Metric:
    name: str
    value: Value
    unit: Optional[str] = None
    measurable: str = "yes"            # one of MEASURABLE_VALUES
    reason: Optional[str] = None


@dataclass(frozen=True)
class Finding:
    code: str                          # closed set, owned by the evaluator
    severity: str                      # one of SEVERITIES
    evidence: tuple[EntityRef, ...] = ()
    count: int = 1


@dataclass(frozen=True)
class Evaluation:
    evaluator_id: str
    evaluator_version: str
    kind: str                          # one of EVALUATION_KINDS
    target: EntityRef
    status: str                        # one of EVALUATION_STATUSES
    metrics: tuple[Metric, ...] = ()
    findings: tuple[Finding, ...] = ()
    rubric_id: Optional[str] = None
    rubric_digest: Optional[str] = None
    judge_model: Optional[str] = None
    inputs_seen: Mapping[str, Value] = field(default_factory=dict)   # what the evaluator read: capabilities, chars, truncation
    created_at: Optional[str] = None


@dataclass(frozen=True)
class EventObject:
    type: str                          # "run" | "agent_record" | "subject:ticket" | "subject:change" | ...
    key: str
    qualifier: Optional[str] = None    # role of the object in the event


@dataclass(frozen=True)
class LogEvent:                        # object-centric event log row (OCEL 2.0 shape)
    event_id: str
    activity: str                      # from vocab/activities.json, never a raw tool name
    ts: Optional[str]                  # None only with ts_basis ORDER_ONLY (rule 3)
    ts_basis: TimeBasis
    actor_type: ActorType
    objects: tuple[EventObject, ...]
    lifecycle: str = "complete"        # one of LIFECYCLES
    actor_id: Optional[str] = None
    attributes: Mapping[str, Value] = field(default_factory=dict)


@dataclass(frozen=True)
class ProcessDefinition:               # one case notion projected from the log
    process_key: str
    case_object_type: str
    activity_set: str                  # a process key of vocab/activities.json
    include_ts_basis: tuple[TimeBasis, ...] = (TimeBasis.OBSERVED, TimeBasis.RUNNER)
    case_attributes: tuple[str, ...] = ()


# ── closed string sets the draft writes as ``str`` ──────────────────────

# EntityRef.type
ENTITY_RUN = "run"
ENTITY_AGENT_RECORD = "agent_record"
ENTITY_STEP = "step"
ENTITY_ARTIFACT = "artifact"
ENTITY_SUBJECT = "subject"
ENTITY_OBSERVATION = "observation"
ENTITY_TYPES = (
    ENTITY_RUN, ENTITY_AGENT_RECORD, ENTITY_STEP,
    ENTITY_ARTIFACT, ENTITY_SUBJECT, ENTITY_OBSERVATION,
)

# Evaluation.kind
EVAL_KIND_FACTS = "facts"
EVAL_KIND_OUTCOME = "outcome"
EVAL_KIND_JUDGE = "judge"
EVALUATION_KINDS = (EVAL_KIND_FACTS, EVAL_KIND_OUTCOME, EVAL_KIND_JUDGE)

# Evaluation.status
EVAL_STATUS_COMPLETED = "completed"
EVAL_STATUS_NOT_MEASURABLE = "not_measurable"
EVAL_STATUS_FAILED = "failed"
EVALUATION_STATUSES = (
    EVAL_STATUS_COMPLETED, EVAL_STATUS_NOT_MEASURABLE, EVAL_STATUS_FAILED,
)

# Metric.measurable (the draft's default "yes" is MEASURABLE_YES)
MEASURABLE_YES = "yes"
MEASURABLE_LOWER_BOUND = "lower_bound"
MEASURABLE_NO = "no"
MEASURABLE_VALUES = (MEASURABLE_YES, MEASURABLE_LOWER_BOUND, MEASURABLE_NO)

# Finding.severity
SEVERITY_HIGH = "high"
SEVERITY_MEDIUM = "medium"
SEVERITY_LOW = "low"
SEVERITY_INFO = "info"
SEVERITIES = (SEVERITY_HIGH, SEVERITY_MEDIUM, SEVERITY_LOW, SEVERITY_INFO)

# LineageRef.relation
LINEAGE_DELEGATED_BY = "delegated_by"
LINEAGE_LAUNCHED_BY = "launched_by"
LINEAGE_RESUMED_FROM = "resumed_from"
LINEAGE_RETRY_OF = "retry_of"
LINEAGE_REVISION_OF = "revision_of"
LINEAGE_REVIEWS = "reviews"
LINEAGE_RELATIONS = (
    LINEAGE_DELEGATED_BY, LINEAGE_LAUNCHED_BY, LINEAGE_RESUMED_FROM,
    LINEAGE_RETRY_OF, LINEAGE_REVISION_OF, LINEAGE_REVIEWS,
)

# LineageRef.confidence
CONFIDENCE_EXACT = "exact"
CONFIDENCE_MATCHED = "matched"
CONFIDENCE_HEURISTIC = "heuristic"
LINEAGE_CONFIDENCES = (CONFIDENCE_EXACT, CONFIDENCE_MATCHED, CONFIDENCE_HEURISTIC)

# LogEvent.lifecycle (the draft's default "complete" is LIFECYCLE_COMPLETE)
LIFECYCLE_START = "start"
LIFECYCLE_COMPLETE = "complete"
LIFECYCLE_INSTANT = "instant"
LIFECYCLES = (LIFECYCLE_START, LIFECYCLE_COMPLETE, LIFECYCLE_INSTANT)

# Feedback.source
FEEDBACK_SOURCE_HUMAN = "human"
FEEDBACK_SOURCE_JUDGE = "judge"
FEEDBACK_SOURCE_CODE = "code"
FEEDBACK_SOURCES = (FEEDBACK_SOURCE_HUMAN, FEEDBACK_SOURCE_JUDGE, FEEDBACK_SOURCE_CODE)

STEP_KEY_SEP = "#"


# ── addressing ──────────────────────────────────────────────────────────


def step_key(native_id: str, seq: int) -> str:
    """The ``EntityRef.key`` of step ``seq`` of record ``native_id``."""
    return f"{native_id}{STEP_KEY_SEP}{seq}"


def ref_of(item: Union[AgentRecord, Run]) -> EntityRef:
    """The ``EntityRef`` that addresses an ``AgentRecord`` or a ``Run``."""
    if isinstance(item, AgentRecord):
        return EntityRef(ENTITY_AGENT_RECORD, item.source_id, item.native_id)
    if isinstance(item, Run):
        return EntityRef(ENTITY_RUN, item.source_id, item.run_key)
    raise TypeError(f"ref_of needs an AgentRecord or a Run, got {type(item).__name__}")


# ── plain-data form ─────────────────────────────────────────────────────


def to_dict(record: Any) -> dict[str, Any]:
    """A record as plain data: enums as values, tuples as lists, nested
    records as dicts, every field present and ``None`` kept as ``None``."""
    if not dataclasses.is_dataclass(record) or isinstance(record, type):
        raise TypeError(f"to_dict needs a record instance, got {type(record).__name__}")
    return _plain(record)


def _plain(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return {f.name: _plain(getattr(value, f.name)) for f in dataclasses.fields(value)}
    if isinstance(value, Mapping):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def from_dict(cls: type, data: Mapping[str, Any]) -> Any:
    """Rebuild a record of type ``cls`` from ``to_dict`` output.

    Nested records, enums and tuples are rebuilt from the annotations.
    Raises ``ValueError`` for a missing required field, an unknown enum
    value or a value of the wrong shape; unknown keys are ignored (a 0.1
    reader accepts a later minor version's document).
    """
    if not (isinstance(cls, type) and dataclasses.is_dataclass(cls)):
        raise TypeError(f"from_dict needs a record class, got {cls!r}")
    return _build(cls, data, cls.__name__)


def _build(cls: type, data: Any, path: str) -> Any:
    if not isinstance(data, Mapping):
        raise ValueError(f"{path}: expected an object, got {type(data).__name__}")
    hints = _hints(cls)
    kwargs: dict[str, Any] = {}
    for f in dataclasses.fields(cls):
        if f.name not in data:
            if f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING:
                raise ValueError(f"{path}: missing required field {f.name!r}")
            continue
        kwargs[f.name] = _convert(hints[f.name], data[f.name], f"{path}.{f.name}")
    return cls(**kwargs)


@functools.lru_cache(maxsize=None)
def _hints(cls: type) -> dict[str, Any]:
    return typing.get_type_hints(cls)


def _convert(tp: Any, value: Any, path: str) -> Any:
    if tp is Any:
        return value
    origin = typing.get_origin(tp)
    if origin is Union:
        args = typing.get_args(tp)
        if value is None:
            if type(None) in args:
                return None
            raise ValueError(f"{path}: null is not allowed")
        rest = [a for a in args if a is not type(None)]
        if len(rest) == 1:
            return _convert(rest[0], value, path)
        if all(a in _SCALARS for a in rest):
            if isinstance(value, tuple(rest)):
                return value
            raise ValueError(f"{path}: expected a scalar value, got {type(value).__name__}")
        raise TypeError(f"{path}: unsupported annotation {tp!r}")
    if value is None:
        raise ValueError(f"{path}: null is not allowed")
    if origin is tuple:
        if not isinstance(value, (list, tuple)):
            raise ValueError(f"{path}: expected a list, got {type(value).__name__}")
        item_type = typing.get_args(tp)[0]
        return tuple(_convert(item_type, v, f"{path}[{i}]") for i, v in enumerate(value))
    if origin is not None and origin is collections.abc.Mapping:
        if not isinstance(value, Mapping):
            raise ValueError(f"{path}: expected an object, got {type(value).__name__}")
        return dict(value)
    if isinstance(tp, type) and issubclass(tp, Enum):
        try:
            return tp(value)
        except ValueError:
            allowed = ", ".join(m.value for m in tp)
            raise ValueError(f"{path}: {value!r} is not one of {allowed}") from None
    if isinstance(tp, type) and dataclasses.is_dataclass(tp):
        return _build(tp, value, path)
    if tp is float:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
        raise ValueError(f"{path}: expected a number, got {type(value).__name__}")
    if tp is int:
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        raise ValueError(f"{path}: expected an integer, got {type(value).__name__}")
    if tp in (str, bool):
        if isinstance(value, tp):
            return value
        raise ValueError(f"{path}: expected {tp.__name__}, got {type(value).__name__}")
    raise TypeError(f"{path}: unsupported annotation {tp!r}")


_SCALARS = (bool, int, float, str)
