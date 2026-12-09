# The auto-build ledger as a RecordSource (#583, FR-18): the ledgers under a
# ledger root are read into Run records, `session-analytics expectations`
# stores them in the run tables, `expectations.list_runs()` shows what it
# showed before, and the four tables the A5 slice created are gone.
#
# Ledgers are written into temporary roots, in the shape the driver leaves.

from __future__ import annotations

import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Optional

from agentic_records.model import (
    CONTRACT_VERSION,
    ENTITY_AGENT_RECORD,
    ENTITY_RUN,
    AgentSlot,
    ArtifactRef,
    Authority,
    EntityRef,
    Expectation,
    ExpectationState,
    Observation,
    Run,
    Subject,
    from_dict,
    to_dict,
)
from agentic_records.testing import assert_source_conforms

from session_analytics import constants as C
from session_analytics import expectations as E
from session_analytics.cli import main
from session_analytics.relational import runs as run_store
from session_analytics.relational.db import Database, apply_ddl
from session_analytics.sources.auto_build import (
    AutoBuildLedgerSource,
    LedgerSkipped,
    auto_build_run_key,
)
from session_analytics.tests.support import RegistryResetTestCase

SHA_1 = "sha256:" + "1" * 64
SHA_2 = "sha256:" + "2" * 64
FEATURE = "ledger-feat"
ATTEMPT = "4242-1234567"
RUN_KEY = f"{FEATURE}:{ATTEMPT}"
BASE_REF = "abc1234"
INIT_TS = "2026-03-01T08:00:00Z"
INIT_DETAIL = "profile=unattended branch=feat/x base=abc1234"
GATE_TS = "2026-03-01T09:30:00Z"
FR_MET, FR_FAILED = "FR-1", "FR-2"
SESSIONS = (("sess-one", 1), ("sess-two", 2))
WHOLE_SECOND_EPOCH = 1_780_000_000


def write_ledger(
    root: Path, *, sub: str = C.AUTO_BUILD_LIVE_DIR, dirname: str = FEATURE,
    feature: str = FEATURE, attempt: str = ATTEMPT, sessions=SESSIONS, tests_per_fr: int = 1,
) -> Path:
    """A ledger holding two requirements and three verifier results: a
    green deterministic and a WAIVED visual (which the driver writes
    `green: true`) under FR-1, and an `exit 1` deterministic under FR-2."""
    ledger = root / sub / dirname
    ledger.mkdir(parents=True)
    # One contract entry per test: a requirement with several tests is listed
    # several times.
    contract = {"verifiers": {"timeout_sec": 900, "set": [
        {"fr": fr, "statement_sha": sha, "test": f"pytest -k {fr.lower()}-{n}", "metric": None}
        for fr, sha in ((FR_MET, SHA_1), (FR_FAILED, SHA_2)) for n in range(tests_per_fr)
    ]}}
    (ledger / C.LEDGER_STATE_FILE).write_text(json.dumps({
        "schema_version": 1, "feature_id": feature, "attempt_id": attempt,
        "status": "done", "outcome": "landed", "branch_base_ref": BASE_REF,
        "preflight": {"contract": contract},
    }))
    events = [
        {"ts": INIT_TS, "event": C.LEDGER_EVENT_INIT, "detail": INIT_DETAIL},
        {"ts": GATE_TS, "event": C.LEDGER_EVENT_VERIFIER_GATE, "detail": "all mapped verifiers green"},
    ]
    (ledger / C.LEDGER_EVENTS_FILE).write_text("\n".join(json.dumps(e) for e in events) + "\n")
    (ledger / C.LEDGER_VERIFICATION_FILE).write_text(json.dumps({
        "schema_version": 1, "green": True,
        "frs": {
            FR_MET: {"green": True, "verifiers": [
                {"fr": FR_MET, "kind": C.VERIFIER_KIND_DETERMINISTIC, "verifier": "pytest -k fr1",
                 "green": True, "detail": "exit 0", "evidence": "3 passed",
                 "log": ".cct/conformance/FR-1.log"},
                {"fr": FR_MET, "kind": C.VERIFIER_KIND_VISUAL, "verifier": "visual:home",
                 "green": True, "waived": True, "detail": "skip",
                 "evidence": "waived by the contract"},
            ]},
            FR_FAILED: {"green": False, "verifiers": [
                {"fr": FR_FAILED, "kind": C.VERIFIER_KIND_DETERMINISTIC, "verifier": "pytest -k fr2",
                 "green": False, "detail": "exit 1", "evidence": "1 failed",
                 "log": ".cct/conformance/FR-2.log"},
            ]},
        },
    }))
    for session_id, phase in sessions:
        phase_dir = ledger / f"{C.LEDGER_PHASE_DIR_PREFIX}{phase}"
        phase_dir.mkdir(exist_ok=True)
        number = len(list(phase_dir.glob(C.LEDGER_BUILD_RESULT_GLOB))) + 1
        (phase_dir / f"build-result-{number}.json").write_text(json.dumps(
            [{"type": "system", "subtype": "init", "session_id": session_id}]))
    return ledger


