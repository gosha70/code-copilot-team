# Evaluations in Session Analytics (#583): the judge view (FR-21: stored
# heuristic_label and session_analysis rows read as Evaluation(kind="judge")),
# the evaluation store and the `evaluate` command (FR-24).
#
# Every store is a temp SQLite file holding the claude_code fixture session.

from __future__ import annotations

import io
import datetime
import json
import os
import resource
import shutil
import sqlite3
import stat
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from agentic_records import registry
from agentic_records.compat import from_raw_session
from agentic_records.model import (
    ENTITY_AGENT_RECORD,
    ENTITY_RUN,
    ENTITY_STEP,
    EVAL_KIND_FACTS,
    EVAL_KIND_JUDGE,
    EVAL_KIND_OUTCOME,
    EVAL_STATUS_COMPLETED,
    EVAL_STATUS_FAILED,
    EVAL_STATUS_NOT_MEASURABLE,
    MEASURABLE_LOWER_BOUND,
    MEASURABLE_NO,
    SEVERITY_LOW,
    Authority,
    AgentRecord,
    EntityRef,
    Evaluation,
    Expectation,
    ExpectationState,
    Finding,
    Metric,
    Observation,
    Run,
    from_dict,
    ref_of,
    to_dict,
)

from session_analytics import constants as C
from session_analytics._register import register_all, unregister_all_for_tests
from session_analytics.adapters import claude_code
from session_analytics.adapters.aider import AiderAdapter
from session_analytics.adapters.pi import PiAdapter
from session_analytics.cli import main
from session_analytics.evaluate import evaluate_store
from session_analytics.ingest.pipeline import ingest
from session_analytics.judge.contracts import PARSE_BACKEND_ERROR, PARSE_OK, PARSE_OUTER_UNPARSEABLE
from session_analytics.judge.evaluations import judge_evaluations
from session_analytics.relational import db as db_mod
from session_analytics.relational.db import Database, apply_ddl
from session_analytics.relational.evaluations import list_evaluations, upsert_evaluation
from session_analytics.relational.runs import load_run, upsert_run
from session_analytics.tests import canary as K
from session_analytics.tests.support import (
    CLAUDE_CODE_ROOT,
    FIXTURES,
    RegistryResetTestCase,
)

NATIVE = "sess-tiny-001"
RECORD = EntityRef(ENTITY_AGENT_RECORD, C.COPILOT_CLAUDE_CODE, NATIVE)
RUBRIC = "heuristic-v1"
OLLAMA = "ollama"
MODEL = "qwen-test"
CREATED = "2026-12-08T10:00:00Z"
RESULT_TEXT = "the transcript says something private"


class TestJudgeAsEvaluation(RegistryResetTestCase):
    def setUp(self) -> None:
        super().setUp()
        claude_code.register()
        self.dsn = self.sqlite_dsn()
        ingest(dsn=self.dsn, copilots=[C.COPILOT_CLAUDE_CODE], root=CLAUDE_CODE_ROOT, full=True)
        self.db = Database.connect(self.dsn)
        self.addCleanup(self.db.close)
        self.sid = int(self.db.query_one("SELECT id FROM copilot_session")[0])
        turn = {seq: int(tid) for tid, seq in self.db.query("SELECT id, sequence_num FROM copilot_turn")}
        self.db.execute(
            f"INSERT INTO {C.TBL_HEURISTIC_LABEL} (turn_id, rubric_name, user_corrects_agent, "
            "response_helpful, rework_detected, sentiment, interaction_quality, judge_id, "
            "judge_model, parse_status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (turn[1], RUBRIC, False, True, None, "neutral", 0, OLLAMA, MODEL, PARSE_OK, CREATED))
        self.db.execute(
            f"INSERT INTO {C.TBL_HEURISTIC_LABEL} (turn_id, rubric_name, judge_id, judge_model, "
            "parse_status, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (turn[3], RUBRIC, OLLAMA, MODEL, PARSE_OUTER_UNPARSEABLE, CREATED))
        self.db.execute(
            f"INSERT INTO {C.TBL_SESSION_ANALYSIS} (session_ref, kind, judge_id, judge_model, "
            "prompt_version, transcript_source, transcript_chars, truncated, parse_status, "
            "result_json, error_text, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (self.sid, "summary", OLLAMA, MODEL, "v3", "archive", 1200, False, PARSE_OK,
             f'{{"text": "{RESULT_TEXT}"}}', "an error with private text", CREATED))
        self.db.execute(
            f"INSERT INTO {C.TBL_SESSION_ANALYSIS_MODE} (session_ref, kind, redaction_mode, recorded_at) "
            "VALUES (?, ?, ?, ?)", (self.sid, "summary", C.REDACT_NONE, CREATED))
        self.db.commit()

    def _counts(self) -> tuple[int, int]:
        return (self.db.query_one(f"SELECT COUNT(*) FROM {C.TBL_HEURISTIC_LABEL}")[0],
                self.db.query_one(f"SELECT COUNT(*) FROM {C.TBL_SESSION_ANALYSIS}")[0])

    def test_three_rows_are_three_judge_evaluations_with_their_targets_and_statuses(self) -> None:
        before = self._counts()
        evaluations = judge_evaluations(self.db, self.sid)
        self.assertEqual(self._counts(), before)
        self.assertEqual(before, (2, 1))
        self.assertEqual([(e.kind, e.status) for e in evaluations],
                         [(EVAL_KIND_JUDGE, "completed"), (EVAL_KIND_JUDGE, "failed"),
                          (EVAL_KIND_JUDGE, "completed")])
        self.assertEqual([e.target for e in evaluations], [
            EntityRef(ENTITY_STEP, C.COPILOT_CLAUDE_CODE, f"{NATIVE}#1"),
            EntityRef(ENTITY_STEP, C.COPILOT_CLAUDE_CODE, f"{NATIVE}#5"),
            RECORD,
        ])
        for e in evaluations:
            self.assertEqual((e.judge_model, e.evaluator_id, e.created_at), (MODEL, "judge:ollama", CREATED))

    def test_a_label_carries_one_metric_per_non_null_value_and_its_rubric(self) -> None:
        ok, failed, _ = judge_evaluations(self.db, self.sid)
        self.assertEqual((ok.rubric_id, ok.evaluator_version), (RUBRIC, RUBRIC))
        self.assertEqual(list(ok.metrics), [
            Metric("user_corrects_agent", False), Metric("response_helpful", True),
            Metric("sentiment", "neutral"), Metric("interaction_quality", 0),
        ])
        self.assertIs(ok.metrics[0].value, False)
        self.assertEqual(failed.metrics, ())
        self.assertEqual(failed.rubric_id, RUBRIC)

    def test_a_session_analysis_carries_kind_prompt_version_and_what_it_read(self) -> None:
        analysis = judge_evaluations(self.db, self.sid)[2]
        self.assertEqual((analysis.rubric_id, analysis.evaluator_version), ("summary:v3", "v3"))
        self.assertEqual(dict(analysis.inputs_seen), {
            "transcript_source": "archive", "transcript_chars": 1200, "truncated": False,
            "mode": C.REDACT_NONE,
        })
        self.assertEqual((analysis.metrics, analysis.findings), ((), ()))

    def test_no_result_or_error_text_is_copied(self) -> None:
        for e in judge_evaluations(self.db, self.sid):
            self.assertNotIn("private", repr(e))

    def test_a_session_without_judge_output_or_not_stored_has_no_evaluations(self) -> None:
        self.db.execute(f"DELETE FROM {C.TBL_HEURISTIC_LABEL}")
        self.db.execute(f"DELETE FROM {C.TBL_SESSION_ANALYSIS}")
        self.db.commit()
        self.assertEqual(judge_evaluations(self.db, self.sid), [])
        self.assertEqual(judge_evaluations(self.db, self.sid + 100), [])

    def test_a_label_whose_turn_has_no_step_targets_the_agent_record_and_says_which_turn(self) -> None:
        ok, failed, _ = judge_evaluations(self.db, self.sid)
        self.assertEqual((dict(ok.inputs_seen), dict(failed.inputs_seen)), ({}, {}))
        self.db.execute(f"DELETE FROM {C.TBL_AGENT_STEP}")
        self.db.commit()
        evaluations = judge_evaluations(self.db, self.sid)
        self.assertEqual({e.target for e in evaluations}, {RECORD})
        self.assertEqual([dict(e.inputs_seen).get("turn_seq") for e in evaluations], [1, 3, None])

    def test_a_turn_opened_by_a_tool_call_has_no_step_standing_for_it(self) -> None:
        # Turn 1's message step is gone: only its tool_call and tool_result remain.
        self.db.execute(f"DELETE FROM {C.TBL_AGENT_STEP} WHERE seq = 1")
        self.db.commit()
        first, second, _ = judge_evaluations(self.db, self.sid)
        self.assertEqual(first.target, RECORD)
        self.assertEqual(dict(first.inputs_seen), {"turn_seq": 1})
        self.assertEqual(second.target, EntityRef(ENTITY_STEP, C.COPILOT_CLAUDE_CODE, f"{NATIVE}#5"))

    def test_a_failed_session_analysis_is_a_failed_evaluation(self) -> None:
        self.db.execute(
            f"INSERT INTO {C.TBL_SESSION_ANALYSIS} (session_ref, kind, judge_id, judge_model, "
            "prompt_version, transcript_source, transcript_chars, truncated, parse_status, "
            "result_json, error_text, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (self.sid, "coaching", OLLAMA, MODEL, "v3", "archive", 900, True,
             PARSE_BACKEND_ERROR, None, "timed out", CREATED))
        self.db.commit()
        failed = judge_evaluations(self.db, self.sid)[3]
        self.assertEqual((failed.status, failed.rubric_id, failed.target), ("failed", "coaching:v3", RECORD))
        self.assertEqual(dict(failed.inputs_seen),
                         {"transcript_source": "archive", "transcript_chars": 900, "truncated": True})
        self.assertEqual(self._counts(), (2, 2))

    def test_an_unnamed_judge_and_prompt_version_read_as_unknown(self) -> None:
        self.db.execute(f"UPDATE {C.TBL_SESSION_ANALYSIS} SET judge_id = NULL, prompt_version = NULL, "
                        "truncated = NULL, transcript_chars = NULL")
        self.db.commit()
        analysis = judge_evaluations(self.db, self.sid)[2]
        self.assertEqual((analysis.evaluator_id, analysis.evaluator_version, analysis.rubric_id),
                         ("judge:unknown", "unknown", "summary"))
        self.assertEqual(dict(analysis.inputs_seen), {"transcript_source": "archive", "mode": C.REDACT_NONE})
        self.assertIsInstance(analysis, Evaluation)


