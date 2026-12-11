# Tests for agentic_records.registry: four registries of factories, the
# source listing with all twelve capabilities, and entry-point loading
# from a *.dist-info on sys.path (FR-9, FR-10). Everything is written
# under a temporary directory.

from __future__ import annotations

import dataclasses
import importlib
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

from agentic_records import registry as reg
from agentic_records import testing as kit
from agentic_records.model import CONTRACT_VERSION, Capabilities

_CAPABILITY_FIELDS = [f.name for f in dataclasses.fields(Capabilities)]

_PLUGIN_MODULE = "fake_ar_plugin"
_PLUGIN_SOURCE_ID = "fake-src"
_BROKEN_ID = "broken-src"
_NOT_CALLABLE_ID = "zzz-bad"
_RAISES_ID = "raises-src"
_NO_CAPS_ID = "no-caps-src"
_OTHER_ID = "other-id-src"


class _Source:
    def __init__(self, source_id: str, capabilities: Capabilities = kit.sample_capabilities()) -> None:
        self.source_id = source_id
        self.contract_version = CONTRACT_VERSION
        self.capabilities = capabilities

    def discover(self, root, *, since=None):
        return []

    def load(self, ref):
        return []


def write_dist_info(root: Path, dist: str, entries: dict[str, list[str]]) -> Path:
    """A minimal installed distribution: METADATA and entry_points.txt."""
    info = root / f"{dist}-0.1.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text(
        f"Metadata-Version: 2.1\nName: {dist}\nVersion: 0.1\n", encoding="utf-8")
    lines: list[str] = []
    for group, specs in entries.items():
        lines.append(f"[{group}]")
        lines.extend(specs)
    (info / "entry_points.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return info


class RegistryCase(unittest.TestCase):
    def setUp(self) -> None:
        reg._reset_for_tests()
        self.addCleanup(reg._reset_for_tests)


class TestRegistry(RegistryCase):
    def test_register_get_list_for_every_kind(self) -> None:
        kinds = (
            (reg.register_evaluator, reg.get_evaluator, reg.list_evaluator_ids),
            (reg.register_projector, reg.get_projector, reg.list_projector_ids),
            (reg.register_sink, reg.get_sink, reg.list_sink_ids),
        )
        for register, get, list_ids in kinds:
            with self.subTest(kind=register.__name__):
                register("b", lambda: "made-b")
                register("a", lambda: "made-a")
                self.assertEqual(list_ids(), ["a", "b"])
                self.assertEqual(get("a"), "made-a")
        reg.register_source("s2", lambda: _Source("s2"))
        reg.register_source("s1", lambda: _Source("s1"))
        self.assertEqual(reg.list_source_ids(), ["s1", "s2"])
        self.assertEqual(reg.get_source("s1").source_id, "s1")

    def test_get_builds_a_new_instance_each_time(self) -> None:
        reg.register_source("s", lambda: _Source("s"))
        self.assertIsNot(reg.get_source("s"), reg.get_source("s"))

    def test_a_duplicate_id_raises(self) -> None:
        reg.register_source("s", lambda: _Source("s"))
        with self.assertRaises(reg.DuplicateRegistrationError):
            reg.register_source("s", lambda: _Source("s"))
        reg.register_sink("k", object)
        with self.assertRaises(reg.DuplicateRegistrationError):
            reg.register_sink("k", object)
        self.assertTrue(issubclass(reg.DuplicateRegistrationError, RuntimeError))

    def test_an_unknown_id_is_a_lookup_error(self) -> None:
        for get, error in ((reg.get_source, reg.UnknownSourceError),
                           (reg.get_evaluator, reg.UnknownEvaluatorError),
                           (reg.get_projector, reg.UnknownProjectorError),
                           (reg.get_sink, reg.UnknownSinkError)):
            with self.subTest(get=get.__name__):
                with self.assertRaises(error) as caught:
                    get("nope")
                self.assertIsInstance(caught.exception, LookupError)
                self.assertIn("nope", str(caught.exception))

    def test_a_source_id_mismatch_raises_value_error(self) -> None:
        reg.register_source("registered-as", lambda: _Source("declares-other"))
        with self.assertRaises(ValueError) as caught:
            reg.get_source("registered-as")
        self.assertIn("declares-other", str(caught.exception))

    def test_a_factory_must_be_callable(self) -> None:
        with self.assertRaises(TypeError):
            reg.register_source("s", "not callable")


class TestListSources(RegistryCase):
    def test_shape_and_none_preserved(self) -> None:
        caps = Capabilities(**{name: None for name in _CAPABILITY_FIELDS})
        caps = dataclasses.replace(caps, turn_identity=False, tokens=True)
        reg.register_source("z-src", lambda: _Source("z-src", caps))
        reg.register_source("a-src", lambda: _Source("a-src"))
        listed = reg.list_sources()
        self.assertEqual([s["source_id"] for s in listed], ["a-src", "z-src"])
        for entry in listed:
            self.assertEqual(set(entry), {"source_id", "contract_version", "capabilities"})
            self.assertEqual(entry["contract_version"], CONTRACT_VERSION)
            self.assertEqual(list(entry["capabilities"]), _CAPABILITY_FIELDS)
        z = listed[1]["capabilities"]
        self.assertIs(z["turn_identity"], False)
        self.assertIs(z["tokens"], True)
        self.assertIsNone(z["cost"])
        self.assertIsNone(z["delegation"])

    def test_a_source_without_capabilities_is_refused(self) -> None:
        reg.register_source("bare", lambda: _Source("bare", capabilities=None))
        with self.assertRaises(TypeError):
            reg.list_sources()


_PLUGIN_CODE = textwrap.dedent(f'''
    from agentic_records.model import CONTRACT_VERSION, Capabilities

    NOT_CALLABLE = "not a factory"

    class FakeSource:
        source_id = "{_PLUGIN_SOURCE_ID}"
        contract_version = CONTRACT_VERSION
        capabilities = Capabilities(
            human_turns=None, prompt=None, tool_input=None, tool_output=None,
            tool_exit_status=None, tool_duration=None, thinking=None, tokens=None,
            cost=None, timestamps=None, turn_identity=None, delegation=None,
        )

        def discover(self, root, *, since=None):
            return []

        def load(self, ref):
            return []

    def raising_factory():
        raise RuntimeError("MESSAGE-THAT-MUST-NOT-BE-LOGGED")

    class NoCapabilitiesSource(FakeSource):
        source_id = "no-caps-src"
        capabilities = None

    class OtherIdSource(FakeSource):
        source_id = "declares-another-id"
''')


class TestEntryPoints(RegistryCase):
    def setUp(self) -> None:
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / f"{_PLUGIN_MODULE}.py").write_text(_PLUGIN_CODE, encoding="utf-8")
        write_dist_info(self.root, _PLUGIN_MODULE, {
            reg.GROUP_SOURCES: [
                f"{_BROKEN_ID} = no_such_module_for_ar_tests:Missing",
                f"{_PLUGIN_SOURCE_ID} = {_PLUGIN_MODULE}:FakeSource",
            ],
        })
        sys.path.insert(0, str(self.root))
        importlib.invalidate_caches()
        self.addCleanup(self._unload)

    def _unload(self) -> None:
        sys.path.remove(str(self.root))
        sys.modules.pop(_PLUGIN_MODULE, None)
        importlib.invalidate_caches()

    def test_entry_point_sources_register_and_a_broken_one_is_skipped(self) -> None:
        with self.assertLogs(reg.__name__, level="WARNING") as logs:
            registered = reg.load_entry_points()
        self.assertEqual(registered[reg.KIND_SOURCE], [_PLUGIN_SOURCE_ID])
        self.assertIn(_PLUGIN_SOURCE_ID, reg.list_source_ids())
        self.assertNotIn(_BROKEN_ID, reg.list_source_ids())
        self.assertEqual(reg.entry_point_ids(reg.KIND_SOURCE), [_PLUGIN_SOURCE_ID])
        source = reg.get_source(_PLUGIN_SOURCE_ID)
        self.assertEqual(source.source_id, _PLUGIN_SOURCE_ID)
        listed = {s["source_id"]: s for s in reg.list_sources()}
        self.assertIsNone(listed[_PLUGIN_SOURCE_ID]["capabilities"]["turn_identity"])

        errors = reg.entry_point_errors()
        self.assertEqual([e["name"] for e in errors], [_BROKEN_ID])
        self.assertEqual(errors[0]["group"], reg.GROUP_SOURCES)
        self.assertTrue(any(_BROKEN_ID in line for line in logs.output))

    def test_a_duplicate_entry_point_id_raises(self) -> None:
        reg.register_source(_PLUGIN_SOURCE_ID, lambda: _Source(_PLUGIN_SOURCE_ID))
        with self.assertRaises(reg.DuplicateRegistrationError):
            reg.load_entry_points()

    def test_a_duplicate_names_the_entry_point_and_its_distribution(self) -> None:
        reg.register_source(_PLUGIN_SOURCE_ID, lambda: _Source(_PLUGIN_SOURCE_ID))
        with self.assertRaises(reg.DuplicateRegistrationError) as caught:
            reg.load_entry_points()
        message = str(caught.exception)
        self.assertIn(f"{_PLUGIN_MODULE}:FakeSource", message)
        self.assertIn(f"distribution {_PLUGIN_MODULE}", message)

    def test_a_non_callable_entry_point_is_recorded_not_raised(self) -> None:
        write_dist_info(self.root, "bad_ar_plugin", {
            reg.GROUP_SOURCES: [f"{_NOT_CALLABLE_ID} = {_PLUGIN_MODULE}:NOT_CALLABLE"],
        })
        importlib.invalidate_caches()
        with self.assertLogs(reg.__name__, level="WARNING"):
            registered = reg.load_entry_points()
        self.assertEqual(registered[reg.KIND_SOURCE], [_PLUGIN_SOURCE_ID])
        self.assertNotIn(_NOT_CALLABLE_ID, reg.list_source_ids())
        errors = {e["name"]: e for e in reg.entry_point_errors()}
        self.assertIn(_NOT_CALLABLE_ID, errors)
        self.assertTrue(errors[_NOT_CALLABLE_ID]["error"].startswith("TypeError"))

    def _register_unusable(self) -> None:
        write_dist_info(self.root, "unusable_ar_plugin", {
            reg.GROUP_SOURCES: [
                f"{_RAISES_ID} = {_PLUGIN_MODULE}:raising_factory",
                f"{_NO_CAPS_ID} = {_PLUGIN_MODULE}:NoCapabilitiesSource",
                f"{_OTHER_ID} = {_PLUGIN_MODULE}:OtherIdSource",
            ],
        })
        importlib.invalidate_caches()
        with self.assertLogs(reg.__name__, level="WARNING"):
            reg.load_entry_points()

    def test_an_unusable_entry_point_source_is_skipped_by_list_sources(self) -> None:
        self._register_unusable()
        with self.assertLogs(reg.__name__, level="WARNING") as logs:
            listed = {s["source_id"]: s for s in reg.list_sources()}
        for source_id, reason in ((_RAISES_ID, "RuntimeError"), (_NO_CAPS_ID, "TypeError"),
                                  (_OTHER_ID, "ValueError")):
            with self.subTest(source=source_id):
                self.assertEqual(listed[source_id],
                                 {"source_id": source_id, "available": False, "reason": reason})
                errors = [e for e in reg.entry_point_errors() if e["name"] == source_id]
                self.assertEqual([e["error"] for e in errors], [reason])
                self.assertTrue(any(source_id in line and reason in line for line in logs.output))
        self.assertNotIn("MESSAGE-THAT-MUST-NOT-BE-LOGGED", "\n".join(logs.output))
        self.assertIn("capabilities", listed[_PLUGIN_SOURCE_ID])

    def test_usable_source_returns_none_for_an_unusable_entry_point_source(self) -> None:
        self._register_unusable()
        with self.assertLogs(reg.__name__, level="WARNING"):
            self.assertIsNone(reg.usable_source(_RAISES_ID))
        self.assertEqual(reg.usable_source(_PLUGIN_SOURCE_ID).source_id, _PLUGIN_SOURCE_ID)
        with self.assertRaises(reg.UnknownSourceError):
            reg.usable_source("never-registered")

    def test_a_builtin_that_is_unusable_still_raises(self) -> None:
        def boom() -> None:
            raise RuntimeError("built-in defect")
        reg.register_source("builtin-raises", boom)
        reg.register_source("builtin-bare", lambda: _Source("builtin-bare", capabilities=None))
        reg.register_source("builtin-registered-as", lambda: _Source("declares-other"))
        for source_id, error in (("builtin-raises", RuntimeError), ("builtin-bare", TypeError),
                                 ("builtin-registered-as", ValueError)):
            with self.subTest(source=source_id):
                with self.assertRaises(error):
                    reg.usable_source(source_id)
        with self.assertRaises((RuntimeError, TypeError, ValueError)):
            reg.list_sources()

    def test_reset_clears_entry_point_state(self) -> None:
        with self.assertLogs(reg.__name__, level="WARNING"):
            reg.load_entry_points()
        reg._reset_for_tests()
        self.assertEqual(reg.list_source_ids(), [])
        self.assertEqual(reg.entry_point_errors(), [])
        self.assertEqual(reg.entry_point_ids(reg.KIND_SOURCE), [])


if __name__ == "__main__":
    unittest.main()
