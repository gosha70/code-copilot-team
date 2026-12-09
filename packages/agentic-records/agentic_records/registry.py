"""agentic_records.registry — sources, evaluators, projectors and sinks by id.

Each registry maps an id to a zero-argument factory; ``get_*`` calls it.
Built-ins register explicitly (a consumer keeps them grep-able in one
place); a component shipped in another distribution registers through an
entry point in one of the ``ENTRY_POINT_GROUPS``, whose name is the id and
whose loaded object is the factory. A duplicate id raises
``DuplicateRegistrationError``, whichever way it arrived. An entry point
that fails to load is logged at warning, kept in ``entry_point_errors()``
and does not stop the others. An entry-point source that loads but cannot be
used (its factory raises, it declares no ``Capabilities``, or its
``source_id`` is not its id) is likewise skipped by ``list_sources`` and
``usable_source`` and recorded; a built-in doing the same still raises.
"""

from __future__ import annotations

import dataclasses
import logging
from importlib.metadata import entry_points
from typing import Any, Callable, Optional

from .model import Capabilities

_log = logging.getLogger(__name__)

Factory = Callable[[], Any]

KIND_SOURCE = "source"
KIND_EVALUATOR = "evaluator"
KIND_PROJECTOR = "projector"
KIND_SINK = "sink"

GROUP_SOURCES = "agentic_records.sources"
GROUP_EVALUATORS = "agentic_records.evaluators"
GROUP_PROJECTORS = "agentic_records.projectors"
GROUP_SINKS = "agentic_records.sinks"

#: Entry-point group → the kind of component it registers.
ENTRY_POINT_GROUPS = {
    GROUP_SOURCES: KIND_SOURCE,
    GROUP_EVALUATORS: KIND_EVALUATOR,
    GROUP_PROJECTORS: KIND_PROJECTOR,
    GROUP_SINKS: KIND_SINK,
}

_CAPABILITY_FIELDS = tuple(f.name for f in dataclasses.fields(Capabilities))


class DuplicateRegistrationError(RuntimeError):
    """An id is registered a second time in the same registry."""


class UnknownComponentError(LookupError):
    """No component is registered under the id."""


class UnknownSourceError(UnknownComponentError):
    pass


class UnknownEvaluatorError(UnknownComponentError):
    pass


class UnknownProjectorError(UnknownComponentError):
    pass


class UnknownSinkError(UnknownComponentError):
    pass


_UNKNOWN_ERRORS = {
    KIND_SOURCE: UnknownSourceError,
    KIND_EVALUATOR: UnknownEvaluatorError,
    KIND_PROJECTOR: UnknownProjectorError,
    KIND_SINK: UnknownSinkError,
}

_REGISTRIES: dict[str, dict[str, Factory]] = {kind: {} for kind in _UNKNOWN_ERRORS}
_ENTRY_POINT_IDS: dict[str, set[str]] = {kind: set() for kind in _UNKNOWN_ERRORS}
_ENTRY_POINT_ERRORS: list[dict[str, str]] = []
_ENTRY_POINT_VALUES: dict[str, str] = {}   # source entry-point name -> its ``module:object``

#: What ``list_sources`` says of an entry-point source it cannot use.
KEY_AVAILABLE = "available"
KEY_REASON = "reason"


# ── generic ────────────────────────────────────────────────────────────


def _register(kind: str, component_id: str, factory: Factory) -> None:
    registry = _REGISTRIES[kind]
    if component_id in registry:
        raise DuplicateRegistrationError(f"{kind} already registered: {component_id!r}")
    if not callable(factory):
        raise TypeError(f"{kind} {component_id!r}: factory {factory!r} is not callable")
    registry[component_id] = factory


def _get(kind: str, component_id: str) -> Any:
    try:
        factory = _REGISTRIES[kind][component_id]
    except KeyError:
        known = ", ".join(_list(kind)) or "(none)"
        raise _UNKNOWN_ERRORS[kind](
            f"unknown {kind}: {component_id!r}; registered: {known}"
        ) from None
    return factory()


def _list(kind: str) -> list[str]:
    return sorted(_REGISTRIES[kind])


# ── per kind ───────────────────────────────────────────────────────────


def register_source(source_id: str, factory: Factory) -> None:
    _register(KIND_SOURCE, source_id, factory)


def register_evaluator(evaluator_id: str, factory: Factory) -> None:
    _register(KIND_EVALUATOR, evaluator_id, factory)


def register_projector(projector_id: str, factory: Factory) -> None:
    _register(KIND_PROJECTOR, projector_id, factory)


def register_sink(sink_id: str, factory: Factory) -> None:
    _register(KIND_SINK, sink_id, factory)


def get_source(source_id: str) -> Any:
    """A new instance of the source; ``ValueError`` when the instance's
    ``source_id`` is not the id it was registered under."""
    source = _get(KIND_SOURCE, source_id)
    declared = getattr(source, "source_id", None)
    if declared != source_id:
        raise ValueError(
            f"source registered as {source_id!r} declares source_id {declared!r}"
        )
    return source


def get_evaluator(evaluator_id: str) -> Any:
    return _get(KIND_EVALUATOR, evaluator_id)


def get_projector(projector_id: str) -> Any:
    return _get(KIND_PROJECTOR, projector_id)


def get_sink(sink_id: str) -> Any:
    return _get(KIND_SINK, sink_id)


def list_source_ids() -> list[str]:
    return _list(KIND_SOURCE)


def list_evaluator_ids() -> list[str]:
    return _list(KIND_EVALUATOR)


