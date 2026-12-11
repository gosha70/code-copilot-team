# Tests for agentic_records.protocols (FR-5).

from __future__ import annotations

import dataclasses
import inspect
import unittest
from pathlib import Path
from typing import Mapping, Sequence, Union

from agentic_records import model as m
from agentic_records import protocols as p

_CAPS = m.Capabilities(*([None] * len(dataclasses.fields(m.Capabilities))))


class _Source:
    source_id = "synthetic"
    contract_version = m.CONTRACT_VERSION
    capabilities = _CAPS

    def discover(self, root, *, since=None):
        return []

    def load(self, ref):
        return []


class _SourceWithoutLoad:
    source_id = "synthetic"
    contract_version = m.CONTRACT_VERSION
    capabilities = _CAPS

    def discover(self, root, *, since=None):
        return []


class _Evaluator:
    evaluator_id = "e"
    version = m.CONTRACT_VERSION
    kind = m.EVAL_KIND_FACTS
    requires = frozenset()

    def applies_to(self, target):
        return True

    def evaluate(self, target, ctx):
        return m.Evaluation("e", "0", m.EVAL_KIND_FACTS, m.ref_of(target), m.EVAL_STATUS_COMPLETED)


class _EvaluatorWithoutRequires:
    evaluator_id = "e"
    version = m.CONTRACT_VERSION
    kind = m.EVAL_KIND_FACTS

    def applies_to(self, target):
        return True

    def evaluate(self, target, ctx):
        return None


class _Projector:
    projector_id = "p"

    def project(self, items):
        return []


class _ProjectorWithoutId:
    def project(self, items):
        return []


class _Sink:
    sink_id = "s"

    def write(self, items, *, provenance):
        return {}


class _SinkWithoutWrite:
    sink_id = "s"


class _Judge:
    judge_id = "j"

    def complete(self, prompt, *, timeout=120):
        return ""


class _JudgeWithoutComplete:
    judge_id = "j"

    def rate_turn(self, ctx, rubric):
        return None


_POS = inspect.Parameter.POSITIONAL_OR_KEYWORD.name
_KW = inspect.Parameter.KEYWORD_ONLY.name
_NONE = inspect.Parameter.empty

# Transcribed from the origin issue's "Protocols (`protocols.py`)" section.
PROTOCOL_ATTRIBUTES = {
    p.RecordSource: {"source_id": str, "contract_version": str, "capabilities": m.Capabilities},
    p.Evaluator: {"evaluator_id": str, "version": str, "kind": str, "requires": frozenset[str]},
    p.Projector: {"projector_id": str},
    p.Sink: {"sink_id": str},
    p.Judge: {"judge_id": str},
}
PROTOCOL_METHODS = {
    p.RecordSource: {
        "discover": [("self", _POS, _NONE), ("root", _POS, _NONE), ("since", _KW, None)],
        "load": [("self", _POS, _NONE), ("ref", _POS, _NONE)],
    },
    p.Evaluator: {
        "applies_to": [("self", _POS, _NONE), ("target", _POS, _NONE)],
        "evaluate": [("self", _POS, _NONE), ("target", _POS, _NONE), ("ctx", _POS, _NONE)],
    },
    p.Projector: {"project": [("self", _POS, _NONE), ("items", _POS, _NONE)]},
    p.Sink: {"write": [("self", _POS, _NONE), ("items", _POS, _NONE), ("provenance", _KW, _NONE)]},
    p.Judge: {"complete": [("self", _POS, _NONE), ("prompt", _POS, _NONE), ("timeout", _KW, 120)]},
}
RECORD_REF_FIELDS = [
    ("source_id", str, _NONE), ("native_id", str, _NONE),
    ("source_files", tuple[Path, ...], _NONE), ("latest_mtime", float, _NONE),
    ("metadata", Mapping[str, m.Value], "<factory dict>"),
]


def _signature(function) -> list:
    return [(q.name, q.kind.name, q.default) for q in inspect.signature(function).parameters.values()]


class TestProtocols(unittest.TestCase):
    def test_declared_attributes_and_methods_match_the_origin(self) -> None:
        for proto, attributes in PROTOCOL_ATTRIBUTES.items():
            with self.subTest(protocol=proto.__name__):
                self.assertEqual(dict(proto.__annotations__), attributes)
                methods = {n: _signature(v) for n, v in vars(proto).items() if inspect.isfunction(v)
                           and not n.startswith("_")}
                self.assertEqual(methods, PROTOCOL_METHODS[proto])

    def test_loaded_alias(self) -> None:
        self.assertEqual(p.Loaded, Sequence[Union[m.AgentRecord, m.Run]])

    def test_record_ref_fields_annotations_and_defaults(self) -> None:
        actual = [
            (f.name, f.type, "<factory dict>" if f.default_factory is dict
             else (_NONE if f.default is dataclasses.MISSING else f.default))
            for f in dataclasses.fields(p.RecordRef)
        ]
        self.assertEqual(actual, RECORD_REF_FIELDS)

    def test_record_ref_is_frozen_with_origin_fields(self) -> None:
        self.assertTrue(p.RecordRef.__dataclass_params__.frozen)
        fields = dataclasses.fields(p.RecordRef)
        self.assertEqual(
            [f.name for f in fields],
            ["source_id", "native_id", "source_files", "latest_mtime", "metadata"],
        )
        ref = p.RecordRef("s", "n", (Path("/x"),), 1.0)
        self.assertEqual(ref.metadata, {})
        with self.assertRaises(dataclasses.FrozenInstanceError):
            ref.native_id = "other"  # type: ignore[misc]

    def test_conforming_classes_pass(self) -> None:
        cases = [
            (_Source(), p.RecordSource),
            (_Evaluator(), p.Evaluator),
            (_Projector(), p.Projector),
            (_Sink(), p.Sink),
            (_Judge(), p.Judge),
        ]
        for obj, proto in cases:
            with self.subTest(protocol=proto.__name__):
                self.assertIsInstance(obj, proto)

    def test_class_missing_a_member_fails(self) -> None:
        cases = [
            (_SourceWithoutLoad(), p.RecordSource),
            (_EvaluatorWithoutRequires(), p.Evaluator),
            (_ProjectorWithoutId(), p.Projector),
            (_SinkWithoutWrite(), p.Sink),
            (_JudgeWithoutComplete(), p.Judge),
        ]
        for obj, proto in cases:
            with self.subTest(protocol=proto.__name__):
                self.assertNotIsInstance(obj, proto)

    def test_aliases(self) -> None:
        self.assertIsNotNone(p.Loaded)
        self.assertIsNotNone(p.EvalContext)


if __name__ == "__main__":
    unittest.main()
