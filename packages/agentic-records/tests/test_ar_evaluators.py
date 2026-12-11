# Tests for agentic_records.protocols.run_evaluator and the built-in
# evaluators (FR-22, FR-23). Every expected value is written out by hand for
# a hand-built record; nothing is derived from the code under test.

from __future__ import annotations

import dataclasses
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agentic_records import model as m
from agentic_records import protocols as p
from agentic_records import registry
from agentic_records.builtin import BUILTIN_EVALUATORS, register_builtins
from agentic_records.builtin import evaluators as evaluators_module
from agentic_records.builtin.evaluators import (
    HeadlessEfficiency,
    HeadlessTrajectory,
    RunExpectations,
    load_defaults,
)

SRC = "synthetic"
NID = "rec-1"
CLOCK = "2026-12-08T09:00:00Z"
T0 = "2026-12-08T10:00:00Z"
T30 = "2026-12-08T10:00:30Z"
T130 = "2026-12-08T10:02:10Z"
CAP_NAMES = [f.name for f in dataclasses.fields(m.Capabilities)]


def caps(**given) -> m.Capabilities:
    values = dict.fromkeys(CAP_NAMES)
    values.update(given)
    return m.Capabilities(**values)


def record(steps=(), *, capabilities=None, driver=m.Driver.UNKNOWN, kind=m.Kind.UNKNOWN,
           usage=None) -> m.AgentRecord:
    return m.AgentRecord(
        source_id=SRC, native_id=NID, kind=kind, kind_basis="test", driver=driver,
        capabilities=capabilities if capabilities is not None else caps(),
        steps=tuple(steps), usage=usage,
    )


def step_ref(seq: int) -> m.EntityRef:
    return m.EntityRef(m.ENTITY_STEP, SRC, f"{NID}#{seq}")


def call(seq, tool, tool_input):
    return m.Step(seq, m.StepType.TOOL_CALL, m.ActorType.AGENT, tool_name_raw=tool, input=tool_input)


def result(seq, parent, *, is_error=None, exit_status=None):
    return m.Step(seq, m.StepType.TOOL_RESULT, m.ActorType.AGENT, parent_seq=parent,
                  is_error=is_error, exit_status=exit_status)


def metrics_of(evaluation: m.Evaluation) -> dict:
    return {metric.name: metric for metric in evaluation.metrics}


class _Spy:
    """An evaluator that records the calls it receives."""

    evaluator_id = "spy"
    version = "9.9"
    kind = m.EVAL_KIND_OUTCOME

    def __init__(self, requires):
        self.requires = frozenset(requires)
        self.calls = []

    def applies_to(self, target):
        return True

    def evaluate(self, target, ctx):
        self.calls.append(target)
        return m.Evaluation(self.evaluator_id, self.version, self.kind, m.ref_of(target),
                            m.EVAL_STATUS_COMPLETED, metrics=(m.Metric("ran", True),))


