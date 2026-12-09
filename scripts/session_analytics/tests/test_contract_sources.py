# Session Analytics registers its sources through the record contract's
# registry (FR-9), an out-of-tree source registers through an entry point
# with no edit to _register.py (FR-10), every built-in declares its
# Capabilities (FR-11) and conforms (FR-8). Everything is written under
# temporary directories; the harness-stamps ledger is pointed at a temp
# path so nothing under the user's home is read.

from __future__ import annotations

import dataclasses
import importlib
import io
import json
import sys
import tempfile
import textwrap
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any, Optional

from agentic_records import registry as ar
from agentic_records.compat import LegacyAdapterSource, SourceSessionAdapter
from agentic_records.model import (
    CONTRACT_VERSION,
    ActorType,
    AgentRecord,
    Capabilities,
    Driver,
    Kind,
    Step,
    StepType,
)
from agentic_records.protocols import RecordRef
from agentic_records.testing import assert_source_conforms

from session_analytics import _register
from session_analytics import constants as C
from session_analytics.adapters.aider import AiderAdapter
from session_analytics.adapters.claude_code import ClaudeCodeAdapter
from session_analytics.adapters.pi import PiAdapter
from session_analytics.cli import main
from session_analytics.config import ENV_HARNESS_STAMPS
from session_analytics.ingest.pipeline import ingest
from session_analytics.registry import (
    UnknownAdapterError,
    get_adapter,
    get_source,
    list_adapter_ids,
    register_source,
)
from session_analytics.relational.db import Database
from session_analytics.tests.support import (
    CLAUDE_CODE_ROOT,
    FIXTURES,
    RegistryResetTestCase,
    packaged_config,
)
from session_analytics.tests.test_adapter_pi import _rec, _write_project
from session_analytics.tests.test_auto_build_source import write_ledger
from session_analytics.tests.test_benchmark_source import write_two_attempts

_CAPABILITY_FIELDS = [f.name for f in dataclasses.fields(Capabilities)]
_BUILTIN_CLASSES = {
    C.COPILOT_CLAUDE_CODE: ClaudeCodeAdapter,
    C.COPILOT_AIDER: AiderAdapter,
    C.COPILOT_PI: PiAdapter,
}
NATIVE_SUFFIX = ".events"


def capabilities(**overrides: Optional[bool]) -> Capabilities:
    """Every field None (unknown) except the overrides."""
    return Capabilities(**{**{name: None for name in _CAPABILITY_FIELDS}, **overrides})


class NativeSource:
    """A native RecordSource (no legacy adapter behind it): one
    ``AgentRecord`` per ``*.events`` file under the root."""

    source_id = "native-test"
    contract_version = CONTRACT_VERSION
    capabilities = capabilities(prompt=True, tool_input=True, tool_output=True,
                                tool_exit_status=True, turn_identity=None)

    def discover(self, root: Optional[Path], *, since: Optional[str] = None) -> list[RecordRef]:
        if root is None:
            return []
        return [
            RecordRef(source_id=self.source_id, native_id=path.stem, source_files=(path,),
                      latest_mtime=path.stat().st_mtime)
            for path in sorted(Path(root).glob(f"*{NATIVE_SUFFIX}"))
        ]

    def load(self, ref: RecordRef) -> list[Any]:
        path = Path(ref.source_files[0])
        lines = path.read_text(encoding="utf-8").splitlines()
        steps = (
            Step(0, StepType.PROMPT, ActorType.HUMAN, text="List the files."),
            Step(1, StepType.MESSAGE, ActorType.AGENT, text=f"Read {len(lines)} line(s)."),
            Step(2, StepType.TOOL_CALL, ActorType.AGENT, tool_name_raw="execute", call_id="c1",
                 input={"command": "ls"}, parent_seq=1),
            Step(3, StepType.TOOL_RESULT, ActorType.AGENT, call_id="c1", output="a.txt",
                 exit_status=0, is_error=False, parent_seq=2),
        )
        return [AgentRecord(
            source_id=self.source_id,
            native_id=ref.native_id,
            kind=Kind.HEADLESS,
            kind_basis="test source",
            driver=Driver.AUTOMATION,
            capabilities=self.capabilities,
            steps=steps,
            project=str(path.parent),
            source_files=(str(path),),
        )]


