# Session Analytics stores every step of a record (#583, FR-13..FR-15):
# agent_record and agent_step rows written at ingest, the Studio rule
# deciding what becomes a turn, a tool result whose outcome was not
# reported kept with is_error NULL (defect 2), schema 15 refusing an older
# store, and redaction applied to steps before the write with capabilities
# recomputed after it (rule 7). Every store is a temp SQLite file.

from __future__ import annotations

import contextlib
import dataclasses
import io
import itertools
import json
import re
import sqlite3
import tempfile
import unittest
from pathlib import Path
from typing import Any, Optional
from unittest import mock

from agentic_records import compat
from agentic_records.model import (
    CONTRACT_VERSION,
    ActorType,
    AgentRecord,
    ArtifactRef,
    Capabilities,
    Driver,
    EntityRef,
    HarnessStamp,
    Kind,
    LineageRef,
    Run,
    Step,
    StepType,
    TimeBasis,
    Usage,
)
from agentic_records.protocols import RecordRef

from session_analytics import _register
from session_analytics import cli
from session_analytics import constants as C
from session_analytics.config import ProjectIdRule, ProjectOverride
from session_analytics.ingest import redaction
from session_analytics.ingest.pipeline import ingest
from session_analytics.mcp import tools
from session_analytics.registry import register_source
from session_analytics.relational import db as dbmod
from session_analytics.relational.db import Database
from session_analytics.relational.records import iter_session_refs, load_agent_record
from session_analytics.tests.test_contract_sources import (
    NATIVE_SUFFIX,
    TempCase,
    write_events,
)

_CAPABILITY_FIELDS = [f.name for f in dataclasses.fields(Capabilities)]
ALL_TRUE = Capabilities(**dict.fromkeys(_CAPABILITY_FIELDS, True))
KIND_BASIS = "a test source states it was run headless"
TS_0 = "2026-12-07T10:00:00Z"
TS_1 = "2026-12-07T10:00:03Z"

# Text that only a step type the Studio rule leaves out carries.
HIDDEN_TEXT = {
    StepType.THOUGHT: "hidden-thought-text",
    StepType.PERMISSION: "hidden-permission-text",
    StepType.DELEGATION: "hidden-delegation-text",
    StepType.LIFECYCLE: "hidden-lifecycle-text",
    StepType.ERROR: "hidden-error-text",
}
HIDDEN_COST_UNIT = "hidden-cost-unit"

# One step of every StepType.
ALL_STEPS = (
    Step(0, StepType.PROMPT, ActorType.HUMAN, ts=TS_0, ts_basis=TimeBasis.OBSERVED,
         text="List the files."),
    Step(1, StepType.THOUGHT, ActorType.MODEL_CALL, text=HIDDEN_TEXT[StepType.THOUGHT]),
    Step(2, StepType.MESSAGE, ActorType.AGENT, text="Running ls."),
    Step(3, StepType.TOOL_CALL, ActorType.AGENT, tool_name_raw="execute_bash", call_id="c1",
         input={"command": "ls"}, parent_seq=2),
    Step(4, StepType.PERMISSION, ActorType.HUMAN, call_id="c1",
         text=HIDDEN_TEXT[StepType.PERMISSION]),
    Step(5, StepType.TOOL_RESULT, ActorType.AGENT, ts=TS_1, ts_basis=TimeBasis.RUNNER,
         call_id="c1", output="a.txt", exit_status=0, is_error=False, duration_ms=12,
         parent_seq=3),
    Step(6, StepType.DELEGATION, ActorType.AGENT, text=HIDDEN_TEXT[StepType.DELEGATION]),
    Step(7, StepType.HUMAN_INPUT, ActorType.HUMAN, text="Thanks."),
    Step(8, StepType.USAGE, ActorType.SCRIPT,
         usage=Usage(cost=0.5, cost_unit=HIDDEN_COST_UNIT)),
    Step(9, StepType.LIFECYCLE, ActorType.SCRIPT, text=HIDDEN_TEXT[StepType.LIFECYCLE],
         attributes={"event": "turn_end"}),
    Step(10, StepType.ERROR, ActorType.AGENT, text=HIDDEN_TEXT[StepType.ERROR]),
)

RECORD_FIELDS = dict(
    role="producer",
    agent="kiro_default",
    effort="high",
    engine="v3",
    status="Success!",
    stop_reason="end_turn",
    run_key="feature:1",
    usage=Usage(cost=0.1641288135986733, cost_unit="credits"),
    harness=HarnessStamp(harness_id="other-harness", version="9.9"),
    artifacts=(ArtifactRef("events", path="/runs/1/events.jsonl"),),
    lineage=(LineageRef("resumed_from", EntityRef("agent_record", "x", "y"), "test", "exact"),),
    attributes={"note": "kept", "count": 2, "compat.legacy": "not stored"},
)

# Defect 2: a completed read with output and no exit status, a completed
# write with no output, and a failed call.
OUTCOME_STEPS = (
    Step(0, StepType.PROMPT, ActorType.HUMAN, text="Edit the file."),
    Step(1, StepType.MESSAGE, ActorType.AGENT, text="Working."),
    Step(2, StepType.TOOL_CALL, ActorType.AGENT, tool_name_raw="read", call_id="r",
         input={"path": "a.txt"}, parent_seq=1),
    Step(3, StepType.TOOL_RESULT, ActorType.AGENT, call_id="r", output="contents",
         parent_seq=2),
    Step(4, StepType.TOOL_CALL, ActorType.AGENT, tool_name_raw="write", call_id="w",
         input={"path": "b.txt", "content": "x"}, parent_seq=1),
    Step(5, StepType.TOOL_RESULT, ActorType.AGENT, call_id="w", parent_seq=4),
    Step(6, StepType.TOOL_CALL, ActorType.AGENT, tool_name_raw="execute_bash", call_id="e",
         input={"command": "false"}, parent_seq=1),
    Step(7, StepType.TOOL_RESULT, ActorType.AGENT, call_id="e", output="boom",
         exit_status=1, is_error=True, parent_seq=6),
)

_ids = itertools.count()


