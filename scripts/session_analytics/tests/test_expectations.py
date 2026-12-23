# Expectations and their evaluation (#371 A5).
#
# The ledgers this reads are written by scripts/auto-build-loop.sh into
# .cct/, which is GITIGNORED — the real ones exist only on a machine that
# has run the driver. So the shapes are reproduced as a fixture here and
# asserted everywhere, and the real-ledger check is a separate, guarded
# test that adds confidence locally without being the only coverage.

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from agentic_records.model import (
    ENTITY_OBSERVATION, ENTITY_RUN, Authority, EntityRef, Expectation, Feedback, Observation, Run)

from session_analytics import constants as C
from session_analytics import expectations as E
from session_analytics import feedback as fb
from session_analytics.adapters import claude_code
from session_analytics.ingest.pipeline import ingest
from session_analytics.relational import runs as run_store
from session_analytics.relational.db import Database, apply_ddl

from session_analytics.tests.support import CLAUDE_CODE_ROOT, RegistryResetTestCase

REPO = Path(__file__).resolve().parents[3]


def _real_ledger_root() -> Path:
    """The .cct holding real ledgers, which is NOT in a worktree: it is
    gitignored, so it exists only in the checkout the driver ran in.
    Resolve the main checkout via git's common dir so this test runs
    where the artifacts are instead of silently skipping there."""
    import subprocess

    candidates = [REPO]
    try:
        common = subprocess.run(
            ["git", "-C", str(REPO), "rev-parse", "--path-format=absolute", "--git-common-dir"],
            capture_output=True, text=True, timeout=10,
        )
        if common.returncode == 0 and common.stdout.strip():
            candidates.append(Path(common.stdout.strip()).parent)
    except (OSError, subprocess.SubprocessError):
        pass
    for candidate in candidates:
        if (candidate / ".cct" / "auto-build").is_dir():
            return candidate / ".cct"
    return REPO / ".cct"


REAL_LEDGER_ROOT = _real_ledger_root()
REAL_REPO = REAL_LEDGER_ROOT.parent

SHA_1 = "sha256:" + "1" * 64
SHA_2 = "sha256:" + "2" * 64

#: Carried observations (a run's own) have an ordinal; added ones do not.
CARRIED = "ordinal IS NOT NULL"


def _spec_repo(feature: str, statements: dict[str, str]) -> tuple[Path, str]:
    """A throwaway git repo holding `specs/<feature>/spec.md`, returning
    its path and the commit sha.

    Statement recovery reads a spec at a run's base commit, so a test of
    it needs a reachable commit. Borrowing this repository's history
    would depend on clone depth — CI checks out shallow, where an older
    commit simply does not exist — so the fixture makes its own.
    """
    repo = Path(tempfile.mkdtemp(prefix="cct-sa-specrepo-"))
    (repo / "specs" / feature).mkdir(parents=True)
    body = "\n".join(f"- **{fr}** {text}" for fr, text in statements.items())
    (repo / "specs" / feature / "spec.md").write_text(
        f"# Spec\n\n## Requirements\n\n{body}\n", encoding="utf-8"
    )
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@e",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@e"}
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "spec"]):
        subprocess.run(["git", "-C", str(repo)] + args, check=True, env=env,
                       capture_output=True)
    sha = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"],
                         capture_output=True, text=True, env=env).stdout.strip()
    return repo, sha


def _contract(*frs: str) -> dict:
    return {
        "verifiers": {
            "timeout_sec": 900,
            "set": [
                {"fr": fr, "statement_sha": SHA_1 if i == 0 else SHA_2,
                 "test": f"pytest -k {fr.lower()}", "metric": None}
                for i, fr in enumerate(frs)
            ],
        }
    }


class TestNormalizeState(unittest.TestCase):
    """The driver's `green` collapses in BOTH directions, so the raw
    value alone is not the answer (A5 review)."""

    def n(self, kind, green, waived, detail):
        return E.normalize_state(kind=kind, green=green, waived=waived, detail=detail)

    def test_waived_is_unknown_and_is_tested_before_green(self) -> None:
        # The driver writes a waived visual entry green:true; its own
        # comment is that a waived invocation is never indistinguishable
        # from full verification. Trusting green first would say `met`.
        self.assertEqual(self.n("visual", True, True, "pass"), C.EXPECTATION_UNKNOWN)
        self.assertEqual(self.n("visual", True, True, "skip"), C.EXPECTATION_UNKNOWN)

    def test_green_is_met(self) -> None:
        self.assertEqual(self.n("deterministic", True, None, "exit 0"), C.EXPECTATION_MET)
        self.assertEqual(self.n("visual", True, None, "pass"), C.EXPECTATION_MET)
        self.assertEqual(self.n("runtime_conformance", True, None, "pass"), C.EXPECTATION_MET)

    def test_only_known_negative_shapes_are_not_met(self) -> None:
        self.assertEqual(self.n("deterministic", False, None, "exit 1"), C.EXPECTATION_NOT_MET)
        self.assertEqual(self.n("deterministic", False, None, "exit 137"), C.EXPECTATION_NOT_MET)
        self.assertEqual(self.n("runtime_conformance", False, None, "fail"), C.EXPECTATION_NOT_MET)
        self.assertEqual(self.n("visual", False, None, "fail"), C.EXPECTATION_NOT_MET)

    def test_inconclusive_outcomes_are_unknown(self) -> None:
        self.assertEqual(
            self.n("deterministic", False, None, "hit its 900s bound"), C.EXPECTATION_UNKNOWN
        )
        self.assertEqual(
            self.n("deterministic", False, None, "could not be bounded or cleaned up"),
            C.EXPECTATION_UNKNOWN,
        )
        # `unreached` is how the harness answers a criterion it aborted
        # before judging; no policy turns an abort into verification.
        self.assertEqual(self.n("visual", False, None, "unreached"), C.EXPECTATION_UNKNOWN)

    def test_wording_drift_falls_back_to_unknown_never_to_failure(self) -> None:
        """The failure mode this inversion closes: a reword in
        auto-build-loop.sh must not turn "we could not tell" into "it
        failed"."""
        for drifted in (
            "exceeded its token budget",          # a future bound, worded anew
            "timed out after 900 seconds",        # the same fact, reworded
            "aborted: harness unavailable",
            "EXIT 1 (nonzero)",                   # not the exact shape
            "exit",                               # malformed
            "exit zero",
            "",
            None,
        ):
            self.assertEqual(
                self.n("deterministic", False, None, drifted),
                C.EXPECTATION_UNKNOWN,
                f"{drifted!r} must not be read as a failure",
            )
        # An unfamiliar verifier kind is conservative for the same reason.
        self.assertEqual(self.n("brand_new_kind", False, None, "fail"), C.EXPECTATION_UNKNOWN)

    def test_exit_zero_with_a_false_green_is_unknown_not_met(self) -> None:
        # Contradictory input: green says it failed, detail says exit 0.
        # Neither answer is established, so neither is asserted.
        self.assertEqual(self.n("deterministic", False, None, "exit 0"), C.EXPECTATION_UNKNOWN)


class TestRollUp(unittest.TestCase):
    def test_precedence(self) -> None:
        met, not_met, unknown = C.EXPECTATION_MET, C.EXPECTATION_NOT_MET, C.EXPECTATION_UNKNOWN
        # met only when EVERY verifier is met — the driver's own rule.
        self.assertEqual(E.roll_up([met, met]), met)
        # a failure outranks an unknown …
        self.assertEqual(E.roll_up([unknown, not_met]), not_met)
        self.assertEqual(E.roll_up([met, not_met, unknown]), not_met)
        # … and an unknown outranks a met, so one unjudged verifier
        # cannot be rounded up into a pass.
        self.assertEqual(E.roll_up([met, unknown]), unknown)
        # No results at all is UNEVALUATED, which is not a state.
        self.assertIsNone(E.roll_up([]))