if __name__ == "__main__":
    unittest.main()


# ── the evaluation store (FR-24) ───────────────────────────────────────

STAMP = "2026-12-08T09:00:00Z"
OTHER_RECORD = EntityRef(ENTITY_AGENT_RECORD, C.COPILOT_CLAUDE_CODE, "sess-other")
STEP_REF = EntityRef(ENTITY_STEP, C.COPILOT_CLAUDE_CODE, f"{NATIVE}#7")


def _full_evaluation(target: EntityRef = RECORD, evaluator_id: str = "headless.trajectory") -> Evaluation:
    """Every nested field off its default, with a zero, a False, an empty
    string and a None of each kind where the record allows one."""
    return Evaluation(
        evaluator_id=evaluator_id,
        evaluator_version="0.1.0",
        kind=EVAL_KIND_FACTS,
        target=target,
        status=EVAL_STATUS_COMPLETED,
        metrics=(
            Metric("zero", 0),
            Metric("zero_float", 0.0, unit="s"),
            Metric("false", False),
            Metric("empty", ""),
            Metric("unmeasured", None, unit="ms", measurable=MEASURABLE_NO, reason="no stamped step"),
            Metric("bound", 3, measurable=MEASURABLE_LOWER_BOUND, reason="one result has no outcome"),
            Metric("rate", 0.5),
            Metric("big", 2 ** 60),
        ),
        findings=(Finding("TOOL_FAILURE", SEVERITY_LOW, evidence=(STEP_REF, RECORD), count=2),
                  Finding("EDIT_CHURN", SEVERITY_LOW)),
        rubric_id="rubric-1",
        rubric_digest="sha256:" + "a" * 64,
        judge_model="judge-model",
        inputs_seen={"zero": 0, "zero_float": 0.0, "false": False, "empty": "", "none": None,
                     "true": True, "text": "x", "float": 1.5},
        created_at=STAMP,
    )


def _types(values) -> list:
    return [type(v) for v in values]


class _EvaluationDbCase(RegistryResetTestCase):
    def open_store(self) -> Database:
        db = Database.connect(self.sqlite_dsn())
        self.addCleanup(db.close)
        apply_ddl(db)
        return db


