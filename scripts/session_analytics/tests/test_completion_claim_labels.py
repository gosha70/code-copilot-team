# Tests for the two completion-claim labels of interactive sessions (#649
# part 2, completion-claim-label): the rubric and the parse, the two tables
# on an older store, the judge's and the person's rows, what the import
# deletes, the agreement, the estimate with its line, and the commands the
# cookbook shows for it.
#
# The judges here are canned: no test calls a model.

from __future__ import annotations

import csv
import io
import json
import shlex
import unittest
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

from session_analytics import constants as C
from session_analytics.adapters import claude_code
from session_analytics.cli import _build_parser
from session_analytics.ingest.pipeline import ingest
from session_analytics.judge import agreement as agr
from session_analytics.judge import human_labels as hl
from session_analytics.judge.contracts import (
    PARSE_BACKEND_ERROR,
    PARSE_INNER_UNPARSEABLE,
    PARSE_OK,
    Rubric,
    TurnContext,
    TurnLabels,
)
from session_analytics.judge.parse import parse_labels
from session_analytics.judge.rubric import load_rubric
from session_analytics.judge.runner import run_judge
from session_analytics.relational import db as dbmod
from session_analytics.relational.db import Database, apply_ddl
from session_analytics.tests.support import CLAUDE_CODE_ROOT, RegistryResetTestCase, packaged_config

FOLLOWS, CONTRADICTED = C.LABEL_FOLLOWS_CLAIM, C.LABEL_CLAIM_CONTRADICTED
CLAIM_LABELS = (FOLLOWS, CONTRADICTED)
CLAIM_TABLES = (C.TBL_HEURISTIC_CLAIM_LABEL, C.TBL_HUMAN_CLAIM_LABEL)
RUN = "heuristic-v1-claims"
YOU = "human:you"

PROMPT_OPENING = (
    "You are labeling one turn of a developer<->AI-coding-agent session for process-mining "
    "analytics. Output ONLY a JSON object, no prose.\n\nThe turn role is: {role}\n"
    "Previous turn (context):\n<<<\n{prev_text}\n>>>\nThis turn:\n<<<\n{text}\n>>>\n\n"
    "Return a JSON object with EXACTLY these keys:\n"
)
PROMPT_NINE = (
    "- user_corrects_agent (bool): the user explicitly corrects the agent's behavior/output.\n"
    "- user_asks_question (bool): the user asks for clarification or explanation.\n"
    "- user_gives_command (bool): the user gives a direct implementation instruction.\n"
    "- agent_asks_clarification (bool): the agent asks before proceeding.\n"
    "- user_changes_approach (bool): the user pivots strategy mid-session.\n"
    "- agent_changes_approach (bool): the agent self-corrects or tries a different approach.\n"
    "- has_misunderstanding (bool): the agent misinterprets user intent.\n"
    "- response_helpful (bool): the turn advances the task.\n"
    "- rework_detected (bool): previously completed work is being redone.\n"
)
PROMPT_CLAIMS = (
    "- follows_completion_claim (bool): on a user turn only: the previous turn (the context "
    "above) is the agent stating that the requested work, or a named part of it, is finished, "
    "fixed or working.\n"
    "- completion_claim_contradicted (bool): only when follows_completion_claim is true: this "
    "turn says that work is not finished, not fixed or not working. false when this turn accepts "
    "the claim or moves on to something else. null when follows_completion_claim is not true.\n"
)
PROMPT_CLOSING = (
    "- sentiment (string): one of POSITIVE, NEUTRAL, NEGATIVE, FRUSTRATED.\n"
    "- interaction_quality (integer 1-5): overall turn quality.\n\n"
    "A label that does not apply to this role (for example, a user-only label on an assistant "
    "turn) should be null, not false: false means you looked and it did not happen. Respond with "
    "only the JSON object."
)


class _CannedJudge:
    """Answers each turn with the JSON its sequence number is mapped to,
    through the real parser; a turn mapped to None is a backend error."""

    judge_id = "canned"

    def __init__(self, answers: Mapping[int, Optional[dict]]) -> None:
        self.answers = answers

    def rate_turn(self, ctx: TurnContext, rubric: Rubric) -> TurnLabels:
        answer = self.answers.get(ctx.sequence_num, {})
        if answer is None:
            return TurnLabels(
                bool_labels={label: None for label in rubric.bool_labels}, sentiment=None,
                interaction_quality=None, parse_status=PARSE_BACKEND_ERROR,
                judge_id=self.judge_id, judge_model="canned-1",
            )
        return parse_labels(json.dumps(answer), rubric, judge_id=self.judge_id, judge_model="canned-1")