class TestStatementRecovery(unittest.TestCase):
    """The frozen contract carries `statement_sha` but no text; the
    working tree's text may have changed since admission."""

    def test_a_hash_match_is_accepted_and_recorded_as_recovered(self) -> None:
        statement = "the thing the system must do"
        sha = E.statement_sha("FR-1", statement)
        text, source = E.accept_statement("FR-1", statement, sha)
        self.assertEqual((text, source), (statement, C.STATEMENT_SOURCE_RECOVERED))

    def test_a_mismatch_is_unavailable_not_a_smaller_problem(self) -> None:
        # Text that does not hash to the admitted sha is not what was
        # admitted; storing it would present a later edit as history.
        text, source = E.accept_statement("FR-1", "edited after admission", SHA_1)
        self.assertEqual((text, source), (None, C.STATEMENT_SOURCE_UNAVAILABLE))

    def test_absent_text_is_unavailable(self) -> None:
        self.assertEqual(
            E.accept_statement("FR-1", None, SHA_1), (None, C.STATEMENT_SOURCE_UNAVAILABLE)
        )

    def test_recovery_returns_empty_without_a_base_ref_or_a_reachable_commit(self) -> None:
        self.assertEqual(E.recover_statements(REPO, "any", None), {})
        self.assertEqual(E.recover_statements(REPO, "any", "0" * 40), {})
        # A directory that is not a repository at all.
        self.assertEqual(
            E.recover_statements(Path(tempfile.mkdtemp()), "any", "HEAD"), {}
        )


class LedgerFixture(RegistryResetTestCase):
    """A ledger tree with the shape the real ones have: one run that
    reached the landing gate, and several that were terminated before
    it and therefore have no recoverable consolidated result."""

    def setUp(self) -> None:
        super().setUp()
        claude_code.register()
        self.dsn = self.sqlite_dsn()
        ingest(dsn=self.dsn, copilots=[C.COPILOT_CLAUDE_CODE], root=CLAUDE_CODE_ROOT, full=True)
        self.db = Database.connect(self.dsn)
        apply_ddl(self.db)
        self.root = Path(tempfile.mkdtemp(prefix="cct-sa-ledgers-"))

    def tearDown(self) -> None:
        self.db.close()
        super().tearDown()

    def write_run(
        self, sub, dirname, *, feature, attempt, frs=("FR-1", "FR-2"), status="done",
        results=True, init_ts="2026-01-01T00:00:00Z", base="f75ebaa", gate=True,
        sessions=(("sess-tiny-001", 1),), init_detail="profile=unattended branch=b base=f75ebaa",
    ):
        ledger = self.root / sub / dirname
        (ledger / "phase-1").mkdir(parents=True, exist_ok=True)
        contract = _contract(*frs)
        (ledger / "state.json").write_text(json.dumps({
            "schema_version": 1, "feature_id": feature, "attempt_id": attempt,
            "status": status, "outcome": "landed" if status == "done" else None,
            "branch_base_ref": base, "preflight": {"contract": contract},
        }))
        events = [{"ts": init_ts, "event": "init", "detail": init_detail}]
        if gate:
            events.append({"ts": "2026-01-01T01:00:00Z", "event": "verifier_gate",
                           "detail": f"all mapped verifiers green ({len(frs)} FR(s))"})
        (ledger / "events.jsonl").write_text(
            "\n".join(json.dumps(e) for e in events) + "\n"
        )
        if results:
            (ledger / "verification-results.json").write_text(json.dumps({
                "schema_version": 1, "green": True,
                "frs": {fr: {"green": True, "verifiers": [{
                    "fr": fr, "kind": "deterministic", "verifier": f"pytest -k {fr}",
                    "statement_sha": SHA_1, "green": True, "detail": "exit 0",
                    "log": f".cct/conformance/{fr}.log"}]} for fr in frs},
            }))
        for sid, phase in sessions:
            (ledger / f"phase-{phase}").mkdir(parents=True, exist_ok=True)
            (ledger / f"phase-{phase}" / "build-result-1.json").write_text(json.dumps(
                [{"type": "system", "subtype": "init", "session_id": sid}]
            ))
        return ledger