#: What `expectations.list_runs()` returned at commit 042aab1 for the ledger
#: `write_ledger` writes — captured by running that commit's code over this
#: ledger, not derived from the code under test. `ledger_path` and
#: `ingested_at` depend on where and when the test runs and are checked apart.
LIST_RUNS_AT_042AAB1 = {
    "feature_id": FEATURE,
    "attempt_id": ATTEMPT,
    "run_fingerprint": "sha256:7640dd366805bbf3760b894c59779634c8c49af12577df6f831ddc1fab2caa72",
    "contract_fingerprint":
        "sha256:d79e25a0e576eb7bef16d09031e3db4389aad4ee2f88400785b309006398b0dc",
    "branch_base_ref": BASE_REF,
    "ledger_root": "auto-build",
    "status": "done",
    "outcome": "landed",
    "evaluated_at": GATE_TS,
    "expectations": [
        {
            "fr": "FR-1",
            "statement_sha": SHA_1,
            "statement": None,
            "statement_source": "unavailable",
            "verifier_count": 2,
            "state": "unknown",
            "results": [
                {"kind": "deterministic", "verifier": "pytest -k fr1", "green": True,
                 "waived": None, "state": "met", "detail": "exit 0", "evidence": "3 passed",
                 "log_path": ".cct/conformance/FR-1.log"},
                {"kind": "visual", "verifier": "visual:home", "green": True,
                 "waived": True, "state": "unknown", "detail": "skip",
                 "evidence": "waived by the contract", "log_path": None},
            ],
        },
        {
            "fr": "FR-2",
            "statement_sha": SHA_2,
            "statement": None,
            "statement_source": "unavailable",
            "verifier_count": 1,
            "state": "not_met",
            "results": [
                {"kind": "deterministic", "verifier": "pytest -k fr2", "green": False,
                 "waived": None, "state": "not_met", "detail": "exit 1", "evidence": "1 failed",
                 "log_path": ".cct/conformance/FR-2.log"},
            ],
        },
    ],
    "sessions": [
        {"copilot": "claude-code", "session_id": "sess-one", "session_ref": None, "phase_num": 1},
        {"copilot": "claude-code", "session_id": "sess-two", "session_ref": None, "phase_num": 2},
    ],
    "expectations_total": 2,
    "expectations_met": 0,
    "expectations_not_met": 1,
    "expectations_evaluated": 1,
    "expectations_unknown": 1,
    "expectations_unevaluated": 0,
    "rate": 0.0,
}


