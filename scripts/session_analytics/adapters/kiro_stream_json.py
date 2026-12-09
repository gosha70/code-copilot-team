# session_analytics.adapters.kiro_stream_json — a generic stream-json source (#583).
#
# Derived from ONE recorded capture of `kiro-cli 3.8.1 chat --no-interactive
# --output-format stream-json` (specs/agentic-records/origin/captures/): one
# JSON object per line, `{"type": ..., "data": {...}}`, the payload an ACP
# (Agent Client Protocol) update. The mapping to steps is plan D26.
#
# Honest absence (rules 1 and 3): the capture stamps only `turn_start` and
# `turn_end`, so only those two steps carry a time; a tool result that reports
# no exit status has `exit_status` and `is_error` None; a capability the
# capture does not establish is None. A line that is not a JSON object is
# skipped and counted, an event or update kind this module does not know is
# counted, and neither stops the pass. Credits are never converted.
#
# Discovery reads only the configured root (`sources."kiro-stream-json"`,
# default null): stream-json goes to a file of the caller's choosing and has
# no standard location.

from __future__ import annotations

import json
import math
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

from agentic_records.compat import _epoch
from agentic_records.model import (
    CONTRACT_VERSION,
    ActorType,
    AgentRecord,
    Capabilities,
    Driver,
    Kind,
    Step,
    StepType,
    TimeBasis,
    Usage,
)
from agentic_records.protocols import RecordRef

from .. import constants as C
from ..ingest import scrub
from ..registry import register_source

SOURCE_ID = C.SOURCE_KIRO_STREAM_JSON

KIND_BASIS = "stream-json output implies --no-interactive (kiro-cli 3.8.1, chat --help)"

# ── the stream's own words (event types, update kinds, meta kinds) ─────
EVENT_RUN_STARTED = "runStarted"
EVENT_SANDBOX_STATUS = "sandboxStatus"
EVENT_SESSION_UPDATE = "sessionUpdate"
EVENT_METADATA = "metadata"
EVENT_RUN_FINISHED = "runFinished"

UPDATE_TOOL_CALL = "tool_call"
UPDATE_TOOL_CALL_UPDATE = "tool_call_update"
UPDATE_MESSAGE_CHUNK = "agent_message_chunk"
UPDATE_SESSION_INFO = "session_info_update"
UPDATE_COMMANDS = "available_commands_update"
UPDATE_CONFIG_OPTIONS = "config_option_update"

TOOL_STATUS_COMPLETED = "completed"
TOOL_STATUS_FAILED = "failed"

META_TURN_START = "turn_start"
META_TURN_END = "turn_end"
META_TURN_COMPLETION = "turn_completion"
META_FOCUS_UPDATE = "focus_update"
META_PENDING_INTERACTION = "pending_interaction"
META_INTERACTION_RESOLVED = "interaction_resolved"
META_IGNORED = frozenset({"user_message_id_assigned", "context_usage", "session_usage"})

CONFIG_OPTION_MODE = "mode"
CONFIG_OPTION_MODEL = "model"

# ── the stream's own field names ───────────────────────────────────────
KEY_TYPE = "type"
KEY_DATA = "data"
KEY_SESSION_ID = "sessionId"
KEY_UPDATE = "update"
KEY_UPDATE_KIND = "sessionUpdate"
KEY_META = "_meta"
KEY_KIRO = "kiro"
KEY_KIND = "kind"
KEY_TOOL_CALL_ID = "toolCallId"
KEY_STATUS = "status"
KEY_TITLE = "title"
KEY_RAW_INPUT = "rawInput"
KEY_RAW_OUTPUT = "rawOutput"
KEY_OUTPUT = "output"
KEY_MESSAGE = "message"
KEY_EXIT_CODE = "exitCode"
KEY_CONTENT = "content"
KEY_TEXT = "text"
KEY_REPLAY_ID = "replayId"
KEY_TIMESTAMP = "timestamp"
KEY_TURN_ID = "turnId"
KEY_EXECUTION_ID = "executionId"
KEY_STOP_REASON = "stopReason"
KEY_TURN_END = "turnEnd"
KEY_ELAPSED_TIME = "elapsedTime"
KEY_TURN_SUMMARIES = "promptTurnSummaries"
KEY_USED_TOOLS = "usedTools"
KEY_PENDING = "pendingInteraction"
KEY_RESOLVED = "interactionResolved"
KEY_INTERACTION_TYPE = "interactionType"
KEY_QUESTION = "question"
KEY_TOOL_ID = "toolId"
KEY_CONSENT = "consent"
KEY_WORKSPACE_ROOT = "workspaceRoot"
KEY_OUTCOME = "outcome"
KEY_SELECTED_OPTION = "selectedOption"
KEY_CONFIG_OPTIONS = "configOptions"
KEY_OPTION_ID = "id"
KEY_CURRENT_VALUE = "currentValue"
KEY_PAYLOAD_SCHEMA = "payloadSchema"
KEY_PROTOCOL_VERSION = "acpProtocolVersion"
KEY_ENGINE = "engine"
KEY_FINAL_TEXT_TRUNCATED = "finalTextTruncated"
KEY_METERING = "meteringUsage"
KEY_VALUE = "value"
KEY_UNIT_PLURAL = "unitPlural"

