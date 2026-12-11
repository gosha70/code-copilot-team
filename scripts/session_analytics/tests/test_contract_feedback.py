# Feedback on any record (#583, FR-20): a Feedback targets a run, an
# agent_record, a step, an artifact, a subject or an observation under the
# rules feedback.py already had, and the session, turn and tool-call
# functions, payloads and export are what they were.
#
# Every store is a temp SQLite file holding the claude_code fixture session.

from __future__ import annotations

import unittest

from agentic_records.model import (
    ENTITY_AGENT_RECORD,
    ENTITY_ARTIFACT,
    ENTITY_OBSERVATION,
    ENTITY_RUN,
    ENTITY_STEP,
    ENTITY_SUBJECT,
    Authority,
    EntityRef,
    Feedback,
    Observation,
    Run,
)

from session_analytics import constants as C
from session_analytics import export as exp
from session_analytics import feedback as fb
from session_analytics.adapters import claude_code
from session_analytics.ingest.pipeline import ingest
from session_analytics.relational import db as dbmod
from session_analytics.relational import runs as run_store
from session_analytics.relational.db import Database
from session_analytics.tests.support import CLAUDE_CODE_ROOT, RegistryResetTestCase

NATIVE = "sess-tiny-001"
RUN_KEY = "feat-1:4242-1"
HUMAN = C.FEEDBACK_SOURCE_HUMAN
LEGACY_KEYS = {
    "id", "session_id", "sequence_num", "tool_sequence_num", "name", "value", "rationale",
    "source_type", "source_id", "supersedes", "superseded_by", "created_at",
}


class _Store(RegistryResetTestCase):
    def setUp(self) -> None:
        super().setUp()
        claude_code.register()
        self.dsn = self.sqlite_dsn()
        ingest(dsn=self.dsn, copilots=[C.COPILOT_CLAUDE_CODE], root=CLAUDE_CODE_ROOT, full=True)
        self.db = Database.connect(self.dsn)
        self.addCleanup(self.db.close)
        self.sid = int(self.db.query_one("SELECT id FROM copilot_session")[0])
        run_store.upsert_run(self.db, Run(C.SOURCE_AUTO_BUILD, RUN_KEY, "auto-build", ()))
        self.obs_id = run_store.add_observation(self.db, Observation(
            EntityRef(ENTITY_RUN, C.SOURCE_AUTO_BUILD, RUN_KEY), "change.merged", True, Authority.HUMAN))
        self.db.commit()
        self.run = EntityRef(ENTITY_RUN, C.SOURCE_AUTO_BUILD, RUN_KEY)
        self.step = EntityRef(ENTITY_STEP, C.COPILOT_CLAUDE_CODE, f"{NATIVE}#2")
        self.observation = EntityRef(ENTITY_OBSERVATION, C.SOURCE_AUTO_BUILD, str(self.obs_id))
        self.artifact = EntityRef(ENTITY_ARTIFACT, "auto-build", "ledger/verification.json")
        self.subject = EntityRef(ENTITY_SUBJECT, "auto-build", "task:feat-1")
        self.record = EntityRef(ENTITY_AGENT_RECORD, C.COPILOT_CLAUDE_CODE, NATIVE)

    def feedback(self, target: EntityRef, name: str = "note", value=" x ", **kw) -> Feedback:
        kw.setdefault("source", HUMAN)
        kw.setdefault("source_id", "gosha")
        return Feedback(target, name, value, **kw)


