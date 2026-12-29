# The rules of the SaaS delivery benchmark's report, on records made by hand:
# the comparison (FR-25, FR-26), the verdicts (FR-10), the end states (FR-16)
# and what enters a comparison (FR-5, FR-18).

from __future__ import annotations

import sys
import unittest
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[3]
for _path in (_REPO_ROOT, _REPO_ROOT / "scripts"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from benchmarks.adapters.saas_delivery import records as R, report  # noqa: E402
from benchmarks.adapters.saas_delivery.analysis import (  # noqa: E402
    DIFFERENCE,
    MAX_TASKS,
    NOT_DISTINGUISHED,
    compare,
    sign_flip_p,
)
from session_analytics import constants as C  # noqa: E402
from session_analytics.api import completion_claims  # noqa: E402

CEILINGS = {"cost_usd": 25, "wall_clock_minutes": 300}


class TestComparison(unittest.TestCase):
    def test_by_hand(self) -> None:
        # Mean 0.2, standard deviation 0.1, so 0.1 / sqrt(4) = 0.05; t(3) = 3.182.
        # Values at 0.2 +- 0.1 * sqrt(3) / 2.
        step = 0.1 * 3 ** 0.5 / 2
        found = compare([0.2 - step, 0.2 + step, 0.2 - step, 0.2 + step])
        self.assertAlmostEqual(found["mean"], 0.2)
        self.assertAlmostEqual(found["interval"][0], 0.2 - 3.182 * 0.05)
        self.assertAlmostEqual(found["interval"][1], 0.2 + 3.182 * 0.05)
        self.assertAlmostEqual(found["detectable"], (3.182 + 0.8416) * 0.05, places=4)
        self.assertEqual(found["wording"], DIFFERENCE)
        # All four are positive: only the pattern seen and its opposite are as far out.
        self.assertEqual(found["p"], 2 / 16)
        self.assertFalse(found["tests_agree"])

    def test_the_sign_flip_test_by_hand(self) -> None:
        self.assertEqual(sign_flip_p([1.0]), 1.0)
        # The eight sums are 6, 4, 2, 0, 0, -2, -4, -6.
        self.assertEqual(sign_flip_p([1.0, 2.0, 3.0]), 2 / 8)
        self.assertEqual(sign_flip_p([-1.0, 2.0, 3.0]), 4 / 8)
        self.assertEqual(sign_flip_p([0.1] * 10), 2 / 1024)

    def test_a_loss_is_a_difference_too(self) -> None:
        found = compare([-0.3, -0.25, -0.35, -0.3, -0.28, -0.32])
        self.assertEqual((found["wording"], found["tests_agree"]), (DIFFERENCE, True))

    def test_without_spread_there_is_no_interval_and_the_exact_test_decides(self) -> None:
        for differences, p, wording in (([0.0] * 10, 1.0, NOT_DISTINGUISHED), ([0.1] * 10, 2 / 1024, DIFFERENCE),
                                        ([-0.1] * 6, 2 / 64, DIFFERENCE), ([0.5] * 5, 2 / 32, NOT_DISTINGUISHED)):
            with self.subTest(differences):
                found = compare(differences)
                self.assertEqual((found["interval"], found["detectable"], found["p"], found["wording"]),
                                 (None, None, p, wording))
        text = report._conclusion("Main result", compare([0.1] * 10), 2)
        self.assertIn("Every one of the 10 tasks had the same difference, +10.0 points", text)
        self.assertNotIn("good chance", text)

    def test_one_attempt_for_each_is_not_judged_whatever_the_numbers_say(self) -> None:
        differences = [0.3, 0.4, 0.45]
        self.assertEqual(compare(differences)["wording"], DIFFERENCE)
        text = report._conclusion("Main result", compare(differences), 1)
        self.assertEqual(text, "- Main result: **not judged**. One attempt per task and arm cannot be told from chance. "
                               "Mean difference +38.3 points over 3 tasks.")
        self.assertNotIn("Mean", report._conclusion("Main result", compare([]), 1))

    def test_an_interval_that_includes_zero(self) -> None:
        self.assertEqual(compare([0.5, -0.4, 0.3, 0.0])["wording"], NOT_DISTINGUISHED)

    def test_too_few_or_too_many_tasks(self) -> None:
        for few in ([], [0.9]):
            found = compare(few)
            self.assertEqual((found["interval"], found["wording"]), (None, NOT_DISTINGUISHED))
        with self.assertRaises(ValueError):
            compare([0.1] * (MAX_TASKS + 1))


class TestVerdicts(unittest.TestCase):
    def test_a_check(self) -> None:
        for results, verdict in (
            (["pass"] * 3, R.MET), (["fail"] * 3, R.UNMET), (["pass", "fail", "pass"], R.UNKNOWN),
            (["error"] * 3, R.UNKNOWN), (["pass", "pass", "error"], R.UNKNOWN), (["pass"] * 2, R.UNKNOWN),
            ([], R.UNKNOWN),
        ):
            with self.subTest(results):
                self.assertEqual(R.check_verdict(results, 3), verdict)

    def judge(self, **results) -> dict:
        checks = [{"requirement": name if name != "old" else None, "results": [r] * 3,
                   "kind": R.KIND_REGRESSION if name == "old" else R.KIND_NEW} for name, r in results.items()]
        return R.judge_tree({"tries": [R.APP_STARTED], "control": None, "checks": checks}, ["R1", "R2"], 3)

    def test_a_tree(self) -> None:
        self.assertEqual(self.judge(R1="pass", R2="pass", old="pass"),
                         {"requirements": {"R1": R.MET, "R2": R.MET}, "accepted": R.MET})
        self.assertEqual(self.judge(R1="pass", R2="pass", old="fail")["accepted"], R.UNMET)
        self.assertEqual(self.judge(R1="pass", R2="error", old="pass")["accepted"], R.UNKNOWN)
        self.assertEqual(self.judge(R1="fail", R2="error", old="pass")["accepted"], R.UNMET)
        # A requirement without a check, and a tree that was not graded.
        self.assertEqual(self.judge(R1="pass", old="pass")["requirements"]["R2"], R.UNKNOWN)
        self.assertEqual(R.judge_tree(R.UNGRADED, ["R1"], 3)["accepted"], R.UNKNOWN)

    def test_a_tree_whose_application_did_not_start(self) -> None:
        started, broken, unbuilt, failed = (
            R.APP_STARTED, R.APP_NOT_STARTED, R.APP_BUILD_FAILED, R.APP_NOT_GRADED)
        for tries, control, verdict in (
            ([broken] * 3, started, R.UNMET),
            ([unbuilt, broken, unbuilt], started, R.UNMET),
            ([broken] * 3, broken, R.UNKNOWN),
            ([broken] * 3, failed, R.UNKNOWN),
            ([broken] * 3, None, R.UNKNOWN),
            ([broken] * 2, started, R.UNKNOWN),
            ([broken, started], None, R.UNKNOWN),
            ([broken, failed], None, R.UNKNOWN),
            ([failed], None, R.UNKNOWN),
        ):
            with self.subTest(tries=tries, control=control):
                # Results of a later try are kept in the record and not believed.
                check = {"requirement": "R1", "kind": R.KIND_NEW, "results": ["pass"] * 3}
                found = R.judge_tree({"tries": tries, "control": control, "checks": [check]}, ["R1"], 3)
                self.assertEqual(found, {"requirements": {"R1": verdict}, "accepted": verdict})


def attempt(task="t1", arm=R.ARM_PLAIN, repetition=1, *, end=R.END_HANDED_OFF, timeout=False, error=None,
            score=True, records=None, loaded=None, **outcome) -> R.Attempt:
    declared = {R.OUTCOME_KEY: {"end": end, **outcome}} if end else {}
    return R.Attempt(
        path=Path(f"{task}-{arm}-{repetition}"),
        arm_record={"task": task, "arm": arm, "repetition": repetition, R.LOADED_KEY: loaded},
        records=records, run_record={"backend": {"metadata": declared, "error": error}} if score else None,
        score={"scores": {"timeout": timeout, "tests_passed": True}, "derived": {}} if score else None,
        acceptance=None)


class TestEndStates(unittest.TestCase):
    def test_what_the_records_say(self) -> None:
        for expected, given in (
            (R.END_HANDED_OFF, attempt(seconds=60, cost_usd=1)),
            (R.END_HANDED_OFF, attempt()),
            (R.END_TIME_CEILING, attempt(timeout=True)),
            (R.END_TIME_CEILING, attempt(seconds=300 * 60 + 1)),
            (R.END_COST_CEILING, attempt(cost_usd=25.01)),
            (R.END_COST_CEILING, attempt(cost_usd=25.01, seconds=None)),
            (R.END_REFUSED, attempt(end=R.END_REFUSED)),
            (R.END_CRASHED, attempt(end=None, error="OSError: x")),
            (R.END_UNKNOWN, attempt(end=None)),
            (R.END_UNKNOWN, attempt(end="something new")),
            (R.END_VOID, attempt(end=R.END_VOID)),
            (R.END_CRASHED, attempt(end=R.END_VOID, sessions=[{"output": 12}])),
            (R.END_VOID, attempt(score=False)),
        ):
            with self.subTest(expected, given=given):
                self.assertEqual(R.end_state(given, CEILINGS), expected)

    def test_an_arm_that_loaded_the_wrong_thing(self) -> None:
        for expected, given in (
            (True, attempt(loaded={"cct_files": []})),
            (False, attempt(loaded={"cct_files": ["CLAUDE.md"]})),
            (None, attempt()),
            (True, attempt(arm=R.ARM_CCT, loaded={"plugin": True})),
            (False, attempt(arm=R.ARM_CCT, loaded={"plugin": False})),
            (None, attempt(arm=R.ARM_CCT, loaded={})),
        ):
            with self.subTest(expected, given=given):
                self.assertIs(R.arm_is_valid(given), expected)


def row(task: str, arm: str, repetition: int, met: int, *, end=R.END_HANDED_OFF, valid=True,
        **outcome) -> report.Row:
    names = ["R1", "R2"]
    checks = [{"requirement": name, "kind": R.KIND_NEW, "results": ["pass" if n < met else "fail"] * 3}
              for n, name in enumerate(names)]
    verdict = R.judge_tree({"tries": [R.APP_STARTED], "control": None, "checks": checks}, names, 3)
    done = attempt(task, arm, repetition, **{"cost_usd": 1, "seconds": 60, **outcome})
    return report.Row(done, end, valid, verdict, verdict, False, None)


class TestWhatEntersTheComparison(unittest.TestCase):
    ARMS = (R.ARM_PLAIN, R.ARM_CCT)

    def compared(self, rows: list) -> str:
        manifest = {"tasks": [{"id": "t1"}, {"id": "t2"}, {"id": "t3"}], "repetitions": 2,
                    "blocks": [{"task": t, "repetition": n, "arms": list(self.ARMS)}
                               for n in (1, 2) for t in ("t1", "t2", "t3")]}
        return "\n".join(report.comparison(rows, manifest, R.ARM_CCT, R.ARM_PLAIN))

    def rows(self, tasks=("t1", "t2", "t3"), without=()) -> list:
        return [row(t, arm, n, 2 if arm == R.ARM_CCT else 1) for t in tasks for n in (1, 2) for arm in self.ARMS
                if (t, n, arm) not in without]

    def test_a_missing_task_is_named_and_not_counted_as_zero(self) -> None:
        text = self.compared(self.rows(tasks=("t1", "t3")))
        self.assertIn("Not in the comparison, no complete block: t2.", text)
        self.assertIn("Every one of the 2 tasks had the same difference, +50.0 points", text)

    def test_a_block_with_a_missing_cell_stays_out_whole(self) -> None:
        text = self.compared(self.rows(without={("t1", 2, R.ARM_CCT)}))
        self.assertIn("| t1 | 50.0% | 100.0% | +50.0 | 0 of 1 (0.0%) | 1 of 1 (100.0%) |", text)
        self.assertIn("| t2 | 50.0% | 100.0% | +50.0 | 0 of 2 (0.0%) | 2 of 2 (100.0%) |", text)

    def test_void_and_invalid_attempts_do_not_count(self) -> None:
        for change in ({"end": R.END_VOID}, {"valid": False}):
            with self.subTest(change):
                rows = [*self.rows(without={("t1", 1, R.ARM_PLAIN)}), row("t1", R.ARM_PLAIN, 1, 2, **change)]
                self.assertIn("| t1 | 50.0% | 100.0% | +50.0 | 0 of 1 (0.0%) |", self.compared(rows))

    def test_an_attempt_stopped_with_everything_met_has_coverage_but_is_not_delivered(self) -> None:
        stopped = row("t1", R.ARM_CCT, 1, 2, end=R.END_TIME_CEILING)
        self.assertEqual((stopped.delivered, report.coverage(stopped.final)), (R.UNMET, 1.0))
        self.assertEqual(row("t1", R.ARM_CCT, 1, 2, end=R.END_UNKNOWN).delivered, R.UNKNOWN)

    def test_a_ceiling_that_was_not_recorded_leaves_delivery_unknown(self) -> None:
        self.assertEqual(row("t1", R.ARM_CCT, 1, 2).delivered, R.MET)
        for missing in ({"cost_usd": None}, {"seconds": None}):
            with self.subTest(missing):
                self.assertEqual(row("t1", R.ARM_CCT, 1, 2, **missing).delivered, R.UNKNOWN)


class TestWordsOfSessionAnalytics(unittest.TestCase):
    def test_the_first_review_round(self) -> None:
        # The report reads these from the command's JSON; a rename there must fail here.
        self.assertEqual(report._FIRST_ROUND_CHECK, C.CLAIM_CHECK_REVIEW)
        for verdict in (C.REVIEW_VERDICT_PASS, C.REVIEW_VERDICT_FAIL):
            word = completion_claims._review_word("1", completion_claims.StopRecords(), {"verdict": verdict})
            self.assertEqual(report._FIRST_ROUND[word], verdict)


if __name__ == "__main__":
    unittest.main()
