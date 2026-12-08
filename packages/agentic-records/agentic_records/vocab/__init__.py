"""agentic_records.vocab — the contract's data vocabularies (rule 6).

``tool-names.json`` maps a harness's raw tool name to a canonical id;
``activities.json`` maps steps and observations to event-log activity
names, per process. Both are data, read through ``importlib.resources``
so an installed copy works the same as a source checkout.
"""

from __future__ import annotations

import json
from functools import lru_cache
from importlib import resources
from types import MappingProxyType
from typing import Any, Mapping, Optional

from ..model import StepType

TOOL_NAMES_FILE = "tool-names.json"
ACTIVITIES_FILE = "activities.json"

TOOL_NAMES_MAP_KEY = "map"

ACTIVITIES_VERSION_KEY = "version"
ACTIVITIES_STEPS_KEY = "steps"
ACTIVITIES_OBSERVATIONS_KEY = "observations"
ACTIVITIES_PROCESSES_KEY = "processes"
PROCESS_CASE_OBJECT_TYPE_KEY = "case_object_type"
PROCESS_ACTIVITIES_KEY = "activities"

WILDCARD = "*"
PREFIX_PATTERN_SUFFIX = ".*"

# StepType values whose activity depends on the canonical tool name.
TOOL_KEYED_STEP_TYPES = (StepType.TOOL_CALL.value, StepType.TOOL_RESULT.value)


def _read_json(filename: str) -> Any:
    text = resources.files(__package__).joinpath(filename).read_text(encoding="utf-8")
    return json.loads(text)


@lru_cache(maxsize=1)
def load_tool_names() -> Mapping[str, str]:
    """Raw tool name (lowercased) -> canonical id."""
    raw = _read_json(TOOL_NAMES_FILE).get(TOOL_NAMES_MAP_KEY) or {}
    return MappingProxyType({str(k).lower(): str(v) for k, v in raw.items()})


def canonical_tool_name(raw: str) -> str:
    """The canonical id of a raw tool name, matched case-insensitively.

    An unmapped name falls through to its lowercased form, so a new tool
    still groups consistently; an empty name gives ``""``.
    """
    if not raw:
        return ""
    lowered = raw.lower()
    return load_tool_names().get(lowered, lowered)


@lru_cache(maxsize=1)
def load_activities() -> Mapping[str, Any]:
    """The activity vocabulary, validated. ``ValueError`` on a bad file."""
    data = _read_json(ACTIVITIES_FILE)
    validate_activities(data)
    return data


def validate_activities(data: Any) -> None:
    """Raise ``ValueError`` unless ``data`` has the structure of activities.json."""
    if not isinstance(data, dict):
        raise ValueError(f"{ACTIVITIES_FILE}: top level must be an object")
    expected = {
        ACTIVITIES_VERSION_KEY, ACTIVITIES_STEPS_KEY,
        ACTIVITIES_OBSERVATIONS_KEY, ACTIVITIES_PROCESSES_KEY,
    }
    missing = expected - set(data)
    if missing:
        raise ValueError(f"{ACTIVITIES_FILE}: missing sections {sorted(missing)}")
    if not isinstance(data[ACTIVITIES_VERSION_KEY], str):
        raise ValueError(f"{ACTIVITIES_FILE}: {ACTIVITIES_VERSION_KEY!r} must be a string")

    steps = data[ACTIVITIES_STEPS_KEY]
    if not isinstance(steps, dict):
        raise ValueError(f"{ACTIVITIES_FILE}: {ACTIVITIES_STEPS_KEY!r} must be an object")
    step_values = {member.value for member in StepType}
    unknown = set(steps) - step_values
    absent = step_values - set(steps)
    if unknown or absent:
        raise ValueError(
            f"{ACTIVITIES_FILE}: {ACTIVITIES_STEPS_KEY!r} must map every step type "
            f"exactly (unknown {sorted(unknown)}, missing {sorted(absent)})"
        )
    activities: set[str] = set()
    for step_type, entry in steps.items():
        where = f"{ACTIVITIES_STEPS_KEY}.{step_type}"
        if step_type in TOOL_KEYED_STEP_TYPES:
            activities |= _activity_table(entry, where)
        else:
            activities.add(_activity_name(entry, where))

    activities |= _activity_table(data[ACTIVITIES_OBSERVATIONS_KEY], ACTIVITIES_OBSERVATIONS_KEY)

    processes = data[ACTIVITIES_PROCESSES_KEY]
    if not isinstance(processes, dict) or not processes:
        raise ValueError(f"{ACTIVITIES_FILE}: {ACTIVITIES_PROCESSES_KEY!r} must be a non-empty object")
    for key, process in processes.items():
        where = f"{ACTIVITIES_PROCESSES_KEY}.{key}"
        if not isinstance(process, dict):
            raise ValueError(f"{ACTIVITIES_FILE}: {where} must be an object")
        _activity_name(process.get(PROCESS_CASE_OBJECT_TYPE_KEY), f"{where}.{PROCESS_CASE_OBJECT_TYPE_KEY}")
        listed = process.get(PROCESS_ACTIVITIES_KEY)
        if not isinstance(listed, list) or not listed:
            raise ValueError(f"{ACTIVITIES_FILE}: {where}.{PROCESS_ACTIVITIES_KEY} must be a non-empty list")
        for name in listed:
            if name not in activities:
                raise ValueError(
                    f"{ACTIVITIES_FILE}: {where} lists {name!r}, which no step or observation maps to"
                )


def _activity_name(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{ACTIVITIES_FILE}: {where} must be a non-empty string")
    return value


def _activity_table(table: Any, where: str) -> set[str]:
    if not isinstance(table, dict):
        raise ValueError(f"{ACTIVITIES_FILE}: {where} must be an object")
    if WILDCARD not in table:
        raise ValueError(f"{ACTIVITIES_FILE}: {where} needs a {WILDCARD!r} fallback")
    return {_activity_name(v, f"{where}.{k}") for k, v in table.items()}


def activity_for_step(step_type: Any, canonical_tool: Optional[str] = None) -> str:
    """The activity of a step of ``step_type`` (a ``StepType`` or its value).

    ``tool_call`` and ``tool_result`` are keyed by the canonical tool id
    (``canonical_tool_name``), never the raw name; a tool the table does not
    list takes the ``"*"`` entry. ``ValueError`` for an unknown step type.
    """
    value = step_type.value if isinstance(step_type, StepType) else step_type
    steps = load_activities()[ACTIVITIES_STEPS_KEY]
    if value not in steps:
        raise ValueError(f"unknown step type {value!r}")
    if value in TOOL_KEYED_STEP_TYPES:
        table = steps[value]
        if not canonical_tool or canonical_tool == WILDCARD:
            return table[WILDCARD]
        return table.get(canonical_tool, table[WILDCARD])
    return steps[value]


def activity_for_observation(name: str) -> str:
    """The activity of an observation called ``name``: an exact entry, else
    the longest ``"<prefix>.*"`` pattern ``name`` starts with, else ``"*"``."""
    table = load_activities()[ACTIVITIES_OBSERVATIONS_KEY]
    if name in table and name != WILDCARD:
        return table[name]
    best: Optional[str] = None
    for pattern in table:
        if pattern.endswith(PREFIX_PATTERN_SUFFIX) and pattern != WILDCARD:
            prefix = pattern[: -len(WILDCARD)]            # keeps the trailing "."
            if name.startswith(prefix) and (best is None or len(pattern) > len(best)):
                best = pattern
    return table[best] if best is not None else table[WILDCARD]
