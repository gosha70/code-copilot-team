# Tests for the default projector, process selection and the OCEL 2.0 JSON
# sink (FR-25, FR-26). Every expected value is written out by hand for a
# hand-built record and run; the OCEL document is checked against the
# standard's structural rules, not read back through the sink's own helpers.

from __future__ import annotations

import dataclasses
import json
import tempfile
import unittest
from pathlib import Path

from agentic_records import model as m
from agentic_records import protocols as p
from agentic_records import registry, vocab
from agentic_records.builtin import BUILTIN_PROJECTORS, BUILTIN_SINKS, register_builtins
from agentic_records.builtin.ocel import Ocel2JsonSink
from agentic_records.builtin.projector import (
    DefaultProjector,
    default_process_definitions,
    select_process,
)

SRC = "synthetic"
NID = "rec-1"
RUN_KEY = "run-1"
T0 = "2026-12-08T10:00:00Z"
T1 = "2026-12-08T10:00:05Z"
T3 = "2026-12-08T10:00:20+00:00"
T5 = "2026-12-08T10:01:00Z"
CAP_NAMES = [f.name for f in dataclasses.fields(m.Capabilities)]
SECRETS = ("SECRET-PROMPT", "SECRET-COMMAND", "SECRET-OUTPUT", "SECRET-REPLY", "SECRET-VALUE")


def _record() -> m.AgentRecord:
    steps = (
        m.Step(0, m.StepType.PROMPT, m.ActorType.HUMAN, ts=T0, ts_basis=m.TimeBasis.OBSERVED,
               text="SECRET-PROMPT"),
        m.Step(1, m.StepType.TOOL_CALL, m.ActorType.AGENT, ts=T1, ts_basis=m.TimeBasis.RUNNER,
               tool_name_raw="Bash", call_id="c1", input={"command": "SECRET-COMMAND"}),
        m.Step(2, m.StepType.TOOL_RESULT, m.ActorType.AGENT, call_id="c1", output="SECRET-OUTPUT",
               exit_status=1, is_error=True, duration_ms=5),
        m.Step(3, m.StepType.TOOL_CALL, m.ActorType.AGENT, ts=T3, ts_basis=m.TimeBasis.OBSERVED,
               tool_name_raw="Frobnicate", duration_ms=0),
        m.Step(4, m.StepType.MESSAGE, m.ActorType.AGENT, text="SECRET-REPLY",
               exit_status=0, is_error=False, attributes={"status": "done"}),
    )
    return m.AgentRecord(
        source_id=SRC, native_id=NID, kind=m.Kind.HEADLESS, kind_basis="test", driver=m.Driver.AUTOMATION,
        capabilities=m.Capabilities(**dict.fromkeys(CAP_NAMES)), steps=steps, run_key=RUN_KEY,
    )


def _run(source_id: str = "bench") -> m.Run:
    me = m.EntityRef(m.ENTITY_RUN, source_id, RUN_KEY)
    return m.Run(
        source_id=source_id, run_key=RUN_KEY, workflow="wf",
        agents=(m.AgentSlot(m.EntityRef(m.ENTITY_AGENT_RECORD, SRC, NID), "producer", 0),),
        subjects=(m.Subject("ticket", "T-1"),),
        observations=(
            m.Observation(me, "check.unit", "SECRET-VALUE", m.Authority.PIPELINE, observed_at=T5,
                          state=m.ExpectationState.MET),
            m.Observation(m.EntityRef(m.ENTITY_STEP, SRC, f"{NID}#2"), "change.verdict", 0,
                          m.Authority.JUDGE),
        ),
    )


def _events(*items) -> list[m.LogEvent]:
    return list(DefaultProjector().project(items))


