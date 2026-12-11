"""agentic_records.builtin — what ships with the contract.

``register_builtins()`` registers the built-in evaluators, the default
projector and the OCEL 2.0 JSON sink in ``agentic_records.registry``. It is explicit and is never reached through
the package's own entry points: an installed package plus an explicit
registration would otherwise collide on every id (plan D13). A consumer
calls it once, from one place.
"""

from __future__ import annotations

from ..registry import register_evaluator, register_projector, register_sink
from .ocel import SINK_ID, Ocel2JsonSink
from .projector import PROJECTOR_ID, DefaultProjector
from .evaluators import (
    EFFICIENCY_ID,
    EXPECTATIONS_ID,
    TRAJECTORY_ID,
    HeadlessEfficiency,
    HeadlessTrajectory,
    RunExpectations,
)

BUILTIN_EVALUATORS = {
    TRAJECTORY_ID: HeadlessTrajectory,
    EFFICIENCY_ID: HeadlessEfficiency,
    EXPECTATIONS_ID: RunExpectations,
}

BUILTIN_PROJECTORS = {PROJECTOR_ID: DefaultProjector}
BUILTIN_SINKS = {SINK_ID: Ocel2JsonSink}


def register_builtins() -> None:
    """Register every built-in evaluator, projector and sink. ``DuplicateRegistrationError`` when one is
    already registered."""
    for evaluator_id, factory in BUILTIN_EVALUATORS.items():
        register_evaluator(evaluator_id, factory)
    for projector_id, projector in BUILTIN_PROJECTORS.items():
        register_projector(projector_id, projector)
    for sink_id, sink in BUILTIN_SINKS.items():
        register_sink(sink_id, sink)


__all__ = ["BUILTIN_EVALUATORS", "BUILTIN_PROJECTORS", "BUILTIN_SINKS", "register_builtins"]
