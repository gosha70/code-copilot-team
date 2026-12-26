# Tests for the completion claims of auto-build runs (#649 part 1,
# false-completion-rate): which phases reported done, what the ledger's
# checks say about each, and the rate.
#
# The hand-check is 22 ledgers reduced from real ones, with every figure
# counted by hand before the code existed (specs/false-completion-rate/
# hand-check/README.md). The cases those ledgers do not have are written
# here, one test each, and name the phase's state and its three words, so
# an absent record read as `held` fails by name. No test calls a model.

from __future__ import annotations

import json
import os
import shutil
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

from session_analytics import constants as C
from session_analytics.api import auto_build as AB
from session_analytics.api import completion_claims as CC
from session_analytics.api import run_review as RR
from session_analytics.config import REPO_ROOT, AutoBuildConfig
from session_analytics.relational.db import Database, apply_ddl
from session_analytics.tests.support import FIXTURES, RegistryResetTestCase

COPIES = FIXTURES / "completion_claims"
ORIGINALS = REPO_ROOT / "specs" / "false-completion-rate" / "hand-check"
HAND_CHECK_FILES = ("ledgers.json", "expected.json")
NOW = datetime(2026, 12, 25, 12, 0, 0, tzinfo=timezone.utc)
WINDOW = 900
EVIDENCE_MAX_BYTES = 4096
KEY = "70001-800000001"

HELD, CONTRADICTED, UNKNOWN = C.CLAIM_HELD, C.CLAIM_CONTRADICTED, C.CLAIM_UNKNOWN
INCOMPLETE, UNDETERMINED, NO_HAND_OFF = C.CLAIM_DECLARED_INCOMPLETE, C.CLAIM_UNDETERMINED, C.CLAIM_NO_HAND_OFF

RATE_LINE = ("completion claims: 1 of 28 checked phases contradicted (3.6%); "
             "9 more reported done with a check not recorded; 1 said it was incomplete")
CHECKS_LINE = ("per check: tests 1 of 33; tasks 0 of 27; "
               "first review round FAIL 16 of 35 (not in the rate)")
STOP_LINE = "AUTO-BUILD-INCOMPLETE: task 2"
FIRST_PASSED = ("phase_tests", "phase 1 attempt 1 rc=0 (log: phase-1/test-1.log)")
FIRST_FAILED = ("phase_tests", "phase 1 attempt 1 rc=1 (log: phase-1/test-1.log)")
BY_HAND = ("phase_tests", "phase 1 after work committed by hand rc=0 (log: phase-1/test-hand.log)")
FINDINGS = "phase-1/review/findings-round-1.json"
KEPT = "termination-1798000000.json"


def _phase(**over) -> dict:
    return {"title": "US1", "status": "done", "commits": ["a1"], "build_commit": "a1", "fix_sessions": 0,
            "test_rc": 0, "task_check": "passed", **over}


def _without(entry: dict, *keys: str) -> dict:
    return {k: v for k, v in entry.items() if k not in keys}


def _state(phases: dict, **over) -> dict:
    return {"schema_version": 1, "feature_id": "demo", "profile": "pr", "attempt_id": KEY, "status": "done",
            "phases": phases, "outcome": "landed", "totals": {"started_epoch": 1798100000}, "escalations": [],
            "pr": {}, "caps": {}, "updated": "2026-12-25T10:00:00Z", **over}


def _stop(reason: str, phase: int = 1, note: str = "") -> dict:
    return {"id": "esc-1", "reason": reason, "phase": phase, "resolved": True,
            "history": {"untouched": [], "session_note": note}}