class TestDefaultProjector(unittest.TestCase):
    def setUp(self) -> None:
        self.events = _events(_record(), _run())
        self.by_id = {e.event_id: e for e in self.events}

    def test_one_event_per_step_and_per_observation_with_literal_ids(self) -> None:
        self.assertEqual(
            [e.event_id for e in self.events],
            ["synthetic:rec-1#0", "synthetic:rec-1#1", "synthetic:rec-1#2", "synthetic:rec-1#3",
             "synthetic:rec-1#4", "bench:run-1@obs0", "bench:run-1@obs1"])

    def test_the_activities_come_through_canonical_tool_names(self) -> None:
        self.assertEqual(
            [e.activity for e in self.events],
            ["Submit prompt", "Run command", "Get command result", "Call tool", "Send message",
             "Run check", "Record verdict"])

    def test_no_activity_is_a_raw_tool_name_or_a_canonical_id(self) -> None:
        names = set(vocab.load_tool_names()) | set(vocab.load_tool_names().values())
        for event in self.events:
            self.assertNotIn(event.activity.lower(), names)
        self.assertEqual(vocab.activity_for_step(m.StepType.TOOL_CALL, "bash"), "Run command")
        self.assertEqual(vocab.activity_for_step("tool_result", None), "Get tool result")
        self.assertEqual(vocab.activity_for_step(m.StepType.TOOL_CALL, "nothing-mapped"), "Call tool")
        self.assertEqual(vocab.activity_for_observation("check.unit.deep"), "Run check")
        self.assertEqual(vocab.activity_for_observation("change.merged"), "Merge change")
        self.assertEqual(vocab.activity_for_observation("unlisted"), "Record observation")
        with self.assertRaises(ValueError):
            vocab.activity_for_step("no-such-step")

    def test_an_unstamped_step_has_no_time_and_is_order_only(self) -> None:
        for event_id in ("synthetic:rec-1#2", "synthetic:rec-1#4", "bench:run-1@obs1"):
            event = self.by_id[event_id]
            self.assertIsNone(event.ts, event_id)
            self.assertIs(event.ts_basis, m.TimeBasis.ORDER_ONLY, event_id)
        stamped = {e.event_id: (e.ts, e.ts_basis) for e in self.events if e.ts is not None}
        self.assertEqual(stamped, {
            "synthetic:rec-1#0": (T0, m.TimeBasis.OBSERVED),
            "synthetic:rec-1#1": (T1, m.TimeBasis.RUNNER),
            "synthetic:rec-1#3": (T3, m.TimeBasis.OBSERVED),
            "bench:run-1@obs0": (T5, m.TimeBasis.OBSERVED),
        })

    def test_objects_link_the_record_the_run_and_its_subjects(self) -> None:
        record_objects = (
            m.EventObject("agent_record", "synthetic:rec-1", "record"),
            m.EventObject("run", "bench:run-1", "run"),
            m.EventObject("subject:ticket", "T-1", "subject"),
        )
        for seq in range(5):
            self.assertEqual(self.by_id[f"synthetic:rec-1#{seq}"].objects, record_objects)
        self.assertEqual(self.by_id["bench:run-1@obs0"].objects, (
            m.EventObject("run", "bench:run-1", "run"),
            m.EventObject("subject:ticket", "T-1", "subject"),
        ))
        self.assertEqual(self.by_id["bench:run-1@obs1"].objects, (
            m.EventObject("run", "bench:run-1", "run"),
            m.EventObject("subject:ticket", "T-1", "subject"),
            m.EventObject("step", "synthetic:rec-1#2", "target"),
        ))

    def test_a_record_projected_without_its_run_links_the_run_only_by_key(self) -> None:
        events = _events(_record())
        self.assertEqual(events[0].objects, (
            m.EventObject("agent_record", "synthetic:rec-1", "record"),
            m.EventObject("run", "synthetic:run-1", "run"),
        ))
        without_key = dataclasses.replace(_record(), run_key=None)
        self.assertEqual([o.type for o in _events(without_key)[0].objects], ["agent_record"])

    def test_actor_lifecycle_and_attributes(self) -> None:
        got = {
            e.event_id: (e.actor_type, e.lifecycle, dict(e.attributes)) for e in self.events
        }
        self.assertEqual(got["synthetic:rec-1#0"], (m.ActorType.HUMAN, "instant", {}))
        self.assertEqual(got["synthetic:rec-1#1"], (m.ActorType.AGENT, "instant", {"tool": "bash"}))
        self.assertEqual(got["synthetic:rec-1#2"], (
            m.ActorType.AGENT, "complete", {"tool": "bash", "is_error": True, "exit_status": 1}))
        self.assertEqual(got["synthetic:rec-1#3"], (m.ActorType.AGENT, "complete", {"tool": "frobnicate"}))
        self.assertEqual(got["synthetic:rec-1#4"], (
            m.ActorType.AGENT, "instant", {"is_error": False, "exit_status": 0, "status": "done"}))
        self.assertEqual(got["bench:run-1@obs0"], (
            m.ActorType.PIPELINE, "instant",
            {"observation": "check.unit", "authority": "pipeline", "state": "met"}))
        self.assertEqual(got["bench:run-1@obs1"], (
            m.ActorType.MODEL_CALL, "instant", {"observation": "change.verdict", "authority": "judge"}))

    def test_zero_and_false_are_kept_and_typed(self) -> None:
        attributes = self.by_id["synthetic:rec-1#4"].attributes
        self.assertIs(attributes["is_error"], False)
        self.assertEqual(type(attributes["exit_status"]), int)
        self.assertEqual(attributes["exit_status"], 0)

    def test_no_event_carries_step_text_input_output_or_an_observation_value(self) -> None:
        text = json.dumps([dataclasses.asdict(e) for e in self.events], default=str)
        for secret in SECRETS:
            self.assertNotIn(secret, text)

    def test_the_projector_is_a_registered_projector(self) -> None:
        registry._reset_for_tests()
        self.addCleanup(registry._reset_for_tests)
        register_builtins()
        self.assertEqual(registry.list_projector_ids(), ["default"])
        self.assertEqual(registry.list_sink_ids(), ["ocel2-json"])
        self.assertEqual(sorted(BUILTIN_PROJECTORS), ["default"])
        self.assertEqual(sorted(BUILTIN_SINKS), ["ocel2-json"])
        projector = registry.get_projector("default")
        self.assertTrue(isinstance(projector, p.Projector))
        self.assertEqual(projector.projector_id, "default")
        self.assertTrue(isinstance(registry.get_sink("ocel2-json"), p.Sink))

    def test_a_foreign_item_is_refused(self) -> None:
        with self.assertRaises(TypeError):
            _events("not a record")

    def test_every_step_type_is_one_event_with_its_activity(self) -> None:
        steps = tuple(
            m.Step(seq, step_type, m.ActorType.AGENT, ts=f"2026-12-08T10:00:{seq:02d}Z",
                   ts_basis=m.TimeBasis.OBSERVED)
            for seq, step_type in enumerate(m.StepType)
        )
        record = dataclasses.replace(_record(), steps=steps, run_key=None)
        events = _events(record)
        self.assertEqual(len(events), len(steps))
        self.assertEqual(len(steps), 11)
        self.assertEqual([e.activity for e in events], [
            "Submit prompt", "Send message", "Think", "Call tool", "Get tool result",
            "Delegate task", "Request permission", "Provide input", "Report usage",
            "Change agent state", "Report error"])
        self.assertEqual([e.event_id for e in events], [f"synthetic:rec-1#{i}" for i in range(11)])

    def test_the_run_link_of_a_record_needs_an_identifier_or_a_run_with_no_agents(self) -> None:
        def run(source_id, agents=()):
            return m.Run(source_id, "K", "wf", agents=agents, subjects=(m.Subject("ticket", "T-2"),))

        def rec(source_id="kiro"):
            return dataclasses.replace(_record(), source_id=source_id, native_id="r1", run_key="K")

        def slot(source_id, native_id):
            return (m.AgentSlot(m.EntityRef(m.ENTITY_AGENT_RECORD, source_id, native_id), None, 0),)

        def run_and_subjects(record, *runs):
            objects = _events(record, *runs)[0].objects
            return [(o.type, o.key) for o in objects if o.type != "agent_record"]

        linked = [("run", "bench:K"), ("subject:ticket", "T-2")]
        key_only = [("run", "kiro:K")]
        # A sole run whose slots name another record is no link.
        self.assertEqual(run_and_subjects(rec(), run("bench", slot("kiro", "r2"))), key_only)
        # The slot holds the record: linked, whatever the source.
        self.assertEqual(run_and_subjects(rec(), run("bench", slot("kiro", "r1"))), linked)
        # The run of the record's own source.
        self.assertEqual(run_and_subjects(rec("bench"), run("bench", slot("bench", "x"))),
                         [("run", "bench:K"), ("subject:ticket", "T-2")])
        # The sole run with that key and no agents.
        self.assertEqual(run_and_subjects(rec(), run("bench")), linked)
        # Two runs with the key, neither tied to the record.
        self.assertEqual(run_and_subjects(rec(), run("bench"), run("other")), key_only)

    def test_the_same_input_gives_the_same_events(self) -> None:
        self.assertEqual(_events(_record(), _run()), self.events)