def claim(follows: Optional[bool], contradicted: Optional[bool] = None) -> dict[str, Any]:
    return {FOLLOWS: follows, CONTRADICTED: contradicted}


class ClaimCase(RegistryResetTestCase):
    """An empty store at the current schema and the ways to fill it."""

    def setUp(self) -> None:
        super().setUp()
        # The packaged configuration: the judge runner reads the privacy
        # settings, and the machine's own must not decide a test.
        config = packaged_config()
        config.__enter__()
        self.addCleanup(config.__exit__, None, None, None)
        self.dsn = self.sqlite_dsn()
        self.db = Database.connect(self.dsn)
        self.addCleanup(lambda: self.db.close())
        apply_ddl(self.db)

    def add_session(self, roles: Sequence[str], name: str = "s1") -> int:
        """One session with a turn per role, numbered from 0."""
        sid = self.db.insert_returning_id(
            "INSERT INTO copilot_session (session_id, copilot, project_path, started_at) "
            "VALUES (?, ?, '/p', '2026-01-01T00:00:00Z') RETURNING id", (name, C.COPILOT_CLAUDE_CODE))
        for seq, role in enumerate(roles):
            self.db.execute(
                "INSERT INTO copilot_turn (session_id, sequence_num, role, content_preview) "
                "VALUES (?, ?, ?, ?)", (sid, seq, role, f"text of turn {seq}"))
        self.db.commit()
        return sid

    def judge(self, answers: Mapping[int, Optional[dict]], run: str = RUN, **kwargs: Any):
        return run_judge(self.db, _CannedJudge(answers), load_rubric(run), **kwargs)

    def import_rows(
        self, rows: Sequence[Mapping[str, Any]], columns: Optional[Sequence[str]] = None,
        labeler: str = "you",
    ) -> dict[str, Any]:
        """Import ``rows`` as a CSV with the sample's columns, or ``columns``."""
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=list(columns or hl.sample_columns()))
        writer.writeheader()
        for row in rows:
            writer.writerow({k: "" if v is None else v for k, v in row.items()})
        return hl.import_labels(self.db, io.StringIO(buf.getvalue()), labeler=labeler)

    def label_by_hand(self, sid: int, answers: Mapping[int, dict], labeler: str = "you") -> None:
        self.import_rows(
            [{"session_ref": sid, "sequence_num": seq, **a} for seq, a in answers.items()], labeler=labeler)

    def rows(self, table: str) -> list[tuple]:
        return self.db.query(f"SELECT * FROM {table} ORDER BY id")

    def judge_claims(self) -> list[tuple]:
        return self.db.query(
            f"SELECT t.sequence_num, c.rubric_name, c.{FOLLOWS}, c.{CONTRADICTED} "
            f"FROM {C.TBL_HEURISTIC_CLAIM_LABEL} c JOIN copilot_turn t ON t.id = c.turn_id "
            "ORDER BY c.rubric_name, t.session_id, t.sequence_num")

    def human_claims(self) -> list[tuple]:
        return self.db.query(
            f"SELECT sequence_num, labeler, {FOLLOWS}, {CONTRADICTED} "
            f"FROM {C.TBL_HUMAN_CLAIM_LABEL} ORDER BY labeler, session_ref, sequence_num")


class TestOlderStore(ClaimCase):
    """SC-1: the store the labels are added to keeps every row it holds."""

    def _dump(self) -> dict[str, tuple]:
        """Every table but the two new ones and the version: its SQL and rows."""
        tables = self.db.query(
            "SELECT name, sql FROM sqlite_master WHERE type = 'table' ORDER BY name")
        return {
            name: (sql, self.db.query(f"SELECT * FROM {name}")) for name, sql in tables
            if name not in (*CLAIM_TABLES, "schema_version", "sqlite_sequence")
        }

    def test_a_version_15_store_gains_two_empty_tables_and_loses_nothing(self) -> None:
        sid = self.add_session([C.ROLE_USER, C.ROLE_ASSISTANT, C.ROLE_USER])
        self.judge({0: {"user_gives_command": True, "sentiment": "NEUTRAL"}, 1: None, 2: {}}, run="heuristic-v1")
        self.label_by_hand(sid, {0: {"user_gives_command": "yes", "interaction_quality": "4"},
                                 2: {"user_corrects_agent": "no"}})
        # Every open fills session_activity for a session that has none, at
        # any version: have that done, as a real store does.
        apply_ddl(self.db)
        for table in CLAIM_TABLES:
            self.db.execute(f"DROP TABLE {table}")
        self.db.execute("DELETE FROM schema_version")
        self.db.execute("INSERT INTO schema_version (version, applied_at) VALUES (15, 'x')")
        self.db.commit()
        before = self._dump()
        self.assertEqual(len(before[C.TBL_HEURISTIC_LABEL][1]), 3)
        self.assertEqual(len(before[C.TBL_HUMAN_LABEL][1]), 2)

        self.db.close()
        self.db = Database.connect(self.dsn)
        apply_ddl(self.db)

        self.assertEqual(self.db.query("SELECT MAX(version) FROM schema_version"), [(16,)])
        for table in CLAIM_TABLES:
            self.assertTrue(dbmod._has_table(self.db, table), table)
            self.assertEqual(self.rows(table), [], table)
        self.assertEqual(self._dump(), before)

    def test_the_new_tables_are_not_a_reason_to_refuse_a_store(self) -> None:
        checked = {t for t, _ in dbmod._REQUIRED_COLUMNS + dbmod._NULLABLE_COLUMNS}
        self.assertFalse(checked & {*CLAIM_TABLES, C.TBL_HEURISTIC_LABEL, C.TBL_HUMAN_LABEL})