class TestEntityFeedback(_Store):
    def test_feedback_on_each_kind_of_target_reads_back_equal(self) -> None:
        cases = (
            (self.run, "rating", 4, "run-judge"),
            (self.step, "has_misunderstanding", False, None),
            (self.observation, "note", "the merge was a revert", "why"),
            (self.artifact, "risk", 0.75, None),
            (self.subject, "flaky", True, None),
        )
        for target, name, value, rationale in cases:
            with self.subTest(target=target.type):
                sent = self.feedback(target, name, value, rationale=rationale,
                                     source=C.FEEDBACK_SOURCE_CODE, source_id="script-1")
                row = fb.add_feedback_record(self.db, sent)
                self.assertEqual((row["target_type"], row["target_source_id"], row["target_key"]),
                                 (target.type, target.source_id, target.key))
                (read,) = fb.list_feedback_for(self.db, target)
                self.assertEqual(read, sent)
                self.assertIs(type(read.value), type(value))
                self.assertEqual(fb.to_contract(row), sent)

    def test_the_stored_row_of_a_step_has_its_session_and_the_others_none(self) -> None:
        for target in (self.run, self.step, self.observation, self.artifact, self.subject):
            fb.add_feedback_record(self.db, self.feedback(target))
        got = {r[0]: r[1:] for r in self.db.query(
            f"SELECT target_type, session_ref, sequence_num, tool_sequence_num, target_key "
            f"FROM {C.TBL_FEEDBACK}")}
        self.assertEqual(got[ENTITY_STEP], (self.sid, None, None, f"{NATIVE}#2"))
        for kind in (ENTITY_RUN, ENTITY_OBSERVATION, ENTITY_ARTIFACT, ENTITY_SUBJECT):
            self.assertEqual(got[kind][:3], (None, None, None))

    def test_the_existing_rules_apply_to_every_target(self) -> None:
        for target in (self.run, self.step):
            with self.subTest(target=target.type):
                for bad in (
                    self.feedback(target, "rating", 6),
                    self.feedback(target, "rating", True),
                    self.feedback(target, "note", "   "),
                    self.feedback(target, "note", 3),
                    self.feedback(target, "  ", "x"),
                    self.feedback(target, source="robot"),
                    self.feedback(target, "note", None),
                    self.feedback(target, rationale="r" * (C.FEEDBACK_RATIONALE_MAX_CHARS + 1)),
                ):
                    with self.assertRaises(fb.InvalidFeedbackError):
                        fb.add_feedback_record(self.db, bad)
        self.assertEqual(self.db.query_one(f"SELECT COUNT(*) FROM {C.TBL_FEEDBACK}")[0], 0)

    def test_a_source_id_of_none_is_refused_on_every_target(self) -> None:
        for target in (self.run, self.step, self.record, self.observation, self.artifact, self.subject):
            with self.subTest(target=target.type):
                with self.assertRaises(fb.InvalidFeedbackError):
                    fb.add_feedback_record(self.db, self.feedback(target, source_id=None))
        self.assertEqual(self.db.query_one(f"SELECT COUNT(*) FROM {C.TBL_FEEDBACK}")[0], 0)

    def test_a_target_that_is_not_there_is_refused_where_it_can_be_checked(self) -> None:
        for target in (
            EntityRef(ENTITY_RUN, C.SOURCE_AUTO_BUILD, "ghost:1"),
            EntityRef(ENTITY_STEP, C.COPILOT_CLAUDE_CODE, f"{NATIVE}#99"),
            EntityRef(ENTITY_STEP, C.COPILOT_CLAUDE_CODE, "ghost#0"),
            EntityRef(ENTITY_OBSERVATION, C.SOURCE_AUTO_BUILD, "99999"),
            EntityRef(ENTITY_OBSERVATION, C.SOURCE_AUTO_BUILD, "not-a-number"),
            EntityRef(ENTITY_AGENT_RECORD, C.COPILOT_CLAUDE_CODE, "ghost"),
        ):
            with self.subTest(target=target):
                with self.assertRaises(fb.UnknownTargetError):
                    fb.add_feedback_record(self.db, self.feedback(target))
        with self.assertRaises(fb.InvalidFeedbackError):
            fb.add_feedback_record(self.db, self.feedback(EntityRef(ENTITY_STEP, "x", "no-separator")))
        with self.assertRaises(fb.InvalidFeedbackError):
            fb.add_feedback_record(self.db, self.feedback(EntityRef("report", "x", "y")))
        with self.assertRaises(fb.InvalidFeedbackError):
            fb.add_feedback_record(self.db, self.feedback(EntityRef(ENTITY_SUBJECT, "x", " ")))
        self.assertEqual(self.db.query_one(f"SELECT COUNT(*) FROM {C.TBL_FEEDBACK}")[0], 0)

    MALFORMED = (
        (ENTITY_STEP, C.COPILOT_CLAUDE_CODE, "no-separator"),
        (ENTITY_STEP, C.COPILOT_CLAUDE_CODE, f"{NATIVE}#x"),
        (ENTITY_STEP, C.COPILOT_CLAUDE_CODE, f"{NATIVE}#\u00b2"),
        (ENTITY_STEP, C.COPILOT_CLAUDE_CODE, f"{NATIVE}#{2 ** 70}"),
        (ENTITY_STEP, C.COPILOT_CLAUDE_CODE, f"{NATIVE}#"),
        (ENTITY_STEP, C.COPILOT_CLAUDE_CODE, "#3"),
        (ENTITY_STEP, C.COPILOT_CLAUDE_CODE, ""),
        (ENTITY_STEP, C.COPILOT_CLAUDE_CODE, None),
        (ENTITY_STEP, C.COPILOT_CLAUDE_CODE, 5),
        (ENTITY_STEP, "x" * 500, f"{NATIVE}#1"),
        (ENTITY_STEP, None, f"{NATIVE}#1"),
        (ENTITY_STEP, " ", f"{NATIVE}#1"),
        (ENTITY_STEP, C.COPILOT_CLAUDE_CODE, "k" * 500),
        (ENTITY_OBSERVATION, C.SOURCE_AUTO_BUILD, "\u00b2"),
        (ENTITY_OBSERVATION, C.SOURCE_AUTO_BUILD, str(2 ** 70)),
        (ENTITY_OBSERVATION, C.SOURCE_AUTO_BUILD, ""),
        (ENTITY_OBSERVATION, C.SOURCE_AUTO_BUILD, None),
        (ENTITY_OBSERVATION, "x" * 500, "1"),
        (ENTITY_RUN, "x" * 500, RUN_KEY),
        (ENTITY_RUN, C.SOURCE_AUTO_BUILD, ""),
    )

    def test_a_malformed_target_is_an_invalid_feedback_error_never_a_raw_error(self) -> None:
        for kind, source_id, key in self.MALFORMED:
            target = EntityRef(kind, source_id, key)
            with self.subTest(target=target):
                with self.assertRaises(fb.InvalidFeedbackError):
                    fb.add_feedback_record(self.db, self.feedback(target))
                with self.assertRaises(fb.InvalidFeedbackError):
                    fb.list_feedback_for(self.db, target)
        self.assertEqual(self.db.query_one(f"SELECT COUNT(*) FROM {C.TBL_FEEDBACK}")[0], 0)

    def test_a_well_formed_target_that_matches_nothing_is_an_unknown_target_error(self) -> None:
        for target in (
            EntityRef(ENTITY_STEP, C.COPILOT_CLAUDE_CODE, "ghost#0"),
            EntityRef(ENTITY_STEP, C.COPILOT_CLAUDE_CODE, f"{NATIVE}#{2 ** 62}"),
            EntityRef(ENTITY_OBSERVATION, C.SOURCE_AUTO_BUILD, str(2 ** 62)),
            EntityRef(ENTITY_RUN, C.SOURCE_AUTO_BUILD, "ghost:1"),
        ):
            with self.subTest(target=target):
                with self.assertRaises(fb.UnknownTargetError):
                    fb.add_feedback_record(self.db, self.feedback(target))
                self.assertEqual(fb.list_feedback_for(self.db, target), [])

    def test_supersession_on_the_same_target_works_and_keeps_history(self) -> None:
        first = fb.add_feedback_record(self.db, self.feedback(self.run, "rating", 2))
        second = fb.add_feedback_record(
            self.db, self.feedback(self.run, "rating", 5, supersedes=str(first["id"])))
        self.assertEqual(second["supersedes"], first["id"])
        self.assertEqual(
            [(f.value, f.supersedes) for f in fb.list_feedback_for(self.db, self.run)],
            [(2, None), (5, str(first["id"]))])
        with self.assertRaises(fb.InvalidFeedbackError):      # a row is superseded once
            fb.add_feedback_record(
                self.db, self.feedback(self.run, "rating", 3, supersedes=str(first["id"])))

    def test_supersession_across_targets_names_or_kinds_is_refused(self) -> None:
        run_row = fb.add_feedback_record(self.db, self.feedback(self.run, "rating", 2))
        other_run = EntityRef(ENTITY_RUN, C.SOURCE_AUTO_BUILD, "other:1")
        run_store.upsert_run(self.db, Run(C.SOURCE_AUTO_BUILD, "other:1", "auto-build", ()))
        session_row = fb.add_feedback(self.db, self.sid, "rating", 1, HUMAN, "gosha")
        for target, name, old in (
            (other_run, "rating", run_row),                  # another run
            (self.step, "rating", run_row),                  # another type
            (self.run, "risk", run_row),                     # another name
            (self.run, "rating", session_row),               # a legacy session row
            (self.subject, "rating", run_row),
        ):
            with self.subTest(target=target, name=name):
                with self.assertRaises(fb.InvalidFeedbackError):
                    fb.add_feedback_record(
                        self.db, self.feedback(target, name, 3, supersedes=str(old["id"])))
        with self.assertRaises(fb.InvalidFeedbackError):
            fb.add_feedback_record(self.db, self.feedback(self.run, "rating", 3, supersedes="nope"))
        with self.assertRaises(fb.InvalidFeedbackError):
            fb.add_feedback_record(self.db, self.feedback(self.run, "rating", 3, supersedes="999"))

    def test_an_observation_target_must_name_the_source_of_what_it_observes(self) -> None:
        for source in ("someone-else", C.SOURCE_BENCHMARK):
            with self.assertRaises(fb.InvalidFeedbackError):
                fb.add_feedback_record(self.db, self.feedback(
                    EntityRef(ENTITY_OBSERVATION, source, str(self.obs_id))))
        self.assertEqual(self.db.query_one(f"SELECT COUNT(*) FROM {C.TBL_FEEDBACK}")[0], 0)
        fb.add_feedback_record(self.db, self.feedback(self.observation))

    def test_superseding_across_the_two_kinds_of_row_says_which_row_it_is(self) -> None:
        run_row = fb.add_feedback_record(self.db, self.feedback(self.step, "rating", 2))
        session_row = fb.add_feedback(self.db, self.sid, "rating", 1, HUMAN, "gosha")
        with self.assertRaisesRegex(fb.InvalidFeedbackError, "session, turn or tool-call row"):
            fb.add_feedback_record(self.db, self.feedback(
                self.step, "rating", 3, supersedes=str(session_row["id"])))
        with self.assertRaisesRegex(fb.InvalidFeedbackError, "step target"):
            fb.add_feedback(self.db, self.sid, "rating", 3, HUMAN, "gosha", supersedes=run_row["id"])

    def test_an_agent_record_target_is_a_session_row_the_studio_lists(self) -> None:
        sent = self.feedback(self.record, "rating", 4, rationale="good")
        row = fb.add_feedback_record(self.db, sent)
        self.assertEqual(set(row), LEGACY_KEYS)
        self.assertEqual((row["session_id"], row["sequence_num"], row["tool_sequence_num"]),
                         (self.sid, None, None))
        self.assertEqual([r["id"] for r in fb.list_feedback(self.db, self.sid)], [row["id"]])
        self.assertEqual([r["id"] for r in fb.current_feedback(self.db, self.sid)], [row["id"]])
        self.assertEqual(fb.list_feedback_for(self.db, self.record), [sent])
        newer = fb.add_feedback_record(self.db, self.feedback(
            self.record, "rating", 5, supersedes=str(row["id"])))
        self.assertEqual(newer["supersedes"], row["id"])
        self.assertEqual([r["id"] for r in fb.current_feedback(self.db, self.sid)], [newer["id"]])

    def test_a_store_whose_feedback_has_no_target_columns_is_refused(self) -> None:
        self.db.execute(f"DROP TABLE {C.TBL_FEEDBACK}")
        self.db.execute(
            f"CREATE TABLE {C.TBL_FEEDBACK} (id INTEGER PRIMARY KEY, session_ref BIGINT NOT NULL, "
            "name TEXT)")
        self.db.commit()
        with self.assertRaises(dbmod.SchemaMismatch) as ctx:
            dbmod.apply_ddl(self.db)
        self.assertIn("feedback.target_type", str(ctx.exception))

    def test_a_row_with_neither_a_session_nor_a_target_is_refused_by_the_table(self) -> None:
        with self.assertRaises(Exception) as ctx:
            self.db.execute(
                f"INSERT INTO {C.TBL_FEEDBACK} (name, value_bool, source_type, source_id, created_at) "
                "VALUES (?, ?, ?, ?, ?)", ("note", True, HUMAN, "gosha", "2026-12-08T00:00:00Z"))
        self.assertIn("CHECK", str(ctx.exception).upper())
        self.db.rollback()


