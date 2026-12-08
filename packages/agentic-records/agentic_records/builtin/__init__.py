"""agentic_records.builtin — what ships with the contract.

``register_builtins()`` registers the built-in evaluators in
``agentic_records.registry``. It is explicit and is never reached through
the package's own entry points: an installed package plus an explicit
registration would otherwise collide on every id (plan D13). A consumer
calls it once, from one place.
"""

from __future__ import annotations

from ..registry import register_evaluator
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


def register_builtins() -> None:
    """Register every built-in. ``DuplicateRegistrationError`` when one is
    already registered."""
    for evaluator_id, factory in BUILTIN_EVALUATORS.items():
        register_evaluator(evaluator_id, factory)


__all__ = ["BUILTIN_EVALUATORS", "register_builtins"]