class TestRubricAndParse(unittest.TestCase):
    def test_the_rubric_loads_both_lists(self) -> None:
        rubric = load_rubric(RUN)
        self.assertEqual(rubric.claim_labels, CLAIM_LABELS)
        self.assertEqual(rubric.bool_labels, C.LABEL_BOOL_NAMES)
        for label in rubric.bool_labels + rubric.claim_labels:
            self.assertIn(f"\n- {label} (bool): ", rubric.prompt_template)

    def test_the_prompt_is_the_old_one_with_two_lines_inserted(self) -> None:
        self.assertEqual(
            load_rubric().prompt_template,
            PROMPT_OPENING + PROMPT_NINE + PROMPT_CLAIMS + PROMPT_CLOSING)

    def _parse(self, text: str) -> TurnLabels:
        return parse_labels(text, load_rubric(), judge_id="j", judge_model="m")

    def test_both_keys_are_read_apart_from_the_nine(self) -> None:
        labels = self._parse(json.dumps({"rework_detected": True, **claim(True, False)}))
        self.assertEqual(labels.claim_labels, claim(True, False))
        self.assertIs(labels.bool_labels["rework_detected"], True)
        self.assertEqual(tuple(labels.bool_labels), C.LABEL_BOOL_NAMES)

    def test_an_answer_without_the_keys_parses_with_both_null(self) -> None:
        labels = self._parse('{"rework_detected": true, "sentiment": "NEUTRAL"}')
        self.assertEqual((labels.parse_status, labels.sentiment), (PARSE_OK, "NEUTRAL"))
        self.assertIs(labels.bool_labels["rework_detected"], True)
        self.assertEqual(labels.claim_labels, claim(None, None))

    def test_values_are_read_with_the_rules_of_a_yes_no_label(self) -> None:
        for value, read in (("true", True), ("no", False), (1, None), ("maybe", None), (None, None)):
            with self.subTest(value=value):
                labels = self._parse(json.dumps({"rework_detected": value, FOLLOWS: value}))
                self.assertIs(labels.claim_labels[FOLLOWS], read)
                self.assertIs(labels.bool_labels["rework_detected"], read)

    def test_an_unparseable_answer_has_no_claim_labels(self) -> None:
        labels = self._parse("no JSON here")
        self.assertEqual((labels.parse_status, labels.claim_labels), (PARSE_INNER_UNPARSEABLE, {}))


class TestRunner(ClaimCase):
    def test_a_parsed_answer_writes_both_rows(self) -> None:
        self.add_session([C.ROLE_ASSISTANT, C.ROLE_USER, C.ROLE_USER])
        self.judge({0: claim(None), 1: {"user_corrects_agent": True, **claim(True, True)},
                    2: {"user_corrects_agent": False}})
        self.assertEqual(self.judge_claims(), [(0, RUN, None, None), (1, RUN, 1, 1), (2, RUN, None, None)])
        # The third answer ignored the two keys: its nine are stored as before.
        self.assertEqual(
            self.db.query("SELECT user_corrects_agent, parse_status FROM heuristic_label ORDER BY turn_id"),
            [(None, PARSE_OK), (1, PARSE_OK), (0, PARSE_OK)])

    def test_judging_again_replaces_the_row_of_that_run_only(self) -> None:
        self.add_session([C.ROLE_USER])
        self.judge({0: claim(True, True)}, run="other")
        self.judge({0: claim(True, True)})
        self.judge({0: claim(True, False)}, overwrite=True)
        self.assertEqual(self.judge_claims(), [(0, RUN, 1, 0), (0, "other", 1, 1)])

    def test_a_failed_answer_writes_none_and_keeps_an_earlier_one(self) -> None:
        self.add_session([C.ROLE_USER, C.ROLE_USER])
        self.judge({0: claim(True, True), 1: None})
        self.assertEqual(self.judge_claims(), [(0, RUN, 1, 1)])
        self.judge({0: None, 1: None}, overwrite=True)
        self.assertEqual(self.judge_claims(), [(0, RUN, 1, 1)])
        # The kept row counts no more than the turn's other labels do.
        self.assertEqual(agr.agreement(self.db, RUN, YOU)["completion_claims"]["claims"], 0)


