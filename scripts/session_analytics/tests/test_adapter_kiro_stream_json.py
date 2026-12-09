# The kiro-stream-json source (FR-27, FR-28), derived from ONE recorded
# capture of `kiro-cli 3.8.1` (specs/agentic-records/origin/captures/). The
# fixture is a byte-identical copy of that capture and every expected value
# below was read from its lines. The robustness cases build SYNTHETIC inputs
# (marked as such): their shapes are not from a recorded capture.

from __future__ import annotations

import dataclasses
import errno
import hashlib
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any, Optional
from unittest import mock

from agentic_records import compat
from agentic_records.model import (
    CONTRACT_VERSION, ActorType, AgentRecord, Driver, Kind, Step, StepType, TimeBasis)
from agentic_records.protocols import RecordRef
from agentic_records.testing import assert_source_conforms

from session_analytics import _register
from session_analytics import constants as C
from session_analytics.adapters import kiro_stream_json as kiro
from session_analytics.cli import main
from session_analytics.config import ENV_HARNESS_STAMPS, ProjectOverride
from session_analytics.ingest.pipeline import ingest
from session_analytics.registry import get_source, register_adapter, register_source
from session_analytics.relational.db import Database
from session_analytics.tests.support import FIXTURES, RegistryResetTestCase, packaged_config

FIXTURE_ROOT = FIXTURES / "kiro_stream_json"
FIXTURE = FIXTURE_ROOT / "run-1" / "events.jsonl"
CAPTURE = (
    Path(__file__).resolve().parents[3]
    / "specs" / "agentic-records" / "origin" / "captures" / "kiro-cli-3.8.1-stream-json.jsonl"
)

NATIVE_ID = "sess_20912b52-5abe-4dd2-bfe0-53c17255a87c"
OTHER_ID = "sess_00000000-0000-4000-8000-000000000000"
FIXTURE_LINES = 101
STEP_COUNT = 41
TURN_START = "2026-12-08T02:29:09.378Z"
TURN_END = "2026-12-08T02:29:17.165Z"

# One letter per step of the fixture, in order; the letters name the types.
STEP_LETTERS = {
    "L": StepType.LIFECYCLE, "C": StepType.TOOL_CALL, "R": StepType.TOOL_RESULT,
    "P": StepType.PERMISSION, "M": StepType.MESSAGE, "U": StepType.USAGE,
}
STEP_ORDER = "LLLCRCPLLPRCPLLPRCPLLPRCPLLPRCPLLPRMLULLL"

EXPECTED_CAPABILITIES = {
    "human_turns": None, "prompt": None, "tool_input": True, "tool_output": True,
    "tool_exit_status": True, "tool_duration": None, "thinking": None, "tokens": None,
    "cost": True, "timestamps": True, "turn_identity": None, "delegation": None,
}


def _fixture_lines() -> list[str]:
    return FIXTURE.read_text(encoding="utf-8").splitlines()


def _final_text() -> str:
    """``runFinished.finalText``, read from the fixture's own last line."""
    last = json.loads(_fixture_lines()[-1])
    assert last["type"] == "runFinished"
    return last["data"]["finalText"]


def _load(root: Path) -> list[Any]:
    source = kiro.KiroStreamJsonSource()
    return [item for ref in source.discover(root) for item in source.load(ref)]


class KiroTempCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def write(self, name: str, lines: list[str]) -> Path:
        path = self.tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path


class TestKiroFixtureIsTheCapture(unittest.TestCase):
    def test_the_fixture_is_a_byte_identical_copy_of_the_capture(self) -> None:
        self.assertEqual(
            hashlib.sha256(FIXTURE.read_bytes()).hexdigest(),
            hashlib.sha256(CAPTURE.read_bytes()).hexdigest(),
        )
        self.assertEqual(FIXTURE.read_bytes(), CAPTURE.read_bytes())

    def test_the_capture_has_the_recorded_shape(self) -> None:
        lines = _fixture_lines()
        self.assertEqual(len(lines), FIXTURE_LINES)
        for line in lines:
            self.assertIsInstance(json.loads(line), dict)

    def test_no_absolute_path_of_a_test_machine_in_the_fixture(self) -> None:
        text = FIXTURE.read_text(encoding="utf-8")
        for fragment in ("/Users/", "/home/", "/private/", "/Volumes/"):
            self.assertNotIn(fragment, text)


