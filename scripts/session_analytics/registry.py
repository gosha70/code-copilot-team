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

from typing import Any, Callable, Optional

from agentic_records import registry as _ar
from agentic_records.compat import LegacyAdapterSource, SourceSessionAdapter
from agentic_records.registry import UnknownSourceError, register_source

from . import constants as C
from .contracts import SessionAdapter

__all__ = [
    "UnknownAdapterError",
    "UnusableSourceError",
    "named_source",
    "usable_adapter",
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


_LEGACY_IDS: set[str] = set()


def register_adapter(copilot_id: str, factory: _AdapterFactory) -> None:
    """Register a legacy session adapter as a ``RecordSource``."""
    register_source(copilot_id, lambda: LegacyAdapterSource(factory()))
    _LEGACY_IDS.add(copilot_id)


def is_legacy(copilot_id: str) -> bool:
    """Whether ``copilot_id`` was registered as a legacy session adapter. Any
    other id (a native source, or one that is not registered here) is held to
    the rules a native record is held to."""
    return copilot_id in _LEGACY_IDS or copilot_id in C.BUILTIN_LEGACY_COPILOTS


def ensure_registered() -> None:
    """Load the registry when nothing is in it (``register_all`` is
    idempotent), so a caller that never ran it (a library user of
    ``OutboundPolicy``) is answered as one that did. A registry that already
    holds sources is left as it is."""
    if not _ar.list_source_ids():
        from ._register import register_all
        register_all()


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


class UnusableSourceError(UnknownAdapterError):
    """A source the caller NAMED cannot be used (an entry-point plugin whose
    factory fails). The message names the exception class, never its text."""


def named_source(copilot_id: str) -> Any:
    """``usable_source`` for a source the user named: one that cannot be used
    is an error, not a skip."""
    source = usable_source(copilot_id)
    if source is None:
        raise UnusableSourceError(
            f"source {copilot_id!r} cannot be used ({_ar.unusable_reason(copilot_id)})")
    return source


def usable_adapter(copilot_id: str) -> Optional[SessionAdapter]:
    """``get_adapter`` for a caller that skips a source that cannot be used
    (``None``): the legacy adapter of a wrapped one, else the source as a
    ``SourceSessionAdapter``."""
    source = usable_source(copilot_id)
    if source is None:
        return None
    return source.adapter if isinstance(source, LegacyAdapterSource) else SourceSessionAdapter(source)


def get_adapter(copilot_id: str) -> SessionAdapter:
    """The legacy adapter of a wrapped one; any other source as a
    ``SourceSessionAdapter``."""
    source = get_source(copilot_id)
    if isinstance(source, LegacyAdapterSource):
        return source.adapter
    return SourceSessionAdapter(source)


def _reset_for_tests() -> None:
    """Clear the registry. Test-suite use only."""
    _LEGACY_IDS.clear()
    _ar._reset_for_tests()
