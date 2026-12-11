# Tests for agentic_records.vocab: the moved tool-name map and the
# activity vocabulary (FR-6, rule 6).

from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from agentic_records import model as m
from agentic_records import vocab

VOCAB_DIR = Path(__file__).resolve().parents[1] / "agentic_records" / "vocab"

# The "map" of scripts/session_analytics/config_data/tool-name-map.json at
# 042aab1, before it moved to agentic_records/vocab/tool-names.json, plus
# the one addition the spec allows: "execute", the ACP kind of a shell tool
# call (the kiro-stream-json source, FR-27).
TOOL_NAMES_AT_042AAB1 = {
    "bash": "bash",
    "execute_bash": "bash",
    "shell": "bash",
    "run_command": "bash",
    "execute": "bash",
    "read": "file_read",
    "fsread": "file_read",
    "read_file": "file_read",
    "view": "file_read",
    "write": "file_write",
    "fswrite": "file_write",
    "write_file": "file_write",
    "create_file": "file_write",
    "edit": "file_edit",
    "str_replace": "file_edit",
    "apply_patch": "file_edit",
    "multiedit": "file_edit",
    "glob": "file_search",
    "grep": "file_search",
    "search": "file_search",
    "codebase_search": "file_search",
    "webfetch": "web_fetch",
    "websearch": "web_search",
    "fetch": "web_fetch",
    "task": "subagent",
    "agent": "subagent",
    "notebookedit": "notebook_edit",
    "todowrite": "todo_write",
    "exitplanmode": "plan_exit",
}


def _activity_values(data: dict) -> set[str]:
    values: set[str] = set()
    for entry in data["steps"].values():
        values |= set(entry.values()) if isinstance(entry, dict) else {entry}
    values |= set(data["observations"].values())
    return values


class TestToolNames(unittest.TestCase):
    def test_map_equals_the_moved_entries(self) -> None:
        self.assertEqual(dict(vocab.load_tool_names()), TOOL_NAMES_AT_042AAB1)

    def test_file_holds_the_entries(self) -> None:
        data = json.loads((VOCAB_DIR / "tool-names.json").read_text(encoding="utf-8"))
        self.assertEqual(data["map"], TOOL_NAMES_AT_042AAB1)

    def test_case_insensitive_lookup(self) -> None:
        self.assertEqual(vocab.canonical_tool_name("Bash"), "bash")
        self.assertEqual(vocab.canonical_tool_name("READ"), "file_read")
        self.assertEqual(vocab.canonical_tool_name("WebFetch"), "web_fetch")
        self.assertEqual(vocab.canonical_tool_name("ExitPlanMode"), "plan_exit")

    def test_unmapped_is_lowercased(self) -> None:
        self.assertEqual(vocab.canonical_tool_name("SomeNewTool"), "somenewtool")

    def test_empty(self) -> None:
        self.assertEqual(vocab.canonical_tool_name(""), "")

    def test_cached(self) -> None:
        self.assertIs(vocab.load_tool_names(), vocab.load_tool_names())


class TestActivitiesData(unittest.TestCase):
    def setUp(self) -> None:
        self.data = vocab.load_activities()

    def test_version_is_the_contract_version(self) -> None:
        self.assertEqual(self.data["version"], m.CONTRACT_VERSION)

    def test_every_step_type_has_an_entry(self) -> None:
        self.assertEqual(set(self.data["steps"]), {t.value for t in m.StepType})

    def test_tool_steps_cover_every_canonical_id(self) -> None:
        canonical = set(TOOL_NAMES_AT_042AAB1.values())
        for step_type in (m.StepType.TOOL_CALL.value, m.StepType.TOOL_RESULT.value):
            with self.subTest(step_type=step_type):
                table = self.data["steps"][step_type]
                self.assertIn("*", table)
                self.assertLessEqual(canonical, set(table) - {"*"})

    def test_observation_names(self) -> None:
        for name in ("change.verdict", "change.merged", "check.*", "verifier.*",
                     "benchmark.*", "finding.*", "*"):
            self.assertIn(name, self.data["observations"])

    def test_process_activities_are_mapped(self) -> None:
        values = _activity_values(self.data)
        self.assertEqual(set(self.data["processes"]), {"agent", "run"})
        self.assertEqual(self.data["processes"]["agent"]["case_object_type"], m.ENTITY_AGENT_RECORD)
        self.assertEqual(self.data["processes"]["run"]["case_object_type"], m.ENTITY_RUN)
        for key, process in self.data["processes"].items():
            with self.subTest(process=key):
                self.assertTrue(process["activities"])
                self.assertLessEqual(set(process["activities"]), values)

    def test_no_activity_is_a_raw_tool_name(self) -> None:
        raw = {key.lower() for key in vocab.load_tool_names()}
        canonical = set(vocab.load_tool_names().values())
        for activity in _activity_values(self.data):
            self.assertNotIn(activity.lower(), raw | canonical, activity)

    def test_bad_structure_is_rejected(self) -> None:
        good = copy.deepcopy(dict(self.data))
        vocab.validate_activities(good)

        missing_step = copy.deepcopy(good)
        del missing_step["steps"]["thought"]
        bad_process = copy.deepcopy(good)
        bad_process["processes"]["run"]["activities"].append("Unmapped activity")
        no_fallback = copy.deepcopy(good)
        del no_fallback["steps"]["tool_call"]["*"]
        no_section = copy.deepcopy(good)
        del no_section["observations"]
        for bad in (missing_step, bad_process, no_fallback, no_section, [], {"version": 1}):
            with self.subTest(bad=str(bad)[:40]):
                with self.assertRaises(ValueError):
                    vocab.validate_activities(bad)


if __name__ == "__main__":
    unittest.main()