class TestRunEvaluatorRules(unittest.TestCase):
    def assert_not_measurable(self, spy, target, *, reason_has, **ctx):
        evaluation = p.run_evaluator(spy, target, ctx)
        self.assertEqual(spy.calls, [])
        self.assertEqual(evaluation.status, m.EVAL_STATUS_NOT_MEASURABLE)
        self.assertEqual(evaluation.metrics, ())
        self.assertEqual(evaluation.findings, ())
        self.assertEqual(evaluation.evaluator_id, "spy")
        self.assertEqual(evaluation.evaluator_version, "9.9")
        self.assertEqual(evaluation.kind, m.EVAL_KIND_OUTCOME)
        self.assertEqual(evaluation.target, m.ref_of(target))
        reason = evaluation.inputs_seen[p.INPUT_NOT_MEASURABLE_REASON]
        self.assertIsInstance(reason, str)
        self.assertIn(reason_has, reason)
        return evaluation

    def test_a_requirement_whose_value_is_false_is_unmet(self) -> None:
        spy = _Spy({"tool_input"})
        self.assert_not_measurable(spy, record(capabilities=caps(tool_input=False)),
                                   reason_has="tool_input")

    def test_a_requirement_whose_value_is_none_is_unmet(self) -> None:
        spy = _Spy({"timestamps"})
        self.assert_not_measurable(spy, record(capabilities=caps(timestamps=None)),
                                   reason_has="timestamps")

    def test_a_requirement_that_is_not_a_capability_is_unmet(self) -> None:
        spy = _Spy({"not_a_capability"})
        every_capability_true = caps(**dict.fromkeys(CAP_NAMES, True))
        self.assert_not_measurable(spy, record(capabilities=every_capability_true),
                                   reason_has="not_a_capability")

    def test_the_reason_names_every_unmet_requirement_and_the_capabilities_that_hold(self) -> None:
        spy = _Spy({"tool_input", "timestamps", "tokens"})
        evaluation = self.assert_not_measurable(
            spy, record(capabilities=caps(tool_input=False, timestamps=None, tokens=True, prompt=True)),
            reason_has="timestamps, tool_input")
        self.assertEqual(evaluation.inputs_seen[p.INPUT_CAPABILITIES], "prompt,tokens")

    def test_a_requirement_that_is_true_runs_the_evaluator(self) -> None:
        spy = _Spy({"tool_input", "timestamps"})
        target = record(capabilities=caps(tool_input=True, timestamps=True))
        evaluation = p.run_evaluator(spy, target, {})
        self.assertEqual(spy.calls, [target])
        self.assertEqual(metrics_of(evaluation)["ran"].value, True)
        self.assertIs(type(metrics_of(evaluation)["ran"].value), bool)

    def test_a_run_with_a_requirement_is_not_measurable(self) -> None:
        run = m.Run(SRC, "run-1", "wf", agents=())
        evaluation = self.assert_not_measurable(_Spy({"timestamps"}), run, reason_has="run")
        self.assertNotIn(p.INPUT_CAPABILITIES, evaluation.inputs_seen)

    def test_a_run_without_requirements_runs_the_evaluator(self) -> None:
        spy = _Spy(set())
        run = m.Run(SRC, "run-1", "wf", agents=())
        p.run_evaluator(spy, run, {})
        self.assertEqual(spy.calls, [run])

    def test_human_turns_with_an_automation_driver_is_not_measurable(self) -> None:
        spy = _Spy({"human_turns"})
        self.assert_not_measurable(
            spy, record(capabilities=caps(human_turns=True), driver=m.Driver.AUTOMATION),
            reason_has="automation")

    def test_human_turns_with_an_unknown_driver_is_not_measurable(self) -> None:
        spy = _Spy({"human_turns"})
        self.assert_not_measurable(
            spy, record(capabilities=caps(human_turns=True), driver=m.Driver.UNKNOWN),
            reason_has="unknown")

    def test_human_turns_with_a_human_driver_runs_the_evaluator(self) -> None:
        spy = _Spy({"human_turns"})
        target = record(capabilities=caps(human_turns=True), driver=m.Driver.HUMAN)
        p.run_evaluator(spy, target, {})
        self.assertEqual(spy.calls, [target])

    def test_the_driver_decides_not_the_kind_for_human_turns(self) -> None:
        cases = (
            (m.Kind.INTERACTIVE, m.Driver.AUTOMATION, False),
            (m.Kind.INTERACTIVE, m.Driver.AGENT, False),
            (m.Kind.HEADLESS, m.Driver.HUMAN, True),
            (m.Kind.SUBAGENT, m.Driver.AGENT, False),
        )
        for kind, driver, runs in cases:
            spy = _Spy({"human_turns"})
            target = record(capabilities=caps(human_turns=True), driver=driver, kind=kind)
            with self.subTest(kind=kind, driver=driver):
                outcome = p.run_evaluator(spy, target, {})
                self.assertEqual(len(spy.calls), 1 if runs else 0)
                self.assertEqual(outcome.status,
                                 m.EVAL_STATUS_COMPLETED if runs else m.EVAL_STATUS_NOT_MEASURABLE)

    def test_a_driver_other_than_human_is_never_enough(self) -> None:
        for driver in m.Driver:
            if driver is m.Driver.HUMAN:
                continue
            spy = _Spy({"human_turns"})
            with self.subTest(driver=driver):
                self.assert_not_measurable(
                    spy, record(capabilities=caps(human_turns=True), driver=driver), reason_has=driver.value)

    def test_the_driver_is_not_checked_unless_human_turns_is_required(self) -> None:
        spy = _Spy({"tokens"})
        target = record(capabilities=caps(tokens=True), driver=m.Driver.AUTOMATION)
        p.run_evaluator(spy, target, {})
        self.assertEqual(spy.calls, [target])

    def test_the_record_kind_changes_nothing(self) -> None:
        for kind in m.Kind:
            met, unmet = _Spy({"tokens"}), _Spy({"tokens"})
            p.run_evaluator(met, record(capabilities=caps(tokens=True), kind=kind), {})
            outcome = p.run_evaluator(unmet, record(capabilities=caps(tokens=False), kind=kind), {})
            self.assertEqual(len(met.calls), 1, kind)
            self.assertEqual(unmet.calls, [], kind)
            self.assertEqual(outcome.status, m.EVAL_STATUS_NOT_MEASURABLE, kind)

    def test_created_at_is_the_clock_of_the_context_or_none(self) -> None:
        spy = _Spy({"tokens"})
        target = record(capabilities=caps(tokens=False))
        self.assertEqual(p.run_evaluator(spy, target, {p.CTX_CLOCK: CLOCK}).created_at, CLOCK)
        self.assertIsNone(p.run_evaluator(spy, target, {}).created_at)

    def test_the_protocols_are_unchanged_by_the_function(self) -> None:
        self.assertTrue(isinstance(_Spy(set()), p.Evaluator))


