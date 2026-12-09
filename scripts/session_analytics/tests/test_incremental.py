# Incremental-ingest gating: unchanged sessions are skipped on re-run.

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from session_analytics import _register
from session_analytics import constants as C
from session_analytics.adapters import claude_code
from session_analytics import archive as arch
from session_analytics.config import ENV_HARNESS_STAMPS, ProjectIdRule, ProjectOverride
from session_analytics.ingest import incremental
from session_analytics.ingest.pipeline import ingest
from session_analytics.relational.db import Database

from session_analytics.tests.support import CLAUDE_CODE_ROOT, RegistryResetTestCase, packaged_config
from session_analytics.tests.test_adapter_pi import _rec, _write_project


class TestIncremental(RegistryResetTestCase):
    def setUp(self) -> None:
        super().setUp()
        claude_code.register()

    def test_second_incremental_run_skips_unchanged(self) -> None:
        dsn = self.sqlite_dsn()
        s1 = ingest(
            dsn=dsn, copilots=[C.COPILOT_CLAUDE_CODE], root=CLAUDE_CODE_ROOT, full=False
        )
        self.assertEqual(s1.sessions_ingested, 1)
        self.assertEqual(s1.sessions_skipped, 0)

        s2 = ingest(
            dsn=dsn, copilots=[C.COPILOT_CLAUDE_CODE], root=CLAUDE_CODE_ROOT, full=False
        )
        self.assertEqual(s2.sessions_ingested, 0)
        self.assertEqual(s2.sessions_skipped, 1)


SECOND_ID = "sess_00000000-0000-4000-8000-000000000001"
THIRD_ID = "sess_00000000-0000-4000-8000-000000000002"
FIRST_PASS_EPOCH = 1_000_000_000.0
LATER_EPOCH = 2_000_000_000.0


def _session_stream(session_id: str) -> list[str]:
    """SYNTHETIC: one short Kiro stream-json session (not a recorded capture)."""
    return [
        json.dumps({"type": "runStarted", "data": {"engine": "v3"}}),
        json.dumps({"type": "sandboxStatus", "data": {"sessionId": session_id, "status": "disabled"}}),
        json.dumps({"type": "runFinished", "data": {"sessionId": session_id, "status": "success"}}),
    ]