# ── what this module writes ────────────────────────────────────────────
# Record attributes.
ATTR_MODE = "kiro.mode"
ATTR_MODEL_OPTION = "kiro.model_option"
ATTR_TITLE = "kiro.title"
ATTR_SANDBOX_STATUS = "kiro.sandbox_status"
ATTR_SKIPPED_LINES = "kiro.skipped_lines"
ATTR_UNRECOGNIZED_EVENTS = "kiro.unrecognized_events"
ATTR_UNPAIRED_UPDATES = "kiro.unpaired_updates"
ATTR_UNREADABLE_FILES = "kiro.unreadable_files"
ATTR_UNUSABLE_VALUES = "kiro.unusable_values"
ATTR_UNUSABLE_TIMESTAMPS = "kiro.unusable_timestamps"
ATTR_REPLACED_TEXT = "kiro.replaced_unstorable_text"
ATTR_PROJECT_FROM = "kiro.project_from"
# Step attributes (`status` is the key the projector reads as native status).
STEP_ATTR_EVENT = "event"
STEP_ATTR_STATUS = "status"
STEP_ATTR_PAYLOAD_SCHEMA = "payload_schema"
STEP_ATTR_PROTOCOL_VERSION = "acp_protocol_version"
STEP_ATTR_TURN_ID = "turn_id"
STEP_ATTR_EXECUTION_ID = "execution_id"
STEP_ATTR_STOP_REASON = "stop_reason"
STEP_ATTR_USED_TOOLS = "used_tools"
STEP_ATTR_INTERACTION_TYPE = "interaction_type"
STEP_ATTR_KIRO_TOOL_ID = "kiro_tool_id"
STEP_ATTR_OUTCOME = "outcome"
STEP_ATTR_SELECTED_OPTION = "selected_option"
STEP_ATTR_FINAL_TEXT_TRUNCATED = "final_text_truncated"

#: The fields of the stream that name the workspace (the project), in the
#: order they are read, each as the dotted path of its keys; the one a
#: record's project came from is its ``kiro.project_from`` attribute. A file
#: path (``locations[].path``, ``rawInput.path``) is not the workspace.
PROJECT_FIELDS = (
    (KEY_PENDING, KEY_META, KEY_KIRO, KEY_CONSENT, KEY_WORKSPACE_ROOT),
    (KEY_META, KEY_KIRO, KEY_CONSENT, KEY_WORKSPACE_ROOT),
)
PATH_SEP = "."

USED_TOOLS_SEP = ","
JSONL_SUFFIX = ".jsonl"

#: What the capture establishes. Everything it does not is unknown (None),
#: never False.
CAPABILITIES = Capabilities(
    human_turns=None,
    prompt=None,
    tool_input=True,
    tool_output=True,
    tool_exit_status=True,
    tool_duration=None,
    thinking=None,
    tokens=None,
    cost=True,
    timestamps=True,
    turn_identity=None,
    delegation=None,
)


# ── reading ────────────────────────────────────────────────────────────

def _is_int(value: Any) -> bool:
    """An integer the store holds (64-bit); a number outside it, or one that
    is not finite, is not a usable value."""
    return scrub.in_int64(value)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _finite(value: Any) -> Optional[float]:
    """``value`` as a finite float, else ``None`` (an int too large for a
    float, an infinity and NaN are not usable)."""
    try:
        number = float(value)
    except OverflowError:
        return None
    return number if math.isfinite(number) else None


