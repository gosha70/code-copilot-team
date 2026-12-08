# Benchmark attempts as a RecordSource (#583, FR-19): the run-record.json
# and score.json files under a runs root are read into Run records, and
# `session-analytics correlate` stores them in the run tables beside the
# benchmark_result rows, which stay what 042aab1 wrote for the same root.
#
# Every runs root and store is a temp directory.

from __future__ import annotations

import argparse
import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any, Optional

from agentic_records.model import (
    ENTITY_AGENT_RECORD,
    ENTITY_RUN,
    AgentSlot,
    Authority,
    EntityRef,
    Observation,
    Subject,
)
from agentic_records.testing import assert_source_conforms

from session_analytics import constants as C
from session_analytics import correlate as cor
from session_analytics.adapters import claude_code
from session_analytics.cli import _cmd_correlate
from session_analytics.ingest.pipeline import ingest
from session_analytics.relational import runs as run_store
from session_analytics.relational.db import Database
from session_analytics.sources.benchmark import BenchmarkRunSource, run_from_record
from session_analytics.tests.support import CLAUDE_CODE_ROOT, RegistryResetTestCase

SESSION_IN_STORE = "sess-tiny-001"          # the one session of the claude_code fixture
SESSION_ABSENT = "sess-never-ingested"
FOREIGN_SESSION = "aider-sess-1"
WHOLE_SECOND_EPOCH = 1_780_000_000

#: Attempt directories (relative to the root) of the shared fixture.
FULL, BARE, ABSENT, BAD_SCORE, NO_SCORE, BAD_RECORD, FOREIGN, TIMEOUT = (
    "bench-a/task-a/attempt-01-run-000",
    "bench-a/task-a/attempt-02-run-000",
    "bench-a/task-b/attempt-01-run-000",
    "bench-a/task-c/attempt-01-run-000",
    "bench-a/task-d/attempt-01-run-000",
    "bench-a/task-e/attempt-01-run-000",
    "bench-b/task-f/attempt-01-run-000",
    "bench-b/task-g/attempt-01-run-000",
)


FULL_SCORE = {
    "benchmark_id": "bm-1", "task_id": "task-a", "backend_id": "claude-code",
    "run_id": "run-000", "attempt": 1, "result": "pass",
    "scores": {"tests_passed": True, "lint_passed": False, "typecheck_passed": True},
    "derived": {"elapsed_seconds": 12.5, "files_changed": 3, "lines_added": 10,
                "lines_removed": 0},
}


def _record(session: Optional[str], backend: Optional[str] = C.COPILOT_CLAUDE_CODE) -> dict:
    out: dict[str, Any] = {}
    if backend is not None:
        out[C.RUN_RECORD_BACKEND_ID_KEY] = backend
    if session is not None:
        out["backend"] = {"metadata": {"session_id": session}}
    return out


def _write(root: Path, rel: str, record: Optional[Any], score: Optional[Any]) -> None:
    attempt = root / rel
    attempt.mkdir(parents=True)
    if record is not None:
        (attempt / C.RUN_RECORD_FILENAME).write_text(
            record if isinstance(record, str) else json.dumps(record), encoding="utf-8")
    if score is not None:
        (attempt / C.SCORE_FILENAME).write_text(json.dumps(score), encoding="utf-8")
    for name in (C.RUN_RECORD_FILENAME, C.SCORE_FILENAME):
        if (attempt / name).exists():
            os.utime(attempt / name, (WHOLE_SECOND_EPOCH, WHOLE_SECOND_EPOCH))


