"""agentic_records.protocols — what sources, evaluators, projectors, sinks
and judges look like, as the origin issue's "Protocols" section states.

All five protocols are ``runtime_checkable``, so ``isinstance`` checks
that an object carries every member (not the members' signatures).
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Mapping, Optional, Protocol, Sequence, Union, runtime_checkable
from .model import AgentRecord, Capabilities, Evaluation, LogEvent, Run, Value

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