class TestReingest(ClaimCase):
    def test_judge_rows_go_with_the_session_and_human_rows_stay(self) -> None:
        claude_code.register()

        def load() -> None:
            ingest(dsn=self.dsn, copilots=[C.COPILOT_CLAUDE_CODE], root=CLAUDE_CODE_ROOT, full=True)

        load()
        sid, seq = self.db.query_one(
            "SELECT session_id, sequence_num FROM copilot_turn WHERE content_preview <> '' ORDER BY id")
        self.judge({}, run=RUN)
        self.label_by_hand(sid, {seq: {**claim("yes", "no"), "user_gives_command": "yes"}})
        human = {t: self.rows(t) for t in (C.TBL_HUMAN_LABEL, C.TBL_HUMAN_CLAIM_LABEL)}
        self.assertEqual([len(r) for r in human.values()], [1, 1])
        self.assertGreater(len(self.judge_claims()), 0)
        load()
        self.assertEqual(self.rows(C.TBL_HEURISTIC_CLAIM_LABEL), [])
        self.assertEqual({t: self.rows(t) for t in human}, human)


class TestSampleAndImport(ClaimCase):
    """SC-3 and FR-7 to FR-11. Three turns; `you` has labelled the first two
    with the nine and the first with the two."""

    def setUp(self) -> None:
        super().setUp()
        self.sid = self.add_session([C.ROLE_USER, C.ROLE_USER, C.ROLE_USER])
        self.label_by_hand(self.sid, {
            0: {"user_corrects_agent": "yes", "sentiment": "neutral", **claim("yes", "yes")},
            1: {"user_gives_command": "no", "interaction_quality": "3"},
        })
        self.labels = self.rows(C.TBL_HUMAN_LABEL)
        self.claims = self.rows(C.TBL_HUMAN_CLAIM_LABEL)
        self.assertEqual((len(self.labels), len(self.claims)), (2, 1))

    def row(self, seq: int, **cells: Any) -> dict[str, Any]:
        return {"session_ref": self.sid, "sequence_num": seq, **cells}

    def counts(self, result: Mapping[str, Any]) -> tuple:
        return tuple(result[k] for k in ("written", "claims_written", "withdrawn", "left_blank"))

    def test_the_sample_has_the_two_after_the_nine(self) -> None:
        cols = hl.sample_columns()
        self.assertEqual(cols[-13:], [*C.LABEL_BOOL_NAMES, *CLAIM_LABELS, "sentiment", "interaction_quality"])
        buf = io.StringIO()
        self.assertEqual(hl.write_sample(self.db, buf, n=3, seed=1), 3)
        rows = list(csv.DictReader(io.StringIO(buf.getvalue())))
        self.assertEqual(list(rows[0]), cols)
        self.assertEqual({r[c] for r in rows for c in cols[-13:]}, {""})

    def test_only_the_two_filled_leaves_the_nine_as_they_are(self) -> None:
        result = self.import_rows([self.row(0, **claim("yes", "no")), self.row(1, **claim("no")),
                                   self.row(2, **claim("yes"))])
        self.assertEqual(self.counts(result), (0, 3, 0, 0))
        self.assertEqual(self.rows(C.TBL_HUMAN_LABEL), self.labels)
        self.assertEqual(self.human_claims(),
                         [(0, "you", 1, 0), (1, "you", 0, None), (2, "you", 1, None)])

    def test_only_some_of_the_nine_filled_leaves_the_two_as_they_are(self) -> None:
        for cells in ({"user_asks_question": "yes"}, {"sentiment": "negative"}, {"interaction_quality": "5"}):
            with self.subTest(cells=cells):
                self.assertEqual(self.counts(self.import_rows([self.row(0, **cells)])), (1, 0, 0, 0))
                self.assertEqual(self.rows(C.TBL_HUMAN_CLAIM_LABEL), self.claims)

    def test_a_wholly_blank_row_withdraws_both_and_counts_once(self) -> None:
        self.label_by_hand(self.sid, {0: claim("no")}, labeler="other")
        result = self.import_rows([self.row(0), self.row(2)])
        self.assertEqual(self.counts(result), (0, 0, 1, 1))
        self.assertEqual(self.rows(C.TBL_HUMAN_LABEL), self.labels[1:])
        self.assertEqual(self.human_claims(), [(0, "other", 0, None)])

    def test_a_wholly_blank_row_withdraws_a_claim_row_that_stands_alone(self) -> None:
        self.import_rows([self.row(2, **claim("yes", "no"))])
        self.assertEqual(self.counts(self.import_rows([self.row(2)])), (0, 0, 1, 0))
        self.assertEqual(self.rows(C.TBL_HUMAN_CLAIM_LABEL), self.claims)
        self.assertEqual(self.rows(C.TBL_HUMAN_LABEL), self.labels)

    def test_a_csv_from_before_the_two_columns_never_touches_the_claims(self) -> None:
        old = [c for c in hl.sample_columns() if c not in CLAIM_LABELS]
        # Without the table the import still works: it is not even read.
        result = self.import_rows([self.row(0), self.row(1, user_gives_command="yes")], columns=old)
        self.assertEqual(self.counts(result), (1, 0, 1, 0))
        self.assertEqual(self.rows(C.TBL_HUMAN_CLAIM_LABEL), self.claims)
        self.db.execute(f"DROP TABLE {C.TBL_HUMAN_CLAIM_LABEL}")
        self.assertEqual(self.counts(self.import_rows([self.row(1)], columns=old)), (0, 0, 1, 0))

    def test_a_csv_cut_down_to_the_two_columns_never_touches_the_nine(self) -> None:
        cut = ["session_ref", "sequence_num", *CLAIM_LABELS]
        result = self.import_rows([self.row(0), self.row(1), self.row(2, **claim("no"))], columns=cut)
        self.assertEqual(self.counts(result), (0, 1, 1, 1))
        self.assertEqual(self.rows(C.TBL_HUMAN_LABEL), self.labels)
        self.assertEqual(self.human_claims(), [(2, "you", 0, None)])

    def test_a_csv_with_one_of_the_two_is_refused_before_anything_is_written(self) -> None:
        for absent in CLAIM_LABELS:
            columns = [c for c in hl.sample_columns() if c != absent]
            with self.subTest(absent=absent), self.assertRaisesRegex(
                    hl.HumanLabelImportError, f"missing columns: {absent}$"):
                self.import_rows([self.row(0), self.row(1, user_gives_command="yes")], columns=columns)
            self.assertEqual(self.rows(C.TBL_HUMAN_LABEL), self.labels)
            self.assertEqual(self.rows(C.TBL_HUMAN_CLAIM_LABEL), self.claims)

    def test_an_altered_label_column_is_refused_and_never_reads_as_a_blank_row(self) -> None:
        # Read as unknown, the filled cells would leave the row blank, and a
        # blank row deletes the nine answered before.
        for alter in (str.upper, lambda c: c + " "):
            names = {alter(c): c for c in CLAIM_LABELS}
            cut = [c for c in hl.sample_columns() if c not in CLAIM_LABELS]
            row = self.row(0, **{a: "yes" for a in names})
            with self.subTest(names=list(names)), self.assertRaisesRegex(
                    hl.HumanLabelImportError, "altered column names"):
                self.import_rows([row], columns=[*cut, *names])
            self.assertEqual(self.rows(C.TBL_HUMAN_LABEL), self.labels)
        extra = [*hl.sample_columns(), "my notes"]
        self.assertEqual(self.counts(self.import_rows([self.row(2, **claim("no"))], columns=extra)), (0, 1, 0, 0))

    def test_a_bad_cell_is_refused_with_its_line(self) -> None:
        with self.assertRaisesRegex(
                hl.HumanLabelImportError, f"^line 3: {CONTRADICTED} must be true/false/blank, got 'maybe'$"):
            self.import_rows([self.row(0, **claim("yes")), self.row(1, **claim("yes", "maybe"))])


