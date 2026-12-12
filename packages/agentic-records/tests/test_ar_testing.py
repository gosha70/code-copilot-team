# Tests for agentic_records.testing: the conformance kit passes a
# conforming source and names the rule each bad source breaks (FR-8).

from __future__ import annotations

import dataclasses
import tempfile
import unittest
from pathlib import Path
from typing import Any, Optional

from agentic_records import testing as kit
from agentic_records.model import (
    CONTRACT_VERSION,
    ActorType,
    AgentRecord,
    Observation,
    Run,
    Step,
    StepType,
    TimeBasis,
)
from agentic_records.protocols import RecordRef

_T = "2026-12-07T10:00:00Z"


class _Source:
    """A synthetic RecordSource yielding ``items`` for one ref per file."""

    def __init__(self, root: Path, items: list[Any], **overrides: Any) -> None:
        self.source_id = kit.SAMPLE_SOURCE_ID
        self.contract_version = CONTRACT_VERSION
        self.capabilities = kit.sample_capabilities()
        self._root = root
        self._items = items
        self._ref_source_id: Optional[str] = None
        self._missing_file = False
        for key, value in overrides.items():
            setattr(self, key, value)

    def discover(self, root, *, since=None):
        path = self._root / "events.jsonl"
        path.write_text("{}\n", encoding="utf-8")
        files = (path, self._root / "gone.jsonl") if self._missing_file else (path,)
        return [RecordRef(self._ref_source_id or self.source_id, "ref-1", files, path.stat().st_mtime)]

    def load(self, ref):
        return list(self._items)


def _with_steps(*steps: Step) -> AgentRecord:
    return dataclasses.replace(kit.sample_agent_record(), steps=tuple(steps))


