# Tests for `session-analytics eventlog` (#583, FR-26): the stored records
# and runs projected into an OCEL 2.0 JSON document, with the #487 outbound
# floor applied. Expected ids, times and counts are written out by hand for
# the tiny Claude fixture and a hand-built run.

from __future__ import annotations

import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from agentic_records import model as m

from session_analytics import constants as C
from session_analytics import eventlog
from session_analytics._register import register_all, unregister_all_for_tests
from session_analytics.cli import main
from session_analytics.ingest.pipeline import ingest
from session_analytics.relational.db import Database, apply_ddl
from session_analytics.relational.runs import upsert_run
from session_analytics.tests import canary as K
from session_analytics.tests.support import (
    CLAUDE_CODE_ROOT,
    RegistryResetTestCase,
    packaged_config,
)

SESSION = "sess-tiny-001"
RUN_KEY = "feat-1:att-1"
RUN_SOURCE = C.SOURCE_AUTO_BUILD
STEP_IDS = [f"claude-code:{SESSION}#{seq}" for seq in (0, 1, 3, 4, 5, 7, 8, 9)]   # the stamped steps
RUN_EVENTS = [f"auto-build:{RUN_KEY}@obs0", f"auto-build:{RUN_KEY}@obs1"]


def _run(session_native: str = SESSION) -> m.Run:
    me = m.EntityRef(m.ENTITY_RUN, RUN_SOURCE, RUN_KEY)
    step = m.EntityRef(m.ENTITY_STEP, C.COPILOT_CLAUDE_CODE, f"{session_native}#3")
    return m.Run(
        RUN_SOURCE, RUN_KEY, "auto-build",
        agents=(m.AgentSlot(m.EntityRef(m.ENTITY_AGENT_RECORD, C.COPILOT_CLAUDE_CODE, session_native), "producer", 0),),
        subjects=(m.Subject("task", "feat-1"),),
        observations=(
            m.Observation(me, "change.verdict", "approved", m.Authority.PIPELINE,
                          observed_at="2026-05-29T10:00:10Z"),
            m.Observation(step, "check.unit", True, m.Authority.CODE, observed_at="2026-05-29T10:00:11Z"),
            m.Observation(me, "finding.late", 0, m.Authority.AGENT),
        ),
    )


