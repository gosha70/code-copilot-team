# session_analytics.registry — ingestion sources by copilot id.
#
# Delegates to the record contract's registry (agentic_records.registry,
# #583): a legacy adapter registers as a source wrapped in
# ``LegacyAdapterSource``; a native ``RecordSource`` (an entry point, or
# ``register_source``) registers as itself. ``get_adapter`` gives legacy
# callers a session adapter for either. Resolution is by copilot id
# (``claude-code``, ``aider``). Duplicate registration is a programmer
# error and raises (``DuplicateRegistrationError``, a RuntimeError).

from __future__ import annotations

from typing import Any, Callable

from agentic_records import registry as _ar
from agentic_records.compat import LegacyAdapterSource, SourceSessionAdapter
from agentic_records.registry import UnknownSourceError, register_source

from . import constants as C
from .contracts import SessionAdapter

__all__ = [
    "UnknownAdapterError",
    "get_adapter",
    "get_source",
    "list_adapter_ids",
    "register_adapter",
    "register_source",
    "selected_ids",
    "usable_source",
]

_AdapterFactory = Callable[[], SessionAdapter]


class UnknownAdapterError(UnknownSourceError):
    pass


def register_adapter(copilot_id: str, factory: _AdapterFactory) -> None:
    """Register a legacy session adapter as a ``RecordSource``."""
    register_source(copilot_id, lambda: LegacyAdapterSource(factory()))


def list_adapter_ids() -> list[str]:
    """The ids ``ingest`` drives: every registered source except the ones
    a dedicated command drives with its own roots."""
    return [
        source_id for source_id in _ar.list_source_ids()
        if source_id not in C.DEDICATED_RUN_SOURCES
    ]


def selected_ids(copilots: Any) -> list[str]:
    """The ids an ingest or discovery call drives: those named, or every
    ingestible source. A source a dedicated command stores is refused by
    name — going through ``ingest`` would bypass that command's rules."""
    if not copilots:
        return list_adapter_ids()
    for copilot_id in copilots:
        command = C.DEDICATED_RUN_COMMANDS.get(copilot_id)
        if command is not None:
            raise UnknownAdapterError(
                f"{copilot_id!r} is not ingested by `ingest`; its runs are stored by `{command}`"
            )
    return list(copilots)


def get_source(copilot_id: str) -> Any:
    try:
        return _ar.get_source(copilot_id)
    except UnknownSourceError:
        known = ", ".join(_ar.list_source_ids()) or "(none)"
        raise UnknownAdapterError(
            f"unknown copilot adapter: {copilot_id!r}; registered: {known}"
        ) from None


def usable_source(copilot_id: str) -> Any:
    """``get_source``, except that an entry-point source that cannot be
    used is logged, recorded and returned as ``None`` (a built-in raises)."""
    try:
        return _ar.usable_source(copilot_id)
    except UnknownSourceError:
        known = ", ".join(_ar.list_source_ids()) or "(none)"
        raise UnknownAdapterError(
            f"unknown copilot adapter: {copilot_id!r}; registered: {known}"
        ) from None


def get_adapter(copilot_id: str) -> SessionAdapter:
    """The legacy adapter of a wrapped one; any other source as a
    ``SourceSessionAdapter``."""
    source = get_source(copilot_id)
    if isinstance(source, LegacyAdapterSource):
        return source.adapter
    return SourceSessionAdapter(source)


def _reset_for_tests() -> None:
    """Clear the registry. Test-suite use only."""
    _ar._reset_for_tests()