class StepSource:
    """A native RecordSource yielding one fixed record per ``*.events``
    file; each test registers a subclass with its own steps."""

    source_id = "steps-test"
    contract_version = CONTRACT_VERSION
    capabilities: Capabilities = ALL_TRUE
    steps: tuple[Step, ...] = ()
    fields: dict[str, Any] = {}

    def discover(self, root: Optional[Path], *, since: Optional[str] = None) -> list[RecordRef]:
        if root is None:
            return []
        return [
            RecordRef(source_id=self.source_id, native_id=path.stem, source_files=(path,),
                      latest_mtime=path.stat().st_mtime)
            for path in sorted(Path(root).glob(f"*{NATIVE_SUFFIX}"))
        ]

    def load(self, ref: RecordRef) -> list[Any]:
        return [self.record(ref.native_id, str(ref.source_files[0]))]

    def record(self, native_id: str, path: str) -> AgentRecord:
        return AgentRecord(
            source_id=self.source_id,
            native_id=native_id,
            kind=Kind.HEADLESS,
            kind_basis=KIND_BASIS,
            driver=Driver.AUTOMATION,
            capabilities=self.capabilities,
            steps=self.steps,
            project=str(Path(path).parent),
            source_files=(path,),
            **self.fields,
        )


class StepCase(TempCase):
    def setUp(self) -> None:
        super().setUp()
        _register.register_all()
        write_events(self.tmp, "s1", ["{}"])

    def register(self, steps: tuple[Step, ...], *, caps: Capabilities = ALL_TRUE,
                 **fields: Any) -> type:
        source = type("Source", (StepSource,), {
            "source_id": f"steps-test-{next(_ids)}",
            "steps": steps,
            "capabilities": caps,
            "fields": fields,
        })
        register_source(source.source_id, source)
        return source

    def ingest_source(self, source: type, mode: str = C.REDACT_NONE) -> int:
        stats = ingest(dsn=self.dsn, copilots=[source.source_id], root=self.tmp,
                       redaction_mode=mode, full=True)
        self.assertEqual(stats.sessions_ingested, 1)
        return int(self.query("SELECT id FROM copilot_session WHERE copilot = ?",
                              (source.source_id,))[0][0])

    def ingest_steps(self, steps: tuple[Step, ...], mode: str = C.REDACT_NONE,
                     **kwargs: Any) -> int:
        return self.ingest_source(self.register(steps, **kwargs), mode)

    def query(self, sql: str, params: tuple = ()) -> list[tuple]:
        db = Database.connect(self.dsn)
        try:
            return [tuple(r) for r in db.query(sql, params)]
        finally:
            db.close()

    def with_db(self, fn: Any) -> Any:
        db = Database.connect(self.dsn)
        try:
            return fn(db)
        finally:
            db.close()


class TestStepStore(StepCase):
    def test_one_row_per_step_of_every_type(self) -> None:
        sid = self.ingest_steps(ALL_STEPS)
        rows = self.query(
            "SELECT seq, step_type, actor, ts, ts_basis, parent_seq FROM agent_step "
            "WHERE session_ref = ? ORDER BY seq", (sid,))
        self.assertEqual(rows, [
            (s.seq, s.type.value, s.actor.value, s.ts, s.ts_basis.value, s.parent_seq)
            for s in ALL_STEPS
        ])
        self.assertEqual({r[1] for r in rows}, {t.value for t in StepType})

    def test_record_row_keeps_the_source_words(self) -> None:
        sid = self.ingest_steps(ALL_STEPS, **RECORD_FIELDS)
        rows = self.query(
            "SELECT kind, kind_basis, driver, role, agent, effort, engine, status, "
            "stop_reason, run_key, usage_json, harness_json, artifacts_json, lineage_json, "
            "attributes_json FROM agent_record WHERE session_ref = ?", (sid,))
        self.assertEqual(len(rows), 1)
        (kind, basis, driver, role, agent, effort, engine, status, stop, run_key,
         usage, harness, artifacts, lineage, attributes) = rows[0]
        self.assertEqual((kind, basis, driver), ("headless", KIND_BASIS, "automation"))
        self.assertEqual((role, agent, effort, engine, status, stop, run_key),
                         ("producer", "kiro_default", "high", "v3", "Success!", "end_turn",
                          "feature:1"))
        self.assertEqual(json.loads(usage)["cost_unit"], "credits")
        self.assertEqual(json.loads(harness)["harness_id"], "other-harness")
        self.assertEqual(json.loads(artifacts)[0]["path"], "/runs/1/events.jsonl")
        self.assertEqual(json.loads(lineage)[0]["relation"], "resumed_from")
        self.assertEqual(json.loads(attributes), {"note": "kept", "count": 2},
                         "compat. attributes are not stored")

    def test_reingest_is_idempotent(self) -> None:
        source = self.register(ALL_STEPS, **RECORD_FIELDS)
        sid = self.ingest_source(source)
        before = (self.query("SELECT * FROM agent_step ORDER BY seq"),
                  self.query("SELECT * FROM agent_record"))
        self.assertEqual(self.ingest_source(source), sid)
        after = (self.query("SELECT * FROM agent_step ORDER BY seq"),
                 self.query("SELECT * FROM agent_record"))
        self.assertEqual(len(before[0]), len(ALL_STEPS))
        self.assertEqual(len(after[1]), 1)
        strip_ids = lambda rows: [r[1:] for r in rows]  # noqa: E731 — the surrogate id moves
        self.assertEqual(strip_ids(after[0]), strip_ids(before[0]))
        self.assertEqual(after[1], before[1])

    def test_load_agent_record_reads_the_stored_record(self) -> None:
        source = self.register(ALL_STEPS, **RECORD_FIELDS)
        sid = self.ingest_source(source)
        loaded = self.with_db(lambda db: load_agent_record(db, sid))
        expected = source().record("s1", str(self.tmp / f"s1{NATIVE_SUFFIX}"))
        self.assertEqual(loaded.steps, expected.steps, "under none every step reads back")
        for name in ("source_id", "native_id", "kind", "kind_basis", "driver", "capabilities",
                     "role", "agent", "effort", "engine", "status", "stop_reason", "run_key",
                     "usage", "harness", "artifacts", "lineage", "project"):
            self.assertEqual(getattr(loaded, name), getattr(expected, name), name)
        self.assertEqual(dict(loaded.attributes), {"note": "kept", "count": 2})
        self.assertEqual(self.with_db(lambda db: list(iter_session_refs(db))), [sid])

    def test_input_is_not_parsed_back_under_a_redacting_mode(self) -> None:
        sid = self.ingest_steps(ALL_STEPS, C.REDACT_CODE)
        loaded = self.with_db(lambda db: load_agent_record(db, sid))
        self.assertTrue(all(step.input is None for step in loaded.steps))
        self.assertEqual(loaded.steps[5].exit_status, 0)

    def test_unknown_session_is_a_lookup_error(self) -> None:
        self.ingest_steps(ALL_STEPS)
        with self.assertRaises(LookupError):
            self.with_db(lambda db: load_agent_record(db, 999))

    def test_canonical_tool_name(self) -> None:
        sid = self.ingest_steps(ALL_STEPS)
        self.assertEqual(
            self.query("SELECT tool_name_raw, tool_name FROM agent_step "
                       "WHERE session_ref = ? AND tool_name_raw IS NOT NULL", (sid,)),
            [("execute_bash", "bash")])