def _expected_run() -> Run:
    """The Run the ledger above is, written out by hand (plan D19, D37)."""
    target = EntityRef(ENTITY_RUN, C.SOURCE_AUTO_BUILD, RUN_KEY)

    def result(kind, green, state, ordinal, fr, verifier, waived, detail, evidence, log):
        return Observation(
            target=target, name=f"verifier.{kind}", value=green, authority=Authority.PIPELINE,
            expectation_id=fr, state=state,
            evidence=None if log is None else ArtifactRef(kind="log", path=log),
            attributes={"ordinal": ordinal, "verifier": verifier, "waived": waived,
                        "detail": detail, "evidence": evidence},
        )

    return Run(
        source_id=C.SOURCE_AUTO_BUILD,
        run_key=RUN_KEY,
        workflow="auto-build",
        agents=(
            AgentSlot(EntityRef(ENTITY_AGENT_RECORD, "claude-code", "sess-one"), "phase-1", 0),
            AgentSlot(EntityRef(ENTITY_AGENT_RECORD, "claude-code", "sess-two"), "phase-2", 1),
        ),
        subjects=(Subject("task", FEATURE),),
        outcome="landed",
        expectations=(
            Expectation("FR-1", "spec", SHA_1, None, Authority.HUMAN),
            Expectation("FR-2", "spec", SHA_2, None, Authority.HUMAN),
        ),
        observations=(
            result("deterministic", True, ExpectationState.MET, 0, "FR-1", "pytest -k fr1",
                   None, "exit 0", "3 passed", ".cct/conformance/FR-1.log"),
            result("visual", True, ExpectationState.WAIVED, 1, "FR-1", "visual:home",
                   True, "skip", "waived by the contract", None),
            result("deterministic", False, ExpectationState.NOT_MET, 0, "FR-2", "pytest -k fr2",
                   None, "exit 1", "1 failed", ".cct/conformance/FR-2.log"),
        ),
        attributes={
            "feature_id": FEATURE,
            "attempt_id": ATTEMPT,
            "status": "done",
            "run_fingerprint": LIST_RUNS_AT_042AAB1["run_fingerprint"],
            "contract_fingerprint": LIST_RUNS_AT_042AAB1["contract_fingerprint"],
            "branch_base_ref": BASE_REF,
            "ledger_path": "",
            "ledger_root": "auto-build",
            "evaluated_at": GATE_TS,
        },
    )


class LedgerCase(RegistryResetTestCase):
    def setUp(self) -> None:
        super().setUp()
        self._tmp = tempfile.TemporaryDirectory(prefix="cct-sa-ab-source-")
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "cct"
        self.root.mkdir()
        self.source = AutoBuildLedgerSource()

    def new_db(self) -> Database:
        db = Database.connect(f"sqlite:///{Path(self._tmp.name) / 'sa.db'}")
        self.addCleanup(db.close)
        apply_ddl(db)
        return db

    def load_only(self, root: Optional[Path] = None) -> Run:
        (ref,) = self.source.discover(root or self.root)
        (run,) = self.source.load(ref)
        return run