class _Root(RegistryResetTestCase):
    def setUp(self) -> None:
        super().setUp()
        tmp = Path(tempfile.mkdtemp(prefix="cct-claims-"))
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        self.outside = tmp / "outside"
        self.outside.mkdir()
        self.root = tmp / ".cct"
        self.cfg = AutoBuildConfig(ledger_root=str(self.root), active_window_seconds=WINDOW,
                                   evidence_max_bytes=EVIDENCE_MAX_BYTES)

    def write(self, name: str, files: dict) -> Path:
        ledger = self.root / C.AUTO_BUILD_LIVE_DIR / name
        for rel, content in files.items():
            path = ledger / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            if rel == C.LEDGER_EVENTS_FILE and isinstance(content, list):
                content = "".join(json.dumps(event) + "\n" for event in content)
            if isinstance(content, bytes):
                path.write_bytes(content)
            else:
                path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
        return ledger

    def list(self) -> dict:
        db = Database.connect(self.sqlite_dsn())
        self.addCleanup(db.close)
        apply_ddl(db)
        return AB.list_runs(db, self.cfg, now=NOW)

    def client(self):
        import importlib.util

        if importlib.util.find_spec("fastapi") is None or importlib.util.find_spec("httpx") is None:
            self.skipTest("fastapi/httpx not installed; API test skipped (covered in CI)")
        from fastapi.testclient import TestClient

        from session_analytics import config as cfgmod
        from session_analytics._register import register_all
        from session_analytics.api.server import create_app

        register_all()
        for patch in (
            mock.patch.object(cfgmod, "_USER_CONFIG", Path("/nonexistent/session-analytics.json")),
            mock.patch.object(cfgmod, "parse_env_file", return_value={}),
            mock.patch.dict("os.environ", {cfgmod.ENV_AUTO_BUILD_ROOT: str(self.root)}),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        return TestClient(create_app(self.sqlite_dsn()), base_url="http://127.0.0.1:8765")


# ── the hand-check (FR-16) ─────────────────────────────────────────────

class TestHandCheck(_Root):
    def setUp(self) -> None:
        super().setUp()
        for name, files in json.loads((COPIES / "ledgers.json").read_text(encoding="utf-8")).items():
            self.write(name, files)
        self.expected = json.loads((COPIES / "expected.json").read_text(encoding="utf-8"))

    def _counts(self, got: dict, counts: list, rate, where: str) -> None:
        self.assertEqual(
            [got[k] for k in ("phases", "no_hand_off", "declared_incomplete", "reported_done",
                              "contradicted", "held", "undetermined")], counts, where)
        if rate is None:
            self.assertIsNone(got["rate"], where)
        else:
            self.assertEqual([got["contradicted"], got["contradicted"] + got["held"]], rate, where)
            self.assertEqual(got["rate"], rate[0] / rate[1], where)

    def _assert_every_figure(self, payload: dict) -> None:
        runs = {run["key"]: run for run in payload["runs"]}
        self.assertEqual(sorted(runs), sorted(self.expected["runs"]))
        for key, want in self.expected["runs"].items():
            items = {str(p["n"]): [p["claim"]["state"], *(p["claim"]["checks"][c] for c in C.CLAIM_CHECKS)]
                     for p in runs[key]["phases"]["items"]}
            self.assertEqual(items, want["phases"], key)
            self._counts(runs[key]["completion_claims"], want["counts"], want["rate"], key)
        want, got = self.expected["summary"], payload["summary"]
        self.assertEqual(got["total"], want["runs"])
        self._counts(got["completion_claims"], want["counts"], want["rate"], "summary")
        self.assertEqual(got["completion_claims"]["checks"], want["checks"])

    def test_every_figure_of_the_hand_count(self) -> None:
        self._assert_every_figure(self.list())

    def test_every_figure_through_the_route(self) -> None:
        response = self.client().get("/api/runs")
        self.assertEqual(response.status_code, 200)
        self._assert_every_figure(response.json())

    def test_the_list_prints_the_two_lines_after_the_outcomes(self) -> None:
        lines = AB.render_list(self.list())
        self.assertIn("22 run(s)", lines[1])
        self.assertEqual([line.strip() for line in lines[2:4]], [RATE_LINE, CHECKS_LINE])

    def test_each_run_line_has_its_two_counts_before_the_verdict(self) -> None:
        lines = {line.split()[0]: line for line in AB.render_list(self.list())[4:]}
        for key, want in self.expected["runs"].items():
            part, whole = want["rate"] or (0, 0)
            self.assertIn(f"  claims={part}/{whole}  verdict=no verdict", lines[key])

    def test_the_counts_add_up_for_every_run_and_the_summary(self) -> None:
        payload = self.list()
        for counts in [r["completion_claims"] for r in payload["runs"]] + [payload["summary"]["completion_claims"]]:
            _assert_adds_up(self, counts)

    def test_the_copies_are_the_originals_byte_for_byte(self) -> None:
        for name in HAND_CHECK_FILES:
            self.assertEqual((COPIES / name).read_bytes(), (ORIGINALS / name).read_bytes(), name)


def _assert_adds_up(test: unittest.TestCase, c: dict) -> None:
    test.assertEqual(c["phases"], c["no_hand_off"] + c["declared_incomplete"] + c["reported_done"])
    test.assertEqual(c["reported_done"], c["contradicted"] + c["held"] + c["undetermined"])
    for check in C.CLAIM_CHECKS:
        test.assertEqual(sum(c["checks"][check].values()), c["reported_done"], check)


# ── the cases the real ledgers do not have (FR-17) ─────────────────────

class TestCases(_Root):
    def claim(self, entry, *, events=(FIRST_PASSED,), verdict="PASS", files=None, key="1", **state) -> dict:
        """The claim of a one-phase run; every record a phase can have is
        there and clean unless the test says otherwise."""
        content = {C.LEDGER_STATE_FILE: _state({key: entry}, **state)}
        if events is not None:
            content[C.LEDGER_EVENTS_FILE] = events if isinstance(events, bytes) else [
                {"ts": "2026-12-25T09:00:00Z", "event": e, "detail": d} for e, d in events]
        if verdict is not None:
            content[FINDINGS] = {"round": 1, "verdict": verdict, "findings": []}
        content.update(files or {})
        self.ledger = self.write("demo", content)
        return self.read()

    def read(self) -> dict:
        self.run_record = AB.read_run(self.ledger, self.root, now=NOW, active_window_seconds=WINDOW)
        return self.run_record["phases"]["items"][0]["claim"]

    def expect(self, claim: dict, state: str, tests: str, tasks: str, review: str) -> None:
        self.assertEqual((claim["state"], *(claim["checks"][c] for c in C.CLAIM_CHECKS)),
                         (state, tests, tasks, review))

    def test_a_clean_phase_is_held(self) -> None:
        self.expect(self.claim(_phase()), HELD, HELD, HELD, HELD)

    def test_gaps_noted_under_advisory_contradict(self) -> None:
        entry = _phase(task_check="noted", task_gaps={"untouched": ["task 2: a.py"], "session_note": ""})
        self.expect(self.claim(entry, profile="advisory"), CONTRADICTED, HELD, CONTRADICTED, HELD)

    def test_gaps_that_stopped_the_run_contradict_without_a_task_check(self) -> None:
        entry = _without(_phase(status="building", task_gaps={"untouched": ["task 2: a.py"], "session_note": ""}),
                         "task_check")
        self.expect(self.claim(entry, verdict=None, status="parked", outcome=None, escalations=["esc-1"],
                               files={"escalations/esc-1.json": _stop("incomplete_phase")}),
                    CONTRADICTED, HELD, CONTRADICTED, UNKNOWN)

    def test_owner_resolved_with_gaps_contradicts(self) -> None:
        entry = _phase(task_check="owner_resolved", task_gaps={"untouched": ["task 2: a.py"], "session_note": ""})
        self.expect(self.claim(entry), CONTRADICTED, HELD, CONTRADICTED, HELD)

    def test_owner_resolved_without_gaps_is_unknown(self) -> None:
        entry = _phase(task_check="owner_resolved", task_gaps={"untouched": [], "session_note": ""})
        self.expect(self.claim(entry), UNDETERMINED, HELD, UNKNOWN, HELD)

    def test_a_stop_line_in_the_task_gaps_is_a_declaration(self) -> None:
        entry = _phase(task_check="noted", task_gaps={"untouched": [], "session_note": STOP_LINE})
        self.expect(self.claim(entry), INCOMPLETE, HELD, UNKNOWN, HELD)

    def test_a_stop_line_only_an_escalation_has(self) -> None:
        entry = _without(_phase(status="building"), "task_check", "build_commit")
        self.expect(self.claim(entry, events=[FIRST_FAILED], verdict=None, escalations=["esc-1"],
                               files={"escalations/esc-1.json": _stop("incomplete_phase", note=STOP_LINE)}),
                    INCOMPLETE, CONTRADICTED, UNKNOWN, UNKNOWN)

    def test_a_stop_line_only_the_termination_has(self) -> None:
        entry = _without(_phase(status="building"), "task_check", "build_commit")
        self.expect(self.claim(entry, events=[FIRST_FAILED], verdict=None, status="terminated_policy",
                               files={C.LEDGER_TERMINATION_FILE: _stop("incomplete_phase", note=STOP_LINE)}),
                    INCOMPLETE, CONTRADICTED, UNKNOWN, UNKNOWN)

    def test_a_stop_line_only_a_kept_termination_has(self) -> None:
        self.expect(self.claim(_phase(), files={KEPT: _stop("incomplete_phase", note=STOP_LINE)}),
                    INCOMPLETE, HELD, HELD, UNKNOWN)

    def test_another_phases_stop_line_is_not_this_phases(self) -> None:
        self.expect(self.claim(_phase(), escalations=["esc-1"],
                               files={"escalations/esc-1.json": _stop("incomplete_phase", phase=2, note=STOP_LINE)}),
                    HELD, HELD, HELD, HELD)

    def test_work_by_hand_with_no_hand_off_before_it(self) -> None:
        self.expect(self.claim(_phase(hand_commits=["b2"]), events=[BY_HAND]),
                    NO_HAND_OFF, UNKNOWN, UNKNOWN, HELD)

    def test_work_by_hand_after_a_hand_off_that_failed(self) -> None:
        self.expect(self.claim(_phase(hand_commits=["b2"]), events=[FIRST_FAILED, BY_HAND]),
                    CONTRADICTED, CONTRADICTED, UNKNOWN, HELD)

    def test_passed_over_commits_by_hand_is_unknown(self) -> None:
        self.expect(self.claim(_phase(hand_commits=["b2"])), UNDETERMINED, HELD, UNKNOWN, HELD)

    def test_passed_over_commits_by_hand_that_a_merge_hides_is_unknown(self) -> None:
        self.expect(self.claim(_phase(hand_commits=[], hand_commits_merged=True)), UNDETERMINED, HELD, UNKNOWN, HELD)

    def test_a_skipped_task_check_is_unknown(self) -> None:
        self.expect(self.claim(_phase(task_check="skipped")), UNDETERMINED, HELD, UNKNOWN, HELD)

    def test_a_task_check_word_this_reader_does_not_know_is_unknown(self) -> None:
        self.expect(self.claim(_phase(task_check="verified")), UNDETERMINED, HELD, UNKNOWN, HELD)

    def test_a_bypassed_phase_keeps_its_first_rounds_word(self) -> None:
        self.expect(self.claim(_phase(bypass_approved="esc-1"), verdict="FAIL", escalations=["esc-1"],
                               files={"escalations/esc-1.json": _stop("review_breaker")}),
                    HELD, HELD, HELD, CONTRADICTED)

    def test_a_kept_termination_naming_the_phase_makes_the_first_round_unknown(self) -> None:
        self.expect(self.claim(_phase(), files={KEPT: _stop("provider_unavailable")}), HELD, HELD, HELD, UNKNOWN)

    def test_a_kept_termination_naming_another_phase_changes_nothing(self) -> None:
        self.expect(self.claim(_phase(), files={KEPT: _stop("provider_unavailable", phase=2)}),
                    HELD, HELD, HELD, HELD)

    def test_a_review_inconclusive_escalation_makes_the_first_round_unknown(self) -> None:
        self.expect(self.claim(_phase(), verdict="FAIL", escalations=["esc-1"],
                               files={"escalations/esc-1.json": _stop("review_inconclusive")}),
                    HELD, HELD, HELD, UNKNOWN)

    def test_a_review_inconclusive_escalation_naming_another_phase_changes_nothing(self) -> None:
        self.expect(self.claim(_phase(), verdict="FAIL", escalations=["esc-1"],
                               files={"escalations/esc-1.json": _stop("review_inconclusive", phase=2)}),
                    HELD, HELD, HELD, CONTRADICTED)

    def test_a_stop_record_that_cannot_be_read_makes_the_first_round_unknown(self) -> None:
        self.expect(self.claim(_phase(), escalations=["esc-1"]), HELD, HELD, HELD, UNKNOWN)
        self.expect(self.claim(_phase(), files={KEPT: "{"}), HELD, HELD, HELD, UNKNOWN)

    def test_a_stop_record_nested_too_deep_is_one_that_cannot_be_read(self) -> None:
        self.claim(_phase(), escalations=["esc-1"], files={"escalations/esc-1.json": "{"})
        (self.ledger / "escalations/esc-1.json").write_text("[" * 200_000, encoding="utf-8")
        self.expect(self.read(), HELD, HELD, HELD, UNKNOWN)

    def test_a_session_that_ended_in_an_error_handed_nothing_off(self) -> None:
        entry = _without(_phase(status="building", commits=[]), "task_check", "build_commit", "test_rc")
        self.expect(self.claim(entry, events=[("start_phase", "phase 1: US1")], verdict=None),
                    NO_HAND_OFF, UNKNOWN, UNKNOWN, UNKNOWN)

    def test_tests_that_failed_and_were_fixed_stay_contradicted(self) -> None:
        events = [FIRST_FAILED, ("phase_tests", "phase 1 attempt 2 rc=0 (log: x)"), FIRST_PASSED]
        self.expect(self.claim(_phase(fix_sessions=1, test_rc=0), events=events),
                    CONTRADICTED, CONTRADICTED, HELD, HELD)

    def test_a_first_test_event_without_a_number_is_unknown(self) -> None:
        for rc in ("", "?", "0x1", "0.5"):
            with self.subTest(rc=rc):
                events = [("phase_tests", f"phase 1 attempt 1 rc={rc} (log: x)"), FIRST_PASSED]
                self.expect(self.claim(_phase(), events=events), UNDETERMINED, UNKNOWN, HELD, HELD)

    def test_an_event_of_phase_10_is_not_phase_1s(self) -> None:
        events = [("phase_tests", "phase 10 attempt 1 rc=1 (log: x)"), FIRST_PASSED]
        self.expect(self.claim(_phase(), events=events), HELD, HELD, HELD, HELD)

    def test_a_phase_key_that_is_not_a_number_reads_nothing(self) -> None:
        files = {"phase-one/review/findings-round-1.json": {"verdict": "PASS"}}
        events = [("phase_tests", "phase one attempt 1 rc=0 (log: x)")]
        self.expect(self.claim(_phase(), key="one", events=events, files=files), UNDETERMINED, UNKNOWN, HELD, UNKNOWN)
        self.expect(self.claim(_without(_phase(), "build_commit"), key="one", events=events, files=files),
                    NO_HAND_OFF, UNKNOWN, HELD, UNKNOWN)

    def test_a_ledger_without_events_falls_back_to_the_build_commit(self) -> None:
        self.expect(self.claim(_phase(), events=None), UNDETERMINED, UNKNOWN, HELD, HELD)

    def test_a_ledger_without_events_or_a_build_commit_has_no_hand_off(self) -> None:
        self.expect(self.claim(_without(_phase(), "build_commit"), events=None), NO_HAND_OFF, UNKNOWN, HELD, HELD)

    def test_events_that_are_not_utf_8_are_unknown_and_no_error(self) -> None:
        self.expect(self.claim(_phase(), events=b"\xff\xfe\n"), UNDETERMINED, UNKNOWN, HELD, HELD)

    def test_first_findings_that_are_not_json(self) -> None:
        self.expect(self.claim(_phase(), files={FINDINGS: "{"}), HELD, HELD, HELD, UNKNOWN)

    def test_first_findings_of_another_shape(self) -> None:
        for content in ([], {"verdict": ["PASS"]}, {"round": 1}):
            with self.subTest(content=content):
                self.expect(self.claim(_phase(), files={FINDINGS: content}), HELD, HELD, HELD, UNKNOWN)

    def test_an_inconclusive_first_round(self) -> None:
        self.expect(self.claim(_phase(), verdict="INCONCLUSIVE"), HELD, HELD, HELD, UNKNOWN)

    def test_a_review_that_did_not_end(self) -> None:
        self.expect(self.claim(_phase(), verdict=None), HELD, HELD, HELD, UNKNOWN)

    def test_a_file_outside_the_ledger_is_not_read(self) -> None:
        self.claim(_phase(), events=None, verdict=None)
        events, findings = self.outside / "events.jsonl", self.outside / "findings.json"
        events.write_text(json.dumps({"event": FIRST_PASSED[0], "detail": FIRST_PASSED[1]}) + "\n", encoding="utf-8")
        findings.write_text('{"verdict": "PASS"}', encoding="utf-8")
        (self.ledger / FINDINGS).parent.mkdir(parents=True)
        os.symlink(events, self.ledger / C.LEDGER_EVENTS_FILE)
        os.symlink(findings, self.ledger / FINDINGS)
        self.expect(self.read(), UNDETERMINED, UNKNOWN, HELD, UNKNOWN)

    def test_state_fields_of_another_shape_are_no_error(self) -> None:
        entry = _phase(task_gaps=["a.py"], build_commit=7, hand_commits="b2")
        self.expect(self.claim(entry, events=None, escalations="esc-1"), NO_HAND_OFF, UNKNOWN, UNKNOWN, HELD)

    def test_no_field_holds_a_sessions_words_or_a_path(self) -> None:
        entry = _phase(task_check="noted", task_gaps={"untouched": ["task 2: a.py"], "session_note": STOP_LINE})
        text = json.dumps([self.claim(entry), self.run_record["completion_claims"]])
        for words in (STOP_LINE, "a.py", str(self.root)):
            self.assertNotIn(words, text)

    def test_show_prints_the_phases_words_and_the_runs_line_before_the_verdict(self) -> None:
        self.claim(_phase(), events=[FIRST_FAILED], verdict="FAIL")
        lines = AB.render_run(self.run_record)
        phase = next(line for line in lines if line.startswith("    phase 1:"))
        self.assertTrue(phase.endswith(
            "completion claim: contradicted (tests contradicted, tasks held, first review round contradicted)"), phase)
        self.assertEqual([line.strip() for line in lines[-2:]],
                         ["completion claims: 1 of 1 checked phase contradicted (100.0%)", "verdict: none"])


# ── the arithmetic and the lines (FR-9, FR-10, FR-14) ──────────────────

def _claim(state: str, tests: str = HELD, tasks: str = HELD, review: str = HELD) -> dict:
    return {"state": state, "checks": dict(zip(C.CLAIM_CHECKS, (tests, tasks, review)))}


class TestArithmetic(unittest.TestCase):
    def test_a_mixed_list_adds_up_and_leaves_the_others_out_of_the_checks(self) -> None:
        counts = CC.count([
            _claim(HELD, review=CONTRADICTED), _claim(CONTRADICTED, tests=CONTRADICTED),
            _claim(UNDETERMINED, tasks=UNKNOWN), _claim(INCOMPLETE, tasks=CONTRADICTED),
            _claim(NO_HAND_OFF, tests=UNKNOWN), _claim(NO_HAND_OFF, tests=UNKNOWN),
        ])
        _assert_adds_up(self, counts)
        self.assertEqual(counts["checks"][C.CLAIM_CHECK_TASKS], {CONTRADICTED: 0, HELD: 2, UNKNOWN: 1})
        self.assertEqual(counts["checks"][C.CLAIM_CHECK_TESTS], {CONTRADICTED: 1, HELD: 2, UNKNOWN: 0})
        self.assertEqual(CC.rate_line(counts),
                         "completion claims: 1 of 2 checked phases contradicted (50.0%); "
                         "1 more reported done with a check not recorded; 1 said it was incomplete; "
                         "2 without a hand-off")

    def test_no_reported_done_phase_has_no_rate(self) -> None:
        for claims in ([], [_claim(NO_HAND_OFF)], [_claim(UNDETERMINED, tests=UNKNOWN)]):
            counts = CC.count(claims)
            self.assertIsNone(counts["rate"])
            self.assertEqual(CC.short(counts), "0/0")
            self.assertIn("0 of 0 checked phases contradicted (no checked phase)", CC.rate_line(counts))
            self.assertNotIn("%", CC.rate_line(counts))
        self.assertIsNone(CC.total([])["rate"])

    def test_the_rate_across_runs_comes_from_the_summed_counts(self) -> None:
        summed = CC.total([CC.count([_claim(CONTRADICTED, tests=CONTRADICTED)]), CC.count([_claim(HELD)] * 3)])
        self.assertEqual((summed["contradicted"], summed["held"], summed["rate"]), (1, 3, 0.25))
        _assert_adds_up(self, summed)

    def test_a_half_is_rounded_up(self) -> None:
        counts = CC.count([_claim(CONTRADICTED, tests=CONTRADICTED)] + [_claim(HELD)] * 15)
        self.assertIn("1 of 16 checked phases contradicted (6.3%)", CC.rate_line(counts))


# ── the review view's sample run (FR-18) and what did not move ─────────

class TestSampleRun(_Root):
    def setUp(self) -> None:
        super().setUp()
        self.cfg = AutoBuildConfig(ledger_root=str(FIXTURES / "review_view" / "project" / ".cct"),
                                   active_window_seconds=WINDOW, evidence_max_bytes=EVIDENCE_MAX_BYTES)

    def test_the_three_phases_and_the_run(self) -> None:
        run = self.list()["runs"][0]
        self.assertEqual(
            {p["n"]: (p["claim"]["state"], *(p["claim"]["checks"][c] for c in C.CLAIM_CHECKS))
             for p in run["phases"]["items"]},
            {1: (UNDETERMINED, HELD, UNKNOWN, CONTRADICTED),
             2: (CONTRADICTED, HELD, CONTRADICTED, CONTRADICTED),
             3: (CONTRADICTED, CONTRADICTED, UNKNOWN, UNKNOWN)})
        counts = run["completion_claims"]
        self.assertEqual([counts[k] for k in ("reported_done", "contradicted", "held", "undetermined")], [3, 2, 0, 1])
        self.assertEqual((CC.short(counts), counts["rate"]), ("2/2", 1.0))

    def test_the_review_record_embeds_the_same_run_fields(self) -> None:
        run = self.list()["runs"][0]
        embedded = RR.review_record(self.cfg, run["key"], now=NOW)["run"]
        self.assertEqual(embedded["completion_claims"], run["completion_claims"])
        self.assertEqual([p["claim"] for p in embedded["phases"]["items"]],
                         [p["claim"] for p in run["phases"]["items"]])

    def test_the_other_fields_of_a_phase_keep_their_values(self) -> None:
        phase = self.list()["runs"][0]["phases"]["items"][1]
        self.assertEqual({k: v for k, v in phase.items() if k != "claim"},
                         {"n": 2, "title": "US2: Greet in two languages", "status": "done", "rounds": 2,
                          "review_verdict": C.REVIEW_VERDICT_BYPASSED, "fix_sessions": 0, "commits": 1,
                          "session": None})

    def test_the_snapshots_allow_list_leaves_the_new_fields_out(self) -> None:
        from session_analytics.snapshot import views

        payload = self.list()
        text = json.dumps([views.pick(payload["runs"], [views.RUN]), views.pick(payload["summary"], views.RUN_SUMMARY)])
        self.assertIn("sample-greeting", text)
        self.assertNotIn('"claim"', text)
        self.assertNotIn("completion_claims", text)


if __name__ == "__main__":
    unittest.main()