class TestProcessSelection(unittest.TestCase):
    def setUp(self) -> None:
        self.events = _events(_record(), _run())
        self.definitions = default_process_definitions()

    def test_the_definitions_come_from_the_vocabulary(self) -> None:
        self.assertEqual(sorted(self.definitions), ["agent", "run"])
        agent = self.definitions["agent"]
        self.assertEqual((agent.process_key, agent.case_object_type, agent.activity_set),
                         ("agent", "agent_record", "agent"))
        self.assertEqual(agent.include_ts_basis, (m.TimeBasis.OBSERVED, m.TimeBasis.RUNNER))
        self.assertEqual(self.definitions["run"].case_object_type, "run")

    def test_the_default_drops_order_only_and_bracketed(self) -> None:
        agent = self.definitions["agent"]
        kept = [e.event_id for e in select_process(self.events, agent)]
        self.assertEqual(kept, ["synthetic:rec-1#0", "synthetic:rec-1#1", "synthetic:rec-1#3"])
        bracketed = dataclasses.replace(self.events[0], event_id="b", ts_basis=m.TimeBasis.BRACKETED)
        self.assertEqual(select_process([bracketed], agent), [])
        widened = dataclasses.replace(agent, include_ts_basis=tuple(m.TimeBasis))
        self.assertEqual(len(select_process(self.events, widened)), 5)

    def test_the_case_object_type_filters(self) -> None:
        kept = [e.event_id for e in select_process(self.events, self.definitions["run"])]
        # "Run command" and "Call tool" are not activities of the run process.
        self.assertEqual(kept, ["synthetic:rec-1#0", "bench:run-1@obs0"])
        no_run = [e for e in _events(dataclasses.replace(_record(), run_key=None))]
        self.assertEqual(select_process(no_run, self.definitions["run"]), [])

    def test_the_activity_set_filters(self) -> None:
        event = dataclasses.replace(self.events[0], event_id="x", activity="Run check")
        # "Run check" is no activity of the agent process, though the event
        # carries an agent_record object and an observed time.
        self.assertEqual(select_process([event], self.definitions["agent"]), [])
        self.assertEqual(select_process([event], self.definitions["run"]), [event])
        run_only = dataclasses.replace(event, objects=(m.EventObject("run", "k"),))
        self.assertEqual(select_process([run_only], self.definitions["run"]), [run_only])
        self.assertEqual(select_process([run_only], self.definitions["agent"]), [])

    def test_an_unknown_activity_set_is_refused(self) -> None:
        bad = dataclasses.replace(self.definitions["agent"], activity_set="nope")
        with self.assertRaises(ValueError):
            select_process(self.events, bad)