class TestAutoBuildLedgerSource(LedgerCase):
    def test_discover_names_each_ledger_directory_with_the_files_it_has(self) -> None:
        live = write_ledger(self.root)
        write_ledger(self.root, sub=C.AUTO_BUILD_ARCHIVE_DIR, dirname="old", attempt="9-9")
        (self.root / C.AUTO_BUILD_LIVE_DIR / "no-files").mkdir()
        (self.root / C.AUTO_BUILD_LIVE_DIR / "a-file-not-a-ledger").write_text("x")
        refs = self.source.discover(self.root)
        by_id = {Path(r.native_id).name: r for r in refs}
        self.assertEqual(sorted(by_id), ["ledger-feat", "no-files", "old"])
        ref = by_id["ledger-feat"]
        self.assertEqual(ref.source_id, "auto-build")
        self.assertEqual(ref.native_id, str(live))
        self.assertEqual(
            sorted(p.name for p in ref.source_files),
            sorted([C.LEDGER_STATE_FILE, C.LEDGER_EVENTS_FILE, C.LEDGER_VERIFICATION_FILE]),
            "only the files that exist (no frozen-contract.json here)")
        self.assertEqual(ref.metadata, {"ledger_root": C.AUTO_BUILD_LIVE_DIR})
        self.assertEqual(ref.latest_mtime, max(p.stat().st_mtime for p in ref.source_files))
        self.assertEqual(by_id["old"].metadata, {"ledger_root": C.AUTO_BUILD_ARCHIVE_DIR})
        self.assertEqual(by_id["no-files"].source_files, ())
        self.assertEqual(by_id["no-files"].latest_mtime,
                         (self.root / C.AUTO_BUILD_LIVE_DIR / "no-files").stat().st_mtime)

    def test_a_missing_root_has_nothing_and_since_is_inclusive(self) -> None:
        self.assertEqual(self.source.discover(self.root / "absent"), [])
        self.assertEqual(self.source.discover(self.root), [])
        ledger = write_ledger(self.root)
        # A whole-second epoch, so the ISO text of `since` is exactly the
        # mtime (file mtimes carry nanoseconds; the text keeps microseconds).
        for path in ledger.rglob("*"):
            os.utime(path, (WHOLE_SECOND_EPOCH, WHOLE_SECOND_EPOCH))
        (ref,) = self.source.discover(self.root)
        self.assertEqual(ref.latest_mtime, WHOLE_SECOND_EPOCH)
        from datetime import datetime, timezone

        def iso(epoch: float) -> str:
            return datetime.fromtimestamp(epoch, timezone.utc).isoformat()

        self.assertEqual(len(self.source.discover(self.root, since=iso(ref.latest_mtime))), 1)
        self.assertEqual(self.source.discover(self.root, since=iso(ref.latest_mtime + 10)), [])

    def test_no_root_means_the_configured_ledger_root(self) -> None:
        from types import SimpleNamespace
        from unittest import mock

        write_ledger(self.root)
        configured = SimpleNamespace(auto_build=SimpleNamespace(ledger_root=str(self.root)))
        with mock.patch("session_analytics.config.load_config", return_value=configured):
            refs = self.source.discover(None)
        self.assertEqual([Path(r.native_id).name for r in refs], [FEATURE])

    def test_a_ledger_is_one_run_mapped_as_plan_d19_says(self) -> None:
        ledger = write_ledger(self.root)
        run = self.load_only()
        expected = _expected_run()
        self.assertEqual(
            run.attributes["ledger_path"], str(ledger), "where the ledger was read")
        self.assertEqual(
            run, Run(**{**expected.__dict__,
                        "attributes": {**expected.attributes, "ledger_path": str(ledger)}}))
        # The three results, one by one: state, ordinal and expectation_id.
        self.assertEqual(
            [(o.expectation_id, o.state, o.attributes["ordinal"]) for o in run.observations],
            [("FR-1", ExpectationState.MET, 0), ("FR-1", ExpectationState.WAIVED, 1),
             ("FR-2", ExpectationState.NOT_MET, 0)])
        self.assertEqual(run.run_key, f"{FEATURE}:{ATTEMPT}")
        self.assertEqual((run.outcome, run.attributes["status"]), ("landed", "done"))
        self.assertEqual([e.statement_digest for e in run.expectations], [SHA_1, SHA_2])
        self.assertEqual([e.statement for e in run.expectations], [None, None])
        self.assertEqual([(s.role, s.seq) for s in run.agents], [("phase-1", 0), ("phase-2", 1)])
        self.assertEqual(from_dict(Run, to_dict(run)), run)

    def test_the_source_conforms_to_the_record_contract(self) -> None:
        write_ledger(self.root)
        write_ledger(self.root, sub=C.AUTO_BUILD_ARCHIVE_DIR, dirname="old", attempt="9-9")
        self.assertEqual(self.source.contract_version, CONTRACT_VERSION)
        self.assertEqual(self.source.source_id, C.SOURCE_AUTO_BUILD)
        summary = assert_source_conforms(self.source, self.root)
        self.assertEqual((summary["runs"], summary["agent_records"], summary["refs"]), (2, 0, 2))

    def test_status_and_outcome_are_the_ledgers_words_not_ours(self) -> None:
        ledger = write_ledger(self.root)
        state = json.loads((ledger / C.LEDGER_STATE_FILE).read_text())
        state["status"], state["outcome"] = "Parked: Needs A Human!", "landed-with-caveats"
        (ledger / C.LEDGER_STATE_FILE).write_text(json.dumps(state))
        run = self.load_only()
        self.assertEqual((run.outcome, run.attributes["status"]),
                         ("landed-with-caveats", "Parked: Needs A Human!"))
        state["outcome"] = None
        (ledger / C.LEDGER_STATE_FILE).write_text(json.dumps(state))
        self.assertIsNone(self.load_only().outcome, "no outcome is None, not a guess")

    def test_a_feature_id_may_hold_the_separator_and_an_attempt_id_may_not(self) -> None:
        write_ledger(self.root, feature="team:feat", attempt="1-2")
        self.assertEqual(self.load_only().run_key, "team:feat:1-2")
        self.assertEqual(auto_build_run_key("team:feat", "1-2"), "team:feat:1-2")
        other = Path(tempfile.mkdtemp(prefix="cct-sa-ab-colon-"))
        self.addCleanup(shutil.rmtree, other, ignore_errors=True)
        ledger = write_ledger(other, attempt="1:2")
        (ref,) = self.source.discover(other)
        with self.assertRaises(LedgerSkipped) as caught:
            self.source.load(ref)
        self.assertEqual(caught.exception.path, str(ledger))
        self.assertIn("ambiguous", caught.exception.reason)
        self.assertIsInstance(caught.exception, ValueError)

    def test_an_unreadable_ledger_raises_todays_skip_reason(self) -> None:
        base = self.root / C.AUTO_BUILD_LIVE_DIR
        base.mkdir(parents=True)
        (base / "no-state").mkdir()
        (base / "no-attempt").mkdir()
        (base / "no-attempt" / C.LEDGER_STATE_FILE).write_text(json.dumps(
            {"feature_id": "x", "preflight": {"contract": {"verifiers": {"set": [{"fr": "FR-1"}]}}}}))
        (base / "no-contract").mkdir()
        (base / "no-contract" / C.LEDGER_STATE_FILE).write_text(json.dumps(
            {"feature_id": "x", "attempt_id": "a"}))
        no_init = write_ledger(self.root, dirname="no-init", feature="ni", attempt="ni")
        (no_init / C.LEDGER_EVENTS_FILE).write_text("")
        reasons = {}
        for ref in self.source.discover(self.root):
            with self.assertRaises(LedgerSkipped) as caught:
                self.source.load(ref)
            reasons[Path(ref.native_id).name] = (caught.exception.path, caught.exception.reason)
        self.assertEqual(reasons, {
            "no-state": (str(base / "no-state"), f"no readable {C.LEDGER_STATE_FILE}"),
            "no-attempt": (str(base / "no-attempt"), "no attempt_id"),
            "no-contract": (str(base / "no-contract"), "no frozen contract"),
            "no-init": (str(no_init), f"no readable {C.LEDGER_EVENT_INIT} event"),
        })

    def test_a_stored_run_reads_back_equal_and_list_runs_is_what_it_was_at_042aab1(self) -> None:
        ledger = write_ledger(self.root)
        db = self.new_db()
        stats = E.ingest_runs(db, self.root, project_dir=self.root)
        self.assertEqual(
            (stats.runs_stored, stats.expectations_stored, stats.results_stored,
             stats.sessions_recorded, stats.sessions_unresolved),
            (1, 2, 3, 2, 2))
        loaded = run_store.load_run(db, (C.SOURCE_AUTO_BUILD, RUN_KEY))
        self.assertEqual(loaded, self.load_only(), "stored, then read, equals what the source yielded")
        waived = [o for o in loaded.observations if o.state is ExpectationState.WAIVED]
        self.assertEqual([(o.name, o.value, o.attributes["waived"]) for o in waived],
                         [("verifier.visual", True, True)])

        (shown,) = E.list_runs(db)
        ingested_at, ledger_path = shown.pop("ingested_at"), shown.pop("ledger_path")
        self.assertTrue(ingested_at)
        self.assertEqual(ledger_path, str(ledger))
        self.assertEqual(shown, LIST_RUNS_AT_042AAB1,
                         "same keys and same values as the code at 042aab1 returned")
        self.assertEqual(list(shown), list(LIST_RUNS_AT_042AAB1), "and in the same order")
        waived_result = shown["expectations"][0]["results"][1]
        self.assertEqual((waived_result["state"], waived_result["waived"]), ("unknown", True),
                         "a waived result still shows as unknown beside waived: true")

    def test_a_rescan_keeps_the_first_ingest_time_and_changes_nothing_else(self) -> None:
        write_ledger(self.root)
        db = self.new_db()
        E.ingest_runs(db, self.root, project_dir=self.root)
        (first,) = E.list_runs(db)
        before = run_store.load_run(db, (C.SOURCE_AUTO_BUILD, RUN_KEY))
        again = E.ingest_runs(db, self.root, project_dir=self.root)
        self.assertEqual((again.runs_stored, again.expectations_stored, again.results_stored,
                          again.sessions_recorded), (1, 0, 0, 0))
        self.assertEqual(E.list_runs(db), [first])
        self.assertEqual(run_store.load_run(db, (C.SOURCE_AUTO_BUILD, RUN_KEY)), before)