def write_events(root: Path, name: str, lines: list[str]) -> Path:
    path = root / f"{name}{NATIVE_SUFFIX}"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_dist_info(root: Path, dist: str, entries: dict[str, list[str]]) -> Path:
    """A minimal installed distribution: METADATA and entry_points.txt."""
    info = root / f"{dist}-0.1.dist-info"
    info.mkdir(parents=True, exist_ok=True)
    (info / "METADATA").write_text(
        f"Metadata-Version: 2.1\nName: {dist}\nVersion: 0.1\n", encoding="utf-8")
    lines: list[str] = []
    for group, specs in entries.items():
        lines.append(f"[{group}]")
        lines.extend(specs)
    (info / "entry_points.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return info


def session_rows(dsn: str) -> list[tuple]:
    db = Database.connect(dsn)
    try:
        return [tuple(r) for r in db.query(
            "SELECT copilot, session_id, turn_count FROM copilot_session ORDER BY id")]
    finally:
        db.close()


class TempCase(RegistryResetTestCase):
    """A temp dir, a temp SQLite DSN, and config that reads nothing under
    the user's home (the ledger points at a temp file that does not exist)."""

    def setUp(self) -> None:
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.dsn = f"sqlite:///{self.tmp / 'sa.db'}"
        context = packaged_config({ENV_HARNESS_STAMPS: str(self.tmp / "no-stamps.jsonl")})
        context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)


class TestRegistryDelegation(TempCase):
    def test_builtins_are_sources_in_the_contract_registry(self) -> None:
        _register.register_all()
        self.assertTrue(set(_BUILTIN_CLASSES) <= set(ar.list_source_ids()))
        for copilot, cls in _BUILTIN_CLASSES.items():
            with self.subTest(copilot=copilot):
                self.assertIsInstance(ar.get_source(copilot), LegacyAdapterSource)
                self.assertIsInstance(get_adapter(copilot), cls)

    def test_list_adapter_ids_is_the_ingestible_sources(self) -> None:
        _register.register_all()
        expected = [s for s in ar.list_source_ids() if s not in C.DEDICATED_RUN_SOURCES]
        self.assertEqual(list_adapter_ids(), expected)

    def test_a_native_source_is_served_to_legacy_callers(self) -> None:
        register_source(NativeSource.source_id, NativeSource)
        self.assertIn(NativeSource.source_id, list_adapter_ids())
        self.assertIsInstance(get_source(NativeSource.source_id), NativeSource)
        adapter = get_adapter(NativeSource.source_id)
        self.assertIsInstance(adapter, SourceSessionAdapter)
        write_events(self.tmp, "one", ["{}"])
        refs = adapter.discover(self.tmp)
        self.assertEqual([r.native_session_id for r in refs], ["one"])
        self.assertEqual(len(adapter.load(refs[0]).turns), 2)

    def test_an_unknown_id_raises_unknown_adapter_error(self) -> None:
        _register.register_all()
        for get in (get_adapter, get_source):
            with self.subTest(get=get.__name__), self.assertRaises(UnknownAdapterError) as caught:
                get("no-such-copilot")
            self.assertIsInstance(caught.exception, LookupError)

    def test_reset_clears_the_contract_registry(self) -> None:
        _register.register_all()
        _register.unregister_all_for_tests()
        self.assertEqual(ar.list_source_ids(), [])


class TestListCommand(TempCase):
    def test_list_prints_sources_with_twelve_capabilities(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf), redirect_stderr(io.StringIO()):
            code = main(["list"])
        self.assertEqual(code, C.EXIT_OK)
        data = json.loads(buf.getvalue())
        self.assertTrue({"adapters", "judges", "sources"} <= set(data))
        by_id = {s["source_id"]: s for s in data["sources"]}
        self.assertTrue(set(_BUILTIN_CLASSES) <= set(by_id))
        for source in data["sources"]:
            with self.subTest(source=source["source_id"]):
                self.assertEqual(source["contract_version"], CONTRACT_VERSION)
                self.assertEqual(list(source["capabilities"]), _CAPABILITY_FIELDS)
        self.assertIs(by_id[C.COPILOT_CLAUDE_CODE]["capabilities"]["turn_identity"], True)
        self.assertIs(by_id[C.COPILOT_AIDER]["capabilities"]["turn_identity"], False)
        # None survives to the JSON as null.
        self.assertIsNone(by_id[C.COPILOT_CLAUDE_CODE]["capabilities"]["tool_duration"])


