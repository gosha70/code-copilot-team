# The three documents of the SaaS delivery benchmark: no sentence that its spec
# rules out (SC-6), and figures that follow from the committed records (SC-5).

from __future__ import annotations

import json
import re
import statistics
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
HUNT = STAGE.parent / "defect-hunt"
ONLY_CCT = "T6"  # attempted by one arm, so in no comparison
CONTAMINATED = "T10"  # the documents also compare without it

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


def requirements_of(attempt: R.Attempt) -> dict:
    return attempt.acceptance["trees"][R.TREE_FINAL]["verdict"]["requirements"]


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
        cls.attempts = R.load_attempts(STAGE)
        cls.compared = [a for a in cls.attempts if a.task != ONLY_CCT]

    def row(self, path: Path, start: str) -> list[str]:
        """The cells after the first of the table row that starts so."""
        rows = [line for line in path.read_text(encoding="utf-8").splitlines() if line.startswith(f"| {start}")]
        self.assertEqual(len(rows), 1, f"{path.name}: rows that start with {start!r}")
        return [cell.strip() for cell in rows[0].strip("|").split("|")][1:]

    def test_the_records_print_the_committed_report(self) -> None:
        self.assertEqual(report.render(STAGE), (STAGE / "report.md").read_text(encoding="utf-8"),
                         "the page promises the same text: after a change of the report's form, print report.md again")

    def test_every_attempt_is_listed(self) -> None:
        self.assertEqual(len(self.attempts), 19)
        for attempt in self.attempts:
            _, requirements, time = self.row(REPORT, f"{attempt.id.split('-')[0]} {attempt.task} `{attempt.arm}` |")
            self.assertEqual(time, f"{attempt.outcome['seconds'] / 60:.1f} min", attempt.id)
            found = list(requirements_of(attempt).values())
            self.assertEqual(requirements, "/".join(str(found.count(v)) for v in (R.MET, R.UNMET, R.UNKNOWN)), attempt.id)

    def test_the_compared_figures(self) -> None:
        for column, arm in enumerate(R.ARMS):
            attempts = [a for a in self.compared if a.arm == arm]
            self.assertEqual(len(attempts), 6)
            verdicts = [v for a in attempts for v in requirements_of(a).values()]
            delivered = [a for a in attempts if a.outcome["end"] == R.END_HANDED_OFF
                         and a.acceptance["trees"][R.TREE_FINAL]["verdict"]["accepted"] == R.MET]
            median = statistics.median(a.outcome["seconds"] for a in delivered) / 60
            for path, met, handed, time in ((REPORT, "Requirements met at the end", "Delivered:", "Time to delivery"),
                                            (SUMMARY, "Requirements met at the end", "Tasks delivered", "Median time")):
                self.assertEqual(self.row(path, met)[column], f"{verdicts.count(R.MET)} of {len(verdicts)}")
                self.assertEqual(self.row(path, handed)[column], f"{len(delivered)} of 6")
                self.assertEqual(self.row(path, time)[column].split(",")[0], f"{median:.1f} min")
            whole = sum(a.outcome["seconds"] for a in attempts) / 60
            self.assertEqual(self.row(REPORT, "Time for all six tasks")[column], f"{whole:.1f} min")
            sessions = [s for a in attempts for s in a.sessions]
            tokens = f"{sum(s['output'] for s in sessions if s['role'] != R.ROLE_REVIEW):,}"
            self.assertEqual(self.row(REPORT, "Output tokens")[column], tokens)
            if arm != R.ARM_RECHECK:
                self.assertIn(tokens, SUMMARY.read_text(encoding="utf-8"))

    def test_the_figures_without_the_contaminated_attempt(self) -> None:
        marked = {a.task for a in self.attempts if a.acceptance["transcript_search"]["hits"]}
        self.assertEqual(marked, {CONTAMINATED})
        for column, arm in enumerate(R.ARMS):
            attempts = [a for a in self.compared if a.arm == arm and a.task != CONTAMINATED]
            verdicts = [v for a in attempts for v in requirements_of(a).values()]
            delivered = [a for a in attempts if a.outcome["end"] == R.END_HANDED_OFF]
            median = statistics.median(a.outcome["seconds"] for a in delivered) / 60
            for path in (REPORT, SUMMARY):
                cell = {name: self.row(path, f"Without {CONTAMINATED}: {name}")[column]
                        for name in ("requirements met", "tasks delivered", "median time to delivery")}
                self.assertEqual(cell["requirements met"], f"{verdicts.count(R.MET)} of {len(verdicts)}")
                self.assertEqual(cell["tasks delivered"], f"{len(delivered)} of {len(attempts)}")
                self.assertEqual(cell["median time to delivery"].split(",")[0], f"{median:.1f} min")

    def test_the_printed_report_agrees_that_cct_never_finished_t4(self) -> None:
        self.assertIn("On T4 it never said so", self.row(REPORT, 'Requirements met when the agent first said')[2])
        printed = STAGE / "report.md"
        self.assertEqual(self.row(printed, "014-T4-r1-cct-s1")[3], report.NOT_APPLICABLE)
        first = next(line for line in printed.read_text(encoding="utf-8").splitlines()
                     if line.startswith("| 2. Requirements met at first declared completion"))
        self.assertIn("100.0% over 5 attempts, 0 requirements unknown, 1 attempts not applicable", first)

    def test_the_review_figures(self) -> None:
        printed = (STAGE / "report.md").read_text(encoding="utf-8")
        rejected = re.search(r"First review round rejected .*?(\d+ of \d+)", printed).group(1)
        self.assertTrue(self.row(REPORT, "Phases sent back")[2].startswith(rejected))
        self.assertIn(f"the first review sent back {rejected} phases", SUMMARY.read_text(encoding="utf-8"))

    def test_the_figures_of_the_defect_hunt(self) -> None:
        """Counted again from the testers' findings, the key and the ratings fixed before it was opened."""
        key = json.loads((HUNT / "key.json").read_text(encoding="utf-8"))
        fails = {f["id"]: [key[f"{path.stem}-{version}"] for version in f["fails"]]
                 for path in (HUNT / "findings").glob("*.json") for f in json.loads(path.read_text(encoding="utf-8"))}
        counted, _, inherited = (HUNT / "ratings.md").read_text(encoding="utf-8").partition("## Reported apart")
        rows = re.compile(r"^\| \d+ \| (T\d+-\d+) \|.*\| \**(major|minor|trivial)\b[^|]*\|$", re.MULTILINE)
        rating = dict(rows.findall(counted))
        apart = dict(rows.findall(inherited))
        self.assertEqual((len(fails), len(rating), len(apart)), (23, 12, 3))
        for shared in set(fails) - set(rating) - set(apart):
            self.assertEqual(sorted(fails[shared]), sorted(R.ARMS), shared)
        result = HUNT / "result.md"
        for column, arm in enumerate(R.ARMS):
            mine = [i for i in rating if arm in fails[i]]
            for name in ("major", "minor", "trivial"):
                count = str(sum(rating[i] == name for i in mine))
                self.assertEqual(self.row(REPORT, f"Hunt: {name}")[column], count)
                if name == "major":
                    self.assertEqual(self.row(result, "Major")[column], count)
            self.assertEqual(self.row(REPORT, "Hunt: all |")[column], str(len(mine)))
            self.assertEqual(self.row(result, "All |")[column], str(len(mine)))
            self.assertEqual(self.row(REPORT, "Hunt: all, without T4")[column],
                             str(sum(not i.startswith("T4-") for i in mine)))


if __name__ == "__main__":
    unittest.main()
