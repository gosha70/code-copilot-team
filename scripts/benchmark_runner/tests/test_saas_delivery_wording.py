# The three documents of the SaaS delivery benchmark: no sentence that its spec
# rules out (SC-6), and figures that follow from the committed records (SC-5).

from __future__ import annotations

import re
import sys
import unittest
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[3]
for _path in (_REPO_ROOT, _REPO_ROOT / "scripts"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from benchmarks.adapters.saas_delivery import records as R, report  # noqa: E402

DOCS = _REPO_ROOT / "docs"
REPORT = DOCS / "saas-delivery-benchmark.md"
SUMMARY = DOCS / "saas-delivery-benchmark-summary.md"
GUIDE = DOCS / "saas-delivery-benchmark-partner-guide.md"
STAGE = _REPO_ROOT / "benchmarks" / "evidence" / "saas-delivery" / "small-run"

# Claims that "The summary's sentences" of the spec does not allow.
FORBIDDEN = (
    r"\bCCT (?:reduces|prevents|saves|improves|guarantees)\b",
    r"\breduc(?:es|ed|ing) (?:defects|rework|incidents|bugs)\b",
    r"\bsav(?:es|ed|ing) (?:\d+ )?(?:hours|dollars|money|time)\b",
    r"\breturn on investment\b", r"\bROI\b", r"\bproductiv", r"\bmore secure\b",
    r"\bfor SaaS teams\b", r"\bin production\b", r"\bstatistically (?:proven|significant)\b",
    r"\bdefects? (?:were |was )?(?:prevented|avoided)\b",
)
MONEY = re.compile(r"\$\s?\d|\bdollars?\b", re.IGNORECASE)
COHORT = "first-pass review rejection in a historical cohort of 19 features, with no control arm"


class TestWording(unittest.TestCase):
    def test_no_forbidden_claim(self) -> None:
        for path in (REPORT, SUMMARY, GUIDE):
            text = " ".join(path.read_text(encoding="utf-8").split())
            for pattern in FORBIDDEN:
                with self.subTest(document=path.name, pattern=pattern):
                    self.assertIsNone(re.search(pattern, text, re.IGNORECASE))

    def test_the_historical_cohort_has_its_description(self) -> None:
        self.assertIn(COHORT, SUMMARY.read_text(encoding="utf-8"))
        for path in (REPORT, GUIDE):
            self.assertNotRegex(path.read_text(encoding="utf-8"), r"\b9 (?:of|/) ?19\b|\b19 features\b")

    def test_money_is_no_compared_measure(self) -> None:
        for path in (SUMMARY, GUIDE):
            self.assertIsNone(MONEY.search(path.read_text(encoding="utf-8")), path.name)
        before, _, _ = REPORT.read_text(encoding="utf-8").partition("### What the run cost")
        lines = [line for line in before.splitlines() if MONEY.search(line)]
        self.assertEqual(len(lines), 1, "only the limit of an attempt may name money before the appendix")
        self.assertTrue(lines[0].startswith("| Limits for one attempt |"))


class TestFigures(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.printed = report.render(STAGE)
        cls.attempts = R.load_attempts(STAGE)

    def test_the_records_print_the_committed_report(self) -> None:
        self.assertEqual(self.printed, (STAGE / "report.md").read_text(encoding="utf-8"))

    def test_every_attempt_is_listed_with_its_time(self) -> None:
        text = REPORT.read_text(encoding="utf-8")
        self.assertEqual(len(self.attempts), 19)
        for attempt in self.attempts:
            row = next(line for line in text.splitlines()
                       if line.startswith(f"| {attempt.id.split('-')[0]} {attempt.task} `{attempt.arm}` |"))
            self.assertTrue(row.endswith(f"| {attempt.outcome['seconds'] / 60:.1f} min |"), row)

    def test_the_totals_follow_from_the_records(self) -> None:
        every = [{a.arm for a in self.attempts if a.task == task} for task in ("T7", "T10", "T8", "T1", "T4", "T9")]
        self.assertTrue(all(arms == set(R.ARMS) for arms in every))
        sessions = {arm: [s for a in self.attempts if a.arm == arm and a.task != "T6" for s in a.sessions]
                    for arm in R.ARMS}
        for path in (REPORT, SUMMARY):
            text = path.read_text(encoding="utf-8")
            for arm in (R.ARM_PLAIN, R.ARM_CCT):
                tokens = sum(s["output"] for s in sessions[arm] if s["role"] != R.ROLE_REVIEW)
                minutes = sum(a.outcome["seconds"] for a in self.attempts if a.arm == arm and a.task != "T6") / 60
                self.assertIn(f"{tokens:,}", text)
                self.assertIn(f"{minutes:.1f}", text)
            planning = sum(s["seconds"] for s in sessions[R.ARM_CCT] if s["role"] == R.ROLE_PLAN) / 60
            self.assertIn(f"{planning:.1f}", text)
        for figure in ("median 3.6 min", "median 5.5 min", "median 15.6 min", "4 of 14 (28.6%) phases",
                       "0 of 33 (0.0%) requirements"):
            self.assertIn(figure, self.printed)


if __name__ == "__main__":
    unittest.main()