class TestEvaluationStore(_EvaluationDbCase):
    def setUp(self) -> None:
        super().setUp()
        self.db = self.open_store()

    def count(self) -> int:
        return self.db.query_one(f"SELECT COUNT(*) FROM {C.TBL_EVALUATION}")[0]

    def test_the_table_is_created_by_the_ddl(self) -> None:
        self.assertIn("ddl/postgres/017_evaluation.sql", db_mod._DDL_FILES)
        self.assertEqual(self.count(), 0)

    def test_storing_twice_leaves_one_row_holding_the_second(self) -> None:
        first = _full_evaluation()
        second = Evaluation("headless.trajectory", "0.2.0", EVAL_KIND_FACTS, RECORD,
                            EVAL_STATUS_NOT_MEASURABLE, inputs_seen={"not_measurable_reason": "r"},
                            created_at="2026-12-09T00:00:00Z")
        upsert_evaluation(self.db, first)
        upsert_evaluation(self.db, second)
        self.db.commit()
        self.assertEqual(self.count(), 1)
        self.assertEqual(list_evaluations(self.db), [second])

    def test_list_returns_records_equal_to_what_was_stored_with_their_types(self) -> None:
        stored = _full_evaluation()
        upsert_evaluation(self.db, stored)
        self.db.commit()
        (got,) = list_evaluations(self.db)
        self.assertEqual(got, stored)
        self.assertEqual(_types(m.value for m in got.metrics), _types(m.value for m in stored.metrics))
        self.assertEqual(_types(m.value for m in got.metrics),
                         [int, float, bool, str, type(None), int, float, int])
        self.assertEqual({k: type(v) for k, v in got.inputs_seen.items()},
                         {k: type(v) for k, v in stored.inputs_seen.items()})
        self.assertEqual({k: type(v) for k, v in got.inputs_seen.items()}["zero_float"], float)
        self.assertIsNone(got.metrics[4].value)
        self.assertEqual(got.metrics[4].measurable, MEASURABLE_NO)
        self.assertEqual(got.findings[0].evidence, (STEP_REF, RECORD))
        self.assertEqual(to_dict(got), to_dict(stored))

    def test_a_pair_is_an_evaluator_and_a_target_and_the_list_is_ordered(self) -> None:
        run_ref = EntityRef(ENTITY_RUN, "auto-build", "r1")
        put = [
            _full_evaluation(OTHER_RECORD, "headless.trajectory"),
            _full_evaluation(RECORD, "headless.trajectory"),
            _full_evaluation(RECORD, "headless.efficiency"),
            _full_evaluation(run_ref, "run.expectations"),
        ]
        for evaluation in put:
            upsert_evaluation(self.db, evaluation)
        self.db.commit()
        self.assertEqual(self.count(), 4)
        self.assertEqual(
            [(e.target.type, e.target.key, e.evaluator_id) for e in list_evaluations(self.db)],
            [(ENTITY_AGENT_RECORD, "sess-other", "headless.trajectory"),
             (ENTITY_AGENT_RECORD, NATIVE, "headless.efficiency"),
             (ENTITY_AGENT_RECORD, NATIVE, "headless.trajectory"),
             (ENTITY_RUN, "r1", "run.expectations")])
        self.assertEqual([e.evaluator_id for e in list_evaluations(self.db, RECORD)],
                         ["headless.efficiency", "headless.trajectory"])
        self.assertEqual(list_evaluations(self.db, EntityRef(ENTITY_AGENT_RECORD, "x", "y")), [])

    def test_a_failure_while_storing_leaves_the_previous_evaluation(self) -> None:
        original = _full_evaluation()
        upsert_evaluation(self.db, original)
        self.db.commit()
        unserialisable = Evaluation("headless.trajectory", "0.2.0", EVAL_KIND_FACTS, RECORD,
                                    EVAL_STATUS_COMPLETED, metrics=(Metric("x", object()),))
        with self.assertRaises(TypeError):
            upsert_evaluation(self.db, unserialisable)
        missing_version = Evaluation("headless.trajectory", None, EVAL_KIND_FACTS, RECORD,
                                     EVAL_STATUS_COMPLETED)
        with self.assertRaises(sqlite3.IntegrityError):
            upsert_evaluation(self.db, missing_version)
        self.db.rollback()
        self.assertEqual(list_evaluations(self.db), [original])

    def test_a_replacement_rolled_back_by_the_caller_leaves_the_previous_evaluation(self) -> None:
        original = _full_evaluation()
        upsert_evaluation(self.db, original)
        self.db.commit()
        upsert_evaluation(self.db, Evaluation("headless.trajectory", "9", EVAL_KIND_FACTS, RECORD,
                                              EVAL_STATUS_FAILED))
        self.db.rollback()
        self.assertEqual(list_evaluations(self.db), [original])


# ── `session-analytics evaluate` (FR-24) ───────────────────────────────

RUN_KEY = "run-eval-1"
RUN_REF = EntityRef(ENTITY_RUN, C.SOURCE_AUTO_BUILD, RUN_KEY)
TRAJECTORY, EFFICIENCY, EXPECTATIONS = "headless.trajectory", "headless.efficiency", "run.expectations"


def _eval_run() -> Run:
    def obs(expectation: str, state: ExpectationState) -> Observation:
        return Observation(RUN_REF, "verifier.unit", state is ExpectationState.MET, Authority.PIPELINE,
                           expectation_id=expectation, state=state)

    return Run(
        C.SOURCE_AUTO_BUILD, RUN_KEY, "auto-build", agents=(),
        expectations=tuple(Expectation(eid, "spec") for eid in ("FR-1", "FR-2", "FR-3", "FR-4")),
        observations=(obs("FR-1", ExpectationState.MET),
                      obs("FR-2", ExpectationState.MET), obs("FR-2", ExpectationState.NOT_MET),
                      obs("FR-3", ExpectationState.WAIVED)),
    )