class TestAtomicIngest(StepCase):
    DUPLICATE_SEQ = (
        Step(0, StepType.PROMPT, ActorType.HUMAN, text="Changed prompt."),
        Step(0, StepType.MESSAGE, ActorType.AGENT, text="Same seq again."),
    )
    TABLES = ("copilot_session", "copilot_turn", C.TBL_AGENT_RECORD, C.TBL_AGENT_STEP)

    def _snapshot(self) -> dict[str, list[tuple]]:
        return {t: self.query(f"SELECT * FROM {t} ORDER BY id") for t in self.TABLES}

    def _ingest(self, source: type) -> None:
        ingest(dsn=self.dsn, copilots=[source.source_id], root=self.tmp, full=True)

    def test_a_failing_record_leaves_nothing_of_the_session(self) -> None:
        source = self.register(self.DUPLICATE_SEQ)
        with self.assertRaises(sqlite3.IntegrityError):
            self._ingest(source)
        for table in self.TABLES:
            self.assertEqual(self.query(f"SELECT COUNT(*) FROM {table}"), [(0,)], table)

    def test_a_failing_reingest_keeps_the_first_version(self) -> None:
        source = self.register(ALL_STEPS, **RECORD_FIELDS)
        self.ingest_source(source)
        first = self._snapshot()
        source.steps = self.DUPLICATE_SEQ
        with self.assertRaises(sqlite3.IntegrityError):
            self._ingest(source)
        self.assertEqual(self._snapshot(), first)
        self.assertEqual(len(first[C.TBL_AGENT_STEP]), len(ALL_STEPS))


class TestStudioRule(StepCase):
    def test_only_turn_steps_become_turns_and_tool_rows(self) -> None:
        sid = self.ingest_steps(ALL_STEPS)
        self.assertEqual(
            self.query("SELECT sequence_num, role, content_preview FROM copilot_turn "
                       "WHERE session_id = ? ORDER BY sequence_num", (sid,)),
            [(0, "user", "List the files."), (1, "assistant", "Running ls."),
             (2, "user", "Thanks.")])
        self.assertEqual(self.query("SELECT tool_name_raw FROM copilot_tool_call"),
                         [("execute_bash",)])
        self.assertEqual(self.query("SELECT status, is_error FROM copilot_tool_result"),
                         [(C.STATUS_SUCCESS, 0)])
        self.assertEqual(self.query("SELECT COUNT(*) FROM copilot_error"), [(0,)])

    def test_counts_ignore_other_step_types(self) -> None:
        sid = self.ingest_steps(ALL_STEPS)
        self.assertEqual(
            self.query("SELECT turn_count, tool_call_count, error_count FROM copilot_session "
                       "WHERE id = ?", (sid,)),
            [(3, 1, 0)], "the error step is not a tool error")

    def test_turn_seq_follows_the_studio_rule(self) -> None:
        sid = self.ingest_steps(ALL_STEPS)
        self.assertEqual(
            dict(self.query("SELECT seq, turn_seq FROM agent_step WHERE session_ref = ?",
                            (sid,))),
            {0: 0, 1: None, 2: 1, 3: 1, 4: None, 5: 1, 6: None, 7: 2, 8: None, 9: None,
             10: None})

    def test_session_detail_shows_no_hidden_step(self) -> None:
        sid = self.ingest_steps(ALL_STEPS)
        detail = self.with_db(lambda db: tools.get_session_details(db, sid))
        self.assertNotIn("error", detail)
        payload = json.dumps(detail)
        for text in (*HIDDEN_TEXT.values(), HIDDEN_COST_UNIT):
            self.assertNotIn(text, payload)
        self.assertEqual([t["role"] for t in detail["turns"]], ["user", "assistant", "user"])


class TestSchemaVersion16(StepCase):
    def _store_with_not_null_is_error(self) -> str:
        path = self.tmp / "v14.db"
        conn = sqlite3.connect(path)
        conn.executescript(
            "CREATE TABLE schema_version (version INTEGER, applied_at TEXT);"
            "INSERT INTO schema_version VALUES (14, 'x');"
            "CREATE TABLE copilot_tool_result (id INTEGER PRIMARY KEY, tool_call_id INTEGER,"
            " status TEXT, is_error BOOLEAN NOT NULL DEFAULT FALSE, output_length INTEGER,"
            " error_message TEXT, completed_at TEXT);"
        )
        conn.commit()
        conn.close()
        return f"sqlite:///{path}"

    def test_version_is_16_and_the_tables_exist(self) -> None:
        self.assertEqual(dbmod._SCHEMA_VERSION, 16)
        self.assertIn("ddl/postgres/015_agent_record.sql", dbmod._DDL_FILES)
        db = Database.connect(self.dsn)
        try:
            dbmod.apply_ddl(db)
            for table in (C.TBL_AGENT_RECORD, C.TBL_AGENT_STEP):
                self.assertTrue(dbmod._has_table(db, table), table)
            self.assertFalse(dbmod._column_not_null(db, "copilot_tool_result", "is_error"))
            self.assertEqual(db.query("SELECT MAX(version) FROM schema_version"), [(16,)])
        finally:
            db.close()

    def test_a_store_with_not_null_is_error_is_refused(self) -> None:
        db = Database.connect(self._store_with_not_null_is_error())
        try:
            with self.assertRaises(dbmod.SchemaMismatch) as ctx:
                dbmod.apply_ddl(db)
            message = str(ctx.exception)
            self.assertIn("schema version 14", message)
            self.assertIn("copilot_tool_result.is_error", message)
            self.assertIn("recreate the store", message)
            self.assertIn("session-analytics ingest --full", message)
            self.assertEqual(db.query("SELECT version FROM schema_version"), [(14,)],
                             "nothing is recorded")
        finally:
            db.close()

    def test_the_cli_refuses_a_version_14_store_with_the_remedy(self) -> None:
        path = self.tmp / "v14-full.db"
        db = Database.connect(f"sqlite:///{path}")
        try:
            dbmod.apply_ddl(db)
            (create_sql,) = db.query_one(
                "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'copilot_tool_result'")
            not_null_sql = re.sub(r"(is_error\s+BOOLEAN)", r"\1 NOT NULL", create_sql, count=1)
            self.assertNotEqual(not_null_sql, create_sql)
            db.execute("DROP TABLE copilot_tool_result")
            db.execute(not_null_sql)
            db.execute("UPDATE schema_version SET version = 14")
            db.commit()
            self.assertTrue(dbmod._column_not_null(db, "copilot_tool_result", "is_error"))
        finally:
            db.close()
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(io.StringIO()):
            code = cli.main(["threads", "--backfill", "--db", f"sqlite:///{path}"])
        self.assertEqual(code, C.EXIT_RUNTIME)
        self.assertIn("recreate the store", stderr.getvalue())
        self.assertIn("copilot_tool_result.is_error", stderr.getvalue())

    def test_postgres_nullability_reads_information_schema(self) -> None:
        fake = mock.Mock(dialect=dbmod.DIALECT_POSTGRES)
        fake.query_one.return_value = ("NO",)
        self.assertTrue(dbmod._column_not_null(fake, "copilot_tool_result", "is_error"))
        self.assertIn("information_schema.columns", fake.query_one.call_args.args[0])
        fake.query_one.return_value = ("YES",)
        self.assertFalse(dbmod._column_not_null(fake, "copilot_tool_result", "is_error"))
        fake.query_one.return_value = None
        self.assertFalse(dbmod._column_not_null(fake, "copilot_tool_result", "is_error"))