class TestBuiltinRegistration(unittest.TestCase):
    def setUp(self) -> None:
        registry._reset_for_tests()
        self.addCleanup(registry._reset_for_tests)

    def test_the_three_register_explicitly_and_are_evaluators(self) -> None:
        register_builtins()
        self.assertEqual(registry.list_evaluator_ids(),
                         ["headless.efficiency", "headless.trajectory", "run.expectations"])
        self.assertEqual(sorted(BUILTIN_EVALUATORS), registry.list_evaluator_ids())
        for evaluator_id in registry.list_evaluator_ids():
            evaluator = registry.get_evaluator(evaluator_id)
            self.assertTrue(isinstance(evaluator, p.Evaluator))
            self.assertEqual(evaluator.evaluator_id, evaluator_id)
            self.assertEqual(evaluator.version, m.CONTRACT_VERSION)

    def test_the_defaults_are_data(self) -> None:
        self.assertEqual(load_defaults(), {"headless.efficiency": {"idle_wait_seconds": 60}})


class TestHeadlessTrajectory(unittest.TestCase):
    evaluator = HeadlessTrajectory()
    caps_ok = caps(tool_input=True)

    def run_it(self, steps, **ctx):
        return p.run_evaluator(self.evaluator, record(steps, capabilities=self.caps_ok), ctx)

    def messy(self):
        return [
            m.Step(0, m.StepType.PROMPT, m.ActorType.HUMAN, text="go"),
            call(1, "Bash", {"command": "ls", "cwd": "."}),
            result(2, 1, is_error=False, exit_status=0),
            call(3, "execute_bash", {"cwd": ".", "command": "ls"}),       # same command, keys reordered
            result(4, 3, is_error=True, exit_status=1),                   # a failure
            call(5, "Write", {"file_path": "a.py", "content": "x"}),
            result(6, 5),                                                 # no outcome reported
            call(7, "Edit", {"file_path": "a.py", "old": "x", "new": "y"}),  # a.py written again
            result(8, 7, is_error=False),
        ]

    def test_repeated_command_churn_and_failures_with_an_unreported_result(self) -> None:
        evaluation = self.run_it(self.messy(), clock=CLOCK)
        self.assertEqual(evaluation.status, m.EVAL_STATUS_COMPLETED)
        self.assertEqual(evaluation.kind, m.EVAL_KIND_FACTS)
        self.assertEqual(evaluation.created_at, CLOCK)
        self.assertEqual(evaluation.target, m.EntityRef(m.ENTITY_AGENT_RECORD, SRC, NID))
        self.assertEqual(evaluation.metrics, (
            m.Metric("repeated_commands", 1),
            m.Metric("edit_churn", 1),
            m.Metric("failures_observed", 1, measurable=m.MEASURABLE_LOWER_BOUND,
                     reason="1 of 4 tool results report no outcome"),
        ))
        for metric in evaluation.metrics:
            self.assertIs(type(metric.value), int)
        self.assertEqual(evaluation.inputs_seen, {
            "tool_calls": 4, "calls_without_input": 0, "tool_results": 4, "results_without_outcome": 1})

    def test_findings_carry_the_steps_that_show_them(self) -> None:
        evaluation = self.run_it(self.messy())
        self.assertEqual(evaluation.findings, (
            m.Finding("REPEATED_COMMAND", m.SEVERITY_LOW, evidence=(step_ref(3),), count=1),
            m.Finding("EDIT_CHURN", m.SEVERITY_LOW, evidence=(step_ref(7),), count=1),
            m.Finding("TOOL_FAILURE", m.SEVERITY_MEDIUM, evidence=(step_ref(4),), count=1),
        ))

    def test_one_result_with_no_outcome_makes_zero_failures_a_lower_bound_not_a_measured_zero(self) -> None:
        evaluation = self.run_it([
            call(0, "Bash", {"command": "ls"}),
            result(1, 0),                                    # no outcome reported
            call(2, "Bash", {"command": "pwd"}),
            result(3, 2, is_error=False, exit_status=0),
        ])
        failures = metrics_of(evaluation)["failures_observed"]
        self.assertEqual((failures.value, failures.measurable), (0, m.MEASURABLE_LOWER_BOUND))
        self.assertEqual(failures.reason, "1 of 2 tool results report no outcome")
        self.assertEqual(evaluation.findings, ())

    def test_every_outcome_reported_measures_failures_as_yes(self) -> None:
        steps = [s for s in self.messy()]
        steps[6] = result(6, 5, is_error=False)
        evaluation = self.run_it(steps)
        failures = metrics_of(evaluation)["failures_observed"]
        self.assertEqual((failures.value, failures.measurable, failures.reason),
                         (1, m.MEASURABLE_YES, None))

    def test_a_nonzero_exit_status_is_a_failure_even_without_is_error(self) -> None:
        evaluation = self.run_it([call(0, "bash", {"command": "false"}), result(1, 0, exit_status=2)])
        failures = metrics_of(evaluation)["failures_observed"]
        self.assertEqual((failures.value, failures.measurable), (1, m.MEASURABLE_YES))

    def test_no_failures_is_a_zero_not_none_and_has_no_findings(self) -> None:
        evaluation = self.run_it([call(0, "bash", {"command": "ls"}), result(1, 0, is_error=False, exit_status=0)])
        self.assertEqual(evaluation.metrics, (
            m.Metric("repeated_commands", 0), m.Metric("edit_churn", 0), m.Metric("failures_observed", 0)))
        self.assertIs(type(evaluation.metrics[2].value), int)
        self.assertEqual(evaluation.findings, ())

    def test_a_different_input_or_tool_is_not_a_repeat(self) -> None:
        evaluation = self.run_it([
            call(0, "bash", {"command": "ls"}), call(1, "bash", {"command": "ls -l"}),
            call(2, "write", {"path": "a"}), call(3, "write", {"path": "b"}),
        ])
        self.assertEqual((metrics_of(evaluation)["repeated_commands"].value,
                          metrics_of(evaluation)["edit_churn"].value), (0, 0))

    def test_a_third_identical_call_counts_as_one_more_repeat(self) -> None:
        evaluation = self.run_it([call(i, "bash", {"command": "ls"}) for i in range(3)])
        self.assertEqual(metrics_of(evaluation)["repeated_commands"].value, 2)
        self.assertEqual(evaluation.findings[0].evidence, (step_ref(1), step_ref(2)))
        self.assertEqual(evaluation.findings[0].count, 2)

    def test_a_call_without_input_is_not_compared(self) -> None:
        evaluation = self.run_it([call(0, "bash", None), call(1, "bash", None)])
        self.assertEqual(metrics_of(evaluation)["repeated_commands"].value, 0)
        self.assertEqual(evaluation.inputs_seen["calls_without_input"], 2)

    def test_not_measurable_when_tool_input_was_redacted(self) -> None:
        target = record(self.messy(), capabilities=caps(tool_input=False))
        evaluation = p.run_evaluator(self.evaluator, target, {})
        self.assertEqual(evaluation.status, m.EVAL_STATUS_NOT_MEASURABLE)
        self.assertEqual(evaluation.metrics, ())

    def test_applies_only_to_a_record_with_a_tool_call(self) -> None:
        self.assertTrue(self.evaluator.applies_to(record([call(0, "bash", {})])))
        self.assertFalse(self.evaluator.applies_to(record([m.Step(0, m.StepType.PROMPT, m.ActorType.HUMAN)])))
        self.assertFalse(self.evaluator.applies_to(m.Run(SRC, "r", "wf", agents=())))


