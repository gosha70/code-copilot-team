"""agentic_records.protocols — what sources, evaluators, projectors, sinks
and judges look like, as the origin issue's "Protocols" section states.

All five protocols are ``runtime_checkable``, so ``isinstance`` checks
that an object carries every member (not the members' signatures).

``run_evaluator`` is not a protocol: it is how an ``Evaluator`` is run
under rules 2 and 8 (a requirement that is not met is "not measurable",
never zero).
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Mapping, Optional, Protocol, Sequence, Union, runtime_checkable
from .model import (
    EVAL_STATUS_NOT_MEASURABLE,
    AgentRecord,
    Capabilities,
    Driver,
    Evaluation,
    LogEvent,
    Run,
    Value,
    ref_of,
)
from .registry import capabilities_dict

EvalContext = Mapping[str, object]     # placeholder: store handle, rubric, judge, clock


@dataclass(frozen=True)
class RecordRef:                       # replaces SessionRef
    source_id: str
    native_id: str
    source_files: tuple[Path, ...]
    latest_mtime: float
    metadata: Mapping[str, Value] = field(default_factory=dict)


Loaded = Sequence[Union[AgentRecord, Run]]   # one ref may yield a run and its agent records


@runtime_checkable
class RecordSource(Protocol):          # replaces SessionAdapter
    source_id: str
    contract_version: str
    capabilities: Capabilities          # the source's ceiling; a record may declare less
    def discover(self, root: Optional[Path], *, since: Optional[str] = None) -> list[RecordRef]: ...
    def load(self, ref: RecordRef) -> Loaded: ...


@runtime_checkable
class Evaluator(Protocol):
    evaluator_id: str
    version: str
    kind: str                           # one of model.EVALUATION_KINDS
    requires: frozenset[str]            # Capabilities field names
    def applies_to(self, target: Union[AgentRecord, Run]) -> bool: ...
    def evaluate(self, target: Union[AgentRecord, Run], ctx: "EvalContext") -> Evaluation: ...


@runtime_checkable
class Projector(Protocol):             # records -> event log
    projector_id: str
    def project(self, items: Iterable[Union[AgentRecord, Run]]) -> Iterable[LogEvent]: ...


@runtime_checkable
class Sink(Protocol):                  # evaluations / log / feedback -> somewhere outside
    sink_id: str
    def write(self, items: Iterable[object], *, provenance: Mapping[str, Value]) -> Mapping[str, Value]: ...


@runtime_checkable
class Judge(Protocol):                 # TurnJudge keeps rate_turn; this is the shared transport
    judge_id: str
    def complete(self, prompt: str, *, timeout: int = 120) -> str: ...


#: ``inputs_seen`` keys of an evaluation that could not be measured.
INPUT_NOT_MEASURABLE_REASON = "not_measurable_reason"
INPUT_CAPABILITIES = "capabilities"
#: ``EvalContext`` key holding the ISO-8601 time stamped on ``created_at``.
CTX_CLOCK = "clock"

_HUMAN_TURNS = "human_turns"
_LIST_SEP = ", "


def _unmet_reason(evaluator: Evaluator, target: Union[AgentRecord, Run]) -> Optional[str]:
    """Why ``evaluator`` cannot be measured on ``target``, or ``None``."""
    requires = sorted(evaluator.requires)
    if isinstance(target, Run):
        if requires:
            return "a run carries no capabilities; the evaluator requires " + _LIST_SEP.join(requires)
        return None
    held = capabilities_dict(target.capabilities)
    unmet = [name for name in requires if held.get(name) is not True]
    if unmet:
        return "capability not True on the record: " + _LIST_SEP.join(unmet)
    if _HUMAN_TURNS in requires and target.driver is not Driver.HUMAN:
        return f"human_turns requires driver {Driver.HUMAN.value}, the record's driver is {target.driver.value}"
    return None


def run_evaluator(evaluator: Evaluator, target: Union[AgentRecord, Run], ctx: EvalContext) -> Evaluation:
    """Run ``evaluator`` on ``target`` under rules 2 and 8.

    When a name in ``evaluator.requires`` is not a ``Capabilities`` field
    whose value on the target record is ``True`` (``False``, ``None`` and an
    unknown name all count as unmet), when the target is a ``Run`` and
    ``requires`` is not empty, or when ``requires`` holds ``human_turns`` and
    the record's ``driver`` is not ``Driver.HUMAN``, the result is a
    ``not_measurable`` ``Evaluation`` with no metrics and the reason in
    ``inputs_seen``; ``evaluate`` is not called. Nothing is read from the
    record's ``kind``.
    """
    reason = _unmet_reason(evaluator, target)
    if reason is None:
        return evaluator.evaluate(target, ctx)
    seen: dict[str, Value] = {INPUT_NOT_MEASURABLE_REASON: reason}
    if isinstance(target, AgentRecord):
        held = capabilities_dict(target.capabilities)
        seen[INPUT_CAPABILITIES] = ",".join(name for name, value in held.items() if value is True)
    clock = ctx.get(CTX_CLOCK)
    return Evaluation(
        evaluator_id=evaluator.evaluator_id,
        evaluator_version=evaluator.version,
        kind=evaluator.kind,
        target=ref_of(target),
        status=EVAL_STATUS_NOT_MEASURABLE,
        inputs_seen=seen,
        created_at=clock if isinstance(clock, str) else None,
    )