class TestCapabilitiesDeclared(TempCase):
    def test_every_builtin_declares_capabilities(self) -> None:
        _register.register_all()
        for copilot, cls in _BUILTIN_CLASSES.items():
            with self.subTest(copilot=copilot):
                self.assertIsInstance(cls.__dict__.get("capabilities"), Capabilities)
                caps = get_source(copilot).capabilities
                self.assertIsInstance(caps, Capabilities)
                for name in _CAPABILITY_FIELDS:
                    self.assertIn(getattr(caps, name), (True, False, None))

    def test_turn_identity_values(self) -> None:
        _register.register_all()
        self.assertIs(get_source(C.COPILOT_CLAUDE_CODE).capabilities.turn_identity, True)
        self.assertIs(get_source(C.COPILOT_AIDER).capabilities.turn_identity, False)
        self.assertIs(get_source(C.COPILOT_PI).capabilities.turn_identity, False)


class TestNoExposesTurnIdentity(unittest.TestCase):
    def test_no_module_outside_tests_names_the_old_attribute(self) -> None:
        package = Path(__file__).resolve().parents[1]
        old = "exposes_" + "turn_identity"
        hits = [
            str(path.relative_to(package))
            for path in sorted(package.rglob("*.py"))
            if "tests" not in path.relative_to(package).parts
            and old in path.read_text(encoding="utf-8")
        ]
        self.assertEqual(hits, [])


class TestBuiltinSourcesConform(TempCase):
    def setUp(self) -> None:
        super().setUp()
        pi_root = self.tmp / "pi"
        _write_project(pi_root / "proj", [_rec("w1"), _rec("w2", verification="failed")],
                       checkpoint={"featureId": "F-1", "phase": "build"})
        self.roots = {
            C.COPILOT_CLAUDE_CODE: CLAUDE_CODE_ROOT,
            C.COPILOT_AIDER: FIXTURES / "aider",
            C.COPILOT_PI: pi_root,
            # The recorded capture (FR-27), a native source.
            C.SOURCE_KIRO_STREAM_JSON: FIXTURES / "kiro_stream_json",
        }
        # The auto-build source yields runs, not sessions: a temp ledger.
        ledger_root = self.tmp / "ledgers"
        write_ledger(ledger_root)
        # The benchmark source too: a temp runs root.
        self.run_roots = {C.SOURCE_AUTO_BUILD: ledger_root,
                          C.SOURCE_BENCHMARK: write_two_attempts(self.tmp / "runs")}

    def test_every_builtin_source_conforms(self) -> None:
        _register.register_all()
        builtins = set(ar.list_source_ids()) - set(ar.entry_point_ids(ar.KIND_SOURCE))
        self.assertEqual(set(self.roots) | set(self.run_roots), builtins,
                         "every built-in source needs a fixture here")
        for source_id, root in sorted(self.roots.items()):
            with self.subTest(source=source_id):
                summary = assert_source_conforms(get_source(source_id), root)
                self.assertGreaterEqual(summary["agent_records"], 1)
                self.assertGreater(summary["steps"], 0)
        for source_id, root in sorted(self.run_roots.items()):
            with self.subTest(source=source_id):
                summary = assert_source_conforms(get_source(source_id), root)
                self.assertGreaterEqual(summary["runs"], 1)


_PLUGIN_MODULE = "oot_sa_plugin"
_PLUGIN_SOURCE_ID = "oot-native"
_PLUGIN_CODE = textwrap.dedent(f'''
    from session_analytics.tests.test_contract_sources import NativeSource

    class PluginSource(NativeSource):
        source_id = "{_PLUGIN_SOURCE_ID}"
''')


class PluginSiteCase(TempCase):
    def setUp(self) -> None:
        super().setUp()
        self.site = self.tmp / "site"
        self.site.mkdir()
        (self.site / f"{_PLUGIN_MODULE}.py").write_text(_PLUGIN_CODE, encoding="utf-8")
        write_dist_info(self.site, _PLUGIN_MODULE, {
            ar.GROUP_SOURCES: [f"{_PLUGIN_SOURCE_ID} = {_PLUGIN_MODULE}:PluginSource"],
        })
        sys.path.insert(0, str(self.site))
        importlib.invalidate_caches()
        self.addCleanup(self._unload)
        self.data = self.tmp / "data"
        self.data.mkdir()
        write_events(self.data, "run-1", ['{"event": "start"}', '{"event": "end"}'])

    def _unload(self) -> None:
        sys.path.remove(str(self.site))
        sys.modules.pop(_PLUGIN_MODULE, None)
        importlib.invalidate_caches()
        _register.unregister_all_for_tests()


