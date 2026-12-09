# session_analytics.ingest.scrub — what a source's record may not carry into
# the store (#583, M6/M7 of the PR review).
#
# A string that cannot be encoded as UTF-8 (a lone surrogate, which a JSON
# "\ud800" escape decodes to) or that Postgres text cannot hold (NUL) is not
# storable text: every such character becomes U+FFFD, and the replacements are
# counted. An integer a source supplies
# beyond 64 bits does not fit any integer column of either dialect: where a
# value may be absent (exit_status, duration_ms, parent_seq, a token count)
# it is dropped and counted, and a step whose own ``seq`` is out of range
# makes the record unstorable. Nothing here raises for a value it cannot
# store; ``clean_record`` says so by returning ``None``.

from __future__ import annotations

import dataclasses
import enum
import re
from dataclasses import dataclass
from typing import Any, Mapping, Optional

from agentic_records.model import AgentRecord, Step, Usage

from .. import constants as C

REPLACEMENT = "�"
_SURROGATES = re.compile("[\ud800-\udfff]")
NUL = "\x00"

#: The fields of a model type that may be absent and are stored in an
#: integer column.
_DROPPABLE_INTS = {
    Step: ("exit_status", "duration_ms", "parent_seq"),
    Usage: ("tokens_input", "tokens_output", "cache_read_tokens", "cache_write_tokens"),
}


@dataclass
class Tally:
    """What a scrub changed."""

    surrogates: int = 0   # lone surrogates replaced with U+FFFD
    nuls: int = 0         # NUL characters replaced with U+FFFD (Postgres text cannot hold one)
    dropped: int = 0      # integers beyond 64 bits dropped to None


def in_int64(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and abs(value) <= C.INT64_MAX


def clean_text(text: str, tally: Tally) -> str:
    cleaned, count = _SURROGATES.subn(REPLACEMENT, text)
    tally.surrogates += count
    if NUL in cleaned:
        tally.nuls += cleaned.count(NUL)
        cleaned = cleaned.replace(NUL, REPLACEMENT)
    return cleaned


def clean(obj: Any, tally: Tally) -> Any:
    """``obj`` with every string (and mapping key) free of lone surrogates
    and the droppable integers of ``_DROPPABLE_INTS`` types within 64
    bits. Frozen model values are rebuilt, never mutated."""
    if isinstance(obj, str):
        return clean_text(obj, tally)
    if obj is None or isinstance(obj, (bool, int, float, enum.Enum)):
        return obj
    if isinstance(obj, Mapping):
        return {clean(key, tally): clean(value, tally) for key, value in obj.items()}
    if isinstance(obj, (list, tuple)):
        return type(obj)(clean(item, tally) for item in obj)
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        droppable = _DROPPABLE_INTS.get(type(obj), ())
        changes: dict[str, Any] = {}
        for field in dataclasses.fields(obj):
            old = getattr(obj, field.name)
            new = clean(old, tally)
            if (field.name in droppable and isinstance(new, int)
                    and not isinstance(new, bool) and not in_int64(new)):
                new = None
                tally.dropped += 1
            if new is not old and new != old:
                changes[field.name] = new
        return dataclasses.replace(obj, **changes) if changes else obj
    return obj


def clean_record(record: AgentRecord, tally: Tally) -> Optional[AgentRecord]:
    """The record as it may be stored, or ``None`` when it cannot be: a step
    whose ``seq`` is not an integer within 64 bits has no row to be."""
    if any(not in_int64(step.seq) for step in record.steps):
        return None
    return clean(record, tally)
