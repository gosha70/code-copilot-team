"""agentic_records.compat — the transition layer between Session Analytics'
legacy session shape and the record contract.

The five legacy types (``SessionRef``, ``RawToolCall``, ``RawTurn``,
``RawHarnessStamp`` and ``RawSession``) live here, field for field as
Session Analytics defined them, because the package cannot import Session
Analytics; ``session_analytics.contracts`` re-exports them under their old
names (``RawHarnessStamp`` as ``HarnessStamp``).

``from_raw_session`` turns a ``RawSession`` into an ``AgentRecord`` and
``to_raw_session`` turns it back, losslessly for records
``from_raw_session`` built: every legacy field with no contract field
rides in a ``compat.``-prefixed attribute (the prefix is reserved for this
module). A record without ``compat.metadata_json`` (a native source) is
not lossless: it is grouped into turns by ``group_turns``, the Studio
rule, each turn's ``content_length`` is the length of its text, and only
the record's scalar, non-``compat.`` attributes become metadata.
``LegacyAdapterSource`` presents a legacy adapter as a
``RecordSource``; ``SourceSessionAdapter`` presents a ``RecordSource`` to
legacy callers.

Null-vs-zero discipline (rule 1): ``None`` means "the source did not
provide this signal"; ``0``/``False`` mean "provided and zero/false".
Nothing here coerces one to the other, and no timestamp is invented
(rule 3).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional

from .model import (
    CONTRACT_VERSION,
    ActorType,
    AgentRecord,
    Capabilities,
    Driver,
    HarnessStamp,
    Kind,
    Step,
    StepType,
    TimeBasis,
    Usage,
)
from .protocols import RecordRef


# ── Discovery primitive ────────────────────────────────────────────────


@dataclass(frozen=True)
class SessionRef:
    """A cheap handle to one logical session, produced by ``discover``.

    ``discover`` must be cheap (a directory glob / index query) so the
    incremental layer can decide whether to ``load`` (full parse) at all.
    A logical session may span multiple source files (Claude Code writes
    one JSONL per continuation but they share a ``sessionId``);
    ``source_files`` lists every file that contributes, and
    ``latest_mtime`` is the max mtime across them — the incremental gate
    skips refs whose ``latest_mtime`` has not advanced since last ingest.
    """

    copilot: str
    native_session_id: str
    source_files: tuple[Path, ...]
    latest_mtime: float
    metadata: Mapping[str, Any] = field(default_factory=dict)


# ── Parsed-session primitives ──────────────────────────────────────────


@dataclass(frozen=True)
class RawToolCall:
    """One tool invocation inside a turn, plus its paired result.

    ``name_raw`` is the copilot's original tool name (``Bash``,
    ``execute_bash``, ``Read``); ``normalize`` maps it to a canonical id
    downstream. ``result_is_error`` is ``None`` when no result was paired
    (the turn ended before the tool returned), ``True``/``False`` otherwise
    — distinct states the error layer relies on.
    """

    tool_use_id: Optional[str]
    name_raw: str
    input_obj: Mapping[str, Any]
    sequence_num: int
    result_is_error: Optional[bool] = None
    result_text: Optional[str] = None
    # ISO-8601 stamp of the record that carried the result, or ``None``
    # when no result was paired or the record had no timestamp. The trace
    # tree derives "time until result" from it (#371 A1).
    result_timestamp: Optional[str] = None


@dataclass(frozen=True)
class RawTurn:
    """One message turn in a session.

    ``parent_uuid`` threads the turn DAG (Claude Code); ``is_sidechain``
    marks subagent branches. Token fields are ``Optional[int]`` —
    ``None`` when the source did not report them. ``model`` is the model
    that produced THIS turn (per-message attribution, E5); adapters fall
    back to the session-level model when a turn's own message has none.
    ``slash_command`` is the bare command name (``/compact``) when the user
    turn was a slash command, else ``None``.
    """

    sequence_num: int
    role: str
    text: str
    content_length: int
    uuid: Optional[str] = None
    parent_uuid: Optional[str] = None
    is_sidechain: bool = False
    tool_calls: tuple[RawToolCall, ...] = ()
    tokens_input: Optional[int] = None
    tokens_output: Optional[int] = None
    cache_read_tokens: Optional[int] = None
    cache_write_tokens: Optional[int] = None
    model: Optional[str] = None
    timestamp: Optional[str] = None
    slash_command: Optional[str] = None


@dataclass(frozen=True)
class RawHarnessStamp:
    """The harness a session ran under (#371 A4), as joined at ingest:
    the EARLIEST ledger line's facts plus the transcript's CLI version.
    ``mixed`` is True when a later line or a second CLI version differed;
    the earliest facts are kept. Every field is Optional: a fact the
    hook could not establish is None, never fabricated."""

    cli_version: Optional[str] = None
    cct_version: Optional[str] = None
    cct_sha: Optional[str] = None
    instructions_digest: Optional[str] = None
    providers_digest: Optional[str] = None
    mixed: bool = False


@dataclass(frozen=True)
class RawSession:
    """A fully parsed session in copilot-agnostic form.

    ``native_session_id`` is the copilot's own id; the natural key for
    idempotent upsert is ``(copilot, native_session_id)``. ``source_files``
    is carried through for incremental-ingest bookkeeping. ``model`` /
    timestamps are ``Optional`` because not every source records them.
    """

    copilot: str
    native_session_id: str
    turns: tuple[RawTurn, ...]
    source_files: tuple[Path, ...]
    project_path: Optional[str] = None
    model: Optional[str] = None
    agent_profile: Optional[str] = None
    phase: Optional[str] = None
    started_at: Optional[str] = None
    ended_at: Optional[str] = None
    metadata: Mapping[str, Any] = field(default_factory=dict)
    #: None = unstamped (no ledger line and no CLI version); see RawHarnessStamp.
    harness: Optional[RawHarnessStamp] = None


# ── constants ──────────────────────────────────────────────────────────

#: The harness id of this repository's harness in a contract HarnessStamp.
CCT_HARNESS_ID = "cct"

#: Legacy turn roles.
ROLE_USER = "user"
ROLE_ASSISTANT = "assistant"

#: The ``kind_basis`` of a record built from a legacy session.
KIND_BASIS_LEGACY = "legacy RawSession: how the agent was started is not recorded"

#: Prefix of every attribute key this module writes.
COMPAT_PREFIX = "compat."
#: The legacy ``RawSession.metadata`` key a source uses for the session's
#: total cost in US dollars; ``from_raw_session`` carries it into
#: ``AgentRecord.usage`` so a record delivers the cost its source declares.
METADATA_COST_USD = "cost_usd"
COST_UNIT_USD = "usd"

# Record attributes.
ATTR_METADATA_JSON = COMPAT_PREFIX + "metadata_json"   # RawSession.metadata, whole, as JSON
ATTR_PHASE = COMPAT_PREFIX + "phase"                   # RawSession.phase

# Step attributes (turn steps unless noted).
ATTR_SEQUENCE_NUM = COMPAT_PREFIX + "sequence_num"     # RawTurn / RawToolCall sequence_num
ATTR_ROLE = COMPAT_PREFIX + "role"
ATTR_CONTENT_LENGTH = COMPAT_PREFIX + "content_length"
ATTR_UUID = COMPAT_PREFIX + "uuid"
ATTR_PARENT_UUID = COMPAT_PREFIX + "parent_uuid"
ATTR_IS_SIDECHAIN = COMPAT_PREFIX + "is_sidechain"
ATTR_SLASH_COMMAND = COMPAT_PREFIX + "slash_command"
ATTR_MODEL = COMPAT_PREFIX + "model"

_TURN_STEP_TYPES = {
    StepType.PROMPT: ROLE_USER,
    StepType.HUMAN_INPUT: ROLE_USER,
    StepType.MESSAGE: ROLE_ASSISTANT,
}
_SCALAR_TYPES = (bool, int, float, str)


def _is_scalar(value: Any) -> bool:
    return value is None or isinstance(value, _SCALAR_TYPES)


# ── harness ────────────────────────────────────────────────────────────


def to_contract_harness(stamp: Optional[RawHarnessStamp]) -> Optional[HarnessStamp]:
    """A legacy stamp as a contract ``HarnessStamp`` with ``harness_id="cct"``."""
    if stamp is None:
        return None
    return HarnessStamp(
        harness_id=CCT_HARNESS_ID,
        version=stamp.cct_version,
        sha=stamp.cct_sha,
        instructions_digest=stamp.instructions_digest,
        config_digest=stamp.providers_digest,
        cli_version=stamp.cli_version,
        mixed=stamp.mixed,
    )


def to_legacy_harness(stamp: Optional[HarnessStamp]) -> Optional[RawHarnessStamp]:
    """A contract stamp as a legacy stamp. Only a ``"cct"`` stamp fills
    the ``cct_*`` fields and ``providers_digest``; another harness's
    version, sha and config digest are not this harness's facts."""
    if stamp is None:
        return None
    if stamp.harness_id == CCT_HARNESS_ID:
        return RawHarnessStamp(
            cli_version=stamp.cli_version,
            cct_version=stamp.version,
            cct_sha=stamp.sha,
            instructions_digest=stamp.instructions_digest,
            providers_digest=stamp.config_digest,
            mixed=stamp.mixed,
        )
    return RawHarnessStamp(
        cli_version=stamp.cli_version,
        instructions_digest=stamp.instructions_digest,
        mixed=stamp.mixed,
    )


# ── RawSession -> AgentRecord ──────────────────────────────────────────


def _usage_of(turn: RawTurn) -> Optional[Usage]:
    counts = (turn.tokens_input, turn.tokens_output, turn.cache_read_tokens, turn.cache_write_tokens)
    if all(c is None for c in counts):
        return None
    return Usage(
        tokens_input=turn.tokens_input,
        tokens_output=turn.tokens_output,
        cache_read_tokens=turn.cache_read_tokens,
        cache_write_tokens=turn.cache_write_tokens,
    )


def _session_usage(metadata: Mapping[str, Any]) -> Optional[Usage]:
    cost = metadata.get(METADATA_COST_USD)
    if isinstance(cost, bool) or not isinstance(cost, (int, float)):
        return None
    return Usage(cost=float(cost), cost_unit=COST_UNIT_USD)


def _stamped(ts: Optional[str]) -> TimeBasis:
    return TimeBasis.OBSERVED if ts is not None else TimeBasis.ORDER_ONLY


def _turn_attributes(turn: RawTurn) -> dict[str, Any]:
    attrs: dict[str, Any] = {
        ATTR_SEQUENCE_NUM: turn.sequence_num,
        ATTR_ROLE: turn.role,
        ATTR_CONTENT_LENGTH: turn.content_length,
    }
    optional = (
        (ATTR_UUID, turn.uuid),
        (ATTR_PARENT_UUID, turn.parent_uuid),
        (ATTR_SLASH_COMMAND, turn.slash_command),
        (ATTR_MODEL, turn.model),
    )
    attrs.update((key, value) for key, value in optional if value is not None)
    if turn.is_sidechain:
        attrs[ATTR_IS_SIDECHAIN] = True
    return attrs


def from_raw_session(
    raw: RawSession,
    *,
    capabilities: Capabilities,
    kind: Kind = Kind.UNKNOWN,
    driver: Driver = Driver.UNKNOWN,
    kind_basis: str = KIND_BASIS_LEGACY,
) -> AgentRecord:
    """The ``AgentRecord`` of a legacy session (plan D12).

    Each turn becomes one step (``user`` → ``prompt``, anything else →
    ``message``), each tool call a ``tool_call`` step under it, and each
    paired result a ``tool_result`` step under the call. ``to_raw_session``
    inverts this exactly.
    """
    try:
        metadata_json = json.dumps(dict(raw.metadata))
    except TypeError as exc:
        raise ValueError(f"RawSession.metadata is not JSON data: {exc}") from None

    steps: list[Step] = []
    for turn in raw.turns:
        turn_seq = len(steps)
        is_user = turn.role == ROLE_USER
        steps.append(Step(
            seq=turn_seq,
            type=StepType.PROMPT if is_user else StepType.MESSAGE,
            actor=ActorType.UNKNOWN if is_user else ActorType.AGENT,
            ts=turn.timestamp,
            ts_basis=_stamped(turn.timestamp),
            text=turn.text,
            usage=_usage_of(turn),
            attributes=_turn_attributes(turn),
        ))
        for call in turn.tool_calls:
            call_seq = len(steps)
            steps.append(Step(
                seq=call_seq,
                type=StepType.TOOL_CALL,
                actor=ActorType.AGENT,
                tool_name_raw=call.name_raw,
                call_id=call.tool_use_id,
                input=call.input_obj,
                parent_seq=turn_seq,
                attributes={ATTR_SEQUENCE_NUM: call.sequence_num},
            ))
            paired = (call.result_is_error, call.result_text, call.result_timestamp)
            if any(value is not None for value in paired):
                steps.append(Step(
                    seq=len(steps),
                    type=StepType.TOOL_RESULT,
                    actor=ActorType.AGENT,
                    ts=call.result_timestamp,
                    ts_basis=_stamped(call.result_timestamp),
                    call_id=call.tool_use_id,
                    output=call.result_text,
                    is_error=call.result_is_error,
                    parent_seq=call_seq,
                ))

    attributes: dict[str, Any] = {ATTR_METADATA_JSON: metadata_json}
    if raw.phase is not None:
        attributes[ATTR_PHASE] = raw.phase
    return AgentRecord(
        source_id=raw.copilot,
        native_id=raw.native_session_id,
        kind=kind,
        kind_basis=kind_basis,
        driver=driver,
        capabilities=capabilities,
        steps=tuple(steps),
        agent=raw.agent_profile,
        model=raw.model,
        harness=to_contract_harness(raw.harness),
        project=raw.project_path,
        started_at=raw.started_at,
        ended_at=raw.ended_at,
        source_files=tuple(str(p) for p in raw.source_files),
        usage=_session_usage(raw.metadata),
        attributes=attributes,
    )


# ── AgentRecord -> RawSession ──────────────────────────────────────────


@dataclass(frozen=True)
class TurnGroup:
    """One turn under the Studio rule. ``seq`` is the turn step's seq, or
    ``None`` for an assistant turn opened (with empty text) by a tool call
    that had no assistant turn to attach to; ``step`` is that turn step.
    ``tools`` pairs each ``tool_call`` step with its ``tool_result`` step,
    or ``None`` when no result was reported."""

    seq: Optional[int]
    role: str
    step: Optional[Step]
    tools: tuple[tuple[Step, Optional[Step]], ...] = ()


def group_turns(record: AgentRecord) -> list[TurnGroup]:
    """The Studio rule: ``prompt`` and ``human_input`` steps become user
    turns and ``message`` steps assistant turns; a ``tool_call`` attaches to
    the current assistant turn or opens an assistant turn with empty text;
    a ``tool_result`` fills its call's result (the call its ``parent_seq``
    names, else the earliest unfilled call with its ``call_id``); the first
    result of a call wins and a later one is not paired (a tolerance for
    NON-CONFORMING input: a conforming source yields at most one
    ``tool_result`` per ``tool_call``, and the conformance kit rejects a
    second). Every other step type is not a turn and is left out."""
    groups: list[dict[str, Any]] = []
    calls: dict[int, list[Any]] = {}
    for step in record.steps:
        role = _TURN_STEP_TYPES.get(step.type)
        if role is not None:
            groups.append({"seq": step.seq, "role": role, "step": step, "tools": []})
        elif step.type is StepType.TOOL_CALL:
            if not groups or groups[-1]["role"] != ROLE_ASSISTANT:
                groups.append({"seq": None, "role": ROLE_ASSISTANT, "step": None, "tools": []})
            pair = [step, None]
            calls[step.seq] = pair
            groups[-1]["tools"].append(pair)
        elif step.type is StepType.TOOL_RESULT:
            pair = _call_for(step, calls)
            if pair is not None and pair[1] is None:
                pair[1] = step
    return [
        TurnGroup(seq=g["seq"], role=g["role"], step=g["step"],
                  tools=tuple((call, result) for call, result in g["tools"]))
        for g in groups
    ]


def _call_for(result: Step, calls: dict[int, list[Any]]) -> Optional[list[Any]]:
    if result.parent_seq is not None and result.parent_seq in calls:
        return calls[result.parent_seq]
    if result.call_id is None:
        return None
    for pair in calls.values():
        if pair[0].call_id == result.call_id and pair[1] is None:
            return pair
    return None


def _is_compat(record: AgentRecord) -> bool:
    return ATTR_METADATA_JSON in record.attributes


def to_raw_session(record: AgentRecord) -> RawSession:
    """The legacy session of a record: the exact inverse of
    ``from_raw_session`` for a record it built, else the Studio rule's
    turns (``group_turns``) with metadata from the record's scalar
    attributes."""
    if _is_compat(record):
        turns = _compat_turns(record)
        metadata = json.loads(str(record.attributes[ATTR_METADATA_JSON]))
        phase = record.attributes.get(ATTR_PHASE)
    else:
        turns = _native_turns(record)
        metadata = {
            key: value for key, value in record.attributes.items()
            if not key.startswith(COMPAT_PREFIX) and _is_scalar(value)
        }
        phase = None
    return RawSession(
        copilot=record.source_id,
        native_session_id=record.native_id,
        turns=tuple(turns),
        source_files=tuple(Path(p) for p in record.source_files),
        project_path=record.project,
        model=record.model,
        agent_profile=record.agent,
        phase=phase if isinstance(phase, str) else None,
        started_at=record.started_at,
        ended_at=record.ended_at,
        metadata=metadata,
        harness=to_legacy_harness(record.harness),
    )


def _tokens(usage: Optional[Usage]) -> dict[str, Optional[int]]:
    if usage is None:
        return {}
    return {
        "tokens_input": usage.tokens_input,
        "tokens_output": usage.tokens_output,
        "cache_read_tokens": usage.cache_read_tokens,
        "cache_write_tokens": usage.cache_write_tokens,
    }


def _raw_call(
    call: Step, result: Optional[Step], sequence_num: int, *, reported_output: bool = False
) -> RawToolCall:
    """``reported_output``: a result step with no output gives ``""``, not
    ``None``, so the store writes its result row even when its outcome was
    not reported either (plan D21). A legacy result always carries text or
    an outcome, so the compat path leaves ``None`` as it is."""
    text = result.output if result is not None else None
    if reported_output and result is not None and text is None:
        text = ""
    return RawToolCall(
        tool_use_id=call.call_id,
        name_raw=call.tool_name_raw or "",
        input_obj=call.input if call.input is not None else {},
        sequence_num=sequence_num,
        result_is_error=result.is_error if result is not None else None,
        result_text=text,
        result_timestamp=result.ts if result is not None else None,
    )


def _compat_turns(record: AgentRecord) -> list[RawTurn]:
    turns: dict[int, tuple[Step, list[list[Any]]]] = {}
    calls: dict[int, list[Any]] = {}
    for step in record.steps:
        if step.type is StepType.TOOL_CALL:
            if step.parent_seq not in turns:
                raise ValueError(f"tool_call step {step.seq} names no turn step")
            pair = [step, None]
            calls[step.seq] = pair
            turns[step.parent_seq][1].append(pair)
        elif step.type is StepType.TOOL_RESULT:
            if step.parent_seq not in calls:
                raise ValueError(f"tool_result step {step.seq} names no tool_call step")
            if calls[step.parent_seq][1] is not None:
                raise ValueError(
                    f"tool_result step {step.seq} names tool_call step {step.parent_seq}, "
                    "which already has a result"
                )
            calls[step.parent_seq][1] = step
        elif ATTR_ROLE in step.attributes:
            turns[step.seq] = (step, [])
    out: list[RawTurn] = []
    for step, pairs in turns.values():
        attrs = step.attributes
        out.append(RawTurn(
            sequence_num=_required_int(step, ATTR_SEQUENCE_NUM),
            role=str(attrs[ATTR_ROLE]),
            text=step.text or "",
            content_length=_required_int(step, ATTR_CONTENT_LENGTH),
            uuid=attrs.get(ATTR_UUID),
            parent_uuid=attrs.get(ATTR_PARENT_UUID),
            is_sidechain=bool(attrs.get(ATTR_IS_SIDECHAIN, False)),
            tool_calls=tuple(
                _raw_call(call, result, _required_int(call, ATTR_SEQUENCE_NUM))
                for call, result in pairs
            ),
            model=attrs.get(ATTR_MODEL),
            timestamp=step.ts,
            slash_command=attrs.get(ATTR_SLASH_COMMAND),
            **_tokens(step.usage),
        ))
    return out


def _required_int(step: Step, key: str) -> int:
    if key not in step.attributes:
        raise ValueError(f"step {step.seq} lacks the {key!r} attribute from_raw_session writes")
    return int(step.attributes[key])


def _native_turns(record: AgentRecord) -> list[RawTurn]:
    out: list[RawTurn] = []
    for index, group in enumerate(group_turns(record)):
        step = group.step
        text = (step.text if step is not None else None) or ""
        out.append(RawTurn(
            sequence_num=index,
            role=group.role,
            text=text,
            content_length=len(text),
            tool_calls=tuple(
                _raw_call(call, result, position, reported_output=True)
                for position, (call, result) in enumerate(group.tools)
            ),
            # RawTurn's contract: an assistant turn falls back to the
            # session-level model.
            model=record.model if group.role == ROLE_ASSISTANT else None,
            timestamp=step.ts if step is not None else None,
            **_tokens(step.usage if step is not None else None),
        ))
    return out


# ── refs ───────────────────────────────────────────────────────────────


def _scalar_metadata(metadata: Mapping[str, Any], where: str) -> dict[str, Any]:
    bad = sorted(str(k) for k, v in metadata.items() if not _is_scalar(v))
    if bad:
        raise ValueError(f"{where} metadata must hold scalar values; not scalar: {', '.join(bad)}")
    return dict(metadata)


def to_record_ref(ref: SessionRef) -> RecordRef:
    """A legacy ``SessionRef`` as a ``RecordRef``; ``ValueError`` when its
    metadata holds a value that is not a scalar."""
    return RecordRef(
        source_id=ref.copilot,
        native_id=ref.native_session_id,
        source_files=tuple(ref.source_files),
        latest_mtime=ref.latest_mtime,
        metadata=_scalar_metadata(ref.metadata, "SessionRef"),
    )


def to_session_ref(ref: RecordRef) -> SessionRef:
    """A ``RecordRef`` as a legacy ``SessionRef``; ``ValueError`` when its
    metadata holds a value that is not a scalar."""
    return SessionRef(
        copilot=ref.source_id,
        native_session_id=ref.native_id,
        source_files=tuple(ref.source_files),
        latest_mtime=ref.latest_mtime,
        metadata=_scalar_metadata(ref.metadata, "RecordRef"),
    )


def _epoch(since: str) -> float:
    try:
        moment = datetime.fromisoformat(since)
    except ValueError:
        raise ValueError(f"since must be an ISO-8601 timestamp, got {since!r}") from None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.timestamp()


# ── adapters both ways ─────────────────────────────────────────────────


class LegacyAdapterSource:
    """A legacy session adapter (``copilot_id``, ``discover(root)``,
    ``load(ref) -> RawSession``) presented as a ``RecordSource``.

    ``capabilities`` comes from the adapter's ``capabilities`` attribute,
    or from the explicit argument; a source without one is refused, since
    no default may answer for a source. ``discover(..., since=T)`` is
    inclusive: it keeps refs whose ``latest_mtime`` is at or after ``T``.
    """

    contract_version = CONTRACT_VERSION

    def __init__(self, adapter: Any, *, capabilities: Optional[Capabilities] = None) -> None:
        caps = capabilities if capabilities is not None else getattr(adapter, "capabilities", None)
        if not isinstance(caps, Capabilities):
            raise TypeError(
                f"adapter {getattr(adapter, 'copilot_id', adapter)!r} declares no Capabilities"
            )
        self.adapter = adapter
        self.source_id: str = adapter.copilot_id
        self.capabilities: Capabilities = caps

    def discover(self, root: Optional[Path], *, since: Optional[str] = None) -> list[RecordRef]:
        refs = [to_record_ref(ref) for ref in self.adapter.discover(root)]
        if since is None:
            return refs
        cutoff = _epoch(since)
        return [ref for ref in refs if ref.latest_mtime >= cutoff]

    def load(self, ref: RecordRef) -> list[AgentRecord]:
        raw = self.adapter.load(to_session_ref(ref))
        return [from_raw_session(raw, capabilities=self.capabilities)]


class SourceSessionAdapter:
    """A ``RecordSource`` presented to legacy callers as a session
    adapter: ``discover`` yields ``SessionRef``s and ``load`` the
    ``RawSession`` of the loaded record whose ``native_id`` is the ref's."""

    def __init__(self, source: Any) -> None:
        self.source = source
        self.copilot_id: str = source.source_id
        self.capabilities: Capabilities = source.capabilities

    def discover(self, root: Optional[Path]) -> list[SessionRef]:
        return [to_session_ref(ref) for ref in self.source.discover(root)]

    def load(self, ref: SessionRef) -> RawSession:
        for item in self.source.load(to_record_ref(ref)):
            if isinstance(item, AgentRecord) and item.native_id == ref.native_session_id:
                return to_raw_session(item)
        raise LookupError(
            f"source {self.copilot_id!r} yielded no AgentRecord {ref.native_session_id!r}"
        )