def write_runs_root(root: Path) -> Path:
    """A runs root of eight attempts in the shapes ``correlate`` meets: a
    full score with zeros and False, a bare one with a partial score, a
    session the store never ingested, a rejected score, no score, an
    unreadable record, another backend's session and a bare timeout."""
    _write(root, FULL, _record(SESSION_IN_STORE), FULL_SCORE)
    _write(root, BARE, _record(None), {"task_id": "task-a", "result": "fail"})
    _write(root, ABSENT, _record(SESSION_ABSENT), {
        "benchmark_id": "bm-1", "task_id": "task-b", "run_id": "run-000", "attempt": 0,
        "result": "error", "scores": {"tests_passed": False, "lint_passed": False},
        "derived": {"elapsed_seconds": 0, "files_changed": 0},
    })
    _write(root, BAD_SCORE, _record(SESSION_IN_STORE), {"task_id": "task-c", "result": "bogus"})
    _write(root, NO_SCORE, _record(None), None)
    _write(root, BAD_RECORD, "{not json", {"task_id": "task-e", "result": "pass"})
    _write(root, FOREIGN, _record(FOREIGN_SESSION, "aider"), {
        "benchmark_id": "bm-2", "task_id": "task-f", "backend_id": "aider",
        "result": "pass", "scores": {"tests_passed": True}, "derived": {"lines_added": 4},
    })
    _write(root, TIMEOUT, _record(None, None), {"task_id": "task-g", "result": "timeout",
                                                "derived": {"elapsed_seconds": 30}})
    return root


def write_two_attempts(root: Path) -> Path:
    """Two attempts: one with a session id and a full score, one bare with
    a partial score."""
    _write(root, FULL, _record(SESSION_IN_STORE), FULL_SCORE)
    _write(root, BARE, _record(None), {"task_id": "task-a", "result": "fail"})
    return root


def _obs(run_dir: str, name: str, value: Any) -> Observation:
    return Observation(EntityRef(ENTITY_RUN, C.SOURCE_BENCHMARK, run_dir), name, value,
                       Authority.PIPELINE)