class TestKiroRecord(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        records = _load(FIXTURE_ROOT)
        assert len(records) == 1
        cls.record = records[0]
        cls.steps = cls.record.steps

    def of_type(self, step_type: StepType) -> list[Any]:
        return [s for s in self.steps if s.type is step_type]

    def test_one_record_with_the_pinned_identity(self) -> None:
        r = self.record
        self.assertEqual(r.source_id, "kiro-stream-json")
        self.assertEqual(r.native_id, NATIVE_ID)
        self.assertEqual(r.engine, "v3")
        self.assertEqual(r.status, "success")
        self.assertEqual(r.stop_reason, "end_turn")
        self.assertIsNone(r.model)
        self.assertEqual(r.project, "/workspace")
        self.assertEqual(r.source_files, (str(FIXTURE),))

    def test_kind_and_driver(self) -> None:
        self.assertIs(self.record.kind, Kind.HEADLESS)
        self.assertEqual(
            self.record.kind_basis,
            "stream-json output implies --no-interactive (kiro-cli 3.8.1, chat --help)",
        )
        self.assertIs(self.record.driver, Driver.UNKNOWN)

    def test_the_steps_in_file_order(self) -> None:
        self.assertEqual(len(self.steps), STEP_COUNT)
        self.assertEqual([s.seq for s in self.steps], list(range(STEP_COUNT)))
        self.assertEqual(
            [s.type for s in self.steps], [STEP_LETTERS[c] for c in STEP_ORDER])

    def test_six_calls_and_six_results_with_the_exit_statuses(self) -> None:
        calls = self.of_type(StepType.TOOL_CALL)
        results = self.of_type(StepType.TOOL_RESULT)
        self.assertEqual(len(calls), 6)
        self.assertEqual(len(results), 6)
        self.assertEqual([c.tool_name_raw for c in calls],
                         ["read", "execute", "execute", "edit", "execute", "execute"])
        self.assertEqual([r.exit_status for r in results], [None, 0, 0, None, 0, 1])
        self.assertEqual([r.is_error for r in results], [None, False, False, None, False, True])
        for result in results:
            if result.exit_status is not None:
                # exit status 0 stays the int 0, is_error False stays False
                self.assertIs(type(result.exit_status), int)
                self.assertIs(type(result.is_error), bool)
            else:
                self.assertIsNone(result.is_error)
        self.assertEqual([r.attributes["status"] for r in results],
                         ["completed"] * 5 + ["failed"])

    def test_results_pair_with_their_calls(self) -> None:
        by_seq = {s.seq: s for s in self.steps}
        for result in self.of_type(StepType.TOOL_RESULT):
            call = by_seq[result.parent_seq]
            self.assertIs(call.type, StepType.TOOL_CALL)
            self.assertEqual(call.call_id, result.call_id)
        self.assertEqual(
            self.of_type(StepType.TOOL_CALL)[1].input,
            {"command": 'grep -n "needle" /workspace/notes.txt',
             "description": "Search notes.txt for the word needle",
             "run_in_background": False},
        )
        self.assertEqual(self.of_type(StepType.TOOL_RESULT)[1].output, "2:beta needle\n")
        self.assertEqual(self.of_type(StepType.TOOL_RESULT)[3].output,
                         "Created the /workspace/out.txt file.")
        self.assertEqual([c.text for c in self.of_type(StepType.TOOL_CALL)][:2],
                         ["Read File", "Search notes.txt for the word needle"])

    def test_ten_permission_steps(self) -> None:
        permissions = self.of_type(StepType.PERMISSION)
        self.assertEqual(len(permissions), 10)
        self.assertEqual([p.actor for p in permissions], [ActorType.AGENT, ActorType.UNKNOWN] * 5)
        self.assertEqual(permissions[0].text, 'grep -n "needle" /workspace/notes.txt')
        self.assertEqual(permissions[1].attributes["outcome"], "selected")
        self.assertEqual(permissions[1].attributes["selected_option"], "accept")

    def test_one_message_equal_to_the_final_text(self) -> None:
        messages = self.of_type(StepType.MESSAGE)
        self.assertEqual(len(messages), 1)
        self.assertEqual(messages[0].text, _final_text())
        self.assertEqual(
            messages[0].text,
            'All six steps completed: `notes.txt` read, "needle" found on line 2, '
            '`*.txt` listed, `out.txt` written, `echo hello` printed "hello", and '
            '`ls no-such-file` returned exit code 1 with the expected error.')
        self.assertIs(messages[0].actor, ActorType.AGENT)

    def test_exactly_two_stamped_steps(self) -> None:
        stamped = [s for s in self.steps if s.ts is not None]
        self.assertEqual([(s.seq, s.ts) for s in stamped], [(2, TURN_START), (38, TURN_END)])
        for step in stamped:
            self.assertIs(step.type, StepType.LIFECYCLE)
            self.assertIs(step.ts_basis, TimeBasis.OBSERVED)
        for step in self.steps:
            if step.ts is None:
                self.assertIs(step.ts_basis, TimeBasis.ORDER_ONLY)
        for step in self.of_type(StepType.TOOL_CALL) + self.of_type(StepType.TOOL_RESULT):
            self.assertIsNone(step.ts)
        self.assertEqual(self.record.started_at, TURN_START)
        self.assertEqual(self.record.ended_at, TURN_END)

    def test_cost_is_in_credits_and_not_converted(self) -> None:
        usage = self.record.usage
        self.assertEqual(usage.cost, 0.1641288135986733)
        self.assertEqual(usage.cost_unit, "credits")
        step = self.of_type(StepType.USAGE)[0]
        self.assertEqual(step.usage.cost, 0.1641288135986733)
        self.assertEqual(step.usage.cost_unit, "credits")
        self.assertIsNone(usage.tokens_input)

    def test_attributes(self) -> None:
        attrs = self.record.attributes
        self.assertEqual(attrs["kiro.mode"], "vibe")
        self.assertEqual(attrs["kiro.model_option"], "auto")
        self.assertEqual(attrs["kiro.sandbox_status"], "disabled")
        self.assertEqual(attrs["kiro.title"], "Execute Sequential Tool Commands")
        self.assertEqual(attrs["kiro.skipped_lines"], 0)
        self.assertEqual(attrs["kiro.unrecognized_events"], 0)
        self.assertEqual(attrs["kiro.unpaired_updates"], 0)
        self.assertEqual(attrs["kiro.unusable_values"], 0)

    def test_a_tool_title_is_step_text_never_an_attribute(self) -> None:
        for call in self.of_type(StepType.TOOL_CALL):
            self.assertNotIn("title", call.attributes)
            self.assertIsInstance(call.text, str)
        for step in self.steps:
            if step.type is not StepType.TOOL_CALL:
                self.assertNotIn("title", step.attributes)

    def test_lifecycle_steps_say_which_event_they_are(self) -> None:
        events = [s.attributes["event"] for s in self.of_type(StepType.LIFECYCLE)]
        self.assertEqual(events[0], "runStarted")
        self.assertEqual(events[-1], "runFinished")
        self.assertEqual(events.count("turn_start"), 1)
        self.assertEqual(events.count("turn_end"), 1)
        self.assertEqual(events.count("turn_completion"), 1)
        self.assertEqual(events.count("focus_update"), 12)
        completion = next(s for s in self.of_type(StepType.LIFECYCLE)
                          if s.attributes["event"] == "turn_completion")
        self.assertEqual(completion.duration_ms, 7787)
        self.assertEqual(
            completion.attributes["used_tools"],
            "read_file,execute_bash,execute_bash,fs_write,execute_bash,execute_bash")

    def test_the_fixture_conforms_to_the_contract(self) -> None:
        summary = assert_source_conforms(kiro.KiroStreamJsonSource(), FIXTURE_ROOT)
        self.assertEqual((summary["refs"], summary["agent_records"], summary["steps"]),
                         (1, 1, STEP_COUNT))


class TestKiroCapabilities(unittest.TestCase):
    def test_exactly_twelve_values(self) -> None:
        source = kiro.KiroStreamJsonSource()
        self.assertEqual(dataclasses.asdict(source.capabilities), EXPECTED_CAPABILITIES)
        self.assertEqual(len(EXPECTED_CAPABILITIES), 12)

    def test_unknown_facts_are_none_never_false(self) -> None:
        caps = kiro.KiroStreamJsonSource.capabilities
        for name in ("human_turns", "prompt", "tool_duration", "thinking", "tokens",
                     "turn_identity", "delegation"):
            self.assertIsNone(getattr(caps, name), name)
        for name in ("tool_input", "tool_output", "tool_exit_status", "cost", "timestamps"):
            self.assertIs(getattr(caps, name), True, name)

    def test_the_record_declares_what_the_source_declares(self) -> None:
        record = _load(FIXTURE_ROOT)[0]
        self.assertEqual(record.capabilities, kiro.KiroStreamJsonSource.capabilities)
        self.assertEqual(kiro.KiroStreamJsonSource.contract_version, "0.1.0")
        self.assertEqual(kiro.KiroStreamJsonSource.source_id, C.SOURCE_KIRO_STREAM_JSON)


class TestKiroRobustness(KiroTempCase):
    """SYNTHETIC inputs: none of these shapes is from a recorded capture;
    they are the capture's lines plus lines a real stream could hold."""

    def _copy(self, extra: list[str], name: str = "run.jsonl", keep: Optional[int] = None) -> Path:
        lines = _fixture_lines()
        return self.write(name, (lines if keep is None else lines[:keep]) + extra)

    def _record(self) -> Any:
        records = _load(self.tmp)
        self.assertEqual(len(records), 1)
        return records[0]

    def test_bad_lines_are_skipped_and_counted_never_raised(self) -> None:
        self._copy(['"a JSON string"', "[1, 2]", '{"type": "sessionUpdate", "data": {',
                    json.dumps({"type": "futureEvent", "data": {}})])
        with self.assertNoLogs(level="WARNING"):
            record = self._record()
        self.assertEqual(record.attributes["kiro.skipped_lines"], 3)
        self.assertEqual(record.attributes["kiro.unrecognized_events"], 1)
        self.assertEqual(len(record.steps), STEP_COUNT)
        self.assertEqual(record.status, "success")

    def test_a_truncated_file_has_no_status_and_no_invented_end(self) -> None:
        # Cut in the middle of the first tool call's result line (line 17).
        lines = _fixture_lines()
        self.write("cut.jsonl", lines[:16] + [lines[16][:40]])
        record = self._record()
        self.assertIsNone(record.status)
        self.assertIsNone(record.stop_reason)
        self.assertIsNone(record.usage)
        self.assertEqual(record.attributes["kiro.skipped_lines"], 1)
        self.assertEqual([s.type for s in record.steps if s.type is StepType.TOOL_CALL],
                         [StepType.TOOL_CALL])
        self.assertEqual([s for s in record.steps if s.type is StepType.TOOL_RESULT], [])
        self.assertEqual(record.ended_at, TURN_START)

    def test_an_update_for_an_unknown_call_id_is_counted_not_paired(self) -> None:
        orphan = {"type": "sessionUpdate", "data": {"sessionId": NATIVE_ID, "update": {
            "sessionUpdate": "tool_call_update", "toolCallId": "no-such-call",
            "status": "completed", "rawOutput": {"output": "x", "exitCode": 0}}}}
        self._copy([json.dumps(orphan), json.dumps(orphan)])
        record = self._record()
        self.assertEqual(record.attributes["kiro.unpaired_updates"], 2)
        self.assertEqual(len([s for s in record.steps if s.type is StepType.TOOL_RESULT]), 6)

    def test_a_second_result_for_one_call_is_not_paired(self) -> None:
        lines = _fixture_lines()
        again = lines[27]  # the first execute call's completed update
        self.assertEqual(json.loads(again)["data"]["update"]["status"], "completed")
        self._copy([again])
        record = self._record()
        self.assertEqual(record.attributes["kiro.unpaired_updates"], 1)
        self.assertEqual(len([s for s in record.steps if s.type is StepType.TOOL_RESULT]), 6)

    def test_two_sessions_in_one_file_are_two_records(self) -> None:
        def event(update: dict[str, Any]) -> str:
            return json.dumps({"type": "sessionUpdate",
                               "data": {"sessionId": OTHER_ID, "update": update}})
        self._copy([
            json.dumps({"type": "runStarted", "data": {"engine": "v4"}}),
            json.dumps({"type": "sandboxStatus", "data": {"sessionId": OTHER_ID, "status": "disabled"}}),
            event({"sessionUpdate": "tool_call", "toolCallId": "b-1", "kind": "execute",
                   "rawInput": {"command": "true"}}),
            event({"sessionUpdate": "tool_call_update", "toolCallId": "b-1", "status": "completed",
                   "rawOutput": {"output": "", "exitCode": 0}}),
        ])
        source = kiro.KiroStreamJsonSource()
        refs = source.discover(self.tmp)
        self.assertEqual([r.native_id for r in refs], [NATIVE_ID, OTHER_ID])
        first, second = (source.load(r)[0] for r in refs)
        self.assertEqual(len(first.steps), STEP_COUNT)
        self.assertEqual([s.attributes["event"] for s in first.steps if s.type is StepType.LIFECYCLE][-2:],
                         ["focus_update", "runFinished"])
        self.assertEqual([s.type for s in second.steps],
                         [StepType.LIFECYCLE, StepType.TOOL_CALL, StepType.TOOL_RESULT])
        self.assertEqual(second.steps[2].exit_status, 0)
        self.assertIs(second.steps[2].is_error, False)
        # Each run's own runStarted is its own: not left at the end of the other.
        self.assertEqual((first.engine, second.engine), ("v3", "v4"))
        self.assertEqual(first.steps[0].attributes["event"], "runStarted")
        self.assertEqual(first.steps[-1].attributes["event"], "runFinished")
        self.assertEqual(second.steps[0].attributes["event"], "runStarted")
        self.assertIsNone(second.status)

    def test_a_result_with_an_odd_exit_code_does_not_invent_one(self) -> None:
        def call(call_id: str) -> str:
            return json.dumps({"type": "sessionUpdate", "data": {"sessionId": NATIVE_ID, "update": {
                "sessionUpdate": "tool_call", "toolCallId": call_id, "kind": "execute"}}})

        def done(call_id: str, status: str, raw: Any) -> str:
            return json.dumps({"type": "sessionUpdate", "data": {"sessionId": NATIVE_ID, "update": {
                "sessionUpdate": "tool_call_update", "toolCallId": call_id,
                "status": status, "rawOutput": raw}}})
        self.write("odd.jsonl", [
            json.dumps({"type": "runStarted", "data": {}}),
            json.dumps({"type": "sandboxStatus", "data": {"sessionId": NATIVE_ID}}),
            call("a"), done("a", "failed", {"message": "boom"}),
            call("b"), done("b", "completed", {"exitCode": "1"}),
            call("c"), done("c", "completed", {"exitCode": True}),
            call("d"), done("d", "completed", "plain text"),
        ])
        results = [s for s in self._record().steps if s.type is StepType.TOOL_RESULT]
        self.assertEqual([r.exit_status for r in results], [None] * 4)
        self.assertEqual([r.is_error for r in results], [True, None, None, None])
        self.assertEqual(results[0].output, "boom")

    def test_numbers_that_are_not_usable_are_none_and_counted(self) -> None:
        """SYNTHETIC: an unbounded or non-finite number is not a value."""
        def line(update: dict[str, Any]) -> str:
            return json.dumps({"type": "sessionUpdate",
                               "data": {"sessionId": NATIVE_ID, "update": update}})
        huge = "1" + "0" * 400
        self.write("big.jsonl", [
            '{"type": "runStarted", "data": {"acpProtocolVersion": ' + huge + '}}',
            json.dumps({"type": "sandboxStatus", "data": {"sessionId": NATIVE_ID}}),
            line({"sessionUpdate": "tool_call", "toolCallId": "a", "kind": "execute"}),
            line({"sessionUpdate": "tool_call_update", "toolCallId": "a", "status": "completed",
                  "rawOutput": {"output": "", "exitCode": 2 ** 70}}),
            line({"sessionUpdate": "tool_call", "toolCallId": "b", "kind": "execute"}),
            line({"sessionUpdate": "tool_call_update", "toolCallId": "b", "status": "failed",
                  "rawOutput": {"exitCode": 1e999}}),
            line({"sessionUpdate": "session_info_update", "_meta": {"kiro": {
                "kind": "turn_completion", "elapsedTime": 2 ** 70}}}),
            '{"type": "metadata", "data": {"meteringUsage": [{"value": ' + huge
            + ', "unitPlural": "credits"}, {"value": NaN, "unitPlural": "credits"}]}}',
            '{"type": "metadata", "data": {"meteringUsage": [{"value": 1.5e308, '
            '"unitPlural": "credits"}, {"value": 1.5e308, "unitPlural": "credits"}]}}',
        ])
        record = self._record()
        results = [s for s in record.steps if s.type is StepType.TOOL_RESULT]
        self.assertEqual([r.exit_status for r in results], [None, None])
        self.assertEqual([r.is_error for r in results], [None, True])
        completion = next(s for s in record.steps if s.attributes.get("event") == "turn_completion")
        self.assertIsNone(completion.duration_ms)
        self.assertEqual(record.steps[0].attributes, {"event": "runStarted"})
        self.assertIsNone(record.usage.cost)
        self.assertIsNone(record.usage.cost_unit)
        self.assertEqual(record.attributes["kiro.unusable_values"], 6)
        for step in record.steps:
            json.dumps(dict(step.attributes), allow_nan=False)

    def test_a_turn_boundary_without_a_timestamp_stays_unstamped(self) -> None:
        boundary = {"type": "sessionUpdate", "data": {"sessionId": NATIVE_ID, "update": {
            "sessionUpdate": "session_info_update", "_meta": {"kiro": {"kind": "turn_start"}}}}}
        self.write("nostamp.jsonl", [
            json.dumps({"type": "runStarted", "data": {}}), json.dumps(boundary)])
        steps = self._record().steps
        self.assertEqual([s.ts for s in steps], [None, None])
        self.assertEqual([s.ts_basis for s in steps], [TimeBasis.ORDER_ONLY] * 2)
        self.assertIsNone(self._record().started_at)
        self.assertIsNone(self._record().ended_at)

    def _surrogate_lines(self) -> list[str]:
        """Raw lines holding the JSON escape of a lone surrogate (written as
        the six characters, which json.loads decodes to the str)."""
        escape = "\\ud800"
        return [
            '{"type": "sessionUpdate", "data": {"sessionId": "%s", "update": {"sessionUpdate": '
            '"tool_call", "toolCallId": "s-1", "kind": "execute", "title": "Run%s", '
            '"rawInput": {"command": "echo%s", "key%s": "v%s"}}}}' % ((NATIVE_ID,) + (escape,) * 4),
            '{"type": "sessionUpdate", "data": {"sessionId": "%s", "update": {"sessionUpdate": '
            '"tool_call_update", "toolCallId": "s-1", "status": "completed", '
            '"rawOutput": {"output": "out%s", "exitCode": 0}}}}' % (NATIVE_ID, escape),
            '{"type": "sessionUpdate", "data": {"sessionId": "%s", "update": {"sessionUpdate": '
            '"agent_message_chunk", "content": {"type": "text", "text": "said%s"}}}}' % (NATIVE_ID, escape),
        ]

    def test_a_lone_surrogate_is_replaced_counted_and_never_raised(self) -> None:
        self._copy(self._surrogate_lines(), keep=2)
        record = self._record()
        text = json.dumps([dataclasses.asdict(step) for step in record.steps], default=str,
                          ensure_ascii=False)
        text.encode("utf-8")
        call = next(st for st in record.steps if st.call_id == "s-1" and st.type is StepType.TOOL_CALL)
        result = next(st for st in record.steps if st.call_id == "s-1" and st.type is StepType.TOOL_RESULT)
        self.assertEqual(call.text, "Run\ufffd")
        self.assertEqual(call.input, {"command": "echo\ufffd", "key\ufffd": "v\ufffd"})
        self.assertEqual(result.output, "out\ufffd")
        self.assertEqual(record.attributes["kiro.replaced_unstorable_text"], 6)

    def test_the_replacement_count_is_the_records_own_not_the_files(self) -> None:
        escape = "\\ud800"
        self._copy([
            '{"type": "runStarted", "data": {}}',
            '{"type": "sessionUpdate", "data": {"sessionId": "%s", "update": {"sessionUpdate": '
            '"agent_message_chunk", "content": {"type": "text", "text": "a%s b%s"}}}}' % (OTHER_ID, escape, escape),
        ])
        source = kiro.KiroStreamJsonSource()
        records = {r.native_id: r for ref in source.discover(self.tmp) for r in source.load(ref)}
        self.assertEqual(records[NATIVE_ID].attributes["kiro.replaced_unstorable_text"], 0)
        self.assertEqual(records[OTHER_ID].attributes["kiro.replaced_unstorable_text"], 2)

    def test_a_lone_surrogate_in_the_session_id_is_replaced_in_the_ref_too(self) -> None:
        escape = "\\ud800"
        self.write("run.jsonl", [
            '{"type": "runStarted", "data": {}}',
            '{"type": "sandboxStatus", "data": {"sessionId": "sess%s", "status": "disabled"}}' % escape,
        ])
        (ref,) = kiro.KiroStreamJsonSource().discover(self.tmp)
        self.assertEqual(ref.native_id, "sess\ufffd")
        ref.native_id.encode("utf-8")
        self.assertEqual(self._record().native_id, "sess\ufffd")

    def test_a_stream_with_no_surrogate_counts_none(self) -> None:
        self._copy([])
        self.assertEqual(self._record().attributes["kiro.replaced_unstorable_text"], 0)

    def _boundary(self, stamp: Any) -> str:
        return json.dumps({"type": "sessionUpdate", "data": {"sessionId": OTHER_ID, "update": {
            "sessionUpdate": "session_info_update",
            "_meta": {"kiro": {"kind": "turn_start", "timestamp": stamp}}}}})

    def test_a_timestamp_that_is_not_a_moment_is_order_only_and_counted(self) -> None:
        stamps = ["not-a-time", "2026-12-08", "2026-12-08T", "", 1765160949, ["2026-12-08T02:29:09Z"]]
        self.write("run.jsonl", [json.dumps({"type": "runStarted", "data": {}})]
                   + [self._boundary(stamp) for stamp in stamps]
                   + [self._boundary("2026-12-08T02:29:09.378Z")])
        record = self._record()
        boundaries = [st for st in record.steps if st.attributes.get("event") == "turn_start"]
        self.assertEqual(len(boundaries), len(stamps) + 1)
        for step in boundaries[:-1]:
            self.assertIsNone(step.ts)
            self.assertIs(step.ts_basis, TimeBasis.ORDER_ONLY)
        self.assertEqual((boundaries[-1].ts, boundaries[-1].ts_basis),
                         ("2026-12-08T02:29:09.378Z", TimeBasis.OBSERVED))
        self.assertEqual(record.attributes["kiro.unusable_timestamps"], len(stamps))

    def test_an_empty_file_and_files_that_are_not_streams_yield_nothing(self) -> None:
        self.write("empty.jsonl", [])
        (self.tmp / "blank.jsonl").write_text("\n\n", encoding="utf-8")
        self.write("other.jsonl", [json.dumps({"type": "sandboxStatus", "data": {"sessionId": "x"}})])
        self.write("notes.txt", [json.dumps({"type": "runStarted", "data": {}})])
        self.write("no-session.jsonl", [json.dumps({"type": "runStarted", "data": {}})])
        self.assertEqual(kiro.KiroStreamJsonSource().discover(self.tmp), [])

    def test_a_missing_root_yields_nothing(self) -> None:
        self.assertEqual(kiro.KiroStreamJsonSource().discover(self.tmp / "absent"), [])

    def test_a_file_that_cannot_be_read_is_skipped(self) -> None:
        good = self._copy([], name="good.jsonl")
        bad = self._copy([], name="bad.jsonl")
        real_open = Path.open

        def deny(path: Path, *args: Any, **kwargs: Any) -> Any:
            if path == bad:
                raise PermissionError(errno.EACCES, "Permission denied", str(path))
            return real_open(path, *args, **kwargs)

        with mock.patch.object(Path, "open", deny):
            refs = kiro.KiroStreamJsonSource().discover(self.tmp)
        self.assertEqual([r.source_files for r in refs], [(good,)])

    def test_a_file_unreadable_at_load_is_counted(self) -> None:
        path = self._copy([])
        source = kiro.KiroStreamJsonSource()
        ref = source.discover(self.tmp)[0]
        path.unlink()
        record = source.load(ref)[0]
        self.assertEqual(record.attributes["kiro.unreadable_files"], 1)
        self.assertEqual(record.steps, ())

    def test_files_of_one_session_load_in_path_order(self) -> None:
        lines = _fixture_lines()
        # The second file starts with the stream's own first line, as a file
        # of a resumed run would, so both are stream files of one session.
        self.write("b.jsonl", [lines[0]] + lines[20:])
        self.write("a.jsonl", lines[:20])
        source = kiro.KiroStreamJsonSource()
        refs = source.discover(self.tmp)
        self.assertEqual(len(refs), 1)
        self.assertEqual([p.name for p in refs[0].source_files], ["a.jsonl", "b.jsonl"])
        record = source.load(refs[0])[0]
        self.assertEqual(len(record.steps), STEP_COUNT + 1)
        self.assertEqual([s.seq for s in record.steps], list(range(STEP_COUNT + 1)))

    def test_since_is_inclusive_and_uses_pinned_mtimes(self) -> None:
        path = self._copy([])
        os.utime(path, (1_700_000_000, 1_700_000_000))  # 2023-11-14T22:13:20Z
        source = kiro.KiroStreamJsonSource()
        self.assertEqual(len(source.discover(self.tmp, since="2023-11-14T22:13:20Z")), 1)
        self.assertEqual(source.discover(self.tmp, since="2023-11-14T22:13:21Z"), [])
        self.assertEqual(source.discover(self.tmp, since="2023-01-01T00:00:00Z")[0].latest_mtime,
                         1_700_000_000.0)


class TestKiroRootConfiguration(KiroTempCase):
    def test_no_configured_root_means_nothing_is_read(self) -> None:
        with packaged_config():
            self.assertEqual(kiro.KiroStreamJsonSource().discover(None), [])

    def test_the_configured_root_is_the_only_place_it_reads(self) -> None:
        env = {"CCT_SA_SOURCE_KIRO_STREAM_JSON": str(FIXTURE_ROOT)}
        with packaged_config(env):
            refs = kiro.KiroStreamJsonSource().discover(None)
        self.assertEqual([r.native_id for r in refs], [NATIVE_ID])


# Canaries of the redaction tests: each sits where user content can sit.
CANARY_TITLE = "TITLECANARY_cmd"
CANARY_INPUT = "INPUTCANARY_cmd"
CANARY_OUTPUT = "OUTPUTCANARY_out"
CANARY_SESSION_PLAIN = "SESSIONPLAINCANARY"
CANARY_SESSION_FENCED = "SESSIONFENCEDCANARY"
CANARY_MESSAGE_PLAIN = "MESSAGEPLAINCANARY"
CANARY_MESSAGE_FENCED = "MESSAGEFENCEDCANARY"
FENCE = "`" * 3
UNDER_CODE_ABSENT = (CANARY_TITLE, CANARY_INPUT, CANARY_OUTPUT,
                     CANARY_SESSION_FENCED, CANARY_MESSAGE_FENCED)
ALL_CANARIES = UNDER_CODE_ABSENT + (CANARY_SESSION_PLAIN, CANARY_MESSAGE_PLAIN)


def _canary_stream() -> list[str]:
    """SYNTHETIC: not a recorded capture. One tool call whose title, input and
    output, one session title and one message carry a canary each."""
    def line(update: dict[str, Any]) -> str:
        return json.dumps({"type": "sessionUpdate",
                           "data": {"sessionId": NATIVE_ID, "update": update}})

    def info(**kiro: Any) -> str:
        return line({"sessionUpdate": "session_info_update", "_meta": {"kiro": kiro}})
    title = f"{CANARY_SESSION_PLAIN} {FENCE}\n{CANARY_SESSION_FENCED}\n{FENCE}"
    message = f"{CANARY_MESSAGE_PLAIN} {FENCE}\n{CANARY_MESSAGE_FENCED}\n{FENCE}"
    return [
        json.dumps({"type": "runStarted", "data": {"engine": "v3"}}),
        json.dumps({"type": "sandboxStatus", "data": {"sessionId": NATIVE_ID, "status": "disabled"}}),
        info(kind="focus_update", title=title, focus={"title": title}),
        info(kind="turn_start", timestamp=TURN_START),
        line({"sessionUpdate": "tool_call", "toolCallId": "c-1", "kind": "execute",
              "title": f"Run {CANARY_TITLE}",
              "rawInput": {"command": CANARY_INPUT, "description": f"Run {CANARY_TITLE}"}}),
        info(kind="pending_interaction", pendingInteraction={
            "toolCallId": "c-1", "interactionType": "tool_approval", "question": CANARY_INPUT}),
        line({"sessionUpdate": "tool_call_update", "toolCallId": "c-1", "status": "completed",
              "content": [{"type": "content", "content": {"type": "text", "text": CANARY_OUTPUT}}],
              "rawOutput": {"output": CANARY_OUTPUT, "exitCode": 0, "message": CANARY_OUTPUT}}),
        line({"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": message},
              "_meta": {"kiro": {"replayId": "r-1"}}}),
        info(kind="turn_end", timestamp=TURN_END, stopReason="end_turn"),
        json.dumps({"type": "runFinished", "data": {
            "sessionId": NATIVE_ID, "status": "success", "stopReason": "end_turn"}}),
    ]


