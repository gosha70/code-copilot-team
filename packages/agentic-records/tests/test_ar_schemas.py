# Tests for agentic_records/schemas: one contract version everywhere
# (FR-2) and schema <-> dataclass parity (FR-4).

from __future__ import annotations

import ast
import dataclasses
import enum
import json
import tomllib
import typing
import unittest
from pathlib import Path

import agentic_records
from agentic_records import model as m

PKG_ROOT = Path(__file__).resolve().parents[1]
PACKAGE_DIR = PKG_ROOT / "agentic_records"
SCHEMA_DIR = PACKAGE_DIR / "schemas"
SCHEMA_SUFFIX = ".v1.json"
DRAFT_2020_12 = "https://json-schema.org/draft/2020-12/schema"

SCHEMA_RECORDS = {
    "agent_record": m.AgentRecord,
    "run": m.Run,
    "observation": m.Observation,
    "feedback": m.Feedback,
    "evaluation": m.Evaluation,
    "log_event": m.LogEvent,
    "process_definition": m.ProcessDefinition,
}


def _schemas() -> dict[str, dict]:
    return {
        path.name[: -len(SCHEMA_SUFFIX)]: json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(SCHEMA_DIR.glob("*" + SCHEMA_SUFFIX))
    }


def _required(cls) -> list[str]:
    return [
        f.name for f in dataclasses.fields(cls)
        if f.default is dataclasses.MISSING and f.default_factory is dataclasses.MISSING
    ]


def _allows_null(prop: dict) -> bool:
    types = prop.get("type")
    if types == "null" or (isinstance(types, list) and "null" in types):
        return True
    return any(_allows_null(alt) for alt in prop.get("anyOf", []))


class TestContractVersion(unittest.TestCase):
    def test_pyproject_version_matches(self) -> None:
        with (PKG_ROOT / "pyproject.toml").open("rb") as fh:
            project = tomllib.load(fh)["project"]
        self.assertEqual(project["version"], m.CONTRACT_VERSION)

    def test_reexported(self) -> None:
        self.assertEqual(agentic_records.CONTRACT_VERSION, "0.1.0")
        self.assertIs(agentic_records.CONTRACT_VERSION, m.CONTRACT_VERSION)

    def test_every_schema_carries_the_version(self) -> None:
        schemas = _schemas()
        self.assertTrue(schemas)
        for name, schema in schemas.items():
            with self.subTest(schema=name):
                self.assertEqual(schema["x-contract-version"], m.CONTRACT_VERSION)

    def test_schema_files_are_named_v1(self) -> None:
        for path in SCHEMA_DIR.iterdir():
            if path.name.startswith("."):
                continue
            self.assertTrue(path.name.endswith(SCHEMA_SUFFIX), path.name)

    def test_defined_only_in_model(self) -> None:
        assigned_in = []
        for path in sorted(PACKAGE_DIR.rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                targets = []
                if isinstance(node, ast.Assign):
                    targets = node.targets
                elif isinstance(node, (ast.AnnAssign, ast.AugAssign)):
                    targets = [node.target]
                if any(isinstance(t, ast.Name) and t.id == "CONTRACT_VERSION" for t in targets):
                    assigned_in.append(path.relative_to(PACKAGE_DIR).as_posix())
        self.assertEqual(assigned_in, ["model.py"])


class TestSchemaParity(unittest.TestCase):
    def test_exactly_the_seven_files(self) -> None:
        self.assertEqual(set(_schemas()), set(SCHEMA_RECORDS))

    def test_header(self) -> None:
        for name, schema in _schemas().items():
            with self.subTest(schema=name):
                self.assertEqual(schema["$schema"], DRAFT_2020_12)
                self.assertTrue(schema["$id"].endswith(name + SCHEMA_SUFFIX))
                self.assertEqual(schema["type"], "object")
                self.assertIs(schema["additionalProperties"], True)

    def _assert_object(self, schema: dict, cls: type, where: str) -> None:
        self.assertEqual(schema["type"], "object", where)
        self.assertIs(schema.get("additionalProperties"), True, where)
        self.assertEqual(
            list(schema["properties"]), [f.name for f in dataclasses.fields(cls)], where
        )
        self.assertEqual(schema["required"], _required(cls), where)
        hints = typing.get_type_hints(cls)
        for f in dataclasses.fields(cls):
            optional = type(None) in typing.get_args(hints[f.name])
            self.assertEqual(
                _allows_null(schema["properties"][f.name]), optional, f"{where}.{f.name}"
            )

    def test_top_level_matches_dataclass(self) -> None:
        for name, schema in _schemas().items():
            with self.subTest(schema=name):
                cls = SCHEMA_RECORDS[name]
                self.assertEqual(schema["title"], cls.__name__)
                self._assert_object(schema, cls, name)

    def test_defs_match_dataclasses_and_enums(self) -> None:
        for name, schema in _schemas().items():
            for def_name, sub in schema.get("$defs", {}).items():
                with self.subTest(schema=name, definition=def_name):
                    target = getattr(m, def_name)
                    if isinstance(target, type) and issubclass(target, enum.Enum):
                        self.assertEqual(sub["type"], "string")
                        self.assertEqual(sub["enum"], [e.value for e in target])
                    else:
                        self.assertTrue(dataclasses.is_dataclass(target))
                        self._assert_object(sub, target, f"{name}#{def_name}")

    def test_every_ref_resolves(self) -> None:
        def refs(node):
            if isinstance(node, dict):
                if "$ref" in node:
                    yield node["$ref"]
                for value in node.values():
                    yield from refs(value)
            elif isinstance(node, list):
                for value in node:
                    yield from refs(value)

        for name, schema in _schemas().items():
            defs = schema.get("$defs", {})
            for ref in refs(schema):
                with self.subTest(schema=name, ref=ref):
                    prefix = "#/$defs/"
                    self.assertTrue(ref.startswith(prefix))
                    self.assertIn(ref[len(prefix):], defs)


if __name__ == "__main__":
    unittest.main()
