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

REPO = Path(__file__).resolve().parents[3]
SA_README = REPO / "scripts" / "session_analytics" / "README.md"
PACKAGE_README = REPO / "packages" / "agentic-records" / "README.md"
CHANGELOG = REPO / "CHANGELOG.md"
REPO_STRUCTURE = REPO / "docs" / "repo-structure.md"
WORKFLOW = REPO / ".github" / "workflows" / "session-analytics-smoke.yml"

SECTION_HEADING = "## Record contract (agentic-records, #583)"
ISSUE = "#583"
RULE_COUNT = 8
#: A closing verb before an issue number closes it on merge, in any form.
CLOSING_VERB = re.compile(r"\b(close[sd]?|closing|fix(?:e[sd])?|resolve[sd]?)\b[^\n#]{0,40}#583", re.I)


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
        self.assertEqual(CONTRACT_VERSION, "0.1.0")
        self.assertIn(CONTRACT_VERSION, text)
        self.assertIn("--no-index", text)
        self.assertIn("--no-deps", text)
        rules = section(text, "## The eight rules")
        numbers = re.findall(r"^(\d+)\. \*\*", rules, re.M)
        self.assertEqual(numbers, [str(n) for n in range(1, RULE_COUNT + 1)])
        self.assertIn("0.x is unstable", text)

    def test_the_package_readme_states_its_two_limits(self) -> None:
        text = flat(read(PACKAGE_README))
        self.assertIn("judge KPIs", text)
        self.assertIn("not** gated on `driver`", text)
        self.assertIn("load_entry_points()", text)
        self.assertIn("third-party code", text)
        self.assertIn("only plugins you trust", text)

    def test_the_changelog_unreleased_block_names_the_issue_and_the_recreate(self) -> None:
        text = read(CHANGELOG)
        start = text.index("## [Unreleased]")
        end = text.index("\n## [", start + 1)
        block = flat(text[start:end])
        self.assertIn(ISSUE, block)
        self.assertIn("schema 15", block)
        self.assertIn("recreate", block)
        self.assertIn("rule 8", block)
        self.assertIn("kiro-stream-json", block)

    def test_no_closing_verb_precedes_the_issue_number_in_the_docs(self) -> None:
        for path in (SA_README, PACKAGE_README, CHANGELOG, REPO_STRUCTURE):
            with self.subTest(path=path.name):
                self.assertIsNone(CLOSING_VERB.search(read(path)))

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
