# Tests for agentic_records.compat: the legacy session types moved from
# Session Analytics, the harness mapping, and the lossless RawSession <->
# AgentRecord round trip (FR-7).

from __future__ import annotations

import dataclasses
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from agentic_records import compat
from agentic_records.compat import (
    CCT_HARNESS_ID,
    LegacyAdapterSource,
    RawHarnessStamp,
    RawSession,
    RawToolCall,
    RawTurn,
    SessionRef,
    SourceSessionAdapter,
    from_raw_session,
    group_turns,
    to_raw_session,
    to_record_ref,
    to_session_ref,
)
from agentic_records.model import (
    ActorType,
    AgentRecord,
    Capabilities,
    Driver,
    HarnessStamp,
    Kind,
    Run,
    Step,
    StepType,
    TimeBasis,
    Usage,
)
from agentic_records.protocols import RecordRef, RecordSource
from agentic_records.testing import sample_capabilities

PKG_ROOT = Path(__file__).resolve().parents[1]
FACTORY_DICT = "<factory dict>"
REQUIRED = "<required>"

# The 042aab1 definitions in scripts/session_analytics/contracts.py,
# transcribed (a shallow CI checkout has no history to read them from).
LEGACY_FIELDS = {
    SessionRef: [
        ("copilot", REQUIRED), ("native_session_id", REQUIRED),
        ("source_files", REQUIRED), ("latest_mtime", REQUIRED),
        ("metadata", FACTORY_DICT),
    ],
    RawToolCall: [
        ("tool_use_id", REQUIRED), ("name_raw", REQUIRED), ("input_obj", REQUIRED),
        ("sequence_num", REQUIRED), ("result_is_error", None), ("result_text", None),
        ("result_timestamp", None),
    ],
    RawTurn: [
        ("sequence_num", REQUIRED), ("role", REQUIRED), ("text", REQUIRED),
        ("content_length", REQUIRED), ("uuid", None), ("parent_uuid", None),
        ("is_sidechain", False), ("tool_calls", ()), ("tokens_input", None),
        ("tokens_output", None), ("cache_read_tokens", None), ("cache_write_tokens", None),
        ("model", None), ("timestamp", None), ("slash_command", None),
    ],
    RawHarnessStamp: [
        ("cli_version", None), ("cct_version", None), ("cct_sha", None),
        ("instructions_digest", None), ("providers_digest", None), ("mixed", False),
    ],
    RawSession: [
        ("copilot", REQUIRED), ("native_session_id", REQUIRED), ("turns", REQUIRED),
        ("source_files", REQUIRED), ("project_path", None), ("model", None),
        ("agent_profile", None), ("phase", None), ("started_at", None),
        ("ended_at", None), ("metadata", FACTORY_DICT), ("harness", None),
    ],
}

LEGACY_ANNOTATIONS = {
    SessionRef: [
        "str", "str", "tuple[Path, ...]", "float", "Mapping[str, Any]",
    ],
    RawToolCall: [
        "Optional[str]", "str", "Mapping[str, Any]", "int", "Optional[bool]",
        "Optional[str]", "Optional[str]",
    ],
    RawTurn: [
        "int", "str", "str", "int", "Optional[str]", "Optional[str]", "bool",
        "tuple[RawToolCall, ...]", "Optional[int]", "Optional[int]", "Optional[int]",
        "Optional[int]", "Optional[str]", "Optional[str]", "Optional[str]",
    ],
    RawHarnessStamp: [
        "Optional[str]", "Optional[str]", "Optional[str]", "Optional[str]",
        "Optional[str]", "bool",
    ],
    RawSession: [
        "str", "str", "tuple[RawTurn, ...]", "tuple[Path, ...]", "Optional[str]",
        "Optional[str]", "Optional[str]", "Optional[str]", "Optional[str]",
        "Optional[str]", "Mapping[str, Any]", "Optional[RawHarnessStamp]",
    ],
}


def _default(f: dataclasses.Field):
    if f.default_factory is not dataclasses.MISSING:
        return FACTORY_DICT if f.default_factory is dict else f.default_factory
    if f.default is dataclasses.MISSING:
        return REQUIRED
    return f.default


def _caps(**overrides) -> Capabilities:
    values = {f.name: None for f in dataclasses.fields(Capabilities)}
    values.update(overrides)
    return Capabilities(**values)


