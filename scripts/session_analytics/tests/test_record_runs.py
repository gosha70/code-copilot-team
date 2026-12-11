# Session Analytics stores runs and observations (#583, FR-16, FR-17): the
# run, run_agent, run_subject, run_expectation and observation tables, a
# stored run read back equal to the Run that was stored, an observation
# added after its run on any EntityRef, the ingest pipeline storing the
# Runs a source yields, and the auto-build verdict as a change.verdict
# observation. Every store is a temp SQLite file.

from __future__ import annotations

import dataclasses
import math
import sqlite3
from pathlib import Path
from typing import Any

from agentic_records.model import (
    ENTITY_AGENT_RECORD,
    ENTITY_ARTIFACT,
    ENTITY_OBSERVATION,
    ENTITY_RUN,
    AgentSlot,
    ArtifactRef,
    Authority,
    EntityRef,
    Expectation,
    Feedback,
    ExpectationState,
    HarnessStamp,
    Observation,
    Run,
    Subject,
    Usage,
    ref_of,
)
from agentic_records.protocols import RecordRef
from agentic_records.testing import sample_run

from session_analytics import constants as C
from session_analytics import expectations as E
from session_analytics import feedback as fb
from session_analytics.api import auto_build as AB
from session_analytics.config import ProjectIdRule, ProjectOverride
from session_analytics.ingest import run_guard
from session_analytics.ingest.pipeline import ingest
from session_analytics.registry import register_source
from session_analytics.relational import runs as runs_store
from session_analytics.relational.db import Database, apply_ddl
from session_analytics.sources.auto_build import auto_build_run_key
from session_analytics.tests import test_agent_steps as AS
from session_analytics.tests import test_auto_build_runs as ABT
from session_analytics.tests.test_contract_sources import TempCase, write_events

BIG = 2 ** 60 + 1
VALUES = (True, False, 0, 7, -7, BIG, -BIG, 2 ** 53, 2 ** 53 + 1, 0.0, 1.5, -2.25, "", "0", "x", None)
OPTED_OUT_ID = "opted-out"
TABLES = (C.TBL_RUN, C.TBL_RUN_AGENT, C.TBL_RUN_SUBJECT, C.TBL_RUN_EXPECTATION,
          C.TBL_OBSERVATION)


class DbCase(TempCase):
    def setUp(self) -> None:
        super().setUp()
        self.db = Database.connect(self.dsn)
        apply_ddl(self.db)
        self.addCleanup(self.db.close)

    def count(self, table: str) -> int:
        return int(self.db.query_one(f"SELECT COUNT(*) FROM {table}")[0])


def _same_typed(test: Any, expected: Any, actual: Any) -> None:
    test.assertIs(type(actual), type(expected))
    test.assertEqual(actual, expected)