def _str(value: Any) -> Optional[str]:
    return value if isinstance(value, str) and value != "" else None


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _read_objects(path: Path, counts: Optional[list[int]] = None) -> list[Optional[dict[str, Any]]]:
    """The JSON objects of ``path`` in order; a non-blank line that is not
    a JSON object is ``None`` (skipped, to be counted). A lone surrogate (a
    JSON ``"\\ud800"`` escape) or a NUL is not storable text: it is replaced
    with U+FFFD in every string and key here, where the module takes strings
    from the stream. ``counts``, when given, receives for each returned object
    how many characters were replaced in it, so a record counts only its own.
    ``OSError`` when the file cannot be read."""
    out: list[Optional[dict[str, Any]]] = []
    with path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            tally = scrub.Tally()
            try:
                obj = json.loads(line)
            except (ValueError, RecursionError):
                obj = None
            cleaned = scrub.clean(obj, tally) if isinstance(obj, dict) else None
            out.append(cleaned)
            if counts is not None:
                counts.append(tally.surrogates + tally.nuls)
    return out


def _attributed(
    objects: Iterable[Optional[dict[str, Any]]],
) -> list[tuple[Optional[str], Optional[dict[str, Any]]]]:
    """Each line with the session it belongs to: the session its own
    ``data.sessionId`` names; a ``runStarted`` line, which names none, and
    the unnamed lines directly after it belong to the NEXT session named; any
    other unnamed line to the session last named (the lines before the first
    name belong to the first). ``None`` when the file names no session."""
    items = list(objects)
    named = [
        _str(_dict(obj.get(KEY_DATA)).get(KEY_SESSION_ID)) if obj is not None else None
        for obj in items
    ]
    first = next((sid for sid in named if sid), None)
    owner: list[Optional[str]] = [None] * len(items)
    current = first
    holding: list[int] = []
    for index, (obj, sid) in enumerate(zip(items, named)):
        if sid:
            current = sid
            owner[index] = sid
            for held in holding:
                owner[held] = sid
            holding = []
        elif holding or (obj is not None and obj.get(KEY_TYPE) == EVENT_RUN_STARTED):
            holding.append(index)
        else:
            owner[index] = current
    for held in holding:
        owner[held] = current
    return list(zip(owner, items))


# ── building one record ────────────────────────────────────────────────

