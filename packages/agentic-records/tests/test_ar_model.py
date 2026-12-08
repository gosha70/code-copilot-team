# Tests for agentic_records.model: parity with the origin draft (FR-3),
# the plain-data round trip and rule 1 (None is not zero).

from __future__ import annotations

import dataclasses
import json
import unittest

from agentic_records import model as m

_NO_DEFAULT = object()

# Transcribed from the origin snapshot, "Records (`model.py`, draft 0.1)":
# class -> ordered (field, default); _NO_DEFAULT marks a required field and
# a default_factory=dict field is written as {}.
ORIGIN_FIELDS = {
    "Capabilities": [
        ("human_turns", _NO_DEFAULT), ("prompt", _NO_DEFAULT),
        ("tool_input", _NO_DEFAULT), ("tool_output", _NO_DEFAULT),
        ("tool_exit_status", _NO_DEFAULT), ("tool_duration", _NO_DEFAULT),
        ("thinking", _NO_DEFAULT), ("tokens", _NO_DEFAULT), ("cost", _NO_DEFAULT),
        ("timestamps", _NO_DEFAULT), ("turn_identity", _NO_DEFAULT),
        ("delegation", _NO_DEFAULT),
    ],
    "HarnessStamp": [
        ("harness_id", None), ("version", None), ("sha", None),
        ("instructions_digest", None), ("config_digest", None), ("cli", None),
        ("cli_version", None), ("mixed", False),
    ],
    "Usage": [
        ("tokens_input", None), ("tokens_output", None),
        ("cache_read_tokens", None), ("cache_write_tokens", None),
        ("cost", None), ("cost_unit", None),
    ],
    "EntityRef": [("type", _NO_DEFAULT), ("source_id", _NO_DEFAULT), ("key", _NO_DEFAULT)],
    "ArtifactRef": [
        ("kind", _NO_DEFAULT), ("path", None), ("digest", None),
        ("bytes", None), ("media_type", None),
    ],
    "Step": [
        ("seq", _NO_DEFAULT), ("type", _NO_DEFAULT), ("actor", _NO_DEFAULT),
        ("ts", None), ("ts_basis", m.TimeBasis.ORDER_ONLY), ("text", None),
        ("tool_name_raw", None), ("call_id", None), ("input", None),
        ("output", None), ("exit_status", None), ("is_error", None),
        ("duration_ms", None), ("parent_seq", None), ("usage", None),
        ("attributes", {}),
    ],
    "LineageRef": [
        ("relation", _NO_DEFAULT), ("target", _NO_DEFAULT),
        ("basis", _NO_DEFAULT), ("confidence", _NO_DEFAULT),
    ],
    "AgentRecord": [
        ("source_id", _NO_DEFAULT), ("native_id", _NO_DEFAULT), ("kind", _NO_DEFAULT),
        ("kind_basis", _NO_DEFAULT), ("driver", _NO_DEFAULT),
        ("capabilities", _NO_DEFAULT), ("steps", _NO_DEFAULT),
        ("role", None), ("agent", None), ("model", None), ("effort", None),
        ("engine", None), ("harness", None), ("project", None),
        ("started_at", None), ("ended_at", None), ("status", None),
        ("stop_reason", None), ("run_key", None), ("usage", None),
        ("artifacts", ()), ("lineage", ()), ("source_files", ()),
        ("attributes", {}),
    ],
    "Subject": [("type", _NO_DEFAULT), ("key", _NO_DEFAULT), ("url", None)],
    "Expectation": [
        ("id", _NO_DEFAULT), ("source", _NO_DEFAULT), ("statement_digest", None),
        ("statement", None), ("authority", m.Authority.HUMAN),
    ],
    "Observation": [
        ("target", _NO_DEFAULT), ("name", _NO_DEFAULT), ("value", _NO_DEFAULT),
        ("authority", _NO_DEFAULT), ("observed_at", None), ("final", False),
        ("expectation_id", None), ("state", None), ("evidence", None),
        ("attributes", {}),
    ],
    "AgentSlot": [("record", _NO_DEFAULT), ("role", _NO_DEFAULT), ("seq", _NO_DEFAULT)],
    "Run": [
        ("source_id", _NO_DEFAULT), ("run_key", _NO_DEFAULT), ("workflow", _NO_DEFAULT),
        ("agents", _NO_DEFAULT), ("job_type", None), ("trigger", None),
        ("subjects", ()), ("harness", None), ("started_at", None),
        ("ended_at", None), ("outcome", None), ("expectations", ()),
        ("observations", ()), ("usage", None), ("artifacts", ()),
        ("attributes", {}),
    ],
    "Feedback": [
        ("target", _NO_DEFAULT), ("name", _NO_DEFAULT), ("value", _NO_DEFAULT),
        ("source", _NO_DEFAULT), ("source_id", None), ("rationale", None),
        ("supersedes", None),
    ],
    "Metric": [
        ("name", _NO_DEFAULT), ("value", _NO_DEFAULT), ("unit", None),
        ("measurable", "yes"), ("reason", None),
    ],
    "Finding": [
        ("code", _NO_DEFAULT), ("severity", _NO_DEFAULT), ("evidence", ()), ("count", 1),
    ],
    "Evaluation": [
        ("evaluator_id", _NO_DEFAULT), ("evaluator_version", _NO_DEFAULT),
        ("kind", _NO_DEFAULT), ("target", _NO_DEFAULT), ("status", _NO_DEFAULT),
        ("metrics", ()), ("findings", ()), ("rubric_id", None),
        ("rubric_digest", None), ("judge_model", None), ("inputs_seen", {}),
        ("created_at", None),
    ],
    "EventObject": [("type", _NO_DEFAULT), ("key", _NO_DEFAULT), ("qualifier", None)],
    # LogEvent.ts is the one deviation: Optional[str], still third, no default.
    "LogEvent": [
        ("event_id", _NO_DEFAULT), ("activity", _NO_DEFAULT), ("ts", _NO_DEFAULT),
        ("ts_basis", _NO_DEFAULT), ("actor_type", _NO_DEFAULT),
        ("objects", _NO_DEFAULT), ("lifecycle", "complete"), ("actor_id", None),
        ("attributes", {}),
    ],
    "ProcessDefinition": [
        ("process_key", _NO_DEFAULT), ("case_object_type", _NO_DEFAULT),
        ("activity_set", _NO_DEFAULT),
        ("include_ts_basis", (m.TimeBasis.OBSERVED, m.TimeBasis.RUNNER)),
        ("case_attributes", ()),
    ],
}

