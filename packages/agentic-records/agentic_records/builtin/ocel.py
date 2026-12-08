"""The OCEL 2.0 JSON sink (FR-26).

Writes the JSON form of an OCEL 2.0 event log: ``objectTypes``,
``eventTypes``, ``objects`` and ``events``, plus the caller's provenance
under ``x-provenance``. An event type is an activity; an object's id is
``"<type>:<key>"``. Every event carries ``id``, ``type``, ``time`` (ISO-8601
UTC), ``attributes`` (``name``/``value``) and ``relationships``
(``objectId``/``qualifier``).

An event without a time, or with one that is not an ISO-8601 time, is left
out and counted (rule 3: a time is never invented), and so is an object
only such events name. The document is a pure function of the events: the
same events give the same bytes (sorted keys, events by time then id,
objects and types by name).

Attribute types are declared per event type from the values written:
``boolean``, ``integer``, ``float`` (integers and floats together) or
``string``. When an attribute's values would mix kinds that do not fit one
type they are all written as the text of their JSON form, so a declared type
always matches what is written. ``None`` and non-finite numbers are omitted.
"""

from __future__ import annotations

import datetime
import json
import math
import os
import tempfile
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional

from ..model import LogEvent, Value

SINK_ID = "ocel2-json"

KEY_OBJECT_TYPES = "objectTypes"
KEY_EVENT_TYPES = "eventTypes"
KEY_OBJECTS = "objects"
KEY_EVENTS = "events"
KEY_PROVENANCE = "x-provenance"

PROVENANCE_PATH_KEY = "path"
SUMMARY_EVENTS_WRITTEN = "events_written"
SUMMARY_EVENTS_WITHOUT_TIME = "events_without_time"
SUMMARY_OBJECTS_WRITTEN = "objects_written"
SUMMARY_PATH = "path"

#: Event attributes the sink writes from the ``LogEvent``'s own fields; an
#: event attribute of the same name is not written.
ATTR_ACTOR_TYPE = "actor_type"
ATTR_ACTOR_ID = "actor_id"
ATTR_LIFECYCLE = "lifecycle"
ATTR_TS_BASIS = "ts_basis"

TYPE_BOOLEAN = "boolean"
TYPE_INTEGER = "integer"
TYPE_FLOAT = "float"
TYPE_STRING = "string"

_OBJECT_ID_SEP = ":"
_UTC_SUFFIX = "Z"
_TIME_SEPARATORS = frozenset("T ")
_JSON_INDENT = 2


def _iso_utc(ts: Optional[str]) -> Optional[tuple[datetime.datetime, str]]:
    """``ts`` as an aware UTC datetime and its canonical text, or ``None``
    when it is not an ISO-8601 time. A time with no offset is read as UTC,
    which is what the contract says a step's ``ts`` is."""
    if not isinstance(ts, str) or not ts:
        return None
    if _TIME_SEPARATORS.isdisjoint(ts):
        return None                  # a date alone: no time of day to write
    try:
        parsed = datetime.datetime.fromisoformat(ts)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=datetime.timezone.utc)
    parsed = parsed.astimezone(datetime.timezone.utc)
    return parsed, parsed.isoformat().replace("+00:00", _UTC_SUFFIX)


def _kind(value: Any) -> Optional[str]:
    if isinstance(value, bool):
        return TYPE_BOOLEAN
    if isinstance(value, int):
        return TYPE_INTEGER
    if isinstance(value, float):
        return TYPE_FLOAT if math.isfinite(value) else None
    if isinstance(value, str):
        return TYPE_STRING
    return None


def _object_id(object_type: str, key: str) -> str:
    return f"{object_type}{_OBJECT_ID_SEP}{key}"