class _Builder:
    def __init__(self, native_id: str) -> None:
        self.native_id = native_id
        self.steps: list[dict[str, Any]] = []
        self.attributes: dict[str, Any] = {}
        self.skipped_lines = 0
        self.unrecognized = 0
        self.unpaired = 0
        self.unreadable = 0
        self.unusable = 0
        self.unusable_timestamps = 0
        self.replaced = 0
        self.project_from: Optional[str] = None
        self.engine: Optional[str] = None
        self.project: Optional[str] = None
        self.status: Optional[str] = None
        self.stop_reason: Optional[str] = None
        self.metering: list[tuple[float, Optional[str]]] = []
        self._calls: dict[str, int] = {}
        self._resulted: set[str] = set()
        self._message: Optional[tuple[int, Optional[str]]] = None

    def _add(self, step_type: StepType, actor: ActorType, **fields: Any) -> int:
        seq = len(self.steps)
        self.steps.append({"seq": seq, "type": step_type, "actor": actor, **fields})
        self._message = None
        return seq

    def _lifecycle(self, event: str, **fields: Any) -> int:
        attributes = {STEP_ATTR_EVENT: event, **fields.pop("attributes", {})}
        return self._add(StepType.LIFECYCLE, ActorType.SCRIPT, attributes=attributes, **fields)

    def feed(self, obj: Optional[dict[str, Any]]) -> None:
        if obj is None:
            self.skipped_lines += 1
            return
        kind = obj.get(KEY_TYPE)
        data = _dict(obj.get(KEY_DATA))
        if kind == EVENT_RUN_STARTED:
            self._run_started(data)
        elif kind == EVENT_SANDBOX_STATUS:
            status = _str(data.get(KEY_STATUS))
            if status is not None:
                self.attributes[ATTR_SANDBOX_STATUS] = status
        elif kind == EVENT_SESSION_UPDATE:
            self._session_update(_dict(data.get(KEY_UPDATE)))
        elif kind == EVENT_METADATA:
            self._metadata(data)
        elif kind == EVENT_RUN_FINISHED:
            self._run_finished(data)
        else:
            self.unrecognized += 1

    def _run_started(self, data: Mapping[str, Any]) -> None:
        attributes: dict[str, Any] = {}
        schema = _str(data.get(KEY_PAYLOAD_SCHEMA))
        if schema is not None:
            attributes[STEP_ATTR_PAYLOAD_SCHEMA] = schema
        version = data.get(KEY_PROTOCOL_VERSION)
        if _is_int(version):
            attributes[STEP_ATTR_PROTOCOL_VERSION] = version
        elif version is not None:
            self.unusable += 1
        engine = _str(data.get(KEY_ENGINE))
        if engine is not None and self.engine is None:
            self.engine = engine
        self._lifecycle(EVENT_RUN_STARTED, attributes=attributes)

    def _run_finished(self, data: Mapping[str, Any]) -> None:
        status = _str(data.get(KEY_STATUS))
        stop = _str(data.get(KEY_STOP_REASON))
        self.status = status if status is not None else self.status
        self.stop_reason = stop if stop is not None else self.stop_reason
        attributes: dict[str, Any] = {}
        if status is not None:
            attributes[STEP_ATTR_STATUS] = status
        if stop is not None:
            attributes[STEP_ATTR_STOP_REASON] = stop
        truncated = data.get(KEY_FINAL_TEXT_TRUNCATED)
        if isinstance(truncated, bool):
            attributes[STEP_ATTR_FINAL_TEXT_TRUNCATED] = truncated
        self._lifecycle(EVENT_RUN_FINISHED, attributes=attributes)

    def _metadata(self, data: Mapping[str, Any]) -> None:
        entries = data.get(KEY_METERING)
        valid = []
        for entry in entries if isinstance(entries, list) else []:
            if not isinstance(entry, dict) or not _is_number(entry.get(KEY_VALUE)):
                continue
            value = _finite(entry[KEY_VALUE])
            if value is None:
                self.unusable += 1
                continue
            valid.append((value, _str(entry.get(KEY_UNIT_PLURAL))))
        if not valid:
            return
        self.metering.extend(valid)
        self._add(StepType.USAGE, ActorType.SCRIPT, usage=_usage(valid))

    def _session_update(self, update: Mapping[str, Any]) -> None:
        kind = update.get(KEY_UPDATE_KIND)
        if kind == UPDATE_TOOL_CALL:
            self._tool_call(update)
        elif kind == UPDATE_TOOL_CALL_UPDATE:
            self._tool_call_update(update)
        elif kind == UPDATE_MESSAGE_CHUNK:
            self._message_chunk(update)
        elif kind == UPDATE_SESSION_INFO:
            self._session_info(_dict(_dict(update.get(KEY_META)).get(KEY_KIRO)))
        elif kind == UPDATE_COMMANDS:
            return
        elif kind == UPDATE_CONFIG_OPTIONS:
            self._config_options(update)
        else:
            self.unrecognized += 1

    def _tool_call(self, update: Mapping[str, Any]) -> None:
        call_id = _str(update.get(KEY_TOOL_CALL_ID))
        if call_id is None:
            self.unrecognized += 1
            return
        raw_input = update.get(KEY_RAW_INPUT)
        # The title restates the command (in the capture it equals
        # rawInput.description), so it is tool input: carried as the step's
        # text, which the store redacts like a tool result, never as an
        # attribute, which `code` keeps.
        self._calls[call_id] = self._add(
            StepType.TOOL_CALL, ActorType.AGENT,
            tool_name_raw=_str(update.get(KEY_KIND)),
            call_id=call_id,
            text=_str(update.get(KEY_TITLE)),
            input=raw_input if isinstance(raw_input, dict) else None,
        )

    def _tool_call_update(self, update: Mapping[str, Any]) -> None:
        call_id = _str(update.get(KEY_TOOL_CALL_ID))
        if call_id is None:
            self.unrecognized += 1
            return
        status = _str(update.get(KEY_STATUS))
        if status not in (TOOL_STATUS_COMPLETED, TOOL_STATUS_FAILED):
            return
        if call_id not in self._calls or call_id in self._resulted:
            self.unpaired += 1
            return
        self._resulted.add(call_id)
        raw_output = _dict(update.get(KEY_RAW_OUTPUT))
        code = raw_output.get(KEY_EXIT_CODE)
        exit_status = code if _is_int(code) else None
        if exit_status is None and _is_number(code):
            self.unusable += 1
        if exit_status is not None:
            is_error: Optional[bool] = exit_status != 0
        else:
            is_error = True if status == TOOL_STATUS_FAILED else None
        self._add(
            StepType.TOOL_RESULT, ActorType.AGENT,
            call_id=call_id,
            output=_tool_output(raw_output, update),
            exit_status=exit_status,
            is_error=is_error,
            parent_seq=self._calls[call_id],
            attributes={STEP_ATTR_STATUS: status},
        )

    def _message_chunk(self, update: Mapping[str, Any]) -> None:
        text = _dict(update.get(KEY_CONTENT)).get(KEY_TEXT)
        if not isinstance(text, str):
            self.unrecognized += 1
            return
        replay = _str(_dict(_dict(update.get(KEY_META)).get(KEY_KIRO)).get(KEY_REPLAY_ID))
        if self._message is not None and self._message[1] == replay:
            self.steps[self._message[0]]["text"] += text
            return
        seq = self._add(StepType.MESSAGE, ActorType.AGENT, text=text)
        self._message = (seq, replay)

    def _config_options(self, update: Mapping[str, Any]) -> None:
        options = update.get(KEY_CONFIG_OPTIONS)
        for option in options if isinstance(options, list) else []:
            option = _dict(option)
            value = _str(option.get(KEY_CURRENT_VALUE))
            if value is None:
                continue
            if option.get(KEY_OPTION_ID) == CONFIG_OPTION_MODE:
                self.attributes[ATTR_MODE] = value
            elif option.get(KEY_OPTION_ID) == CONFIG_OPTION_MODEL:
                self.attributes[ATTR_MODEL_OPTION] = value

    def _session_info(self, kiro: Mapping[str, Any]) -> None:
        kind = kiro.get(KEY_KIND)
        if kind in (META_TURN_START, META_TURN_END):
            self._turn_boundary(kind, kiro)
        elif kind == META_TURN_COMPLETION:
            self._turn_completion(kiro)
        elif kind == META_FOCUS_UPDATE:
            title = _str(kiro.get(KEY_TITLE))
            if title is not None:
                self.attributes[ATTR_TITLE] = title
            status = _str(kiro.get(KEY_STATUS))
            if status is not None:
                self._lifecycle(kind, attributes={STEP_ATTR_STATUS: status})
        elif kind == META_PENDING_INTERACTION:
            self._pending(kiro)
        elif kind == META_INTERACTION_RESOLVED:
            self._resolved(kiro)
        elif kind not in META_IGNORED:
            self.unrecognized += 1

    def _turn_boundary(self, kind: str, kiro: Mapping[str, Any]) -> None:
        stamp = _str(kiro.get(KEY_TIMESTAMP))
        if kiro.get(KEY_TIMESTAMP) is not None and not _is_timestamp(stamp):
            self.unusable_timestamps += 1
            stamp = None
        attributes: dict[str, Any] = {}
        for key, name in ((KEY_TURN_ID, STEP_ATTR_TURN_ID), (KEY_EXECUTION_ID, STEP_ATTR_EXECUTION_ID)):
            value = _str(kiro.get(key))
            if value is not None:
                attributes[name] = value
        stop = _str(kiro.get(KEY_STOP_REASON)) or _str(_dict(kiro.get(KEY_TURN_END)).get(KEY_STOP_REASON))
        if kind == META_TURN_END and stop is not None:
            attributes[STEP_ATTR_STOP_REASON] = stop
        self._lifecycle(
            kind, attributes=attributes, ts=stamp,
            ts_basis=TimeBasis.ORDER_ONLY if stamp is None else TimeBasis.OBSERVED,
        )

    def _turn_completion(self, kiro: Mapping[str, Any]) -> None:
        attributes: dict[str, Any] = {}
        status = _str(kiro.get(KEY_STATUS))
        if status is not None:
            attributes[STEP_ATTR_STATUS] = status
        summaries = kiro.get(KEY_TURN_SUMMARIES)
        if isinstance(summaries, list):
            attributes[STEP_ATTR_USED_TOOLS] = USED_TOOLS_SEP.join(
                tool for s in summaries
                for tool in (_dict(s).get(KEY_USED_TOOLS) if isinstance(_dict(s).get(KEY_USED_TOOLS), list) else [])
                if isinstance(tool, str)
            )
        elapsed = kiro.get(KEY_ELAPSED_TIME)
        self._lifecycle(
            META_TURN_COMPLETION, attributes=attributes,
            duration_ms=elapsed if _is_int(elapsed) else None,
        )
        if _is_number(elapsed) and not _is_int(elapsed):
            self.unusable += 1

    def _workspace(self, kiro: Mapping[str, Any]) -> None:
        """The project, from the first field of ``PROJECT_FIELDS`` that
        names a workspace; the field is recorded with it."""
        if self.project is not None:
            return
        for keys in PROJECT_FIELDS:
            node: Any = kiro
            for key in keys:
                node = _dict(node).get(key)
            root = _str(node)
            if root is not None:
                self.project, self.project_from = root, PATH_SEP.join(keys)
                return

    def _pending(self, kiro: Mapping[str, Any]) -> None:
        self._workspace(kiro)
        pending = _dict(kiro.get(KEY_PENDING))
        call_id = _str(pending.get(KEY_TOOL_CALL_ID))
        if call_id is None:
            self.unrecognized += 1
            return
        attributes: dict[str, Any] = {}
        interaction = _str(pending.get(KEY_INTERACTION_TYPE))
        if interaction is not None:
            attributes[STEP_ATTR_INTERACTION_TYPE] = interaction
        inner = _dict(_dict(pending.get(KEY_META)).get(KEY_KIRO))
        tool_id = _str(inner.get(KEY_TOOL_ID))
        if tool_id is not None:
            attributes[STEP_ATTR_KIRO_TOOL_ID] = tool_id
        self._add(StepType.PERMISSION, ActorType.AGENT, call_id=call_id,
                  text=_str(pending.get(KEY_QUESTION)), attributes=attributes)

    def _resolved(self, kiro: Mapping[str, Any]) -> None:
        resolved = _dict(kiro.get(KEY_RESOLVED))
        call_id = _str(resolved.get(KEY_TOOL_CALL_ID))
        if call_id is None:
            self.unrecognized += 1
            return
        attributes: dict[str, Any] = {}
        for key, name in ((KEY_OUTCOME, STEP_ATTR_OUTCOME), (KEY_SELECTED_OPTION, STEP_ATTR_SELECTED_OPTION)):
            value = _str(resolved.get(key))
            if value is not None:
                attributes[name] = value
        self._add(StepType.PERMISSION, ActorType.UNKNOWN, call_id=call_id, attributes=attributes)

    def record(self, source_files: tuple[str, ...]) -> AgentRecord:
        steps = tuple(Step(**fields) for fields in self.steps)
        stamps = [s.ts for s in steps if s.ts is not None]
        usage = _usage(self.metering) if self.metering else None
        attributes = {
            **self.attributes,
            ATTR_SKIPPED_LINES: self.skipped_lines,
            ATTR_UNRECOGNIZED_EVENTS: self.unrecognized,
            ATTR_UNPAIRED_UPDATES: self.unpaired,
            ATTR_UNREADABLE_FILES: self.unreadable,
            ATTR_UNUSABLE_VALUES: self.unusable,
            ATTR_UNUSABLE_TIMESTAMPS: self.unusable_timestamps,
            ATTR_REPLACED_TEXT: self.replaced,
            **({} if self.project_from is None else {ATTR_PROJECT_FROM: self.project_from}),
        }
        return AgentRecord(
            source_id=SOURCE_ID,
            native_id=self.native_id,
            kind=Kind.HEADLESS,
            kind_basis=KIND_BASIS,
            driver=Driver.UNKNOWN,
            capabilities=CAPABILITIES,
            steps=steps,
            engine=self.engine,
            project=self.project,
            started_at=stamps[0] if stamps else None,
            ended_at=stamps[-1] if stamps else None,
            status=self.status,
            stop_reason=self.stop_reason,
            usage=usage,
            source_files=source_files,
            attributes=attributes,
        )