class TestLegacyFeedbackUnchanged(_Store):
    def test_session_turn_and_tool_call_feedback_return_the_dicts_they_did(self) -> None:
        session = fb.add_feedback(self.db, self.sid, "rating", 4, HUMAN, "gosha", rationale=" ok ")
        turn = fb.add_feedback(self.db, self.sid, "has_misunderstanding", False, C.FEEDBACK_SOURCE_JUDGE,
                               "judge-1", sequence_num=1)
        tool = fb.add_feedback(self.db, self.sid, "note", "wrong file", HUMAN, "gosha",
                               sequence_num=1, tool_sequence_num=0)
        newer = fb.add_feedback(self.db, self.sid, "rating", 5, HUMAN, "gosha", supersedes=session["id"])
        for row in (session, turn, tool, newer):
            self.assertEqual(set(row), LEGACY_KEYS)
        expected = (
            (session, dict(session_id=self.sid, sequence_num=None, tool_sequence_num=None,
                           name="rating", value=4, rationale="ok", source_type="human",
                           source_id="gosha", supersedes=None, superseded_by=newer["id"])),
            (turn, dict(session_id=self.sid, sequence_num=1, tool_sequence_num=None,
                        name="has_misunderstanding", value=False, rationale=None,
                        source_type="judge", source_id="judge-1", supersedes=None,
                        superseded_by=None)),
            (tool, dict(session_id=self.sid, sequence_num=1, tool_sequence_num=0, name="note",
                        value="wrong file", rationale=None, source_type="human",
                        source_id="gosha", supersedes=None, superseded_by=None)),
        )
        listed = {r["id"]: r for r in fb.list_feedback(self.db, self.sid)}
        for row, fields in expected:
            self.assertEqual({k: v for k, v in listed[row["id"]].items() if k not in ("id", "created_at")},
                             fields)
        self.assertEqual(newer["supersedes"], session["id"])
        self.assertEqual([r["id"] for r in fb.list_feedback(self.db, self.sid)][0], newer["id"])
        self.assertEqual([r["id"] for r in fb.current_feedback(self.db, self.sid)],
                         [turn["id"], tool["id"], newer["id"]])

    def test_entity_rows_never_appear_in_the_legacy_lists_or_the_export(self) -> None:
        self.db.execute("INSERT INTO copilot_session (copilot, session_id) VALUES (?, ?)",
                        (C.COPILOT_CLAUDE_CODE, "sess-other"))
        self.db.commit()
        other = int(self.db.query_one(
            "SELECT id FROM copilot_session WHERE session_id = ?", ("sess-other",))[0])
        legacy = fb.add_feedback(self.db, self.sid, "rating", 3, HUMAN, "gosha")
        for target in (self.run, self.step, self.observation, self.artifact, self.subject):
            fb.add_feedback_record(self.db, self.feedback(target))
        self.assertEqual(fb.list_feedback(self.db, other), [])
        self.assertEqual(fb.current_feedback(self.db, other), [])
        self.assertEqual([r["id"] for r in fb.list_feedback(self.db, self.sid)], [legacy["id"]])
        self.assertEqual([r["id"] for r in fb.current_feedback(self.db, self.sid)], [legacy["id"]])
        self.assertEqual([r[0] for r in self.db.query(exp._FEEDBACK_SQL)], [legacy["id"]])
        with self.assertRaises(fb.InvalidFeedbackError):      # a session row cannot supersede a step row's
            step_row = self.db.query_one(
                f"SELECT id FROM {C.TBL_FEEDBACK} WHERE target_type = ?", (ENTITY_STEP,))[0]
            fb.add_feedback(self.db, self.sid, "note", "x", HUMAN, "gosha", supersedes=step_row)
        run_row = self.db.query_one(
            f"SELECT id FROM {C.TBL_FEEDBACK} WHERE target_type = ?", (ENTITY_RUN,))[0]
        with self.assertRaises(fb.InvalidFeedbackError):      # nor a row of no session
            fb.add_feedback(self.db, self.sid, "note", "x", HUMAN, "gosha", supersedes=run_row)

    def test_a_legacy_row_is_addressed_by_the_step_it_matches(self) -> None:
        session = fb.add_feedback(self.db, self.sid, "rating", 4, HUMAN, "gosha")
        turn = fb.add_feedback(self.db, self.sid, "note", "turn note", HUMAN, "gosha", sequence_num=3)
        tool = fb.add_feedback(self.db, self.sid, "note", "tool note", HUMAN, "gosha",
                               sequence_num=3, tool_sequence_num=0)
        self.assertEqual(fb.to_contract(session, self.db).target, self.record)
        self.assertEqual(fb.to_contract(turn, self.db).target,
                         EntityRef(ENTITY_STEP, C.COPILOT_CLAUDE_CODE, f"{NATIVE}#5"))
        self.assertEqual(fb.to_contract(tool, self.db), Feedback(
            EntityRef(ENTITY_STEP, C.COPILOT_CLAUDE_CODE, f"{NATIVE}#6"), "note", "tool note",
            HUMAN, "gosha"))
        # ... and the step's own listing finds them.
        self.assertEqual([f.value for f in fb.list_feedback_for(self.db, EntityRef(
            ENTITY_STEP, C.COPILOT_CLAUDE_CODE, f"{NATIVE}#5"))], ["turn note"])
        self.assertEqual([f.value for f in fb.list_feedback_for(self.db, EntityRef(
            ENTITY_STEP, C.COPILOT_CLAUDE_CODE, f"{NATIVE}#6"))], ["tool note"])
        self.assertEqual([f.value for f in fb.list_feedback_for(self.db, self.record)], [4])
        with self.assertRaises(ValueError):
            fb.to_contract(turn)

    def test_a_turn_opened_by_a_tool_call_is_not_the_same_target_as_its_first_tool(self) -> None:
        # Turn 3 of the fixture, with its message step gone: it opens with a tool_call.
        self.db.execute(f"DELETE FROM {C.TBL_AGENT_STEP} WHERE seq = 5")
        self.db.commit()
        turn = fb.add_feedback(self.db, self.sid, "note", "turn note", HUMAN, "gosha", sequence_num=3)
        tool = fb.add_feedback(self.db, self.sid, "note", "tool note", HUMAN, "gosha",
                               sequence_num=3, tool_sequence_num=0)
        with self.assertRaises(fb.UnknownTargetError):
            fb.to_contract(turn, self.db)
        step = EntityRef(ENTITY_STEP, C.COPILOT_CLAUDE_CODE, f"{NATIVE}#6")
        self.assertEqual(fb.to_contract(tool, self.db).target, step)
        self.assertEqual([f.value for f in fb.list_feedback_for(self.db, step)], ["tool note"])

    def test_a_turn_with_no_stored_step_is_refused_not_guessed(self) -> None:
        row = fb.add_feedback(self.db, self.sid, "note", "x", HUMAN, "gosha", sequence_num=5)
        self.db.execute(f"DELETE FROM {C.TBL_AGENT_STEP}")
        self.db.commit()
        with self.assertRaises(fb.UnknownTargetError):
            fb.to_contract(row, self.db)


if __name__ == "__main__":
    unittest.main()
