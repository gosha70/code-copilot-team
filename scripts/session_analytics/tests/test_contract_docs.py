# The documentation and CI of the record contract (FR-29): the Session
# Analytics README says the store is recreated, not migrated, and documents
# `evaluate` and `eventlog`; the package README states the contract version,
# the eight rules and the offline install; the CHANGELOG and the repository
# map name the feature; the smoke workflow runs the package's tests.

from __future__ import annotations

import re
import unittest
from pathlib import Path

from agentic_records.model import CONTRACT_VERSION

import session_analytics.tests  # noqa: F401 - the suite's own home

REPO = Path(__file__).resolve().parents[3]
SA_README = REPO / "scripts" / "session_analytics" / "README.md"
PACKAGE_README = REPO / "packages" / "agentic-records" / "README.md"
CHANGELOG = REPO / "CHANGELOG.md"
REPO_STRUCTURE = REPO / "docs" / "repo-structure.md"
WORKFLOW = REPO / ".github" / "workflows" / "session-analytics-smoke.yml"

SECTION_HEADING = "## Record contract (agentic-records, #583)"
ISSUE = "#583"
RULE_COUNT = 8
#: A closing verb directly before ANY issue number closes it on merge, in any form.
CLOSING_VERB = re.compile(r"\b(?:close[sd]?|closing|fix(?:e[sd])?|resolve[sd]?)\b:?\s+(?:[\w.-]+/[\w.-]+)?#\d+", re.I)

#: A distinctive phrase of each rule's substance, from the issue's "Rules the
#: contract states (normative)", as the package README states it.
RULE_SUBSTANCE = {
    1: ("`0` and `False` mean provided", "Never coerce one into the other"),
    2: ("returns `not_measurable`, never a number",),
    3: ("`order_only`", "duration figures and counts it"),
    4: ("stored verbatim", "belongs to evaluators"),
    5: ("`turn_identity` capability is `True`", "marked `heuristic`"),
    6: ("Raw tool names are kept", "data files", "not from code"),
    7: ("before its first write", "`tool_input` and `tool_output` become `False`"),
    8: ("`driver == human`", "nothing else is inferred from `kind`"),
}


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def flat(text: str) -> str:
    """``text`` with every run of whitespace (hard wraps included) as one space."""
    return " ".join(text.split())


def section(text: str, heading: str) -> str:
    """The text from ``heading`` to the next heading of the same level."""
    level = heading.split(" ")[0]
    start = text.index(heading)
    after = re.search(rf"^{re.escape(level)} ", text[start + len(heading):], re.M)
    return text[start:] if after is None else text[start:start + len(heading) + after.start()]


class TestContractDocs(unittest.TestCase):
    def test_session_analytics_readme_has_the_record_contract_section(self) -> None:
        text = read(SA_README)
        self.assertIn(SECTION_HEADING, text)
        body = section(text, SECTION_HEADING).lower()
        self.assertIn("ingest --full", body)
        self.assertIn("no migration", body)
        self.assertIn("recreate", body)

    def test_the_section_says_what_recreating_loses(self) -> None:
        body = flat(section(read(SA_README), SECTION_HEADING)).lower()
        for lost in ("human feedback", "verdicts", "judge's labels", "no longer on disk",
                     "keep a copy"):
            self.assertIn(lost, body)

    def test_the_commands_are_documented(self) -> None:
        text = read(SA_README)
        body = section(text, SECTION_HEADING)
        for command in ("evaluate", "eventlog"):
            self.assertIn(f"session-analytics {command}", body)
            self.assertRegex(text, rf"\| `{command}`")

    def test_the_section_states_the_limits_it_promises(self) -> None:
        body = flat(section(read(SA_README), SECTION_HEADING))
        self.assertIn("not_measurable", body)
        self.assertIn("headless.trajectory", body)
        self.assertIn("does not carry:** step text, tool input, tool output or an observation's value", body)
        self.assertIn("attempt directory's absolute path", body)
        self.assertIn("ONE recorded capture", body)
        self.assertIn("kiro-stream-json", body)

    def test_the_package_readme_states_version_rules_and_offline_install(self) -> None:
        text = read(PACKAGE_README)
        self.assertEqual(CONTRACT_VERSION, "0.1.1")
        self.assertIn(CONTRACT_VERSION, text)
        self.assertIn("--no-index", text)
        self.assertIn("--no-deps", text)
        rules = section(text, "## The eight rules")
        numbers = re.findall(r"^(\d+)\. \*\*", rules, re.M)
        self.assertEqual(numbers, [str(n) for n in range(1, RULE_COUNT + 1)])
        self.assertIn("0.x is unstable", text)
        by_number = {int(m.group(1)): m.group(0) for m in re.finditer(r"^(\d+)\. .*$", rules, re.M)}
        for number, phrases in RULE_SUBSTANCE.items():
            for phrase in phrases:
                self.assertIn(phrase, by_number[number], f"rule {number}: {phrase}")

    def test_the_package_readme_states_its_two_limits(self) -> None:
        text = flat(read(PACKAGE_README))
        self.assertIn("judge KPIs", text)
        self.assertIn("not** gated on `driver`", text)
        self.assertIn("load_entry_points()", text)
        self.assertIn("third-party code", text)
        self.assertIn("only plugins you trust", text)

    def test_the_changelog_section_with_the_issue_names_the_recreate(self) -> None:
        # The entry sits under [Unreleased] until a release moves it into that
        # release's own section, so the section that names the issue is read.
        sections = re.split(r"\n(?=## \[)", read(CHANGELOG))
        ours = [s for s in sections if s.startswith("## [") and ISSUE in s]
        self.assertTrue(ours, "no CHANGELOG section names " + ISSUE)
        block = flat(ours[0])
        self.assertIn(ISSUE, block)
        self.assertIn("schema 15", block)
        self.assertIn("recreate", block)
        self.assertIn("rule 8", block)
        self.assertIn("kiro-stream-json", block)

    def test_no_closing_verb_directly_precedes_any_issue_number_in_the_docs(self) -> None:
        for path in (SA_README, PACKAGE_README, REPO_STRUCTURE):
            with self.subTest(path=path.name):
                self.assertIsNone(CLOSING_VERB.search(read(path)))
        # The CHANGELOG also holds entries merged from elsewhere, which close
        # their own issues; this feature's entries are the ones naming #583.
        ours = [p for p in re.split(r"\n\s*\n", read(CHANGELOG)) if ISSUE in p]
        self.assertGreaterEqual(len(ours), 2)
        for paragraph in ours:
            self.assertIsNone(CLOSING_VERB.search(paragraph), paragraph[:60])

    def test_the_closing_verb_pattern_catches_what_it_should(self) -> None:
        for bad in ("Closes #12", "fixed #3", "resolve: #7", "closing gosha70/x#9", "FIXES  #5"):
            self.assertIsNotNone(CLOSING_VERB.search(bad), bad)
        for fine in ("issue #583", "(#583)", "part of #400", "resolve a target (#479)"):
            self.assertIsNone(CLOSING_VERB.search(fine), fine)

    def test_the_repository_map_lists_the_package(self) -> None:
        text = read(REPO_STRUCTURE)
        self.assertIn("packages/", text)
        self.assertIn("agentic-records", text)

    def test_the_smoke_workflow_runs_the_packages_tests_under_python_311(self) -> None:
        text = read(WORKFLOW)
        self.assertIn("packages/agentic-records/**", text)
        self.assertIn("python-version: '3.11'", text)
        self.assertIn("discover -s packages/agentic-records/tests", text)


if __name__ == "__main__":
    unittest.main()