class TestRunStore(DbCase):
    def test_a_stored_run_reads_back_equal(self) -> None:
        run = sample_run()
        run_id = runs_store.upsert_run(self.db, run)
        self.assertEqual(runs_store.load_run(self.db, run_id), run)

    def test_a_run_is_read_by_row_by_key_or_by_ref(self) -> None:
        run = sample_run()
        run_id = runs_store.upsert_run(self.db, run)
        for how in (run_id, (run.source_id, run.run_key), ref_of(run)):
            with self.subTest(how=how):
                self.assertEqual(runs_store.load_run(self.db, how), run)
        with self.assertRaises(LookupError):
            runs_store.load_run(self.db, ("sample", "no-such-run"))
        with self.assertRaises(LookupError):
            runs_store.load_run(self.db, run_id + 1000)

    def test_agents_subjects_expectations_and_observations_of_every_value_type(self) -> None:
        target = EntityRef(ENTITY_RUN, "src", "k1")
        other = EntityRef(ENTITY_ARTIFACT, "src", "report.md")
        run = Run(
            source_id="src", run_key="k1", workflow="wf",
            agents=(AgentSlot(EntityRef(ENTITY_AGENT_RECORD, "a", "r1"), "producer", 3),
                    AgentSlot(EntityRef(ENTITY_AGENT_RECORD, "a", "r0"), None, 1)),
            subjects=(Subject("ticket", "T-1", "https://example.invalid/1"), Subject("change", "9")),
            expectations=(Expectation("FR-1", "spec", "sha256:" + "a" * 64, None, Authority.HUMAN),
                          Expectation("AC-1", "ticket", None, "text", Authority.PIPELINE)),
            observations=tuple(
                Observation(target if i % 2 else other, f"n{i}", v, Authority.CODE,
                            observed_at=f"2026-12-07T10:00:{i:02d}Z", final=bool(i % 3),
                            expectation_id="FR-1" if i % 4 == 0 else None,
                            state=ExpectationState.MET if i % 5 == 0 else None,
                            evidence=ArtifactRef(kind="log", path="p", bytes=i) if i % 6 == 0 else None,
                            attributes={"i": i, "flag": False, "none": None, "f": 0.5, "s": ""})
                for i, v in enumerate(VALUES)),
            attributes={"zero": 0, "empty": "", "none": None, "false": False},
        )
        run_id = runs_store.upsert_run(self.db, run)
        loaded = runs_store.load_run(self.db, run_id)
        self.assertEqual(loaded, run)
        self.assertEqual([s.seq for s in loaded.agents], [3, 1])  # the run's order, not sorted
        for stored, original in zip(loaded.observations, run.observations):
            with self.subTest(name=original.name):
                _same_typed(self, original.value, stored.value)
        for key in ("zero", "empty", "none", "false"):
            _same_typed(self, run.attributes[key], loaded.attributes[key])

    def test_falsy_nested_fields_keep_their_value_and_type(self) -> None:
        target = EntityRef(ENTITY_RUN, "src", "k")
        full_artifact = ArtifactRef(kind="log", path="p", digest="sha256:" + "0" * 64,
                                    bytes=0, media_type="text/plain")
        run = Run(
            "src", "k", "wf", (),
            harness=HarnessStamp(harness_id="cct", version="1", sha="s", instructions_digest="i",
                                 config_digest="c", cli="claude", cli_version="2", mixed=True),
            usage=Usage(0, 0, 0, 0, 0.0, "credits"),
            artifacts=(full_artifact,),
            observations=(Observation(target, "n", 0, Authority.CODE, evidence=full_artifact),),
            attributes={"none": None, "zero": 0, "false": False, "empty": "", "fzero": 0.0},
        )
        runs_store.upsert_run(self.db, run)
        loaded = runs_store.load_run(self.db, ("src", "k"))
        self.assertEqual(loaded, run)
        self.assertIs(loaded.harness.mixed, True)
        for field in ("tokens_input", "tokens_output", "cache_read_tokens", "cache_write_tokens"):
            with self.subTest(field=field):
                self.assertIs(type(getattr(loaded.usage, field)), int)
                self.assertEqual(getattr(loaded.usage, field), 0)
        self.assertIs(type(loaded.usage.cost), float)
        self.assertEqual(loaded.usage.cost, 0.0)
        self.assertEqual(loaded.usage.cost_unit, "credits")
        for artifact in (loaded.artifacts[0], loaded.observations[0].evidence):
            self.assertEqual(artifact, full_artifact)
            self.assertIs(type(artifact.bytes), int)
        attrs = loaded.attributes
        self.assertIsNone(attrs["none"])
        self.assertIs(type(attrs["zero"]), int)
        self.assertIs(attrs["false"], False)
        self.assertEqual(attrs["empty"], "")
        self.assertIs(type(attrs["fzero"]), float)
        _same_typed(self, 0, loaded.observations[0].value)

    def test_a_value_is_in_exactly_one_column_and_none_is_in_none(self) -> None:
        run = Run("src", "k", "wf", (), observations=tuple(
            Observation(EntityRef(ENTITY_RUN, "src", "k"), f"n{i}", v, Authority.CODE)
            for i, v in enumerate(VALUES)))
        runs_store.upsert_run(self.db, run)
        rows = self.db.query(
            "SELECT value_type, value_bool, value_num, value_text "
            f"FROM {C.TBL_OBSERVATION} ORDER BY id")
        for (value_type, vb, vn, vt), value in zip(rows, VALUES):
            with self.subTest(value=value):
                held = [c for c in (vb, vn, vt) if c is not None]
                self.assertEqual(len(held), 0 if value is None else 1)
                self.assertEqual(value_type, {
                    bool: C.OBS_VALUE_BOOL, int: C.OBS_VALUE_INT, float: C.OBS_VALUE_FLOAT,
                    str: C.OBS_VALUE_STR, type(None): C.OBS_VALUE_NULL}[type(value)])
        large = [r for r in rows if r[0] == C.OBS_VALUE_INT and r[3] is not None]
        self.assertEqual(sorted(int(r[3]) for r in large), sorted([BIG, -BIG, 2 ** 53 + 1]))

    def test_a_non_finite_float_keeps_its_type(self) -> None:
        run = Run("src", "k", "wf", (), observations=(
            Observation(ref_of(Run("src", "k", "wf", ())), "inf", math.inf, Authority.CODE),
            Observation(ref_of(Run("src", "k", "wf", ())), "nan", math.nan, Authority.CODE)))
        runs_store.upsert_run(self.db, run)
        inf, nan = runs_store.load_run(self.db, ("src", "k")).observations
        _same_typed(self, math.inf, inf.value)
        self.assertIsInstance(nan.value, float)
        self.assertTrue(math.isnan(nan.value))

    def test_upserting_twice_leaves_one_row_each(self) -> None:
        run = sample_run()
        first = runs_store.upsert_run(self.db, run)
        counts = {t: self.count(t) for t in TABLES}
        self.assertEqual(counts[C.TBL_RUN], 1)
        self.assertEqual(counts[C.TBL_RUN_AGENT], len(run.agents))
        self.assertEqual(counts[C.TBL_RUN_SUBJECT], len(run.subjects))
        self.assertEqual(counts[C.TBL_RUN_EXPECTATION], len(run.expectations))
        self.assertEqual(counts[C.TBL_OBSERVATION], len(run.observations))
        self.assertEqual(runs_store.upsert_run(self.db, run), first)
        self.assertEqual({t: self.count(t) for t in TABLES}, counts)
        self.assertEqual(runs_store.load_run(self.db, first), run)

    def test_a_second_upsert_replaces_what_the_first_stored(self) -> None:
        run = sample_run()
        run_id = runs_store.upsert_run(self.db, run)
        changed = dataclasses.replace(
            run, agents=run.agents[:1], subjects=(), expectations=run.expectations[1:],
            observations=run.observations[:1], outcome="landed", harness=None, usage=None)
        self.assertEqual(runs_store.upsert_run(self.db, changed), run_id)
        self.assertEqual(runs_store.load_run(self.db, run_id), changed)
        self.assertEqual(self.count(C.TBL_RUN_AGENT), 1)
        self.assertEqual(self.count(C.TBL_RUN_SUBJECT), 0)
        self.assertEqual(self.count(C.TBL_OBSERVATION), 1)

    def test_two_runs_do_not_share_rows(self) -> None:
        run = sample_run()
        other = dataclasses.replace(run, run_key="other", observations=run.observations[:1])
        runs_store.upsert_run(self.db, run)
        runs_store.upsert_run(self.db, other)
        self.assertEqual(runs_store.load_run(self.db, (run.source_id, run.run_key)), run)
        self.assertEqual(runs_store.load_run(self.db, (other.source_id, "other")), other)
        self.assertEqual(self.count(C.TBL_RUN), 2)

    def test_a_run_naming_a_seq_subject_or_expectation_twice_is_refused(self) -> None:
        run = sample_run()
        slot = run.agents[0]
        bad = (
            dataclasses.replace(run, agents=(slot, dataclasses.replace(slot, role="x"))),
            dataclasses.replace(run, subjects=(run.subjects[0], run.subjects[0])),
            dataclasses.replace(run, expectations=(run.expectations[0], run.expectations[0])),
        )
        for case in bad:
            with self.subTest(case=case):
                with self.assertRaises(ValueError):
                    runs_store.upsert_run(self.db, case)
        self.assertEqual(self.count(C.TBL_RUN), 0)

    def test_the_store_itself_refuses_duplicates_and_shared_ordinals(self) -> None:
        run_id = runs_store.upsert_run(self.db, sample_run())
        statements = (
            f"INSERT INTO {C.TBL_RUN_AGENT} (run_ref, seq, record_type, record_source_id, "
            "record_key) VALUES (?, 0, 'agent_record', 's', 'k')",
            f"INSERT INTO {C.TBL_RUN_SUBJECT} (run_ref, type, key) VALUES (?, 'ticket', 'T-1')",
            f"INSERT INTO {C.TBL_OBSERVATION} (run_ref, ordinal, target_type, target_source_id, "
            "target_key, name, value_type, authority, final) "
            "VALUES (?, 0, 'run', 's', 'k', 'n', 'null', 'code', 0)",
        )
        for sql in statements:
            with self.subTest(sql=sql[:40]):
                with self.assertRaises(sqlite3.IntegrityError):
                    self.db.execute(sql, (run_id,))

    def test_session_slots_name_records_that_were_never_ingested(self) -> None:
        run = sample_run()
        runs_store.upsert_run(self.db, run)
        self.assertEqual(self.count("copilot_session"), 0)
        self.assertEqual(runs_store.load_run(self.db, ref_of(run)).agents, run.agents)

    def test_a_run_key_separator_in_the_attempt_id_is_refused(self) -> None:
        key = auto_build_run_key("feat:x", "12-345")
        self.assertEqual(key, "feat:x:12-345")
        self.assertEqual(key.rsplit(":", 1), ["feat:x", "12-345"])  # splits at the last separator
        for feature_id, attempt_id in (("a", "b:c"), ("", "c"), ("a", ""), (None, "c"), ("a", None)):
            with self.subTest(feature_id=feature_id, attempt_id=attempt_id):
                with self.assertRaises(ValueError):
                    auto_build_run_key(feature_id, attempt_id)