class TestOutOfTreeSource(PluginSiteCase):
    def test_it_registers_lists_and_ingests(self) -> None:
        _register.unregister_all_for_tests()
        _register.register_all()
        self.assertIn(_PLUGIN_SOURCE_ID, [s["source_id"] for s in ar.list_sources()])
        self.assertIn(_PLUGIN_SOURCE_ID, list_adapter_ids())
        self.assertEqual(ar.entry_point_ids(ar.KIND_SOURCE), [_PLUGIN_SOURCE_ID])

        stats = ingest(dsn=self.dsn, copilots=[_PLUGIN_SOURCE_ID], root=self.data)
        self.assertEqual(stats.sessions_ingested, 1)
        self.assertEqual(stats.records_skipped, 0)
        self.assertEqual(session_rows(self.dsn), [(_PLUGIN_SOURCE_ID, "run-1", 2)])

    def test_register_py_does_not_name_it(self) -> None:
        self.assertNotIn(_PLUGIN_SOURCE_ID,
                         Path(_register.__file__).read_text(encoding="utf-8"))
        self.assertNotIn(_PLUGIN_MODULE, Path(_register.__file__).read_text(encoding="utf-8"))

    def test_a_broken_entry_point_does_not_stop_the_others(self) -> None:
        write_dist_info(self.site, _PLUGIN_MODULE, {
            ar.GROUP_SOURCES: [
                "broken-native = no_such_module_for_sa_tests:Missing",
                f"{_PLUGIN_SOURCE_ID} = {_PLUGIN_MODULE}:PluginSource",
            ],
        })
        importlib.invalidate_caches()
        _register.unregister_all_for_tests()
        with self.assertLogs(ar.__name__, level="WARNING"):
            _register.register_all()
        self.assertIn(_PLUGIN_SOURCE_ID, list_adapter_ids())
        self.assertIn(C.COPILOT_CLAUDE_CODE, list_adapter_ids())
        self.assertEqual([e["name"] for e in ar.entry_point_errors()], ["broken-native"])

    def test_a_failed_registration_fails_the_same_way_again(self) -> None:
        write_dist_info(self.site, "clash_sa_plugin", {
            ar.GROUP_SOURCES: [f"{C.COPILOT_CLAUDE_CODE} = {_PLUGIN_MODULE}:PluginSource"],
        })
        importlib.invalidate_caches()
        _register.unregister_all_for_tests()
        messages = []
        for _ in range(2):
            with self.assertRaises(ar.DuplicateRegistrationError) as caught:
                _register.register_all()
            messages.append(str(caught.exception))
        self.assertEqual(messages[0], messages[1])
        self.assertIn(f"{_PLUGIN_MODULE}:PluginSource", messages[0])
        self.assertIn("distribution clash_sa_plugin", messages[0])


_UNUSABLE_CODE = textwrap.dedent('''
    from session_analytics.tests.test_contract_sources import NativeSource

    def raising_factory():
        raise RuntimeError("MESSAGE-THAT-MUST-NOT-BE-LOGGED")

    def exiting_factory():
        raise SystemExit(7)

    class NoCapabilitiesSource(NativeSource):
        source_id = "no-caps-sa"
        capabilities = None

    class OtherIdSource(NativeSource):
        source_id = "declares-another-sa"
''')
_UNUSABLE = {"raises-sa": "RuntimeError", "no-caps-sa": "TypeError", "other-id-sa": "ValueError",
             "exits-sa": "SystemExit"}