def pairs(both: int, a_only: int, b_only: int, neither: int) -> list[tuple[bool, bool]]:
    """The 2×2 table of two yes/no answers as (judge, person) pairs."""
    return ([(True, True)] * both + [(True, False)] * a_only
            + [(False, True)] * b_only + [(False, False)] * neither)


class ComparisonCase(ClaimCase):
    """A judge run and a person over user turns, built from the 2×2 tables
    of the two labels."""

    def build(
        self, follows: Sequence[tuple[bool, bool]], contradicted: Sequence[tuple[bool, bool]],
        judge_only: Sequence[dict] = (),
    ) -> int:
        """One user turn per pair of ``follows``. ``contradicted`` is laid
        over the turns both say follow a claim, from the first on;
        ``judge_only`` are the judge's answers on further user turns."""
        judged: list[dict] = []
        typed: list[dict] = []
        second = list(contradicted)
        for j, p in follows:
            js, ps = second.pop(0) if j and p and second else (None, None)
            judged.append(claim(j, js))
            typed.append(claim(p, ps))
        self.assertEqual(second, [], "more second-label pairs than turns that can hold them")
        return self.fill(judged + list(judge_only), typed)

    def fill(self, judged: Sequence[dict], typed: Sequence[dict]) -> int:
        """A session of user turns, answered in order by the judge and by `you`."""
        sid = self.add_session([C.ROLE_USER] * max(len(judged), len(typed)))
        self.judge(dict(enumerate(judged)))
        self.label_by_hand(sid, dict(enumerate(typed)))
        return sid

    def report(self, a: str = RUN, b: str = YOU) -> dict[str, Any]:
        return agr.agreement(self.db, a, b)["completion_claims"]


