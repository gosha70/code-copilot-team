# Tests for the review record of one auto-build run (#532, ide-review-view):
# GET /api/runs/{key}/review and GET /api/runs/{key}/evidence/{id}.
#
# The committed sample run (fixtures/review_view, feature sample-greeting)
# tells one story — phase 1 reviewed, phase 2 bypassed by a person and
# resumed, phase 3 parked on failing tests — and its record is compared
# whole with expected-review.json. The rest is written into temp roots,
# one rule at a time, and git is exercised in a repository the test makes.
#
# To regenerate expected-review.json on purpose after a change to the
# record's shape, write the record of the fixture (as test_fixture_record
# reads it) with json.dumps(record, indent=2) plus a newline.

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from session_analytics import constants as C
from session_analytics.api import auto_build as AB
from session_analytics.api import run_review as RR
from session_analytics.config import AutoBuildConfig
from session_analytics.tests.support import FIXTURES, RegistryResetTestCase

FIXTURE = FIXTURES / "review_view"
FIXTURE_KEY = "41001-532000001"
NOW = datetime(2026, 12, 23, 12, 0, 0, tzinfo=timezone.utc)
WINDOW = 900
MAX_BYTES = 262144
FID = "demo-feature"
KEY = "50001-600000001"
HEX = ["%040x" % (0xA0 + i) for i in range(8)]

_GIT = shutil.which("git") is not None


def _cfg(root: Path, max_bytes: int = MAX_BYTES) -> AutoBuildConfig:
    return AutoBuildConfig(ledger_root=str(root), active_window_seconds=WINDOW, evidence_max_bytes=max_bytes)


def _state(**over) -> dict:
    base = {
        "schema_version": 1, "feature_id": FID, "profile": "pr", "attempt_id": KEY,
        "status": "parked", "current_phase": 1, "branch": "feature/demo", "branch_base_ref": HEX[0],
        "phases": {"1": {"title": "US1", "status": "building", "phase_base_ref": HEX[0], "commits": []}},
        "caps": {}, "outcome": None, "totals": {"started_epoch": 1797757200},
        "escalations": [], "pr": {}, "updated": "2026-12-20T10:00:00Z",
    }
    base.update(over)
    return base


def _ledger(project: Path, state: dict, *, events=(), files=None) -> Path:
    """A project with one ledger and its spec directory; returns the
    ledger root (<project>/.cct)."""
    ledger = project / ".cct" / C.AUTO_BUILD_LIVE_DIR / FID
    ledger.mkdir(parents=True, exist_ok=True)
    (ledger / C.LEDGER_STATE_FILE).write_text(json.dumps(state), encoding="utf-8")
    with (ledger / C.LEDGER_EVENTS_FILE).open("w", encoding="utf-8") as fh:
        for ts, event, detail in events:
            fh.write(json.dumps({"ts": ts, "event": event, "detail": detail}) + "\n")
    spec = project / C.SPECS_DIR / FID
    spec.mkdir(parents=True, exist_ok=True)
    (spec / "plan.md").write_text("# plan\n", encoding="utf-8")
    (spec / "tasks.md").write_text("# tasks\n", encoding="utf-8")
    for rel, content in (files or {}).items():
        path = ledger / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")
    return project / ".cct"


def _gate(record: dict, gate_id: str) -> dict:
    return next(g for g in record["gates"] if g["id"] == gate_id)