class TestIngestPass(LedgerFixture):
    def test_the_six_run_shape_one_gated_and_five_terminated(self) -> None:
        """The distribution the real ledgers have: only a run that
        reached the landing gate has results or an evaluated_at."""
        self.write_run("auto-build", "feat-a", feature="feat-a", attempt="a1")
        for i in range(5):
            self.write_run(
                "auto-build-archive", f"feat-a-run{i}", feature="feat-a",
                attempt=f"old{i}", status="terminated_policy", results=False, gate=False,
                init_ts=f"2025-12-0{i + 1}T00:00:00Z",
            )
        stats = E.ingest_runs(self.db, self.root, project_dir=REPO)
        self.assertEqual((stats.runs_seen, stats.runs_stored, stats.runs_skipped), (6, 6, 0))
        self.assertEqual(stats.expectations_stored, 12)     # 6 runs × 2 FRs
        self.assertEqual(stats.results_stored, 2)           # only the gated run
        self.assertEqual(
            sum(1 for r in E.list_runs(self.db, limit=None) if r["evaluated_at"] is not None), 1)
        # 10 of 12 expectations are UNEVALUATED: no recoverable
        # consolidated result, which is not "no verifier ran".
        unevaluated = self.db.query_one(
            f"SELECT COUNT(*) FROM {C.TBL_RUN_EXPECTATION} e WHERE NOT EXISTS "
            f"(SELECT 1 FROM {C.TBL_OBSERVATION} o WHERE o.run_ref = e.run_ref "
            f"AND o.expectation_id = e.expectation_id AND o.{CARRIED})")[0]
        self.assertEqual(unevaluated, 10)

    def test_a_failed_run_has_no_evaluated_at(self) -> None:
        # verifier_gate is journalled only after an all-green gate.
        self.write_run("auto-build", "f", feature="f", attempt="a", gate=False)
        E.ingest_runs(self.db, self.root, project_dir=REPO)
        stored = run_store.load_run(self.db, (C.SOURCE_AUTO_BUILD, "f:a"))
        self.assertIsNone(stored.attributes[C.AB_ATTR_EVALUATED_AT])

    def test_idempotence(self) -> None:
        self.write_run("auto-build", "f", feature="f", attempt="a")
        first = E.ingest_runs(self.db, self.root, project_dir=REPO)
        second = E.ingest_runs(self.db, self.root, project_dir=REPO)
        self.assertEqual(first.expectations_stored, 2)
        self.assertEqual((second.expectations_stored, second.results_stored,
                          second.sessions_recorded), (0, 0, 0))
        self.assertEqual(second.runs_stored, 1)
        for table, expected in ((C.TBL_RUN, 1), (C.TBL_RUN_EXPECTATION, 2),
                                (C.TBL_OBSERVATION, 2), (C.TBL_RUN_AGENT, 1)):
            self.assertEqual(self.db.query_one(f"SELECT COUNT(*) FROM {table}")[0], expected, table)

    def test_an_attempt_collision_is_refused_not_merged(self) -> None:
        """Two real runs can share an attempt_id and, with an unchanged
        spec, a contract digest too — so only the run fingerprint tells
        them apart, and the first run's results must survive."""
        self.write_run("auto-build", "f", feature="f", attempt="same")
        E.ingest_runs(self.db, self.root, project_dir=REPO)
        before = self.db.query(f"SELECT * FROM {C.TBL_RUN} ORDER BY id")
        # A different run: same feature, same attempt id, same contract,
        # different init event.
        self.write_run("auto-build-archive", "f-again", feature="f", attempt="same",
                       init_ts="2026-06-06T06:06:06Z", results=False, gate=False)
        stats = E.ingest_runs(self.db, self.root, project_dir=REPO)
        self.assertEqual(stats.runs_skipped, 1)
        self.assertTrue(any("different run_fingerprint" in s.reason for s in stats.skipped))
        self.assertEqual(self.db.query(f"SELECT * FROM {C.TBL_RUN} ORDER BY id"),
                         before, "the stored run must be untouched")
        self.assertEqual(self.db.query_one(
            f"SELECT COUNT(*) FROM {C.TBL_OBSERVATION}")[0], 2)

    def test_a_ledger_without_an_identity_is_skipped_with_a_reason(self) -> None:
        for name, payload in (
            ("no-state", None),
            ("no-attempt", {"feature_id": "x", "preflight": {"contract": _contract("FR-1")}}),
            ("no-contract", {"feature_id": "x", "attempt_id": "a"}),
        ):
            d = self.root / "auto-build" / name
            d.mkdir(parents=True)
            if payload is not None:
                (d / "state.json").write_text(json.dumps(payload))
        # A ledger with an identity and a contract but no init event
        # cannot be fingerprinted, so it is skipped too.
        self.write_run("auto-build", "no-init", feature="ni", attempt="ni")
        (self.root / "auto-build" / "no-init" / "events.jsonl").write_text("")
        stats = E.ingest_runs(self.db, self.root, project_dir=REPO)
        self.assertEqual((stats.runs_stored, stats.runs_skipped), (0, 4))
        reasons = " | ".join(s.reason for s in stats.skipped)
        for expected in ("no readable state.json", "no attempt_id", "no frozen contract", "init"):
            self.assertIn(expected, reasons)

    def test_an_unmatched_session_identity_is_persisted_and_resolved_later(self) -> None:
        """The row is keyed by the DISCOVERED identity, so a transcript
        ingested after the first scan is not lost — and coverage can
        tell "recorded but not in the store" from "none recorded"."""
        self.write_run("auto-build", "f", feature="f", attempt="a",
                       sessions=(("not-yet-ingested", 1),))
        stats = E.ingest_runs(self.db, self.root, project_dir=REPO)
        self.assertEqual((stats.sessions_recorded, stats.sessions_unresolved,
                          stats.sessions_resolved), (1, 1, 0))
        row = self.db.query_one(f"SELECT record_key FROM {C.TBL_RUN_AGENT}")
        self.assertEqual(row[0], "not-yet-ingested")
        (slot,) = E.list_runs(self.db)[0]["sessions"]
        self.assertEqual(slot["session_id"], "not-yet-ingested")
        self.assertIsNone(slot["session_ref"], "an unmatched identity is recorded, not dropped")
        # The transcript arrives later.
        session_ref = self.db.insert_returning_id(
            "INSERT INTO copilot_session (copilot, session_id, project_path, developer_id, "
            "turn_count, tool_call_count, error_count, started_at) "
            "VALUES (?, 'not-yet-ingested', '/p', 'local', 1, 0, 0, '2026-01-01T00:00:00Z') "
            "RETURNING id", (C.COPILOT_CLAUDE_CODE,))
        self.db.commit()
        second = E.ingest_runs(self.db, self.root, project_dir=REPO)
        self.assertEqual(second.sessions_resolved, 1)
        (slot,) = E.list_runs(self.db)[0]["sessions"]
        self.assertEqual(slot["session_ref"], session_ref)
        self.assertEqual(self.db.query_one(
            f"SELECT COUNT(*) FROM {C.TBL_RUN_AGENT}")[0], 1, "resolved, not duplicated")

    def test_a_session_already_in_the_store_resolves_on_the_first_pass(self) -> None:
        self.write_run("auto-build", "f", feature="f", attempt="a")
        stats = E.ingest_runs(self.db, self.root, project_dir=REPO)
        self.assertEqual((stats.sessions_resolved, stats.sessions_unresolved), (1, 0))
        (slot,) = E.list_runs(self.db)[0]["sessions"]
        self.assertIsNotNone(slot["session_ref"])

    def test_statements_are_unavailable_when_the_base_commit_is_unreachable(self) -> None:
        self.write_run("auto-build", "f", feature="f", attempt="a", base="0" * 40)
        stats = E.ingest_runs(self.db, self.root, project_dir=REPO)
        self.assertEqual(stats.statements_recovered, 0)
        self.assertEqual(stats.statements_unavailable, 2)
        rows = self.db.query(f"SELECT statement FROM {C.TBL_RUN_EXPECTATION}")
        self.assertEqual(len(rows), 2)
        for (statement,) in rows:
            self.assertIsNone(statement, "current text must never be substituted")
        for expectation in E.list_runs(self.db)[0]["expectations"]:
            self.assertEqual(expectation["statement_source"], C.STATEMENT_SOURCE_UNAVAILABLE)


@unittest.skipUnless(
    (REAL_LEDGER_ROOT / "auto-build").is_dir(),
    ".cct/ is gitignored: the real ledgers exist only on a machine that has run the driver",
)
class TestAgainstTheRealLedgers(RegistryResetTestCase):
    """Confidence against artifacts this code did not author. It cannot
    run in CI — .cct/ is not tracked — so TestIngestPass above carries
    the same assertions over a fixture."""

    def test_every_real_run_is_stored_and_every_statement_verifies(self) -> None:
        db = Database.connect(self.sqlite_dsn())
        apply_ddl(db)
        try:
            stats = E.ingest_runs(db, REAL_LEDGER_ROOT, project_dir=REAL_REPO)
            self.assertGreater(stats.runs_seen, 0)
            # INVARIANTS, not properties of whichever ledgers happen to
            # be on this machine. Asserting "0 unavailable" would fail
            # for an environmental reason — an archived run whose base
            # commit has since been garbage-collected is legitimate.
            #
            # A statement is present exactly when it was hash-verified.
            stored = E.list_runs(db, limit=None)
            for run in stored:
                for expectation in run["expectations"]:
                    self.assertIn(expectation["statement_source"], C.STATEMENT_SOURCES)
                    self.assertEqual(
                        expectation["statement"] is not None,
                        expectation["statement_source"] == C.STATEMENT_SOURCE_RECOVERED,
                        "text and provenance must agree",
                    )
                # Every stored run carries a fingerprint, and a run with
                # results is exactly a run that reached the landing gate.
                self.assertTrue(run["run_fingerprint"])
                has_results = any(e["results"] for e in run["expectations"])
                self.assertEqual(
                    has_results, run["evaluated_at"] is not None,
                    "verifier_gate is journalled only after an all-green gate",
                )
            # And a skip, if any, always carries its reason.
            for skip in stats.skipped:
                self.assertTrue(skip.reason, skip.path)
        finally:
            db.close()




