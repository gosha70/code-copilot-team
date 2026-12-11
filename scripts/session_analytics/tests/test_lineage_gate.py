# Lineage is gated on Capabilities.turn_identity (rule 5, defect 1 of
# #583): lineage_support answers native only for a declared True, ingest
# runs detection only for such a record, and a transcript line that is
# not a JSON object is skipped, never raised (FR-11, FR-12).

from __future__ import annotations

import json
import unittest
from unittest import mock

from session_analytics import _register, threads
from session_analytics import constants as C
from session_analytics.ingest.pipeline import ingest
from session_analytics.registry import register_source
from session_analytics.tests.support import CLAUDE_CODE_ROOT
from session_analytics.tests.test_contract_sources import (
    NativeSource,
    TempCase,
    capabilities,
    session_rows,
    write_events,
)


class NoneSource(NativeSource):
    source_id = "native-none"
    capabilities = capabilities(prompt=True, turn_identity=None)


class FalseSource(NativeSource):
    source_id = "native-false"
    capabilities = capabilities(prompt=True, turn_identity=False)


class TrueSource(NativeSource):
    source_id = "native-true"
    capabilities = capabilities(prompt=True, turn_identity=True)


def _register_natives() -> None:
    _register.register_all()
    for cls in (NoneSource, FalseSource, TrueSource):
        register_source(cls.source_id, cls)


class TestLineageSupport(TempCase):
    def test_builtins(self) -> None:
        self.assertEqual(threads.lineage_support(C.COPILOT_CLAUDE_CODE), C.LINEAGE_SUPPORT_NATIVE)
        self.assertEqual(threads.lineage_support(C.COPILOT_AIDER), C.LINEAGE_SUPPORT_UNSUPPORTED)
        self.assertEqual(threads.lineage_support(C.COPILOT_PI), C.LINEAGE_SUPPORT_UNSUPPORTED)

    def test_registered_sources_by_declared_value(self) -> None:
        _register_natives()
        self.assertEqual(threads.lineage_support(NoneSource.source_id),
                         C.LINEAGE_SUPPORT_UNSUPPORTED, "unknown is not a capability")
        self.assertEqual(threads.lineage_support(FalseSource.source_id),
                         C.LINEAGE_SUPPORT_UNSUPPORTED)
        self.assertEqual(threads.lineage_support(TrueSource.source_id),
                         C.LINEAGE_SUPPORT_NATIVE)

    def test_unknown_id_is_unsupported(self) -> None:
        self.assertEqual(threads.lineage_support("no-such-copilot"),
                         C.LINEAGE_SUPPORT_UNSUPPORTED)


class TestLineageGate(TempCase):
    def _spy(self) -> mock.MagicMock:
        patcher = mock.patch.object(threads, "detect_for_session")
        spy = patcher.start()
        self.addCleanup(patcher.stop)
        return spy

    def test_the_claude_fixture_runs_detection(self) -> None:
        _register.register_all()
        spy = self._spy()
        stats = ingest(dsn=self.dsn, copilots=[C.COPILOT_CLAUDE_CODE], root=CLAUDE_CODE_ROOT)
        self.assertEqual(stats.sessions_ingested, 1)
        self.assertEqual(spy.call_count, 1)
        self.assertEqual(spy.call_args.kwargs["copilot"], C.COPILOT_CLAUDE_CODE)

    def test_a_source_without_turn_identity_never_runs_detection(self) -> None:
        _register_natives()
        write_events(self.tmp, "s1", ['{"event": "x"}'])
        spy = self._spy()
        for cls in (NoneSource, FalseSource):
            with self.subTest(source=cls.source_id):
                stats = ingest(dsn=self.dsn, copilots=[cls.source_id], root=self.tmp)
                self.assertEqual(stats.sessions_ingested, 1)
        spy.assert_not_called()

    def test_backfill_skips_sources_without_turn_identity(self) -> None:
        _register_natives()
        write_events(self.tmp, "s1", ['{"type": "user", "uuid": "u1", "message": {}}'])
        ingest(dsn=self.dsn, copilots=[FalseSource.source_id], root=self.tmp)
        from session_analytics.relational.db import Database

        db = Database.connect(self.dsn)
        try:
            loader = mock.Mock(return_value=frozenset())
            stats = threads.backfill(db, uuid_loader=loader)
        finally:
            db.close()
        self.assertEqual(stats["known_sources"], 0)
        loader.assert_not_called()


class TestNonObjectLines(TempCase):
    def test_uuids_from_transcript_skips_non_objects(self) -> None:
        path = self.tmp / "t.jsonl"
        turn = {"type": "user", "uuid": "u-1", "message": {"role": "user", "content": "x"}}
        path.write_text("\n".join(['"a string"', "[1, 2]", "42", "null", json.dumps(turn)]) + "\n",
                        encoding="utf-8")
        self.assertEqual(threads.uuids_from_transcript(path), frozenset({"u-1"}))

    def test_ingesting_a_non_claude_source_with_a_string_line_is_quiet(self) -> None:
        _register_natives()
        write_events(self.tmp, "prompt", ['"just a string"'])
        with self.assertNoLogs("session_analytics", level="WARNING"):
            stats = ingest(dsn=self.dsn, copilots=[FalseSource.source_id], root=self.tmp)
        self.assertEqual(stats.sessions_ingested, 1)
        self.assertEqual(session_rows(self.dsn), [(FalseSource.source_id, "prompt", 2)])

    def test_detection_over_a_string_line_is_quiet_too(self) -> None:
        """Even a source that declares turn identity cannot make a string
        line raise: detection reads it and skips it."""
        _register_natives()
        write_events(self.tmp, "prompt", ['"just a string"'])
        with self.assertNoLogs("session_analytics", level="WARNING"):
            stats = ingest(dsn=self.dsn, copilots=[TrueSource.source_id], root=self.tmp)
        self.assertEqual(stats.sessions_ingested, 1)


if __name__ == "__main__":
    unittest.main()
