# Evaluations in Session Analytics (#583). This file holds the judge view,
# FR-21: stored heuristic_label and session_analysis rows read as
# Evaluation(kind="judge"). The evaluation store and command (FR-24) join it
# in a later phase.
#
# Every store is a temp SQLite file holding the claude_code fixture session.

from __future__ import annotations

import unittest

from agentic_records.model import (
    ENTITY_AGENT_RECORD,
    ENTITY_STEP,
    EVAL_KIND_JUDGE,
    EntityRef,
    Evaluation,
    Metric,
)

from session_analytics import constants as C
from session_analytics.adapters import claude_code
from session_analytics.ingest.pipeline import ingest
from session_analytics.judge.contracts import PARSE_BACKEND_ERROR, PARSE_OK, PARSE_OUTER_UNPARSEABLE
from session_analytics.judge.evaluations import judge_evaluations
from session_analytics.relational.db import Database
from session_analytics.tests.support import CLAUDE_CODE_ROOT, RegistryResetTestCase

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