class TestUnreportedOutcome(StepCase):
    def _results(self, sid: int) -> list[tuple]:
        return self.query(
            "SELECT tc.tool_name_raw, r.is_error, r.status, r.output_length, r.error_message "
            "FROM copilot_tool_result r JOIN copilot_tool_call tc ON tc.id = r.tool_call_id "
            "JOIN copilot_turn t ON t.id = tc.turn_id WHERE t.session_id = ? "
            "ORDER BY tc.sequence_num", (sid,))

    def test_unreported_outcomes_keep_their_rows(self) -> None:
        sid = self.ingest_steps(OUTCOME_STEPS)
        self.assertEqual(self._results(sid), [
            ("read", None, C.STATUS_COMPLETED, len("contents"), None),
            ("write", None, C.STATUS_COMPLETED, 0, None),
            ("execute_bash", 1, C.STATUS_ERROR, len("boom"), "boom"),
        ])

    def test_an_empty_output_keeps_its_row_like_none(self) -> None:
        steps = (
            Step(0, StepType.MESSAGE, ActorType.AGENT, text="Working."),
            Step(1, StepType.TOOL_CALL, ActorType.AGENT, tool_name_raw="write", call_id="w",
                 input={"path": "b.txt"}, parent_seq=0),
            Step(2, StepType.TOOL_RESULT, ActorType.AGENT, call_id="w", output="", parent_seq=1),
        )
        sid = self.ingest_steps(steps)
        self.assertEqual(self._results(sid), [("write", None, C.STATUS_COMPLETED, 0, None)])

    def test_only_a_reported_error_counts(self) -> None:
        sid = self.ingest_steps(OUTCOME_STEPS)
        self.assertEqual(self.query("SELECT error_count FROM copilot_session WHERE id = ?",
                                    (sid,)), [(1,)])
        self.assertEqual(self.query("SELECT tool_name FROM copilot_error WHERE session_id = ?",
                                    (sid,)), [("bash",)])

    def test_served_as_completed_with_null_is_error(self) -> None:
        sid = self.ingest_steps(OUTCOME_STEPS)
        detail = self.with_db(lambda db: tools.get_session_details(db, sid))
        calls = [c for t in detail["turns"] for c in t["tool_calls"]]
        self.assertEqual(
            [(c["tool_name_raw"], c["has_result"], c["is_error"], c["status"]) for c in calls],
            [("read", True, None, C.STATUS_COMPLETED), ("write", True, None, C.STATUS_COMPLETED),
             ("execute_bash", True, True, C.STATUS_ERROR)])


class TestToolResultFields(StepCase):
    STEPS = (
        Step(0, StepType.MESSAGE, ActorType.AGENT, text="Running."),
        Step(1, StepType.TOOL_CALL, ActorType.AGENT, tool_name_raw="execute_bash", call_id="a",
             input={"command": "true"}, parent_seq=0),
        Step(2, StepType.TOOL_RESULT, ActorType.AGENT, ts=TS_0, ts_basis=TimeBasis.OBSERVED,
             call_id="a", output="", exit_status=0, is_error=False, duration_ms=0, parent_seq=1),
        Step(3, StepType.TOOL_CALL, ActorType.AGENT, tool_name_raw="execute_bash", call_id="b",
             input={"command": "false"}, parent_seq=0),
        Step(4, StepType.TOOL_RESULT, ActorType.AGENT, ts=TS_1, ts_basis=TimeBasis.RUNNER,
             call_id="b", output="no", exit_status=1, is_error=True, duration_ms=250,
             parent_seq=3),
        Step(5, StepType.TOOL_CALL, ActorType.AGENT, tool_name_raw="read", call_id="c",
             input={"path": "x"}, parent_seq=0),
        Step(6, StepType.TOOL_RESULT, ActorType.AGENT, call_id="c", output="x", parent_seq=5),
    )

    def test_exit_status_duration_and_ts_are_stored(self) -> None:
        sid = self.ingest_steps(self.STEPS)
        self.assertEqual(
            self.query("SELECT seq, exit_status, is_error, duration_ms, ts, ts_basis "
                       "FROM agent_step WHERE session_ref = ? AND step_type = 'tool_result' "
                       "ORDER BY seq", (sid,)),
            [(2, 0, 0, 0, TS_0, "observed"), (4, 1, 1, 250, TS_1, "runner"),
             (6, None, None, None, None, "order_only")])

    def test_zero_reads_back_as_zero(self) -> None:
        sid = self.ingest_steps(self.STEPS)
        loaded = self.with_db(lambda db: load_agent_record(db, sid))
        first, second, third = (s for s in loaded.steps if s.type is StepType.TOOL_RESULT)
        self.assertEqual((first.exit_status, first.is_error, first.duration_ms), (0, False, 0))
        self.assertIsNotNone(first.exit_status)
        self.assertIsInstance(first.exit_status, int)
        self.assertIsNot(first.exit_status, False)
        stored = self.query("SELECT exit_status FROM agent_step WHERE session_ref = ? AND seq = 2",
                            (sid,))[0][0]
        self.assertIsInstance(stored, int)
        self.assertIsNot(stored, False)
        self.assertEqual(stored, 0)
        self.assertEqual((second.exit_status, second.is_error), (1, True))
        self.assertEqual((third.exit_status, third.is_error, third.duration_ms),
                         (None, None, None))