def _cli(argv: list) -> tuple[int, str, str]:
    unregister_all_for_tests()          # main() registers everything itself
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class _EvaluateCase(RegistryResetTestCase):
    """The claude_code fixture session and one auto-build run in a temp store."""

    mode = C.REDACT_NONE

    def setUp(self) -> None:
        super().setUp()
        register_all()
        self.dsn = self.sqlite_dsn()
        ingest(dsn=self.dsn, copilots=[C.COPILOT_CLAUDE_CODE], root=CLAUDE_CODE_ROOT, full=True,
               redaction_mode=self.mode)
        self.db = Database.connect(self.dsn)
        self.addCleanup(self.db.close)
        self.sid = int(self.db.query_one("SELECT id FROM copilot_session")[0])
        upsert_run(self.db, _eval_run())
        turn = {seq: int(tid) for tid, seq in self.db.query("SELECT id, sequence_num FROM copilot_turn")}
        self.db.execute(
            f"INSERT INTO {C.TBL_HEURISTIC_LABEL} (turn_id, rubric_name, response_helpful, "
            "judge_id, judge_model, parse_status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (turn[1], RUBRIC, True, OLLAMA, MODEL, PARSE_OK, CREATED))
        self.db.commit()
        self.tmp = Path(tempfile.mkdtemp(prefix="cct-sa-evaluate-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def config(self):
        """The configuration of the store's own mode: nothing is tightened."""
        return K.user_config({C.CFG_REDACTION: self.mode})

    def run_command(self, *args: str, config=None) -> tuple[int, list[Evaluation], str]:
        out_path = self.tmp / "out.jsonl"
        with config or self.config():
            code, _, err = _cli(["evaluate", "--db", self.dsn, "--out", str(out_path), *args])
        lines = out_path.read_text(encoding="utf-8").splitlines() if out_path.exists() else []
        return code, [from_dict(Evaluation, json.loads(line)) for line in lines], err


class TestEvaluateCommand(_EvaluateCase):
    def test_every_line_is_an_evaluation_and_the_judge_output_follows_the_rest(self) -> None:
        code, evaluations, err = self.run_command()
        self.assertEqual(code, C.EXIT_OK, err)
        self.assertEqual(
            [(e.evaluator_id, e.target.type, e.status) for e in evaluations],
            [(EFFICIENCY, ENTITY_AGENT_RECORD, EVAL_STATUS_COMPLETED),
             (TRAJECTORY, ENTITY_AGENT_RECORD, EVAL_STATUS_COMPLETED),
             (EXPECTATIONS, ENTITY_RUN, EVAL_STATUS_COMPLETED),
             ("judge:ollama", ENTITY_STEP, EVAL_STATUS_COMPLETED)])
        self.assertEqual(evaluations[-1].kind, EVAL_KIND_JUDGE)
        self.assertEqual(err.strip(), "evaluations: 4 written, 0 failed, 0 unreadable without a reference")

    def test_the_trajectory_of_the_fixture_session_under_none(self) -> None:
        _, evaluations, _ = self.run_command()
        trajectory = next(e for e in evaluations if e.evaluator_id == TRAJECTORY)
        self.assertEqual(trajectory.target, RECORD)
        self.assertEqual(trajectory.kind, EVAL_KIND_FACTS)
        self.assertEqual(trajectory.metrics, (
            Metric("repeated_commands", 0), Metric("edit_churn", 0), Metric("failures_observed", 1)))
        self.assertEqual(trajectory.findings, (
            Finding("TOOL_FAILURE", "medium", evidence=(EntityRef(ENTITY_STEP, C.COPILOT_CLAUDE_CODE, f"{NATIVE}#7"),)),))

    def test_the_efficiency_of_the_fixture_session(self) -> None:
        _, evaluations, _ = self.run_command()
        efficiency = next(e for e in evaluations if e.evaluator_id == EFFICIENCY)
        self.assertEqual(efficiency.metrics, (
            Metric("idle_waits", 0),
            Metric("idle_wait_seconds_total", 0.0, unit="s"),
            Metric("time_ms.message", 2000, unit="ms"),
            Metric("time_ms.prompt", 3000, unit="ms"),
            Metric("time_ms.tool_result", 0, unit="ms"),
            Metric("steps_without_time", 2),
        ))

    def test_the_expectations_of_the_stored_run(self) -> None:
        _, evaluations, _ = self.run_command()
        expectations = next(e for e in evaluations if e.evaluator_id == EXPECTATIONS)
        self.assertEqual((expectations.target, expectations.kind), (RUN_REF, EVAL_KIND_OUTCOME))
        self.assertEqual(expectations.metrics, (
            Metric("expectation.FR-1.state", "met"),
            Metric("expectation.FR-2.state", "not_met"),
            Metric("expectation.FR-3.state", "waived"),
            Metric("expectation.FR-4.state", "unevaluated"),
            Metric("expectations_met", 1), Metric("expectations_not_met", 1),
            Metric("expectations_unknown", 0), Metric("expectations_waived", 1),
            Metric("expectations_unevaluated", 1),
            Metric("rate", 0.5),
        ))

    def test_what_the_command_wrote_is_what_it_stored(self) -> None:
        _, evaluations, _ = self.run_command()
        stored = list_evaluations(self.db)
        self.assertEqual(len(stored), 3)
        self.assertEqual(sorted(stored, key=lambda e: e.evaluator_id),
                         sorted((e for e in evaluations if e.kind != EVAL_KIND_JUDGE),
                                key=lambda e: e.evaluator_id))

    def test_running_again_replaces_and_never_duplicates(self) -> None:
        self.run_command()
        self.run_command()
        rows = self.db.query_one(f"SELECT COUNT(*) FROM {C.TBL_EVALUATION}")[0]
        self.assertEqual(rows, 3)

    def test_without_out_the_lines_go_to_stdout(self) -> None:
        with self.config():
            code, out, _ = _cli(["evaluate", "--db", self.dsn])
        self.assertEqual(code, C.EXIT_OK)
        lines = out.splitlines()
        self.assertEqual(len(lines), 4)
        for line in lines:
            from_dict(Evaluation, json.loads(line))

    def test_session_scope_evaluates_that_session_and_its_judge_output_only(self) -> None:
        code, evaluations, _ = self.run_command("--session", str(self.sid))
        self.assertEqual(code, C.EXIT_OK)
        self.assertEqual([e.evaluator_id for e in evaluations], [EFFICIENCY, TRAJECTORY, "judge:ollama"])

    def test_run_scope_evaluates_that_run_only(self) -> None:
        code, evaluations, _ = self.run_command("--run", RUN_KEY)
        self.assertEqual(code, C.EXIT_OK)
        self.assertEqual([e.evaluator_id for e in evaluations], [EXPECTATIONS])

    def _second_session(self) -> int:
        """A second stored session and a second run, so a scope has something to leave out."""
        ingest(dsn=self.dsn, copilots=[C.COPILOT_AIDER], root=FIXTURES / "aider", full=True)
        other = EntityRef(ENTITY_RUN, C.SOURCE_AUTO_BUILD, "other-run:1")
        upsert_run(self.db, Run(C.SOURCE_AUTO_BUILD, "other-run:1", "auto-build", agents=(),
                                expectations=(Expectation("FR-1", "spec"),),
                                observations=(Observation(other, "verifier.unit", True, Authority.PIPELINE,
                                                          expectation_id="FR-1",
                                                          state=ExpectationState.MET),)))
        self.db.commit()
        return int(self.db.query_one(
            "SELECT id FROM copilot_session WHERE copilot = ?", (C.COPILOT_AIDER,))[0])

    def test_session_scope_computes_stores_and_writes_exactly_that_session(self) -> None:
        other = self._second_session()
        code, written, _ = self.run_command("--session", str(self.sid))
        self.assertEqual(code, C.EXIT_OK)
        self.assertIn(RECORD, {e.target for e in written})
        self.assertEqual({e.target.source_id for e in written}, {C.COPILOT_CLAUDE_CODE})
        self.assertNotIn(ENTITY_RUN, {e.target.type for e in written})
        stored = {e.target for e in list_evaluations(self.db)}
        self.assertEqual(stored, {RECORD})
        self.assertNotIn(C.COPILOT_AIDER, {t.source_id for t in stored})
        self.assertEqual(self.db.query_one(f"SELECT COUNT(*) FROM {C.TBL_EVALUATION}")[0],
                         len(list_evaluations(self.db, RECORD)))
        self.assertNotEqual(other, self.sid)

    def test_run_scope_computes_stores_and_writes_exactly_that_run(self) -> None:
        self._second_session()
        code, written, _ = self.run_command("--run", RUN_KEY)
        self.assertEqual(code, C.EXIT_OK)
        self.assertEqual({e.target for e in written}, {RUN_REF})
        self.assertEqual({e.target for e in list_evaluations(self.db)}, {RUN_REF})

    def test_naming_something_that_is_not_stored_is_a_usage_error(self) -> None:
        for args in (("--session", "9999"), ("--run", "nope")):
            with self.subTest(args=args):
                code, evaluations, err = self.run_command(*args)
                self.assertEqual((code, evaluations), (C.EXIT_USAGE, []))
                self.assertIn("error:", err)
        self.assertEqual(self.db.query_one(f"SELECT COUNT(*) FROM {C.TBL_EVALUATION}")[0], 0)

    def test_an_out_that_is_a_directory_is_a_usage_error(self) -> None:
        with self.config():
            code, _, err = _cli(["evaluate", "--db", self.dsn, "--out", str(self.tmp)])
        self.assertEqual(code, C.EXIT_USAGE)
        self.assertIn("--out", err)

    def test_an_out_that_cannot_be_written_is_refused_before_anything_is_stored(self) -> None:
        blocker = self.tmp / "a-file"
        blocker.write_text("x", encoding="utf-8")
        with self.config():
            code, _, err = _cli(["evaluate", "--db", self.dsn, "--out", str(blocker / "out.jsonl")])
        self.assertEqual(code, C.EXIT_USAGE)
        self.assertIn("--out", err)
        self.assertNotIn("Traceback", err)
        self.assertEqual(self.db.query_one(f"SELECT COUNT(*) FROM {C.TBL_EVALUATION}")[0], 0)
        self.assertFalse((blocker / "out.jsonl").exists())

    def test_a_probe_of_a_new_out_leaves_no_file_behind_when_the_run_is_refused(self) -> None:
        out = self.tmp / "deeper" / "out.jsonl"
        with self.config():
            code, _, _ = _cli(["evaluate", "--db", self.dsn, "--session", "9999", "--out", str(out)])
        self.assertEqual(code, C.EXIT_USAGE)
        self.assertFalse(out.exists())

    def _run_with_a_full_disk(self, out: Path) -> tuple[int, str]:
        """`evaluate --out`, with every file capped at a few bytes once the
        results are stored: the write of the output fails partway."""
        soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)

        def store_then_cap(*args, **kwargs):
            results = evaluate_store(*args, **kwargs)
            resource.setrlimit(resource.RLIMIT_FSIZE, (16, hard))
            return results

        try:
            with self.config(), mock.patch("session_analytics.evaluate.evaluate_store", store_then_cap):
                code, _, err = _cli(["evaluate", "--db", self.dsn, "--out", str(out)])
        finally:
            resource.setrlimit(resource.RLIMIT_FSIZE, (soft, hard))
        return code, err

    def test_a_write_that_fails_midway_leaves_no_partial_and_no_temporary_file(self) -> None:
        out = self.tmp / "out.jsonl"
        for before in (None, "the previous output\n"):
            with self.subTest(before=before):
                if before is not None:
                    out.write_text(before, encoding="utf-8")
                code, err = self._run_with_a_full_disk(out)
                self.assertEqual(code, C.EXIT_RUNTIME)
                self.assertIn("could not write --out", err)
                self.assertEqual({p.name: p.read_text(encoding="utf-8") for p in self.tmp.iterdir()},
                                 {} if before is None else {"out.jsonl": before})

    def test_replacing_an_out_keeps_its_permissions_and_a_link_to_it(self) -> None:
        real, link = self.tmp / "real.jsonl", self.tmp / "out.jsonl"
        real.write_text("the previous output\n", encoding="utf-8")
        real.chmod(0o640)
        link.symlink_to(real)
        code, evaluations, err = self.run_command()
        self.assertEqual((code, len(evaluations)), (C.EXIT_OK, 4), err)
        self.assertTrue(link.is_symlink())
        self.assertEqual(stat.S_IMODE(real.stat().st_mode), 0o640)
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), ["out.jsonl", "real.jsonl"])

    def test_an_out_that_is_a_device_is_written_not_replaced(self) -> None:
        with self.config():
            code, _, err = _cli(["evaluate", "--db", self.dsn, "--out", os.devnull])
        self.assertEqual(code, C.EXIT_OK, err)
        self.assertFalse(Path(os.devnull).is_file())

    @unittest.skipIf(os.geteuid() == 0, "root writes anywhere")
    def test_an_out_whose_directory_takes_no_new_file_is_refused_before_anything_is_stored(self) -> None:
        folder = self.tmp / "fixed"
        folder.mkdir()
        out = folder / "out.jsonl"
        out.write_text("the previous output\n", encoding="utf-8")
        folder.chmod(0o500)
        self.addCleanup(folder.chmod, 0o700)
        with self.config():
            code, _, err = _cli(["evaluate", "--db", self.dsn, "--out", str(out)])
        self.assertEqual(code, C.EXIT_USAGE)
        self.assertIn("--out cannot be written", err)
        self.assertEqual(out.read_text(encoding="utf-8"), "the previous output\n")
        self.assertEqual(self.db.query_one(f"SELECT COUNT(*) FROM {C.TBL_EVALUATION}")[0], 0)

    def test_no_text_the_store_holds_reaches_the_output(self) -> None:
        self.db.execute(f"UPDATE {C.TBL_AGENT_STEP} SET text = ?, output = ?", (RESULT_TEXT, RESULT_TEXT))
        self.db.commit()
        _, evaluations, _ = self.run_command()
        self.assertNotIn("private", json.dumps([to_dict(e) for e in evaluations]))