def _cli(argv: list) -> tuple[int, str, str]:
    unregister_all_for_tests()
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class _Case(RegistryResetTestCase):
    def setUp(self) -> None:
        super().setUp()
        register_all()
        self.tmp = Path(tempfile.mkdtemp(prefix="cct-sa-eventlog-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.dsn = f"sqlite:///{self.tmp / 'sa.db'}"
        self.out = self.tmp / "log.json"

    def open_db(self) -> Database:
        db = Database.connect(self.dsn)
        self.addCleanup(db.close)
        return db

    def run_command(self, *args: str, config=None) -> tuple[int, str, str]:
        with config or packaged_config():
            return _cli(["eventlog", "--db", self.dsn, *args])

    def document(self) -> dict:
        return json.loads(self.out.read_text(encoding="utf-8"))


class _TinyCase(_Case):
    def setUp(self) -> None:
        super().setUp()
        with packaged_config():
            ingest(dsn=self.dsn, copilots=[C.COPILOT_CLAUDE_CODE], root=CLAUDE_CODE_ROOT, full=True,
                   redaction_mode=C.REDACT_NONE)
        db = self.open_db()
        upsert_run(db, _run())
        db.commit()
        self.project_path = Path(db.query_one("SELECT project_path FROM copilot_session")[0])


class TestEventlogCommand(_TinyCase):
    def test_one_event_per_stamped_step_and_observation(self) -> None:
        code, out, err = self.run_command("--out", str(self.out))
        self.assertEqual(code, C.EXIT_OK, err)
        doc = self.document()
        self.assertEqual([e["time"] for e in doc["events"]], sorted(e["time"] for e in doc["events"]))
        self.assertEqual(sorted(e["id"] for e in doc["events"]), sorted(STEP_IDS + RUN_EVENTS))
        summary = json.loads(out)
        self.assertEqual(summary, {"events_written": 10, "events_without_time": 3,
                                   "objects_written": 4, "path": str(self.out)})
        self.assertEqual(err.strip(),
                         "eventlog: 10 events written, 3 without a time left out, 0 records and 0 runs "
                         "unreadable, 0 runs left out for naming an opted-out project")

    def test_the_document_is_valid_ocel_with_literal_content(self) -> None:
        self.run_command("--out", str(self.out))
        doc = self.document()
        self.assertEqual(sorted(doc), ["eventTypes", "events", "objectTypes", "objects", "x-provenance"])
        self.assertEqual(doc["x-provenance"], {"contract_version": "0.1.0", "projector": "default"})
        self.assertEqual([o["id"] for o in doc["objects"]], [
            f"agent_record:claude-code:{SESSION}", f"run:auto-build:{RUN_KEY}",
            f"step:claude-code:{SESSION}#3", "subject:task:feat-1"])
        self.assertEqual([t["name"] for t in doc["objectTypes"]], ["agent_record", "run", "step", "subject:task"])
        by_id = {e["id"]: e for e in doc["events"]}
        verdict = by_id[RUN_EVENTS[0]]
        self.assertEqual((verdict["type"], verdict["time"]), ("Record verdict", "2026-05-29T10:00:10Z"))
        self.assertEqual(verdict["relationships"], [
            {"objectId": f"run:auto-build:{RUN_KEY}", "qualifier": "run"},
            {"objectId": "subject:task:feat-1", "qualifier": "subject"}])
        self.assertEqual({a["name"]: a["value"] for a in verdict["attributes"]}, {
            "actor_type": "pipeline", "authority": "pipeline", "lifecycle": "instant",
            "observation": "change.verdict", "ts_basis": "observed"})
        check = by_id[RUN_EVENTS[1]]
        self.assertEqual(check["relationships"][-1],
                         {"objectId": f"step:claude-code:{SESSION}#3", "qualifier": "target"})
        result = by_id[f"claude-code:{SESSION}#3"]
        self.assertEqual((result["type"], result["time"]), ("Get command result", "2026-05-29T10:00:04Z"))
        attrs = {a["name"]: a["value"] for a in result["attributes"]}
        self.assertIs(attrs["is_error"], False)
        self.assertEqual(attrs["tool"], "bash")
        for event in doc["events"]:
            self.assertEqual(set(event), {"id", "type", "time", "attributes", "relationships"})
            for relationship in event["relationships"]:
                self.assertIn(relationship["objectId"], [o["id"] for o in doc["objects"]])

    def test_the_agent_process_keeps_the_stamped_steps_only(self) -> None:
        code, out, err = self.run_command("--out", str(self.out), "--process", "agent")
        self.assertEqual(code, C.EXIT_OK, err)
        self.assertEqual(sorted(e["id"] for e in self.document()["events"]), sorted(STEP_IDS))
        self.assertEqual(json.loads(out)["events_without_time"], 0)
        self.assertEqual(self.document()["x-provenance"]["process"], "agent")

    def test_the_run_process_keeps_the_stamped_observations(self) -> None:
        code, out, err = self.run_command("--out", str(self.out), "--process", "run")
        self.assertEqual(code, C.EXIT_OK, err)
        self.assertEqual(sorted(e["id"] for e in self.document()["events"]), RUN_EVENTS)
        self.assertEqual(json.loads(out)["objects_written"], 3)

    def test_the_same_store_gives_the_same_bytes(self) -> None:
        self.run_command("--out", str(self.out))
        first = self.out.read_bytes()
        self.run_command("--out", str(self.out))
        self.assertEqual(self.out.read_bytes(), first)

    def test_an_unknown_process_is_a_usage_error_naming_the_known_keys(self) -> None:
        code, out, err = self.run_command("--out", str(self.out), "--process", "nope")
        self.assertEqual(code, C.EXIT_USAGE)
        self.assertEqual(out, "")
        self.assertIn("unknown --process 'nope'; known: agent, run", err)
        self.assertFalse(self.out.exists())

    def test_the_out_option_is_required_and_a_directory_is_refused(self) -> None:
        with self.assertRaises(SystemExit) as raised:
            with redirect_stderr(io.StringIO()):
                self.run_command()
        self.assertEqual(raised.exception.code, C.EXIT_USAGE)
        code, _, err = self.run_command("--out", str(self.tmp))
        self.assertEqual(code, C.EXIT_USAGE)
        self.assertIn("--out must be a file path", err)

    def test_an_unreadable_record_and_run_are_counted_and_the_pass_completes(self) -> None:
        real = eventlog.load_run
        with mock.patch.object(eventlog, "load_agent_record", side_effect=RuntimeError("PRIVATE TEXT")), \
                self.assertLogs("session_analytics.eventlog", level="WARNING") as logs:
            code, out, err = self.run_command("--out", str(self.out))
        self.assertEqual(code, C.EXIT_OK, err)
        self.assertIn("1 records and 0 runs unreadable", err)
        self.assertEqual(sorted(e["id"] for e in self.document()["events"]), RUN_EVENTS)
        self.assertEqual(len(logs.records), 1)
        self.assertNotIn("PRIVATE TEXT", logs.output[0])
        self.assertIn("RuntimeError", logs.output[0])
        with mock.patch.object(eventlog, "load_run", side_effect=RuntimeError("PRIVATE TEXT")):
            code, _, err = self.run_command("--out", str(self.out))
        self.assertEqual(code, C.EXIT_OK, err)
        self.assertIn("0 records and 1 runs unreadable", err)
        self.assertEqual(sorted(e["id"] for e in self.document()["events"]), sorted(STEP_IDS))
        self.assertIs(real, eventlog.load_run)

    def test_the_command_failure_names_only_the_exception_class(self) -> None:
        with mock.patch.object(eventlog, "export_eventlog", side_effect=RuntimeError("PRIVATE TEXT")):
            code, _, err = self.run_command("--out", str(self.out))
        self.assertEqual(code, C.EXIT_RUNTIME)
        self.assertEqual(err.strip(), "error: eventlog failed (RuntimeError)")

    def test_an_empty_store_writes_an_empty_valid_document(self) -> None:
        empty = Path(tempfile.mkdtemp(prefix="cct-sa-eventlog-empty-"))
        self.addCleanup(shutil.rmtree, empty, True)
        self.dsn = f"sqlite:///{empty / 'sa.db'}"
        db = self.open_db()
        apply_ddl(db)
        db.commit()
        code, out, err = self.run_command("--out", str(self.out))
        self.assertEqual(code, C.EXIT_OK, err)
        self.assertEqual(json.loads(out)["events_written"], 0)
        self.assertEqual(self.document()["events"], [])


class TestEventlogPrivacyFloor(_Case):
    """The canary corpus: a canary in a prompt, a code fence, a tool input and
    a tool output, stored under ``code``."""

    def setUp(self) -> None:
        super().setUp()
        source, self.project = self.enterContext(K.corpus())
        with K.user_config(K.config_for(self.project, project_mode=C.REDACT_CODE)):
            self.sid = K.ingest_corpus(self.dsn, source)
        db = self.open_db()
        upsert_run(db, _run("sess-canary-001"))
        db.commit()

    def command(self, config_data: dict) -> tuple[int, str, str]:
        return self.run_command("--out", str(self.out), config=K.user_config(config_data))

    def test_the_whole_output_file_carries_no_canary_and_no_project_path(self) -> None:
        code, _, err = self.command(K.config_for(self.project, project_mode=C.REDACT_CODE))
        self.assertEqual(code, C.EXIT_OK, err)
        text = self.out.read_text(encoding="utf-8")
        self.assertIn("agent_record:claude-code:sess-canary-001", text)    # the run is not vacuous
        self.assertGreater(len(self.document()["events"]), 3)
        self.assertEqual(K.present(text), [])
        self.assertNotIn(str(self.project), text)
        self.assertNotIn(str(self.project.parent), text)

    def test_a_tightened_project_still_leaves_no_canary(self) -> None:
        code, _, err = self.command(K.config_for(self.project, project_mode=C.REDACT_METADATA_ONLY))
        self.assertEqual(code, C.EXIT_OK, err)
        text = self.out.read_text(encoding="utf-8")
        self.assertIn("sess-canary-001", text)
        self.assertEqual(K.present(text), [])

    def test_a_project_now_ingest_off_contributes_no_event_and_no_object(self) -> None:
        code, out, err = self.command(K.config_for(self.project, ingest_off=True))
        self.assertEqual(code, C.EXIT_OK, err)
        doc = self.document()
        self.assertEqual([e["id"] for e in doc["events"]], [RUN_EVENTS[0]])
        self.assertEqual([o["id"] for o in doc["objects"]], [f"run:auto-build:{RUN_KEY}", "subject:task:feat-1"])
        text = self.out.read_text(encoding="utf-8")
        self.assertNotIn("sess-canary-001", text)          # no record object, no agent slot, no step target
        self.assertEqual(K.present(text), [])
        self.assertEqual(json.loads(out)["events_written"], 1)

    def test_a_run_whose_key_names_an_opted_out_project_is_left_out(self) -> None:
        db = self.open_db()
        upsert_run(db, m.Run(C.SOURCE_BENCHMARK, f"{self.project}/attempt-1", "bench", agents=(),
                             observations=(m.Observation(
                                 m.EntityRef(m.ENTITY_RUN, C.SOURCE_BENCHMARK, f"{self.project}/attempt-1"),
                                 "check.x", 1, m.Authority.PIPELINE, observed_at="2026-05-29T10:00:12Z"),)))
        db.commit()
        code, _, err = self.command(K.config_for(self.project, ingest_off=True))
        self.assertEqual(code, C.EXIT_OK, err)
        self.assertIn("1 runs left out for naming an opted-out project", err)
        self.assertNotIn(str(self.project), self.out.read_text(encoding="utf-8"))
        code, _, err = self.command(K.config_for(self.project, project_mode=C.REDACT_CODE))
        self.assertIn("0 runs left out", err)
        self.assertIn(f"{self.project}/attempt-1", self.out.read_text(encoding="utf-8"))   # a benchmark key leaves as it is


if __name__ == "__main__":
    unittest.main()