def stamped(seq, ts, step_type=m.StepType.MESSAGE, **kw):
    return m.Step(seq, step_type, m.ActorType.AGENT, ts=ts, ts_basis=kw.pop("basis", m.TimeBasis.OBSERVED), **kw)


class TestHeadlessEfficiency(unittest.TestCase):
    evaluator = HeadlessEfficiency()
    caps_ok = caps(timestamps=True)

    def run_it(self, steps, *, usage=None, **ctx):
        return p.run_evaluator(self.evaluator, record(steps, capabilities=self.caps_ok, usage=usage), ctx)

    def test_one_idle_wait_over_the_default_threshold(self) -> None:
        evaluation = self.run_it([
            stamped(0, T0, m.StepType.PROMPT),
            stamped(1, T30, m.StepType.MESSAGE),
            stamped(2, T130, m.StepType.TOOL_RESULT),
        ], clock=CLOCK)
        self.assertEqual(evaluation.status, m.EVAL_STATUS_COMPLETED)
        self.assertEqual(evaluation.created_at, CLOCK)
        self.assertEqual(evaluation.metrics, (
            m.Metric("idle_waits", 1),
            m.Metric("idle_wait_seconds_total", 100.0, unit="s"),
            m.Metric("time_ms.message", 100000, unit="ms"),
            m.Metric("time_ms.prompt", 30000, unit="ms"),
            m.Metric("steps_without_time", 0),
        ))
        self.assertIs(type(evaluation.metrics[0].value), int)
        self.assertIs(type(evaluation.metrics[1].value), float)
        self.assertEqual(evaluation.inputs_seen, {
            "idle_wait_seconds": 60, "stamped_steps": 3, "bracketed_steps_not_used": 0,
            "out_of_order_gaps": 0})

    def test_the_default_threshold_is_read_from_the_defaults_data(self) -> None:
        steps = [stamped(0, T0), stamped(1, T30), stamped(2, T130)]   # gaps of 30 s and 100 s
        self.assertEqual(metrics_of(self.run_it(steps))["idle_waits"].value, 1)       # packaged: 60
        with tempfile.TemporaryDirectory() as tmp:
            for threshold, expected in ((20, 2), (200, 0)):
                with self.subTest(idle_wait_seconds=threshold):
                    (Path(tmp) / evaluators_module.DEFAULTS_FILE).write_text(
                        json.dumps({"headless.efficiency": {"idle_wait_seconds": threshold}}),
                        encoding="utf-8")
                    with mock.patch.object(evaluators_module.resources, "files", return_value=Path(tmp)):
                        evaluation = self.run_it(steps)
                    self.assertEqual(metrics_of(evaluation)["idle_waits"].value, expected)
                    self.assertEqual(evaluation.inputs_seen["idle_wait_seconds"], threshold)

    def test_the_threshold_can_be_overridden_by_the_context_config(self) -> None:
        steps = [stamped(0, T0), stamped(1, T30), stamped(2, T130)]
        evaluation = self.run_it(steps, config={"headless.efficiency": {"idle_wait_seconds": 20}})
        self.assertEqual((metrics_of(evaluation)["idle_waits"].value,
                          metrics_of(evaluation)["idle_wait_seconds_total"].value), (2, 130.0))
        self.assertEqual(evaluation.inputs_seen["idle_wait_seconds"], 20)
        evaluation = self.run_it(steps, config={"headless.efficiency": {"idle_wait_seconds": 100}})
        self.assertEqual(metrics_of(evaluation)["idle_waits"].value, 0)   # 100 s is not over 100

    def test_a_threshold_that_is_not_a_number_is_an_error(self) -> None:
        for bad in ("60", True, -1, None):
            with self.assertRaises(ValueError, msg=repr(bad)):
                self.run_it([stamped(0, T0)], config={"headless.efficiency": {"idle_wait_seconds": bad}})

    def test_time_comes_from_stamped_steps_only_and_duration_wins_over_a_gap(self) -> None:
        evaluation = self.run_it([
            stamped(0, T0, m.StepType.PROMPT),
            m.Step(1, m.StepType.THOUGHT, m.ActorType.AGENT, duration_ms=5000),       # order only: ignored
            stamped(2, T30, m.StepType.TOOL_CALL, duration_ms=7),                     # its own duration
            stamped(3, T130, m.StepType.TOOL_RESULT),                                 # last: no gap
            stamped(4, "2026-12-08T10:03:00Z", m.StepType.MESSAGE, basis=m.TimeBasis.BRACKETED),
        ])
        by_name = metrics_of(evaluation)
        self.assertEqual(by_name["time_ms.prompt"], m.Metric("time_ms.prompt", 30000, unit="ms"))
        self.assertEqual(by_name["time_ms.tool_call"], m.Metric("time_ms.tool_call", 7, unit="ms"))
        self.assertNotIn("time_ms.thought", by_name)
        self.assertNotIn("time_ms.tool_result", by_name)
        self.assertNotIn("time_ms.message", by_name)
        self.assertEqual(by_name["steps_without_time"].value, 1)
        self.assertEqual(evaluation.inputs_seen["bracketed_steps_not_used"], 1)

    def test_steps_without_time_counts_order_only_steps(self) -> None:
        evaluation = self.run_it([
            m.Step(0, m.StepType.PROMPT, m.ActorType.HUMAN),
            m.Step(1, m.StepType.MESSAGE, m.ActorType.AGENT),
            stamped(2, T0), stamped(3, T30),
            stamped(4, "not a time"),
        ])
        self.assertEqual(metrics_of(evaluation)["steps_without_time"], m.Metric("steps_without_time", 3))

    def test_no_stamped_step_leaves_the_idle_waits_unmeasured_not_zero(self) -> None:
        evaluation = self.run_it([m.Step(0, m.StepType.PROMPT, m.ActorType.HUMAN)])
        by_name = metrics_of(evaluation)
        waits = by_name["idle_waits"]
        self.assertEqual((waits.value, waits.measurable), (None, m.MEASURABLE_NO))
        self.assertIsNotNone(waits.reason)
        self.assertEqual(by_name["idle_wait_seconds_total"].value, None)
        self.assertEqual(by_name["steps_without_time"].value, 1)

    def test_a_gap_that_runs_backwards_is_not_time(self) -> None:
        evaluation = self.run_it([stamped(0, T130, m.StepType.PROMPT), stamped(1, T0, m.StepType.MESSAGE)])
        by_name = metrics_of(evaluation)
        self.assertNotIn("time_ms.prompt", by_name)
        self.assertEqual(by_name["idle_waits"].value, 0)
        self.assertEqual(evaluation.inputs_seen["out_of_order_gaps"], 1)

    def test_costs_are_per_step_type_and_unit_and_never_summed_across_units(self) -> None:
        evaluation = self.run_it([
            stamped(0, T0, m.StepType.USAGE, usage=m.Usage(cost=0.5, cost_unit="credits")),
            stamped(1, T30, m.StepType.USAGE, usage=m.Usage(cost=1.25, cost_unit="credits")),
            stamped(2, T130, m.StepType.USAGE, usage=m.Usage(cost=2.0, cost_unit="usd")),
            m.Step(3, m.StepType.MESSAGE, m.ActorType.AGENT, usage=m.Usage(cost=0.0, cost_unit="usd")),
            m.Step(4, m.StepType.MESSAGE, m.ActorType.AGENT, usage=m.Usage(tokens_input=4)),
        ])
        costs = [mt for mt in evaluation.metrics if mt.name.startswith("cost.")]
        self.assertEqual(costs, [
            m.Metric("cost.message", 0.0, unit="usd"),
            m.Metric("cost.usage", 1.75, unit="credits"),
            m.Metric("cost.usage", 2.0, unit="usd"),
        ])
        self.assertIs(type(costs[0].value), float)

    def test_a_record_with_only_a_total_reports_it_under_its_unit(self) -> None:
        evaluation = self.run_it([stamped(0, T0)], usage=m.Usage(cost=0.375, cost_unit="usd"))
        costs = [mt for mt in evaluation.metrics if mt.name.startswith("cost.")]
        self.assertEqual(costs, [m.Metric("cost.record", 0.375, unit="usd")])

    def test_no_cost_anywhere_gives_no_cost_metric(self) -> None:
        evaluation = self.run_it([stamped(0, T0), stamped(1, T30)])
        self.assertFalse([mt for mt in evaluation.metrics if mt.name.startswith("cost.")])

    def test_not_measurable_without_the_timestamps_capability(self) -> None:
        target = record([stamped(0, T0)], capabilities=caps(timestamps=None))
        self.assertEqual(p.run_evaluator(self.evaluator, target, {}).status, m.EVAL_STATUS_NOT_MEASURABLE)

    def test_applies_to_a_record_with_steps(self) -> None:
        self.assertTrue(self.evaluator.applies_to(record([stamped(0, T0)])))
        self.assertFalse(self.evaluator.applies_to(record([])))