WINDOWS_EXIT_CODE = 3221225786          # 0xC000013A, more than 32 bits
FORTY_BITS = 2 ** 40
DDL_DIR = Path(dbmod.__file__).resolve().parents[1] / "config_data" / "ddl" / "postgres"
#: Integer columns of the files schema 15 added that no source supplies
#: (a position the pipeline counts itself).
DERIVED_INTEGER_COLUMNS = {"observation.ordinal"}
CREATE_TABLE_RE = re.compile(r"CREATE TABLE IF NOT EXISTS (\w+) \((.*?)\n\);", re.DOTALL)
COLUMN_RE = re.compile(r"^\s+(\w+)\s+(\w+)", re.MULTILINE)


class TestWideIntegers(StepCase):
    """A value a source supplies that passes 32 bits (a Windows exit code, a
    duration over 24 days in ms) must not abort the ingest on Postgres, and a
    value beyond 64 bits must not abort it on either dialect."""

    def _steps(self, *, exit_status: int, duration_ms: int, seq: int = 2) -> tuple[Step, ...]:
        return (
            Step(0, StepType.MESSAGE, ActorType.AGENT, text="Running."),
            Step(1, StepType.TOOL_CALL, ActorType.AGENT, tool_name_raw="execute_bash", call_id="a",
                 input={"command": "x"}, parent_seq=0),
            Step(seq, StepType.TOOL_RESULT, ActorType.AGENT, call_id="a", output="",
                 exit_status=exit_status, is_error=True, duration_ms=duration_ms, parent_seq=1),
        )

    def test_values_wider_than_32_bits_round_trip(self) -> None:
        sid = self.ingest_steps(self._steps(exit_status=WINDOWS_EXIT_CODE, duration_ms=FORTY_BITS))
        self.assertEqual(
            self.query("SELECT exit_status, duration_ms FROM agent_step WHERE session_ref = ? "
                       "AND step_type = 'tool_result'", (sid,)),
            [(WINDOWS_EXIT_CODE, FORTY_BITS)])
        loaded = self.with_db(lambda db: load_agent_record(db, sid))
        self.assertEqual([(s.exit_status, s.duration_ms) for s in loaded.steps
                          if s.type is StepType.TOOL_RESULT], [(WINDOWS_EXIT_CODE, FORTY_BITS)])

    def test_the_run_slot_seq_column_is_wide_too(self) -> None:
        db = Database.connect(self.dsn)
        try:
            dbmod.apply_ddl(db)
            self.assertEqual(
                [r[0] for r in db.query("SELECT type FROM pragma_table_info('run_agent') "
                                        "WHERE name = 'seq'")], ["BIGINT"])
        finally:
            db.close()

    def test_a_value_beyond_64_bits_is_dropped_and_counted_not_fatal(self) -> None:
        source = self.register(self._steps(exit_status=2 ** 70, duration_ms=-(2 ** 70)))
        with self.assertLogs("session_analytics.ingest.pipeline", level="WARNING") as logs:
            stats = ingest(dsn=self.dsn, copilots=[source.source_id], root=self.tmp, full=True)
        self.assertEqual((stats.sessions_ingested, stats.values_dropped), (1, 2))
        self.assertEqual(stats.as_dict()["values_dropped"], 2)
        self.assertTrue(any("2 integer(s) beyond 64 bits dropped" in line for line in logs.output))
        self.assertEqual(
            self.query("SELECT exit_status, duration_ms FROM agent_step "
                       "WHERE step_type = 'tool_result'"), [(None, None)])

    def test_a_token_count_beyond_64_bits_is_dropped_and_counted(self) -> None:
        steps = (Step(0, StepType.USAGE, ActorType.SCRIPT,
                      usage=Usage(tokens_input=2 ** 70, tokens_output=7)),)
        source = self.register(steps)
        with self.assertLogs("session_analytics.ingest.pipeline", level="WARNING"):
            stats = ingest(dsn=self.dsn, copilots=[source.source_id], root=self.tmp, full=True)
        self.assertEqual((stats.sessions_ingested, stats.values_dropped), (1, 1))
        usage = json.loads(self.query("SELECT usage_json FROM agent_step")[0][0])
        self.assertEqual((usage["tokens_input"], usage["tokens_output"]), (None, 7))

    def test_a_step_seq_beyond_64_bits_refuses_the_record_not_the_ingest(self) -> None:
        source = self.register(self._steps(exit_status=1, duration_ms=1, seq=2 ** 70))
        with self.assertLogs("session_analytics.ingest.pipeline", level="WARNING") as logs:
            stats = ingest(dsn=self.dsn, copilots=[source.source_id], root=self.tmp, full=True)
        self.assertEqual((stats.sessions_ingested, stats.records_refused), (0, 1))
        self.assertTrue(any("1 record(s) refused" in line for line in logs.output))
        self.assertEqual(self.query("SELECT COUNT(*) FROM copilot_session"), [(0,)])


#: Every integer column of every DDL file that is NOT 64-bit, and why that is
#: safe: each is a count, a position or a small enumeration the pipeline
#: derives (bounded by the size of one in-memory record, or by a rubric), a
#: configured value, or the schema version. A column a source file's value can
#: reach is BIGINT and is not listed.
NARROW_INTEGER_COLUMNS = {
    "schema_version.version": "the schema version",
    "copilot_session.turn_count": "len(turns)",
    "copilot_session.tool_call_count": "a count of tool calls of one record",
    "copilot_session.error_count": "a count of tool results of one record",
    "copilot_turn.sequence_num": "the turn's position, assigned by the pipeline",
    "copilot_turn.content_length": "len(text) of one turn",
    "copilot_tool_call.sequence_num": "the call's position, assigned by the pipeline",
    "copilot_tool_result.output_length": "len(text) of one result",
    "trace_document.sequence_num": "a turn position",
    "human_label.sequence_num": "a turn position",
    "human_claim_label.sequence_num": "a turn position",
    "human_label.interaction_quality": "a judge rubric rating, 1 to 5",
    "heuristic_label.interaction_quality": "a judge rubric rating, 1 to 5",
    "session_analysis.transcript_chars": "len(text) of one transcript",
    "session_kpi.labeled_turn_count": "a count of labels",
    "session_activity.idle_cutoff_seconds": "a configured, validated threshold",
    "session_activity.gaps_measured": "a count of gaps of one session",
    "session_activity.gaps_unstamped": "a count of gaps of one session",
    "session_activity.gaps_negative": "a count of gaps of one session",
    "session_thread.member_count": "a count of members",
    "thread_member.turn_uuid_count": "a count of turns of one session",
    "thread_edge.shared_uuids": "a count of shared turns",
    "thread_edge.ancestor_only": "a count of turns",
    "thread_edge.descendant_only": "a count of turns",
    "thread_relation_candidate.shared_uuids": "a count of shared turns",
    "thread_relation_candidate.a_only": "a count of turns",
    "thread_relation_candidate.b_only": "a count of turns",
    "observation.ordinal": "the observation's position in its run",
}