ORIGIN_ENUMS = {
    "Kind": [("INTERACTIVE", "interactive"), ("HEADLESS", "headless"),
             ("SUBAGENT", "subagent"), ("UNKNOWN", "unknown")],
    "Driver": [("HUMAN", "human"), ("AUTOMATION", "automation"),
               ("AGENT", "agent"), ("UNKNOWN", "unknown")],
    "ActorType": [("HUMAN", "human"), ("AGENT", "agent"), ("MODEL_CALL", "model_call"),
                  ("PIPELINE", "pipeline"), ("SCRIPT", "script"), ("UNKNOWN", "unknown")],
    "StepType": [("PROMPT", "prompt"), ("MESSAGE", "message"), ("THOUGHT", "thought"),
                 ("TOOL_CALL", "tool_call"), ("TOOL_RESULT", "tool_result"),
                 ("DELEGATION", "delegation"), ("PERMISSION", "permission"),
                 ("HUMAN_INPUT", "human_input"), ("USAGE", "usage"),
                 ("LIFECYCLE", "lifecycle"), ("ERROR", "error")],
    "TimeBasis": [("OBSERVED", "observed"), ("RUNNER", "runner"),
                  ("BRACKETED", "bracketed"), ("ORDER_ONLY", "order_only")],
    "Authority": [("PIPELINE", "pipeline"), ("AGENT", "agent"), ("HUMAN", "human"),
                  ("JUDGE", "judge"), ("CODE", "code")],
    "ExpectationState": [("MET", "met"), ("NOT_MET", "not_met"), ("UNKNOWN", "unknown"),
                         ("WAIVED", "waived"), ("UNEVALUATED", "unevaluated")],
}


def _default_of(f: dataclasses.Field):
    if f.default is not dataclasses.MISSING:
        return f.default
    if f.default_factory is not dataclasses.MISSING:
        return f.default_factory()
    return _NO_DEFAULT