def _synthetic_session() -> RawSession:
    """User/assistant turns, calls with and without results, zero tokens,
    a sidechain, metadata holding a list and a dict, and a harness stamp."""
    return RawSession(
        copilot="synthetic",
        native_session_id="sess-1",
        turns=(
            RawTurn(sequence_num=0, role="user", text="/compact please", content_length=15,
                    uuid="u0", timestamp="2026-12-07T10:00:00Z", slash_command="/compact"),
            RawTurn(
                sequence_num=1, role="assistant", text="Running.", content_length=8,
                uuid="u1", parent_uuid="u0", model="model-a",
                tokens_input=0, tokens_output=7, cache_read_tokens=0, cache_write_tokens=None,
                timestamp="2026-12-07T10:00:01Z",
                tool_calls=(
                    RawToolCall(tool_use_id="t1", name_raw="Bash", input_obj={"command": "ls", "n": [1, 2]},
                                sequence_num=0, result_is_error=False, result_text="a.txt",
                                result_timestamp="2026-12-07T10:00:02Z"),
                    RawToolCall(tool_use_id="t2", name_raw="Read", input_obj={},
                                sequence_num=1, result_is_error=True, result_text=""),
                    RawToolCall(tool_use_id=None, name_raw="", input_obj={"x": None},
                                sequence_num=2),
                ),
            ),
            RawTurn(sequence_num=2, role="assistant", text="", content_length=0,
                    is_sidechain=True, tokens_input=0, tokens_output=0),
            RawTurn(sequence_num=3, role="system", text="note", content_length=4),
        ),
        source_files=(Path("/tmp/a.jsonl"), Path("/tmp/b.jsonl")),
        project_path="/work/proj",
        model="model-a",
        agent_profile="builder",
        phase="build",
        started_at="2026-12-07T10:00:00Z",
        ended_at="2026-12-07T10:00:02Z",
        metadata={"git_branch": "main", "ids": ["c1", "c2"], "nested": {"k": 1, "v": None},
                  "cost_usd": 0.0, "flag": False},
        harness=RawHarnessStamp(cli_version="2.1.0", cct_version="1.1.0", cct_sha="abc",
                                instructions_digest="d1", providers_digest="p1", mixed=True),
    )