class TestObservationAfterRun(DbCase):
    def test_change_merged_on_a_stored_run_and_finding_on_an_artifact(self) -> None:
        run = sample_run()
        run_id = runs_store.upsert_run(self.db, run)
        merged = Observation(ref_of(run), C.OBS_CHANGE_MERGED, True, Authority.HUMAN,
                             observed_at="2026-12-08T09:00:00Z", final=True,
                             attributes={"pr": 42})
        artifact = EntityRef(ENTITY_ARTIFACT, "src", "report.md")
        finding = Observation(artifact, "finding.accepted", "yes", Authority.HUMAN)
        merged_id = runs_store.add_observation(self.db, merged)
        finding_id = runs_store.add_observation(self.db, finding)
        self.assertNotEqual(merged_id, finding_id)
        self.assertEqual(runs_store.observations_for(self.db, ref_of(run), C.OBS_CHANGE_MERGED),
                         [run.observations[1], merged])  # the one the run carried, then this
        self.assertEqual(runs_store.observations_for(self.db, artifact), [finding])
        self.assertEqual(self.count(C.TBL_RUN), 1)  # no run row for the artifact
        self.assertEqual(
            self.db.query_one(f"SELECT run_ref FROM {C.TBL_OBSERVATION} WHERE id = ?", (merged_id,))[0],
            run_id)
        self.assertIsNone(
            self.db.query_one(f"SELECT run_ref FROM {C.TBL_OBSERVATION} WHERE id = ?", (finding_id,))[0])

    def test_an_observation_about_a_run_is_not_one_the_run_carried(self) -> None:
        run = sample_run()
        runs_store.upsert_run(self.db, run)
        later = Observation(ref_of(run), "check.later", 1, Authority.HUMAN)
        runs_store.add_observation(self.db, later)
        self.assertEqual(runs_store.load_run(self.db, ref_of(run)), run)
        self.assertIn(later, runs_store.observations_for(self.db, ref_of(run)))
        for carried in run.observations:
            self.assertIn(carried, runs_store.observations_for(self.db, ref_of(run)))

    def test_a_carried_observation_about_another_entity_stays_with_its_carrier(self) -> None:
        elsewhere = EntityRef(ENTITY_ARTIFACT, "src", "diff.patch")
        carried = Observation(elsewhere, "check.lint", True, Authority.PIPELINE)
        run_a = Run("src", "a", "wf", (), observations=(carried,))
        runs_store.upsert_run(self.db, run_a)
        run_b = Run("src", "b", "wf", ())
        runs_store.upsert_run(self.db, run_b)
        self.assertEqual(runs_store.load_run(self.db, ("src", "a")), run_a)
        self.assertEqual(runs_store.load_run(self.db, ("src", "b")), run_b)
        self.assertEqual(runs_store.observations_for(self.db, elsewhere), [carried])
        # Added about the artifact later: still not part of run a.
        runs_store.add_observation(self.db, Observation(elsewhere, "check.lint", False, Authority.HUMAN))
        self.assertEqual(runs_store.load_run(self.db, ("src", "a")), run_a)
        self.assertEqual(len(runs_store.observations_for(self.db, elsewhere, "check.lint")), 2)

    def test_re_storing_a_run_keeps_what_was_added_and_replaces_what_it_carried(self) -> None:
        run = sample_run()
        runs_store.upsert_run(self.db, run)
        later = Observation(ref_of(run), C.OBS_CHANGE_MERGED, True, Authority.HUMAN)
        runs_store.add_observation(self.db, later)
        shorter = dataclasses.replace(run, observations=run.observations[:1])
        runs_store.upsert_run(self.db, shorter)
        self.assertEqual(runs_store.load_run(self.db, ref_of(run)), shorter)
        self.assertEqual(runs_store.observations_for(self.db, ref_of(run), C.OBS_CHANGE_MERGED),
                         [later])

    def test_an_observation_added_before_its_run_is_stored_finds_the_run(self) -> None:
        run = sample_run()
        early = Observation(ref_of(run), C.OBS_CHANGE_MERGED, True, Authority.HUMAN)
        obs_id = runs_store.add_observation(self.db, early)
        self.assertIsNone(
            self.db.query_one(f"SELECT run_ref FROM {C.TBL_OBSERVATION} WHERE id = ?", (obs_id,))[0])
        run_id = runs_store.upsert_run(self.db, run)
        self.assertEqual(
            self.db.query_one(f"SELECT run_ref FROM {C.TBL_OBSERVATION} WHERE id = ?", (obs_id,))[0],
            run_id)
        self.assertEqual(runs_store.load_run(self.db, run_id), run)

    def test_delete_removes_only_what_was_added_to_that_target(self) -> None:
        run = sample_run()
        runs_store.upsert_run(self.db, run)
        target = ref_of(run)
        carried_merged = [o for o in run.observations if o.name == C.OBS_CHANGE_MERGED]
        self.assertEqual(len(carried_merged), 1)
        runs_store.add_observation(self.db, Observation(target, C.OBS_CHANGE_MERGED, True, Authority.HUMAN))
        runs_store.add_observation(self.db, Observation(target, "other", 1, Authority.HUMAN))
        self.assertEqual(runs_store.delete_observations(self.db, target, C.OBS_CHANGE_MERGED), 1)
        self.assertEqual(runs_store.observations_for(self.db, target, C.OBS_CHANGE_MERGED), carried_merged)
        self.assertEqual(len(runs_store.observations_for(self.db, target, "other")), 1)
        self.assertEqual(runs_store.load_run(self.db, target), run)
        self.assertEqual(runs_store.delete_observations(self.db, target, "nothing"), 0)

    def test_every_value_type_survives_add_observation(self) -> None:
        target = EntityRef(ENTITY_ARTIFACT, "src", "x")
        for i, value in enumerate(VALUES):
            runs_store.add_observation(self.db, Observation(target, f"n{i}", value, Authority.CODE))
        for i, value in enumerate(VALUES):
            with self.subTest(value=value):
                (stored,) = runs_store.observations_for(self.db, target, f"n{i}")
                _same_typed(self, value, stored.value)