class TestModelMatchesOrigin(unittest.TestCase):
    def test_every_record_matches_the_draft(self) -> None:
        for name, expected in ORIGIN_FIELDS.items():
            with self.subTest(record=name):
                cls = getattr(m, name)
                self.assertTrue(dataclasses.is_dataclass(cls))
                self.assertTrue(cls.__dataclass_params__.frozen, f"{name} is not frozen")
                fields = dataclasses.fields(cls)
                self.assertEqual([f.name for f in fields], [n for n, _ in expected])
                for f, (_, default) in zip(fields, expected):
                    actual = _default_of(f)
                    if default is _NO_DEFAULT:
                        self.assertIs(actual, _NO_DEFAULT, f"{name}.{f.name} has a default")
                    else:
                        self.assertEqual(actual, default, f"{name}.{f.name}")
                        self.assertIs(type(actual), type(default), f"{name}.{f.name}")

    def test_every_enum_matches_the_draft(self) -> None:
        for name, expected in ORIGIN_ENUMS.items():
            with self.subTest(enum=name):
                cls = getattr(m, name)
                self.assertTrue(issubclass(cls, str))
                self.assertEqual([(e.name, e.value) for e in cls], expected)

    def test_capabilities_has_no_defaults(self) -> None:
        self.assertTrue(all(
            _default_of(f) is _NO_DEFAULT for f in dataclasses.fields(m.Capabilities)
        ))

    def test_log_event_ts_is_the_one_deviation(self) -> None:
        f = {x.name: x for x in dataclasses.fields(m.LogEvent)}["ts"]
        self.assertEqual(f.type, "Optional[str]")
        self.assertIs(_default_of(f), _NO_DEFAULT)
        self.assertEqual([x.name for x in dataclasses.fields(m.LogEvent)][2], "ts")

    def test_contract_version_and_value(self) -> None:
        self.assertEqual(m.CONTRACT_VERSION, "0.1.0")
        self.assertEqual(set(m.Value.__args__), {bool, int, float, str, type(None)})

    def test_addressing_helpers(self) -> None:
        self.assertEqual(m.step_key("sess-1", 7), "sess-1#7")
        rec = _record()
        run = _run()
        self.assertEqual(m.ref_of(rec), m.EntityRef("agent_record", "src", "sess-1"))
        self.assertEqual(m.ref_of(run), m.EntityRef("run", "src", "feat:1"))
        with self.assertRaises(TypeError):
            m.ref_of(m.Usage())

    def test_closed_sets_are_named_once(self) -> None:
        self.assertEqual(m.ENTITY_TYPES, (
            "run", "agent_record", "step", "artifact", "subject", "observation"))
        self.assertEqual(m.EVALUATION_KINDS, ("facts", "outcome", "judge"))
        self.assertEqual(m.EVALUATION_STATUSES, ("completed", "not_measurable", "failed"))
        self.assertEqual(m.MEASURABLE_VALUES, ("yes", "lower_bound", "no"))
        self.assertEqual(m.SEVERITIES, ("high", "medium", "low", "info"))
        self.assertEqual(m.LINEAGE_RELATIONS, (
            "delegated_by", "launched_by", "resumed_from", "retry_of",
            "revision_of", "reviews"))
        self.assertEqual(m.LINEAGE_CONFIDENCES, ("exact", "matched", "heuristic"))
        self.assertEqual(m.LIFECYCLES, ("start", "complete", "instant"))
        self.assertEqual(m.FEEDBACK_SOURCES, ("human", "judge", "code"))
        self.assertEqual(m.Metric("x", 1).measurable, m.MEASURABLE_YES)
        self.assertEqual(
            m.LogEvent("e", "a", None, m.TimeBasis.ORDER_ONLY, m.ActorType.AGENT, ()).lifecycle,
            m.LIFECYCLE_COMPLETE,
        )


# ── sample records ───────────────────────────────────────────────────────


def _caps(value=True) -> m.Capabilities:
    return m.Capabilities(**{f.name: value for f in dataclasses.fields(m.Capabilities)})


def _ref(kind="step", key="sess-1#0") -> m.EntityRef:
    return m.EntityRef(kind, "src", key)


def _artifact() -> m.ArtifactRef:
    return m.ArtifactRef("diff", path="a/b.diff", digest="sha256:00", bytes=12, media_type="text/x-diff")


def _usage() -> m.Usage:
    return m.Usage(1, 2, 3, 4, 0.5, "credits")


def _harness() -> m.HarnessStamp:
    return m.HarnessStamp("cct", "2.1.0", "abc", "d1", "d2", "claude", "1.0", True)