SESSIONS_FIVE = (("zz", 2), ("aa", 1), ("mm", 1), ("pp", 10))
#: The order `list_runs()` listed them in at 042aab1 on SQLite: no phase
#: first, then by phase, then by session id.
SESSION_ORDER_AT_042AAB1 = [("nophase", None), ("aa", 1), ("mm", 1), ("zz", 2), ("pp", 10)]


def write_five_sessions(root: Path) -> Path:
    ledger = write_ledger(root, sessions=SESSIONS_FIVE)
    odd = ledger / "phase-x"
    odd.mkdir()
    (odd / "build-result-1.json").write_text(json.dumps(
        [{"type": "system", "session_id": "nophase"}]))
    return ledger


class TestRescanKeepsWhatWasRecorded(LedgerCase):
    def _sessions(self, db: Database) -> list[tuple[str, object]]:
        return [(s["session_id"], s["phase_num"]) for s in E.list_runs(db)[0]["sessions"]]

    def test_a_session_the_ledger_no_longer_names_stays_recorded(self) -> None:
        ledger = write_five_sessions(self.root)
        db = self.new_db()
        first = E.ingest_runs(db, self.root, project_dir=self.root)
        self.assertEqual(first.sessions_recorded, 5)
        self.assertEqual(self._sessions(db), SESSION_ORDER_AT_042AAB1)

        shutil.rmtree(ledger / "phase-2")
        again = E.ingest_runs(db, self.root, project_dir=self.root)
        self.assertEqual((again.sessions_recorded, again.sessions_unresolved), (0, 4),
                         "what the pass found, not what it kept")
        self.assertEqual(self._sessions(db), SESSION_ORDER_AT_042AAB1,
                         "the pruned session is still recorded, in the same order")
        stored = run_store.load_run(db, (C.SOURCE_AUTO_BUILD, RUN_KEY))
        self.assertEqual(sorted(s.seq for s in stored.agents), list(range(5)))
        self.assertEqual({s.record.key for s in stored.agents}, {"zz", "aa", "mm", "pp", "nophase"})

    def test_a_session_recorded_again_under_a_new_id_adds_to_the_old_one(self) -> None:
        ledger = write_ledger(self.root)
        db = self.new_db()
        E.ingest_runs(db, self.root, project_dir=self.root)
        (ledger / "phase-1" / "build-result-1.json").write_text(json.dumps(
            [{"type": "system", "subtype": "init", "session_id": "sess-resumed"}]))
        E.ingest_runs(db, self.root, project_dir=self.root)
        self.assertEqual(self._sessions(db), [("sess-one", 1), ("sess-resumed", 1), ("sess-two", 2)])