class TestOcelSink(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory(prefix="ar-ocel-")
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "log.json"

    def write(self, events, **provenance):
        return Ocel2JsonSink(self.path).write(events, provenance=provenance)

    def read(self) -> dict:
        return json.loads(self.path.read_text(encoding="utf-8"))

    def test_the_document_for_a_hand_built_input_is_exactly_this(self) -> None:
        self.maxDiff = None
        events = [
            m.LogEvent("e2", "Run command", "2026-12-08T10:00:05+01:00", m.TimeBasis.OBSERVED,
                       m.ActorType.AGENT,
                       (m.EventObject("agent_record", "s:r", "record"), m.EventObject("run", "s:k")),
                       attributes={"tool": "bash", "exit_status": 0, "is_error": False, "gone": None}),
            m.LogEvent("e1", "Submit prompt", "2026-12-08T10:00:00Z", m.TimeBasis.RUNNER,
                       m.ActorType.HUMAN, (m.EventObject("agent_record", "s:r", "record"),),
                       lifecycle="instant", actor_id="u1"),
            m.LogEvent("e3", "Run command", None, m.TimeBasis.ORDER_ONLY, m.ActorType.AGENT,
                       (m.EventObject("subject:ticket", "T-9", "subject"),)),
        ]
        summary = self.write(events, projector="default")
        self.assertEqual(summary, {"events_written": 2, "events_without_time": 1,
                                   "objects_written": 2, "path": str(self.path)})
        self.assertEqual(self.read(), {
            "objectTypes": [{"name": "agent_record", "attributes": []}, {"name": "run", "attributes": []}],
            "eventTypes": [
                {"name": "Run command", "attributes": [
                    {"name": "actor_type", "type": "string"},
                    {"name": "exit_status", "type": "integer"},
                    {"name": "is_error", "type": "boolean"},
                    {"name": "lifecycle", "type": "string"},
                    {"name": "tool", "type": "string"},
                    {"name": "ts_basis", "type": "string"}]},
                {"name": "Submit prompt", "attributes": [
                    {"name": "actor_id", "type": "string"},
                    {"name": "actor_type", "type": "string"},
                    {"name": "lifecycle", "type": "string"},
                    {"name": "ts_basis", "type": "string"}]},
            ],
            "objects": [
                {"id": "agent_record:s:r", "type": "agent_record", "attributes": [], "relationships": []},
                {"id": "run:s:k", "type": "run", "attributes": [], "relationships": []},
            ],
            "events": [
                {"id": "e2", "type": "Run command", "time": "2026-12-08T09:00:05Z",
                 "attributes": [
                     {"name": "actor_type", "value": "agent"},
                     {"name": "exit_status", "value": 0},
                     {"name": "is_error", "value": False},
                     {"name": "lifecycle", "value": "complete"},
                     {"name": "tool", "value": "bash"},
                     {"name": "ts_basis", "value": "observed"}],
                 "relationships": [{"objectId": "agent_record:s:r", "qualifier": "record"},
                                   {"objectId": "run:s:k", "qualifier": ""}]},
                {"id": "e1", "type": "Submit prompt", "time": "2026-12-08T10:00:00Z",
                 "attributes": [
                     {"name": "actor_id", "value": "u1"},
                     {"name": "actor_type", "value": "human"},
                     {"name": "lifecycle", "value": "instant"},
                     {"name": "ts_basis", "value": "runner"}],
                 "relationships": [{"objectId": "agent_record:s:r", "qualifier": "record"}]}
            ],
            "x-provenance": {"projector": "default"},
        })
        self.assertEqual([e["id"] for e in self.read()["events"]], ["e2", "e1"])
        # Typed values, not just equal ones.
        value = {a["name"]: a["value"] for a in self.read()["events"][0]["attributes"]}
        self.assertIs(value["is_error"], False)
        self.assertEqual(type(value["exit_status"]), int)

    def test_the_structure_of_a_projected_log_is_ocel_2(self) -> None:
        self.write(_events(_record(), _run()))
        doc = self.read()
        self.assertEqual(set(doc), {"objectTypes", "eventTypes", "objects", "events", "x-provenance"})
        object_ids = [o["id"] for o in doc["objects"]]
        self.assertEqual(len(object_ids), len(set(object_ids)))
        object_types = {t["name"] for t in doc["objectTypes"]}
        for obj in doc["objects"]:
            self.assertEqual(set(obj), {"id", "type", "attributes", "relationships"})
            self.assertIn(obj["type"], object_types)
        event_types = {t["name"]: {a["name"]: a["type"] for a in t["attributes"]} for t in doc["eventTypes"]}
        python_types = {"string": str, "integer": int, "float": float, "boolean": bool}
        ids = [e["id"] for e in doc["events"]]
        self.assertEqual(len(ids), len(set(ids)))
        for event in doc["events"]:
            self.assertEqual(set(event), {"id", "type", "time", "attributes", "relationships"})
            self.assertRegex(event["time"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?Z$")
            self.assertIn(event["type"], event_types)
            for relationship in event["relationships"]:
                self.assertEqual(set(relationship), {"objectId", "qualifier"})
                self.assertIn(relationship["objectId"], object_ids)
            for attribute in event["attributes"]:
                self.assertEqual(set(attribute), {"name", "value"})
                declared = python_types[event_types[event["type"]][attribute["name"]]]
                self.assertIs(type(attribute["value"]), declared, attribute)
        self.assertEqual(len(doc["events"]), 4)

    def test_timeless_events_are_left_out_counted_and_so_are_their_objects(self) -> None:
        summary = self.write(_events(_record(), _run()))
        self.assertEqual((summary["events_written"], summary["events_without_time"]), (4, 3))
        ids = [e["id"] for e in self.read()["events"]]
        self.assertEqual(ids, ["synthetic:rec-1#0", "synthetic:rec-1#1", "synthetic:rec-1#3", "bench:run-1@obs0"])
        # The step target of obs1 is named only by a timeless event.
        self.assertNotIn("step:synthetic:rec-1#2", [o["id"] for o in self.read()["objects"]])
        self.assertEqual(summary["objects_written"], 3)

    def test_a_time_that_is_not_iso_8601_is_left_out_and_counted(self) -> None:
        bad = m.LogEvent("b", "Think", "yesterday", m.TimeBasis.OBSERVED, m.ActorType.AGENT, ())
        summary = self.write([bad])
        self.assertEqual((summary["events_written"], summary["events_without_time"]), (0, 1))
        self.assertEqual(self.read()["events"], [])

    def test_the_same_events_give_the_same_bytes_in_any_order(self) -> None:
        events = _events(_record(), _run())
        self.write(events)
        first = self.path.read_bytes()
        self.write(list(reversed(events)))
        self.assertEqual(self.path.read_bytes(), first)

    def test_mixed_value_kinds_are_declared_and_written_consistently(self) -> None:
        def event(i, value):
            return m.LogEvent(f"e{i}", "Think", f"2026-12-08T10:00:0{i}Z", m.TimeBasis.OBSERVED,
                              m.ActorType.AGENT, (), attributes={"n": value, "z": 0})
        self.write([event(1, 1), event(2, 2.5)])
        doc = self.read()
        self.assertEqual({a["name"]: a["type"] for a in doc["eventTypes"][0]["attributes"]}["n"], "float")
        numbers = [next(a["value"] for a in e["attributes"] if a["name"] == "n") for e in doc["events"]]
        self.assertEqual(numbers, [1.0, 2.5])
        self.assertEqual([type(n) for n in numbers], [float, float])
        self.write([event(1, 1), event(2, True), event(3, "x"), event(4, 0.5)])
        doc = self.read()
        self.assertEqual({a["name"]: a["type"] for a in doc["eventTypes"][0]["attributes"]}["n"], "string")
        written = [next(a["value"] for a in e["attributes"] if a["name"] == "n") for e in doc["events"]]
        self.assertEqual(written, ["1", "true", "x", "0.5"])
        zeros = [next(a["value"] for a in e["attributes"] if a["name"] == "z") for e in doc["events"]]
        self.assertEqual(zeros, [0, 0, 0, 0])
        self.assertTrue(all(type(z) is int for z in zeros))

    def test_a_date_without_a_time_of_day_is_no_usable_time(self) -> None:
        dated = m.LogEvent("d", "Think", "2026-12-08", m.TimeBasis.OBSERVED, m.ActorType.AGENT, ())
        timed = m.LogEvent("t", "Think", "2026-12-08 10:00:00", m.TimeBasis.OBSERVED, m.ActorType.AGENT, ())
        summary = self.write([dated, timed])
        self.assertEqual((summary["events_written"], summary["events_without_time"]), (1, 1))
        self.assertEqual([(e["id"], e["time"]) for e in self.read()["events"]], [("t", "2026-12-08T10:00:00Z")])

    def test_a_non_scalar_attribute_is_written_as_json_text_declared_string(self) -> None:
        event = m.LogEvent("e", "Think", T0, m.TimeBasis.OBSERVED, m.ActorType.AGENT, (),
                           attributes={"bag": {"b": [1, 2], "a": None}, "ok": 0})
        self.write([event])
        doc = self.read()
        declared = {a["name"]: a["type"] for a in doc["eventTypes"][0]["attributes"]}
        written = {a["name"]: a["value"] for a in doc["events"][0]["attributes"]}
        self.assertEqual(declared["bag"], "string")
        self.assertEqual(written["bag"], '{"a": null, "b": [1, 2]}')
        self.assertEqual(declared["ok"], "integer")
        self.assertIs(type(written["ok"]), int)

    def test_the_path_comes_from_the_sink_else_the_provenance_else_it_is_refused(self) -> None:
        sink = Ocel2JsonSink()
        self.assertTrue(isinstance(sink, p.Sink))
        self.assertEqual(sink.sink_id, "ocel2-json")
        with self.assertRaises(ValueError):
            sink.write([], provenance={})
        summary = sink.write([], provenance={"path": str(self.path), "who": "test"})
        self.assertEqual(summary["path"], str(self.path))
        self.assertEqual(self.read()["x-provenance"], {"who": "test"})
        self.assertNotIn(str(self.path.parent), self.path.read_text(encoding="utf-8"))

    def test_a_duplicate_event_id_and_a_foreign_item_are_refused(self) -> None:
        event = m.LogEvent("d", "Think", T0, m.TimeBasis.OBSERVED, m.ActorType.AGENT, ())
        with self.assertRaises(ValueError):
            self.write([event, event])
        with self.assertRaises(TypeError):
            self.write(["nope"])

    def test_no_secret_reaches_the_document(self) -> None:
        self.write(_events(_record(), _run()))
        text = self.path.read_text(encoding="utf-8")
        for secret in SECRETS:
            self.assertNotIn(secret, text)

    def test_nothing_is_left_beside_the_output(self) -> None:
        self.write(_events(_record(), _run()))
        self.assertEqual([f.name for f in self.path.parent.iterdir()], ["log.json"])


if __name__ == "__main__":
    unittest.main()