class TestUnusableEntryPointSources(PluginSiteCase):
    """An entry-point source that loads but cannot be used must not break
    `list` or `ingest`; a built-in with the same defect still raises."""

    def setUp(self) -> None:
        super().setUp()
        (self.site / "unusable_sa_plugin.py").write_text(_UNUSABLE_CODE, encoding="utf-8")
        write_dist_info(self.site, "unusable_sa_plugin", {
            ar.GROUP_SOURCES: [
                "raises-sa = unusable_sa_plugin:raising_factory",
                "no-caps-sa = unusable_sa_plugin:NoCapabilitiesSource",
                "other-id-sa = unusable_sa_plugin:OtherIdSource",
                "exits-sa = unusable_sa_plugin:exiting_factory",
            ],
        })
        importlib.invalidate_caches()
        self.addCleanup(sys.modules.pop, "unusable_sa_plugin", None)
        _register.unregister_all_for_tests()
        _register.register_all()

    def test_list_shows_the_others_and_the_unusable_ones_with_their_reason(self) -> None:
        buf = io.StringIO()
        with self.assertLogs(ar.__name__, level="WARNING") as logs, \
                redirect_stdout(buf), redirect_stderr(io.StringIO()):
            code = main(["list"])
        self.assertEqual(code, C.EXIT_OK)
        by_id = {s["source_id"]: s for s in json.loads(buf.getvalue())["sources"]}
        self.assertTrue({*_BUILTIN_CLASSES, _PLUGIN_SOURCE_ID} <= set(by_id))
        self.assertIn("capabilities", by_id[_PLUGIN_SOURCE_ID])
        for source_id, reason in _UNUSABLE.items():
            self.assertEqual(by_id[source_id], {"source_id": source_id, "available": False,
                                                "reason": reason})
            self.assertEqual([e["error"] for e in ar.entry_point_errors() if e["name"] == source_id],
                             [reason])
        self.assertNotIn("MESSAGE-THAT-MUST-NOT-BE-LOGGED", "\n".join(logs.output))

    def test_naming_an_unusable_source_is_an_error_not_a_skip(self) -> None:
        with self.assertLogs(ar.__name__, level="WARNING"), self.assertRaises(UnknownAdapterError) as caught:
            ingest(dsn=self.dsn, copilots=[*_UNUSABLE, _PLUGIN_SOURCE_ID], root=self.data)
        self.assertEqual(str(caught.exception).count("\n"), 0)
        self.assertNotIn("MESSAGE-THAT-MUST-NOT-BE-LOGGED", str(caught.exception))
        self.assertEqual(session_rows(self.dsn), [])

    def test_the_cli_exits_with_a_one_line_error_naming_the_class_only(self) -> None:
        for source_id, reason in _UNUSABLE.items():
            with self.subTest(source=source_id):
                err = io.StringIO()
                with self.assertLogs(ar.__name__, level="WARNING"), \
                        redirect_stdout(io.StringIO()), redirect_stderr(err):
                    code = main(["ingest", "--db", self.dsn, "--copilot", source_id,
                                 "--root", str(self.data)])
                self.assertEqual(code, C.EXIT_USAGE)
                self.assertEqual(err.getvalue().strip().count("\n"), 0)
                self.assertIn(reason, err.getvalue())
                self.assertNotIn("MESSAGE-THAT-MUST-NOT-BE-LOGGED", err.getvalue())

    def test_ingest_with_no_selection_skips_them(self) -> None:
        empty = self.tmp / "empty-root"
        empty.mkdir()
        with self.assertLogs(ar.__name__, level="WARNING"):
            stats = ingest(dsn=self.dsn, root=self.data)
        self.assertIn(_PLUGIN_SOURCE_ID, stats.per_copilot)
        for source_id in _UNUSABLE:
            self.assertNotIn(source_id, stats.per_copilot)

    def test_archive_skips_them_without_a_traceback_or_their_message(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        with self.assertLogs(ar.__name__, level="WARNING") as logs, redirect_stdout(out), redirect_stderr(err):
            code = main(["archive", "--db", self.dsn, "--root", str(self.data)])
        self.assertEqual(code, C.EXIT_OK, err.getvalue())
        for text in (out.getvalue(), err.getvalue(), *logs.output):
            self.assertNotIn("MESSAGE-THAT-MUST-NOT-BE-LOGGED", text)
            self.assertNotIn("Traceback", text)

    def test_lineage_support_and_a_threads_backfill_treat_them_as_unsupported(self) -> None:
        from session_analytics import threads
        with self.assertLogs(ar.__name__, level="WARNING"):
            for source_id in _UNUSABLE:
                self.assertEqual(threads.lineage_support(source_id), C.LINEAGE_SUPPORT_UNSUPPORTED)
        db = Database.connect(self.dsn)
        try:
            from session_analytics.relational.db import apply_ddl
            apply_ddl(db)
            db.execute("INSERT INTO copilot_session (copilot, session_id) VALUES (?, ?)", ("raises-sa", "s1"))
            db.execute("INSERT INTO ingest_state (copilot, source_file, last_session_id) VALUES (?, ?, ?)",
                       ("raises-sa", str(self.data / "s1.events"), "s1"))
            db.commit()
        finally:
            db.close()
        err = io.StringIO()
        with self.assertLogs(ar.__name__, level="WARNING"), redirect_stdout(io.StringIO()), redirect_stderr(err):
            code = main(["threads", "--backfill", "--db", self.dsn])
        self.assertEqual(code, C.EXIT_OK, err.getvalue())
        self.assertNotIn("MESSAGE-THAT-MUST-NOT-BE-LOGGED", err.getvalue())

    def test_a_builtin_with_the_same_defects_still_fails_loudly(self) -> None:
        def boom() -> None:
            raise RuntimeError("built-in defect")
        register_source("builtin-boom", boom)
        with self.assertRaises(RuntimeError):
            ar.list_sources()
        with self.assertRaises(RuntimeError):
            ingest(dsn=self.dsn, copilots=["builtin-boom"], root=self.data)


if __name__ == "__main__":
    unittest.main()