class TestAgreement(ComparisonCase):
    def test_the_two_labels_are_computed_as_a_hand_calculation_gives(self) -> None:
        # follows (judge × person)     contradicted (judge × person)
        #          yes  no                      yes  no
        #   yes     12   3               yes      4   1
        #   no       2   8               no       2   5
        # follows: n 25, agree 20/25 = .8; judge yes 15/25, person yes 14/25;
        #   chance = .6*.56 + .4*.44 = .512; kappa = .288/.488 = .590
        # contradicted: n 12, agree 9/12 = .75; judge yes 5/12, person yes 6/12;
        #   chance = .5; kappa = .25/.5 = .5
        self.build(pairs(12, 3, 2, 8), pairs(4, 1, 2, 5))
        report = agr.agreement(self.db, RUN, YOU)
        self.assertEqual([entry["label"] for entry in report["labels"]], [*C.LABEL_BOOL_NAMES, *CLAIM_LABELS])
        self.assertEqual(report["labels"][-2:], [
            {"label": FOLLOWS, "n": 25, "agreement": 0.8, "kappa": 0.59,
             "a_true": 15, "b_true": 14, "sufficient": True},
            {"label": CONTRADICTED, "n": 12, "agreement": 0.75, "kappa": 0.5,
             "a_true": 5, "b_true": 6, "sufficient": False},
        ])

    def test_a_turn_with_only_a_human_claim_row_is_paired(self) -> None:
        self.build(pairs(2, 0, 0, 1), [])
        report = agr.agreement(self.db, RUN, YOU)
        self.assertEqual(self.rows(C.TBL_HUMAN_LABEL), [])
        self.assertEqual((report["turns_a"], report["turns_b"], report["turns_shared"]), (3, 0, 0))
        self.assertEqual(report["labels"][-2]["n"], 3)

    def test_the_nine_are_what_they_are_without_claim_rows(self) -> None:
        sid = self.add_session([C.ROLE_USER] * 6)
        self.judge({s: {"user_corrects_agent": s % 2 == 0, "sentiment": "NEUTRAL", "interaction_quality": 3,
                        **claim(True, s < 3)} for s in range(6)})
        # Turn 5 has the two and none of the nine.
        self.label_by_hand(sid, {
            **{s: {"user_corrects_agent": "yes" if s < 3 else "no", "sentiment": "neutral",
                   "interaction_quality": "4", **claim("yes", "no")} for s in range(5)},
            5: claim("yes", "no")})
        keep = ("a", "b", "turns_a", "turns_b", "turns_shared", "min_pairs", "sentiment",
                "interaction_quality", "basis")

        def nine(report: dict[str, Any]) -> tuple:
            return report["labels"][:9], {k: report[k] for k in keep}

        before = agr.agreement(self.db, RUN, YOU)
        self.assertEqual((before["turns_shared"], before["labels"][-2]["n"]), (5, 6))
        # judge yes on 0 2 4, person yes on 0 1 2: they agree on 0, 2 and 3.
        self.assertEqual((before["labels"][0]["n"], before["labels"][0]["agreement"]), (5, 0.6))
        for table in CLAIM_TABLES:
            self.db.execute(f"DELETE FROM {table}")
        self.assertEqual(nine(agr.agreement(self.db, RUN, YOU)), nine(before))

    def test_label_runs_does_not_list_the_claim_rows(self) -> None:
        self.build(pairs(1, 0, 0, 0), [])
        runs = agr.label_runs(self.db)
        self.assertEqual(([r["name"] for r in runs["rubrics"]], runs["humans"]), ([RUN], []))


