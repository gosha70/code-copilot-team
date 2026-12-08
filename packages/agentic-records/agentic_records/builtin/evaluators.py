"""agentic_records.builtin.evaluators — the three evaluators that ship with
the contract (plan D25).

All of them read records as stored (after redaction) and nothing else: no
file, no clock. ``created_at`` is the ``clock`` entry of the context, when
the caller gives one. Run them through ``protocols.run_evaluator`` so rules
2 and 8 are enforced.

* ``headless.trajectory`` — repeated commands, edit churn and observed tool
  failures of a record whose tool input survives (``requires`` ``tool_input``).
* ``headless.efficiency`` — idle waits, time and cost per step type, from
  stamped steps only (``requires`` ``timestamps``).
* ``run.expectations`` — the state of each expectation of a run and the rate
  met / (met + not met) (``requires`` nothing).
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from importlib import resources
from typing import Any, Mapping, Optional, Union

from ..model import (
    CONTRACT_VERSION,
    ENTITY_STEP,
    EVAL_KIND_FACTS,
    EVAL_KIND_OUTCOME,
    EVAL_STATUS_COMPLETED,
    MEASURABLE_LOWER_BOUND,
    MEASURABLE_NO,
    SEVERITY_LOW,
    SEVERITY_MEDIUM,
    AgentRecord,
    EntityRef,
    Evaluation,
    ExpectationState,
    Finding,
    Metric,
    Run,
    Step,
    StepType,
    TimeBasis,
    ref_of,
    step_key,
)
from ..protocols import CTX_CLOCK, EvalContext
from ..vocab import canonical_tool_name

DEFAULTS_FILE = "evaluator-defaults.json"
CTX_CONFIG = "config"

TRAJECTORY_ID = "headless.trajectory"
EFFICIENCY_ID = "headless.efficiency"
EXPECTATIONS_ID = "run.expectations"

CONFIG_IDLE_WAIT_SECONDS = "idle_wait_seconds"

# headless.trajectory
CODE_REPEATED_COMMAND = "REPEATED_COMMAND"
CODE_EDIT_CHURN = "EDIT_CHURN"
CODE_TOOL_FAILURE = "TOOL_FAILURE"
METRIC_REPEATED_COMMANDS = "repeated_commands"
METRIC_EDIT_CHURN = "edit_churn"
METRIC_FAILURES_OBSERVED = "failures_observed"
SEEN_TOOL_CALLS = "tool_calls"
SEEN_CALLS_WITHOUT_INPUT = "calls_without_input"
SEEN_TOOL_RESULTS = "tool_results"
SEEN_RESULTS_WITHOUT_OUTCOME = "results_without_outcome"
WRITE_TOOLS = frozenset({"file_write", "file_edit"})
PATH_KEYS = ("path", "file_path")

# headless.efficiency
METRIC_IDLE_WAITS = "idle_waits"
METRIC_IDLE_WAIT_SECONDS_TOTAL = "idle_wait_seconds_total"
METRIC_TIME_PREFIX = "time_ms."
METRIC_COST_PREFIX = "cost."
METRIC_COST_RECORD = "cost.record"
METRIC_STEPS_WITHOUT_TIME = "steps_without_time"
UNIT_MS = "ms"
UNIT_SECONDS = "s"
SEEN_IDLE_WAIT_SECONDS = "idle_wait_seconds"
SEEN_STAMPED_STEPS = "stamped_steps"
SEEN_BRACKETED_STEPS = "bracketed_steps_not_used"
SEEN_OUT_OF_ORDER_GAPS = "out_of_order_gaps"
STAMPED_BASES = frozenset({TimeBasis.OBSERVED, TimeBasis.RUNNER})

# run.expectations
METRIC_EXPECTATION_PREFIX = "expectation."
METRIC_EXPECTATION_SUFFIX = ".state"
METRIC_COUNT_PREFIX = "expectations_"
METRIC_RATE = "rate"
SEEN_EXPECTATIONS = "expectations"
SEEN_OBSERVATIONS_USED = "observations_used"

# Worst first: the state an expectation reports is the first one any of its
# observations holds (FR-23, D37).
_STATE_PRECEDENCE = (
    ExpectationState.NOT_MET,
    ExpectationState.UNKNOWN,
    ExpectationState.WAIVED,
    ExpectationState.MET,
)

_MS = timedelta(milliseconds=1)


def load_defaults() -> Mapping[str, Mapping[str, Any]]:
    """The thresholds in ``evaluator-defaults.json``, by evaluator id."""
    text = resources.files(__package__).joinpath(DEFAULTS_FILE).read_text(encoding="utf-8")
    return json.loads(text)


def _config_value(ctx: EvalContext, evaluator_id: str, key: str) -> Any:
    """``key`` of ``evaluator_id``'s settings: the context's ``config``
    over the packaged defaults."""
    override = ctx.get(CTX_CONFIG)
    if isinstance(override, Mapping):
        section = override.get(evaluator_id)
        if isinstance(section, Mapping) and key in section:
            return section[key]
    return load_defaults()[evaluator_id][key]


def _created_at(ctx: EvalContext) -> Optional[str]:
    clock = ctx.get(CTX_CLOCK)
    return clock if isinstance(clock, str) else None


def _step_ref(record: AgentRecord, step: Step) -> EntityRef:
    return EntityRef(ENTITY_STEP, record.source_id, step_key(record.native_id, step.seq))


def _require(target: Any, cls: type, evaluator_id: str) -> None:
    if not isinstance(target, cls):
        raise TypeError(f"{evaluator_id} evaluates a {cls.__name__}, got {type(target).__name__}")


# ── headless.trajectory ────────────────────────────────────────────────


class HeadlessTrajectory:
    evaluator_id = TRAJECTORY_ID
    version = CONTRACT_VERSION
    kind = EVAL_KIND_FACTS
    requires = frozenset({"tool_input"})

    def applies_to(self, target: Union[AgentRecord, Run]) -> bool:
        return isinstance(target, AgentRecord) and any(
            step.type is StepType.TOOL_CALL for step in target.steps
        )

    def evaluate(self, target: Union[AgentRecord, Run], ctx: EvalContext) -> Evaluation:
        _require(target, AgentRecord, self.evaluator_id)
        seen_calls: set[tuple[str, str]] = set()
        written: set[str] = set()
        repeated: list[EntityRef] = []
        churned: list[EntityRef] = []
        failed: list[EntityRef] = []
        calls = results = calls_without_input = results_without_outcome = 0
        for step in target.steps:
            if step.type is StepType.TOOL_CALL:
                calls += 1
                tool = canonical_tool_name(step.tool_name_raw or "")
                if step.input is None:
                    calls_without_input += 1
                    continue
                key = (tool, json.dumps(step.input, sort_keys=True, separators=(",", ":"), default=str))
                if key in seen_calls:
                    repeated.append(_step_ref(target, step))
                seen_calls.add(key)
                path = _written_path(tool, step)
                if path is not None:
                    if path in written:
                        churned.append(_step_ref(target, step))
                    written.add(path)
            elif step.type is StepType.TOOL_RESULT:
                results += 1
                if step.is_error is None and step.exit_status is None:
                    results_without_outcome += 1
                elif step.is_error or (step.exit_status not in (None, 0)):
                    failed.append(_step_ref(target, step))
        if results_without_outcome:
            failures = Metric(
                METRIC_FAILURES_OBSERVED, len(failed), measurable=MEASURABLE_LOWER_BOUND,
                reason=f"{results_without_outcome} of {results} tool results report no outcome",
            )
        else:
            failures = Metric(METRIC_FAILURES_OBSERVED, len(failed))
        findings = tuple(
            Finding(code, severity, evidence=tuple(refs), count=len(refs))
            for code, severity, refs in (
                (CODE_REPEATED_COMMAND, SEVERITY_LOW, repeated),
                (CODE_EDIT_CHURN, SEVERITY_LOW, churned),
                (CODE_TOOL_FAILURE, SEVERITY_MEDIUM, failed),
            ) if refs
        )
        return Evaluation(
            evaluator_id=self.evaluator_id,
            evaluator_version=self.version,
            kind=self.kind,
            target=ref_of(target),
            status=EVAL_STATUS_COMPLETED,
            metrics=(
                Metric(METRIC_REPEATED_COMMANDS, len(repeated)),
                Metric(METRIC_EDIT_CHURN, len(churned)),
                failures,
            ),
            findings=findings,
            inputs_seen={
                SEEN_TOOL_CALLS: calls,
                SEEN_CALLS_WITHOUT_INPUT: calls_without_input,
                SEEN_TOOL_RESULTS: results,
                SEEN_RESULTS_WITHOUT_OUTCOME: results_without_outcome,
            },
            created_at=_created_at(ctx),
        )


def _written_path(tool: str, step: Step) -> Optional[str]:
    """The path a file-writing call writes, or ``None``."""
    if tool not in WRITE_TOOLS or not isinstance(step.input, Mapping):
        return None
    for key in PATH_KEYS:
        value = step.input.get(key)
        if isinstance(value, str) and value:
            return value
    return None


# ── headless.efficiency ────────────────────────────────────────────────


def _parse_ts(ts: Optional[str]) -> Optional[datetime]:
    if ts is None:
        return None
    try:
        moment = datetime.fromisoformat(ts)
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=timezone.utc)


class HeadlessEfficiency:
    evaluator_id = EFFICIENCY_ID
    version = CONTRACT_VERSION
    kind = EVAL_KIND_FACTS
    requires = frozenset({"timestamps"})

    def applies_to(self, target: Union[AgentRecord, Run]) -> bool:
        return isinstance(target, AgentRecord) and bool(target.steps)

    def evaluate(self, target: Union[AgentRecord, Run], ctx: EvalContext) -> Evaluation:
        _require(target, AgentRecord, self.evaluator_id)
        threshold = _config_value(ctx, self.evaluator_id, CONFIG_IDLE_WAIT_SECONDS)
        if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or threshold < 0:
            raise ValueError(f"{CONFIG_IDLE_WAIT_SECONDS} must be a number of seconds, not {threshold!r}")

        stamped: list[tuple[Step, datetime]] = []
        without_time = bracketed = 0
        for step in target.steps:
            moment = _parse_ts(step.ts) if step.ts_basis in STAMPED_BASES else None
            if moment is not None:
                stamped.append((step, moment))
            elif step.ts is None or step.ts_basis is TimeBasis.ORDER_ONLY:
                without_time += 1
            elif step.ts_basis is TimeBasis.BRACKETED:
                bracketed += 1
            else:
                without_time += 1

        idle_gaps: list[int] = []
        out_of_order = 0
        time_ms: dict[StepType, int] = {}
        for index, (step, moment) in enumerate(stamped):
            gap: Optional[int] = None
            if index + 1 < len(stamped):
                gap = (stamped[index + 1][1] - moment) // _MS
                if gap < 0:
                    out_of_order += 1
                    gap = None
                elif gap > threshold * 1000:
                    idle_gaps.append(gap)
            spent = step.duration_ms if step.duration_ms is not None else gap
            if spent is not None:
                time_ms[step.type] = time_ms.get(step.type, 0) + spent

        metrics: list[Metric] = []
        if len(stamped) >= 2:
            metrics.append(Metric(METRIC_IDLE_WAITS, len(idle_gaps)))
            metrics.append(Metric(METRIC_IDLE_WAIT_SECONDS_TOTAL, sum(idle_gaps) / 1000, unit=UNIT_SECONDS))
        else:
            reason = f"{len(stamped)} stamped steps; a gap needs two"
            metrics.append(Metric(METRIC_IDLE_WAITS, None, measurable=MEASURABLE_NO, reason=reason))
            metrics.append(Metric(METRIC_IDLE_WAIT_SECONDS_TOTAL, None, unit=UNIT_SECONDS,
                                  measurable=MEASURABLE_NO, reason=reason))
        metrics.extend(
            Metric(f"{METRIC_TIME_PREFIX}{step_type.value}", ms, unit=UNIT_MS)
            for step_type, ms in sorted(time_ms.items(), key=lambda item: item[0].value)
        )
        metrics.extend(_cost_metrics(target))
        metrics.append(Metric(METRIC_STEPS_WITHOUT_TIME, without_time))
        return Evaluation(
            evaluator_id=self.evaluator_id,
            evaluator_version=self.version,
            kind=self.kind,
            target=ref_of(target),
            status=EVAL_STATUS_COMPLETED,
            metrics=tuple(metrics),
            inputs_seen={
                SEEN_IDLE_WAIT_SECONDS: threshold,
                SEEN_STAMPED_STEPS: len(stamped),
                SEEN_BRACKETED_STEPS: bracketed,
                SEEN_OUT_OF_ORDER_GAPS: out_of_order,
            },
            created_at=_created_at(ctx),
        )


def _cost_metrics(record: AgentRecord) -> list[Metric]:
    """Cost per step type and ``cost_unit``; never summed across units. A
    record whose source reports only a total (no step carries a cost) gives
    that total under its own unit."""
    sums: dict[tuple[str, Optional[str]], float] = {}
    for step in record.steps:
        if step.usage is not None and step.usage.cost is not None:
            key = (step.type.value, step.usage.cost_unit)
            sums[key] = sums.get(key, 0.0) + step.usage.cost
    if sums:
        return [
            Metric(f"{METRIC_COST_PREFIX}{step_type}", total, unit=unit)
            for (step_type, unit), total in sorted(sums.items(), key=lambda item: (item[0][0], item[0][1] or ""))
        ]
    if record.usage is not None and record.usage.cost is not None:
        return [Metric(METRIC_COST_RECORD, float(record.usage.cost), unit=record.usage.cost_unit)]
    return []


# ── run.expectations ───────────────────────────────────────────────────


def _rolled_up(states: set[ExpectationState]) -> ExpectationState:
    for state in _STATE_PRECEDENCE:
        if state in states:
            return state
    return ExpectationState.UNEVALUATED


class RunExpectations:
    evaluator_id = EXPECTATIONS_ID
    version = CONTRACT_VERSION
    kind = EVAL_KIND_OUTCOME
    requires: frozenset[str] = frozenset()

    def applies_to(self, target: Union[AgentRecord, Run]) -> bool:
        return isinstance(target, Run) and bool(target.expectations)

    def evaluate(self, target: Union[AgentRecord, Run], ctx: EvalContext) -> Evaluation:
        _require(target, Run, self.evaluator_id)
        by_expectation: dict[str, set[ExpectationState]] = {e.id: set() for e in target.expectations}
        used = 0
        for obs in target.observations:
            if obs.state is not None and obs.expectation_id in by_expectation:
                by_expectation[obs.expectation_id].add(obs.state)
                used += 1
        states = {eid: _rolled_up(found) for eid, found in by_expectation.items()}
        counts = {state: 0 for state in ExpectationState}
        for state in states.values():
            counts[state] += 1
        metrics = [
            Metric(f"{METRIC_EXPECTATION_PREFIX}{eid}{METRIC_EXPECTATION_SUFFIX}", state.value)
            for eid, state in states.items()
        ]
        metrics.extend(
            Metric(f"{METRIC_COUNT_PREFIX}{state.value}", counts[state])
            for state in (ExpectationState.MET, ExpectationState.NOT_MET, ExpectationState.UNKNOWN,
                          ExpectationState.WAIVED, ExpectationState.UNEVALUATED)
        )
        decided = counts[ExpectationState.MET] + counts[ExpectationState.NOT_MET]
        if decided:
            metrics.append(Metric(METRIC_RATE, counts[ExpectationState.MET] / decided))
        else:
            metrics.append(Metric(METRIC_RATE, None, measurable=MEASURABLE_NO,
                                  reason="no expectation was met or not met"))
        return Evaluation(
            evaluator_id=self.evaluator_id,
            evaluator_version=self.version,
            kind=self.kind,
            target=ref_of(target),
            status=EVAL_STATUS_COMPLETED,
            metrics=tuple(metrics),
            inputs_seen={
                SEEN_EXPECTATIONS: len(states),
                SEEN_OBSERVATIONS_USED: used,
            },
            created_at=_created_at(ctx),
        )