def list_projector_ids() -> list[str]:
    return _list(KIND_PROJECTOR)


def list_sink_ids() -> list[str]:
    return _list(KIND_SINK)


def capabilities_dict(caps: Capabilities) -> dict[str, Optional[bool]]:
    """All twelve capability fields, ``None`` kept as ``None``."""
    return {name: getattr(caps, name) for name in _CAPABILITY_FIELDS}


def _checked_source(source_id: str) -> Any:
    """The source with its ``Capabilities`` checked; ``TypeError`` when it
    declares none."""
    source = get_source(source_id)
    if not isinstance(getattr(source, "capabilities", None), Capabilities):
        raise TypeError(f"source {source_id!r} declares no Capabilities")
    return source


def usable_source(source_id: str) -> Optional[Any]:
    """The source, or ``None`` when it came from an entry point and cannot
    be used: its factory raises, it declares no ``Capabilities``, or its
    ``source_id`` is not its id. That is logged at warning (the entry point
    and the exception class, never the message) and recorded in
    ``entry_point_errors()``. A built-in with the same defect raises: it is
    a defect in the repository's own code. An unknown id raises
    ``UnknownSourceError``."""
    try:
        return _checked_source(source_id)
    except UnknownComponentError:
        raise
    except (Exception, SystemExit) as exc:  # noqa: BLE001 — a broken plugin must not stop the rest
        # SystemExit is a plugin's way of ending the process it was loaded
        # into: that is a failure to instantiate, like any other. Never
        # KeyboardInterrupt.
        if source_id not in _ENTRY_POINT_IDS[KIND_SOURCE]:
            raise
        reason = type(exc).__name__
        value = _ENTRY_POINT_VALUES.get(source_id, "")
        entry = {"group": GROUP_SOURCES, "name": source_id, "value": value, "error": reason}
        if entry not in _ENTRY_POINT_ERRORS:
            _ENTRY_POINT_ERRORS.append(entry)
        _log.warning("entry point %s = %s in %s is unusable and skipped: %s",
                     source_id, value, GROUP_SOURCES, reason)
        return None


def unusable_reason(source_id: str) -> Optional[str]:
    """The exception class ``usable_source`` recorded for ``source_id``."""
    return next((e["error"] for e in _ENTRY_POINT_ERRORS
                 if e["group"] == GROUP_SOURCES and e["name"] == source_id), None)


def list_sources() -> list[dict[str, Any]]:
    """Each registered source's ``source_id``, ``contract_version`` and
    ``capabilities`` (all twelve fields), sorted by id, so a UI can say
    what each source can and cannot show. An entry-point source that cannot
    be used is listed as ``{"source_id", "available": False, "reason":
    <exception class>}``; a built-in that cannot be used raises."""
    out: list[dict[str, Any]] = []
    for source_id in list_source_ids():
        source = usable_source(source_id)
        if source is None:
            reason = unusable_reason(source_id)
            out.append({"source_id": source_id, KEY_AVAILABLE: False, KEY_REASON: reason})
            continue
        out.append({
            "source_id": source_id,
            "contract_version": source.contract_version,
            "capabilities": capabilities_dict(source.capabilities),
        })
    return out


def entry_point_ids(kind: str) -> list[str]:
    """The ids of ``kind`` that arrived through an entry point."""
    return sorted(_ENTRY_POINT_IDS[kind])


# ── entry points ───────────────────────────────────────────────────────


def load_entry_points() -> dict[str, list[str]]:
    """Register every component declared in an ``ENTRY_POINT_GROUPS``
    group. Returns ``{kind: [ids registered by this call]}``.

    A failure to load an entry point, or a loaded value that is not
    callable, is logged at warning and recorded in
    ``entry_point_errors()``; the others still register. A duplicate id
    raises ``DuplicateRegistrationError``.
    """
    registered: dict[str, list[str]] = {kind: [] for kind in _UNKNOWN_ERRORS}
    for group, kind in ENTRY_POINT_GROUPS.items():
        for ep in entry_points(group=group):
            try:
                _register(kind, ep.name, ep.load())
            except DuplicateRegistrationError as exc:
                dist = ep.dist.name if ep.dist is not None else "unknown"
                raise DuplicateRegistrationError(
                    f"{exc} (from entry point {ep.value!r}, distribution {dist})") from exc
            except Exception as exc:  # noqa: BLE001 — a broken plugin must not stop the rest
                _ENTRY_POINT_ERRORS.append({
                    "group": group, "name": ep.name, "value": ep.value,
                    "error": f"{type(exc).__name__}: {exc}",
                })
                _log.warning("entry point %s = %s in %s failed to load: %s",
                             ep.name, ep.value, group, exc)
                continue
            _ENTRY_POINT_IDS[kind].add(ep.name)
            if kind == KIND_SOURCE:
                _ENTRY_POINT_VALUES[ep.name] = ep.value
            registered[kind].append(ep.name)
    return registered


def entry_point_errors() -> list[dict[str, str]]:
    """Every entry point that failed to load: ``group``, ``name``,
    ``value`` and ``error``."""
    return [dict(e) for e in _ENTRY_POINT_ERRORS]


def _reset_for_tests() -> None:
    """Clear every registry and the entry-point record. Test use only."""
    for kind in _REGISTRIES:
        _REGISTRIES[kind].clear()
        _ENTRY_POINT_IDS[kind].clear()
    _ENTRY_POINT_ERRORS.clear()
    _ENTRY_POINT_VALUES.clear()