class TestHarnessAttribution(LedgerFixture):
    """A4b at RUN grain (#371 A5 FR-13): a run counts in a harness row
    only when every session it discovered is linked AND all of them
    fall in that row. Anything else is excluded and counted at the top
    level, because an excluded run belongs to no row."""

    def _session(self, session_id: str, cli_version: str | None, *, mixed=0) -> int:
        ref = self.db.insert_returning_id(
            "INSERT INTO copilot_session (copilot, session_id, project_path, developer_id, "
            "turn_count, tool_call_count, error_count, started_at, cli_version, harness_mixed) "
            "VALUES (?, ?, '/p', 'local', 12, 2, 0, '2026-02-02T00:00:00Z', ?, ?) RETURNING id",
            (C.COPILOT_CLAUDE_CODE, session_id, cli_version, mixed),
        )
        self.db.commit()
        return int(ref)

    def _aggregate(self):
        from session_analytics.api.dashboard import harness_aggregates

        return harness_aggregates(self.db, by="cli_version")

    def _row(self, agg, value):
        return next(r for r in agg["rows"] if r["value"] == value)

    def test_a_run_whose_sessions_agree_is_attributed_once(self) -> None:
        self._session("s-a", "2.1.1")
        self._session("s-b", "2.1.1")
        self.write_run("auto-build", "f", feature="f", attempt="a",
                       sessions=(("s-a", 1), ("s-b", 2)))
        E.ingest_runs(self.db, self.root, project_dir=REPO)
        agg = self._aggregate()
        row = self._row(agg, "2.1.1")
        self.assertEqual(row["runs_with_expectations"], 1)
        self.assertEqual((row["expectations_met"], row["expectations_evaluated"]), (2, 2))
        self.assertEqual(row["expectation_rate"], 1.0)
        self.assertEqual(agg["runs_spanning_groups"], 0)
        self.assertEqual(agg["runs_with_unmatched_sessions"], 0)

    def test_a_run_with_zero_discovered_sessions_is_unattributable(self) -> None:
        """NOT vacuously attributable: "all its sessions agree" is
        trivially true of an empty set, which would otherwise drop a
        sessionless run into whichever row came first."""
        self._session("elsewhere", "2.1.1")
        self.write_run("auto-build", "f", feature="f", attempt="a", sessions=())
        E.ingest_runs(self.db, self.root, project_dir=REPO)
        agg = self._aggregate()
        self.assertEqual(agg["runs_with_unmatched_sessions"], 1)
        self.assertEqual(agg["runs_spanning_groups"], 0)
        for row in agg["rows"]:
            self.assertEqual(row["runs_with_expectations"], 0, row["value"])
            self.assertEqual(row["expectations_evaluated"], 0, row["value"])
            self.assertIsNone(row["expectation_rate"], row["value"])

    def test_a_run_spanning_two_harness_rows_is_excluded_and_counted(self) -> None:
        self._session("s-old", "2.1.1")
        self._session("s-new", "2.9.9")
        self.write_run("auto-build", "f", feature="f", attempt="a",
                       sessions=(("s-old", 1), ("s-new", 2)))
        E.ingest_runs(self.db, self.root, project_dir=REPO)
        agg = self._aggregate()
        self.assertEqual(agg["runs_spanning_groups"], 1)
        self.assertEqual(agg["runs_with_unmatched_sessions"], 0)
        # Counting it in both rows would duplicate one run's outcome.
        for value in ("2.1.1", "2.9.9"):
            self.assertEqual(self._row(agg, value)["runs_with_expectations"], 0)

    def test_a_run_with_an_unlinked_session_is_excluded_separately(self) -> None:
        self._session("s-known", "2.1.1")
        self.write_run("auto-build", "f", feature="f", attempt="a",
                       sessions=(("s-known", 1), ("never-ingested", 2)))
        E.ingest_runs(self.db, self.root, project_dir=REPO)
        agg = self._aggregate()
        self.assertEqual(agg["runs_with_unmatched_sessions"], 1)
        self.assertEqual(agg["runs_spanning_groups"], 0)
        self.assertEqual(self._row(agg, "2.1.1")["runs_with_expectations"], 0)

    def test_session_coverage_counts_distinct_sessions_not_association_rows(self) -> None:
        """Repeated runs over the same session must not inflate a row's
        session coverage."""
        self._session("shared", "2.1.1")
        for i in range(3):
            self.write_run("auto-build", f"f{i}", feature=f"f{i}", attempt=f"a{i}",
                           sessions=(("shared", 1),), init_ts=f"2026-03-0{i + 1}T00:00:00Z")
        E.ingest_runs(self.db, self.root, project_dir=REPO)
        row = self._row(self._aggregate(), "2.1.1")
        self.assertEqual(row["runs_with_expectations"], 3)
        self.assertEqual(
            self.db.query_one(f"SELECT COUNT(*) FROM {C.TBL_RUN_AGENT}")[0], 3,
            "three association rows exist",
        )
        self.assertEqual(row["sessions_with_expectations"], 1, "but only one distinct session")

    def test_unknown_and_unevaluated_are_in_neither_side_of_the_rate(self) -> None:
        self._session("s", "2.1.1")
        # One run that reached the gate, one that did not (unevaluated).
        self.write_run("auto-build", "gated", feature="gated", attempt="g",
                       sessions=(("s", 1),))
        self.write_run("auto-build", "ungated", feature="ungated", attempt="u",
                       sessions=(("s", 1),), results=False, gate=False,
                       init_ts="2026-04-04T00:00:00Z")
        E.ingest_runs(self.db, self.root, project_dir=REPO)
        # Turn one stored result into an `unknown` the way a bound does.
        first_id, attributes_json = self.db.query_one(
            f"SELECT id, attributes_json FROM {C.TBL_OBSERVATION} "
            f"WHERE {CARRIED} ORDER BY id LIMIT 1")
        attributes = json.loads(attributes_json)
        attributes[C.AB_OBS_ATTR_DETAIL] = "hit its 900s bound"
        self.db.execute(
            f"UPDATE {C.TBL_OBSERVATION} SET state = ?, value_type = ?, value_bool = 0, "
            "attributes_json = ? WHERE id = ?",
            (C.EXPECTATION_UNKNOWN, C.OBS_VALUE_BOOL, json.dumps(attributes), first_id))
        self.db.commit()
        row = self._row(self._aggregate(), "2.1.1")
        self.assertEqual(row["runs_with_expectations"], 2)
        self.assertEqual(row["expectations_unknown"], 1)
        self.assertEqual(row["expectations_unevaluated"], 2)   # the ungated run's two FRs
        self.assertEqual((row["expectations_met"], row["expectations_evaluated"]), (1, 1))
        # met/evaluated over met+not_met only: the unknown and the two
        # unevaluated are in neither the numerator nor the denominator.
        self.assertEqual(row["expectation_rate"], 1.0)

    def test_the_rate_is_null_never_zero_without_an_evaluated_expectation(self) -> None:
        self._session("s", "2.1.1")
        self.write_run("auto-build", "f", feature="f", attempt="a",
                       sessions=(("s", 1),), results=False, gate=False)
        E.ingest_runs(self.db, self.root, project_dir=REPO)
        row = self._row(self._aggregate(), "2.1.1")
        self.assertEqual(row["runs_with_expectations"], 1)
        self.assertEqual(row["expectations_unevaluated"], 2)
        self.assertEqual(row["expectations_evaluated"], 0)
        self.assertIsNone(row["expectation_rate"], "0.0 would claim every expectation failed")

    def test_a_mixed_session_run_lands_in_the_mixed_row_not_a_version(self) -> None:
        self._session("s-mixed", "2.1.1", mixed=1)
        self.write_run("auto-build", "f", feature="f", attempt="a", sessions=(("s-mixed", 1),))
        E.ingest_runs(self.db, self.root, project_dir=REPO)
        agg = self._aggregate()
        mixed = next(r for r in agg["rows"] if r["kind"] == C.HARNESS_GROUP_MIXED)
        self.assertEqual(mixed["runs_with_expectations"], 1)
        self.assertEqual(agg["runs_with_unmatched_sessions"], 0)