class TestEvaluateUnderCode(_EvaluateCase):
    mode = C.REDACT_CODE

    def test_the_trajectory_is_not_measurable_because_tool_input_was_not_kept(self) -> None:
        _, evaluations, _ = self.run_command()
        by_id = {e.evaluator_id: e for e in evaluations}
        trajectory = by_id[TRAJECTORY]
        self.assertEqual(trajectory.status, EVAL_STATUS_NOT_MEASURABLE)
        self.assertEqual(trajectory.metrics, ())
        self.assertEqual(trajectory.inputs_seen["not_measurable_reason"],
                         "capability not True on the record: tool_input")
        self.assertEqual(by_id[EFFICIENCY].status, EVAL_STATUS_COMPLETED)
        self.assertEqual(by_id[EXPECTATIONS].status, EVAL_STATUS_COMPLETED)


class TestEvaluateFloorsAndFailures(_EvaluateCase):
    def project_path(self) -> Path:
        return Path(self.db.query_one("SELECT project_path FROM copilot_session")[0])

    def evaluate(self, **kwargs):
        return evaluate_store(self.dsn, clock=STAMP, **kwargs)

    def test_a_project_opted_out_since_ingest_gets_nothing_computed_stored_or_written(self) -> None:
        with K.user_config(K.config_for(self.project_path(), ingest_off=True)):
            results = self.evaluate()
            by_session = self.evaluate(session=self.sid)
        _, evaluations, _ = self.run_command(
            config=K.user_config(K.config_for(self.project_path(), ingest_off=True)))
        self.assertEqual([(e.evaluator_id, e.target.type) for e in results], [(EXPECTATIONS, ENTITY_RUN)])
        self.assertEqual([e.evaluator_id for e in evaluations], [EXPECTATIONS])
        self.assertEqual([e.target for e in list_evaluations(self.db)], [RUN_REF])
        self.assertEqual(by_session, [])

    def test_a_project_tightened_since_ingest_is_evaluated_as_its_text_may_leave(self) -> None:
        with K.user_config(K.config_for(self.project_path(), project_mode=C.REDACT_CODE)):
            results = {e.evaluator_id: e for e in self.evaluate(session=self.sid)}
        self.assertEqual(results[TRAJECTORY].status, EVAL_STATUS_NOT_MEASURABLE)
        self.assertEqual(results[EFFICIENCY].status, EVAL_STATUS_COMPLETED)
        # The same session, not tightened, is measurable.
        with K.user_config(K.config_for(self.project_path(), project_mode=C.REDACT_NONE)):
            self.assertEqual({e.evaluator_id: e.status for e in self.evaluate(session=self.sid)}[TRAJECTORY],
                             EVAL_STATUS_COMPLETED)

    def test_the_clock_is_stamped_on_every_stored_result(self) -> None:
        with self.config():
            results = self.evaluate()
        self.assertEqual({e.created_at for e in results if e.kind != EVAL_KIND_JUDGE}, {STAMP})
        self.assertEqual({e.created_at for e in list_evaluations(self.db)}, {STAMP})

    def test_one_failing_evaluator_gives_a_failed_evaluation_and_the_others_still_run(self) -> None:
        class Boom:
            evaluator_id = "boom"
            version = "3"
            kind = EVAL_KIND_OUTCOME
            requires = frozenset()

            def applies_to(self, target):
                return True

            def evaluate(self, target, ctx):
                raise RuntimeError(RESULT_TEXT)

        class Misaddressed(Boom):
            evaluator_id = "misaddressed"

            def evaluate(self, target, ctx):
                return Evaluation(self.evaluator_id, self.version, self.kind, OTHER_RECORD,
                                  EVAL_STATUS_COMPLETED)

        registry.register_evaluator("boom", Boom)
        registry.register_evaluator("misaddressed", Misaddressed)
        with self.config():
            results = self.evaluate()
        by_pair = {(e.evaluator_id, e.target.type): e for e in results}
        for evaluator_id in ("boom", "misaddressed"):
            for target_type in (ENTITY_AGENT_RECORD, ENTITY_RUN):
                failed = by_pair[(evaluator_id, target_type)]
                self.assertEqual(failed.status, EVAL_STATUS_FAILED)
                self.assertEqual((failed.kind, failed.evaluator_version), (EVAL_KIND_OUTCOME, "3"))
        self.assertEqual(dict(by_pair[("boom", ENTITY_RUN)].inputs_seen), {"error_type": "RuntimeError"})
        self.assertEqual(dict(by_pair[("misaddressed", ENTITY_RUN)].inputs_seen), {"error_type": "ValueError"})
        self.assertNotIn(RESULT_TEXT, json.dumps([to_dict(e) for e in results]))
        self.assertEqual(by_pair[(TRAJECTORY, ENTITY_AGENT_RECORD)].status, EVAL_STATUS_COMPLETED)
        self.assertEqual(by_pair[(EXPECTATIONS, ENTITY_RUN)].status, EVAL_STATUS_COMPLETED)
        self.assertEqual(len(list_evaluations(self.db)), 3 + 4)

    def test_a_value_the_store_cannot_write_fails_its_pair_and_the_pass_completes(self) -> None:
        """Mixed-type keys pass a plain ``json.dumps`` and fail the store's
        ``sort_keys`` one: the check must be the store's own serialiser."""
        class MixedKeys:
            evaluator_id = "mixed-keys"
            version = "2"
            kind = EVAL_KIND_OUTCOME
            requires = frozenset()

            def applies_to(self, target):
                return True

            def evaluate(self, target, ctx):
                return Evaluation(self.evaluator_id, self.version, self.kind, ref_of(target),
                                  EVAL_STATUS_COMPLETED, inputs_seen={1: "a", "b": "c"})

        registry.register_evaluator("mixed-keys", MixedKeys)
        with self.config():
            results = self.evaluate()
        by_pair = {(e.evaluator_id, e.target.type): e for e in results}
        for target_type in (ENTITY_AGENT_RECORD, ENTITY_RUN):
            failed = by_pair[("mixed-keys", target_type)]
            self.assertEqual(failed.status, EVAL_STATUS_FAILED)
            self.assertEqual(dict(failed.inputs_seen), {"error_type": "TypeError"})
        self.assertEqual(by_pair[(TRAJECTORY, ENTITY_AGENT_RECORD)].status, EVAL_STATUS_COMPLETED)
        self.assertEqual(by_pair[(EXPECTATIONS, ENTITY_RUN)].status, EVAL_STATUS_COMPLETED)
        stored = {(e.evaluator_id, e.target.type): e.status for e in list_evaluations(self.db)}
        self.assertEqual(stored[("mixed-keys", ENTITY_RUN)], EVAL_STATUS_FAILED)
        self.assertEqual(len(stored), 3 + 2)

    def _register_scalar_evaluator(self, evaluator_id: str, **fields) -> None:
        class Scalar:
            version = "1"
            kind = EVAL_KIND_FACTS
            requires = frozenset()

            def applies_to(self, target):
                return isinstance(target, Run)

            def evaluate(self, target, ctx):
                return Evaluation(**{"evaluator_id": evaluator_id, "evaluator_version": "1",
                                     "kind": EVAL_KIND_FACTS, "target": ref_of(target),
                                     "status": EVAL_STATUS_COMPLETED, **fields})

        Scalar.evaluator_id = evaluator_id
        registry.register_evaluator(evaluator_id, Scalar)

    def test_a_scalar_the_store_cannot_write_fails_that_pair_not_the_pass(self) -> None:
        bad = {
            "bad-version-none": {"evaluator_version": None},
            "bad-version-int": {"evaluator_version": 5},
            "bad-created-at": {"created_at": 12},
            "bad-rubric": {"rubric_id": ["a"]},
            "metric-nan": {"metrics": (Metric("m", float("nan")),)},
            "metric-inf": {"metrics": (Metric("m", float("inf")),)},
            "metric-neg-inf": {"metrics": (Metric("m", float("-inf")),)},
            "inputs-nan": {"inputs_seen": {"x": float("nan")}},
        }
        for evaluator_id, fields in bad.items():
            self._register_scalar_evaluator(evaluator_id, **fields)
        with self.config():
            results = self.evaluate()
        by_id = {e.evaluator_id: e for e in results}
        for evaluator_id in bad:
            with self.subTest(evaluator=evaluator_id):
                self.assertEqual(by_id[evaluator_id].status, EVAL_STATUS_FAILED)
                self.assertEqual(set(by_id[evaluator_id].inputs_seen), {"error_type"})
        self.assertEqual(by_id[EXPECTATIONS].status, EVAL_STATUS_COMPLETED)
        self.assertEqual(by_id[TRAJECTORY].status, EVAL_STATUS_COMPLETED)
        for table_text in self.db.query(
                f"SELECT metrics_json, findings_json, inputs_seen_json FROM {C.TBL_EVALUATION}"):
            for text in table_text:
                json.loads(text, parse_constant=self._refuse_constant)

    @staticmethod
    def _refuse_constant(name: str):
        raise AssertionError(f"{name} is not valid JSON")

    def test_a_finite_metric_of_zero_is_still_a_metric(self) -> None:
        self._register_scalar_evaluator("zero-metric", metrics=(Metric("m", 0.0),))
        with self.config():
            results = {e.evaluator_id: e for e in self.evaluate()}
        self.assertEqual(results["zero-metric"].status, EVAL_STATUS_COMPLETED)

    def test_a_failure_replaces_the_previous_evaluation_of_that_pair(self) -> None:
        with self.config():
            self.evaluate()
        self.assertEqual(
            {e.status for e in list_evaluations(self.db, RECORD)}, {EVAL_STATUS_COMPLETED})

        class Broken:
            evaluator_id = TRAJECTORY
            version = "7"
            kind = EVAL_KIND_FACTS
            requires = frozenset()

            def applies_to(self, target):
                return isinstance(target, AgentRecord)

            def evaluate(self, target, ctx):
                raise ValueError("x")

        registry._reset_for_tests()
        registry.register_evaluator(TRAJECTORY, Broken)
        with self.config():
            self.evaluate()
        only = [e for e in list_evaluations(self.db, RECORD) if e.evaluator_id == TRAJECTORY]
        self.assertEqual([(e.status, e.evaluator_version) for e in only], [(EVAL_STATUS_FAILED, "7")])

    def test_an_evaluation_that_cannot_be_stored_fails_that_pair_and_not_the_pass(self) -> None:
        with self.config():
            self.evaluate()
        before = list_evaluations(self.db)

        class Unserialisable:
            evaluator_id = "unserialisable"
            version = "1"
            kind = EVAL_KIND_FACTS
            requires = frozenset()

            def applies_to(self, target):
                return isinstance(target, Run)

            def evaluate(self, target, ctx):
                return Evaluation(self.evaluator_id, self.version, self.kind, ref_of(target),
                                  EVAL_STATUS_COMPLETED,
                                  metrics=(Metric("when", datetime.date(2026, 12, 8)),))

        class UnknownStatus(Unserialisable):
            evaluator_id = "unknown-status"

            def evaluate(self, target, ctx):
                return Evaluation(self.evaluator_id, self.version, self.kind, ref_of(target), "weird")

        class LongKind(Unserialisable):
            evaluator_id = "long-kind"

            def evaluate(self, target, ctx):
                return Evaluation(self.evaluator_id, self.version, "k" * 40, ref_of(target),
                                  EVAL_STATUS_COMPLETED)

        for cls in (Unserialisable, UnknownStatus, LongKind):
            registry.register_evaluator(cls.evaluator_id, cls)
        with self.config():
            results = self.evaluate()
        failed = {e.evaluator_id: e for e in results if e.status == EVAL_STATUS_FAILED}
        self.assertEqual(sorted(failed), ["long-kind", "unknown-status", "unserialisable"])
        self.assertEqual({e.evaluator_id: dict(e.inputs_seen) for e in failed.values()}, {
            "unserialisable": {"error_type": "TypeError"},
            "unknown-status": {"error_type": "ValueError"},
            "long-kind": {"error_type": "ValueError"}})
        self.assertEqual(
            [e.evaluator_id for e in results if e.status == EVAL_STATUS_COMPLETED and e.kind != EVAL_KIND_JUDGE],
            [EFFICIENCY, TRAJECTORY, EXPECTATIONS])
        stored = list_evaluations(self.db)
        self.assertEqual([e for e in stored if e.evaluator_id in (EFFICIENCY, TRAJECTORY, EXPECTATIONS)],
                         [e for e in before if e.evaluator_id in (EFFICIENCY, TRAJECTORY, EXPECTATIONS)])
        self.assertEqual(len(stored), len(before) + 3)

    def test_a_threshold_that_is_not_a_number_fails_that_pair_through_the_store(self) -> None:
        from agentic_records.builtin.evaluators import HeadlessEfficiency

        class BadThreshold(HeadlessEfficiency):
            def evaluate(self, target, ctx):
                return super().evaluate(target, {**ctx, "config": {EFFICIENCY: {"idle_wait_seconds": None}}})

        registry._reset_for_tests()
        from agentic_records.builtin import register_builtins
        register_builtins()
        registry._REGISTRIES[registry.KIND_EVALUATOR][EFFICIENCY] = BadThreshold
        with self.config():
            results = {(e.evaluator_id, e.target.type): e for e in self.evaluate()}
        failed = results[(EFFICIENCY, ENTITY_AGENT_RECORD)]
        self.assertEqual((failed.status, dict(failed.inputs_seen)),
                         (EVAL_STATUS_FAILED, {"error_type": "ValueError"}))
        self.assertEqual(results[(TRAJECTORY, ENTITY_AGENT_RECORD)].status, EVAL_STATUS_COMPLETED)
        self.assertEqual(results[(EXPECTATIONS, ENTITY_RUN)].status, EVAL_STATUS_COMPLETED)

    def test_a_context_without_a_clock_does_not_break_the_failure_handler(self) -> None:
        from session_analytics.evaluate import _evaluate_pair

        class Boom:
            evaluator_id = "boom"
            version = "1"
            kind = EVAL_KIND_FACTS
            requires = frozenset()

            def applies_to(self, target):
                return True

            def evaluate(self, target, ctx):
                raise RuntimeError("x")

        registry.register_evaluator("boom", Boom)
        failed = _evaluate_pair("boom", load_run(self.db, (C.SOURCE_AUTO_BUILD, RUN_KEY)), {})
        self.assertEqual(failed.status, EVAL_STATUS_FAILED)
        self.assertIsNone(failed.created_at)
        upsert_evaluation(self.db, failed)
        self.db.commit()
        (stored,) = [e for e in list_evaluations(self.db) if e.evaluator_id == "boom"]
        self.assertIsNone(stored.created_at)

    def test_a_record_that_cannot_be_read_or_referenced_is_counted_and_reported(self) -> None:
        self.db.commit()
        self.db.execute("PRAGMA foreign_keys = OFF")     # an orphaned record, as a damaged store has
        self.db.execute("DELETE FROM copilot_session WHERE id = ?", (self.sid,))
        self.db.commit()
        stats: dict = {}
        with self.config(), self.assertLogs("session_analytics.evaluate", "WARNING") as logs:
            results = evaluate_store(self.dsn, clock=STAMP, stats=stats)
        self.assertEqual(stats, {C.EVALUATE_UNREADABLE: 1})
        self.assertIn(f"session row {self.sid} ", logs.output[0])
        self.assertEqual([e.evaluator_id for e in results], [EXPECTATIONS])
        _, _, err = self.run_command()
        self.assertEqual(err.strip(), "evaluations: 1 written, 0 failed, 1 unreadable without a reference")

    def test_an_unreadable_record_is_one_failed_evaluation_and_the_pass_goes_on(self) -> None:
        self.db.execute(f"UPDATE {C.TBL_AGENT_RECORD} SET capabilities_json = ?", ("{not json " + RESULT_TEXT,))
        self.db.commit()
        with self.config():
            results = self.evaluate()
        unreadable = [e for e in results if e.evaluator_id == C.EVALUATOR_LOAD]
        self.assertEqual(len(unreadable), 1)
        self.assertEqual((unreadable[0].status, unreadable[0].target), (EVAL_STATUS_FAILED, RECORD))
        self.assertEqual(dict(unreadable[0].inputs_seen), {"error_type": "JSONDecodeError"})
        self.assertNotIn(RESULT_TEXT, json.dumps([to_dict(e) for e in results]))
        self.assertIn(EXPECTATIONS, [e.evaluator_id for e in results])
        self.assertEqual([e.target for e in list_evaluations(self.db)], [RUN_REF])