class TestRefsSharingAFile(RegistryResetTestCase):
    """One ref per SESSION, two refs naming one file: the gate decides per
    ref, so recording one never makes the other look unchanged (a second
    session appended to a stream file was ingested only by --full)."""

    def setUp(self) -> None:
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.dsn = f"sqlite:///{self.tmp / 'sa.db'}"
        context = packaged_config({ENV_HARNESS_STAMPS: str(self.tmp / "no-stamps.jsonl")})
        context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        _register.register_all()

    def _sessions(self) -> list[str]:
        db = Database.connect(self.dsn)
        try:
            return sorted(r[0] for r in db.query("SELECT session_id FROM copilot_session"))
        finally:
            db.close()

    def _state_keys(self) -> list[str]:
        db = Database.connect(self.dsn)
        try:
            return sorted(r[0] for r in db.query("SELECT source_file FROM ingest_state"))
        finally:
            db.close()

    def _stream_file(self, ids: list[str], epoch: float) -> Path:
        path = self.tmp / "events.jsonl"
        path.write_text("\n".join(line for sid in ids for line in _session_stream(sid)) + "\n",
                        encoding="utf-8")
        os.utime(path, (epoch, epoch))
        return path

    def _kiro(self, **kwargs: object):
        return ingest(dsn=self.dsn, copilots=[C.SOURCE_KIRO_STREAM_JSON], root=self.tmp, **kwargs)

    def test_two_sessions_in_one_file_are_both_ingested_in_one_pass(self) -> None:
        self._stream_file([SECOND_ID, THIRD_ID], FIRST_PASS_EPOCH)
        first = self._kiro()
        self.assertEqual((first.sessions_ingested, first.sessions_skipped), (2, 0))
        self.assertEqual(self._sessions(), [SECOND_ID, THIRD_ID])

    def test_a_second_pass_skips_both(self) -> None:
        self._stream_file([SECOND_ID, THIRD_ID], FIRST_PASS_EPOCH)
        self._kiro()
        again = self._kiro()
        self.assertEqual((again.sessions_ingested, again.sessions_skipped), (0, 2))

    def test_an_appended_session_is_ingested_and_the_changed_file_re_reads_its_others(self) -> None:
        path = self._stream_file([SECOND_ID, THIRD_ID], FIRST_PASS_EPOCH)
        self._kiro()
        appended = "\n".join(_session_stream("sess_00000000-0000-4000-8000-000000000003")) + "\n"
        with path.open("a", encoding="utf-8") as fh:
            fh.write(appended)
        os.utime(path, (LATER_EPOCH, LATER_EPOCH))
        after = self._kiro()
        # The gate sees files: the file changed, so each session in it is a
        # changed ref; the new one is stored for the first time.
        self.assertEqual((after.sessions_ingested, after.sessions_skipped), (3, 0))
        self.assertEqual(len(self._sessions()), 3)
        settled = self._kiro()
        self.assertEqual((settled.sessions_ingested, settled.sessions_skipped), (0, 3))

    def test_a_ref_alone_in_its_file_is_keyed_by_the_path_as_before(self) -> None:
        self._stream_file([SECOND_ID], FIRST_PASS_EPOCH)
        self._kiro()
        self.assertEqual(self._state_keys(), [str(self.tmp / "events.jsonl")])
        self.assertEqual(self._kiro().sessions_skipped, 1)

    def test_refs_sharing_a_file_are_keyed_by_path_and_session(self) -> None:
        path = self._stream_file([SECOND_ID, THIRD_ID], FIRST_PASS_EPOCH)
        self._kiro()
        self.assertEqual(self._state_keys(), sorted(
            f"{path}{incremental.REF_KEY_SEP}{sid}" for sid in (SECOND_ID, THIRD_ID)))

    def test_the_archive_walk_gates_per_session_as_ingest_does(self) -> None:
        workspace = "/work/shared-file-project"

        def session(sid: str) -> list[str]:
            return [
                json.dumps({"type": "runStarted", "data": {"engine": "v3"}}),
                json.dumps({"type": "sessionUpdate", "data": {"sessionId": sid, "update": {
                    "sessionUpdate": "session_info_update", "_meta": {"kiro": {
                        "kind": "pending_interaction", "pendingInteraction": {
                            "toolCallId": "c", "_meta": {"kiro": {"consent": {"workspaceRoot": workspace}}}}}}}}}),
                json.dumps({"type": "sessionUpdate", "data": {"sessionId": sid, "update": {
                    "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": f"said {sid}"}}}}),
                json.dumps({"type": "runFinished", "data": {"sessionId": sid, "status": "success"}}),
            ]

        path = self.tmp / "events.jsonl"
        path.write_text("\n".join(line for sid in (SECOND_ID, THIRD_ID) for line in session(sid)) + "\n",
                        encoding="utf-8")
        os.utime(path, (FIRST_PASS_EPOCH, FIRST_PASS_EPOCH))
        options = {
            "project_id_rules": (ProjectIdRule(match=workspace, id="shared"),),
            "projects": {"shared": ProjectOverride(trace_archive=True)},
        }
        ingest(dsn=self.dsn, copilots=[C.SOURCE_KIRO_STREAM_JSON], root=self.tmp, **options)

        def run(**kwargs: object) -> arch.ArchiveStats:
            return arch.archive(dsn=self.dsn, copilots=[C.SOURCE_KIRO_STREAM_JSON], root=self.tmp,
                                redaction_mode=C.REDACT_NONE, **options, **kwargs)

        first = run()
        self.assertEqual((first.sessions_scanned, first.sessions_archived, first.sessions_skipped_unchanged),
                         (2, 2, 0))
        again = run()
        self.assertEqual((again.sessions_archived, again.sessions_skipped_unchanged), (0, 2))

    def test_pi_sessions_sharing_a_file_are_each_ingested_once(self) -> None:
        proj = _write_project(self.tmp / "proj", [_rec("w1", parent="p-1"), _rec("w2", parent="p-2")])
        analytics = proj / ".cct" / "worker-analytics.jsonl"
        os.utime(analytics, (FIRST_PASS_EPOCH, FIRST_PASS_EPOCH))

        def run() -> object:
            return ingest(dsn=self.dsn, copilots=[C.COPILOT_PI], root=self.tmp / "proj",
                          heartbeat_cwd=self.tmp)

        first = run()
        self.assertEqual((first.sessions_ingested, first.sessions_skipped), (2, 0))
        again = run()
        self.assertEqual((again.sessions_ingested, again.sessions_skipped), (0, 2))
        self.assertEqual(self._sessions(), ["p-1", "p-2"])


if __name__ == "__main__":
    unittest.main()