class TestUncappedInternalPath(LedgerFixture):
    """The aggregate is defined over EVERY stored run. A cap there would
    drop later runs out of the row totals and out of the exclusion
    counters alike, so the loss would not even read as missing
    coverage."""

    def test_the_aggregate_sees_runs_a_capped_call_would_hide(self) -> None:
        from session_analytics.api.dashboard import harness_aggregates

        self._sref = self.db.insert_returning_id(
            "INSERT INTO copilot_session (copilot, session_id, project_path, developer_id, "
            "turn_count, tool_call_count, error_count, started_at, cli_version, harness_mixed) "
            "VALUES (?, 's-cap', '/p', 'local', 9, 1, 0, '2026-05-05T00:00:00Z', '2.4.4', 0) "
            "RETURNING id", (C.COPILOT_CLAUDE_CODE,))
        self.db.commit()
        runs = 5
        for i in range(runs):
            self.write_run("auto-build", f"f{i}", feature=f"f{i}", attempt=f"a{i}",
                           sessions=(("s-cap", 1),), init_ts=f"2026-05-0{i + 1}T00:00:00Z")
        E.ingest_runs(self.db, self.root, project_dir=REPO)

        # A capped call really does hide runs …
        self.assertEqual(len(E.list_runs(self.db, limit=2)), 2)
        # … while the uncapped one the aggregate uses sees them all.
        self.assertEqual(len(E.list_runs(self.db, limit=None)), runs)

        row = next(r for r in harness_aggregates(self.db, by="cli_version")["rows"]
                   if r["value"] == "2.4.4")
        self.assertEqual(row["runs_with_expectations"], runs,
                         "every stored run must reach the aggregate")
        self.assertEqual(row["expectations_evaluated"], runs * 2)


class TestResultFreshness(LedgerFixture):
    """Results are keyed by position, so a pass that sees fewer
    verifiers must not leave the surplus behind: `roll_up` reads every
    stored row, and one stale `not_met` turns a met requirement into a
    failure."""

    def _write_results(self, ledger, verifier_count):
        (ledger / "verification-results.json").write_text(json.dumps({
            "schema_version": 1, "green": True,
            "frs": {"FR-1": {"green": True, "verifiers": [
                {"fr": "FR-1", "kind": "deterministic", "verifier": f"v{i}",
                 "green": i == 0, "detail": "exit 0" if i == 0 else "exit 1"}
                for i in range(verifier_count)]}},
        }))

    def test_a_later_pass_with_fewer_verifiers_removes_the_surplus(self) -> None:
        ledger = self.write_run("auto-build", "f", feature="f", attempt="a", frs=("FR-1",))
        self._write_results(ledger, 3)
        E.ingest_runs(self.db, self.root, project_dir=REPO)
        self.assertEqual(self.db.query_one(
            f"SELECT COUNT(*) FROM {C.TBL_OBSERVATION}")[0], 3)

        self._write_results(ledger, 1)
        E.ingest_runs(self.db, self.root, project_dir=REPO)
        states = [r[0] for r in self.db.query(
            f"SELECT state FROM {C.TBL_OBSERVATION} WHERE {CARRIED} ORDER BY ordinal")]
        self.assertEqual(states, [C.EXPECTATION_MET], "the surplus rows must be gone")
        self.assertEqual(E.roll_up(states), C.EXPECTATION_MET,
                         "a stale not_met would report a met requirement as failed")
        self.assertEqual(
            E.list_runs(self.db)[0]["expectations"][0]["verifier_count"], len(states),
            "verifier_count must agree with the rows that exist")


class TestStatementDurability(LedgerFixture):
    """A recovered statement is the durable record this table exists to
    keep: it must survive a later recovery failing."""

    STATEMENT = "the system MUST record what a run was required to achieve"

    def _prepare(self, *, attempt):
        repo, sha = _spec_repo("feat", {"FR-1": self.STATEMENT})
        ledger = self.write_run("auto-build", "feat", feature="feat", attempt=attempt,
                                frs=("FR-1",), base=sha)
        state = json.loads((ledger / "state.json").read_text())
        state["preflight"]["contract"]["verifiers"]["set"][0]["statement_sha"] = \
            E.statement_sha("FR-1", self.STATEMENT)
        (ledger / "state.json").write_text(json.dumps(state))
        return repo

    def _stored(self):
        (expectation,) = E.list_runs(self.db)[0]["expectations"]
        return expectation["statement"], expectation["statement_source"]

    def test_a_later_unavailable_recovery_never_erases_a_recovered_statement(self) -> None:
        """The LEDGER is unchanged — only recovery fails. That is what a
        garbage-collected base commit, a wrong --project-dir or a missing
        parser all look like. (Editing `branch_base_ref` would instead
        change the run fingerprint, and the pass would correctly refuse
        it as a different run.)"""
        repo = self._prepare(attempt="dur")
        first = E.ingest_runs(self.db, self.root, project_dir=repo)
        self.assertEqual(first.statements_recovered, 1, "pass 1 must recover the text")
        stored = self._stored()
        self.assertEqual(stored, (self.STATEMENT, C.STATEMENT_SOURCE_RECOVERED))

        # Pass 2 from a directory that is not the project: recovery
        # cannot succeed, and the stored text must survive it.
        elsewhere = Path(tempfile.mkdtemp(prefix="cct-sa-not-a-repo-"))
        second = E.ingest_runs(self.db, self.root, project_dir=elsewhere)
        self.assertEqual(self._stored(), stored,
                         "the recovered statement must be byte-identical after a failed rescan")
        self.assertEqual(second.statements_unavailable, 0)
        self.assertEqual(second.statements_recovered, 1, "still held, not lost")

    def test_an_unavailable_statement_is_promoted_when_recovery_later_succeeds(self) -> None:
        repo = self._prepare(attempt="promote")
        elsewhere = Path(tempfile.mkdtemp(prefix="cct-sa-not-a-repo-"))
        E.ingest_runs(self.db, self.root, project_dir=elsewhere)
        self.assertEqual(self._stored(), (None, C.STATEMENT_SOURCE_UNAVAILABLE))
        # The same ledger, now scanned from the real project.
        E.ingest_runs(self.db, self.root, project_dir=repo)
        self.assertEqual(self._stored(), (self.STATEMENT, C.STATEMENT_SOURCE_RECOVERED))


class TestRescanCost(LedgerFixture):
    """Recovery shells out per run; a rescan must not pay that again for
    runs whose statements are already held."""

    def test_a_fully_recovered_run_is_not_re_recovered(self) -> None:
        statement = "the pass MUST not re-read what it already holds"
        repo, sha = _spec_repo("feat", {"FR-1": statement})
        ledger = self.write_run("auto-build", "feat", feature="feat", attempt="rescan",
                                frs=("FR-1",), base=sha)
        state = json.loads((ledger / "state.json").read_text())
        state["preflight"]["contract"]["verifiers"]["set"][0]["statement_sha"] = \
            E.statement_sha("FR-1", statement)
        (ledger / "state.json").write_text(json.dumps(state))

        first = E.ingest_runs(self.db, self.root, project_dir=repo)
        self.assertEqual(first.statements_recovered, 1)
        stored = self.db.query_one(f"SELECT statement FROM {C.TBL_RUN_EXPECTATION}")

        calls = []
        real = E.recover_statements
        E.recover_statements = lambda *a, **k: (calls.append(a), real(*a, **k))[1]
        try:
            second = E.ingest_runs(self.db, self.root, project_dir=repo)
        finally:
            E.recover_statements = real
        self.assertEqual(calls, [], "a fully recovered run must not re-shell out")
        self.assertEqual(
            self.db.query_one(f"SELECT statement FROM {C.TBL_RUN_EXPECTATION}"), stored)
        self.assertEqual(second.statements_recovered, 1, "still counted as held")
        self.assertEqual(second.statements_unavailable, 0)