def _is_timestamp(value: Optional[str]) -> bool:
    """Whether ``value`` is ISO-8601 with a time of day (a date alone, or
    any other text, is not a moment)."""
    if value is None or not any(sep in value for sep in "T t"):
        return False
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def _usage(entries: list[tuple[float, Optional[str]]]) -> Usage:
    """The summed cost of ``entries`` in their common unit, as the stream
    reports it. Entries in different units are not added: cost and unit are
    then both unknown."""
    units = {unit for _, unit in entries}
    if len(units) != 1:
        return Usage()
    total = sum(value for value, _ in entries)
    if not math.isfinite(total):
        return Usage()
    return Usage(cost=total, cost_unit=units.pop())


def _tool_output(raw_output: Mapping[str, Any], update: Mapping[str, Any]) -> Optional[str]:
    """``rawOutput.output``, else ``rawOutput.message``, else the first text
    content; ``None`` when the update holds none of them."""
    for key in (KEY_OUTPUT, KEY_MESSAGE):
        value = raw_output.get(key)
        if isinstance(value, str):
            return value
    content = update.get(KEY_CONTENT)
    for item in content if isinstance(content, list) else []:
        text = _dict(_dict(item).get(KEY_CONTENT)).get(KEY_TEXT)
        if isinstance(text, str):
            return text
    return None