class _RunsRoot(unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        self.tmp = Path(tempfile.mkdtemp(prefix="cct-bench-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        # resolve(): correlate resolves the root, so a temp dir behind a
        # symlink (macOS /var) is spelled the way it is stored.
        self.root = write_runs_root(self.tmp / "runs").resolve()

    def dir(self, rel: str) -> str:
        return str(self.root / rel)


class TestBenchmarkRunSource(_RunsRoot):
    def setUp(self) -> None:
        super().setUp()
        # Two attempts only: one with a session and a full score, one bare
        # with a partial score.
        self.two = write_two_attempts(self.tmp / "two").resolve()

    def _runs(self) -> dict[str, Any]:
        source = BenchmarkRunSource()
        out = {}
        for ref in source.discover(self.two):
            (run,) = source.load(ref)
            out[run.run_key] = run
        return out

    def test_two_attempts_are_two_runs_with_the_outcome_verbatim(self) -> None:
        runs = self._runs()
        full, bare = (runs[str(self.two / FULL)], runs[str(self.two / BARE)])
        self.assertEqual(sorted(runs), sorted([str(self.two / FULL), str(self.two / BARE)]))
        self.assertEqual((full.source_id, full.job_type, full.outcome),
                         (C.SOURCE_BENCHMARK, "benchmark", "pass"))
        self.assertEqual(full.workflow, "bm-1")
        self.assertEqual((bare.workflow, bare.outcome), ("benchmark", "fail"))
        self.assertEqual(full.subjects, (Subject("benchmark_task", "task-a"),))
        self.assertEqual(bare.subjects, (Subject("benchmark_task", "task-a"),))

    def test_the_session_is_a_slot_only_for_the_attempt_that_names_one(self) -> None:
        runs = self._runs()
        self.assertEqual(runs[str(self.two / FULL)].agents, (AgentSlot(
            EntityRef(ENTITY_AGENT_RECORD, "claude-code", SESSION_IN_STORE), "claude-code", 0),))
        self.assertEqual(runs[str(self.two / BARE)].agents, ())

    def test_one_observation_per_score_fact_present_with_its_type(self) -> None:
        runs = self._runs()
        full_dir, bare_dir = str(self.two / FULL), str(self.two / BARE)
        self.assertEqual(list(runs[full_dir].observations), [
            _obs(full_dir, "check.tests", True),
            _obs(full_dir, "check.lint", False),
            _obs(full_dir, "check.typecheck", True),
            _obs(full_dir, "benchmark.elapsed_seconds", 12.5),
            _obs(full_dir, "change.files_changed", 3),
            _obs(full_dir, "change.lines_added", 10),
            _obs(full_dir, "change.lines_removed", 0),
        ])
        values = [o.value for o in runs[full_dir].observations]
        self.assertEqual([type(v) for v in values],
                         [bool, bool, bool, float, int, int, int])
        self.assertEqual(runs[bare_dir].observations, ())
        self.assertEqual(dict(runs[full_dir].attributes), {"run_id": "run-000", "attempt": 1})
        self.assertEqual(dict(runs[bare_dir].attributes), {"run_id": None, "attempt": None})

    def test_a_zero_and_a_false_are_facts_not_absences(self) -> None:
        run_dir = self.dir(ABSENT)
        run = run_from_record(cor.read_run_record(Path(run_dir) / C.RUN_RECORD_FILENAME))
        self.assertEqual([(o.name, o.value) for o in run.observations], [
            ("check.tests", False), ("check.lint", False),
            ("benchmark.elapsed_seconds", 0.0), ("change.files_changed", 0),
        ])
        self.assertEqual([type(o.value) for o in run.observations], [bool, bool, float, int])

    def test_a_record_of_another_backend_names_no_slot(self) -> None:
        run = run_from_record(cor.read_run_record(Path(self.dir(FOREIGN)) / C.RUN_RECORD_FILENAME))
        self.assertEqual(run.agents, ())
        self.assertEqual(run.workflow, "bm-2")

    def test_the_source_conforms_and_discovers_a_missing_root_as_nothing(self) -> None:
        summary = assert_source_conforms(BenchmarkRunSource(), self.two)
        self.assertEqual(summary["runs"], 2)
        self.assertEqual(BenchmarkRunSource().discover(self.tmp / "absent"), [])

    def test_a_record_without_a_score_is_a_run_with_no_outcome(self) -> None:
        (run,) = BenchmarkRunSource().load(
            [r for r in BenchmarkRunSource().discover(self.root)
             if r.native_id == self.dir(NO_SCORE)][0])
        self.assertEqual((run.outcome, run.subjects, run.observations), (None, (), ()))

    def test_discover_skips_an_unreadable_record_only_when_it_loads(self) -> None:
        refs = BenchmarkRunSource().discover(self.root)
        self.assertEqual(len(refs), 8)
        bad = [r for r in refs if r.native_id == self.dir(BAD_RECORD)][0]
        with self.assertRaises(ValueError):
            BenchmarkRunSource().load(bad)

    def test_since_is_inclusive_on_the_newest_file(self) -> None:
        newest = WHOLE_SECOND_EPOCH + 100          # 2026-05-28T20:28:20Z
        os.utime(self.root / FULL / C.SCORE_FILENAME, (newest, newest))
        source = BenchmarkRunSource()
        self.assertEqual(len(source.discover(self.root, since="2026-05-28T20:26:40Z")), 8)
        only = source.discover(self.root, since="2026-05-28T20:28:20Z")
        self.assertEqual([r.native_id for r in only], [self.dir(FULL)])
        self.assertEqual(only[0].latest_mtime, float(newest))
        self.assertEqual(source.discover(self.root, since="2026-05-28T20:28:21Z"), [])


#: What 042aab1's ``correlate.run`` stored and printed for ``write_runs_root``
#: (captured by running that commit's code over this root and a store holding
#: the claude_code fixture session; the root is spelled ROOT). Run twice over
#: the same root it gave these rows, links and counters both times.
BENCHMARK_ROWS_AT_042AAB1 = [
    ["ROOT/bench-a/task-a/attempt-01-run-000", "bm-1", "task-a", "claude-code", "run-000", 1,
     "pass", 1, 0, 1, 12.5, 3, 10, 0, 1],
    ["ROOT/bench-a/task-a/attempt-02-run-000", None, "task-a", None, None, None,
     "fail", None, None, None, None, None, None, None, 0],
    ["ROOT/bench-a/task-b/attempt-01-run-000", "bm-1", "task-b", None, "run-000", 0,
     "error", 0, 0, None, 0.0, 0, None, None, 0],
    ["ROOT/bench-b/task-f/attempt-01-run-000", "bm-2", "task-f", "aider", None, None,
     "pass", 1, None, None, None, None, 4, None, 0],
    ["ROOT/bench-b/task-g/attempt-01-run-000", None, "task-g", None, None, None,
     "timeout", None, None, None, 30.0, None, None, None, 0],
]
LINKS_AT_042AAB1 = [[SESSION_IN_STORE, f"ROOT/{BAD_SCORE}"]]
STATS_AT_042AAB1 = {
    "scanned": 7, "skipped_run_records": 1, "out_of_scope": 1, "with_session_id": 3,
    "null_session_id": 3, "linked": 2, "unmatched": 1, "duplicate_session_id": 1,
    "scores_ingested": 5, "scores_missing": 2,
}
_BENCHMARK_RESULT_SQL = (
    "SELECT run_dir, benchmark_id, task_id, backend_id, run_id, attempt, result, "
    "tests_passed, lint_passed, typecheck_passed, elapsed_seconds, files_changed, "
    f"lines_added, lines_removed, (session_ref IS NOT NULL) FROM {C.TBL_BENCHMARK_RESULT} "
    "ORDER BY run_dir"
)


class TestCorrelateStoresRuns(_RunsRoot, RegistryResetTestCase):
    def setUp(self) -> None:
        super().setUp()
        claude_code.register()
        self.dsn = self.sqlite_dsn()
        ingest(dsn=self.dsn, copilots=[C.COPILOT_CLAUDE_CODE], root=CLAUDE_CODE_ROOT, full=True)
        self.db = Database.connect(self.dsn)
        self.addCleanup(self.db.close)

    def _spell(self, rows: list) -> list:
        return [[c.replace(str(self.root), "ROOT") if isinstance(c, str) else c for c in row]
                for row in rows]

    def _results(self) -> list:
        return self._spell([list(r) for r in self.db.query(_BENCHMARK_RESULT_SQL)])

    def _links(self) -> list:
        return self._spell([list(r) for r in self.db.query(
            "SELECT session_id, benchmark_run_dir FROM copilot_session ORDER BY id")])

    def _run_keys(self) -> list:
        return [r[0] for r in self.db.query(f"SELECT run_key FROM {C.TBL_RUN} ORDER BY run_key")]

    def test_benchmark_results_links_and_counters_are_what_042aab1_wrote_twice_over(self) -> None:
        for _ in range(2):          # the second pass is a re-run over the same root
            stats = cor.CorrelationStats()
            cor.run(self.db, self.root, stats=stats)
            counters = stats.as_dict()
            self.assertEqual(counters.pop("runs_stored"), 5)
            self.assertEqual(counters, STATS_AT_042AAB1)
            self.assertEqual(self._results(), BENCHMARK_ROWS_AT_042AAB1)
            self.assertEqual(self._links(), LINKS_AT_042AAB1)
        self.assertEqual(self.db.query_one(f"SELECT COUNT(*) FROM {C.TBL_BENCHMARK_RESULT}")[0], 5)

    def test_one_run_is_stored_for_each_score_and_none_for_a_rejected_or_missing_one(self) -> None:
        cor.run(self.db, self.root)
        self.assertEqual(self._run_keys(), sorted(self.dir(r) for r in (FULL, BARE, ABSENT, FOREIGN, TIMEOUT)))
        for rel in (BAD_SCORE, NO_SCORE, BAD_RECORD):
            self.assertNotIn(self.dir(rel), self._run_keys())
        full = run_store.load_run(self.db, (C.SOURCE_BENCHMARK, self.dir(FULL)))
        self.assertEqual(full, run_from_record(
            cor.read_run_record(Path(self.dir(FULL)) / C.RUN_RECORD_FILENAME)))
        self.assertEqual((full.outcome, full.agents[0].record.key), ("pass", SESSION_IN_STORE))
        self.assertEqual([type(o.value) for o in full.observations],
                         [bool, bool, bool, float, int, int, int])

    def test_a_session_the_store_does_not_hold_is_not_newly_recorded(self) -> None:
        cor.run(self.db, self.root)
        absent = run_store.load_run(self.db, (C.SOURCE_BENCHMARK, self.dir(ABSENT)))
        self.assertEqual((absent.agents, absent.outcome), ((), "error"))
        stored = [r[0] for r in self.db.query(
            f"SELECT record_key FROM {C.TBL_RUN_AGENT} ORDER BY record_key")]
        self.assertEqual(stored, [SESSION_IN_STORE])
        self.assertNotIn(SESSION_ABSENT, json.dumps(
            [list(r) for r in self.db.query(f"SELECT * FROM {C.TBL_RUN}")]))

    def test_a_rerun_keeps_what_was_added_to_a_run_and_does_not_duplicate_rows(self) -> None:
        cor.run(self.db, self.root)
        counts = {t: self.db.query_one(f"SELECT COUNT(*) FROM {t}")[0] for t in (
            C.TBL_RUN, C.TBL_RUN_AGENT, C.TBL_RUN_SUBJECT, C.TBL_OBSERVATION)}
        self.assertEqual(counts, {C.TBL_RUN: 5, C.TBL_RUN_AGENT: 1, C.TBL_RUN_SUBJECT: 5,
                                  C.TBL_OBSERVATION: 7 + 4 + 2 + 1})
        target = EntityRef(ENTITY_RUN, C.SOURCE_BENCHMARK, self.dir(FULL))
        run_store.add_observation(self.db, Observation(target, "change.verdict", "kept", Authority.HUMAN))
        self.db.commit()
        cor.run(self.db, self.root)
        self.assertEqual([o.value for o in run_store.observations_for(self.db, target, "change.verdict")],
                         ["kept"])
        self.assertEqual(self.db.query_one(f"SELECT COUNT(*) FROM {C.TBL_OBSERVATION}")[0],
                         14 + 1)
        self.assertEqual(self.db.query_one(f"SELECT COUNT(*) FROM {C.TBL_RUN}")[0], 5)

    def test_a_score_that_turns_malformed_later_keeps_the_stored_run_as_it_keeps_its_result(self) -> None:
        cor.run(self.db, self.root)
        (self.root / FULL / C.SCORE_FILENAME).write_text('{"result": "bogus"}', encoding="utf-8")
        stats = cor.CorrelationStats()
        cor.run(self.db, self.root, stats=stats)
        self.assertEqual(stats.runs_stored, 4)
        self.assertEqual(run_store.load_run(self.db, (C.SOURCE_BENCHMARK, self.dir(FULL))).outcome, "pass")
        self.assertEqual(self._results(), BENCHMARK_ROWS_AT_042AAB1)

    def test_a_failure_persists_neither_the_result_nor_the_run(self) -> None:
        from unittest import mock
        with mock.patch.object(run_store, "upsert_run", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                cor.run(self.db, self.root)
        self.db.rollback()
        self.assertEqual(self.db.query_one(f"SELECT COUNT(*) FROM {C.TBL_BENCHMARK_RESULT}")[0], 0)
        self.assertEqual(self.db.query_one(f"SELECT COUNT(*) FROM {C.TBL_RUN}")[0], 0)

    def test_the_command_prints_every_counter_and_stores_the_runs(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = _cmd_correlate(argparse.Namespace(runs_root=self.root, dsn=self.dsn))
        self.assertEqual(code, C.EXIT_OK)
        printed = json.loads(out.getvalue())
        self.assertEqual(printed.pop("runs_stored"), 5)
        self.assertEqual(printed, STATS_AT_042AAB1)
        self.assertEqual(self._run_keys(), sorted(self.dir(r) for r in (FULL, BARE, ABSENT, FOREIGN, TIMEOUT)))
        self.assertEqual(self._results(), BENCHMARK_ROWS_AT_042AAB1)

    def test_ingest_refuses_the_benchmark_source_by_name(self) -> None:
        self.assertIn(C.SOURCE_BENCHMARK, C.DEDICATED_RUN_SOURCES)
        self.assertEqual(C.DEDICATED_RUN_COMMANDS[C.SOURCE_BENCHMARK], "session-analytics correlate")


if __name__ == "__main__":
    unittest.main()