CANARY_RESERVED_JSON = "RESERVEDJSONCANARY"
CANARY_RESERVED_ATTR = "RESERVEDATTRCANARY"


class _ReservedKeySource:
    """SYNTHETIC native source (not the legacy wrapper) whose record sets the
    reserved `compat.metadata_json` attribute and a string attribute."""

    source_id = "reserved-key-test"
    contract_version = CONTRACT_VERSION
    capabilities = kiro.CAPABILITIES

    def discover(self, root: Any, *, since: Any = None) -> list[RecordRef]:
        path = Path(root) / "one.txt"
        return [RecordRef(self.source_id, "one", (path,), path.stat().st_mtime)]

    def load(self, ref: RecordRef) -> list[AgentRecord]:
        return [AgentRecord(
            source_id=self.source_id, native_id=ref.native_id, kind=Kind.HEADLESS,
            kind_basis="test", driver=Driver.UNKNOWN, capabilities=self.capabilities,
            steps=(Step(0, StepType.LIFECYCLE, ActorType.SCRIPT),),
            attributes={compat.ATTR_METADATA_JSON: json.dumps({"leak": CANARY_RESERVED_JSON}),
                        "note": CANARY_RESERVED_ATTR})]


class KiroStoreCase(KiroTempCase):
    """A registered store the canary stream is ingested into, and every cell
    of every table read back as text."""

    def setUp(self) -> None:
        super().setUp()
        self.write("canary/events.jsonl", _canary_stream())
        context = packaged_config({ENV_HARNESS_STAMPS: str(self.tmp / "no-stamps.jsonl")})
        context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        unregister = _register.unregister_all_for_tests
        unregister()
        self.addCleanup(unregister)
        _register.register_all()
        self.dsn = f"sqlite:///{self.tmp / 'sa.db'}"

    def _store_text(self) -> str:
        db = Database.connect(self.dsn)
        try:
            tables = [r[0] for r in db.query(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
            cells = [str(v) for table in tables for row in db.query(f'SELECT * FROM "{table}"')
                     for v in row if v is not None]
        finally:
            db.close()
        self.assertGreater(len(cells), 40)
        return "\n".join(cells)

    def _ingest(self, mode: str) -> str:
        with self.assertNoLogs(level="WARNING"):
            ingest(copilots=[C.SOURCE_KIRO_STREAM_JSON], root=self.tmp / "canary",
                   dsn=self.dsn, redaction_mode=mode)
        return self._store_text()


class TestKiroRedaction(KiroStoreCase):
    """Nothing a source copies from an event is stored readable in a mode
    that redacts it, in any column of any table (rule 7, FR-15)."""

    def test_the_canary_stream_loads_whole(self) -> None:
        record = _load(self.tmp / "canary")[0]
        call = next(st for st in record.steps if st.type is StepType.TOOL_CALL)
        self.assertEqual(call.text, f"Run {CANARY_TITLE}")
        self.assertEqual(call.input["command"], CANARY_INPUT)

    def test_under_code_nothing_that_is_tool_content_or_code_is_stored(self) -> None:
        text = self._ingest(C.REDACT_CODE)
        for canary in UNDER_CODE_ABSENT:
            self.assertNotIn(canary, text, canary)
        self.assertIn(CANARY_MESSAGE_PLAIN, text)  # code keeps prose

    def test_under_metadata_only_no_canary_is_stored(self) -> None:
        text = self._ingest(C.REDACT_METADATA_ONLY)
        for canary in ALL_CANARIES:
            self.assertNotIn(canary, text, canary)

    def test_under_metadata_only_the_fixtures_prompt_is_not_stored(self) -> None:
        with self.assertNoLogs(level="WARNING"):
            ingest(copilots=[C.SOURCE_KIRO_STREAM_JSON], root=FIXTURE_ROOT, dsn=self.dsn,
                   redaction_mode=C.REDACT_METADATA_ONLY)
        text = self._store_text()
        for prompt_text in ("Do exactly these steps", "Execute Sequential Tool Commands",
                            "needle", "echo hello", "no-such-file"):
            self.assertNotIn(prompt_text, text, prompt_text)

    def test_with_redaction_off_the_content_is_kept(self) -> None:
        text = self._ingest(C.REDACT_NONE)
        for canary in ALL_CANARIES:
            self.assertIn(canary, text, canary)

    def test_a_reserved_attribute_key_does_not_switch_metadata_redaction_off(self) -> None:
        (self.tmp / "reserved").mkdir()
        (self.tmp / "reserved" / "one.txt").write_text("x", encoding="utf-8")
        register_source(_ReservedKeySource.source_id, _ReservedKeySource)
        with self.assertNoLogs(level="WARNING"):
            ingest(copilots=[_ReservedKeySource.source_id], root=self.tmp / "reserved",
                   dsn=self.dsn, redaction_mode=C.REDACT_METADATA_ONLY)
        text = self._store_text()
        for canary in (CANARY_RESERVED_JSON, CANARY_RESERVED_ATTR):
            self.assertNotIn(canary, text, canary)
        self.assertIn("[redacted ", text)  # the metadata was written, as a marker

    def test_the_title_in_session_metadata_is_redacted_like_the_record(self) -> None:
        self._ingest(C.REDACT_CODE)
        db = Database.connect(self.dsn)
        try:
            row = db.query_one("SELECT value FROM copilot_session_metadata WHERE key = 'kiro.title'")
        finally:
            db.close()
        self.assertIn("code redacted", row[0])
        self.assertNotIn(CANARY_SESSION_FENCED, row[0])

    def test_evaluations_and_the_event_log_carry_no_canary(self) -> None:
        self._ingest(C.REDACT_CODE)
        evaluations, events = self.tmp / "evaluations.jsonl", self.tmp / "events.json"
        for argv in (["evaluate", "--db", self.dsn, "--out", str(evaluations)],
                     ["eventlog", "--db", self.dsn, "--out", str(events)]):
            with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                self.assertEqual(main(argv), C.EXIT_OK, argv)
        for path in (evaluations, events):
            text = path.read_text(encoding="utf-8")
            self.assertGreater(len(text), 10)
            for canary in UNDER_CODE_ABSENT:
                self.assertNotIn(canary, text, f"{canary} in {path.name}")


def _info(session_id: str, **kiro_fields: Any) -> str:
    return json.dumps({"type": "sessionUpdate", "data": {"sessionId": session_id, "update": {
        "sessionUpdate": "session_info_update", "_meta": {"kiro": kiro_fields}}}})


class TestKiroProject(KiroTempCase):
    """Which field of the stream names the workspace (the record's project).
    SYNTHETIC streams except the capture's own record."""

    def _project_of(self, lines: list[str]) -> Any:
        self.write("run.jsonl", lines)
        return _load(self.tmp)[0]

    def test_the_capture_names_its_workspace_and_says_which_field(self) -> None:
        record = _load(FIXTURE_ROOT)[0]
        self.assertEqual(record.project, "/workspace")
        self.assertEqual(record.attributes["kiro.project_from"],
                         "pendingInteraction._meta.kiro.consent.workspaceRoot")

    def test_the_copy_of_the_consent_on_the_update_itself_names_it_too(self) -> None:
        record = self._project_of([
            json.dumps({"type": "runStarted", "data": {}}),
            _info(NATIVE_ID, kind="pending_interaction", toolCallId="c-1",
                  pendingInteraction={"toolCallId": "c-1"},
                  _meta={"kiro": {"consent": {"workspaceRoot": "/outer-only"}}}),
        ])
        self.assertEqual(record.project, "/outer-only")
        self.assertEqual(record.attributes["kiro.project_from"], "_meta.kiro.consent.workspaceRoot")

    def test_a_file_path_is_never_taken_for_the_workspace(self) -> None:
        record = self._project_of([
            json.dumps({"type": "runStarted", "data": {}}),
            json.dumps({"type": "sessionUpdate", "data": {"sessionId": NATIVE_ID, "update": {
                "sessionUpdate": "tool_call", "toolCallId": "c-1", "kind": "read",
                "locations": [{"path": "/somewhere/else/notes.txt"}],
                "rawInput": {"path": "/somewhere/else/notes.txt", "cwd": "/somewhere/else"}}}}),
        ])
        self.assertIsNone(record.project)
        self.assertNotIn("kiro.project_from", record.attributes)


CANARY_LEGACY_TEXT = "LEGACYNOPROJECTCANARY"


class _NoProjectLegacy:
    """SYNTHETIC legacy session adapter whose one session has no project."""

    copilot_id = "legacy-no-project"
    capabilities = kiro.CAPABILITIES

    def discover(self, root: Any) -> list[compat.SessionRef]:
        path = Path(root) / "one.txt"
        return [compat.SessionRef(self.copilot_id, "one", (path,), path.stat().st_mtime)]

    def load(self, ref: compat.SessionRef) -> compat.RawSession:
        turn = compat.RawTurn(sequence_num=0, role="user", text=CANARY_LEGACY_TEXT,
                              content_length=len(CANARY_LEGACY_TEXT))
        return compat.RawSession(self.copilot_id, "one", (turn,), tuple(ref.source_files))


class TestKiroUnplacedProject(KiroStoreCase):
    """A Kiro session with no permission prompt names no workspace, so no
    project's opt-out or redaction can be applied to it by name: it is held
    to the strictest of them (FAIL CLOSED). SYNTHETIC canary stream (it has
    no workspaceRoot); the existing store checks read every table."""

    OTHER_PROJECT = "some-other-project"

    def _run(self, **options: Any) -> Any:
        return ingest(copilots=[C.SOURCE_KIRO_STREAM_JSON], root=self.tmp / "canary",
                      dsn=self.dsn, **options)

    def _count(self, table: str) -> int:
        db = Database.connect(self.dsn)
        try:
            return int(db.query_one(f"SELECT COUNT(*) FROM {table}")[0])
        finally:
            db.close()

    def test_the_record_has_no_project(self) -> None:
        self.assertIsNone(_load(self.tmp / "canary")[0].project)

    def test_with_a_project_ingest_off_nothing_is_stored_and_it_is_counted(self) -> None:
        with self.assertLogs("session_analytics.ingest.pipeline", level="WARNING") as logs:
            stats = self._run(redaction_mode=C.REDACT_NONE, projects={
                self.OTHER_PROJECT: ProjectOverride(ingest=C.INGEST_OFF)})
        self.assertEqual(stats.sessions_unplaced_withheld, 1)
        self.assertEqual(stats.as_dict()["sessions_unplaced_withheld"], 1)
        self.assertEqual(stats.as_dict()["per_unplaced_source"], {C.SOURCE_KIRO_STREAM_JSON: 1})
        self.assertEqual((stats.sessions_ingested, stats.sessions_opted_out), (0, 0))
        for table in ("copilot_session", "agent_record", "agent_step", "copilot_turn",
                      "copilot_tool_call", "copilot_session_metadata", "ingest_state"):
            self.assertEqual(self._count(table), 0, table)
        lines = [line for line in logs.output if C.SOURCE_KIRO_STREAM_JSON in line]
        self.assertEqual(len(lines), 1)
        self.assertIn("1 record(s)", lines[0])
        for canary in ALL_CANARIES:
            self.assertNotIn(canary, "\n".join(logs.output))
            self.assertNotIn(canary, self._store_text_unchecked())

    def test_with_a_stricter_project_override_it_is_stored_under_the_stricter_mode(self) -> None:
        stats = self._run(redaction_mode=C.REDACT_NONE, projects={
            self.OTHER_PROJECT: ProjectOverride(redaction_mode=C.REDACT_METADATA_ONLY)})
        self.assertEqual((stats.sessions_ingested, stats.sessions_unplaced_withheld), (1, 0))
        text = self._store_text()
        for canary in ALL_CANARIES:
            self.assertNotIn(canary, text, canary)

    def test_with_no_overrides_it_is_stored_under_the_global_mode_as_before(self) -> None:
        stats = self._run(redaction_mode=C.REDACT_NONE)
        self.assertEqual((stats.sessions_ingested, stats.sessions_unplaced_withheld), (1, 0))
        text = self._store_text()
        for canary in ALL_CANARIES:
            self.assertIn(canary, text, canary)

    def test_an_override_with_no_mode_of_its_own_changes_nothing(self) -> None:
        stats = self._run(redaction_mode=C.REDACT_NONE, projects={
            self.OTHER_PROJECT: ProjectOverride(ingest=C.INGEST_ON)})
        self.assertEqual(stats.sessions_ingested, 1)
        self.assertIn(CANARY_INPUT, self._store_text())

    def test_an_explicit_cli_mode_wins_as_it_does_for_a_known_project(self) -> None:
        self._run(redaction_mode=C.REDACT_METADATA_ONLY, cli_redaction_override=C.REDACT_NONE,
                  projects={self.OTHER_PROJECT: ProjectOverride(redaction_mode=C.REDACT_METADATA_ONLY)})
        self.assertIn(CANARY_INPUT, self._store_text())

    def test_a_legacy_adapter_session_with_no_project_keeps_the_global_mode(self) -> None:
        register_adapter(_NoProjectLegacy.copilot_id, _NoProjectLegacy)
        (self.tmp / "legacy").mkdir()
        (self.tmp / "legacy" / "one.txt").write_text("x", encoding="utf-8")
        stats = ingest(copilots=[_NoProjectLegacy.copilot_id], root=self.tmp / "legacy",
                       dsn=self.dsn, redaction_mode=C.REDACT_NONE, projects={
                           self.OTHER_PROJECT: ProjectOverride(ingest=C.INGEST_OFF)})
        self.assertEqual((stats.sessions_ingested, stats.sessions_unplaced_withheld), (1, 0))
        self.assertIn(CANARY_LEGACY_TEXT, self._store_text_unchecked())

    def _store_text_unchecked(self) -> str:
        db = Database.connect(self.dsn)
        try:
            tables = [r[0] for r in db.query(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
            return "\n".join(str(v) for table in tables for row in db.query(f'SELECT * FROM "{table}"')
                             for v in row if v is not None)
        finally:
            db.close()


class TestKiroUnplacedSessionIsHeldOnTheWayOut(KiroStoreCase):
    """A project-less native session stored BEFORE a project was configured
    is held to the same strictest-project rule when it is read out (evaluate,
    eventlog). The canary stream has no workspace root. SYNTHETIC."""

    def setUp(self) -> None:
        super().setUp()
        ingest(copilots=[C.SOURCE_KIRO_STREAM_JSON], root=self.tmp / "canary", dsn=self.dsn,
               redaction_mode=C.REDACT_NONE)

    def _eventlog(self, config: Any) -> str:
        out = self.tmp / "events.json"
        with config, redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            code = main(["eventlog", "--db", self.dsn, "--out", str(out)])
        self.assertEqual(code, C.EXIT_OK)
        return out.read_text(encoding="utf-8")

    def _evaluations(self, config: Any) -> dict[str, str]:
        from session_analytics.config import load_config
        from session_analytics.evaluate import evaluate_store
        with config:
            results = evaluate_store(self.dsn, cfg=load_config())
        return {e.evaluator_id: e.status for e in results if e.target.source_id == C.SOURCE_KIRO_STREAM_JSON}

    def test_before_any_project_is_off_the_session_is_exported(self) -> None:
        from session_analytics.tests import canary as K
        elsewhere = K.config_for(self.tmp / "elsewhere", project_mode=C.REDACT_NONE, global_mode=C.REDACT_NONE)
        self.assertIn(NATIVE_ID, self._eventlog(K.user_config(elsewhere)))
        self.assertEqual(self._evaluations(K.user_config(elsewhere))["headless.trajectory"], "completed")

    def test_after_a_project_is_switched_off_nothing_of_it_leaves(self) -> None:
        from session_analytics.tests import canary as K
        off = K.config_for(self.tmp / "elsewhere", ingest_off=True)
        self.assertNotIn(NATIVE_ID, self._eventlog(K.user_config(off)))
        self.assertEqual(self._evaluations(K.user_config(off)), {})

    def test_under_a_tightened_override_it_leaves_as_the_strictest_mode_allows(self) -> None:
        from session_analytics.tests import canary as K
        tight = K.config_for(self.tmp / "elsewhere", project_mode=C.REDACT_METADATA_ONLY, global_mode=C.REDACT_NONE)
        self.assertEqual(self._evaluations(K.user_config(tight))["headless.trajectory"], "not_measurable")

    def test_a_library_caller_who_never_registered_gets_the_same_answers(self) -> None:
        from session_analytics.config import load_config
        from session_analytics.eventlog import export_eventlog
        from session_analytics.ingest.redaction import OutboundPolicy
        from session_analytics.tests import canary as K
        from session_analytics.tests.support import CLAUDE_CODE_ROOT
        ingest(copilots=[C.COPILOT_CLAUDE_CODE], root=CLAUDE_CODE_ROOT, dsn=self.dsn,
               redaction_mode=C.REDACT_NONE)
        db = Database.connect(self.dsn)
        try:
            db.execute("UPDATE copilot_session SET project_path = NULL")
            db.commit()
        finally:
            db.close()
        off = K.config_for(self.tmp / "elsewhere", ingest_off=True)
        out = self.tmp / "library-events.json"
        _register.unregister_all_for_tests()          # a fresh process: register_all() never ran
        with K.user_config(off):
            export_eventlog(self.dsn, out, cfg=load_config())
            db = Database.connect(self.dsn)
            try:
                policy = OutboundPolicy.load(db, load_config())
                rows = {c: int(i) for i, c in db.query("SELECT id, copilot FROM copilot_session")}
            finally:
                db.close()
        text = out.read_text(encoding="utf-8")
        self.assertIn("sess-tiny-001", text)             # the legacy project-less session is served
        self.assertNotIn(NATIVE_ID, text)                # the native one is withheld
        self.assertTrue(policy.keeps(rows[C.COPILOT_CLAUDE_CODE]))
        self.assertFalse(policy.keeps(rows[C.SOURCE_KIRO_STREAM_JSON]))

    def test_a_legacy_session_with_no_project_is_unaffected(self) -> None:
        from session_analytics.tests import canary as K
        from session_analytics.ingest.redaction import OutboundPolicy
        register_adapter(_NoProjectLegacy.copilot_id, _NoProjectLegacy)
        (self.tmp / "legacy").mkdir()
        (self.tmp / "legacy" / "one.txt").write_text("x", encoding="utf-8")
        ingest(copilots=[_NoProjectLegacy.copilot_id], root=self.tmp / "legacy", dsn=self.dsn,
               redaction_mode=C.REDACT_NONE)
        off = K.config_for(self.tmp / "elsewhere", ingest_off=True)
        db = Database.connect(self.dsn)
        try:
            from session_analytics.config import load_config
            with K.user_config(off):
                policy = OutboundPolicy.load(db, load_config())
            legacy = int(db.query_one("SELECT id FROM copilot_session WHERE copilot = ?",
                                      (_NoProjectLegacy.copilot_id,))[0])
            kiro_row = int(db.query_one("SELECT id FROM copilot_session WHERE copilot = ?",
                                        (C.SOURCE_KIRO_STREAM_JSON,))[0])
        finally:
            db.close()
        self.assertTrue(policy.keeps(legacy))
        self.assertFalse(policy.keeps(kiro_row))


class TestKiroIngest(RegistryResetTestCase):
    def setUp(self) -> None:
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dsn = f"sqlite:///{Path(tmp.name) / 'sa.db'}"
        context = packaged_config({ENV_HARNESS_STAMPS: str(Path(tmp.name) / "no-stamps.jsonl")})
        context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        _register.register_all()

    def _ingest(self, **kwargs: Any) -> None:
        with self.assertNoLogs(level="WARNING"):
            ingest(copilots=[C.SOURCE_KIRO_STREAM_JSON], root=FIXTURE_ROOT, dsn=self.dsn, **kwargs)

    def _rows(self, sql: str) -> list[tuple]:
        db = Database.connect(self.dsn)
        try:
            return [tuple(r) for r in db.query(sql)]
        finally:
            db.close()

    def _one(self, sql: str) -> Any:
        return self._rows(sql)[0][0]

    def test_the_source_is_registered_as_a_native_source(self) -> None:
        self.assertIsInstance(get_source(C.SOURCE_KIRO_STREAM_JSON), kiro.KiroStreamJsonSource)

    def test_ingesting_the_fixture_writes_the_pinned_rows(self) -> None:
        self._ingest()
        self.assertEqual(self._rows("SELECT copilot, session_id, turn_count, tool_call_count, "
                                    "error_count FROM copilot_session"),
                         [("kiro-stream-json", NATIVE_ID, 2, 6, 1)])
        self.assertEqual(self._one("SELECT COUNT(*) FROM copilot_turn"), 2)
        self.assertEqual(self._one("SELECT COUNT(*) FROM copilot_tool_call"), 6)
        self.assertEqual(self._one("SELECT COUNT(*) FROM copilot_tool_result"), 6)
        self.assertEqual(
            self._one("SELECT COUNT(*) FROM copilot_tool_result WHERE is_error IS NULL"), 2)
        self.assertEqual(
            self._one("SELECT COUNT(*) FROM copilot_tool_result WHERE is_error IS NOT NULL "
                      "AND NOT is_error"), 3)
        self.assertEqual(self._one("SELECT COUNT(*) FROM agent_step"), STEP_COUNT)
        self.assertEqual(self._one("SELECT COUNT(*) FROM thread_member"), 0)

    def test_the_two_turns_follow_the_studio_rule(self) -> None:
        self._ingest()
        self.assertEqual(
            self._rows("SELECT sequence_num, role, content_length, has_tool_use "
                       "FROM copilot_turn ORDER BY sequence_num")[0][:3],
            (0, "assistant", 0))
        self.assertEqual(
            self._rows("SELECT role FROM copilot_turn ORDER BY sequence_num"),
            [("assistant",), ("assistant",)])

    def test_the_agent_record_row_keeps_the_source_words(self) -> None:
        self._ingest()
        kind, basis, driver, engine, status, stop = self._rows(
            "SELECT kind, kind_basis, driver, engine, status, stop_reason FROM agent_record")[0]
        self.assertEqual((kind, driver, engine, status, stop),
                         ("headless", "unknown", "v3", "success", "end_turn"))
        self.assertEqual(basis, kiro.KIND_BASIS)

    def test_exit_statuses_are_stored_in_order_with_null_where_unreported(self) -> None:
        self._ingest()
        self.assertEqual(
            self._rows("SELECT exit_status, is_error FROM agent_step "
                       "WHERE step_type = 'tool_result' ORDER BY seq"),
            [(None, None), (0, 0), (0, 0), (None, None), (0, 0), (1, 1)])

    def test_under_code_redaction_tool_input_and_output_are_redacted_before_the_write(self) -> None:
        self._ingest()
        stored = json.loads(self._one("SELECT capabilities_json FROM agent_record"))
        self.assertIs(stored["tool_input"], False)
        self.assertIs(stored["tool_output"], False)
        self.assertIs(stored["tool_exit_status"], True)
        self.assertIsNone(stored["prompt"])
        rows = self._rows("SELECT input, output FROM agent_step WHERE step_type IN "
                          "('tool_call', 'tool_result')")
        text = " ".join(str(v) for row in rows for v in row if v is not None)
        for secret in ("needle", "out.txt", "no-such-file", "echo hello"):
            self.assertNotIn(secret, text)
        previews = " ".join(r[0] for r in self._rows(
            "SELECT input_preview FROM copilot_tool_call"))
        self.assertNotIn("needle", previews)

    def test_with_redaction_off_the_capabilities_keep_tool_content(self) -> None:
        self._ingest(redaction_mode=C.REDACT_NONE)
        stored = json.loads(self._one("SELECT capabilities_json FROM agent_record"))
        self.assertIs(stored["tool_input"], True)
        self.assertIs(stored["tool_output"], True)
        outputs = [r[0] for r in self._rows(
            "SELECT output FROM agent_step WHERE step_type = 'tool_result' ORDER BY seq")]
        self.assertEqual(outputs[1], "2:beta needle\n")

    def test_a_second_ingest_is_idempotent(self) -> None:
        self._ingest()
        self._ingest(full=True)
        self.assertEqual(self._one("SELECT COUNT(*) FROM copilot_session"), 1)
        self.assertEqual(self._one("SELECT COUNT(*) FROM agent_step"), STEP_COUNT)

    def test_ingest_with_no_root_reads_nothing_from_the_default_source(self) -> None:
        with self.assertNoLogs(level="WARNING"):
            stats = ingest(copilots=[C.SOURCE_KIRO_STREAM_JSON], dsn=self.dsn)
        self.assertEqual(stats.sessions_ingested, 0)


if __name__ == "__main__":
    unittest.main()