# ── what a source declares is what its records deliver ─────────────────


class TestDeclaredCapabilitiesAreDelivered(unittest.TestCase):
    """The capabilities the evaluators of this phase require — tool_input,
    timestamps — and the cost one of them reads: a declared True is
    delivered by the records from_raw_session produces."""

    def record_of(self, adapter, root):
        (ref,) = adapter.discover(root)
        return from_raw_session(adapter.load(ref), capabilities=adapter.capabilities)

    def test_claude_code_delivers_tool_input_and_timestamps(self) -> None:
        adapter = claude_code.ClaudeCodeAdapter()
        record = self.record_of(adapter, CLAUDE_CODE_ROOT)
        self.assertIs(adapter.capabilities.tool_input, True)
        self.assertIs(adapter.capabilities.timestamps, True)
        calls = [s for s in record.steps if s.type.value == "tool_call"]
        self.assertEqual(len(calls), 2)
        self.assertTrue(all(isinstance(s.input, dict) for s in calls))
        self.assertTrue(any(s.ts is not None and s.ts_basis.value == "observed" for s in record.steps))
        self.assertIs(adapter.capabilities.cost, False)
        self.assertIsNone(record.usage)

    def test_pi_delivers_timestamps_and_the_cost_it_declares(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="cct-sa-pi-"))
        self.addCleanup(shutil.rmtree, root, True)
        (root / "proj" / ".cct").mkdir(parents=True)
        rows = [
            {"at": "2026-08-01T00:00:00Z", "correlationId": "c", "workerId": "w1", "parentSessionId": "s",
             "childSessionId": "x", "depth": 1, "verification": "passed", "childStatus": "ok", "costUsd": 0.0},
            {"at": "2026-08-01T00:01:00Z", "correlationId": "c", "workerId": "w2", "parentSessionId": "s",
             "childSessionId": "y", "depth": 1, "verification": "passed", "childStatus": "ok", "costUsd": 0.25},
        ]
        (root / "proj" / ".cct" / "worker-analytics.jsonl").write_text(
            "".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
        adapter = PiAdapter(default_root=root)
        record = self.record_of(adapter, root)
        self.assertIs(adapter.capabilities.timestamps, True)
        self.assertIs(adapter.capabilities.cost, True)
        self.assertIs(adapter.capabilities.tool_input, False)
        self.assertEqual([s.ts for s in record.steps], ["2026-08-01T00:00:00Z", "2026-08-01T00:01:00Z"])
        self.assertEqual(record.usage.cost, 0.25)
        self.assertEqual(record.usage.cost_unit, "usd")
        self.assertIs(type(record.usage.cost), float)
        self.assertTrue(all(s.input is None for s in record.steps))

    def test_pi_without_a_cost_in_its_source_claims_no_usage(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="cct-sa-pi-"))
        self.addCleanup(shutil.rmtree, root, True)
        (root / "proj" / ".cct").mkdir(parents=True)
        row = {"at": "2026-08-01T00:00:00Z", "correlationId": "c", "workerId": "w", "parentSessionId": "s",
               "childSessionId": "x", "depth": 1, "verification": "passed", "childStatus": "ok"}
        (root / "proj" / ".cct" / "worker-analytics.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
        self.assertIsNone(self.record_of(PiAdapter(default_root=root), root).usage)

    def test_aider_declares_none_of_them_and_delivers_none(self) -> None:
        adapter = AiderAdapter()
        record = self.record_of(adapter, FIXTURES / "aider")
        self.assertIs(adapter.capabilities.tool_input, False)
        self.assertIsNone(adapter.capabilities.timestamps)
        self.assertIsNone(adapter.capabilities.cost)
        self.assertTrue(all(s.input is None and s.ts is None for s in record.steps))
        self.assertIsNone(record.usage)


if __name__ == "__main__":
    unittest.main()