class TestSourceFedIntegerColumnsAreBigint(unittest.TestCase):
    def _columns(self) -> list[tuple[str, str, str]]:
        found = []
        for path in sorted(DDL_DIR.glob("*.sql")):
            text = path.read_text(encoding="utf-8")
            tables = CREATE_TABLE_RE.findall(text)
            self.assertEqual(len(tables), len(re.findall(r"CREATE TABLE IF NOT EXISTS", text)), path.name)
            for table, body in tables:
                found.extend((table, column, kind.upper()) for column, kind in COLUMN_RE.findall(body))
        return found

    def test_the_files_are_read(self) -> None:
        columns = {(t, c) for t, c, _ in self._columns()}
        self.assertTrue({("agent_step", "exit_status"), ("agent_step", "duration_ms"),
                         ("run_agent", "seq"), ("observation", "ordinal"),
                         ("copilot_turn", "tokens_input"), ("copilot_session", "duration_seconds")} <= columns)

    def test_no_integer_column_a_source_can_reach_is_32_bit(self) -> None:
        narrow = {f"{t}.{c}" for t, c, kind in self._columns() if kind in ("INTEGER", "INT", "SMALLINT")}
        self.assertEqual(sorted(narrow - set(NARROW_INTEGER_COLUMNS)), [])

    def test_every_allow_listed_column_exists_and_is_still_narrow(self) -> None:
        narrow = {f"{t}.{c}" for t, c, kind in self._columns() if kind in ("INTEGER", "INT", "SMALLINT")}
        self.assertEqual(sorted(set(NARROW_INTEGER_COLUMNS) - narrow), [])

    def test_the_named_columns_are_bigint(self) -> None:
        kinds = {f"{t}.{c}": kind for t, c, kind in self._columns()}
        for column in ("agent_step.seq", "agent_step.exit_status", "agent_step.duration_ms",
                       "agent_step.parent_seq", "run_agent.seq", "copilot_turn.tokens_input",
                       "copilot_turn.tokens_output", "copilot_turn.cache_read_tokens",
                       "copilot_turn.cache_write_tokens", "copilot_session.duration_seconds",
                       "benchmark_result.attempt", "benchmark_result.files_changed",
                       "benchmark_result.lines_added", "benchmark_result.lines_removed",
                       "feedback.sequence_num", "feedback.tool_sequence_num"):
            self.assertEqual(kinds[column], "BIGINT", column)

    def test_the_feedback_target_columns_hold_no_integer(self) -> None:
        text = (DDL_DIR / "010_feedback.sql").read_text(encoding="utf-8")
        for column in ("target_type", "target_source_id", "target_key"):
            self.assertRegex(text, rf"{column}\s+VARCHAR")

    def test_a_token_count_and_a_session_span_beyond_32_bits_are_stored(self) -> None:
        from session_analytics.relational import store
        raw = compat.RawSession(
            "tok-test", "s1",
            (compat.RawTurn(0, "assistant", "x", 1, tokens_input=3_000_000_000, cache_write_tokens=2 ** 40),),
            (), started_at="0001-01-01T00:00:00Z", ended_at="2026-01-01T00:00:00Z")
        with tempfile.TemporaryDirectory() as tmp:
            db = Database.connect(f"sqlite:///{Path(tmp) / 'x.db'}")
            try:
                dbmod.apply_ddl(db)
                store.upsert_session(db, raw, developer_id="local", redaction_mode=C.REDACT_NONE, commit=True)
                self.assertEqual(db.query_one("SELECT tokens_input, cache_write_tokens FROM copilot_turn"),
                                 (3_000_000_000, 2 ** 40))
                self.assertEqual(db.query_one("SELECT duration_seconds FROM copilot_session")[0], 63902822400)
            finally:
                db.close()


LONE_SURROGATE = "\ud800"
SURROGATE_STEPS = (
    Step(0, StepType.PROMPT, ActorType.HUMAN, text=f"Show{LONE_SURROGATE} me."),
    Step(1, StepType.MESSAGE, ActorType.AGENT, text=f"Here{LONE_SURROGATE}",
         attributes={f"k{LONE_SURROGATE}": f"v{LONE_SURROGATE}"}),
    Step(2, StepType.TOOL_CALL, ActorType.AGENT, tool_name_raw="execute_bash", call_id="c",
         input={"command": f"echo{LONE_SURROGATE}", f"key{LONE_SURROGATE}": [f"x{LONE_SURROGATE}"]},
         parent_seq=1),
    Step(3, StepType.TOOL_RESULT, ActorType.AGENT, call_id="c", output=f"out{LONE_SURROGATE}\n",
         exit_status=0, is_error=False, parent_seq=2),
)