class TestSessionOrderPerDialect(unittest.TestCase):
    def _order(self, dialect: str) -> list[object]:
        from types import SimpleNamespace

        slots = tuple(
            AgentSlot(EntityRef(ENTITY_AGENT_RECORD, C.COPILOT_CLAUDE_CODE, sid), role, seq)
            for seq, (sid, role) in enumerate(
                [("b", "phase-2"), ("z", None), ("a", "phase-2"), ("c", "phase-1"), ("y", None)])
        )
        run = Run(source_id=C.SOURCE_AUTO_BUILD, run_key=RUN_KEY, workflow="auto-build", agents=slots)
        db = SimpleNamespace(dialect=dialect, query_one=lambda *a, **k: None)
        return [(s["session_id"], s["phase_num"]) for s in E._sessions_for_run(db, run)]

    def test_no_phase_sorts_first_on_sqlite_and_last_on_postgres(self) -> None:
        from session_analytics.relational.db import DIALECT_POSTGRES, DIALECT_SQLITE

        self.assertEqual(self._order(DIALECT_SQLITE),
                         [("y", None), ("z", None), ("c", 1), ("a", 2), ("b", 2)])
        self.assertEqual(self._order(DIALECT_POSTGRES),
                         [("c", 1), ("a", 2), ("b", 2), ("y", None), ("z", None)])