def _scalar(value: Any) -> Any:
    """``value`` when it is a scalar, else its deterministic JSON text (a
    producer defect must not lose the document)."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    try:
        return json.dumps(value, sort_keys=True, default=str)
    except TypeError:                # keys that cannot be ordered
        return json.dumps(value, default=str)


def _event_values(event: LogEvent) -> dict[str, Value]:
    values: dict[str, Value] = {
        k: _scalar(v) for k, v in event.attributes.items()
        if k not in (ATTR_ACTOR_TYPE, ATTR_ACTOR_ID, ATTR_LIFECYCLE, ATTR_TS_BASIS)
    }
    values[ATTR_ACTOR_TYPE] = event.actor_type.value
    values[ATTR_LIFECYCLE] = event.lifecycle
    values[ATTR_TS_BASIS] = event.ts_basis.value
    if event.actor_id is not None:
        values[ATTR_ACTOR_ID] = event.actor_id
    return {k: v for k, v in values.items() if _kind(v) is not None}


def _declared_type(kinds: set[str]) -> str:
    if len(kinds) == 1:
        return next(iter(kinds))
    if kinds == {TYPE_INTEGER, TYPE_FLOAT}:
        return TYPE_FLOAT
    return TYPE_STRING


def _written(value: Value, declared: str) -> Value:
    if declared == TYPE_STRING and not isinstance(value, str):
        return json.dumps(value)
    if declared == TYPE_FLOAT and not isinstance(value, bool):
        return float(value)
    return value


class Ocel2JsonSink:
    """Writes ``LogEvent`` items as an OCEL 2.0 JSON document."""

    sink_id = SINK_ID

    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path) if path is not None else None

    def write(self, items: Iterable[object], *, provenance: Mapping[str, Value]) -> Mapping[str, Value]:
        target = self.path
        if target is None and provenance.get(PROVENANCE_PATH_KEY):
            target = Path(str(provenance[PROVENANCE_PATH_KEY]))
        if target is None:
            raise ValueError("Ocel2JsonSink needs a path: pass one or give provenance['path']")

        timed: list[tuple[datetime.datetime, str, str, LogEvent, dict[str, Value]]] = []
        without_time = 0
        seen: set[str] = set()
        for item in items:
            if not isinstance(item, LogEvent):
                raise TypeError(f"Ocel2JsonSink writes LogEvent items, got {type(item).__name__}")
            if item.event_id in seen:
                raise ValueError(f"duplicate event id {item.event_id!r}")
            seen.add(item.event_id)
            when = _iso_utc(item.ts)
            if when is None:
                without_time += 1
                continue
            timed.append((when[0], item.event_id, when[1], item, _event_values(item)))
        timed.sort(key=lambda row: (row[0], row[1]))

        kinds: dict[str, dict[str, set[str]]] = {}
        object_types: dict[str, str] = {}
        for _, _, _, event, values in timed:
            by_name = kinds.setdefault(event.activity, {})
            for name, value in values.items():
                by_name.setdefault(name, set()).add(_kind(value))     # type: ignore[arg-type]
            for obj in event.objects:
                object_types[_object_id(obj.type, obj.key)] = obj.type
        declared = {
            activity: {name: _declared_type(k) for name, k in sorted(by_name.items())}
            for activity, by_name in kinds.items()
        }

        events = [
            {
                "id": event_id,
                "type": event.activity,
                "time": text,
                "attributes": [
                    {"name": name, "value": _written(value, declared[event.activity][name])}
                    for name, value in sorted(values.items())
                ],
                "relationships": [
                    {"objectId": _object_id(o.type, o.key), "qualifier": o.qualifier or ""}
                    for o in event.objects
                ],
            }
            for _, event_id, text, event, values in timed
        ]
        document = {
            KEY_OBJECT_TYPES: [
                {"name": name, "attributes": []} for name in sorted(set(object_types.values()))
            ],
            KEY_EVENT_TYPES: [
                {"name": activity, "attributes": [{"name": n, "type": t} for n, t in by_name.items()]}
                for activity, by_name in sorted(declared.items())
            ],
            KEY_OBJECTS: [
                {"id": oid, "type": object_types[oid], "attributes": [], "relationships": []}
                for oid in sorted(object_types)
            ],
            KEY_EVENTS: events,
            KEY_PROVENANCE: {k: v for k, v in provenance.items() if k != PROVENANCE_PATH_KEY},
        }
        _write_atomically(target, json.dumps(document, sort_keys=True, indent=_JSON_INDENT) + "\n")
        return {
            SUMMARY_EVENTS_WRITTEN: len(events),
            SUMMARY_EVENTS_WITHOUT_TIME: without_time,
            SUMMARY_OBJECTS_WRITTEN: len(object_types),
            SUMMARY_PATH: str(target),
        }


def _write_atomically(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