class TestRunExpectations(unittest.TestCase):
    evaluator = RunExpectations()
    run_ref = m.EntityRef(m.ENTITY_RUN, SRC, "run-1")

    def run_of(self, states_by_id):
        """A run with one expectation per key; ``states_by_id[id]`` lists the
        states of that expectation's observations."""
        observations = tuple(
            m.Observation(self.run_ref, "verifier.x", True, m.Authority.PIPELINE,
                          expectation_id=eid, state=state)
            for eid, states in states_by_id.items() for state in states
        )
        return m.Run(SRC, "run-1", "wf", agents=(),
                     expectations=tuple(m.Expectation(eid, "spec") for eid in states_by_id),
                     observations=observations)

    def state_of(self, *states):
        evaluation = p.run_evaluator(self.evaluator, self.run_of({"FR-1": states}), {})
        return metrics_of(evaluation)["expectation.FR-1.state"].value

    def test_observations_roll_up_by_precedence(self) -> None:
        met, not_met, unknown, waived = (m.ExpectationState.MET, m.ExpectationState.NOT_MET,
                                         m.ExpectationState.UNKNOWN, m.ExpectationState.WAIVED)
        self.assertEqual(self.state_of(met, met), "met")
        self.assertEqual(self.state_of(met, not_met), "not_met")
        self.assertEqual(self.state_of(met, waived), "waived")
        self.assertEqual(self.state_of(unknown, waived), "unknown")
        self.assertEqual(self.state_of(not_met, waived), "not_met")
        self.assertEqual(self.state_of(met, unknown), "unknown")
        self.assertEqual(self.state_of(not_met, unknown, waived, met), "not_met")

    def test_an_expectation_without_observations_is_unevaluated(self) -> None:
        self.assertEqual(self.state_of(), "unevaluated")

    def test_an_observation_without_a_state_does_not_count(self) -> None:
        run = self.run_of({"FR-1": [m.ExpectationState.MET]})
        extra = m.Observation(self.run_ref, "check.lint", False, m.Authority.CODE, expectation_id="FR-1")
        run = dataclasses.replace(run, observations=run.observations + (extra,))
        evaluation = p.run_evaluator(self.evaluator, run, {})
        self.assertEqual(metrics_of(evaluation)["expectation.FR-1.state"].value, "met")
        self.assertEqual(evaluation.inputs_seen["observations_used"], 1)

    def test_counts_and_rate_leave_a_waived_expectation_out_of_both_sides(self) -> None:
        S = m.ExpectationState
        run = self.run_of({
            "FR-1": [S.MET], "FR-2": [S.MET, S.MET], "FR-3": [S.NOT_MET],
            "FR-4": [S.WAIVED], "FR-5": [S.UNKNOWN], "FR-6": [],
        })
        evaluation = p.run_evaluator(self.evaluator, run, {p.CTX_CLOCK: CLOCK})
        self.assertEqual(evaluation.status, m.EVAL_STATUS_COMPLETED)
        self.assertEqual(evaluation.kind, m.EVAL_KIND_OUTCOME)
        self.assertEqual(evaluation.target, self.run_ref)
        self.assertEqual(evaluation.created_at, CLOCK)
        self.assertEqual(evaluation.metrics, (
            m.Metric("expectation.FR-1.state", "met"),
            m.Metric("expectation.FR-2.state", "met"),
            m.Metric("expectation.FR-3.state", "not_met"),
            m.Metric("expectation.FR-4.state", "waived"),
            m.Metric("expectation.FR-5.state", "unknown"),
            m.Metric("expectation.FR-6.state", "unevaluated"),
            m.Metric("expectations_met", 2),
            m.Metric("expectations_not_met", 1),
            m.Metric("expectations_unknown", 1),
            m.Metric("expectations_waived", 1),
            m.Metric("expectations_unevaluated", 1),
            m.Metric("rate", 2 / 3),
        ))
        self.assertIs(type(metrics_of(evaluation)["expectations_met"].value), int)
        self.assertIs(type(metrics_of(evaluation)["rate"].value), float)

    def test_rate_zero_when_nothing_is_met_is_a_float_zero_not_unmeasured(self) -> None:
        evaluation = p.run_evaluator(self.evaluator, self.run_of({"FR-1": [m.ExpectationState.NOT_MET]}), {})
        rate = metrics_of(evaluation)["rate"]
        self.assertEqual((rate.value, rate.measurable), (0.0, m.MEASURABLE_YES))
        self.assertIs(type(rate.value), float)

    def test_rate_is_not_measurable_when_nothing_was_evaluated(self) -> None:
        S = m.ExpectationState
        for states in ({"FR-1": [S.WAIVED], "FR-2": [S.UNKNOWN]}, {"FR-1": []}):
            rate = metrics_of(p.run_evaluator(self.evaluator, self.run_of(states), {}))["rate"]
            self.assertIsNone(rate.value)
            self.assertEqual(rate.measurable, m.MEASURABLE_NO)
            self.assertIsNotNone(rate.reason)

    def test_an_observation_of_an_unlisted_expectation_is_ignored(self) -> None:
        run = self.run_of({"FR-1": [m.ExpectationState.MET]})
        stray = m.Observation(self.run_ref, "x", True, m.Authority.CODE,
                              expectation_id="FR-9", state=m.ExpectationState.NOT_MET)
        run = dataclasses.replace(run, observations=run.observations + (stray,))
        names = [mt.name for mt in p.run_evaluator(self.evaluator, run, {}).metrics]
        self.assertNotIn("expectation.FR-9.state", names)

    def test_applies_to_a_run_with_expectations_and_needs_no_capability(self) -> None:
        self.assertEqual(self.evaluator.requires, frozenset())
        self.assertTrue(self.evaluator.applies_to(self.run_of({"FR-1": []})))
        self.assertFalse(self.evaluator.applies_to(m.Run(SRC, "r", "wf", agents=())))
        self.assertFalse(self.evaluator.applies_to(record([])))


if __name__ == "__main__":
    unittest.main()