def _tool_payload(result):
    """The object a FastMCP tool returned, whichever shape the SDK hands
    back (structured content, or a JSON text block)."""
    if isinstance(result, tuple):
        result = result[1] if len(result) > 1 and isinstance(result[1], (list, dict)) else result[0]
    if isinstance(result, dict) and "result" in result:
        return result["result"]
    if isinstance(result, list) and result and hasattr(result[0], "text"):
        return json.loads(result[0].text)
    return result


class TestReadSurfaceContract(LedgerFixture):
    """FR-12/FR-14: the HTTP and MCP surfaces must expose and FORWARD
    every parameter. A2 shipped an MCP wrapper that silently dropped its
    filters at exactly this boundary."""

    def setUp(self) -> None:
        super().setUp()
        self.db.execute(
            "INSERT INTO copilot_session (copilot, session_id, project_path, developer_id, "
            "turn_count, tool_call_count, error_count, started_at, cli_version, harness_mixed) "
            "VALUES (?, 'sess-tiny-001-x', '/p', 'local', 3, 0, 0, "
            "'2026-07-07T00:00:00Z', '2.0.0', 0)", (C.COPILOT_CLAUDE_CODE,))
        self.db.commit()
        # One gated run and one that never reached the landing gate.
        self.write_run("auto-build", "alpha", feature="alpha", attempt="a1")
        self.write_run("auto-build", "beta", feature="beta", attempt="b1",
                       results=False, gate=False, init_ts="2026-07-02T00:00:00Z")
        E.ingest_runs(self.db, self.root, project_dir=REPO)
        self.db.close()

    def _client(self):
        from fastapi.testclient import TestClient

        from session_analytics._register import unregister_all_for_tests
        from session_analytics.api.server import create_app

        # create_app runs register_all itself; the fixture already
        # registered the adapter, so clear the registry first.
        unregister_all_for_tests()
        # #103: an allowlisted Host — TestClient defaults to `testserver`,
        # which the Host guard correctly rejects.
        return TestClient(create_app(self.dsn), base_url="http://127.0.0.1:8765")

    def test_http_filters_limit_and_null_not_zero(self) -> None:
        if importlib.util.find_spec("fastapi") is None:
            self.skipTest("fastapi not installed")
        c = self._client()
        body = c.get("/api/expectations").json()
        self.assertEqual(len(body["runs"]), 2)
        # feature_id narrows …
        alpha = c.get("/api/expectations", params={"feature_id": "alpha"}).json()["runs"]
        self.assertEqual([r["feature_id"] for r in alpha], ["alpha"])
        # … attempt_id narrows …
        beta = c.get("/api/expectations", params={"attempt_id": "b1"}).json()["runs"]
        self.assertEqual([r["attempt_id"] for r in beta], ["b1"])
        # … an unknown value is empty, not everything.
        self.assertEqual(
            c.get("/api/expectations", params={"feature_id": "nope"}).json()["runs"], [])
        # … and limit actually limits.
        self.assertEqual(len(c.get("/api/expectations", params={"limit": 1}).json()["runs"]), 1)
        # The gated run has a rate; the ungated one is null, NEVER 0.
        rate_by_feature = {r["feature_id"]: r["rate"] for r in body["runs"]}
        self.assertEqual(rate_by_feature["alpha"], 1.0)
        self.assertIsNone(rate_by_feature["beta"], "0.0 would claim every expectation failed")
        ungated = next(r for r in body["runs"] if r["feature_id"] == "beta")
        self.assertEqual(ungated["expectations_unevaluated"], 2)
        self.assertEqual(ungated["expectations_evaluated"], 0)
        self.assertIsNone(ungated["evaluated_at"], "no verifier_gate event on a failed run")
        # The statement and its provenance reach the client.
        gated = next(r for r in body["runs"] if r["feature_id"] == "alpha")
        self.assertIn(gated["expectations"][0]["statement_source"], C.STATEMENT_SOURCES)
        self.assertEqual(gated["expectations"][0]["state"], C.EXPECTATION_MET)

    def test_mcp_wrapper_exposes_and_forwards_every_parameter(self) -> None:
        import asyncio

        try:
            from session_analytics.mcp.server import build_server

            server = build_server(self.dsn)
        except ImportError:
            self.skipTest("mcp SDK not installed")
        tool = next(
            t for t in asyncio.run(server.list_tools()) if t.name == "list_expectations"
        )
        props = set(tool.inputSchema.get("properties", {}))
        for name in ("feature_id", "attempt_id", "limit"):
            self.assertIn(name, props, f"{name} missing from the registered MCP schema")
        # And each one reaches the query.
        every = _tool_payload(asyncio.run(server.call_tool("list_expectations", {})))
        self.assertEqual(len(every["runs"]), 2)
        one = _tool_payload(
            asyncio.run(server.call_tool("list_expectations", {"feature_id": "alpha"})))
        self.assertEqual([r["feature_id"] for r in one["runs"]], ["alpha"])
        capped = _tool_payload(asyncio.run(server.call_tool("list_expectations", {"limit": 1})))
        self.assertEqual(len(capped["runs"]), 1)
        missing = _tool_payload(
            asyncio.run(server.call_tool("list_expectations", {"attempt_id": "nope"})))
        self.assertEqual(missing["runs"], [])

    def test_run_detail_is_enriched_live_and_none_for_a_never_ingested_run(self) -> None:
        from session_analytics.api import auto_build as ab
        from session_analytics.config import AutoBuildConfig
        from session_analytics.relational.db import Database

        db = Database.connect(self.dsn)
        cfg = AutoBuildConfig(ledger_root=str(self.root), active_window_seconds=3600, evidence_max_bytes=4096)
        try:
            detail = ab.run_detail(db, cfg, "a1")
            self.assertIsNotNone(detail)
            self.assertIsNotNone(detail["expectations"], "a stored run must be enriched")
            self.assertEqual(detail["expectations"]["expectations_met"], 2)
            self.assertEqual(
                detail["expectations"]["expectations"][0]["state"], C.EXPECTATION_MET)
            # A run whose ledger exists but which was never ingested:
            # `expectations` is None, and that means exactly that.
            self.write_run("auto-build", "gamma", feature="gamma", attempt="g1",
                           init_ts="2026-07-03T00:00:00Z")
            self.assertIsNone(ab.run_detail(db, cfg, "g1")["expectations"])
        finally:
            db.close()