class TestUnstorableText(StepCase):
    """SYNTHETIC native source whose record holds a lone surrogate in a step
    text, an attribute, a tool input and a tool output."""

    def _ingest(self, mode: str) -> Any:
        source = self.register(SURROGATE_STEPS, agent=f"agent{LONE_SURROGATE}",
                               attributes={"note": f"n{LONE_SURROGATE}"})
        with self.assertLogs("session_analytics.ingest.pipeline", level="WARNING") as logs:
            stats = ingest(dsn=self.dsn, copilots=[source.source_id], root=self.tmp,
                           redaction_mode=mode, full=True)
        self.assertTrue(any("lone surrogate(s) replaced" in line for line in logs.output))
        return stats

    def _every_cell(self) -> list[str]:
        tables = [r[0] for r in self.query(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
        return [str(v) for t in tables for row in self.query(f'SELECT * FROM "{t}"')
                for v in row if v is not None]

    def test_nothing_aborts_under_any_mode_and_every_cell_is_encodable(self) -> None:
        for mode in C.REDACTION_MODES:
            with self.subTest(mode=mode):
                stats = self._ingest(mode)
                self.assertEqual(stats.sessions_ingested, 1)
                self.assertGreaterEqual(stats.text_replaced, 7)
                for cell in self._every_cell():
                    cell.encode("utf-8")

    def test_a_nul_character_is_replaced_and_counted_for_postgres_text(self) -> None:
        nul = "\x00"
        steps = (Step(0, StepType.MESSAGE, ActorType.AGENT, text=f"a{nul}b", attributes={"k": f"v{nul}"}),
                 Step(1, StepType.TOOL_CALL, ActorType.AGENT, tool_name_raw="x", call_id="c",
                      input={"command": f"echo{nul}"}),
                 Step(2, StepType.TOOL_RESULT, ActorType.AGENT, call_id="c", output=f"o{nul}",
                      exit_status=0, is_error=False, parent_seq=1))
        source = self.register(steps, agent=f"ag{nul}")
        with self.assertLogs("session_analytics.ingest.pipeline", level="WARNING") as logs:
            stats = ingest(dsn=self.dsn, copilots=[source.source_id], root=self.tmp,
                           redaction_mode=C.REDACT_NONE, full=True)
        self.assertEqual((stats.sessions_ingested, stats.nul_replaced), (1, 5))
        self.assertEqual(stats.as_dict()["nul_replaced"], 5)
        self.assertTrue(any("5 NUL(s) replaced" in line for line in logs.output))
        for cell in self._every_cell():
            self.assertNotIn(nul, cell)
        self.assertIn("a\ufffdb", "\n".join(self._every_cell()))

    def test_a_ref_with_a_lone_surrogate_in_its_id_or_path_does_not_abort_the_ingest(self) -> None:
        class OddRefs(StepSource):
            source_id = "odd-refs"

            def discover(self, root, *, since=None):
                real = sorted(Path(root).glob(f"*{NATIVE_SUFFIX}"))[0]
                return [RecordRef(self.source_id, f"id{LONE_SURROGATE}", (real, Path(f"/gone/f{chr(0xdcff)}")),
                                  real.stat().st_mtime)]

            def load(self, ref):
                return [self.record(ref.native_id, str(ref.source_files[0]))]

        register_source(OddRefs.source_id, OddRefs)
        with self.assertLogs("session_analytics.ingest.pipeline", level="WARNING"):
            stats = ingest(dsn=self.dsn, copilots=[OddRefs.source_id], root=self.tmp, full=True)
        self.assertEqual(stats.sessions_ingested, 1)
        self.assertGreaterEqual(stats.text_replaced, 1)
        for cell in self._every_cell():
            cell.encode("utf-8")
        self.assertEqual(self.query("SELECT session_id FROM copilot_session"), [("id\ufffd",)])
        again = ingest(dsn=self.dsn, copilots=[OddRefs.source_id], root=self.tmp)
        self.assertEqual((again.sessions_ingested, again.sessions_skipped), (0, 1))

    def test_the_source_is_handed_the_ref_it_yielded_not_the_cleaned_copy(self) -> None:
        received: list[str] = []
        yielded = f"id{LONE_SURROGATE}"

        class Strict(StepSource):
            source_id = "strict-refs"

            def discover(self, root, *, since=None):
                real = sorted(Path(root).glob(f"*{NATIVE_SUFFIX}"))[0]
                return [RecordRef(self.source_id, yielded, (real,), real.stat().st_mtime)]

            def load(self, ref):
                received.append(ref.native_id)
                return [self.record(ref.native_id, str(ref.source_files[0]))]

        register_source(Strict.source_id, Strict)
        with self.assertLogs("session_analytics.ingest.pipeline", level="WARNING"):
            first = ingest(dsn=self.dsn, copilots=[Strict.source_id], root=self.tmp)
        self.assertEqual(received, [yielded])
        self.assertEqual(first.sessions_ingested, 1)
        self.assertEqual(self.query("SELECT session_id FROM copilot_session"), [("id\ufffd",)])
        again = ingest(dsn=self.dsn, copilots=[Strict.source_id], root=self.tmp)
        self.assertEqual((again.sessions_ingested, again.sessions_skipped), (0, 1))
        self.assertEqual(received, [yielded])

    def test_replacements_in_a_yielded_run_are_counted(self) -> None:
        class WithRun(StepSource):
            source_id = "run-scrub"

            def load(self, ref):
                return [Run(self.source_id, "r1", "wf", (), attributes={
                    "a": f"x{chr(0)}", "b": f"y{LONE_SURROGATE}", "c": f"{chr(0)}{chr(0)}"})]

        register_source(WithRun.source_id, WithRun)
        with self.assertLogs("session_analytics.ingest.pipeline", level="WARNING"):
            stats = ingest(dsn=self.dsn, copilots=[WithRun.source_id], root=self.tmp)
        self.assertEqual((stats.runs_ingested, stats.nul_replaced, stats.text_replaced), (1, 3, 1))

    def test_the_text_is_kept_with_the_replacement_character_where_content_is_kept(self) -> None:
        self._ingest(C.REDACT_NONE)
        text = "\n".join(self._every_cell())
        self.assertIn("out\ufffd", text)
        self.assertIn("echo\ufffd", text)
        self.assertNotIn(LONE_SURROGATE, text)

    def test_evaluate_and_eventlog_outputs_are_written(self) -> None:
        self._ingest(C.REDACT_NONE)
        for command in ("evaluate", "eventlog"):
            out = self.tmp / f"{command}.out"
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(cli.main([command, "--db", self.dsn, "--out", str(out)]), C.EXIT_OK)
            out.read_bytes().decode("utf-8")
            self.assertGreater(out.stat().st_size, 2)


CANARY_FENCE = "CANARY-FENCE-6d1c"
CANARY_INPUT = "CANARY-INPUT-91fe"
CANARY_OUTPUT = "CANARY-OUTPUT-a07b"
CANARY_PERMISSION = "CANARY-PERMISSION-3e55"
CANARIES = (CANARY_FENCE, CANARY_INPUT, CANARY_OUTPUT, CANARY_PERMISSION)

CANARY_STEPS = (
    Step(0, StepType.PROMPT, ActorType.HUMAN, text="Show me."),
    Step(1, StepType.MESSAGE, ActorType.AGENT,
         text=f"Here it is:\n```python\nprint('{CANARY_FENCE}')\n```\nDone."),
    Step(2, StepType.TOOL_CALL, ActorType.AGENT, tool_name_raw="execute_bash", call_id="c",
         input={"command": f"echo {CANARY_INPUT}"}, parent_seq=1),
    Step(3, StepType.PERMISSION, ActorType.HUMAN, call_id="c",
         text=f"Allow `echo {CANARY_PERMISSION}`?"),
    Step(4, StepType.TOOL_RESULT, ActorType.AGENT, call_id="c", output=f"{CANARY_OUTPUT}\n",
         exit_status=0, is_error=False, parent_seq=2),
)


class TestRedactedSteps(StepCase):
    def _stored_text(self, sid: int) -> str:
        rows = self.query("SELECT * FROM agent_step WHERE session_ref = ?", (sid,))
        rows += self.query("SELECT * FROM agent_record WHERE session_ref = ?", (sid,))
        return "\n".join(str(value) for row in rows for value in row)

    def test_control_under_none_every_canary_is_stored(self) -> None:
        stored = self._stored_text(self.ingest_steps(CANARY_STEPS, C.REDACT_NONE))
        for canary in CANARIES:
            self.assertIn(canary, stored)

    def test_under_code_no_canary_is_stored(self) -> None:
        sid = self.ingest_steps(CANARY_STEPS, C.REDACT_CODE)
        stored = self._stored_text(sid)
        for canary in CANARIES:
            self.assertNotIn(canary, stored)
        self.assertIn("Here it is:", stored, "prose outside the fence is kept under code")

    def test_under_metadata_only_no_canary_is_stored(self) -> None:
        stored = self._stored_text(self.ingest_steps(CANARY_STEPS, C.REDACT_METADATA_ONLY))
        for canary in CANARIES:
            self.assertNotIn(canary, stored)
        self.assertNotIn("Here it is:", stored)

    def test_steps_are_redacted_under_the_sessions_effective_mode_not_the_global_one(self) -> None:
        """The global mode keeps everything; the session's project asks for
        metadata only: the project's mode is the one the steps are stored under."""
        source = self.register(CANARY_STEPS)
        ingest(dsn=self.dsn, copilots=[source.source_id], root=self.tmp, full=True,
               redaction_mode=C.REDACT_NONE,
               project_id_rules=(ProjectIdRule(match=str(self.tmp), id="strict"),),
               projects={"strict": ProjectOverride(redaction_mode=C.REDACT_METADATA_ONLY)})
        sid = int(self.query("SELECT id FROM copilot_session WHERE copilot = ?",
                             (source.source_id,))[0][0])
        stored = self._stored_text(sid)
        for canary in CANARIES:
            self.assertNotIn(canary, stored)
        capabilities = json.loads(self.query("SELECT capabilities_json FROM agent_record")[0][0])
        self.assertIs(capabilities["prompt"], False)
        self.assertIs(capabilities["tool_input"], False)

    def test_the_text_of_error_delegation_and_lifecycle_steps_is_redacted_like_a_result(self) -> None:
        text = {StepType.ERROR: "ERRORTEXTCANARY", StepType.DELEGATION: "DELEGATIONTEXTCANARY",
                StepType.LIFECYCLE: "LIFECYCLETEXTCANARY"}
        steps = tuple(Step(seq, step_type, ActorType.SCRIPT, text=canary)
                      for seq, (step_type, canary) in enumerate(text.items()))
        for mode in (C.REDACT_CODE, C.REDACT_METADATA_ONLY):
            with self.subTest(mode=mode):
                sid = self.ingest_steps(steps, mode)
                stored = self._stored_text(sid)
                for canary in text.values():
                    self.assertNotIn(canary, stored, f"{mode}: {canary}")
                self.assertEqual(
                    [row[0] for row in self.query(
                        "SELECT text FROM agent_step WHERE session_ref = ? ORDER BY seq", (sid,))],
                    [redaction.redact_result(canary, mode) for canary in text.values()])
        control = self.ingest_steps(steps, C.REDACT_NONE)
        for canary in text.values():
            self.assertIn(canary, self._stored_text(control))

    def test_string_attributes_are_redacted(self) -> None:
        steps = (Step(0, StepType.LIFECYCLE, ActorType.SCRIPT,
                      attributes={"detail": f"```{CANARY_FENCE}```", "n": 3}),)
        sid = self.ingest_steps(steps, C.REDACT_CODE,
                                attributes={"note": f"```{CANARY_FENCE}```"})
        self.assertNotIn(CANARY_FENCE, self._stored_text(sid))
        attrs = json.loads(self.query("SELECT attributes_json FROM agent_step")[0][0])
        self.assertEqual(attrs["n"], 3)


    def test_non_scalar_attributes_are_redacted(self) -> None:
        value = [f"```{CANARY_FENCE}```", {"nested": f"```{CANARY_INPUT}```"}]
        for mode in (C.REDACT_CODE, C.REDACT_METADATA_ONLY):
            with self.subTest(mode=mode):
                steps = (Step(0, StepType.LIFECYCLE, ActorType.SCRIPT,
                              attributes={"detail": value, "n": 3}),)
                sid = self.ingest_steps(steps, mode, attributes={"note": value})
                stored = self._stored_text(sid)
                self.assertNotIn(CANARY_FENCE, stored)
                self.assertNotIn(CANARY_INPUT, stored)
                self.assertEqual(json.loads(self.query(
                    "SELECT attributes_json FROM agent_step WHERE session_ref = ?",
                    (sid,))[0][0])["n"], 3)


class TestCapabilitiesAfterRedaction(StepCase):
    SOURCE_CAPS = dataclasses.replace(ALL_TRUE, tool_duration=None, tokens=False)

    def _stored(self, mode: str) -> Capabilities:
        sid = self.ingest_steps(ALL_STEPS, mode, caps=self.SOURCE_CAPS)
        caps = self.query("SELECT capabilities_json FROM agent_record WHERE session_ref = ?",
                          (sid,))[0][0]
        return Capabilities(**json.loads(caps))

    def test_none_keeps_the_source_values(self) -> None:
        self.assertEqual(self._stored(C.REDACT_NONE), self.SOURCE_CAPS)

    def test_code_removes_tool_input_and_output(self) -> None:
        self.assertEqual(self._stored(C.REDACT_CODE),
                         dataclasses.replace(self.SOURCE_CAPS, tool_input=False,
                                             tool_output=False))

    def test_metadata_only_also_removes_prompt_and_thinking(self) -> None:
        self.assertEqual(self._stored(C.REDACT_METADATA_ONLY),
                         dataclasses.replace(self.SOURCE_CAPS, tool_input=False,
                                             tool_output=False, prompt=False, thinking=False))

    def test_capabilities_after_unit(self) -> None:
        caps = self.SOURCE_CAPS
        self.assertIs(redaction.capabilities_after(caps, C.REDACT_NONE), caps)
        code = redaction.capabilities_after(caps, C.REDACT_CODE)
        self.assertEqual((code.tool_input, code.tool_output, code.prompt, code.thinking),
                         (False, False, True, True))
        meta = redaction.capabilities_after(caps, C.REDACT_METADATA_ONLY)
        self.assertEqual((meta.tool_input, meta.tool_output, meta.prompt, meta.thinking),
                         (False, False, False, False))
        self.assertEqual(redaction.capabilities_after(caps, "no-such-mode"), meta,
                         "an unknown mode fails closed, as metadata-only")
        self.assertEqual((meta.tool_duration, meta.tokens, meta.cost), (None, False, True),
                         "fields redaction does not touch are the source's")


if __name__ == "__main__":
    unittest.main()
