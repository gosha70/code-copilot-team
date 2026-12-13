# Runs the worked example of packages/agentic-records/examples/: a CI
# harness's own source, through the conformance kit, every built-in evaluator
# and the default projector with the OCEL 2.0 sink.

from __future__ import annotations

import ast
import copy
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

from agentic_records import registry
from agentic_records.builtin import register_builtins
from agentic_records.builtin.ocel import Ocel2JsonSink
from agentic_records.builtin.projector import DefaultProjector
from agentic_records.model import AgentRecord
from agentic_records.protocols import run_evaluator
from agentic_records.testing import assert_source_conforms

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "acme_ci_records.py"
CLOCK = "2026-12-11T12:00:00Z"
JOB = {
    "job": "job-42", "ticket": "ACME-7", "outcome": "merged",
    "agents": [
        {"id": "producer", "role": "producer", "steps": [
            {"seq": 0, "type": "prompt", "ts": "2026-12-11T10:00:00Z"},
            {"seq": 1, "type": "tool_call", "tool": "shell", "call_id": "c1",
             "input": {"command": "pytest"}, "ts": "2026-12-11T10:00:05Z"},
            {"seq": 2, "type": "tool_result", "call_id": "c1", "is_error": False,
             "ts": "2026-12-11T10:01:40Z"},
        ]},
        {"id": "critic", "role": "critic", "steps": [
            {"seq": 0, "type": "message", "ts": "2026-12-11T10:02:00Z"},
        ]},
    ],
    "checks": {
        "unit_tests": {"passed": True, "at": "2026-12-11T10:01:45Z"},
        "lint": {"passed": False, "at": "2026-12-11T10:01:50Z"},
    },
}


def _load_example() -> Any:
    spec = importlib.util.spec_from_file_location(EXAMPLE.stem, EXAMPLE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestExampleSource(unittest.TestCase):
    def setUp(self) -> None:
        registry._reset_for_tests()
        self.addCleanup(registry._reset_for_tests)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "jobs"
        self.root.mkdir()
        self.source = _load_example().AcmeCiSource()

    def _items(self, job: dict[str, Any]) -> list[Any]:
        (self.root / "job-42.json").write_text(json.dumps(job), encoding="utf-8")
        return [item for ref in self.source.discover(self.root) for item in self.source.load(ref)]

    def _event_log(self, items: list[Any]) -> tuple[dict[str, Any], list[tuple[str, str]]]:
        out = self.tmp / "events.ocel.json"
        summary = dict(Ocel2JsonSink(out).write(DefaultProjector().project(items), provenance={}))
        summary.pop("path")
        events = json.loads(out.read_text(encoding="utf-8"))["events"]
        return summary, [(e["id"], e["type"]) for e in events]

    def test_it_needs_the_standard_library_and_agentic_records_only(self) -> None:
        roots = set()
        for node in ast.walk(ast.parse(EXAMPLE.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                roots.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                self.assertEqual(node.level, 0)
                roots.add(node.module.split(".")[0])
        self.assertEqual(roots - set(sys.stdlib_module_names), {"agentic_records"})

    def test_it_conforms(self) -> None:
        self._items(JOB)
        self.assertEqual(assert_source_conforms(self.source, self.root),
                         {"source_id": "acme-ci", "refs": 1, "agent_records": 2, "runs": 1, "steps": 4})

    def test_every_built_in_evaluator_that_applies_completes(self) -> None:
        items = self._items(JOB)
        register_builtins()
        statuses = {}
        for evaluator_id in registry.list_evaluator_ids():
            evaluator = registry.get_evaluator(evaluator_id)
            for item in items:
                if evaluator.applies_to(item):
                    key = item.native_id if isinstance(item, AgentRecord) else item.run_key
                    statuses[evaluator_id, key] = run_evaluator(evaluator, item, {"clock": CLOCK}).status
        # run.expectations applies to a run with expectations; a job has none.
        self.assertEqual(statuses, {
            ("headless.efficiency", "job-42/producer"): "completed",
            ("headless.efficiency", "job-42/critic"): "completed",
            ("headless.trajectory", "job-42/producer"): "completed",
        })

    def test_the_event_log_holds_every_step_and_both_check_results(self) -> None:
        summary, events = self._event_log(self._items(JOB))
        self.assertEqual(summary, {"events_written": 6, "events_without_time": 0, "objects_written": 4})
        self.assertEqual(events, [
            ("acme-ci:job-42/producer#0", "Submit prompt"),
            ("acme-ci:job-42/producer#1", "Run command"),
            ("acme-ci:job-42/producer#2", "Get command result"),
            ("acme-ci:job-42@obs0", "Run check"),
            ("acme-ci:job-42@obs1", "Run check"),
            ("acme-ci:job-42/critic#0", "Send message"),
        ])

    def test_a_check_without_a_time_is_left_out_of_the_event_log_and_counted(self) -> None:
        job = copy.deepcopy(JOB)
        del job["checks"]["lint"]["at"]
        summary, events = self._event_log(self._items(job))
        self.assertEqual(summary, {"events_written": 5, "events_without_time": 1, "objects_written": 4})
        self.assertEqual([i for i, _ in events if "@obs" in i], ["acme-ci:job-42@obs0"])


if __name__ == "__main__":
    unittest.main()