class TestCarriedObservationIdentity(LedgerFixture):
    """Feedback on an observation names its row id, so a rescan must leave
    the id of every observation the run still carries where it was."""

    def _write(self, ledger, count):
        TestResultFreshness._write_results(self, ledger, count)

    def _carried(self) -> list[tuple[int, int]]:
        return [(int(o), int(i)) for i, o in self.db.query(
            f"SELECT id, ordinal FROM {C.TBL_OBSERVATION} WHERE {CARRIED} ORDER BY ordinal")]

    def _target(self, row_id: int) -> EntityRef:
        return EntityRef(ENTITY_OBSERVATION, C.SOURCE_AUTO_BUILD, str(row_id))

    def _rescan(self) -> None:
        E.ingest_runs(self.db, self.root, project_dir=REPO)

    def setUp(self) -> None:
        super().setUp()
        self.ledger = self.write_run("auto-build", "f", feature="f", attempt="a", frs=("FR-1",))
        self._write(self.ledger, 2)
        self._rescan()
        self.first = dict(self._carried())
        fb.add_feedback_record(self.db, Feedback(
            self._target(self.first[0]), "note", "this verifier is flaky", "human", "gosha"))
        self.db.commit()

    def _feedback(self, ordinal: int) -> list[str]:
        return [f.value for f in fb.list_feedback_for(self.db, self._target(self.first[ordinal]))]

    def test_the_ids_are_stable_across_three_rescans_of_an_unchanged_ledger(self) -> None:
        for _ in range(3):
            self._rescan()
            self.assertEqual(dict(self._carried()), self.first)
        self.assertEqual(self._feedback(0), ["this verifier is flaky"])

    def test_feedback_survives_a_ledger_that_gained_a_result(self) -> None:
        self._write(self.ledger, 3)
        self._rescan()
        after = dict(self._carried())
        self.assertEqual({o: i for o, i in after.items() if o in self.first}, self.first)
        self.assertEqual(len(after), 3)
        self.assertEqual(self._feedback(0), ["this verifier is flaky"])
        self.assertEqual(self._feedback(1), [])

    def test_the_observation_of_a_changed_result_is_updated_in_place(self) -> None:
        self._write(self.ledger, 2)
        (self.ledger / "verification-results.json").write_text(json.dumps({
            "schema_version": 1, "green": True,
            "frs": {"FR-1": {"green": True, "verifiers": [
                {"fr": "FR-1", "kind": "deterministic", "verifier": "v0", "green": False,
                 "detail": "exit 1"},
                {"fr": "FR-1", "kind": "deterministic", "verifier": "v1", "green": False,
                 "detail": "exit 1"}]}},
        }))
        self._rescan()
        self.assertEqual(dict(self._carried()), self.first)
        self.assertEqual([r[0] for r in self.db.query(
            f"SELECT state FROM {C.TBL_OBSERVATION} WHERE {CARRIED} ORDER BY ordinal")],
            [C.EXPECTATION_NOT_MET, C.EXPECTATION_NOT_MET])

    def test_a_removed_observation_resolves_as_no_target_and_nothing_raises(self) -> None:
        self._write(self.ledger, 1)
        self._rescan()
        self.assertEqual(dict(self._carried()), {0: self.first[0]})
        gone = self._target(self.first[1])
        self.assertEqual(self._feedback(0), ["this verifier is flaky"])
        self.assertEqual(fb.list_feedback_for(self.db, gone), [])
        with self.assertRaises(fb.UnknownTargetError):
            fb.add_feedback_record(self.db, Feedback(gone, "note", "x", "human", "gosha"))
        self.assertEqual(self.db.query_one(f"SELECT COUNT(*) FROM {C.TBL_FEEDBACK}")[0], 1)

    def test_the_removed_observations_own_feedback_stays_and_lists_without_raising(self) -> None:
        fb.add_feedback_record(self.db, Feedback(
            self._target(self.first[1]), "note", "about the second", "human", "gosha"))
        self.db.commit()
        self._write(self.ledger, 1)
        self._rescan()
        self.assertEqual(self._feedback(1), ["about the second"])
        self.assertEqual(self._feedback(0), ["this verifier is flaky"])

    def test_the_ids_of_unchanged_observations_survive_a_removal_and_a_regrowth(self) -> None:
        self._write(self.ledger, 1)
        self._rescan()
        self._write(self.ledger, 2)
        self._rescan()
        regrown = dict(self._carried())
        self.assertEqual(regrown[0], self.first[0])
        self.assertNotEqual(regrown[1], self.first[1], "an id is never reused for another row")


class TestFeedbackFollowsTheObservationNotItsPosition(LedgerFixture):
    """A result added to one requirement shifts every later position in the
    run's flat observation list; feedback on a later result must stay on it."""

    def _write(self, ledger, per_fr: dict[str, list[str]]) -> None:
        (ledger / "verification-results.json").write_text(json.dumps({
            "schema_version": 1, "green": True,
            "frs": {fr: {"green": True, "verifiers": [
                {"fr": fr, "kind": "deterministic", "verifier": name, "green": True, "detail": "exit 0"}
                for name in names]} for fr, names in per_fr.items()}}))

    def _id_of(self, fr: str, verifier: str) -> int:
        for row_id, attributes in self.db.query(
                f"SELECT id, attributes_json FROM {C.TBL_OBSERVATION} WHERE {CARRIED} "
                "AND expectation_id = ?", (fr,)):
            if json.loads(attributes)[C.AB_OBS_ATTR_VERIFIER] == verifier:
                return int(row_id)
        raise AssertionError((fr, verifier))

    def _on(self, row_id: int) -> list[str]:
        return [f.value for f in fb.list_feedback_for(
            self.db, EntityRef(ENTITY_OBSERVATION, C.SOURCE_AUTO_BUILD, str(row_id)))]

    def _order(self) -> list[tuple[str, str]]:
        return [(r[0], json.loads(r[1])[C.AB_OBS_ATTR_VERIFIER]) for r in self.db.query(
            f"SELECT expectation_id, attributes_json FROM {C.TBL_OBSERVATION} WHERE {CARRIED} "
            "ORDER BY ordinal")]

    def setUp(self) -> None:
        super().setUp()
        self.ledger = self.write_run("auto-build", "f", feature="f", attempt="a", frs=("FR-1", "FR-2"))
        self._write(self.ledger, {"FR-1": ["v1a"], "FR-2": ["v2a"]})
        E.ingest_runs(self.db, self.root, project_dir=REPO)
        self.v2a = self._id_of("FR-2", "v2a")
        fb.add_feedback_record(self.db, Feedback(
            EntityRef(ENTITY_OBSERVATION, C.SOURCE_AUTO_BUILD, str(self.v2a)),
            "note", "about v2a", "human", "gosha"))
        self.db.commit()

    def _rescan(self, per_fr) -> None:
        self._write(self.ledger, per_fr)
        E.ingest_runs(self.db, self.root, project_dir=REPO)
        run_key = self.db.query_one(f"SELECT run_key FROM {C.TBL_RUN}")[0]
        stored = run_store.load_run(self.db, (C.SOURCE_AUTO_BUILD, run_key))
        self.assertEqual([o.expectation_id for o in stored.observations],
                         [fr for fr, _ in self._order()])

    def test_a_result_added_to_an_earlier_requirement_does_not_move_the_feedback(self) -> None:
        self._rescan({"FR-1": ["v1a", "v1b"], "FR-2": ["v2a"]})
        self.assertEqual(self._id_of("FR-2", "v2a"), self.v2a)
        self.assertEqual(self._on(self.v2a), ["about v2a"])
        self.assertEqual(self._on(self._id_of("FR-1", "v1b")), [])
        self.assertEqual(self._order(), [("FR-1", "v1a"), ("FR-1", "v1b"), ("FR-2", "v2a")])

    def test_a_result_removed_from_the_middle_keeps_the_later_one(self) -> None:
        self._rescan({"FR-1": ["v1a", "v1b"], "FR-2": ["v2a"]})
        self._rescan({"FR-1": ["v1b"], "FR-2": ["v2a"]})
        self.assertEqual(self._on(self.v2a), ["about v2a"])
        self.assertEqual(self._order(), [("FR-1", "v1b"), ("FR-2", "v2a")])

    def test_results_reordered_within_one_requirement_keep_their_own_feedback(self) -> None:
        self._rescan({"FR-1": ["v1a"], "FR-2": ["v2a", "v2b"]})
        v2b = self._id_of("FR-2", "v2b")
        fb.add_feedback_record(self.db, Feedback(
            EntityRef(ENTITY_OBSERVATION, C.SOURCE_AUTO_BUILD, str(v2b)), "note", "about v2b", "human", "g"))
        self.db.commit()
        # The verifier is part of the identity, so each row follows its verifier through the reorder.
        self._rescan({"FR-1": ["v1a"], "FR-2": ["v2b", "v2a"]})
        self.assertEqual(self._on(self.v2a), ["about v2a"])
        self.assertEqual(self._on(v2b), ["about v2b"])
        self.assertEqual(self._order()[1:], [("FR-2", "v2b"), ("FR-2", "v2a")])

    def _feedback_on(self, fr: str, verifier: str, text: str) -> int:
        row_id = self._id_of(fr, verifier)
        fb.add_feedback_record(self.db, Feedback(
            EntityRef(ENTITY_OBSERVATION, C.SOURCE_AUTO_BUILD, str(row_id)), "note", text, "human", "g"))
        self.db.commit()
        return row_id

    def test_within_one_requirement_feedback_follows_the_verifier(self) -> None:
        self._rescan({"FR-1": ["v1a", "v1b"], "FR-2": ["v2a"]})
        v1a = self._feedback_on("FR-1", "v1a", "about v1a")
        v1b = self._feedback_on("FR-1", "v1b", "about v1b")
        self._rescan({"FR-1": ["v1b"], "FR-2": ["v2a"]})
        self.assertEqual(self._id_of("FR-1", "v1b"), v1b)
        self.assertEqual(self._on(v1b), ["about v1b"])
        self.assertEqual(self._order()[0], ("FR-1", "v1b"))
        # v1a's feedback is orphaned: still listed by its key, naming no live observation.
        self.assertEqual(self._on(v1a), ["about v1a"])
        self.assertIsNone(self.db.query_one(f"SELECT 1 FROM {C.TBL_OBSERVATION} WHERE id = ?", (v1a,)))
        self._rescan({"FR-1": ["v1b", "v1c"], "FR-2": ["v2a"]})
        v1c = self._id_of("FR-1", "v1c")
        self.assertNotIn(v1c, (v1a, v1b))
        self.assertEqual((self._on(v1c), self._on(v1b), self._on(v1a)),
                         ([], ["about v1b"], ["about v1a"]))

    def test_results_with_the_same_verifier_fall_back_to_their_order(self) -> None:
        self._rescan({"FR-1": ["same", "same"], "FR-2": ["v2a"]})
        first = [r[0] for r in self.db.query(
            f"SELECT id FROM {C.TBL_OBSERVATION} WHERE {CARRIED} AND expectation_id = 'FR-1' ORDER BY ordinal")]
        self._rescan({"FR-1": ["same", "same"], "FR-2": ["v2a"]})
        again = [r[0] for r in self.db.query(
            f"SELECT id FROM {C.TBL_OBSERVATION} WHERE {CARRIED} AND expectation_id = 'FR-1' ORDER BY ordinal")]
        self.assertEqual(again, first)
        self._rescan({"FR-1": ["same"], "FR-2": ["v2a"]})
        (kept,) = [r[0] for r in self.db.query(
            f"SELECT id FROM {C.TBL_OBSERVATION} WHERE {CARRIED} AND expectation_id = 'FR-1'")]
        self.assertEqual(kept, first[0], "of equal siblings the first occurrence keeps the row")

    def test_ids_of_untouched_observations_are_stable_across_three_re_stores(self) -> None:
        v1a = self._id_of("FR-1", "v1a")
        for per_fr in ({"FR-1": ["v1a", "v1b"], "FR-2": ["v2a"]},
                       {"FR-1": ["v1a", "v1b"], "FR-2": ["v2a"]},
                       {"FR-1": ["v1a", "v1b", "v1c"], "FR-2": ["v2a"]}):
            self._rescan(per_fr)
            self.assertEqual((self._id_of("FR-1", "v1a"), self._id_of("FR-2", "v2a")), (v1a, self.v2a))


