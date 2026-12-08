# Tests for agentic_records.protocols (FR-5).

from __future__ import annotations

import dataclasses
import unittest
from pathlib import Path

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


class TestProtocols(unittest.TestCase):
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