class TestStatementCountersCountEntries(LedgerCase):
    def test_a_requirement_listed_once_per_test_counts_once_per_entry(self) -> None:
        write_ledger(self.root, tests_per_fr=3)
        db = self.new_db()
        first = E.ingest_runs(db, self.root, project_dir=self.root)
        # Numbers the code at 042aab1 reported for this ledger.
        self.assertEqual(
            (first.expectations_stored, first.results_stored, first.statements_recovered,
             first.statements_unavailable, first.sessions_recorded),
            (2, 3, 0, 6, 2))
        again = E.ingest_runs(db, self.root, project_dir=self.root)
        self.assertEqual((again.expectations_stored, again.results_stored,
                          again.statements_recovered, again.statements_unavailable), (0, 0, 0, 6))
        self.assertEqual(len(E.list_runs(db)[0]["expectations"]), 2)


class TestAnUnreadableLedgerDirectory(LedgerCase):
    def test_it_is_skipped_with_todays_reason_and_the_rest_is_stored(self) -> None:
        import errno
        from unittest import mock

        write_ledger(self.root)
        locked = write_ledger(self.root, dirname="locked", feature="lk", attempt="2-2")
        real_read_text = Path.read_text

        def deny(path: Path, *args: object, **kwargs: object) -> str:
            # What a mode-000 directory does to a read of its state file,
            # whoever runs the test.
            if locked in path.parents:
                raise PermissionError(errno.EACCES, "Permission denied", str(path))
            return real_read_text(path, *args, **kwargs)

        db = self.new_db()
        with mock.patch.object(Path, "read_text", deny):
            stats = E.ingest_runs(db, self.root, project_dir=self.root)
        self.assertEqual((stats.runs_seen, stats.runs_stored, stats.runs_skipped), (2, 1, 1))
        self.assertEqual([(s.path, s.reason) for s in stats.skipped],
                         [(str(locked), f"no readable {C.LEDGER_STATE_FILE}")])
        self.assertEqual([r["feature_id"] for r in E.list_runs(db)], [FEATURE])