# ── the source ─────────────────────────────────────────────────────────

class KiroStreamJsonSource:
    """Stream-json event files under a configured root as ``AgentRecord``s."""

    source_id = SOURCE_ID
    contract_version = CONTRACT_VERSION
    capabilities = CAPABILITIES

    def discover(self, root: Optional[Path], *, since: Optional[str] = None) -> list[RecordRef]:
        """One ref per session found in the ``*.jsonl`` files under ``root``
        (``None`` is the configured root; nothing when none is set) whose
        first object is ``runStarted``, the files of one session in path
        order. ``since`` is inclusive. A file that cannot be read is
        skipped."""
        base = self._resolve_root(root)
        if base is None or not base.is_dir():
            return []
        cutoff = None if since is None else _epoch(since)
        files: dict[str, list[Path]] = {}
        mtimes: dict[str, float] = {}
        for path in _jsonl_paths(base):
            try:
                mtime = path.stat().st_mtime
                objects = [o for o in _read_objects(path) if o is not None]
            except OSError:
                continue
            if not objects or objects[0].get(KEY_TYPE) != EVENT_RUN_STARTED:
                continue
            for sid in dict.fromkeys(sid for sid, obj in _attributed(objects) if sid and obj):
                files.setdefault(sid, []).append(path)
                mtimes[sid] = max(mtimes.get(sid, 0.0), mtime)
        return [
            RecordRef(source_id=SOURCE_ID, native_id=sid, source_files=tuple(paths),
                      latest_mtime=mtimes[sid])
            for sid, paths in files.items()
            if cutoff is None or mtimes[sid] >= cutoff
        ]

    def load(self, ref: RecordRef) -> list[AgentRecord]:
        """The record of one session. Never raises on a bad line; a file
        that cannot be read is counted and skipped."""
        builder = _Builder(ref.native_id)
        for path in sorted(Path(p) for p in ref.source_files):
            counts: list[int] = []
            try:
                objects = _read_objects(path, counts)
            except OSError:
                builder.unreadable += 1
                continue
            for (sid, obj), replaced in zip(_attributed(objects), counts):
                if sid == ref.native_id:
                    builder.feed(obj)
                    builder.replaced += replaced
        return [builder.record(tuple(str(p) for p in sorted(Path(p) for p in ref.source_files)))]

    @staticmethod
    def _resolve_root(root: Optional[Path]) -> Optional[Path]:
        if root is not None:
            return Path(root)
        from ..config import load_config
        return load_config().source_root(SOURCE_ID)


def _jsonl_paths(base: Path) -> list[Path]:
    found: list[Path] = []
    for dirpath, _dirs, names in os.walk(base):
        found.extend(Path(dirpath) / n for n in names if n.endswith(JSONL_SUFFIX))
    return sorted(found)


def register() -> None:
    register_source(SOURCE_ID, KiroStreamJsonSource)
