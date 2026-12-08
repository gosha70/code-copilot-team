# Tests for agentic_records/schemas: one contract version everywhere
# (FR-2), schema <-> dataclass parity (FR-4), and the sample records'
# plain-data form validating against their schemas (FR-4).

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
from agentic_records import testing as kit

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


def _is_enum_or_dataclass(hint) -> bool:
    return isinstance(hint, type) and (issubclass(hint, enum.Enum) or dataclasses.is_dataclass(hint))


class _ShapeCheck(unittest.TestCase):
    def assert_shape(self, prop: dict, hint, where: str) -> None:
        args = typing.get_args(hint)
        if typing.get_origin(hint) is typing.Union and type(None) in args:
            inner = [a for a in args if a is not type(None)]
            if len(inner) == 1:
                members = [alt for alt in prop.get("anyOf", [prop]) if alt.get("type") != "null"]
                self.assertEqual(len(members), 1, where)
                return self.assert_shape(members[0], inner[0], where)
        if typing.get_origin(hint) is tuple and len(args) == 2 and args[1] is Ellipsis:
            self.assertEqual(prop["type"], "array", where)
            return self.assert_shape(prop["items"], args[0], where)
        if _is_enum_or_dataclass(hint):
            self.assertEqual(prop.get("$ref"), f"#/$defs/{hint.__name__}", where)
            self.assertNotIn("enum", prop, where)
        else:
            self.assertNotIn("enum", prop, where)
            self.assertNotIn("$ref", prop, where)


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


class TestSchemaParity(_ShapeCheck):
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
            self.assert_shape(schema["properties"][f.name], hints[f.name], f"{where}.{f.name}")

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


# ── a standard-library checker for the keywords the schemas use ────────


def _type_ok(name: str, value) -> bool:
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if name == "boolean":
        return isinstance(value, bool)
    if name == "string":
        return isinstance(value, str)
    if name == "null":
        return value is None
    if name == "object":
        return isinstance(value, dict)
    if name == "array":
        return isinstance(value, list)
    raise AssertionError(f"schema uses an unknown type {name!r}")


def _violations(node: dict, value, defs: dict, path: str) -> list[str]:
    """Every way ``value`` breaks ``node``: ``$ref`` to ``$defs``, ``anyOf``,
    ``type`` (one or a list), ``enum``, ``required``, ``properties``,
    schema-valued ``additionalProperties`` and ``items``."""
    found: list[str] = []
    if "$ref" in node:
        prefix = "#/$defs/"
        ref = node["$ref"]
        if not ref.startswith(prefix) or ref[len(prefix):] not in defs:
            return [f"{path}: unresolvable $ref {ref}"]
        found += _violations(defs[ref[len(prefix):]], value, defs, path)
    if "anyOf" in node:
        if not any(not _violations(alt, value, defs, path) for alt in node["anyOf"]):
            found.append(f"{path}: matches no anyOf alternative")
    if "type" in node:
        types = node["type"] if isinstance(node["type"], list) else [node["type"]]
        if not any(_type_ok(t, value) for t in types):
            return found + [f"{path}: {type(value).__name__} is not {types}"]
    if "enum" in node and value not in node["enum"]:
        found.append(f"{path}: {value!r} not in enum {node['enum']}")
    if isinstance(value, dict):
        props = node.get("properties", {})
        for key in node.get("required", []):
            if key not in value:
                found.append(f"{path}: missing required {key!r}")
        extra = node.get("additionalProperties")
        for key, item in value.items():
            if key in props:
                found += _violations(props[key], item, defs, f"{path}.{key}")
            elif isinstance(extra, dict):
                found += _violations(extra, item, defs, f"{path}.{key}")
    if isinstance(value, list) and "items" in node:
        for index, item in enumerate(value):
            found += _violations(node["items"], item, defs, f"{path}[{index}]")
    return found


def _validate(schema: dict, value) -> list[str]:
    return _violations(schema, value, schema.get("$defs", {}), schema["title"])


class TestSchemaSamples(unittest.TestCase):
    def setUp(self) -> None:
        self.schemas = _schemas()
        self.by_class = {cls: self.schemas[name] for name, cls in SCHEMA_RECORDS.items()}

    def test_every_sample_validates(self) -> None:
        samples = kit.sample_records()
        self.assertEqual({type(x) for x in samples}, set(SCHEMA_RECORDS.values()))
        for sample in samples:
            with self.subTest(record=type(sample).__name__):
                self.assertEqual(_validate(self.by_class[type(sample)], m.to_dict(sample)), [])

    def test_samples_exercise_nulls_and_nesting(self) -> None:
        data = m.to_dict(kit.sample_agent_record())
        self.assertIsNone(data["steps"][2]["ts"])
        self.assertEqual(data["steps"][6]["exit_status"], 0)
        self.assertIsNone(data["attributes"]["none"])

    def test_checker_rejects_what_it_should(self) -> None:
        schema = self.by_class[m.AgentRecord]
        good = m.to_dict(kit.sample_agent_record())
        cases = {
            "missing required": lambda d: d.pop("kind"),
            "unknown enum": lambda d: d.update(driver="robot"),
            "null where required": lambda d: d.update(native_id=None),
            "bool for integer": lambda d: d["steps"][0].update(seq=True),
            "string in array": lambda d: d.update(steps=["x"]),
            "nested enum": lambda d: d["steps"][1].update(ts_basis="guessed"),
            "nested ref object": lambda d: d.update(harness="cct"),
            "attribute not scalar": lambda d: d["attributes"].update(bad=[1]),
            "capability not bool": lambda d: d["capabilities"].update(tokens="yes"),
        }
        for name, mutate in cases.items():
            with self.subTest(case=name):
                data = json.loads(json.dumps(good))
                mutate(data)
                self.assertNotEqual(_validate(schema, data), [])
        run_schema = self.by_class[m.Run]
        run = m.to_dict(kit.sample_run())
        run["observations"][0]["state"] = "maybe"
        self.assertNotEqual(_validate(run_schema, run), [])


if __name__ == "__main__":
    unittest.main()