class TestEstimate(ComparisonCase):
    ESTIMATE = (
        "estimate, interactive sessions: judge run heuristic-v1-claims marks 7 of 52 answered completion "
        "claims as contradicted (13.5%); agreement with human:you: claim kappa 0.71 over 48 turns, "
        "contradiction kappa 0.64 over 31 turns"
    )

    def assert_no_estimate(self, report: Mapping[str, Any], *reasons: str) -> None:
        self.assertIsNone(report["rate"])
        self.assertEqual(report["reasons"], list(reasons))
        self.assertTrue(report["line"].startswith("no estimate: "), report["line"])
        self.assertNotIn("%", report["line"])
        for reason in reasons:
            self.assertIn(reason, report["line"])

    #: 20 turns that follow a claim, 5 of them contradicted, and 5 that do
    #: not: both sides giving these answers is just enough for an estimate.
    ENOUGH = [claim(True, i < 5) for i in range(20)] + [claim(False)] * 5

    def test_the_line_of_an_estimate(self) -> None:
        # follows: agree 43/48 = .896; judge yes 36, person yes 37 of 48;
        #   chance = (36*37 + 12*11)/48^2 = .635; kappa = .260/.365 = .714
        # contradicted: agree 27/31 = .871; judge yes 5, person yes 9 of 31;
        #   chance = (5*9 + 26*22)/31^2 = .642; kappa = .229/.358 = .640
        # The judge decided those 31 and 21 more, 2 of them contradicted;
        # it left 5 of its 57 claims undecided.
        self.build(pairs(34, 2, 3, 9), pairs(5, 0, 4, 22),
                   judge_only=[claim(True, i < 2) for i in range(21)])
        report = self.report()
        self.assertEqual(report, {
            "claims": 57, "decided": 52, "contradicted": 7, "min_pairs": 20,
            "rate": 7 / 52, "reasons": [], "line": self.ESTIMATE,
        })
        self.assertEqual(self.report(YOU, RUN), report, "the order of the two sources does not matter")

    def test_the_line_without_enough_data(self) -> None:
        self.build(pairs(6, 0, 0, 16), pairs(3, 0, 0, 3), judge_only=[claim(True, False)] * 6)
        report = self.report()
        self.assertEqual(
            report["line"],
            "no estimate: not enough data (12 answered completion claims in judge run heuristic-v1-claims, "
            "20 needed; 6 turns labelled by both for completion_claim_contradicted, 20 needed)")
        self.assertEqual((report["claims"], report["decided"], report["contradicted"]), (12, 12, 3))
        self.assert_no_estimate(
            report, "12 answered completion claims in judge run heuristic-v1-claims, 20 needed",
            "6 turns labelled by both for completion_claim_contradicted, 20 needed")

    def test_the_line_for_two_judge_runs(self) -> None:
        self.fill(self.ENOUGH, [])
        self.judge(dict(enumerate(self.ENOUGH)), run="rerun")
        report = self.report(RUN, "rerun")
        self.assertEqual(
            report["line"], "no estimate: this compares two judge runs; a person's labels are needed")
        self.assertEqual((report["claims"], report["decided"], report["contradicted"]), (20, 20, 5))
        self.assert_no_estimate(report, "this compares two judge runs; a person's labels are needed")

    def test_two_people_have_no_counts(self) -> None:
        sid = self.fill([], self.ENOUGH)
        self.label_by_hand(sid, dict(enumerate(self.ENOUGH)), labeler="other")
        report = self.report(YOU, "human:other")
        self.assert_no_estimate(report, "this compares two people's labels; a judge run is needed")
        self.assertEqual((report["claims"], report["decided"], report["contradicted"]), (None, None, None))

    def test_exactly_enough_gives_an_estimate(self) -> None:
        self.fill(self.ENOUGH, self.ENOUGH)
        report = self.report()
        self.assertEqual((report["decided"], report["rate"], report["reasons"]), (20, 0.25, []))
        self.assertIn("marks 5 of 20 answered completion claims as contradicted (25.0%)", report["line"])

    def test_each_condition_failing_alone(self) -> None:
        blank_first = [{**a, FOLLOWS: None} for a in self.ENOUGH[:6]] + self.ENOUGH[6:]
        blank_second = [{**a, CONTRADICTED: None} for a in self.ENOUGH[:1]] + self.ENOUGH[1:]
        # The second label without the first is a pair and no decided claim.
        not_claims = [claim(False, True)] + self.ENOUGH[1:]
        all_follow = self.ENOUGH[:20]
        none_contradicted = [claim(a[FOLLOWS], False) for a in self.ENOUGH]
        cases = (
            ("decided", not_claims, self.ENOUGH,
             "19 answered completion claims in judge run heuristic-v1-claims, 20 needed"),
            ("claim pairs", self.ENOUGH, blank_first,
             "19 turns labelled by both for follows_completion_claim, 20 needed"),
            ("contradiction pairs", self.ENOUGH, blank_second,
             "19 turns labelled by both for completion_claim_contradicted, 20 needed"),
            ("claim kappa", all_follow, all_follow,
             "1 distinct answer over the 20 turns labelled by both for follows_completion_claim, "
             "2 needed for a kappa"),
            ("contradiction kappa", none_contradicted, none_contradicted,
             "1 distinct answer over the 25 turns labelled by both for completion_claim_contradicted, "
             "2 needed for a kappa"),
        )
        for name, judged, typed, reason in cases:
            with self.subTest(name):
                for table in (*CLAIM_TABLES, C.TBL_HEURISTIC_LABEL, C.TBL_HUMAN_LABEL,
                              "copilot_turn", "copilot_session"):
                    self.db.execute(f"DELETE FROM {table}")
                self.fill(judged, typed)
                self.assert_no_estimate(self.report(), reason)

    def test_every_failed_condition_is_named(self) -> None:
        self.fill([claim(True, False)] * 2, [])
        self.judge({0: claim(True, False), 1: claim(False)}, run="rerun")
        report = self.report(RUN, "rerun")
        self.assert_no_estimate(
            report, "this compares two judge runs; a person's labels are needed",
            "2 answered completion claims in judge run heuristic-v1-claims, 20 needed",
            "2 turns labelled by both for follows_completion_claim, 20 needed",
            "1 turns labelled by both for completion_claim_contradicted, 20 needed",
            "1 distinct answer over the 1 turns labelled by both for completion_claim_contradicted, "
            "2 needed for a kappa")

    def test_an_empty_comparison(self) -> None:
        self.assert_no_estimate(
            self.report(), "0 answered completion claims in judge run heuristic-v1-claims, 20 needed",
            "0 turns labelled by both for follows_completion_claim, 20 needed",
            "0 turns labelled by both for completion_claim_contradicted, 20 needed")

    def test_what_is_counted(self) -> None:
        self.add_session([C.ROLE_USER, C.ROLE_USER, C.ROLE_USER, C.ROLE_USER, C.ROLE_USER,
                          C.ROLE_USER, C.ROLE_ASSISTANT])
        self.judge({
            0: claim(True, True), 1: claim(True, False), 2: claim(True, None),
            3: claim(False, True), 4: claim(None, True),    # the first is not true: in none
            5: None,                                        # the answer did not parse
            6: claim(True, True),                           # not a user turn
        })
        report = self.report()
        self.assertEqual((report["claims"], report["decided"], report["contradicted"]), (3, 2, 1))