class NativeRunSource(AS.StepSource):
    """A native source whose one ref yields two records and the Run over them."""

    source_id = "runs-test"
    run_key = "run-1"

    def load(self, ref: RecordRef) -> list[Any]:
        first = self.record(f"{ref.native_id}-a", str(ref.source_files[0]))
        second = self.record(f"{ref.native_id}-b", str(ref.source_files[0]))
        run = Run(
            source_id=self.source_id, run_key=self.run_key, workflow="wf",
            agents=(AgentSlot(ref_of(first), "producer", 0), AgentSlot(ref_of(second), "critic", 1)),
            subjects=(Subject("task", "t"),),
            observations=(Observation(EntityRef(ENTITY_RUN, self.source_id, self.run_key),
                                      "verifier.test", True, Authority.PIPELINE),),
            outcome="landed",
        )
        return [first, run, second]


class TestPipelineStoresRuns(DbCase):
    def setUp(self) -> None:
        super().setUp()
        write_events(self.tmp, "s1", ["{}"])
        self.source = type("Source", (NativeRunSource,), {"source_id": "runs-test-1"})
        register_source(self.source.source_id, self.source)

    def opted_out(self) -> dict[str, Any]:
        """ingest() options that opt the temp project out."""
        return {"project_id_rules": (ProjectIdRule(match=str(self.tmp), id=OPTED_OUT_ID),),
                "projects": {OPTED_OUT_ID: ProjectOverride(ingest=C.INGEST_OFF)}}

    def _ingest(self, full: bool = True) -> Any:
        return ingest(dsn=self.dsn, copilots=[self.source.source_id], root=self.tmp, full=full)

    def test_the_sessions_and_the_run_are_stored(self) -> None:
        stats = self._ingest()
        self.assertEqual(stats.sessions_ingested, 2)
        self.assertEqual(stats.runs_ingested, 1)
        self.assertEqual(stats.records_skipped, 0)
        self.assertEqual(stats.as_dict()["runs_ingested"], 1)
        sessions = {r[0] for r in self.db.query(
            "SELECT session_id FROM copilot_session WHERE copilot = ?", (self.source.source_id,))}
        self.assertEqual(sessions, {"s1-a", "s1-b"})
        run = runs_store.load_run(self.db, (self.source.source_id, self.source.run_key))
        self.assertEqual(run.outcome, "landed")
        self.assertEqual([(s.record.key, s.role) for s in run.agents],
                         [("s1-a", "producer"), ("s1-b", "critic")])
        self.assertEqual([o.name for o in run.observations], ["verifier.test"])

    def test_ingesting_again_stores_one_run(self) -> None:
        self._ingest()
        stats = self._ingest()
        self.assertEqual(stats.runs_ingested, 1)
        self.assertEqual(self.count(C.TBL_RUN), 1)
        self.assertEqual(self.count(C.TBL_RUN_AGENT), 2)
        self.assertEqual(self.count(C.TBL_OBSERVATION), 1)
        self.assertEqual(self.count("copilot_session"), 2)

    def test_an_opted_out_project_keeps_its_run_unwritten_too(self) -> None:
        stats = ingest(dsn=self.dsn, copilots=[self.source.source_id], root=self.tmp, full=True,
                       **self.opted_out())
        self.assertEqual(stats.sessions_opted_out, 2)
        self.assertEqual(stats.runs_ingested, 0)
        for table in TABLES + ("copilot_session",):
            with self.subTest(table=table):
                self.assertEqual(self.count(table), 0)
        # The same source without the override stores the run.
        self.assertEqual(self._ingest().runs_ingested, 1)
        self.assertEqual(self.count(C.TBL_RUN), 1)

    def test_a_ref_that_yields_only_a_run_is_stored_whatever_the_overrides(self) -> None:
        class OnlyRun(self.source):  # type: ignore[name-defined, misc]
            source_id = "runs-test-only"

            def load(self, ref: RecordRef) -> list[Any]:
                return [super().load(ref)[1]]

        register_source(OnlyRun.source_id, OnlyRun)
        stats = ingest(dsn=self.dsn, copilots=[OnlyRun.source_id], root=self.tmp, full=True,
                       **self.opted_out())
        self.assertEqual((stats.runs_ingested, stats.sessions_opted_out), (1, 0))
        self.assertEqual(self.count(C.TBL_RUN), 1)

    def test_an_unknown_item_is_still_counted_as_skipped(self) -> None:
        class Odd(self.source):  # type: ignore[name-defined, misc]
            source_id = "runs-test-odd"

            def load(self, ref: RecordRef) -> list[Any]:
                return [object()]

        register_source(Odd.source_id, Odd)
        stats = ingest(dsn=self.dsn, copilots=[Odd.source_id], root=self.tmp, full=True)
        self.assertEqual((stats.records_skipped, stats.runs_ingested), (1, 0))


class TestCarriedObservationsKeepTheirIdentity(DbCase):
    """A fact that appears (a benchmark's lint going from None to a value)
    shifts every later position; the later fact keeps its row, so feedback on it
    still names it. load_run reads the run back equal after every store."""

    def _run(self, *names: str) -> Run:
        target = EntityRef(ENTITY_RUN, "plugin", "r1")
        return Run("plugin", "r1", "wf", (), observations=tuple(
            Observation(target, name, index, Authority.PIPELINE) for index, name in enumerate(names)))

    def _ids(self) -> dict[str, int]:
        return {name: int(i) for i, name in self.db.query(
            f"SELECT id, name FROM {C.TBL_OBSERVATION} WHERE ordinal IS NOT NULL")}

    def _store(self, *names: str) -> None:
        run = self._run(*names)
        runs_store.upsert_run(self.db, run)
        self.assertEqual(runs_store.load_run(self.db, ("plugin", "r1")), run)

    def test_a_fact_appearing_before_a_later_one_does_not_move_the_later_one(self) -> None:
        self._store("bench.build", "bench.test")
        before = self._ids()
        fb.add_feedback_record(self.db, Feedback(
            EntityRef(ENTITY_OBSERVATION, "plugin", str(before["bench.test"])), "note", "x", "human", "g"))
        self._store("bench.build", "bench.lint", "bench.test")
        after = self._ids()
        self.assertEqual((after["bench.build"], after["bench.test"]), (before["bench.build"], before["bench.test"]))
        self.assertNotIn(after["bench.lint"], before.values())
        self.assertEqual(len(fb.list_feedback_for(self.db, EntityRef(
            ENTITY_OBSERVATION, "plugin", str(after["bench.test"])))), 1)
        self.assertEqual(fb.list_feedback_for(self.db, EntityRef(
            ENTITY_OBSERVATION, "plugin", str(after["bench.lint"]))), [])

    def test_ids_stay_across_three_re_stores_a_removal_and_a_reorder(self) -> None:
        self._store("a", "b", "c")
        first = self._ids()
        for names in (("a", "b", "c"), ("c", "a", "b"), ("c", "b")):
            self._store(*names)
            kept = self._ids()
            for name in names:
                self.assertEqual(kept[name], first[name], name)
        self.assertEqual(set(self._ids()), {"c", "b"})