class _Temp(RegistryResetTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.tmp = Path(tempfile.mkdtemp(prefix="cct-review-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.project = self.tmp / "project"

    def record(self, state: dict, *, events=(), files=None, now: datetime = NOW) -> dict:
        root = _ledger(self.project, state, events=events, files=files)
        rec = RR.review_record(_cfg(root), KEY, now=now)
        self.assertIsNotNone(rec)
        return rec


# ── the sample run ─────────────────────────────────────────────────────

class TestFixture(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = _cfg(FIXTURE / "project" / ".cct")
        self.rec = RR.review_record(self.cfg, FIXTURE_KEY, now=NOW)

    def test_fixture_record_equals_the_expected_file(self) -> None:
        expected = json.loads((FIXTURE / "expected-review.json").read_text(encoding="utf-8"))
        self.assertEqual(self.rec, expected)

    def test_the_record_does_not_depend_on_the_clock(self) -> None:
        later = RR.review_record(self.cfg, FIXTURE_KEY, now=NOW + timedelta(days=90))
        self.assertEqual(self.rec, later)

    def test_sc1_the_fixture_shows_six_states(self) -> None:
        states = {g["id"]: g["state"] for g in self.rec["gates"]}
        self.assertEqual(states["phase-1/tests"], C.GATE_PASSED)
        self.assertEqual(states["phase-1/review"], C.GATE_PASSED)
        self.assertEqual(states["phase-1/tasks"], C.GATE_INCONCLUSIVE)
        self.assertEqual(states["phase-2/tasks"], C.GATE_FAILED)
        self.assertEqual(states["phase-2/review"], C.GATE_BYPASSED)
        self.assertEqual(states["phase-3/tests"], C.GATE_PARKED)
        self.assertEqual(states["phase-3/review"], C.GATE_MISSING)
        self.assertEqual(states["run/landing-tests"], C.GATE_MISSING)
        self.assertEqual(
            set(states.values()),
            {C.GATE_PASSED, C.GATE_FAILED, C.GATE_PARKED, C.GATE_BYPASSED, C.GATE_INCONCLUSIVE, C.GATE_MISSING})

    def test_sc2_the_bypass_names_the_human_decision_and_is_never_pass(self) -> None:
        gate = _gate(self.rec, "phase-2/review")
        self.assertEqual(gate["state"], C.GATE_BYPASSED)
        self.assertNotEqual(gate["recorded"], C.REVIEW_VERDICT_PASS)
        decision = gate["decision"]
        self.assertEqual(decision["escalation"], "esc-1")
        self.assertEqual(decision["resolved_by"], "person")
        self.assertEqual(decision["resolved_at"], "2026-12-20T11:30:00Z")
        self.assertIn("human bypass", decision["resolution"])
        self.assertEqual(decision["evidence"],
                         ["ledger--escalations--esc-1.json", "ledger--escalations--decision-esc-1.json"])
        self.assertNotIn("PASS", json.dumps(gate))

    def test_sc2_the_runs_list_says_bypassed_for_that_phase(self) -> None:
        run = AB.scan_runs(FIXTURE / "project" / ".cct", now=NOW, active_window_seconds=WINDOW).runs[0]
        verdicts = {p["n"]: p["review_verdict"] for p in run["phases"]["items"]}
        self.assertEqual(verdicts, {1: "PASS", 2: C.REVIEW_VERDICT_BYPASSED, 3: None})
        self.assertEqual(self.rec["run"]["phases"]["items"][1]["review_verdict"], C.REVIEW_VERDICT_BYPASSED)

    def test_sc3_every_item_names_a_listed_id_or_says_its_file_is_missing(self) -> None:
        listed = {e["id"]: e for e in self.rec["evidence"]}
        items = [*self.rec["gates"], *self.rec["checkpoints"]]
        items += [g["decision"] for g in self.rec["gates"] if g["decision"]]
        items += [p["findings"] for p in self.rec["phases"] if p["findings"]]
        items += [self.rec["decision"], *self.rec["decision"]["escalations"]]
        for item in items:
            self.assertTrue(item["evidence"] or item["missing"], msg=item)
            for ident in item["evidence"]:
                self.assertIn(ident, listed)
                self.assertTrue(listed[ident]["exists"], msg=ident)
            for path in item["missing"]:
                self.assertFalse(Path(path).is_absolute())
                self.assertFalse((FIXTURE / "project" / path).exists(), msg=path)

    def test_checkpoints_and_the_phases_since_the_last_one(self) -> None:
        self.assertEqual([c["id"] for c in self.rec["checkpoints"]], ["start", "resume-1"])
        self.assertEqual(self.rec["last_checkpoint"], "resume-1")
        since = {p["n"]: p["since_checkpoint"] for p in self.rec["phases"]}
        self.assertEqual(since, {1: False, 2: True, 3: True})

    def test_findings_are_the_newest_round_and_an_absent_disposition_is_open(self) -> None:
        f = self.rec["phases"][1]["findings"]
        self.assertEqual((f["round"], f["reviewer_provider"]), (2, "deepseek"))
        self.assertEqual([i["id"] for i in f["items"]], ["f-8e17c0b9", "f-1c62fa05"])
        self.assertEqual(f["counts"], {C.FINDING_OPEN_DISPOSITION: 2})
        self.assertEqual(f["evidence"], ["ledger--phase-2--review--findings-round-2.json"])

    def test_the_decision_panel_of_the_park(self) -> None:
        d = self.rec["decision"]
        self.assertEqual((d["kind"], d["reason"], d["phase"]), (C.DECISION_PARKED, "test_failure", 3))
        self.assertEqual([e["id"] for e in d["escalations"]], ["esc-2"])
        self.assertTrue(d["escalations"][0]["resumable"])
        self.assertIn("scripts/auto-build-loop.sh sample-greeting --resume", d["escalations"][0]["human_actions"][1])
        self.assertIsNone(d["escalations"][0]["review_decide"])

    def test_without_git_the_branch_check_says_why(self) -> None:
        branch = self.rec["staleness"]["branch"]
        self.assertFalse(branch["checked"])
        self.assertFalse(branch["stale"])
        self.assertTrue(branch["reason"])
        self.assertTrue(all(p["changed_files"] is None and p["changed_files_reason"] for p in self.rec["phases"]))

    def test_no_payload_carries_an_absolute_path(self) -> None:
        text = json.dumps(self.rec)
        self.assertNotIn(str(FIXTURE.resolve()), text)
        self.assertNotIn(str(Path.home()), text)

    def test_the_fixture_has_no_session_result_prompt_or_config_snapshot(self) -> None:
        names = [p.name for p in (FIXTURE / "project").rglob("*") if p.is_file()]
        for name in names:
            self.assertFalse(name.startswith(("build-result", "fix-result")), msg=name)
            self.assertNotIn("prompt", name)
            self.assertNotEqual(name, "config.snapshot.json")

    def test_sc6_the_fixture_has_no_notice(self) -> None:
        self.assertEqual(self.rec["notices"], [])

    def test_an_archived_run_gives_one_notice_and_keeps_its_record(self) -> None:
        with tempfile.TemporaryDirectory(prefix="cct-review-") as tmp:
            project = Path(tmp) / "project"
            shutil.copytree(FIXTURE / "project", project)
            cct = project / ".cct"
            (cct / C.AUTO_BUILD_LIVE_DIR).rename(cct / C.AUTO_BUILD_ARCHIVE_DIR)
            rec = RR.review_record(_cfg(cct), FIXTURE_KEY, now=NOW)
        self.assertEqual(len(rec["notices"]), 1)
        for text in ("archived", ".cct/auto-build-archive/", "/review-decide", "sign-off line", "--resume",
                     "the project's current run, not on this one"):
            self.assertIn(text, rec["notices"][0])
        self.assertEqual(rec["decision"]["escalations"][0]["human_actions"],
                         self.rec["decision"]["escalations"][0]["human_actions"])

    def test_an_unknown_key_has_no_record(self) -> None:
        self.assertIsNone(RR.review_record(self.cfg, "no-such-run", now=NOW))
        self.assertIsNone(RR.evidence_text(self.cfg, "no-such-run", "ledger--state.json", now=NOW))


# ── FR-3: the state table ──────────────────────────────────────────────

class TestStateTable(_Temp):
    def _phase(self, **entry) -> dict:
        return {"1": {"title": "US1", "status": "building", "phase_base_ref": HEX[0], "commits": [], **entry}}

    def test_tests_gate(self) -> None:
        for entry, want in (({"test_rc": 0}, C.GATE_PASSED), ({"test_rc": 2}, C.GATE_FAILED), ({}, C.GATE_MISSING)):
            with self.subTest(entry=entry):
                shutil.rmtree(self.project, ignore_errors=True)
                rec = self.record(_state(status="building", phases=self._phase(**entry)))
                gate = _gate(rec, "phase-1/tests")
                self.assertEqual(gate["state"], want)
                if want == C.GATE_MISSING:
                    self.assertIsNone(gate["recorded"])
                    self.assertIn("no test_rc", gate["detail"])
                else:
                    self.assertEqual(gate["recorded"], f"test_rc={entry['test_rc']}")

    def test_a_phase_test_failure_parks_the_tests_gate_and_a_landing_one_does_not(self) -> None:
        rec = self.record(
            _state(phases=self._phase(test_rc=1), escalations=["esc-1"]),
            files={"escalations/esc-1.json": {"id": "esc-1", "reason": "test_failure", "phase": 1,
                                              "detail": "tests still failing", "created": "2026-12-20T10:00:00Z",
                                              "resolved": False}})
        gate = _gate(rec, "phase-1/tests")
        self.assertEqual((gate["state"], gate["recorded"], gate["escalation"]), (C.GATE_PARKED, "test_rc=1", "esc-1"))
        self.assertEqual(_gate(rec, "run/landing-tests")["state"], C.GATE_MISSING)

        shutil.rmtree(self.project)
        rec = self.record(
            _state(phases=self._phase(test_rc=0), escalations=["esc-1"]),
            events=[("2026-12-20T10:00:00Z", C.LEDGER_EVENT_LANDING_TESTS, "final head rc=1 (log: x)")],
            files={"escalations/esc-1.json": {"id": "esc-1", "reason": "test_failure", "phase": 1,
                                              "history": {"landing_rc": 1}, "resolved": False}})
        self.assertEqual(_gate(rec, "phase-1/tests")["state"], C.GATE_PASSED)
        landing = _gate(rec, "run/landing-tests")
        self.assertEqual((landing["state"], landing["recorded"]), (C.GATE_PARKED, "rc=1"))

    def test_tasks_gate(self) -> None:
        cases = (("passed", C.GATE_PASSED), ("noted", C.GATE_FAILED), ("skipped", C.GATE_INCONCLUSIVE), (None, C.GATE_MISSING))
        for word, want in cases:
            with self.subTest(word=word):
                shutil.rmtree(self.project, ignore_errors=True)
                entry = {"task_check": word} if word else {}
                gate = _gate(self.record(_state(status="building", phases=self._phase(**entry))), "phase-1/tasks")
                self.assertEqual((gate["state"], gate["recorded"]), (want, word))

    def test_an_advisory_task_gap_says_it_did_not_stop_the_run(self) -> None:
        rec = self.record(_state(status="building", profile=C.PROFILE_ADVISORY, phases=self._phase(task_check="noted")),
                          events=[("2026-12-20T10:00:00Z", "task_check_noted", "phase 1 does not build its whole task group")])
        gate = _gate(rec, "phase-1/tasks")
        self.assertEqual(gate["at"], "2026-12-20T10:00:00Z")
        self.assertIn("does not stop the run", gate["detail"])

    def test_an_open_incomplete_phase_parks_the_tasks_gate(self) -> None:
        rec = self.record(_state(phases=self._phase(), escalations=["esc-1"]),
                          files={"escalations/esc-1.json": {"id": "esc-1", "reason": "incomplete_phase",
                                                            "phase": 1, "resolved": False}})
        self.assertEqual(_gate(rec, "phase-1/tasks")["state"], C.GATE_PARKED)
        self.assertEqual(_gate(rec, "phase-1/tests")["state"], C.GATE_MISSING)

    def test_owner_resolved_tasks_read_as_bypassed_with_the_decision(self) -> None:
        rec = self.record(
            _state(status="building", phases=self._phase(task_check="owner_resolved"), escalations=["esc-1"]),
            files={"escalations/esc-1.json": {"id": "esc-1", "reason": "incomplete_phase", "phase": 1,
                                              "resolved": True, "resolved_by": "driver",
                                              "resolved_at": "2026-12-20T11:00:00Z",
                                              "resolution": "incomplete_phase resolved by the owner (phase 1)"}})
        gate = _gate(rec, "phase-1/tasks")
        self.assertEqual(gate["state"], C.GATE_BYPASSED)
        self.assertEqual(gate["decision"]["escalation"], "esc-1")
        self.assertEqual(gate["decision"]["resolved_at"], "2026-12-20T11:00:00Z")
        self.assertEqual(gate["decision"]["evidence"], ["ledger--escalations--esc-1.json"])

    def test_owner_resolved_tasks_without_a_resolution_time_keep_the_event_time(self) -> None:
        rec = self.record(
            _state(status="building", phases=self._phase(task_check="owner_resolved"), escalations=["esc-1"]),
            events=[("2026-12-20T10:30:00Z", sorted(C.LEDGER_EVENT_TASK_CHECKS)[0], "phase 1 owner_resolved")],
            files={"escalations/esc-1.json": {"id": "esc-1", "reason": "incomplete_phase", "phase": 1,
                                              "resolved": True}})
        self.assertEqual(_gate(rec, "phase-1/tasks")["at"], "2026-12-20T10:30:00Z")

    def test_a_bypass_naming_an_absent_escalation_says_so(self) -> None:
        rec = self.record(_state(status="building", phases=self._phase(**{C.STATE_BYPASS_APPROVED_KEY: "esc-9"})))
        gate = _gate(rec, "phase-1/review")
        self.assertEqual(gate["state"], C.GATE_BYPASSED)
        self.assertIn("'esc-9' it names is not in the ledger", gate["detail"])
        self.assertIn(f".cct/auto-build/{FID}/escalations/esc-9.json", gate["decision"]["missing"])

    def test_a_ledger_name_that_walks_out_of_its_directory_is_not_a_missing_path(self) -> None:
        rec = self.record(_state(status="building", phases=self._phase(**{C.STATE_BYPASS_APPROVED_KEY: "../../x"})))
        decision = _gate(rec, "phase-1/review")["decision"]
        self.assertEqual((decision["evidence"], decision["missing"]), ([], []))

    def test_review_gate(self) -> None:
        summary = "phase-1/" + C.LEDGER_REVIEW_SUMMARY
        cases = (
            ({summary: {"verdict": "PASS", "rounds_completed": 1}}, C.GATE_PASSED, "PASS"),
            ({summary: {"verdict": "FAIL", "rounds_completed": 3}}, C.GATE_FAILED, "FAIL"),
            ({summary: "{not json"}, C.GATE_INCONCLUSIVE, None),
            ({summary: {"rounds_completed": 1}}, C.GATE_INCONCLUSIVE, None),
            ({}, C.GATE_MISSING, None),
        )
        for files, want, recorded in cases:
            with self.subTest(want=want, files=files):
                shutil.rmtree(self.project, ignore_errors=True)
                rec = self.record(_state(status="building", phases=self._phase()), files=files)
                gate = _gate(rec, "phase-1/review")
                self.assertEqual((gate["state"], gate["recorded"]), (want, recorded))
                if want == C.GATE_MISSING:
                    self.assertEqual(gate["evidence"], [])
                    self.assertEqual(gate["missing"], [f".cct/auto-build/{FID}/phase-1/review/loop-summary.json"])

    def test_an_open_review_breaker_parks_the_review_and_offers_the_three_choices(self) -> None:
        rec = self.record(_state(phases=self._phase(test_rc=0), escalations=["esc-1"]),
                          files={"escalations/esc-1.json": {"id": "esc-1", "reason": "review_breaker", "phase": 1,
                                                            "resolved": False, "resumable": True,
                                                            "human_actions": ["run /review-decide"]}})
        self.assertEqual(_gate(rec, "phase-1/review")["state"], C.GATE_PARKED)
        esc = rec["decision"]["escalations"][0]
        self.assertEqual(esc["review_decide"], {"command": "/review-decide", "choices": ["approve", "reject", "retry"]})
        self.assertEqual(esc["human_actions"], ["run /review-decide"])

    def test_another_open_escalation_is_the_runs_stop_not_a_gate(self) -> None:
        rec = self.record(_state(phases=self._phase(test_rc=0), escalations=["esc-1"]),
                          files={"escalations/esc-1.json": {"id": "esc-1", "reason": "origin_gate", "phase": 1,
                                                            "detail": "origin drift", "resolved": False}})
        self.assertNotIn(C.GATE_PARKED, {g["state"] for g in rec["gates"]})
        self.assertEqual(rec["decision"]["reason"], "origin_gate")
        self.assertEqual([e["reason"] for e in rec["decision"]["escalations"]], ["origin_gate"])

    def test_verifier_gates(self) -> None:
        state = _state(status="building", phases=self._phase(),
                       preflight={"contract": {"verifiers": {"set": [{"fr": "FR-1"}, {"fr": "FR-2"}, {"fr": "FR-3"}]}}})
        rec = self.record(state, files={C.LEDGER_VERIFICATION_FILE: {"frs": {"FR-1": {"green": True},
                                                                              "FR-2": {"green": False}}}})
        self.assertEqual([(g["id"], g["state"]) for g in rec["gates"] if g["kind"] == C.GATE_KIND_VERIFIER], [
            ("run/verifier/FR-1", C.GATE_PASSED), ("run/verifier/FR-2", C.GATE_FAILED),
            ("run/verifier/FR-3", C.GATE_MISSING)])

    def test_landing_gate(self) -> None:
        cases = (("final head rc=0 (log: x)", C.GATE_PASSED, "rc=0"),
                 ("final head rc=2 (log: x)", C.GATE_FAILED, "rc=2"),
                 ("final head (log: x)", C.GATE_INCONCLUSIVE, None))
        for detail, want, recorded in cases:
            with self.subTest(detail=detail):
                shutil.rmtree(self.project, ignore_errors=True)
                rec = self.record(_state(status="building", phases=self._phase()),
                                  events=[("2026-12-20T10:00:00Z", C.LEDGER_EVENT_LANDING_TESTS, "final head rc=1"),
                                          ("2026-12-20T10:05:00Z", C.LEDGER_EVENT_LANDING_TESTS, detail)])
                gate = _gate(rec, "run/landing-tests")
                self.assertEqual((gate["state"], gate["recorded"], gate["at"]), (want, recorded, "2026-12-20T10:05:00Z"))


# ── FR-4: a bypass is a human decision ─────────────────────────────────

class TestBypass(_Temp):
    def _check(self, entry: dict, summary: dict) -> dict:
        state = _state(status="building", escalations=["esc-1"], phases={"1": {
            "title": "US1", "status": "done", "phase_base_ref": HEX[0], "commits": [], **entry}})
        rec = self.record(state, files={
            "phase-1/" + C.LEDGER_REVIEW_SUMMARY: summary,
            "escalations/esc-1.json": {"id": "esc-1", "reason": "review_breaker", "phase": 1, "resolved": True,
                                       "resolved_by": "person", "resolved_at": "2026-12-20T11:00:00Z",
                                       "resolution": "review breaker approved for phase 1 (human bypass)"}})
        gate = _gate(rec, "phase-1/review")
        self.assertEqual(gate["state"], C.GATE_BYPASSED)
        self.assertNotEqual(gate["recorded"], C.REVIEW_VERDICT_PASS)
        self.assertEqual(gate["decision"]["escalation"], "esc-1")
        self.assertEqual(gate["decision"]["resolved_by"], "person")
        self.assertEqual(rec["run"]["phases"]["items"][0]["review_verdict"], C.REVIEW_VERDICT_BYPASSED)
        return gate

    def test_from_the_state(self) -> None:
        self._check({"bypass_approved": "esc-1"}, {"verdict": "FAIL", "bypass": False})

    def test_from_the_summary(self) -> None:
        self._check({}, {"verdict": "FAIL", "bypass": True})

    def test_a_summary_that_says_pass_over_a_bypass_is_still_not_passed(self) -> None:
        gate = self._check({"bypass_approved": "esc-1"}, {"verdict": "PASS", "bypass": True})
        self.assertNotIn("PASS", json.dumps(gate))
        # The kept decision file is not there: the gate says so.
        self.assertEqual(gate["decision"]["missing"], [f".cct/auto-build/{FID}/escalations/decision-esc-1.json"])

    def test_a_reviewed_phase_keeps_its_verdict_in_the_runs_list(self) -> None:
        root = _ledger(self.project, _state(phases={"1": {"title": "US1", "status": "done"}}),
                       files={"phase-1/" + C.LEDGER_REVIEW_SUMMARY: {"verdict": "PASS", "bypass": False}})
        run = AB.scan_runs(root, now=NOW, active_window_seconds=WINDOW).runs[0]
        self.assertEqual(run["phases"]["items"][0]["review_verdict"], "PASS")


# ── FR-6: checkpoints ──────────────────────────────────────────────────

class TestCheckpoints(_Temp):
    def _phases(self, *finished_epochs) -> dict:
        out = {}
        for i, epoch in enumerate(finished_epochs, start=1):
            entry = {"title": f"US{i}", "status": "done", "phase_base_ref": HEX[0], "commits": []}
            if epoch is not None:
                entry["finished"] = {"epoch": epoch}
            out[str(i)] = entry
        return out

    def test_start_only(self) -> None:
        rec = self.record(_state(status="done", phases=self._phases(1797760000)))
        self.assertEqual([c["id"] for c in rec["checkpoints"]], [C.CHECKPOINT_START])
        self.assertEqual(rec["checkpoints"][0]["at"], "2026-12-20T09:00:00Z")
        self.assertEqual(rec["last_checkpoint"], C.CHECKPOINT_START)
        self.assertTrue(rec["phases"][0]["since_checkpoint"])

    def test_two_resumes_and_the_phases_after_the_last(self) -> None:
        # Phase 1 finished 09:30, phase 2 at 11:00; resumes at 10:00 and 10:30.
        rec = self.record(
            _state(status="done", phases=self._phases(1797759000, 1797764400)),
            events=[("2026-12-20T10:00:00Z", C.LEDGER_EVENT_RESUMED, "after milestone sign-off"),
                    ("2026-12-20T10:30:00Z", C.LEDGER_EVENT_RESUMED, "review breaker retry approved (phase 2)")])
        self.assertEqual([c["id"] for c in rec["checkpoints"]], ["start", "resume-1", "resume-2"])
        self.assertEqual(rec["checkpoints"][2]["text"], "review breaker retry approved (phase 2)")
        self.assertEqual(rec["last_checkpoint"], "resume-2")
        self.assertEqual([p["since_checkpoint"] for p in rec["phases"]], [False, True])

    def test_a_done_phase_without_a_finish_is_listed_as_not_recorded(self) -> None:
        rec = self.record(_state(status="done", phases=self._phases(None)),
                          events=[("2026-12-20T10:00:00Z", C.LEDGER_EVENT_RESUMED, "x")])
        phase = rec["phases"][0]
        self.assertTrue(phase["since_checkpoint"])
        self.assertFalse(phase["finish_recorded"])
        self.assertIsNone(phase["finished_at"])


# ── FR-5 rule 1 and FR-9 ───────────────────────────────────────────────

class TestStatusAndDecision(_Temp):
    def test_a_run_that_has_not_written_within_the_window_is_stale(self) -> None:
        now = datetime(2026, 12, 20, 10, 30, tzinfo=timezone.utc)
        rec = self.record(_state(status="building"), now=now)
        status = rec["staleness"]["status"]
        self.assertEqual((status["stale"], status["seconds_since_write"]), (True, 1800))
        self.assertFalse(rec["staleness"]["branch"]["checked"])
        self.assertIsNone(rec["decision"])

        shutil.rmtree(self.project)
        rec = self.record(_state(status="building"), now=datetime(2026, 12, 20, 10, 5, tzinfo=timezone.utc))
        self.assertFalse(rec["staleness"]["status"]["stale"])

    def test_a_milestone_pause_shows_the_signoff_line_and_file(self) -> None:
        rec = self.record(_state(status=C.STATUS_MILESTONE_PAUSED, milestones={"last_paused_after_phase": 1}),
                          events=[("2026-12-20T10:00:00Z", C.LEDGER_EVENT_MILESTONE, "paused after phase 1")])
        d = rec["decision"]
        self.assertEqual((d["kind"], d["phase"], d["at"]), (C.DECISION_MILESTONE, 1, "2026-12-20T10:00:00Z"))
        self.assertEqual(d["signoff"]["line"], C.MILESTONE_SIGNOFF_LINE)
        self.assertEqual(d["signoff"]["file"], f"specs/{FID}/automation-summary.md")
        self.assertEqual(d["signoff"]["missing"], [f"specs/{FID}/automation-summary.md"])
        self.assertEqual(d["resume_command"], f"scripts/auto-build-loop.sh {FID} --resume")

    def test_a_termination_links_the_run_report_and_says_if_it_resumes(self) -> None:
        rec = self.record(_state(status=C.STATUS_TERMINATED, outcome=C.STATUS_TERMINATED),
                          files={C.LEDGER_TERMINATION_FILE: {"reason": "provider_unavailable", "detail": "codex failed",
                                                             "phase": 1, "created": "2026-12-20T10:00:00Z",
                                                             "resumable": False},
                                 C.LEDGER_RUN_REPORT_FILE: "# report\n"})
        d = rec["decision"]
        self.assertEqual((d["kind"], d["reason"], d["resumable"]), (C.DECISION_TERMINATED, "provider_unavailable", False))
        self.assertEqual(d["evidence"], ["ledger--run-report.md", "ledger--termination.json"])


# ── FR-5 rule 2 and FR-7: git ──────────────────────────────────────────

@unittest.skipUnless(_GIT, "git not installed")
class TestGit(_Temp):
    def git(self, *args: str) -> str:
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})
        return subprocess.run(
            ["git", "-C", str(self.project), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
             "-c", "commit.gpgsign=false", "-c", f"core.hooksPath={os.devnull}", *args],
            check=True, capture_output=True, text=True, env=env).stdout.strip()

    def commit(self, subject: str, **files: str) -> str:
        for rel, text in files.items():
            path = self.project / rel.replace("__", "/")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", subject)
        return self.git("rev-parse", "HEAD")

    def setUp(self) -> None:
        super().setUp()
        self.project.mkdir(parents=True)
        self.git("init", "-q", "-b", "feature/demo")
        (self.project / ".gitignore").write_text(".cct/\n", encoding="utf-8")
        self.base = self.commit("init", src__a="1\n")
        self.built = self.commit(f"feat({FID}): phase 1 — US1 [auto-build]",
                                 src__a="2\n", src__b="new\n", **{f"specs__{FID}__tasks.md": "# tasks, edited\n"})

    def state(self, reviewed: str, **entry) -> dict:
        return _state(status="done", outcome="landed", escalations=["esc-1"], phases={"1": {
            "title": "US1", "status": "done", "phase_base_ref": self.base, "commits": [self.built],
            "last_reviewed_ref": reviewed, "test_rc": 0, "bypass_approved": "esc-1", **entry}})

    def files(self) -> dict:
        return {"phase-1/" + C.LEDGER_REVIEW_SUMMARY: {"verdict": "FAIL", "bypass": True},
                "escalations/esc-1.json": {"id": "esc-1", "reason": "review_breaker", "phase": 1, "resolved": True}}

    def test_changed_files_are_named_with_the_spec_files_marked(self) -> None:
        rec = self.record(self.state(self.built), files=self.files())
        phase = rec["phases"][0]
        self.assertEqual((phase["base"], phase["head"]), (self.base, self.built))
        self.assertIsNone(phase["changed_files_reason"])
        self.assertEqual(phase["changed_files"], [
            {"status": "A", "path": f"specs/{FID}/tasks.md", "spec": True},
            {"status": "M", "path": "src/a", "spec": False},
            {"status": "A", "path": "src/b", "spec": False},
        ])

    def test_an_untagged_commit_after_the_last_review_makes_the_evidence_stale(self) -> None:
        late = self.commit("fix by hand", src__a="3\n")
        rec = self.record(self.state(self.built), files=self.files())
        branch = rec["staleness"]["branch"]
        self.assertTrue(branch["checked"])
        self.assertTrue(branch["stale"])
        self.assertEqual(branch["reference"], self.built)
        self.assertEqual(branch["commits_after"], [{"sha": late, "subject": "fix by hand"}])
        tests, review = _gate(rec, "phase-1/tests"), _gate(rec, "phase-1/review")
        self.assertEqual((tests["state"], tests["prior_state"], tests["recorded"]), (C.GATE_STALE, C.GATE_PASSED, "test_rc=0"))
        self.assertEqual((review["state"], review["prior_state"]), (C.GATE_STALE, C.GATE_BYPASSED))
        self.assertEqual(review["decision"]["escalation"], "esc-1")
        # A gate with no record stays missing: nothing to go stale.
        self.assertEqual(_gate(rec, "run/landing-tests")["state"], C.GATE_MISSING)
        self.assertNotIn(C.GATE_PASSED, {g["state"] for g in rec["gates"]})

    def test_only_driver_commits_after_it_is_not_stale(self) -> None:
        self.commit(f"docs({FID}): phase 1 review record [auto-build]")
        rec = self.record(self.state(self.built), files=self.files())
        branch = rec["staleness"]["branch"]
        self.assertEqual((branch["checked"], branch["stale"], branch["commits_after"]), (True, False, []))
        self.assertEqual(_gate(rec, "phase-1/tests")["state"], C.GATE_PASSED)

    def test_a_commit_not_in_this_checkout_is_a_reason(self) -> None:
        rec = self.record(self.state(HEX[5]), files=self.files())
        self.assertEqual(rec["staleness"]["branch"]["reason"], f"commit {HEX[5]} is not in this checkout")
        self.assertFalse(rec["staleness"]["branch"]["checked"])
        self.assertEqual(rec["phases"][0]["changed_files_reason"], f"commit {HEX[5]} is not in this checkout")

    def test_a_ref_that_is_not_hex_is_never_passed_to_git(self) -> None:
        bad = "HEAD~1"
        real_run = subprocess.run
        calls: list[list[str]] = []

        def spy(args, *a, **kw):
            calls.append(list(args))
            return real_run(args, *a, **kw)

        with mock.patch.object(RR.subprocess, "run", side_effect=spy):
            rec = self.record(self.state(bad), files=self.files())
        self.assertTrue(calls)
        self.assertFalse(any(bad in arg for call in calls for arg in call))
        self.assertIn("not a commit id; git was not asked", rec["staleness"]["branch"]["reason"])
        self.assertIn("not a commit id; git was not asked", rec["phases"][0]["changed_files_reason"])
        self.assertTrue(all(call[:5] == ["git", "-c", "log.showSignature=false", "-C", os.path.realpath(self.project)]
                            for call in calls))

    def test_a_branch_name_git_refuses_is_not_used(self) -> None:
        state = self.state(self.built)
        state["branch"] = "bad..name"
        rec = self.record(state, files=self.files())
        self.assertIn("not a valid branch name", rec["staleness"]["branch"]["reason"])

    def test_sc7_git_does_not_run_the_repositorys_signature_program(self) -> None:
        ran = self.tmp / "signature-program-ran"
        program = self.tmp / "stand-in-gpg"
        program.write_text(f"#!/bin/sh\necho ran >> '{ran}'\nexit 1\n", encoding="utf-8")
        program.chmod(0o755)
        self.git("config", "log.showSignature", "true")
        self.git("config", "gpg.program", str(program))
        tree = self.git("rev-parse", f"{self.built}^{{tree}}")
        body = (f"tree {tree}\nparent {self.built}\n"
                "author t <t@example.invalid> 1797757200 +0000\n"
                "committer t <t@example.invalid> 1797757200 +0000\n"
                "gpgsig -----BEGIN PGP SIGNATURE-----\n \n iQEzBAABCAAdFiEE\n -----END PGP SIGNATURE-----\n"
                "\nsigned by hand\n")
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        signed = subprocess.run(["git", "-C", str(self.project), "hash-object", "-t", "commit", "-w", "--stdin"],
                                input=body, check=True, capture_output=True, text=True, env=env).stdout.strip()
        self.git("update-ref", "refs/heads/feature/demo", signed)
        rec = self.record(self.state(self.built), files=self.files())
        self.assertEqual(rec["staleness"]["branch"]["commits_after"], [{"sha": signed, "subject": "signed by hand"}])
        self.assertFalse(ran.exists())

    def test_a_project_below_another_repository_is_not_that_repository(self) -> None:
        inner = self.project / "sub"
        inner.mkdir()
        root = _ledger(inner, self.state(self.built), files=self.files())
        rec = RR.review_record(_cfg(root), KEY, now=NOW)
        self.assertEqual(rec["staleness"]["branch"]["reason"], "the project directory is not a git work tree")


# ── FR-10: evidence ────────────────────────────────────────────────────

class TestEvidence(_Temp):
    def setUp(self) -> None:
        super().setUp()
        self.root = _ledger(self.project, _state(phases={"1": {"title": "US1", "status": "building"}}),
                            files={"phase-1/test-1.log": "x" * 40,
                                   "escalations/esc 3.json": "{}",
                                   "run-report.md": f"see {self.project}/.cct/auto-build/{FID}/state.json\n"})

    def test_a_listed_id_returns_its_text(self) -> None:
        body = RR.evidence_text(_cfg(self.root), KEY, "ledger--phase-1--test-1.log", now=NOW)
        self.assertEqual(body["path"], f".cct/auto-build/{FID}/phase-1/test-1.log")
        self.assertEqual(body["label"], "Phase 1: test-1.log")
        self.assertEqual((body["text"], body["bytes"], body["truncated"]), ("x" * 40, 40, False))
        spec = RR.evidence_text(_cfg(self.root), KEY, "spec--plan.md", now=NOW)
        self.assertEqual((spec["path"], spec["text"]), (f"specs/{FID}/plan.md", "# plan\n"))

    def test_a_long_file_is_cut_at_the_configured_size_and_marked(self) -> None:
        body = RR.evidence_text(_cfg(self.root, max_bytes=16), KEY, "ledger--phase-1--test-1.log", now=NOW)
        self.assertEqual((body["text"], body["bytes"], body["truncated"]), ("x" * 16, 40, True))

    def test_a_file_exactly_at_the_size_is_not_marked(self) -> None:
        body = RR.evidence_text(_cfg(self.root, max_bytes=40), KEY, "ledger--phase-1--test-1.log", now=NOW)
        self.assertEqual((body["text"], body["truncated"]), ("x" * 40, False))

    def test_sc4_an_unknown_id_a_dotdot_and_a_listed_but_absent_file_return_nothing(self) -> None:
        cfg = _cfg(self.root)
        for ident in ("ledger--nope.json", "ledger--..--..--etc--passwd", "../state.json", "..",
                      "ledger--triage-report.md", "ledger--escalations--esc 3.json"):
            with self.subTest(ident=ident):
                self.assertIsNone(RR.evidence_text(cfg, KEY, ident, now=NOW))

    def test_sc4_a_symlink_leaving_the_ledger_returns_nothing(self) -> None:
        outside = self.tmp / "outside.log"
        outside.write_text("secret\n", encoding="utf-8")
        link = self.root / C.AUTO_BUILD_LIVE_DIR / FID / "phase-1" / "test-9.log"
        link.symlink_to(outside)
        cfg = _cfg(self.root)
        entry = next(e for e in RR.evidence_entries(self.project, link.parent.parent, self.project / "specs" / FID)
                     if e["id"] == "ledger--phase-1--test-9.log")
        self.assertFalse(entry["exists"])
        self.assertIsNone(RR.evidence_text(cfg, KEY, "ledger--phase-1--test-9.log", now=NOW))

    def test_a_name_outside_the_allowed_characters_is_not_listed(self) -> None:
        rec = RR.review_record(_cfg(self.root), KEY, now=NOW)
        self.assertNotIn("ledger--escalations--esc 3.json", {e["id"] for e in rec["evidence"]})

    def test_the_list_is_closed(self) -> None:
        ledger = self.root / C.AUTO_BUILD_LIVE_DIR / FID
        (ledger / "phase-1" / "build-result-1.json").write_text("{}", encoding="utf-8")
        (ledger / "phase-1" / "build-prompt.md").write_text("p", encoding="utf-8")
        (ledger / "config.snapshot.json").write_text("{}", encoding="utf-8")
        ids = {e["id"] for e in RR.review_record(_cfg(self.root), KEY, now=NOW)["evidence"]}
        for name in ("ledger--phase-1--build-result-1.json", "ledger--phase-1--build-prompt.md",
                     "ledger--config.snapshot.json"):
            self.assertNotIn(name, ids)

    def test_no_payload_carries_the_project_path(self) -> None:
        cfg = _cfg(self.root)
        rec = RR.review_record(cfg, KEY, now=NOW)
        body = RR.evidence_text(cfg, KEY, "ledger--run-report.md", now=NOW)
        self.assertEqual(body["text"], f"see .cct/auto-build/{FID}/state.json\n")
        for payload in (rec, body):
            text = json.dumps(payload)
            self.assertNotIn(str(self.tmp), text)
            self.assertNotIn(os.path.realpath(self.tmp), text)


# ── the follow-ups of #627's review: what the opener refuses ─────────────

MARKER = "OUTSIDE-MARKER-7f3a"


class TestOpener(_Temp):
    """SC-4 to SC-6 and SC-8. Every hostile file is made in this test's
    temporary directory; the outside files carry MARKER, which must not
    come back."""

    def setUp(self) -> None:
        super().setUp()
        self.root = _ledger(self.project, _state(phases={"1": {"title": "US1", "status": "building"}}),
                            files={"phase-1/test-1.log": "plain\n", "phase-1/build-result.json": MARKER})
        self.ledger = self.root / C.AUTO_BUILD_LIVE_DIR / FID
        self.outside = self.tmp / "outside"
        self.outside.mkdir()

    def assert_refused(self, ident: str) -> None:
        cfg = _cfg(self.root)
        rec = RR.review_record(cfg, KEY, now=NOW)
        entry = next(e for e in rec["evidence"] if e["id"] == ident)
        self.assertFalse(entry["exists"])
        self.assertIsNone(RR.evidence_text(cfg, KEY, ident, now=NOW))
        self.assertNotIn(MARKER, json.dumps(rec))

    def test_sc4_a_listed_name_that_links_to_an_unlisted_ledger_file(self) -> None:
        (self.ledger / "phase-1" / "test-2.log").symlink_to(self.ledger / "phase-1" / "build-result.json")
        self.assert_refused("ledger--phase-1--test-2.log")

    def test_sc4_a_hard_link_to_a_file_outside_the_project(self) -> None:
        secret = self.outside / "secret.log"
        secret.write_text(MARKER, encoding="utf-8")
        os.link(secret, self.ledger / "phase-1" / "test-3.log")
        self.assert_refused("ledger--phase-1--test-3.log")

    def test_sc4_a_regular_file_under_a_symlinked_phase_directory(self) -> None:
        (self.outside / "test-1.log").write_text(MARKER, encoding="utf-8")
        (self.ledger / "phase-2").symlink_to(self.outside, target_is_directory=True)
        self.assert_refused("ledger--phase-2--test-1.log")

    def test_a_fifo_is_not_served_and_does_not_block(self) -> None:
        os.mkfifo(self.ledger / "phase-1" / "test-4.log")
        self.assert_refused("ledger--phase-1--test-4.log")

    def test_a_plain_listed_file_is_still_served(self) -> None:
        body = RR.evidence_text(_cfg(self.root), KEY, "ledger--phase-1--test-1.log", now=NOW)
        self.assertEqual(body["text"], "plain\n")

    def test_sc5_a_phase_key_and_an_escalation_that_leave_the_ledger(self) -> None:
        review = self.outside / C.LEDGER_REVIEW_DIR
        review.mkdir()
        (review / "findings-round-1.json").write_text(json.dumps({
            "verdict": MARKER, "reviewer_provider": MARKER,
            "fallback": {"from": MARKER, "error": MARKER},
            "findings": [{"id": MARKER, "description": MARKER}]}), encoding="utf-8")
        (self.outside / C.LEDGER_REVIEW_SUMMARY).write_text(
            json.dumps({"verdict": MARKER, "rounds_completed": 1}), encoding="utf-8")
        (self.outside / "build-result-1.json").write_text(
            json.dumps({"type": "result", "session_id": MARKER}), encoding="utf-8")
        (self.outside / "escalation.json").write_text(
            json.dumps({"id": "esc-9", "reason": MARKER, "detail": MARKER, "phase": 1}), encoding="utf-8")
        crafted = "1/" + os.path.relpath(self.outside, self.ledger / "phase-1")
        self.assertTrue((self.ledger / f"phase-{crafted}" / C.LEDGER_REVIEW_DIR / "findings-round-1.json").is_file())
        state = _state(escalations=["esc-9"], phases={
            "1": {"title": "US1", "status": "building"},
            crafted: {"title": "US2", "status": "done"},
        })
        root = _ledger(self.project, state, files={})
        (self.ledger / C.LEDGER_ESCALATIONS_DIR).mkdir()
        (self.ledger / C.LEDGER_ESCALATIONS_DIR / "esc-9.json").symlink_to(self.outside / "escalation.json")

        rec = RR.review_record(_cfg(root), KEY, now=NOW)
        self.assertNotIn(MARKER, json.dumps(rec))
        runs = AB.scan_runs(root, now=NOW, active_window_seconds=WINDOW).runs
        self.assertNotIn(MARKER, json.dumps(runs))
        self.assertEqual([p["n"] for p in rec["phases"]], [1])
        self.assertEqual({g["phase"] for g in rec["gates"] if g["phase"] is not None}, {1})
        rows = rec["run"]["phases"]["items"]
        self.assertEqual([(p["n"], p["rounds"], p["review_verdict"], p["session"]) for p in rows],
                         [(1, None, None, None), (None, None, None, None)])
        self.assertEqual(len(rec["notices"]), 1)
        self.assertIn("1 phase key(s)", rec["notices"][0])
        self.assertNotIn(crafted, rec["notices"][0])
        esc = rec["decision"]["escalations"]
        self.assertEqual([(e["id"], e["detail"]) for e in esc], [("esc-9", "the escalation file is unreadable")])

    def test_sc6_an_unknown_or_absent_schema_version_gives_one_notice(self) -> None:
        state = _state(schema_version=99)
        rec = self.record(state)
        self.assertEqual(len(rec["notices"]), 1)
        self.assertIn("schema_version 99", rec["notices"][0])
        self.assertIn("knows version 1", rec["notices"][0])
        absent = _state()
        del absent["schema_version"]
        rec = self.record(absent)
        self.assertEqual(len(rec["notices"]), 1)
        self.assertIn("has no schema_version", rec["notices"][0])
        for odd in (True, MARKER, [1]):
            with self.subTest(version=odd):
                rec = self.record(_state(schema_version=odd))
                self.assertEqual(len(rec["notices"]), 1)
                self.assertNotIn(MARKER, rec["notices"][0])
        self.assertEqual(self.record(_state())["notices"], [])

    def test_a_live_run_of_a_feature_named_like_the_archive_has_no_notice(self) -> None:
        live = self.project / ".cct" / C.AUTO_BUILD_LIVE_DIR / C.AUTO_BUILD_ARCHIVE_DIR
        live.mkdir(parents=True)
        (live / C.LEDGER_STATE_FILE).write_text(
            json.dumps(_state(feature_id=C.AUTO_BUILD_ARCHIVE_DIR)), encoding="utf-8")
        rec = RR.review_record(_cfg(self.project / ".cct"), KEY, now=NOW)
        self.assertEqual(rec["notices"], [])

    def test_sc8_a_value_ending_in_a_newline_is_refused(self) -> None:
        self.assertIsNone(RR._commit(HEX[1] + "\n"))
        self.assertEqual(RR._commit(HEX[1]), HEX[1])
        self.assertFalse(RR._listed("state.json\n"))
        self.assertTrue(RR._listed("state.json"))
        self.assertIsNone(RR._PHASE_DIR_RE.fullmatch("phase-1\n"))
        self.assertFalse(AB.phase_key_readable("1\n"))
        rec = self.record(_state(feature_id=FID + "\n"))
        self.assertIsNone(rec["spec_dir"])
        self.assertIn("not a directory name", rec["spec_reason"])
        rec = self.record(_state(escalations=["esc-1\n"]))
        self.assertEqual(rec["decision"]["escalations"], [])


# ── the routes (SC-5) ──────────────────────────────────────────────────

class TestRoutes(unittest.TestCase):
    def _client(self):
        import importlib.util

        if importlib.util.find_spec("fastapi") is None or importlib.util.find_spec("httpx") is None:
            self.skipTest("fastapi/httpx not installed; API test skipped (covered in CI)")
        from fastapi.testclient import TestClient

        from session_analytics import config as cfgmod
        from session_analytics._register import register_all
        from session_analytics.api.server import create_app

        register_all()
        tmp = tempfile.mkdtemp(prefix="cct-review-api-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        env = {k: v for k, v in os.environ.items() if not k.startswith("CCT_SA_")}
        env[cfgmod.ENV_AUTO_BUILD_ROOT] = str(FIXTURE / "project" / ".cct")
        patches = [
            mock.patch.object(cfgmod, "_USER_CONFIG", Path("/nonexistent/session-analytics.json")),
            mock.patch.object(cfgmod, "parse_env_file", return_value={}),
            mock.patch.dict("os.environ", env, clear=True),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        return TestClient(create_app(f"sqlite:///{Path(tmp) / 'sa.db'}"), base_url="http://127.0.0.1:8765")

    def test_review_and_evidence_routes(self) -> None:
        client = self._client()
        review = client.get(f"/api/runs/{FIXTURE_KEY}/review")
        self.assertEqual(review.status_code, 200)
        self.assertEqual(review.json()["last_checkpoint"], "resume-1")
        evidence = client.get(f"/api/runs/{FIXTURE_KEY}/evidence/ledger--escalations--esc-2.json")
        self.assertEqual(evidence.status_code, 200)
        self.assertEqual(json.loads(evidence.json()["text"])["reason"], "test_failure")
        for body in (review.text, evidence.text):
            self.assertNotIn(str(FIXTURE.resolve()), body)
        self.assertEqual(client.get("/api/runs/no-such-run/review").status_code, 404)
        self.assertEqual(client.get(f"/api/runs/{FIXTURE_KEY}/evidence/ledger--nope.json").status_code, 404)
        self.assertEqual(client.get(f"/api/runs/{FIXTURE_KEY}/evidence/..%2F..%2Fstate.json").status_code, 404)
        self.assertEqual(client.get("/api/runs/no-such-run/evidence/ledger--state.json").status_code, 404)

    def test_sc5_the_two_routes_refuse_every_method_but_get(self) -> None:
        client = self._client()
        for path in (f"/api/runs/{FIXTURE_KEY}/review", f"/api/runs/{FIXTURE_KEY}/evidence/ledger--state.json"):
            for method in ("POST", "PUT", "PATCH", "DELETE"):
                with self.subTest(path=path, method=method):
                    self.assertEqual(client.request(method, path).status_code, 405)


if __name__ == "__main__":
    unittest.main()