class TestLegacyTypes(unittest.TestCase):
    def test_field_names_order_and_defaults_match_042aab1(self) -> None:
        for cls, expected in LEGACY_FIELDS.items():
            with self.subTest(cls=cls.__name__):
                actual = [(f.name, _default(f)) for f in dataclasses.fields(cls)]
                self.assertEqual(actual, expected)
                self.assertEqual([f.type for f in dataclasses.fields(cls)], LEGACY_ANNOTATIONS[cls])

    def test_frozen_and_documented(self) -> None:
        for cls in LEGACY_FIELDS:
            with self.subTest(cls=cls.__name__):
                self.assertTrue(cls.__dataclass_params__.frozen)
                self.assertTrue((cls.__doc__ or "").strip())

    def test_harness_stamp_is_renamed(self) -> None:
        self.assertEqual(RawHarnessStamp.__name__, "RawHarnessStamp")
        self.assertIsNot(RawHarnessStamp, HarnessStamp)

    def test_imports_without_session_analytics(self) -> None:
        code = (
            "import sys; sys.path.insert(0, sys.argv[1]);"
            "import agentic_records.compat, agentic_records.testing;"
            "assert agentic_records.__file__.startswith(sys.argv[1]), agentic_records.__file__;"
            "bad = sorted(m for m in sys.modules if m.split('.')[0] == 'session_analytics');"
            "print(bad); sys.exit(1 if bad else 0)"
        )
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        with tempfile.TemporaryDirectory() as td:
            proc = subprocess.run([sys.executable, "-I", "-B", "-c", code, str(PKG_ROOT)],
                                  cwd=td, env=env, capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


class TestHarnessMapping(unittest.TestCase):
    LEGACY = RawHarnessStamp(cli_version="2.1.0", cct_version="1.1.0", cct_sha="abc",
                             instructions_digest="d1", providers_digest="p1", mixed=True)

    def test_legacy_to_contract(self) -> None:
        self.assertEqual(
            compat.to_contract_harness(self.LEGACY),
            HarnessStamp(harness_id=CCT_HARNESS_ID, version="1.1.0", sha="abc",
                         instructions_digest="d1", config_digest="p1", cli_version="2.1.0", mixed=True),
        )
        self.assertEqual(CCT_HARNESS_ID, "cct")

    def test_contract_to_legacy_and_back(self) -> None:
        self.assertEqual(compat.to_legacy_harness(compat.to_contract_harness(self.LEGACY)), self.LEGACY)
        self.assertIsNone(compat.to_contract_harness(None))
        self.assertIsNone(compat.to_legacy_harness(None))

    def test_other_harness_never_fills_cct_fields(self) -> None:
        for harness_id in ("kiro", None):
            with self.subTest(harness_id=harness_id):
                stamp = HarnessStamp(harness_id=harness_id, version="9", sha="fff",
                                     instructions_digest="d2", config_digest="c2",
                                     cli="kiro-cli", cli_version="3.8.1", mixed=True)
                self.assertEqual(
                    compat.to_legacy_harness(stamp),
                    RawHarnessStamp(cli_version="3.8.1", cct_version=None, cct_sha=None,
                                    instructions_digest="d2", providers_digest=None, mixed=True),
                )

    def test_session_harness_rides_the_record(self) -> None:
        record = from_raw_session(_synthetic_session(), capabilities=_caps())
        self.assertEqual(record.harness.harness_id, CCT_HARNESS_ID)
        self.assertEqual(record.harness.config_digest, "p1")


class TestRoundTripSynthetic(unittest.TestCase):
    def test_lossless(self) -> None:
        raw = _synthetic_session()
        self.assertEqual(to_raw_session(from_raw_session(raw, capabilities=_caps())), raw)

    def test_first_result_wins_on_either_link(self) -> None:
        by_parent = (
            Step(0, StepType.MESSAGE, ActorType.AGENT, text="m"),
            Step(1, StepType.TOOL_CALL, ActorType.AGENT, tool_name_raw="t", call_id="a"),
            Step(2, StepType.TOOL_RESULT, ActorType.AGENT, parent_seq=1, output="first", is_error=False),
            Step(3, StepType.TOOL_RESULT, ActorType.AGENT, parent_seq=1, output="second", is_error=True),
        )
        by_call_id = tuple(dataclasses.replace(s, parent_seq=None, call_id="a")
                           if s.type is StepType.TOOL_RESULT else s for s in by_parent)
        for name, steps in (("parent_seq", by_parent), ("call_id", by_call_id)):
            record = AgentRecord(source_id="native", native_id="n", kind=Kind.HEADLESS, kind_basis="b",
                                 driver=Driver.UNKNOWN, capabilities=_caps(), steps=steps)
            with self.subTest(link=name):
                (call,) = to_raw_session(record).turns[0].tool_calls
                self.assertEqual((call.result_text, call.result_is_error), ("first", False))

    def test_results_pair_with_the_earliest_unfilled_call(self) -> None:
        steps = (
            Step(0, StepType.MESSAGE, ActorType.AGENT, text="m"),
            Step(1, StepType.TOOL_CALL, ActorType.AGENT, tool_name_raw="t", call_id="a"),
            Step(2, StepType.TOOL_CALL, ActorType.AGENT, tool_name_raw="t", call_id="a"),
            Step(3, StepType.TOOL_RESULT, ActorType.AGENT, call_id="a", output="r-for-1"),
            Step(4, StepType.TOOL_RESULT, ActorType.AGENT, call_id="a", output="r-for-2"),
        )
        record = AgentRecord(source_id="native", native_id="n", kind=Kind.HEADLESS, kind_basis="b",
                             driver=Driver.UNKNOWN, capabilities=_caps(), steps=steps)
        calls = to_raw_session(record).turns[0].tool_calls
        self.assertEqual([c.result_text for c in calls], ["r-for-1", "r-for-2"])

    def test_empty_session_and_unstamped(self) -> None:
        raw = RawSession(copilot="c", native_session_id="n", turns=(), source_files=())
        self.assertEqual(to_raw_session(from_raw_session(raw, capabilities=_caps())), raw)

    def test_record_shape(self) -> None:
        caps = sample_capabilities()
        record = from_raw_session(_synthetic_session(), capabilities=caps, kind=Kind.HEADLESS,
                                  driver=Driver.AUTOMATION, kind_basis="basis")
        self.assertEqual((record.source_id, record.native_id), ("synthetic", "sess-1"))
        self.assertEqual((record.kind, record.driver, record.kind_basis),
                         (Kind.HEADLESS, Driver.AUTOMATION, "basis"))
        self.assertIs(record.capabilities, caps)
        self.assertEqual(record.source_files, ("/tmp/a.jsonl", "/tmp/b.jsonl"))
        self.assertEqual((record.project, record.agent), ("/work/proj", "builder"))
        types = [s.type for s in record.steps]
        self.assertEqual(types, [
            StepType.PROMPT, StepType.MESSAGE,
            StepType.TOOL_CALL, StepType.TOOL_RESULT,
            StepType.TOOL_CALL, StepType.TOOL_RESULT,
            StepType.TOOL_CALL,
            StepType.MESSAGE, StepType.MESSAGE,
        ])
        self.assertEqual([s.seq for s in record.steps], list(range(9)))
        prompt, message, call1, result1, _, result2, call3, _, _ = record.steps
        self.assertEqual(prompt.actor, ActorType.UNKNOWN)
        self.assertEqual(message.actor, ActorType.AGENT)
        self.assertEqual(message.usage, Usage(tokens_input=0, tokens_output=7, cache_read_tokens=0))
        self.assertIsNone(record.steps[8].usage)
        self.assertEqual((call1.parent_seq, call1.call_id, call1.tool_name_raw), (1, "t1", "Bash"))
        self.assertEqual((result1.parent_seq, result1.is_error, result1.output), (2, False, "a.txt"))
        self.assertEqual((result1.ts, result1.ts_basis), ("2026-12-07T10:00:02Z", TimeBasis.OBSERVED))
        # No timestamp is invented (rule 3).
        self.assertEqual((call1.ts, call1.ts_basis), (None, TimeBasis.ORDER_ONLY))
        self.assertEqual((result2.ts, result2.ts_basis, result2.output), (None, TimeBasis.ORDER_ONLY, ""))
        self.assertEqual(call3.call_id, None)
        # Every attribute is a scalar; metadata travels whole as JSON.
        for step in record.steps:
            for value in step.attributes.values():
                self.assertIsInstance(value, (bool, int, float, str, type(None)))
        self.assertIsInstance(record.attributes[compat.ATTR_METADATA_JSON], str)

    def test_malformed_compat_record_is_refused(self) -> None:
        record = from_raw_session(_synthetic_session(), capabilities=_caps())
        result = next(s for s in record.steps if s.type is StepType.TOOL_RESULT)
        second = dataclasses.replace(result, seq=len(record.steps))
        turn = record.steps[0]
        bare = {k: v for k, v in turn.attributes.items() if k != compat.ATTR_CONTENT_LENGTH}
        cases = {
            "second result for one call": record.steps + (second,),
            "turn lacks content_length": (dataclasses.replace(turn, attributes=bare),)
            + record.steps[1:],
        }
        for name, steps in cases.items():
            with self.subTest(case=name), self.assertRaises(ValueError):
                to_raw_session(dataclasses.replace(record, steps=steps))

    def test_unserialisable_metadata_is_refused(self) -> None:
        raw = dataclasses.replace(_synthetic_session(), metadata={"p": Path("/x")})
        with self.assertRaises(ValueError):
            from_raw_session(raw, capabilities=_caps())

    def test_native_record_groups_by_the_studio_rule(self) -> None:
        steps = (
            Step(0, StepType.LIFECYCLE, ActorType.SCRIPT),
            Step(1, StepType.TOOL_CALL, ActorType.AGENT, tool_name_raw="read", call_id="a",
                 input={"path": "x"}),
            Step(2, StepType.PERMISSION, ActorType.AGENT, call_id="a", text="ok?"),
            Step(3, StepType.TOOL_RESULT, ActorType.AGENT, call_id="a", output="data"),
            Step(4, StepType.PROMPT, ActorType.HUMAN, text="go", ts="2026-12-07T10:00:00Z",
                 ts_basis=TimeBasis.OBSERVED),
            Step(5, StepType.TOOL_CALL, ActorType.AGENT, tool_name_raw="execute", call_id="b",
                 input={"command": "ls"}),
            Step(6, StepType.TOOL_RESULT, ActorType.AGENT, parent_seq=5, exit_status=1,
                 is_error=True, output="boom"),
            Step(7, StepType.THOUGHT, ActorType.AGENT, text="hmm"),
            Step(8, StepType.MESSAGE, ActorType.AGENT, text="done",
                 usage=Usage(tokens_input=3, tokens_output=0)),
            Step(9, StepType.TOOL_CALL, ActorType.AGENT, tool_name_raw="write", call_id="c"),
            Step(10, StepType.HUMAN_INPUT, ActorType.HUMAN, text="thanks"),
            Step(11, StepType.USAGE, ActorType.SCRIPT, usage=Usage(cost=1.0, cost_unit="credits")),
        )
        record = AgentRecord(
            source_id="native", native_id="n1", kind=Kind.HEADLESS, kind_basis="b",
            driver=Driver.UNKNOWN, capabilities=_caps(), steps=steps, model="m",
            attributes={"kiro.title": "t", "count": 2, "compat.other": "dropped"},
        )
        groups = group_turns(record)
        self.assertEqual([(g.seq, g.role) for g in groups], [
            (None, "assistant"), (4, "user"), (None, "assistant"), (8, "assistant"), (10, "user"),
        ])
        self.assertEqual([[(c.seq, r.seq if r else None) for c, r in g.tools] for g in groups],
                         [[(1, 3)], [], [(5, 6)], [(9, None)], []])

        raw = to_raw_session(record)
        self.assertEqual([(t.sequence_num, t.role, t.text) for t in raw.turns], [
            (0, "assistant", ""), (1, "user", "go"), (2, "assistant", ""),
            (3, "assistant", "done"), (4, "user", "thanks"),
        ])
        self.assertEqual(raw.turns[0].tool_calls, (
            RawToolCall(tool_use_id="a", name_raw="read", input_obj={"path": "x"}, sequence_num=0,
                        result_is_error=None, result_text="data", result_timestamp=None),
        ))
        self.assertEqual(raw.turns[2].tool_calls[0].result_is_error, True)
        self.assertEqual(raw.turns[3].tool_calls[0],
                         RawToolCall(tool_use_id="c", name_raw="write", input_obj={}, sequence_num=0))
        self.assertEqual((raw.turns[3].tokens_input, raw.turns[3].tokens_output), (3, 0))
        self.assertEqual(raw.turns[1].timestamp, "2026-12-07T10:00:00Z")
        self.assertEqual([t.model for t in raw.turns], ["m", None, "m", "m", None])
        self.assertEqual(raw.metadata, {"kiro.title": "t", "count": 2})
        self.assertIsNone(raw.phase)

    def test_native_result_without_output_keeps_its_row(self) -> None:
        """Plan D21: a reported result with no output and no outcome gives
        ``result_text=""`` (so the store writes the row); a call with no
        result step at all stays ``None``."""
        steps = (
            Step(0, StepType.TOOL_CALL, ActorType.AGENT, tool_name_raw="write", call_id="w"),
            Step(1, StepType.TOOL_RESULT, ActorType.AGENT, call_id="w", parent_seq=0),
            Step(2, StepType.TOOL_CALL, ActorType.AGENT, tool_name_raw="read", call_id="r"),
        )
        record = AgentRecord(
            source_id="native", native_id="n2", kind=Kind.HEADLESS, kind_basis="b",
            driver=Driver.UNKNOWN, capabilities=_caps(), steps=steps,
        )
        written, unanswered = to_raw_session(record).turns[0].tool_calls
        self.assertEqual((written.result_text, written.result_is_error), ("", None))
        self.assertEqual((unanswered.result_text, unanswered.result_is_error), (None, None))


class TestSessionCost(unittest.TestCase):
    """A session whose metadata reports a USD total delivers it as the
    record's usage, and the round trip stays lossless."""

    def _raw(self, metadata) -> RawSession:
        return dataclasses.replace(_synthetic_session(), metadata=metadata)

    def test_the_total_becomes_usage_with_its_unit_and_the_round_trip_holds(self) -> None:
        for cost in (0.03, 0.0, 2):
            raw = self._raw({compat.METADATA_COST_USD: cost, "other": [1]})
            record = from_raw_session(raw, capabilities=_caps())
            with self.subTest(cost=cost):
                self.assertEqual(record.usage, Usage(cost=float(cost), cost_unit="usd"))
                self.assertIs(type(record.usage.cost), float)
                self.assertEqual(to_raw_session(record), raw)

    def test_no_total_leaves_usage_unset(self) -> None:
        for metadata in ({}, {compat.METADATA_COST_USD: None}, {compat.METADATA_COST_USD: True},
                         {compat.METADATA_COST_USD: "0.5"}):
            with self.subTest(metadata=metadata):
                self.assertIsNone(from_raw_session(self._raw(metadata), capabilities=_caps()).usage)


class _FakeAdapter:
    copilot_id = "fake"

    def __init__(self, root: Path) -> None:
        self.files = [root / "old.jsonl", root / "new.jsonl"]
        for path in self.files:
            path.write_text("{}\n", encoding="utf-8")
        os.utime(self.files[0], (1_000_000_000, 1_000_000_000))      # 2001-09-09
        os.utime(self.files[1], (1_900_000_000, 1_900_000_000))      # 2030-03-17

    def discover(self, root):
        return [SessionRef(copilot=self.copilot_id, native_session_id=p.stem, source_files=(p,),
                           latest_mtime=p.stat().st_mtime, metadata={"name": p.name})
                for p in self.files]

    def load(self, ref):
        return RawSession(copilot=self.copilot_id, native_session_id=ref.native_session_id,
                          turns=(RawTurn(0, "user", "hi", 2),), source_files=ref.source_files)


class TestTransitionAdapters(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.adapter = _FakeAdapter(self.root)

    def test_legacy_adapter_source(self) -> None:
        caps = _caps(turn_identity=False)
        source = LegacyAdapterSource(self.adapter, capabilities=caps)
        self.assertIsInstance(source, RecordSource)
        self.assertIs(source.adapter, self.adapter)
        self.assertEqual((source.source_id, source.contract_version), ("fake", compat.CONTRACT_VERSION))
        refs = source.discover(self.root)
        self.assertEqual([r.native_id for r in refs], ["old", "new"])
        self.assertTrue(all(isinstance(r, RecordRef) for r in refs))
        self.assertEqual([r.native_id for r in source.discover(self.root, since="2020-01-01T00:00:00Z")],
                         ["new"])
        self.assertEqual([r.native_id for r in source.discover(self.root, since="2030-03-17T00:00:00")],
                         ["new"])
        loaded = source.load(refs[0])
        self.assertEqual(len(loaded), 1)
        self.assertEqual((loaded[0].native_id, loaded[0].capabilities), ("old", caps))

    def test_capabilities_from_the_adapter_or_refused(self) -> None:
        with self.assertRaises(TypeError):
            LegacyAdapterSource(self.adapter)
        self.adapter.capabilities = _caps(prompt=True)
        self.assertEqual(LegacyAdapterSource(self.adapter).capabilities, _caps(prompt=True))

    def test_bad_since_is_refused(self) -> None:
        source = LegacyAdapterSource(self.adapter, capabilities=_caps())
        with self.assertRaises(ValueError):
            source.discover(self.root, since="yesterday")

    def test_source_session_adapter(self) -> None:
        source = LegacyAdapterSource(self.adapter, capabilities=_caps())
        legacy = SourceSessionAdapter(source)
        self.assertEqual((legacy.copilot_id, legacy.capabilities), ("fake", source.capabilities))
        refs = legacy.discover(self.root)
        self.assertEqual(refs, self.adapter.discover(self.root))
        self.assertEqual(legacy.load(refs[1]), self.adapter.load(refs[1]))

    def test_source_session_adapter_lookup_error(self) -> None:
        class RunsOnly:
            source_id = "runs"
            contract_version = compat.CONTRACT_VERSION
            capabilities = _caps()

            def discover(self, root, *, since=None):
                return [RecordRef("runs", "r1", (), 0.0)]

            def load(self, ref):
                return [Run(source_id="runs", run_key="r1", workflow="w", agents=())]

        legacy = SourceSessionAdapter(RunsOnly())
        with self.assertRaises(LookupError):
            legacy.load(legacy.discover(None)[0])

    def test_refs_both_ways(self) -> None:
        ref = SessionRef("c", "n", (Path("/a"),), 1.5, {"k": "v", "i": 1, "none": None})
        record_ref = to_record_ref(ref)
        self.assertEqual(record_ref, RecordRef("c", "n", (Path("/a"),), 1.5, {"k": "v", "i": 1, "none": None}))
        self.assertEqual(to_session_ref(record_ref), ref)

    def test_non_scalar_metadata_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            to_record_ref(SessionRef("c", "n", (), 0.0, {"ids": ["a"]}))
        with self.assertRaises(ValueError):
            to_session_ref(RecordRef("c", "n", (), 0.0, {"d": {"a": 1}}))


if __name__ == "__main__":
    unittest.main()