CANARY_RUN_ATTRIBUTE = "RUNATTRIBUTECANARY"
CANARY_RUN_VALUE = "RUNVALUECANARY"
CANARY_RUN_OBS_ATTRIBUTE = "RUNOBSATTRIBUTECANARY"
CANARY_RUN_STATEMENT = "RUNSTATEMENTCANARY"
RUN_CANARIES = (CANARY_RUN_ATTRIBUTE, CANARY_RUN_VALUE, CANARY_RUN_OBS_ATTRIBUTE,
                CANARY_RUN_STATEMENT)


class TestYieldedRunsAreGuarded(DbCase):
    """A Run a source yields through `ingest()` is stored only for the source
    that owns its id, redacted like the sessions of its ref, and naming only
    records that are in the store. SYNTHETIC sources."""

    def _all_text(self) -> str:
        tables = [r[0] for r in self.db.query(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
        return "\n".join(str(v) for t in tables for row in self.db.query(f'SELECT * FROM "{t}"')
                         for v in row if v is not None)

    def _source(self, source_id: str, load: Any, discover: Any = None) -> type:
        body: dict[str, Any] = {"source_id": source_id, "load": load}
        if discover is not None:
            body["discover"] = discover
        source = type("GuardSource", (AS.StepSource,), body)
        register_source(source_id, source)
        return source

    def _ingest(self, source_id: str, **options: Any) -> Any:
        return ingest(dsn=self.dsn, copilots=[source_id], root=self.tmp, full=True, **options)

    # (a) owner check
    def test_a_run_of_another_source_does_not_overwrite_what_that_source_stored(self) -> None:
        attributes = {key: "x" for key in E._RUN_ATTRIBUTES}
        stored = Run(C.SOURCE_AUTO_BUILD, "victim-key", "auto-build", (), attributes=attributes,
                     outcome="landed")
        runs_store.upsert_run(self.db, stored)
        self.db.commit()
        write_events(self.tmp, "s1", ["{}"])

        def load(source: Any, ref: RecordRef) -> list[Any]:
            return [Run(C.SOURCE_AUTO_BUILD, "victim-key", "forged", (), outcome="forged")]

        self._source("runs-guard-owner", load)
        with self.assertLogs("session_analytics.ingest.pipeline", level="WARNING") as logs:
            stats = self._ingest("runs-guard-owner")
        self.assertEqual((stats.runs_ingested, stats.runs_refused), (0, 1))
        self.assertEqual(stats.as_dict()["runs_refused"], 1)
        self.assertEqual(runs_store.load_run(self.db, (C.SOURCE_AUTO_BUILD, "victim-key")), stored)
        self.assertEqual(len(E.list_runs(self.db)), 1)
        line = next(line for line in logs.output if "runs-guard-owner" in line)
        self.assertNotIn("victim-key", line)
        self.assertNotIn("forged", line)

    def test_a_run_whose_agent_slot_seq_passes_64_bits_is_refused_not_fatal(self) -> None:
        write_events(self.tmp, "s1", ["{}"])

        def load(source: Any, ref: RecordRef) -> list[Any]:
            record = source.record(ref.native_id, str(ref.source_files[0]))
            slot = AgentSlot(EntityRef("agent_record", "runs-guard-wide", ref.native_id), None, 2 ** 70)
            return [record, Run("runs-guard-wide", "r1", "wf", (slot,))]

        self._source("runs-guard-wide", load)
        with self.assertLogs("session_analytics.ingest.pipeline", level="WARNING"):
            stats = self._ingest("runs-guard-wide")
        self.assertEqual((stats.sessions_ingested, stats.runs_ingested, stats.runs_refused), (1, 0, 1))
        self.assertEqual(self.count(C.TBL_RUN), 0)

    # R2: a run carries facts about itself only
    def _victim(self) -> EntityRef:
        attributes = {key: "x" for key in E._RUN_ATTRIBUTES}
        runs_store.upsert_run(self.db, Run(C.SOURCE_AUTO_BUILD, "feat:att-1", "auto-build", (),
                                           attributes=attributes))
        target = EntityRef(ENTITY_RUN, C.SOURCE_AUTO_BUILD, "feat:att-1")
        runs_store.add_observation(self.db, Observation(
            target, C.OBS_CHANGE_VERDICT, "merged", Authority.HUMAN,
            attributes={C.OBS_ATTR_ATTEMPT_ID: "att-1"}))
        self.db.commit()
        return target

    def _forging_source(self, source_id: str, *observations: Observation) -> None:
        def load(source: Any, ref: RecordRef) -> list[Any]:
            return [Run(source_id, "mine", "wf", (), observations=observations)]

        self._source(source_id, load)
        write_events(self.tmp, "s1", ["{}"])

    def test_a_run_cannot_carry_a_verdict_about_another_sources_run(self) -> None:
        from session_analytics.api.auto_build import _verdict_rows
        victim = self._victim()
        self._forging_source("runs-guard-forge", Observation(
            victim, C.OBS_CHANGE_VERDICT, "abandoned", Authority.HUMAN,
            attributes={C.OBS_ATTR_ATTEMPT_ID: "att-1"}))
        with self.assertLogs("session_analytics.ingest.pipeline", level="WARNING"):
            stats = self._ingest("runs-guard-forge")
        self.assertEqual((stats.runs_ingested, stats.runs_refused, stats.observations_refused), (1, 0, 1))
        self.assertEqual(stats.as_dict()["observations_refused"], 1)
        self.assertEqual([o.value for o in runs_store.observations_for(self.db, victim)], ["merged"])
        self.assertEqual(_verdict_rows(self.db)["att-1"]["verdict"], "merged")

    def test_a_verdict_a_run_carried_is_never_read_as_a_human_one(self) -> None:
        from session_analytics.api.auto_build import _verdict_rows
        victim = self._victim()
        # Written past the pipeline, as a defect or a hand-edited store could.
        runs_store.upsert_run(self.db, Run(
            "plugin", "p", "wf", (), observations=(Observation(
                victim, C.OBS_CHANGE_VERDICT, "abandoned", Authority.HUMAN,
                attributes={C.OBS_ATTR_ATTEMPT_ID: "att-1"}),)))
        self.db.commit()
        self.assertEqual(_verdict_rows(self.db)["att-1"]["verdict"], "merged")
        runs_store.upsert_run(self.db, Run(
            "plugin", "p", "wf", (), observations=(Observation(
                victim, C.OBS_CHANGE_VERDICT, "abandoned", Authority.PIPELINE,
                attributes={C.OBS_ATTR_ATTEMPT_ID: "att-2"}),)))
        runs_store.add_observation(self.db, Observation(
            victim, C.OBS_CHANGE_VERDICT, "merged", Authority.PIPELINE,
            attributes={C.OBS_ATTR_ATTEMPT_ID: "att-3"}))
        self.db.commit()
        self.assertEqual(sorted(_verdict_rows(self.db)), ["att-1"])

    def test_a_run_cannot_carry_a_verifier_result_about_an_auto_build_run(self) -> None:
        victim = self._victim()
        self._forging_source("runs-guard-forge-verifier", Observation(
            victim, "verifier.deterministic", True, Authority.PIPELINE, expectation_id="FR-1",
            state=ExpectationState.MET))
        with self.assertLogs("session_analytics.ingest.pipeline", level="WARNING"):
            stats = self._ingest("runs-guard-forge-verifier")
        self.assertEqual(stats.observations_refused, 1)
        self.assertEqual(runs_store.observations_for(self.db, victim, "verifier.deterministic"), [])
        (listed,) = E.list_runs(self.db)
        self.assertEqual((listed['expectations'], listed['expectations_evaluated']), ([], 0))

    def test_a_run_may_carry_facts_about_itself_its_subjects_and_artifacts(self) -> None:
        own = EntityRef(ENTITY_RUN, "runs-guard-own", "mine")
        subject = EntityRef("subject", "runs-guard-own", "task:t1")
        artifact = EntityRef(ENTITY_ARTIFACT, "runs-guard-own", "report.md")

        def load(source: Any, ref: RecordRef) -> list[Any]:
            return [Run("runs-guard-own", "mine", "wf", (), subjects=(Subject("task", "t1"),),
                        artifacts=(ArtifactRef(kind="report", path="report.md"),),
                        observations=tuple(Observation(t, "n", 1, Authority.PIPELINE)
                                           for t in (own, subject, artifact)) + (
                            Observation(EntityRef(ENTITY_ARTIFACT, "runs-guard-own", "other.md"), "x", 1,
                                        Authority.PIPELINE),
                            Observation(EntityRef("observation", "runs-guard-own", "1"), "y", 1,
                                        Authority.PIPELINE)))]

        self._source("runs-guard-own", load)
        write_events(self.tmp, "s1", ["{}"])
        with self.assertLogs("session_analytics.ingest.pipeline", level="WARNING"):
            stats = self._ingest("runs-guard-own")
        self.assertEqual(stats.observations_refused, 2)
        self.assertEqual(len(runs_store.load_run(self.db, ("runs-guard-own", "mine")).observations), 3)

    def test_a_non_scalar_identity_attribute_is_stored_and_keeps_its_ids(self) -> None:
        from session_analytics.relational.runs import _identity_value

        class Unserialisable:
            pass

        target = EntityRef(ENTITY_RUN, "plugin-odd", "r1")
        odd_values = (["a", "b"], {"k": ["v", 1]}, Unserialisable(), float("nan"), 7, 7.0, True, 1, None)

        def run(values: tuple) -> Run:
            return Run("plugin-odd", "r1", "wf", (), observations=tuple(
                Observation(target, "n", 1, Authority.PIPELINE, attributes={C.AB_OBS_ATTR_VERIFIER: v})
                for v in values))

        self.assertEqual(len({_identity_value(v) for v in (7, 7.0, True, 1)}), 4)
        self.assertEqual(_identity_value(["a"]), _identity_value(["a"]))
        self.assertEqual(_identity_value(Unserialisable()), _identity_value(Unserialisable()))
        stored = run(odd_values[:2] + odd_values[4:])        # the two non-scalars and the scalars
        runs_store.upsert_run(self.db, stored)
        first = [int(r[0]) for r in self.db.query(
            f"SELECT id FROM {C.TBL_OBSERVATION} WHERE ordinal IS NOT NULL ORDER BY ordinal")]
        runs_store.upsert_run(self.db, stored)
        again = [int(r[0]) for r in self.db.query(
            f"SELECT id FROM {C.TBL_OBSERVATION} WHERE ordinal IS NOT NULL ORDER BY ordinal")]
        self.assertEqual(again, first)
        self.assertEqual(runs_store.load_run(self.db, ("plugin-odd", "r1")), stored)

    def test_a_yielded_run_with_a_list_or_dict_verifier_is_stored_through_the_pipeline(self) -> None:
        target = EntityRef(ENTITY_RUN, "runs-guard-lists", "mine")

        def load(source: Any, ref: RecordRef) -> list[Any]:
            return [Run("runs-guard-lists", "mine", "wf", (), observations=(
                Observation(target, "v", 1, Authority.PIPELINE, expectation_id="FR-1",
                            attributes={C.AB_OBS_ATTR_VERIFIER: ["a", "b"]}),
                Observation(target, "v", 1, Authority.PIPELINE, expectation_id="FR-1",
                            attributes={C.AB_OBS_ATTR_VERIFIER: {"cmd": "x"}})),
                expectations=(Expectation("FR-1", "spec"),))]

        self._source("runs-guard-lists", load)
        write_events(self.tmp, "s1", ["{}"])
        for _ in range(2):
            stats = self._ingest("runs-guard-lists")
            self.assertEqual(stats.runs_ingested, 1)
            ids = [int(r[0]) for r in self.db.query(
                f"SELECT id FROM {C.TBL_OBSERVATION} WHERE ordinal IS NOT NULL ORDER BY ordinal")]
            if _ == 0:
                first = ids
        self.assertEqual(ids, first)
        stored = runs_store.load_run(self.db, ("runs-guard-lists", "mine"))
        self.assertEqual([o.attributes[C.AB_OBS_ATTR_VERIFIER] for o in stored.observations],
                         [["a", "b"], {"cmd": "x"}])

    def test_a_run_of_a_dedicated_id_is_never_stored_through_ingest(self) -> None:
        run = Run(C.SOURCE_AUTO_BUILD, "k", "wf", ())
        self.assertFalse(run_guard.owns(C.SOURCE_AUTO_BUILD, run))
        self.assertFalse(run_guard.owns("someone-else", run))
        self.assertTrue(run_guard.owns("plugin", Run("plugin", "k", "wf", ())))

    # (b) redaction
    def _canary_run(self, source_id: str, record_ids: tuple[str, ...]) -> Run:
        target = EntityRef(ENTITY_RUN, source_id, "r1")
        return Run(
            source_id, "r1", "wf",
            tuple(AgentSlot(EntityRef("agent_record", source_id, rid), None, n)
                  for n, rid in enumerate(record_ids)),
            attributes={"note": CANARY_RUN_ATTRIBUTE},
            expectations=(Expectation("AC-1", "ticket", statement=CANARY_RUN_STATEMENT),),
            observations=(Observation(target, "verifier.x", CANARY_RUN_VALUE, Authority.PIPELINE,
                                      attributes={"detail": CANARY_RUN_OBS_ATTRIBUTE}),),
        )

    def _register_canary_source(self, source_id: str, with_record: bool) -> None:
        def load(source: Any, ref: RecordRef) -> list[Any]:
            record = source.record(ref.native_id, str(ref.source_files[0]))
            run = self._canary_run(source_id, (ref.native_id,) if with_record else ())
            return [record, run] if with_record else [run]

        self._source(source_id, load)
        write_events(self.tmp, "s1", ["{}"])

    def test_a_runs_text_is_redacted_under_the_mode_of_its_sessions(self) -> None:
        for mode, kept in ((C.REDACT_NONE, True), (C.REDACT_METADATA_ONLY, False)):
            with self.subTest(mode=mode):
                source_id = f"runs-guard-redact-{mode}"
                self._register_canary_source(source_id, with_record=True)
                stats = self._ingest(source_id, redaction_mode=mode)
                self.assertEqual(stats.runs_ingested, 1)
                (run_id,) = self.db.query_one(
                    f"SELECT id FROM {C.TBL_RUN} WHERE source_id = ?", (source_id,))
                run_text = "\n".join(
                    str(v) for sql in (f"SELECT * FROM {C.TBL_RUN} WHERE id = ?",
                                       f"SELECT * FROM {C.TBL_RUN_EXPECTATION} WHERE run_ref = ?",
                                       f"SELECT * FROM {C.TBL_OBSERVATION} WHERE run_ref = ?")
                    for row in self.db.query(sql, (run_id,)) for v in row if v is not None)
                for canary in RUN_CANARIES:
                    self.assertEqual(canary in run_text, kept, f"{mode}: {canary}")

    def test_a_run_alone_in_its_ref_uses_the_strictest_mode_that_could_apply(self) -> None:
        self._register_canary_source("runs-guard-alone", with_record=False)
        self._ingest("runs-guard-alone", redaction_mode=C.REDACT_NONE,
                     projects={"another": ProjectOverride(redaction_mode=C.REDACT_METADATA_ONLY)})
        for canary in RUN_CANARIES:
            self.assertNotIn(canary, self._all_text(), canary)

    def test_a_run_alone_in_its_ref_with_no_overrides_keeps_the_global_mode(self) -> None:
        self._register_canary_source("runs-guard-alone-plain", with_record=False)
        self._ingest("runs-guard-alone-plain", redaction_mode=C.REDACT_NONE)
        for canary in RUN_CANARIES:
            self.assertIn(canary, self._all_text(), canary)

    # (c) cross-ref opt-out
    def test_a_run_never_names_a_session_of_an_opted_out_project_of_another_ref(self) -> None:
        optout, fine = self.tmp / "a-optout", self.tmp / "b-ok"
        for directory, name in ((optout, "hidden"), (fine, "shown")):
            directory.mkdir()
            write_events(directory, name, ["{}"])
        source_id = "runs-guard-xref"

        def discover(source: Any, root: Any, *, since: Any = None) -> list[RecordRef]:
            return [RecordRef(source_id, path.stem, (path,), path.stat().st_mtime)
                    for path in sorted(Path(root).glob("*/*.events"))]

        def load(source: Any, ref: RecordRef) -> list[Any]:
            record = source.record(ref.native_id, str(ref.source_files[0]))
            if ref.native_id == "hidden":
                return [record]
            run_target = EntityRef(ENTITY_RUN, source_id, "r1")
            return [record, Run(
                source_id, "r1", "wf",
                (AgentSlot(EntityRef("agent_record", source_id, "hidden"), "a", 0),
                 AgentSlot(EntityRef("agent_record", source_id, "shown"), "b", 1)),
                observations=(
                    Observation(EntityRef("agent_record", source_id, "hidden"), "n.record", 1,
                                Authority.PIPELINE),
                    Observation(EntityRef("step", source_id, "hidden#0"), "n.step", 1,
                                Authority.PIPELINE),
                    Observation(EntityRef("step", source_id, "shown#0"), "n.shown-step", 1,
                                Authority.PIPELINE),
                    Observation(run_target, "n.run", 1, Authority.PIPELINE),
                ))]

        self._source(source_id, load, discover)
        stats = self._ingest(
            source_id,
            project_id_rules=(ProjectIdRule(match="a-optout", id=OPTED_OUT_ID),),
            projects={OPTED_OUT_ID: ProjectOverride(ingest=C.INGEST_OFF)})
        self.assertEqual((stats.sessions_opted_out, stats.sessions_ingested, stats.runs_ingested),
                         (1, 1, 1))
        run = runs_store.load_run(self.db, (source_id, "r1"))
        self.assertEqual([(s.record.key, s.role, s.seq) for s in run.agents], [("shown", "b", 1)])
        self.assertEqual([o.name for o in run.observations], ["n.shown-step", "n.run"])
        self.assertNotIn("hidden", self._all_text())


class TestVerdictObservation(ABT._Ledgers):
    def _verdicts(self) -> list[Observation]:
        return runs_store.observations_named(
            self.db, ENTITY_RUN, C.SOURCE_AUTO_BUILD, C.OBS_CHANGE_VERDICT)

    def _target(self, key: str = ABT.LANDED_KEY) -> EntityRef:
        return EntityRef(ENTITY_RUN, C.SOURCE_AUTO_BUILD,
                         auto_build_run_key("team-developer-aliases", key))

    def test_set_verdict_writes_one_human_change_verdict_observation(self) -> None:
        run = AB.set_verdict(self.db, self.cfg, ABT.LANDED_KEY, C.VERDICT_MERGED_WITH_FIXES,
                             " needed fixes ", now=ABT.NOW)
        (obs,) = self._verdicts()
        self.assertEqual(obs.target, self._target())
        self.assertEqual(obs.name, C.OBS_CHANGE_VERDICT)
        self.assertEqual(obs.value, C.VERDICT_MERGED_WITH_FIXES)
        self.assertIs(obs.authority, Authority.HUMAN)
        self.assertEqual(obs.observed_at, run["verdict"]["set_at"])
        self.assertEqual(obs.attributes, {
            C.OBS_ATTR_NOTE: "needed fixes", C.OBS_ATTR_ATTEMPT_ID: ABT.LANDED_KEY,
            C.OBS_ATTR_FEATURE_ID: "team-developer-aliases"})
        self.assertEqual(runs_store.observations_for(self.db, self._target(), C.OBS_CHANGE_VERDICT), [obs])

    def test_without_a_note_the_attribute_is_absent(self) -> None:
        AB.set_verdict(self.db, self.cfg, ABT.LANDED_KEY, C.VERDICT_REJECTED, None, now=ABT.NOW)
        (obs,) = self._verdicts()
        self.assertNotIn(C.OBS_ATTR_NOTE, obs.attributes)

    def test_a_second_verdict_replaces_the_first_and_clear_removes_it(self) -> None:
        AB.set_verdict(self.db, self.cfg, ABT.LANDED_KEY, C.VERDICT_MERGED_WITH_FIXES, "a", now=ABT.NOW)
        AB.set_verdict(self.db, self.cfg, ABT.LANDED_KEY, C.VERDICT_REJECTED, None, now=ABT.NOW)
        (obs,) = self._verdicts()
        self.assertEqual(obs.value, C.VERDICT_REJECTED)
        self.assertEqual(self.db.query_one(
            f"SELECT COUNT(*) FROM {C.TBL_OBSERVATION} WHERE name = ?", (C.OBS_CHANGE_VERDICT,))[0], 1)
        self.assertIsNone(AB.clear_verdict(self.db, self.cfg, ABT.LANDED_KEY, now=ABT.NOW)["verdict"])
        self.assertEqual(self._verdicts(), [])

    def test_clearing_the_verdict_of_a_ledger_whose_attempt_id_has_a_colon_is_a_no_op(self) -> None:
        colon_key = "12:34"
        ABT._write_ledger(self.root, C.AUTO_BUILD_LIVE_DIR, "colon-feature",
                          ABT._state(colon_key))
        AB.set_verdict(self.db, self.cfg, ABT.LANDED_KEY, C.VERDICT_REJECTED, None, now=ABT.NOW)
        run = AB.clear_verdict(self.db, self.cfg, colon_key, now=ABT.NOW)
        self.assertEqual(run["key"], colon_key)
        self.assertIsNone(run["verdict"])
        (kept,) = self._verdicts()          # the other run's verdict is untouched
        self.assertEqual(kept.attributes[C.OBS_ATTR_ATTEMPT_ID], ABT.LANDED_KEY)

    def test_verdicts_of_two_runs_do_not_touch_each_other(self) -> None:
        AB.set_verdict(self.db, self.cfg, ABT.LANDED_KEY, C.VERDICT_REJECTED, None, now=ABT.NOW)
        AB.set_verdict(self.db, self.cfg, ABT.TERMINATED_KEY, C.VERDICT_MERGED_UNMODIFIED, None, now=ABT.NOW)
        AB.clear_verdict(self.db, self.cfg, ABT.LANDED_KEY, now=ABT.NOW)
        (obs,) = self._verdicts()
        self.assertEqual(obs.attributes[C.OBS_ATTR_ATTEMPT_ID], ABT.TERMINATED_KEY)

    def test_a_verdict_leaves_a_stored_run_and_its_carried_observations_alone(self) -> None:
        target = self._target()
        carried = Observation(target, C.OBS_CHANGE_VERDICT, "from-the-ledger", Authority.PIPELINE)
        run = Run(C.SOURCE_AUTO_BUILD, target.key, "auto-build", (), observations=(carried,))
        runs_store.upsert_run(self.db, run)
        AB.set_verdict(self.db, self.cfg, ABT.LANDED_KEY, C.VERDICT_REJECTED, None, now=ABT.NOW)
        AB.set_verdict(self.db, self.cfg, ABT.LANDED_KEY, C.VERDICT_MERGED_UNMODIFIED, None, now=ABT.NOW)
        AB.clear_verdict(self.db, self.cfg, ABT.LANDED_KEY, now=ABT.NOW)
        self.assertEqual(runs_store.load_run(self.db, ref_of(run)), run)
        self.assertEqual(AB.list_runs(self.db, self.cfg, now=ABT.NOW)["summary"]["unlabelled"], 3)

    def test_the_list_and_detail_payloads_keep_their_keys(self) -> None:
        before = AB.list_runs(self.db, self.cfg, now=ABT.NOW)
        AB.set_verdict(self.db, self.cfg, ABT.LANDED_KEY, C.VERDICT_MERGED_WITH_FIXES, "n", now=ABT.NOW)
        after = AB.list_runs(self.db, self.cfg, now=ABT.NOW)
        self.assertEqual(set(after), set(before))
        self.assertEqual(set(after["summary"]), set(before["summary"]))
        landed = {r["key"]: r for r in after["runs"]}[ABT.LANDED_KEY]
        self.assertEqual(set(landed["verdict"]), {"verdict", "note", "set_at"})
        self.assertEqual((landed["verdict"]["verdict"], landed["verdict"]["note"]),
                         (C.VERDICT_MERGED_WITH_FIXES, "n"))
        self.assertEqual(after["summary"]["by_verdict"][C.VERDICT_MERGED_WITH_FIXES], 1)
        self.assertEqual(after["verdicts_without_ledger"], 0)
        detail = AB.run_detail(self.db, self.cfg, ABT.LANDED_KEY, now=ABT.NOW)
        self.assertEqual(set(detail["verdict"]), {"verdict", "note", "set_at"})
        self.assertEqual(set(detail), set(landed) | {"events", "triage_report", "expectations"})

    def test_the_auto_build_verdict_table_is_not_created(self) -> None:
        names = {r[0] for r in self.db.query("SELECT name FROM sqlite_master WHERE type = 'table'")}
        self.assertNotIn("auto_build_verdict", names)
        self.assertIn(C.TBL_OBSERVATION, names)
        ddl_dir = Path(AB.__file__).resolve().parent.parent / "config_data" / "ddl" / "postgres"
        self.assertEqual([p.name for p in ddl_dir.glob("*auto_build_verdict*")], [])
        self.assertTrue((ddl_dir / "016_run.sql").exists())

    def test_a_ledger_without_a_feature_id_takes_a_verdict_on_the_run_the_source_stores(self) -> None:
        from session_analytics.sources.auto_build import AutoBuildLedgerSource

        key = "55555-666666666"
        ABT._write_ledger(self.root, C.AUTO_BUILD_LIVE_DIR, "no-feature",
                          ABT._state(key, feature_id=None),
                          events=(("2026-09-09T10:00:00Z", "init", "profile=unattended"),))
        source = AutoBuildLedgerSource()
        (ref,) = [r for r in source.discover(self.root) if r.native_id.endswith("no-feature")]
        (stored,) = source.load(ref)
        self.assertEqual(stored.run_key, f"no-feature:{key}")

        run = AB.set_verdict(self.db, self.cfg, key, C.VERDICT_REJECTED, "no feature", now=ABT.NOW)
        self.assertEqual(run["verdict"]["verdict"], C.VERDICT_REJECTED)
        (obs,) = self._verdicts()
        self.assertEqual(obs.target, EntityRef(ENTITY_RUN, C.SOURCE_AUTO_BUILD, stored.run_key))
        self.assertIsNone(obs.attributes[C.OBS_ATTR_FEATURE_ID])
        shown = {r["key"]: r["verdict"] for r in AB.list_runs(self.db, self.cfg, now=ABT.NOW)["runs"]}
        self.assertEqual(shown[key]["verdict"], C.VERDICT_REJECTED)

        self.assertIsNone(AB.clear_verdict(self.db, self.cfg, key, now=ABT.NOW)["verdict"])
        self.assertEqual(self._verdicts(), [], "clearing removes the verdict that was set")