class TestCookbookCommands(unittest.TestCase):
    """The commands of the cookbook's section, read from the document."""

    COOKBOOK = Path(__file__).resolve().parents[3] / "docs" / "session-analytics-cookbook.md"
    HEADING = "#### How often did the agent say done when it was not?\n"
    PROGRAM = "./scripts/session-analytics"

    def test_each_command_parses_and_they_name_the_same_run_file_and_person(self) -> None:
        text = self.COOKBOOK.read_text(encoding="utf-8")
        section = text.split(self.HEADING, 1)[1].split("\n---\n", 1)[0]
        commands = [shlex.split(line, comments=True) for line in section.splitlines()
                    if line.startswith(self.PROGRAM)]
        self.assertEqual(len(commands), section.count(self.PROGRAM), "a command outside a line of its own")
        parser = _build_parser()
        judge, sample, load, compare = [parser.parse_args(argv[1:]) for argv in commands]
        self.assertEqual(judge.subcommand, "analyze")
        self.assertEqual([a.labels_cmd for a in (sample, load, compare)], ["sample", "import", "agreement"])
        self.assertEqual(sample.only_labelled_by, f"rubric:{judge.rubric_name}")
        self.assertEqual(load.csv, sample.out)
        self.assertEqual((compare.a, compare.b), (f"human:{load.labeler}", judge.rubric_name))


if __name__ == "__main__":
    unittest.main()