class TestIngestRefusesTheDedicatedSources(LedgerCase):
    def test_ingest_by_name_points_at_the_command_that_stores_runs(self) -> None:
        from session_analytics.ingest.pipeline import discover_sessions, ingest
        from session_analytics.registry import UnknownAdapterError

        write_ledger(self.root)
        dsn = f"sqlite:///{Path(self._tmp.name) / 'ing.db'}"
        for source_id, command in C.DEDICATED_RUN_COMMANDS.items():
            for call in (ingest, discover_sessions):
                with self.subTest(source=source_id, call=call.__name__):
                    with self.assertRaises(UnknownAdapterError) as caught:
                        call(dsn=dsn, copilots=[source_id], root=self.root)
                    self.assertIn(f"`{command}`", str(caught.exception))
        self.assertEqual(C.DEDICATED_RUN_COMMANDS[C.SOURCE_AUTO_BUILD], "session-analytics expectations")
        self.assertFalse((Path(self._tmp.name) / "ing.db").exists(), "nothing was opened or written")

    def test_the_ingest_command_says_so_and_stores_nothing(self) -> None:
        from session_analytics.tests.support import packaged_config

        write_ledger(self.root)
        db_file = Path(self._tmp.name) / "cli-ing.db"
        out, err = io.StringIO(), io.StringIO()
        with packaged_config(), redirect_stdout(out), redirect_stderr(err):
            code = main(["ingest", "--copilot", "auto-build", "--root", str(self.root),
                         "--db", f"sqlite:///{db_file}"])
        self.assertEqual(code, C.EXIT_USAGE)
        self.assertIn("session-analytics expectations", err.getvalue())
        self.assertFalse(db_file.exists())


class TestLegacyExpectationTablesGone(LedgerCase):
    LEGACY = ("expectation_run", "expectation", "expectation_result", "expectation_session")

    def _tables(self, db: Database) -> set[str]:
        return {r[0] for r in db.query("SELECT name FROM sqlite_master WHERE type = 'table'")}

    def test_apply_ddl_creates_none_of_the_four_tables(self) -> None:
        db = self.new_db()
        tables = self._tables(db)
        for name in self.LEGACY:
            self.assertNotIn(name, tables)
        for name in (C.TBL_RUN, C.TBL_RUN_AGENT, C.TBL_RUN_EXPECTATION, C.TBL_OBSERVATION):
            self.assertIn(name, tables)
        from session_analytics.relational import db as db_mod
        self.assertFalse([f for f in db_mod._DDL_FILES if "expectation" in f.rsplit("/", 1)[-1]])
        self.assertEqual(db_mod._SCHEMA_VERSION, 15)

    def test_the_expectations_command_stores_one_run_in_the_run_table(self) -> None:
        from session_analytics.tests.support import packaged_config

        write_ledger(self.root)
        db_file = Path(self._tmp.name) / "cli.db"
        out, err = io.StringIO(), io.StringIO()
        with packaged_config(), redirect_stdout(out), redirect_stderr(err):
            code = main(["expectations", "--ledger-root", str(self.root),
                         "--project-dir", str(self.root), "--db", f"sqlite:///{db_file}"])
        self.assertEqual(code, C.EXIT_OK, err.getvalue())
        stats = json.loads(out.getvalue())
        self.assertEqual((stats["runs_stored"], stats["expectations_stored"],
                          stats["results_stored"], stats["sessions_recorded"]), (1, 2, 3, 2))
        db = Database.connect(f"sqlite:///{db_file}")
        self.addCleanup(db.close)
        self.assertEqual(
            db.query(f"SELECT source_id, run_key, workflow, outcome FROM {C.TBL_RUN}"),
            [(C.SOURCE_AUTO_BUILD, RUN_KEY, "auto-build", "landed")])
        for name in self.LEGACY:
            self.assertNotIn(name, self._tables(db))
        self.assertEqual(len(E.list_runs(db)), 1)


if __name__ == "__main__":
    unittest.main()