def _record() -> m.AgentRecord:
    steps = (
        m.Step(0, m.StepType.PROMPT, m.ActorType.HUMAN, ts="2026-12-07T00:00:00Z",
               ts_basis=m.TimeBasis.OBSERVED, text="hi"),
        m.Step(1, m.StepType.TOOL_CALL, m.ActorType.AGENT, tool_name_raw="Bash",
               call_id="c1", input={"command": "ls", "nested": {"a": [1, 2]}}),
        m.Step(2, m.StepType.TOOL_RESULT, m.ActorType.AGENT, call_id="c1", output="x",
               exit_status=0, is_error=False, duration_ms=5, parent_seq=1,
               usage=_usage(), attributes={"status": "completed", "n": 3, "f": 1.5, "b": True, "z": None}),
    )
    return m.AgentRecord(
        "src", "sess-1", m.Kind.HEADLESS, "flag", m.Driver.AUTOMATION, _caps(), steps,
        role="producer", agent="a", model="m", effort="high", engine="v3",
        harness=_harness(), project="/p", started_at="s", ended_at="e",
        status="success", stop_reason="end_turn", run_key="feat:1", usage=_usage(),
        artifacts=(_artifact(),),
        lineage=(m.LineageRef("retry_of", _ref("agent_record", "sess-0"), "native", "exact"),),
        source_files=("/tmp/x.jsonl",), attributes={"k": "v"},
    )


def _observation() -> m.Observation:
    return m.Observation(
        _ref("run", "feat:1"), "verifier.test", True, m.Authority.PIPELINE,
        observed_at="t", final=True, expectation_id="FR-1",
        state=m.ExpectationState.MET, evidence=_artifact(), attributes={"ordinal": 1},
    )


def _run() -> m.Run:
    return m.Run(
        "src", "feat:1", "auto-build",
        (m.AgentSlot(_ref("agent_record", "sess-1"), "phase-1", 1),
         m.AgentSlot(_ref("agent_record", "sess-2"), None, 2)),
        job_type="build", trigger="manual",
        subjects=(m.Subject("task", "feat", url="https://example.invalid/t"),),
        harness=_harness(), started_at="s", ended_at="e", outcome="passed",
        expectations=(m.Expectation("FR-1", "spec", "sha256:1", "text", m.Authority.HUMAN),),
        observations=(_observation(),), usage=_usage(), artifacts=(_artifact(),),
        attributes={"ledger": "x"},
    )


def _evaluation() -> m.Evaluation:
    return m.Evaluation(
        "headless.trajectory", "0.1.0", "facts", _ref("agent_record", "sess-1"), "completed",
        metrics=(m.Metric("repeated_commands", 2, unit="count", measurable="lower_bound", reason="r"),),
        findings=(m.Finding("REPEATED_COMMAND", "low", (_ref(),), 2),),
        rubric_id="r", rubric_digest="sha256:2", judge_model="jm",
        inputs_seen={"tool_input": True}, created_at="c",
    )


def _samples() -> dict:
    return {
        m.Capabilities: _caps(None),
        m.HarnessStamp: _harness(),
        m.Usage: _usage(),
        m.EntityRef: _ref(),
        m.ArtifactRef: _artifact(),
        m.Step: _record().steps[2],
        m.LineageRef: _record().lineage[0],
        m.AgentRecord: _record(),
        m.Subject: m.Subject("ticket", "T-1"),
        m.Expectation: m.Expectation("AC-1", "ticket"),
        m.Observation: _observation(),
        m.AgentSlot: _run().agents[0],
        m.Run: _run(),
        m.Feedback: m.Feedback(_ref("run", "feat:1"), "useful", 0, "human", "me", "why", "fb-0"),
        m.Metric: m.Metric("rate", 0.0),
        m.Finding: m.Finding("X", "info"),
        m.Evaluation: _evaluation(),
        m.EventObject: m.EventObject("run", "feat:1", "case"),
        m.LogEvent: m.LogEvent(
            "e1", "Run command", None, m.TimeBasis.ORDER_ONLY, m.ActorType.AGENT,
            (m.EventObject("agent_record", "sess-1"),), "instant", "agent-1", {"exit_status": 0},
        ),
        m.ProcessDefinition: m.ProcessDefinition(
            "agent", "agent_record", "agent",
            (m.TimeBasis.OBSERVED,), ("role",),
        ),
    }


def _round_trip(record):
    data = json.loads(json.dumps(m.to_dict(record)))
    return m.from_dict(type(record), data)