class TestConformanceKit(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def _source(self, items: Optional[list[Any]] = None, **overrides: Any) -> _Source:
        if items is None:
            items = [kit.sample_agent_record(), kit.sample_run()]
        return _Source(self.root, items, **overrides)

    def _assert_violates(self, source: _Source, rule: str) -> None:
        with self.assertRaises(AssertionError) as ctx:
            kit.assert_source_conforms(source, self.root)
        self.assertIn(f"[{rule}]", str(ctx.exception))

    # ── a conforming source ──────────────────────────────────────────

    def test_conforming_source_passes(self) -> None:
        summary = kit.assert_source_conforms(self._source(), self.root)
        self.assertEqual(summary, {
            "source_id": kit.SAMPLE_SOURCE_ID, "refs": 1, "agent_records": 1, "runs": 1,
            "steps": len(kit.sample_agent_record().steps),
        })

    def test_capability_none_under_a_declared_none_passes(self) -> None:
        record = kit.sample_agent_record()
        caps = dataclasses.replace(record.capabilities, tool_duration=True)   # source: None
        kit.assert_source_conforms(self._source([dataclasses.replace(record, capabilities=caps)]), self.root)

    def test_result_paired_by_call_id_passes(self) -> None:
        record = _with_steps(
            Step(0, StepType.TOOL_CALL, ActorType.AGENT, call_id="c"),
            Step(1, StepType.TOOL_RESULT, ActorType.AGENT, call_id="c", is_error=None),
        )
        kit.assert_source_conforms(self._source([record]), self.root)

    # ── the FR-8 violations ──────────────────────────────────────────

    def test_no_capabilities(self) -> None:
        self._assert_violates(self._source(capabilities=None), kit.RULE_CAPABILITIES)

    def test_capabilities_attribute_missing(self) -> None:
        source = self._source()
        del source.capabilities
        self._assert_violates(source, kit.RULE_CAPABILITIES)

    def test_record_without_capabilities(self) -> None:
        record = dataclasses.replace(kit.sample_agent_record(), capabilities=None)
        self._assert_violates(self._source([record]), kit.RULE_CAPABILITIES)

    def test_item_neither_record_nor_run(self) -> None:
        observation = kit.sample_records()[2]
        self.assertIsInstance(observation, Observation)
        self._assert_violates(self._source([observation]), kit.RULE_ITEM_TYPE)

    def test_timestamp_with_order_only(self) -> None:
        record = _with_steps(Step(0, StepType.MESSAGE, ActorType.AGENT, ts=_T))
        self._assert_violates(self._source([record]), kit.RULE_TIMESTAMP_BASIS)

    def test_stamped_basis_without_timestamp(self) -> None:
        for basis in (TimeBasis.OBSERVED, TimeBasis.RUNNER, TimeBasis.BRACKETED):
            with self.subTest(basis=basis):
                record = _with_steps(Step(0, StepType.MESSAGE, ActorType.AGENT, ts_basis=basis))
                self._assert_violates(self._source([record]), kit.RULE_TIMESTAMP_BASIS)

    def test_stamped_basis_with_an_unusable_time(self) -> None:
        unusable = ("", " ", "yesterday", "2026-12-07", "20261207", "2026-12-07T", "2026-13-07T10:00:00Z", 1765101600)
        for basis in (TimeBasis.OBSERVED, TimeBasis.RUNNER, TimeBasis.BRACKETED):
            for ts in unusable:
                with self.subTest(basis=basis, ts=ts):
                    record = _with_steps(Step(0, StepType.MESSAGE, ActorType.AGENT, ts=ts, ts_basis=basis))
                    self._assert_violates(self._source([record]), kit.RULE_TIMESTAMP_TIME)

    def test_stamped_basis_with_an_iso_time_passes(self) -> None:
        for ts in (_T, "2026-12-07T10:00:00", "2026-12-07 10:00:00.123456", "2026-12-07T12:00:00+02:00"):
            with self.subTest(ts=ts):
                record = _with_steps(Step(0, StepType.MESSAGE, ActorType.AGENT, ts=ts, ts_basis=TimeBasis.OBSERVED))
                kit.assert_source_conforms(self._source([record]), self.root)

    def test_repeated_seq(self) -> None:
        record = _with_steps(Step(0, StepType.PROMPT, ActorType.HUMAN),
                             Step(0, StepType.MESSAGE, ActorType.AGENT))
        self._assert_violates(self._source([record]), kit.RULE_STEP_SEQ_REPEATED)

    def test_tool_result_without_call(self) -> None:
        cases = {
            "no parent, no call id": (Step(0, StepType.MESSAGE, ActorType.AGENT),
                                      Step(1, StepType.TOOL_RESULT, ActorType.AGENT)),
            "parent is not a call": (Step(0, StepType.MESSAGE, ActorType.AGENT),
                                     Step(1, StepType.TOOL_RESULT, ActorType.AGENT, parent_seq=0)),
            "unknown call id": (Step(0, StepType.TOOL_CALL, ActorType.AGENT, call_id="a"),
                                Step(1, StepType.TOOL_RESULT, ActorType.AGENT, call_id="b")),
            "call id disagrees with parent": (
                Step(0, StepType.TOOL_CALL, ActorType.AGENT, call_id="a"),
                Step(1, StepType.TOOL_CALL, ActorType.AGENT, call_id="b"),
                Step(2, StepType.TOOL_RESULT, ActorType.AGENT, call_id="b", parent_seq=0)),
        }
        for name, steps in cases.items():
            with self.subTest(case=name):
                self._assert_violates(self._source([_with_steps(*steps)]), kit.RULE_TOOL_RESULT_PAIRED)

    def test_a_string_where_an_enum_member_is_required_is_refused_by_name(self) -> None:
        sample = kit.sample_agent_record()
        cases = {
            "step type": _with_steps(Step(0, "tool_result", ActorType.AGENT)),
            "step actor": _with_steps(Step(0, StepType.MESSAGE, "agent")),
            "step ts_basis": _with_steps(Step(0, StepType.MESSAGE, ActorType.AGENT, ts_basis="order_only")),
            "record kind": dataclasses.replace(sample, kind="headless"),
            "record driver": dataclasses.replace(sample, driver="automation"),
        }
        for name, record in cases.items():
            with self.subTest(case=name):
                self._assert_violates(self._source([record]), kit.RULE_ENUM_MEMBER)

    def test_a_string_authority_or_state_on_a_run_is_refused(self) -> None:
        run = kit.sample_run()
        observations = (dataclasses.replace(run.observations[0], authority="pipeline"),) + run.observations[1:]
        states = (dataclasses.replace(run.observations[0], state="met"),) + run.observations[1:]
        expectations = (dataclasses.replace(run.expectations[0], authority="human"),) + run.expectations[1:]
        for name, changed in {"observation authority": dataclasses.replace(run, observations=observations),
                              "observation state": dataclasses.replace(run, observations=states),
                              "expectation authority": dataclasses.replace(run, expectations=expectations)}.items():
            with self.subTest(case=name):
                self._assert_violates(self._source([changed]), kit.RULE_ENUM_MEMBER)

    def test_a_none_state_is_still_allowed(self) -> None:
        run = kit.sample_run()
        none_state = dataclasses.replace(run.observations[1], state=None)
        kit.assert_source_conforms(
            self._source([kit.sample_agent_record(), dataclasses.replace(
                run, observations=(run.observations[0], none_state))]), self.root)

    def test_a_second_result_for_one_call_is_refused(self) -> None:
        cases = {
            "by parent_seq": (
                Step(0, StepType.TOOL_CALL, ActorType.AGENT, call_id="c"),
                Step(1, StepType.TOOL_RESULT, ActorType.AGENT, call_id="c", parent_seq=0),
                Step(2, StepType.TOOL_RESULT, ActorType.AGENT, call_id="c", parent_seq=0)),
            "by call_id": (
                Step(0, StepType.TOOL_CALL, ActorType.AGENT, call_id="c"),
                Step(1, StepType.TOOL_RESULT, ActorType.AGENT, call_id="c"),
                Step(2, StepType.TOOL_RESULT, ActorType.AGENT, call_id="c")),
            "one by each": (
                Step(0, StepType.TOOL_CALL, ActorType.AGENT, call_id="c"),
                Step(1, StepType.TOOL_RESULT, ActorType.AGENT, call_id="c", parent_seq=0),
                Step(2, StepType.TOOL_RESULT, ActorType.AGENT, call_id="c")),
        }
        for name, steps in cases.items():
            with self.subTest(case=name):
                self._assert_violates(self._source([_with_steps(*steps)]), kit.RULE_TOOL_RESULT_UNIQUE)

    def test_two_calls_with_one_result_each_still_conform(self) -> None:
        record = _with_steps(
            Step(0, StepType.TOOL_CALL, ActorType.AGENT, call_id="a"),
            Step(1, StepType.TOOL_CALL, ActorType.AGENT, call_id="b"),
            Step(2, StepType.TOOL_RESULT, ActorType.AGENT, call_id="b"),
            Step(3, StepType.TOOL_RESULT, ActorType.AGENT, call_id="a"),
        )
        kit.assert_source_conforms(self._source([record]), self.root)

    def test_record_capability_true_where_source_declares_false(self) -> None:
        record = kit.sample_agent_record()
        self.assertIs(record.capabilities.thinking, False)
        caps = dataclasses.replace(record.capabilities, thinking=True)
        self._assert_violates(self._source([dataclasses.replace(record, capabilities=caps)]),
                              kit.RULE_CAPABILITY_CEILING)

    # ── the kit's further rules ──────────────────────────────────────

    def test_not_a_record_source(self) -> None:
        source = self._source()
        source.discover = None
        del source.contract_version
        self._assert_violates(source, kit.RULE_PROTOCOL)

    def test_empty_source_id(self) -> None:
        self._assert_violates(self._source(source_id=""), kit.RULE_SOURCE_ID)

    def test_incompatible_contract_version(self) -> None:
        for version in ("0.2.0", "1.1.0", "0.1", "x"):
            with self.subTest(version=version):
                self._assert_violates(self._source(contract_version=version), kit.RULE_CONTRACT_VERSION)
        kit.assert_source_conforms(self._source(contract_version="0.1.7"), self.root)

    def test_capability_value_not_tri_state(self) -> None:
        caps = dataclasses.replace(kit.sample_capabilities(), tokens="yes")
        self._assert_violates(self._source(capabilities=caps), kit.RULE_CAPABILITY_VALUE)

    def test_ref_of_another_source(self) -> None:
        self._assert_violates(self._source(_ref_source_id="other"), kit.RULE_REF)

    def test_ref_file_missing(self) -> None:
        self._assert_violates(self._source(_missing_file=True), kit.RULE_REF_FILES)

    def test_item_of_another_source(self) -> None:
        for item in (dataclasses.replace(kit.sample_agent_record(), source_id="other"),
                     dataclasses.replace(kit.sample_run(), source_id="other")):
            with self.subTest(item=type(item).__name__):
                self._assert_violates(self._source([item]), kit.RULE_ITEM_SOURCE_ID)

    def test_seq_not_increasing(self) -> None:
        record = _with_steps(Step(1, StepType.PROMPT, ActorType.HUMAN),
                             Step(0, StepType.MESSAGE, ActorType.AGENT))
        self._assert_violates(self._source([record]), kit.RULE_STEP_SEQ_ORDER)

    def test_parent_seq_not_earlier(self) -> None:
        record = _with_steps(Step(0, StepType.TOOL_CALL, ActorType.AGENT, parent_seq=1),
                             Step(1, StepType.MESSAGE, ActorType.AGENT))
        self._assert_violates(self._source([record]), kit.RULE_PARENT_SEQ)

    def test_attribute_not_scalar(self) -> None:
        record = kit.sample_agent_record()
        bad_step = dataclasses.replace(record.steps[0], attributes={"list": [1]})
        run = kit.sample_run()
        bad_obs = dataclasses.replace(run.observations[0], attributes={"d": {}})
        for item in (dataclasses.replace(record, attributes={"t": (1,)}),
                     dataclasses.replace(record, steps=(bad_step,) + record.steps[1:]),
                     dataclasses.replace(run, attributes={"x": object()}),
                     dataclasses.replace(run, observations=(bad_obs,))):
            with self.subTest(item=type(item).__name__):
                self._assert_violates(self._source([item]), kit.RULE_ATTRIBUTE_VALUE)

    def test_observation_names_unknown_expectation(self) -> None:
        run = kit.sample_run()
        obs = dataclasses.replace(run.observations[0], expectation_id="FR-99")
        self._assert_violates(self._source([dataclasses.replace(run, observations=(obs,))]),
                              kit.RULE_OBSERVATION_EXPECTATION)

    def test_round_trip_failure(self) -> None:
        record = _with_steps(Step(0, StepType.TOOL_CALL, ActorType.AGENT, input={"args": ("a",)}))
        self._assert_violates(self._source([record]), kit.RULE_ROUND_TRIP)


class TestSampleRecords(unittest.TestCase):
    def test_one_of_every_top_level_type(self) -> None:
        names = [type(x).__name__ for x in kit.sample_records()]
        self.assertEqual(sorted(names), sorted([
            "AgentRecord", "Run", "Observation", "Feedback", "Evaluation", "LogEvent",
            "ProcessDefinition",
        ]))

    def test_every_step_type_is_used(self) -> None:
        used = {s.type for s in kit.sample_agent_record().steps}
        self.assertEqual(used, set(StepType))

    def test_samples_are_fresh_and_equal(self) -> None:
        self.assertEqual(kit.sample_records(), kit.sample_records())
        self.assertIsInstance(kit.sample_run(), Run)


if __name__ == "__main__":
    unittest.main()