class TestRescanKeepsTheRecordedPhase(LedgerFixture):
    """A session recorded once keeps the phase it was recorded with: the
    stored phase never changed on a rescan before runs were records."""

    def _sessions(self) -> list[tuple[str, int]]:
        return [(s["session_id"], s["phase_num"]) for s in E.list_runs(self.db)[0]["sessions"]]

    def test_a_session_whose_phase_directory_changes_keeps_its_phase(self) -> None:
        ledger = self.write_run("auto-build", "f", feature="f", attempt="a",
                                sessions=(("sess-tiny-001", 1),))
        E.ingest_runs(self.db, self.root, project_dir=REPO)
        self.assertEqual(self._sessions(), [("sess-tiny-001", 1)])
        (ledger / "phase-1" / "build-result-1.json").rename(ledger / "phase-1" / "moved.json")
        (ledger / "phase-2").mkdir()
        (ledger / "phase-2" / "build-result-1.json").write_text(json.dumps(
            [{"type": "system", "subtype": "init", "session_id": "sess-tiny-001"},
             ]))
        (ledger / "phase-2" / "build-result-2.json").write_text(json.dumps(
            [{"type": "system", "subtype": "init", "session_id": "sess-new-002"}]))
        E.ingest_runs(self.db, self.root, project_dir=REPO)
        self.assertEqual(sorted(self._sessions()), [("sess-new-002", 2), ("sess-tiny-001", 1)])


class TestListRunsToleratesWhatItDidNotWrite(LedgerFixture):
    def _written(self) -> None:
        self.write_run("auto-build", "f", feature="f", attempt="a")
        E.ingest_runs(self.db, self.root, project_dir=REPO)

    def test_a_stored_run_without_the_attributes_is_not_listed_and_nothing_raises(self) -> None:
        self._written()
        run_store.upsert_run(self.db, Run(C.SOURCE_AUTO_BUILD, "foreign", "wf", ()))
        self.db.commit()
        self.assertEqual([r["attempt_id"] for r in E.list_runs(self.db)], ["a"])
        self.assertEqual(len(E.list_runs(self.db, limit=None)), 1)

    def test_each_skipped_run_is_warned_about_once_by_row_id_and_reason_only(self) -> None:
        self._written()
        private = "PRIVATE-CONTENT"
        attributes = {key: private for key in E._RUN_ATTRIBUTES}
        partial = {k: v for k, v in attributes.items() if k != C.AB_ATTR_STATUS}
        target = EntityRef(ENTITY_RUN, C.SOURCE_AUTO_BUILD, private + "-2")
        run_store.upsert_run(self.db, Run(C.SOURCE_AUTO_BUILD, private + "-1", private, (),
                                          attributes=partial))
        run_store.upsert_run(self.db, Run(
            C.SOURCE_AUTO_BUILD, private + "-2", private, (), attributes=attributes,
            expectations=(Expectation(private, "spec"),),
            observations=(Observation(target, C.OBS_VERIFIER_PREFIX + private, True,
                                      Authority.PIPELINE, expectation_id=private),)))
        self.db.commit()
        row = {key: run_id for run_id, key in self.db.query(f"SELECT id, run_key FROM {C.TBL_RUN}")}
        with self.assertLogs("session_analytics.expectations", level="WARNING") as logs:
            listed = E.list_runs(self.db)
        self.assertEqual([r["attempt_id"] for r in listed], ["a"])
        self.assertEqual([r.getMessage() for r in logs.records], [
            f"expectations: the run row {row[private + '-1']} is not listed "
            "(missing attributes: status)",
            f"expectations: the run row {row[private + '-2']} is not listed "
            "(unreadable observation: KeyError)",
        ])

    def test_a_run_whose_observation_lacks_the_attributes_is_not_listed(self) -> None:
        self._written()
        attributes = {key: "x" for key in E._RUN_ATTRIBUTES}
        run_store.upsert_run(self.db, Run(
            C.SOURCE_AUTO_BUILD, "odd", "wf", (), attributes=attributes,
            expectations=(Expectation("FR-1", "spec"),),
            observations=(Observation(EntityRef(ENTITY_RUN, C.SOURCE_AUTO_BUILD, "odd"),
                                      C.OBS_VERIFIER_PREFIX + "x", True, Authority.PIPELINE,
                                      expectation_id="FR-1"),)))
        self.db.commit()
        self.assertEqual([r["attempt_id"] for r in E.list_runs(self.db)], ["a"])


if __name__ == "__main__":
    unittest.main()