class TestSerialization(unittest.TestCase):
    def test_every_record_type_has_a_sample(self) -> None:
        records = {
            obj for obj in vars(m).values()
            if isinstance(obj, type) and dataclasses.is_dataclass(obj)
            and obj.__module__ == m.__name__
        }
        self.assertEqual(records, set(_samples()))

    def test_round_trip_every_record(self) -> None:
        for cls, record in _samples().items():
            with self.subTest(record=cls.__name__):
                self.assertEqual(_round_trip(record), record)

    def test_to_dict_shape(self) -> None:
        data = m.to_dict(_record())
        self.assertEqual(set(data), {f.name for f in dataclasses.fields(m.AgentRecord)})
        self.assertEqual(data["kind"], "headless")
        self.assertIsInstance(data["steps"], list)
        self.assertEqual(data["steps"][0]["type"], "prompt")
        self.assertIsInstance(data["capabilities"], dict)
        self.assertIsNone(data["steps"][0]["output"])
        self.assertEqual(data["artifacts"][0]["kind"], "diff")
        self.assertEqual(m.to_dict(_run())["agents"][1]["role"], None)

    def test_rebuilds_nested_types(self) -> None:
        back = _round_trip(_record())
        self.assertIsInstance(back.steps, tuple)
        self.assertIsInstance(back.steps[0], m.Step)
        self.assertIs(back.steps[0].type, m.StepType.PROMPT)
        self.assertIsInstance(back.steps[2].usage, m.Usage)
        self.assertIsInstance(back.harness, m.HarnessStamp)
        self.assertIsInstance(back.lineage[0].target, m.EntityRef)
        pd = _round_trip(_samples()[m.ProcessDefinition])
        self.assertEqual(pd.include_ts_basis, (m.TimeBasis.OBSERVED,))

    def test_missing_required_field_raises(self) -> None:
        data = m.to_dict(_record())
        del data["kind_basis"]
        with self.assertRaisesRegex(ValueError, "kind_basis"):
            m.from_dict(m.AgentRecord, data)
        nested = m.to_dict(_record())
        del nested["steps"][1]["seq"]
        with self.assertRaisesRegex(ValueError, "seq"):
            m.from_dict(m.AgentRecord, nested)

    def test_unknown_enum_value_raises(self) -> None:
        data = m.to_dict(_record())
        data["driver"] = "robot"
        with self.assertRaisesRegex(ValueError, "robot"):
            m.from_dict(m.AgentRecord, data)
        step = m.to_dict(_record().steps[0])
        step["ts_basis"] = "guessed"
        with self.assertRaises(ValueError):
            m.from_dict(m.Step, step)

    def test_unknown_keys_are_ignored(self) -> None:
        data = m.to_dict(_run())
        data["added_in_0_2"] = {"x": 1}
        data["agents"][0]["future"] = True
        self.assertEqual(m.from_dict(m.Run, data), _run())

    def test_optional_defaults_may_be_omitted(self) -> None:
        self.assertEqual(
            m.from_dict(m.Step, {"seq": 0, "type": "message", "actor": "agent"}),
            m.Step(0, m.StepType.MESSAGE, m.ActorType.AGENT),
        )


class TestNoneIsNotZero(unittest.TestCase):
    def _pairs(self):
        base = m.Step(0, m.StepType.TOOL_RESULT, m.ActorType.AGENT)
        return [
            (m.Usage(tokens_input=0), m.Usage(tokens_input=None)),
            (m.Usage(cost=0.0), m.Usage(cost=None)),
            (dataclasses.replace(base, exit_status=0), base),
            (dataclasses.replace(base, is_error=False), base),
            (dataclasses.replace(base, text=""), base),
            (dataclasses.replace(base, output=""), base),
            (m.Metric("m", 0), m.Metric("m", None)),
            (m.Metric("m", False), m.Metric("m", None)),
        ]

    def test_provided_and_absent_stay_distinct(self) -> None:
        for provided, absent in self._pairs():
            with self.subTest(provided=provided):
                p, a = _round_trip(provided), _round_trip(absent)
                self.assertEqual(p, provided)
                self.assertEqual(a, absent)
                self.assertNotEqual(p, a)

    def test_types_survive(self) -> None:
        step = _round_trip(m.Step(0, m.StepType.TOOL_RESULT, m.ActorType.AGENT,
                                  exit_status=0, is_error=False, text=""))
        self.assertIs(type(step.exit_status), int)
        self.assertIs(step.is_error, False)
        self.assertEqual(step.text, "")
        self.assertIs(_round_trip(m.Metric("m", False)).value, False)
        self.assertIs(type(_round_trip(m.Metric("m", 0)).value), int)
        self.assertIsNone(_round_trip(m.Usage()).tokens_input)


if __name__ == "__main__":
    unittest.main()
