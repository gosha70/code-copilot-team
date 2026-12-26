# tests/test_refresh.py — scheduled, capped refresh (#574).
"""Config/state/cadence/CLI, cap accounting and partial results, and the
routing/benchmark job orchestration for `cct refresh`."""
from __future__ import annotations

import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import session_analytics.tests  # noqa: F401 - the suite's own home
from session_analytics import constants as C
from session_analytics import refresh
from session_analytics.refresh import (
    BenchmarkAttemptGuard,
    BudgetExceeded,
    Caps,
    JobBudget,
    RefreshBusyError,
    RefreshConfigError,
    RefreshExecutor,
    RefreshStateError,
    REASON_COST_CAP,
    REASON_SPEND_UNAVAILABLE,
    REASON_WALL_CLOCK_CAP,
    STATUS_CAPPED,
    STATUS_FAILED,
    STATUS_OK,
    failure_backoff_sec,
    format_outcome,
    format_plan,
    job_is_due,
    load_refresh_config,
    load_state,
    next_due_after,
    parse_refresh_config,
    plan_jobs,
    record_for,
    refresh_lock,
    resolve_attempt_cost,
    run_cli,
    save_state,
    validate_config,
)

_REPO = Path(__file__).resolve().parents[3]

_REGISTRY = """\
schema_version = 1
[policy]
enabled = true
preferred_profile = "preferred"
[route_classes.tier2_preferred]
tier_order = ["tier2", "tier1"]
[[profiles]]
id = "preferred"
backend = "claude-code"
provider = "anthropic-subscription"
model = "sonnet"
capability_tier = "tier1"
priority = 10
quota_pool = "poolA"
roles = ["build", "reconcile"]
tool_profile = "full-cct"
data_policy = "approved-cloud"
credential_env = "HYBRID_KEY"
base_url_env = "HYBRID_URL"
[[profiles]]
id = "fallback"
backend = "claude-code"
provider = "deepseek-api"
model = "deepseek"
capability_tier = "tier1"
priority = 20
quota_pool = "poolB"
roles = ["build"]
tool_profile = "full-cct"
data_policy = "approved-cloud"
credential_env = "HYBRID_KEY"
base_url_env = "HYBRID_URL"
[[profiles]]
id = "t2loc"
backend = "claude-code"
provider = "local-ollama"
model = "qwen-coder"
capability_tier = "tier2"
priority = 5
quota_pool = "poolLocal"
roles = ["bounded-build"]
tool_profile = "local-builder-minimal"
data_policy = "local-only"
credential_env = "HYBRID_KEY"
base_url_env = "HYBRID_URL"
"""


def _rate(inp=0.0, out=0.0, cr=0.0, cw=0.0):
    return SimpleNamespace(input=inp, output=out, cache_read=cr, cache_write=cw)


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="cct-refresh-test."))
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        self.evidence = self.base / "evidence"
        self.evidence.mkdir()
        self.calibration = self.base / "calibration"
        self.runs_root = self.base / "runs"
        self.runs_root.mkdir()
        self.dsn = f"sqlite:///{self.base / 'sa.db'}"
        defaults = json.loads(
            (_REPO / "scripts/session_analytics/config_data/defaults.json")
            .read_text(encoding="utf-8")
        )
        calib = dict(defaults["routing_calibration"])
        calib["root"] = str(self.calibration)
        self.analytics = SimpleNamespace(
            routing_evidence_roots=(str(self.evidence),),
            routing_calibration=calib,
            benchmark_runs_root=str(self.runs_root),
            dsn=self.dsn,
            pricing=SimpleNamespace(models={"test-model": _rate()}),
        )
        self.registry = self.base / "routing.toml"
        self.registry.write_text(_REGISTRY, encoding="utf-8")
        from benchmark_runner.tests.test_routing_eval_supervisor import (
            _register_fixture_adapter,
        )

        (self.base / "plugin").mkdir()
        self.bench_id = _register_fixture_adapter(self.base / "plugin")
        self.addCleanup(os.environ.pop, "CCT_EXTRA_ADAPTER_MODULE", None)
        self.addCleanup(os.environ.pop, "CCT_EXTRA_ADAPTER_PATH", None)
        self.preset = self.base / "scenario.json"
        self.preset.write_text(
            json.dumps(self._preset_doc()), encoding="utf-8"
        )
        patcher = mock.patch.dict(
            os.environ, {"CCT_HOME": str(self.base / "cct-home")}, clear=False
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def _preset_doc(self, **over):
        doc = {
            "benchmark": self.bench_id,
            "scenario": "hybrid-routing",
            "cost_basis": "measured",
            "trials": 1,
            "trial_seeds": [1701],
            "task": ["t0", "t1", "t2", "bounded-fix", "t4"],
            "tier1_only_tasks": ["t0"],
            "delegate_tasks": ["bounded-fix"],
            "event_stream": [
                {"at_task_index": 1, "outcome": "quota_exhausted",
                 "reset_at": "2000-01-01T00:00:00Z"},
            ],
            "arms": [
                {"kind": "always_best"},
                {"kind": "always_cheapest"},
                {"kind": "oracle"},
                {"kind": "cct_router", "registry": str(self.registry)},
            ],
        }
        doc.update(over)
        return doc

    def _config(self, jobs, *, path=None):
        path = path or (self.base / "refresh.json")
        data = {"schema_version": 1, "jobs": jobs}
        return parse_refresh_config(data, source=path)

    def _routing_job(self, **over):
        job = {
            "name": "routing-hybrid",
            "kind": "routing-eval",
            "preset": str(self.preset),
            "evidence_root": str(self.evidence),
            "cadence_sec": 3600,
            "caps": {"cost_usd": 5.0, "wall_clock_sec": 600},
        }
        job.update(over)
        return job

    def _benchmark_job(self, **over):
        job = {
            "name": "aider-smoke",
            "kind": "benchmark",
            "benchmark": "stub",
            "backend": "stub",
            "model": "test-model",
            "tasks": ["hello-world"],
            "runs": 1,
            "cadence_sec": 3600,
            "caps": {"cost_usd": 2.0, "wall_clock_sec": 300},
        }
        job.update(over)
        return job


# ── configuration ─────────────────────────────────────────────────────


class TestConfig(_Base):
    def test_absent_file_is_off(self) -> None:
        cfg = load_refresh_config(self.base / "missing.json")
        self.assertEqual(cfg.jobs, ())

    def test_valid_config_both_kinds(self) -> None:
        cfg = self._config([self._routing_job(), self._benchmark_job()])
        self.assertEqual([j.name for j in cfg.jobs], ["routing-hybrid", "aider-smoke"])
        routing, bench = cfg.jobs
        self.assertEqual(routing.kind, "routing-eval")
        self.assertEqual(routing.caps.cost_usd, 5.0)
        self.assertEqual(bench.kind, "benchmark")
        self.assertEqual(bench.benchmark.runs, 1)
        self.assertEqual(bench.benchmark.tasks, ("hello-world",))
        self.assertIsNone(bench.benchmark.attempt_timeout_sec)

    def test_closed_schema_and_cap_shape(self) -> None:
        bad_docs = [
            {"schema_version": 2, "jobs": []},
            {"schema_version": True, "jobs": []},
            {"schema_version": 1, "jobs": [], "extra": 1},
            {"schema_version": 1},
            {"schema_version": 1, "jobs": {}},
        ]
        for doc in bad_docs:
            with self.assertRaises(RefreshConfigError):
                parse_refresh_config(doc, source=Path("x"))
        base = self._benchmark_job()
        cases = [
            {**base, "unknown": 1},
            {**base, "name": ""},
            {**base, "name": "../escape"},
            {**base, "kind": "other"},
            {**base, "cadence_sec": 0},
            {**base, "cadence_sec": -5},
            {**base, "caps": None},
            {**base, "caps": {"cost_usd": 1}},
            {**base, "caps": {"cost_usd": 1, "wall_clock_sec": 1, "extra": 1}},
            {**base, "caps": {"cost_usd": 0, "wall_clock_sec": 1}},
            {**base, "caps": {"cost_usd": 1, "wall_clock_sec": -1}},
            {**base, "caps": {"cost_usd": True, "wall_clock_sec": 1}},
            {**base, "caps": {"cost_usd": "1", "wall_clock_sec": 1}},
            {**base, "tasks": []},
            {**base, "tasks": ["a", "a"]},
            {**base, "runs": 0},
            {**base, "runs": True},
            {**base, "attempt_timeout_sec": 0},
            {**base, "attempt_timeout_sec": 1.5},
        ]
        for job in cases:
            with self.subTest(job=job), self.assertRaises(RefreshConfigError):
                self._config([job])
        # duplicate names
        with self.assertRaises(RefreshConfigError):
            self._config([self._benchmark_job(), self._benchmark_job()])
        # routing-eval job is closed too
        with self.assertRaises(RefreshConfigError):
            self._config([self._routing_job(runs=1)])

    def test_invalid_json_and_legacy_home(self) -> None:
        bad = self.base / "bad.json"
        bad.write_text("{nope", encoding="utf-8")
        with self.assertRaises(RefreshConfigError):
            load_refresh_config(bad)
        home = self.base / "home"
        (home / ".code-copilot-team").mkdir(parents=True)
        (home / ".code-copilot-team" / "refresh.json").write_text(
            '{"schema_version": 1, "jobs": []}', encoding="utf-8"
        )
        with mock.patch.dict(os.environ, {"HOME": str(home)}, clear=False):
            os.environ.pop("CCT_HOME", None)
            with self.assertRaisesRegex(RefreshConfigError, "cct home migrate"):
                load_refresh_config()
            # a refresh-state.json or refresh.lock left in the old home
            # refuses the command instead of creating a shadowing entry
            (home / ".code-copilot-team" / "refresh.json").unlink()
            for legacy in ("refresh-state.json", "refresh.lock"):
                (home / ".code-copilot-team" / legacy).write_text("{}", encoding="utf-8")
                out, err = io.StringIO(), io.StringIO()
                rc = run_cli(["--dry-run"], out=out, err=err, repo_root=_REPO,
                             state_path=home / ".cct" / "refresh-state.json",
                             lock_path=home / ".cct" / "refresh.lock",
                             config_path=home / ".cct" / "refresh.json",
                             analytics_cfg=self.analytics)
                self.assertEqual(rc, 2)
                self.assertIn("cct home migrate", err.getvalue())
                self.assertFalse((home / ".cct" / legacy).exists())
                (home / ".code-copilot-team" / legacy).unlink()


class TestValidation(_Base):
    def test_routing_job_validates_and_derives(self) -> None:
        cfg = self._config([self._routing_job()])
        validated = validate_config(cfg, self.analytics, repo_root=_REPO)
        v = validated["routing-hybrid"]
        self.assertEqual(v.preferred_profile, "preferred")
        self.assertEqual(v.tier2_profiles, frozenset({"t2loc"}))
        self.assertEqual(v.reconciler_id, "preferred")
        self.assertEqual(v.evidence_root, self.evidence.resolve())
        self.assertTrue(v.task_set_revision.startswith("sha256:"))
        self.assertTrue(v.toolchain_digest.startswith("sha256:"))
        self.assertEqual(v.profiles["preferred"]["model"], "sonnet")
        self.assertTrue(v.harness_version is None or isinstance(v.harness_version, str))
        self.assertTrue(v.harness_sha is None or isinstance(v.harness_sha, str))

    def test_routing_job_refusals(self) -> None:
        # evidence root not configured
        analytics = SimpleNamespace(**{**self.analytics.__dict__,
                                       "routing_evidence_roots": ()})
        with self.assertRaisesRegex(RefreshConfigError, "routing_evidence_roots"):
            validate_config(self._config([self._routing_job()]), analytics, repo_root=_REPO)
        other = self.base / "other-evidence"
        other.mkdir()
        analytics = SimpleNamespace(**{**self.analytics.__dict__,
                                       "routing_evidence_roots": (str(other),)})
        with self.assertRaisesRegex(RefreshConfigError, "evidence_root"):
            validate_config(self._config([self._routing_job()]), analytics, repo_root=_REPO)
        # missing calibration root
        calib = dict(self.analytics.routing_calibration)
        calib["root"] = ""
        analytics = SimpleNamespace(**{**self.analytics.__dict__,
                                       "routing_calibration": calib})
        with self.assertRaisesRegex(RefreshConfigError, "routing_calibration.root"):
            validate_config(self._config([self._routing_job()]), analytics, repo_root=_REPO)
        # calibration root overlapping evidence root
        calib = dict(self.analytics.routing_calibration)
        calib["root"] = str(self.evidence / "cal")
        analytics = SimpleNamespace(**{**self.analytics.__dict__,
                                       "routing_calibration": calib})
        with self.assertRaisesRegex(RefreshConfigError, "calibration"):
            validate_config(self._config([self._routing_job()]), analytics, repo_root=_REPO)
        # unknown preset
        with self.assertRaisesRegex(RefreshConfigError, "preset"):
            validate_config(self._config([self._routing_job(preset="nope")]),
                            self.analytics, repo_root=_REPO)
        # registry missing
        self.registry.unlink()
        with self.assertRaisesRegex(RefreshConfigError, "registry"):
            validate_config(self._config([self._routing_job()]),
                            self.analytics, repo_root=_REPO)

    def test_benchmark_job_validates(self) -> None:
        cfg = self._config([self._benchmark_job()])
        validated = validate_config(cfg, self.analytics, repo_root=_REPO)
        v = validated["aider-smoke"]
        self.assertEqual(v.runs_root, self.runs_root.resolve())
        self.assertEqual(v.dsn, self.dsn)
        # unknown adapter / backend / task
        with self.assertRaisesRegex(RefreshConfigError, "benchmark"):
            validate_config(self._config([self._benchmark_job(benchmark="nope")]),
                            self.analytics, repo_root=_REPO)
        with self.assertRaisesRegex(RefreshConfigError, "backend"):
            validate_config(self._config([self._benchmark_job(backend="nope")]),
                            self.analytics, repo_root=_REPO)
        with self.assertRaisesRegex(RefreshConfigError, "task"):
            validate_config(self._config([self._benchmark_job(tasks=["nope"])]),
                            self.analytics, repo_root=_REPO)
        analytics = SimpleNamespace(**{**self.analytics.__dict__,
                                       "benchmark_runs_root": ""})
        with self.assertRaisesRegex(RefreshConfigError, "benchmark_runs_root"):
            validate_config(self._config([self._benchmark_job()]), analytics, repo_root=_REPO)
        analytics = SimpleNamespace(**{**self.analytics.__dict__,
                                       "benchmark_runs_root": str(self.base / "missing")})
        with self.assertRaisesRegex(RefreshConfigError, "benchmark_runs_root"):
            validate_config(self._config([self._benchmark_job()]), analytics, repo_root=_REPO)
        analytics = SimpleNamespace(**{**self.analytics.__dict__, "dsn": ""})
        with self.assertRaisesRegex(RefreshConfigError, "store"):
            validate_config(self._config([self._benchmark_job()]), analytics, repo_root=_REPO)

    def test_one_broken_job_refuses_before_any_run(self) -> None:
        cfg = self._config([
            self._benchmark_job(),
            self._benchmark_job(name="broken", tasks=["nope"]),
        ])
        cfg.path.write_text(json.dumps({
            "schema_version": 1,
            "jobs": [self._benchmark_job(),
                     self._benchmark_job(name="broken", tasks=["nope"])],
        }), encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        rc = run_cli([], out=out, err=err, repo_root=_REPO,
                     config_path=cfg.path, state_path=self.base / "state.json",
                     lock_path=self.base / "lock", analytics_cfg=self.analytics)
        self.assertEqual(rc, 2)
        self.assertIn("task", err.getvalue())
        self.assertFalse((self.base / "state.json").exists())


    def test_arc_preflight_refuses_before_spending(self) -> None:
        def validate_doc(doc, *, analytics=None, registry_text=_REGISTRY):
            self.registry.write_text(registry_text, encoding="utf-8")
            self.preset.write_text(json.dumps(doc), encoding="utf-8")
            cfg = self._config([self._routing_job()])
            return validate_config(cfg, analytics or self.analytics,
                                   repo_root=_REPO)

        base_doc = self._preset_doc()
        validate_doc(base_doc)  # the fixture itself is feasible
        cases = [
            (self._preset_doc(event_stream=[
                {"at_task_index": 0, "outcome": "quota_exhausted",
                 "reset_at": "2000-01-01T00:00:00Z"}]),
             "first task"),
            (self._preset_doc(event_stream=[]), "quota_exhausted"),
            (self._preset_doc(event_stream=[
                {"at_task_index": 1, "outcome": "quota_exhausted",
                 "reset_at": "2999-01-01T00:00:00Z"}]),
             "reset_at must be a past"),
            (self._preset_doc(tier1_only_tasks=[]), "tier1_only_tasks"),
            (self._preset_doc(delegate_tasks=[]), "delegate_tasks"),
            (self._preset_doc(task=["t0", "t1", "bounded-fix", "t4"],
                              delegate_tasks=["bounded-fix"]),
             "no ordinary task between"),
            (self._preset_doc(task=["t0", "t1", "bounded-fix", "t2", "t4"],
                              delegate_tasks=["bounded-fix"],
                              event_stream=[
                                  {"at_task_index": 3,
                                   "outcome": "quota_exhausted",
                                   "reset_at": "2000-01-01T00:00:00Z"}]),
             "before the quota_exhausted"),
            (self._preset_doc(task=["t0", "t1", "t2", "bounded-fix"],
                              delegate_tasks=["bounded-fix"]),
             "no ordinary task after"),
        ]
        for doc, needle in cases:
            with self.subTest(needle=needle):
                with self.assertRaisesRegex(RefreshConfigError, needle):
                    validate_doc(doc)
        # registry preflight: no second tier1 builder, preferred without
        # reconcile, and a tier2 builder not independent of preferred
        start = _REGISTRY.index('[[profiles]]\nid = "fallback"')
        end = _REGISTRY.index('[[profiles]]\nid = "t2loc"')
        no_fallback = _REGISTRY[:start] + _REGISTRY[end:]
        with self.assertRaisesRegex(RefreshConfigError, "second tier1"):
            validate_doc(base_doc, registry_text=no_fallback)
        with self.assertRaisesRegex(RefreshConfigError, "reconcile"):
            validate_doc(base_doc, registry_text=_REGISTRY.replace(
                'roles = ["build", "reconcile"]', 'roles = ["build"]'
            ))
        with self.assertRaisesRegex(RefreshConfigError, "independent"):
            validate_doc(base_doc, registry_text=_REGISTRY.replace(
                'provider = "local-ollama"', 'provider = "anthropic-subscription"'
            ))
        with self.assertRaisesRegex(RefreshConfigError, "tier2 profile"):
            validate_doc(base_doc, registry_text=_REGISTRY.replace(
                'capability_tier = "tier2"', 'capability_tier = "tier1"'
            ).replace('"bounded-build"', '"build"'))

    def test_shipped_hybrid_preset_passes_arc_preflight(self) -> None:
        from benchmark_runner.routing_eval.refresh_runner import (
            arc_feasibility_errors,
            derive_evaluation_params,
        )
        from benchmark_runner.routing_eval.scenario_config import load_scenario_config

        scenario = load_scenario_config(_REPO / "benchmarks" / "presets" / "hybrid-routing.json")
        params = derive_evaluation_params(self.registry)
        self.assertEqual(arc_feasibility_errors(scenario, params), [])


# ── state, cadence, estimates, lock ───────────────────────────────────


class TestStateCadence(_Base):
    def test_due_and_backoff(self) -> None:
        cfg = self._config([self._benchmark_job()])
        job = cfg.jobs[0]
        self.assertTrue(job_is_due(job, None, 1000.0))
        rec = {"last_attempt_at": refresh.iso_from_epoch(1000.0),
               "next_due_at": refresh.iso_from_epoch(4600.0)}
        self.assertFalse(job_is_due(job, rec, 4000.0))
        self.assertTrue(job_is_due(job, rec, 4600.0))
        self.assertEqual(next_due_after(job, 1000.0, STATUS_OK, 0), 4600.0)
        self.assertEqual(next_due_after(job, 1000.0, STATUS_FAILED, 1),
                         1000.0 + 3600 + failure_backoff_sec(1))
        self.assertEqual(failure_backoff_sec(1), refresh.FAILURE_BACKOFF_BASE_SEC)
        self.assertGreater(failure_backoff_sec(2), failure_backoff_sec(1))
        self.assertEqual(
            failure_backoff_sec(99), refresh.FAILURE_BACKOFF_MAX_SEC
        )

    def test_state_round_trip_and_corrupt(self) -> None:
        path = self.base / "state.json"
        state = {"schema_version": 1, "jobs": {"a": {"last_status": "ok"}}}
        save_state(path, state)
        self.assertEqual(load_state(path), state)
        self.assertEqual(load_state(self.base / "missing.json"),
                         {"schema_version": 1, "jobs": {}})
        path.write_text("not json", encoding="utf-8")
        with self.assertRaises(RefreshStateError):
            load_state(path)
        path.write_text('{"schema_version": 1, "jobs": []}', encoding="utf-8")
        with self.assertRaises(RefreshStateError):
            load_state(path)

    def test_plan_estimates_from_history_only(self) -> None:
        cfg = self._config([self._benchmark_job(), self._benchmark_job(name="b")])
        state = {"schema_version": 1, "jobs": {"aider-smoke": {
            "last_attempt_at": refresh.iso_from_epoch(1000.0),
            "next_due_at": refresh.iso_from_epoch(4600.0),
            "last_spend_usd": 1.25,
            "last_spend_provenance": "measured",
            "last_elapsed_sec": 42.0,
        }}}
        plans = plan_jobs(cfg, state, 2000.0)
        first, second = plans
        self.assertFalse(first.due)
        self.assertEqual(first.next_due_at, refresh.iso_from_epoch(4600.0))
        self.assertEqual(first.estimate_usd, 1.25)
        self.assertEqual(first.estimate_elapsed_sec, 42.0)
        self.assertTrue(second.due)
        self.assertIsNone(second.estimate_usd)
        lines = format_plan(plans)
        self.assertIn("1 due", lines[0])
        self.assertIn("estimate: cost $1.25, measured / duration 42.0s", lines[1])
        self.assertIn("cost unknown (no prior run)", lines[2])

    def test_lock_is_single_flight(self) -> None:
        path = self.base / "refresh.lock"
        with refresh_lock(path):
            with self.assertRaises(RefreshBusyError):
                with refresh_lock(path):
                    pass
        with refresh_lock(path):
            pass


# ── budget and partial results ────────────────────────────────────────


class TestBudget(_Base):
    def test_charges_and_cap_checks(self) -> None:
        clock = [0.0]
        budget = JobBudget.start(
            Caps(cost_usd=1.0, wall_clock_sec=10.0), clock=lambda: clock[0]
        )
        budget.check()
        budget.charge(0.4, "measured")
        budget.charge(0.2, "estimated")
        self.assertAlmostEqual(budget.spent_usd, 0.6)
        self.assertEqual(budget.spend_provenance, "mixed")
        clock[0] = 10.0
        with self.assertRaises(BudgetExceeded) as ctx:
            budget.check()
        self.assertEqual(ctx.exception.reason, REASON_WALL_CLOCK_CAP)
        clock[0] = 1.0
        budget.charge(0.5, "measured")
        with self.assertRaises(BudgetExceeded) as ctx:
            budget.check()
        self.assertEqual(ctx.exception.reason, REASON_COST_CAP)

    def test_unavailable_spend_stops(self) -> None:
        budget = JobBudget.start(Caps(cost_usd=5.0, wall_clock_sec=10.0),
                                 clock=lambda: 0.0)
        with self.assertRaises(BudgetExceeded) as ctx:
            budget.charge(None, "unavailable")
        self.assertEqual(ctx.exception.reason, REASON_SPEND_UNAVAILABLE)
        with self.assertRaises(BudgetExceeded):
            budget.charge(float("nan"), "measured")
        with self.assertRaises(BudgetExceeded):
            budget.charge(-1.0, "measured")

    def test_record_routing_run_and_cell(self) -> None:
        budget = JobBudget.start(Caps(cost_usd=5.0, wall_clock_sec=10.0),
                                 clock=lambda: 0.0)
        budget.record_routing_run({
            "task_id": "t", "cost": {"value": 0.25, "provenance": "measured"},
        })
        cell = SimpleNamespace(cost_value=0.5, cost_provenance="estimated")
        budget.record_cell(cell)
        self.assertEqual(len(budget.completed_records), 1)
        self.assertEqual(len(budget.completed_cells), 1)
        self.assertEqual(budget.spent_usd, 0.75)


# ── job execution ─────────────────────────────────────────────────────


class _Published:
    def __init__(self, set_id: str, existed: bool = False):
        self.set_id = set_id
        self.existed = existed


class _RoutingExecutor(RefreshExecutor):
    """Routing job with the publish + calibration boundaries faked."""

    def __init__(self, *args, publish=None, calibration=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._publish_impl = publish
        self._calibration_impl = calibration

    def _publish_routing_set(self, job, validated, budget, workdir):
        return self._publish_impl(job, validated, budget, workdir)

    def _run_calibration(self, analytics_cfg):
        if self._calibration_impl is None:
            return {"written": True, "report_name": "evaluation.json"}
        return self._calibration_impl(analytics_cfg)


class TestRoutingJob(_Base):
    def _executor(self, cfg, state, *, publish, calibration=None, now=1000.0, mono=lambda: 0.0):
        validated = validate_config(cfg, self.analytics, repo_root=_REPO)
        return _RoutingExecutor(
            cfg, self.analytics, validated, state,
            repo_root=_REPO, state_path=self.base / "state.json",
            now=lambda: now, monotonic=mono,
            publish=publish, calibration=calibration,
        )

    def test_success_publishes_and_records(self) -> None:
        cfg = self._config([self._routing_job()])
        state = refresh.empty_state()
        order: list[str] = []

        def publish(job, v, budget, wd):
            order.append("publish")
            budget.charge(0.5, "measured")
            return _Published("set-" + "a" * 8)

        def calibrate(_cfg):
            # the held-out evaluation runs AFTER the set is published
            self.assertEqual(order, ["publish"])
            order.append("calibrate")
            return {"written": True, "report_name": "evaluation.json"}

        executor = self._executor(
            cfg, state, publish=publish, calibration=calibrate,
        )
        results = executor.run(now=1000.0)
        job, outcome, due = results[0]
        self.assertTrue(due)
        self.assertEqual(outcome.status, STATUS_OK)
        self.assertEqual(outcome.evidence_set_id, "set-" + "a" * 8)
        self.assertTrue(outcome.evaluation_ok)
        self.assertEqual(outcome.spend_usd, 0.5)
        self.assertEqual(order, ["publish", "calibrate"])
        rec = record_for(state, job.name)
        self.assertEqual(rec["last_status"], STATUS_OK)
        self.assertEqual(rec["consecutive_failures"], 0)
        self.assertEqual(rec["last_outcome"]["kind"], "evidence_set")
        self.assertEqual(rec["last_outcome"]["evidence_set_id"], outcome.evidence_set_id)
        self.assertEqual(rec["last_provenance"]["harness_version"],
                         outcome.provenance["harness_version"])
        self.assertEqual(refresh.parse_iso(rec["next_due_at"]), 1000.0 + 3600)
        # reload from disk (state was saved atomically)
        self.assertEqual(record_for(load_state(self.base / "state.json"), job.name),
                         rec)
        # not due on a second pass
        again = executor.run(now=2000.0)
        self.assertEqual(again[0][1], None)
        self.assertFalse(again[0][2])

    def test_calibration_failure_keeps_the_published_set(self) -> None:
        cfg = self._config([self._routing_job()])
        state = refresh.empty_state()

        def calib(_cfg):
            raise RuntimeError("no corpus")

        executor = self._executor(
            cfg, state,
            publish=lambda job, v, budget, wd: _Published("set-1"),
            calibration=calib,
        )
        job, outcome, _ = executor.run(now=1000.0)[0]
        self.assertEqual(outcome.status, STATUS_FAILED)
        self.assertEqual(outcome.evidence_set_id, "set-1")
        self.assertFalse(outcome.evaluation_ok)
        self.assertIn("calibration evaluation failed", outcome.reason)
        rec = record_for(state, job.name)
        self.assertEqual(rec["last_status"], STATUS_FAILED)
        self.assertEqual(rec["last_outcome"]["evidence_set_id"], "set-1")
        self.assertEqual(rec["consecutive_failures"], 1)
        self.assertGreater(
            refresh.parse_iso(rec["next_due_at"]),
            1000.0 + 3600,
        )

    def test_cost_cap_writes_hidden_partial_never_discovered(self) -> None:
        from session_analytics.routing_evidence import load_evidence_sets

        cfg = self._config([self._routing_job(caps={"cost_usd": 1.0, "wall_clock_sec": 600})])
        state = refresh.empty_state()

        def publish(job, v, budget, wd):
            budget.check()
            budget.record_routing_run({
                "task_id": "t0", "trial": 0,
                "cost": {"value": 0.6, "provenance": "measured"},
            })
            budget.record_routing_run({
                "task_id": "t1", "trial": 0,
                "cost": {"value": 0.6, "provenance": "measured"},
            })
            budget.check()  # spent 1.2 >= cap 1.0 → cost_cap
            raise AssertionError("unreachable")

        executor = self._executor(cfg, state, publish=publish)
        job, outcome, _ = executor.run(now=1000.0)[0]
        self.assertEqual(outcome.status, STATUS_CAPPED)
        self.assertEqual(outcome.reason, REASON_COST_CAP)
        self.assertEqual(outcome.spend_usd, 1.2)
        self.assertIsNotNone(outcome.partial_path)
        partial = Path(outcome.partial_path)
        self.assertEqual(partial.parent, self.evidence.resolve())
        self.assertTrue(partial.name.startswith(refresh.PARTIAL_DIR_PREFIX))
        doc = json.loads((partial / C.PARTIAL_MARKER_FILENAME).read_text(encoding="utf-8"))
        self.assertTrue(doc["partial"])
        self.assertEqual(doc["reason"], REASON_COST_CAP)
        self.assertEqual(doc["caps"], {"cost_usd": 1.0, "wall_clock_sec": 600})
        self.assertEqual(doc["spend_usd"], 1.2)
        self.assertEqual(len(doc["records"]), 2)
        # hidden from evidence discovery, and no valid set exists
        self.assertEqual(load_evidence_sets([self.evidence]), [])
        rec = record_for(state, job.name)
        self.assertEqual(rec["last_outcome"]["kind"], "partial")
        self.assertEqual(rec["last_outcome"]["reason"], REASON_COST_CAP)
        self.assertEqual(rec["consecutive_failures"], 1)

    def test_wall_clock_cap_partial(self) -> None:
        cfg = self._config([self._routing_job(caps={"cost_usd": 5.0, "wall_clock_sec": 60})])
        state = refresh.empty_state()
        clock = [0.0]

        def publish(job, v, budget, wd):
            budget.check()
            clock[0] = 61.0
            budget.check()
            raise AssertionError("unreachable")

        executor = self._executor(cfg, state, publish=publish, mono=lambda: clock[0])
        job, outcome, _ = executor.run(now=1000.0)[0]
        self.assertEqual(outcome.status, STATUS_CAPPED)
        self.assertEqual(outcome.reason, REASON_WALL_CLOCK_CAP)
        self.assertTrue(Path(outcome.partial_path).is_dir())

    def test_unaccountable_spend_partial(self) -> None:
        cfg = self._config([self._routing_job()])
        state = refresh.empty_state()

        def publish(job, v, budget, wd):
            budget.record_routing_run({
                "task_id": "t0", "cost": {"value": None, "provenance": "unavailable"},
            })
            raise AssertionError("unreachable")

        executor = self._executor(cfg, state, publish=publish)
        _, outcome, _ = executor.run(now=1000.0)[0]
        self.assertEqual(outcome.status, STATUS_CAPPED)
        self.assertEqual(outcome.reason, REASON_SPEND_UNAVAILABLE)

    def test_job_failure_recorded_not_crashed(self) -> None:
        cfg = self._config([self._routing_job()])
        state = refresh.empty_state()

        def publish(job, v, budget, wd):
            raise RuntimeError("boom")

        executor = self._executor(cfg, state, publish=publish)
        job, outcome, _ = executor.run(now=1000.0)[0]
        self.assertEqual(outcome.status, STATUS_FAILED)
        self.assertIn("boom", outcome.reason)
        # a failed routing run leaves a hidden partial marked run_failed
        self.assertIsNotNone(outcome.partial_path)
        partial = Path(outcome.partial_path)
        self.assertTrue(partial.name.startswith(refresh.PARTIAL_DIR_PREFIX))
        doc = json.loads((partial / C.PARTIAL_MARKER_FILENAME).read_text(encoding="utf-8"))
        self.assertTrue(doc["partial"])
        self.assertEqual(doc["reason"], refresh.REASON_RUN_FAILED)
        rec = record_for(state, job.name)
        self.assertEqual(rec["last_status"], STATUS_FAILED)
        self.assertEqual(rec["consecutive_failures"], 1)
        self.assertEqual(rec["last_outcome"]["kind"], "partial")
        self.assertEqual(rec["last_outcome"]["reason"], refresh.REASON_RUN_FAILED)
        self.assertIn("boom", rec["last_outcome"]["error"])

    def test_failed_routing_reason_is_scrubbed(self) -> None:
        cfg = self._config([self._routing_job()])
        state = refresh.empty_state()
        secret = "super-secret-hybrid-probe-value"

        def publish(job, v, budget, wd):
            raise RuntimeError(f"supervisor stderr: auth {secret} rejected")

        executor = self._executor(cfg, state, publish=publish)
        with mock.patch.dict(os.environ, {"HYBRID_KEY": secret}):
            job, outcome, _ = executor.run(now=1000.0)[0]
        self.assertEqual(outcome.status, STATUS_FAILED)
        self.assertNotIn(secret, outcome.reason)
        self.assertIn("REDACTED", outcome.reason)
        state_text = (self.base / "state.json").read_text(encoding="utf-8")
        self.assertNotIn(secret, state_text)
        partial_text = (Path(outcome.partial_path) / C.PARTIAL_MARKER_FILENAME).read_text(encoding="utf-8")
        self.assertNotIn(secret, partial_text)

    def test_wall_deadline_failure_is_capped_wall_partial(self) -> None:
        cfg = self._config([self._routing_job(
            caps={"cost_usd": 5.0, "wall_clock_sec": 60})])
        state = refresh.empty_state()
        clock = [0.0]

        def publish(job, v, budget, wd):
            clock[0] = 61.0
            raise RuntimeError("child exceeded the refresh wall budget")

        executor = self._executor(cfg, state, publish=publish,
                                  mono=lambda: clock[0])
        job, outcome, _ = executor.run(now=1000.0)[0]
        self.assertEqual(outcome.status, STATUS_CAPPED)
        self.assertEqual(outcome.reason, STATUS_CAPPED and REASON_WALL_CLOCK_CAP)
        self.assertIsNotNone(outcome.partial_path)
        doc = json.loads((Path(outcome.partial_path) / C.PARTIAL_MARKER_FILENAME).read_text(encoding="utf-8"))
        self.assertEqual(doc["reason"], REASON_WALL_CLOCK_CAP)

    def test_interrupted_state_is_normalized_to_failure_with_backoff(self) -> None:
        cfg = self._config([self._routing_job()])
        job = cfg.jobs[0]
        validated = validate_config(cfg, self.analytics, repo_root=_REPO)
        state_path = self.base / "state.json"
        interrupted_at = 1000.0
        save_state(state_path, {"schema_version": 1, "jobs": {job.name: {
            "last_attempt_at": refresh.iso_from_epoch(interrupted_at),
            "last_status": refresh.STATUS_IN_PROGRESS,
            "consecutive_failures": 0,
        }}})
        state = load_state(state_path)
        # dry-run treats the leftover in_progress as an interrupted failure
        plan = plan_jobs(cfg, state, interrupted_at + 100.0)[0]
        self.assertFalse(plan.due)
        expected_next = refresh.iso_from_epoch(
            interrupted_at + job.cadence_sec + refresh.FAILURE_BACKOFF_BASE_SEC
        )
        self.assertEqual(plan.next_due_at, expected_next)
        self.assertEqual(load_state(state_path)["jobs"][job.name]["last_status"],
                         refresh.STATUS_IN_PROGRESS)  # dry-run wrote nothing

        seen = {}

        def publish(job_, v, budget, wd):
            mid = load_state(state_path)["jobs"][job_.name]
            seen["mid"] = mid
            return _Published("set-interrupted")

        executor = _RoutingExecutor(
            cfg, self.analytics, validated, state,
            repo_root=_REPO, state_path=state_path,
            now=lambda: interrupted_at + 100.0, monotonic=lambda: 0.0,
            publish=publish,
        )
        results = executor.run()
        self.assertEqual(results[0][1], None)  # not due: backoff saved
        rec = record_for(load_state(state_path), job.name)
        self.assertEqual(rec["last_status"], STATUS_FAILED)
        self.assertEqual(rec["last_reason"], refresh.REASON_INTERRUPTED)
        self.assertEqual(rec["consecutive_failures"], 1)
        self.assertEqual(rec["next_due_at"], expected_next)

        # once the backoff has elapsed the job runs, with the attempt
        # recorded in_progress BEFORE publish starts and ok afterwards
        run_at = interrupted_at + job.cadence_sec + refresh.FAILURE_BACKOFF_BASE_SEC
        executor2 = _RoutingExecutor(
            cfg, self.analytics, validated, load_state(state_path),
            repo_root=_REPO, state_path=state_path,
            now=lambda: run_at, monotonic=lambda: 0.0,
            publish=publish,
        )
        results2 = executor2.run()
        self.assertEqual(results2[0][1].status, STATUS_OK)
        self.assertEqual(seen["mid"]["last_status"], refresh.STATUS_IN_PROGRESS)
        self.assertEqual(seen["mid"]["last_attempt_at"], refresh.iso_from_epoch(run_at))
        final = record_for(load_state(state_path), job.name)
        self.assertEqual(final["last_status"], STATUS_OK)
        self.assertEqual(final["consecutive_failures"], 0)

    def test_each_job_uses_its_own_start_time_for_cadence(self) -> None:
        cfg = self._config([self._routing_job(name="first"),
                            self._routing_job(name="second")])
        state = refresh.empty_state()
        validated = validate_config(cfg, self.analytics, repo_root=_REPO)
        ticks = iter([1000.0, 2500.0])
        executor = _RoutingExecutor(
            cfg, self.analytics, validated, state,
            repo_root=_REPO, state_path=self.base / "state.json",
            now=lambda: next(ticks), monotonic=lambda: 0.0,
            publish=lambda job, v, budget, wd: _Published("set-" + job.name),
        )
        results = executor.run()
        self.assertEqual([o.status for _, o, _ in results], [STATUS_OK, STATUS_OK])
        self.assertEqual(
            refresh.parse_iso(record_for(state, "first")["next_due_at"]),
            1000.0 + 3600,
        )
        self.assertEqual(
            refresh.parse_iso(record_for(state, "second")["next_due_at"]),
            2500.0 + 3600,
        )


class _BenchmarkExecutor(RefreshExecutor):
    """Benchmark job with optional fakes for the runner and store."""

    def __init__(self, *args, run_benchmark_fn=None, open_store_fn=None,
                 correlate_fn=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._run_impl = run_benchmark_fn
        self._open_impl = open_store_fn
        self._corr_impl = correlate_fn

    def _run_benchmark(self, benchmark, backend, model, *, runs, runs_root,
                       task_filter, attempt_timeout_seconds, attempt_guard):
        if self._run_impl is not None:
            return self._run_impl(
                benchmark, backend, model, runs=runs, runs_root=runs_root,
                task_filter=task_filter,
                attempt_timeout_seconds=attempt_timeout_seconds,
                attempt_guard=attempt_guard,
            )
        return super()._run_benchmark(
            benchmark, backend, model, runs=runs, runs_root=runs_root,
            task_filter=task_filter,
            attempt_timeout_seconds=attempt_timeout_seconds,
            attempt_guard=attempt_guard,
        )

    def _open_store(self, dsn):
        if self._open_impl is not None:
            return self._open_impl(dsn)
        return super()._open_store(dsn)

    def _correlate(self, db, runs_root):
        if self._corr_impl is not None:
            return self._corr_impl(db, runs_root)
        return super()._correlate(db, runs_root)


class TestBenchmarkJob(_Base):
    def _executor(self, cfg, state, **kwargs):
        validated = validate_config(cfg, self.analytics, repo_root=_REPO)
        return _BenchmarkExecutor(
            cfg, self.analytics, validated, state,
            repo_root=_REPO, state_path=self.base / "state.json",
            now=lambda: 1000.0, monotonic=lambda: 0.0, **kwargs,
        )

    def test_stub_subset_runs_correlates_and_lands_in_store(self) -> None:
        cfg = self._config([self._benchmark_job()])
        state = refresh.empty_state()
        executor = self._executor(cfg, state)
        job, outcome, _ = executor.run(now=1000.0)[0]
        self.assertEqual(outcome.status, STATUS_OK, outcome.reason)
        self.assertIsNotNone(outcome.run_dir)
        run_dir = Path(outcome.run_dir)
        self.assertTrue(run_dir.is_dir())
        self.assertFalse((run_dir / C.PARTIAL_MARKER_FILENAME).exists())
        self.assertEqual(outcome.spend_usd, 0.0)
        self.assertEqual(outcome.spend_provenance, "estimated")
        rec = record_for(state, job.name)
        self.assertEqual(rec["last_outcome"]["kind"], "benchmark_run")
        # the store has the attempt row
        from session_analytics.relational.db import Database

        db = Database.connect(self.dsn)
        try:
            rows = db.query(f"SELECT result FROM {C.TBL_BENCHMARK_RESULT}")
        finally:
            db.close()
        self.assertEqual([r[0] for r in rows], ["pass"])

    def test_in_progress_marker_written_at_start_and_removed_on_success(self) -> None:
        cfg = self._config([self._benchmark_job()])
        state = refresh.empty_state()
        correlated = []
        seen = {}

        def fake_run(benchmark, backend, model, *, runs, runs_root, task_filter,
                     attempt_timeout_seconds, attempt_guard):
            run_dir = Path(runs_root) / "run-success"
            run_dir.mkdir(parents=True)
            attempt_guard.run_started(run_dir)
            marker = run_dir / C.PARTIAL_MARKER_FILENAME
            doc = json.loads(marker.read_text(encoding="utf-8"))
            seen["start_reason"] = doc["reason"]
            seen["start_partial"] = doc["partial"]
            attempt = run_dir / "hello-world" / "attempt-01-run-001"
            attempt.mkdir(parents=True)
            (attempt / C.RUN_RECORD_FILENAME).write_text(
                json.dumps({"benchmark_id": "stub", "task_id": "hello-world"}),
                encoding="utf-8",
            )
            (attempt / C.SCORE_FILENAME).write_text(
                json.dumps({"result": "pass", "benchmark_id": "stub",
                            "task_id": "hello-world"}),
                encoding="utf-8",
            )
            return run_dir

        executor = self._executor(
            cfg, state, run_benchmark_fn=fake_run,
            correlate_fn=lambda db, root: correlated.append(root),
        )
        job, outcome, _ = executor.run(now=1000.0)[0]
        self.assertEqual(outcome.status, STATUS_OK, outcome.reason)
        self.assertEqual(seen["start_reason"], refresh.REASON_IN_PROGRESS)
        self.assertTrue(seen["start_partial"])
        self.assertFalse(
            (Path(outcome.run_dir) / C.PARTIAL_MARKER_FILENAME).exists()
        )
        self.assertEqual(correlated, [self.runs_root.resolve()])

    def test_cost_cap_marks_run_partial_and_correlate_skips_it(self) -> None:
        cfg = self._config([self._benchmark_job(
            caps={"cost_usd": 1.0, "wall_clock_sec": 300})])
        state = refresh.empty_state()
        calls = []

        def fake_run(benchmark, backend, model, *, runs, runs_root, task_filter,
                     attempt_timeout_seconds, attempt_guard):
            run_dir = Path(runs_root) / "20261222T000000Z-stub-stub-001"
            run_dir.mkdir(parents=True)
            attempt_guard.run_started(run_dir)
            marker = run_dir / C.PARTIAL_MARKER_FILENAME
            self.assertEqual(
                json.loads(marker.read_text(encoding="utf-8"))["reason"],
                refresh.REASON_IN_PROGRESS,
            )
            for i, cost in enumerate((0.6, 0.6)):
                attempt_guard.before_attempt()
                attempt_dir = run_dir / "hello-world" / f"attempt-{i:02d}-run-001"
                attempt_dir.mkdir(parents=True)
                (attempt_dir / "transcript.json").write_text(
                    json.dumps({"type": "result", "total_cost_usd": cost}),
                    encoding="utf-8",
                )
                (attempt_dir / C.RUN_RECORD_FILENAME).write_text(
                    json.dumps({"benchmark_id": "stub", "task_id": "hello-world"}),
                    encoding="utf-8",
                )
                (attempt_dir / C.SCORE_FILENAME).write_text(
                    json.dumps({"result": "pass"}), encoding="utf-8",
                )
                attempt_guard.after_attempt(attempt_dir)
            attempt_guard.before_attempt()  # spent 1.2 >= cap 1.0
            raise AssertionError("unreachable")

        correlated = []
        executor = self._executor(
            cfg, state, run_benchmark_fn=fake_run,
            correlate_fn=lambda db, root: correlated.append(root),
        )
        job, outcome, _ = executor.run(now=1000.0)[0]
        self.assertEqual(outcome.status, STATUS_CAPPED)
        self.assertEqual(outcome.reason, REASON_COST_CAP)
        run_dir = Path(outcome.run_dir)
        marker = run_dir / C.PARTIAL_MARKER_FILENAME
        self.assertTrue(marker.is_file())
        doc = json.loads(marker.read_text(encoding="utf-8"))
        self.assertTrue(doc["partial"])
        self.assertEqual(doc["reason"], REASON_COST_CAP)
        self.assertEqual(correlated, [])  # never correlated
        # correlate itself skips the marked run
        from session_analytics import correlate as cor
        yielded = list(cor.iter_run_records(self.runs_root))
        self.assertEqual(yielded, [])
        from session_analytics.relational.db import Database, apply_ddl
        db = Database.connect(self.dsn)
        try:
            apply_ddl(db)
            stats = cor.run(db, self.runs_root)
            rows = db.query(f"SELECT COUNT(*) FROM {C.TBL_BENCHMARK_RESULT}")
        finally:
            db.close()
        self.assertEqual(rows[0][0], 0)
        self.assertEqual(stats.runs_stored, 0)

    def test_unaccountable_attempt_marks_partial(self) -> None:
        cfg = self._config([self._benchmark_job()])
        state = refresh.empty_state()

        def fake_run(benchmark, backend, model, *, runs, runs_root, task_filter,
                     attempt_timeout_seconds, attempt_guard):
            run_dir = Path(runs_root) / "run-unaccountable"
            run_dir.mkdir(parents=True)
            attempt_guard.run_started(run_dir)
            attempt_guard.before_attempt()
            attempt_dir = run_dir / "t" / "attempt-01-run-001"
            attempt_dir.mkdir(parents=True)
            (attempt_dir / "stats.json").write_text(
                json.dumps({"tokens_input": None, "tokens_output": None}),
                encoding="utf-8",
            )
            attempt_guard.after_attempt(attempt_dir)
            return run_dir

        executor = self._executor(cfg, state, run_benchmark_fn=fake_run)
        _, outcome, _ = executor.run(now=1000.0)[0]
        self.assertEqual(outcome.status, STATUS_CAPPED)
        self.assertEqual(outcome.reason, REASON_SPEND_UNAVAILABLE)
        marker = Path(outcome.run_dir) / C.PARTIAL_MARKER_FILENAME
        self.assertTrue(marker.is_file())

    def test_correlate_skips_only_partial_trees(self) -> None:
        from session_analytics import correlate as cor
        from session_analytics.relational.db import Database, apply_ddl

        normal = self.runs_root / "normal-run"
        partial = self.runs_root / "partial-run"
        for root in (normal, partial):
            attempt = root / "task" / "attempt-01-run-001"
            attempt.mkdir(parents=True)
            (attempt / C.RUN_RECORD_FILENAME).write_text(
                json.dumps({"benchmark_id": "stub", "task_id": "task",
                            "backend_id": "stub"}),
                encoding="utf-8",
            )
            (attempt / C.SCORE_FILENAME).write_text(
                json.dumps({"result": "pass", "benchmark_id": "stub",
                            "task_id": "task"}),
                encoding="utf-8",
            )
        (partial / C.PARTIAL_MARKER_FILENAME).write_text(
            json.dumps({"partial": True}), encoding="utf-8"
        )
        yielded = list(cor.iter_run_records(self.runs_root))
        self.assertEqual(len(yielded), 1)
        self.assertIn("normal-run", yielded[0].run_dir)
        db = Database.connect(self.dsn)
        try:
            apply_ddl(db)
            cor.run(db, self.runs_root)
            rows = db.query(f"SELECT run_dir FROM {C.TBL_BENCHMARK_RESULT}")
        finally:
            db.close()
        self.assertEqual(len(rows), 1)
        self.assertIn("normal-run", rows[0][0])

    def test_failed_run_is_marked_partial_and_never_ingested(self) -> None:
        cfg = self._config([self._benchmark_job()])
        state = refresh.empty_state()
        correlated = []

        def fake_run(benchmark, backend, model, *, runs, runs_root, task_filter,
                     attempt_timeout_seconds, attempt_guard):
            run_dir = Path(runs_root) / "run-failed"
            run_dir.mkdir(parents=True)
            attempt_guard.run_started(run_dir)
            attempt = run_dir / "hello-world" / "attempt-01-run-001"
            attempt.mkdir(parents=True)
            (attempt / C.RUN_RECORD_FILENAME).write_text(
                json.dumps({"benchmark_id": "stub", "task_id": "hello-world"}),
                encoding="utf-8",
            )
            (attempt / C.SCORE_FILENAME).write_text(
                json.dumps({"result": "pass", "benchmark_id": "stub",
                            "task_id": "hello-world"}),
                encoding="utf-8",
            )
            raise RuntimeError("backend crashed after writing an attempt")

        executor = self._executor(
            cfg, state, run_benchmark_fn=fake_run,
            correlate_fn=lambda db, root: correlated.append(root),
        )
        job, outcome, _ = executor.run(now=1000.0)[0]
        self.assertEqual(outcome.status, STATUS_FAILED)
        self.assertIn("backend crashed", outcome.reason)
        self.assertEqual(correlated, [])  # the failed job never correlates
        marker = Path(outcome.run_dir) / C.PARTIAL_MARKER_FILENAME
        self.assertIsNotNone(outcome.partial_path)
        self.assertEqual(Path(outcome.partial_path), marker)
        doc = json.loads(marker.read_text(encoding="utf-8"))
        self.assertTrue(doc["partial"])
        self.assertEqual(doc["reason"], refresh.REASON_RUN_FAILED)
        rec = record_for(state, job.name)
        self.assertEqual(rec["last_status"], STATUS_FAILED)
        self.assertEqual(rec["last_outcome"]["kind"], "partial")
        self.assertEqual(rec["last_outcome"]["reason"],
                         refresh.REASON_RUN_FAILED)
        # a later correlate skips the failed run's records
        from session_analytics import correlate as cor

        self.assertEqual(list(cor.iter_run_records(self.runs_root)), [])

    def test_failure_before_run_started_marks_nothing(self) -> None:
        cfg = self._config([self._benchmark_job()])
        state = refresh.empty_state()
        correlated = []

        def fake_run(*args, **kwargs):
            raise RuntimeError("adapter exploded before a run dir")

        executor = self._executor(
            cfg, state, run_benchmark_fn=fake_run,
            correlate_fn=lambda db, root: correlated.append(root),
        )
        _, outcome, _ = executor.run(now=1000.0)[0]
        self.assertEqual(outcome.status, STATUS_FAILED)
        self.assertIsNone(outcome.partial_path)
        self.assertIsNone(outcome.run_dir)
        self.assertEqual(correlated, [])

    def test_attempt_cost_resolution(self) -> None:
        attempt = self.base / "attempt"
        attempt.mkdir()
        # measured transcript wins
        (attempt / "transcript.json").write_text(
            json.dumps({"type": "result", "total_cost_usd": 0.42}),
            encoding="utf-8",
        )
        self.assertEqual(
            resolve_attempt_cost(attempt, "test-model", self.analytics),
            (0.42, "measured"),
        )
        # else tokens x price table
        (attempt / "transcript.json").unlink()
        (attempt / "stats.json").write_text(
            json.dumps({"tokens_input": 1000, "tokens_output": 1000}),
            encoding="utf-8",
        )
        analytics = SimpleNamespace(**{
            **self.analytics.__dict__,
            "pricing": SimpleNamespace(models={
                "test-model": _rate(1.0, 2.0, 0.0, 0.0)
            }),
        })
        value, prov = resolve_attempt_cost(attempt, "test-model", analytics)
        self.assertEqual(prov, "estimated")
        self.assertAlmostEqual(value, 0.003)
        # unknown model → unavailable, never zero
        self.assertEqual(
            resolve_attempt_cost(attempt, "other", analytics),
            (None, "unavailable"),
        )
        self.assertEqual(
            resolve_attempt_cost(attempt, "test-model", self.analytics),
            (0.0, "estimated"),
        )


# ── CLI ───────────────────────────────────────────────────────────────


class _StubExecutor:
    def __init__(self, results):
        self._results = results

    def run(self, *, force=False, only_job=None, now=None):
        return self._results


class TestCli(_Base):
    def test_no_jobs_is_off(self) -> None:
        out, err = io.StringIO(), io.StringIO()
        rc = run_cli(["--dry-run"], out=out, err=err, repo_root=_REPO,
                     config_path=self.base / "none.json",
                     state_path=self.base / "state.json",
                     lock_path=self.base / "lock", analytics_cfg=self.analytics)
        self.assertEqual(rc, 0)
        self.assertIn("no refresh jobs configured", out.getvalue())
        self.assertFalse((self.base / "state.json").exists())
        out2 = io.StringIO()
        rc = run_cli([], out=out2, err=err, repo_root=_REPO,
                     config_path=self.base / "none.json",
                     state_path=self.base / "state.json",
                     lock_path=self.base / "lock", analytics_cfg=self.analytics)
        self.assertEqual(rc, 0)
        self.assertIn("nothing to run", out2.getvalue())

    def test_dry_run_writes_nothing_and_shows_estimates(self) -> None:
        cfg_path = self.base / "refresh.json"
        cfg_path.write_text(json.dumps({
            "schema_version": 1,
            "jobs": [self._benchmark_job()],
        }), encoding="utf-8")
        state_path = self.base / "state.json"
        state = {"schema_version": 1, "jobs": {"aider-smoke": {
            "last_attempt_at": refresh.iso_from_epoch(500.0),
            "next_due_at": refresh.iso_from_epoch(4100.0),
            "last_spend_usd": 0.75,
            "last_spend_provenance": "measured",
            "last_elapsed_sec": 12.0,
        }}}
        save_state(state_path, state)
        out, err = io.StringIO(), io.StringIO()
        rc = run_cli(["--dry-run"], out=out, err=err, repo_root=_REPO,
                     config_path=cfg_path, state_path=state_path,
                     lock_path=self.base / "lock", analytics_cfg=self.analytics,
                     now=lambda: 1000.0)
        self.assertEqual(rc, 0, err.getvalue())
        text = out.getvalue()
        self.assertIn("not due", text)
        self.assertIn("estimate: cost $0.75, measured / duration 12.0s", text)
        self.assertIn("caps $2.00/300s", text)
        self.assertEqual(load_state(state_path), state)

    def test_dry_run_job_filter(self) -> None:
        cfg_path = self.base / "refresh.json"
        cfg_path.write_text(json.dumps({
            "schema_version": 1,
            "jobs": [self._benchmark_job(),
                     self._benchmark_job(name="second", tasks=["hello-world"])],
        }), encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        rc = run_cli(["--dry-run", "--job", "second"], out=out, err=err,
                     repo_root=_REPO, config_path=cfg_path,
                     state_path=self.base / "state.json",
                     lock_path=self.base / "lock",
                     analytics_cfg=self.analytics, now=lambda: 1000.0)
        self.assertEqual(rc, 0, err.getvalue())
        text = out.getvalue()
        self.assertIn("second", text)
        self.assertNotIn("aider-smoke", text)
        self.assertIn("1 job(s)", text)

    def test_force_job_and_exit_codes(self) -> None:
        cfg = self._config([self._benchmark_job(), self._benchmark_job(name="b")])
        cfg.path.write_text(json.dumps({
            "schema_version": 1,
            "jobs": [self._benchmark_job(), self._benchmark_job(name="b")],
        }), encoding="utf-8")
        seen = {}

        class Factory:
            @staticmethod
            def make(config, analytics_cfg, validated, state, **kw):
                class E:
                    def run(self, *, force=False, only_job=None, now=None):
                        seen["force"] = force
                        seen["job"] = only_job
                        results = []
                        for job in config.jobs:
                            if only_job and job.name != only_job:
                                continue
                            outcome = refresh.JobOutcome(
                                name=job.name, kind=job.kind, status=STATUS_OK,
                                spend_usd=0.1, spend_provenance="measured",
                            )
                            results.append((job, outcome, True))
                        return results
                return E()

        factory = lambda *a, **kw: Factory.make(*a, **kw)
        out = io.StringIO()
        rc = run_cli(["--force", "--job", "b"], out=out, err=io.StringIO(),
                     repo_root=_REPO, config_path=cfg.path,
                     state_path=self.base / "state.json",
                     lock_path=self.base / "lock", analytics_cfg=self.analytics,
                     executor_factory=factory)
        self.assertEqual(rc, 0)
        self.assertTrue(seen["force"])
        self.assertEqual(seen["job"], "b")
        self.assertIn("b: ok", out.getvalue())
        # unknown --job is a usage/config error
        out, err = io.StringIO(), io.StringIO()
        rc = run_cli(["--job", "nope"], out=out, err=err, repo_root=_REPO,
                     config_path=cfg.path, state_path=self.base / "state.json",
                     lock_path=self.base / "lock", analytics_cfg=self.analytics,
                     executor_factory=factory)
        self.assertEqual(rc, 2)
        self.assertIn("--job", err.getvalue())
        # busy lock → exit 1
        lock = self.base / "busy.lock"
        with refresh_lock(lock):
            rc = run_cli([], out=io.StringIO(), err=io.StringIO(),
                         repo_root=_REPO, config_path=cfg.path,
                         state_path=self.base / "state.json",
                         lock_path=lock, analytics_cfg=self.analytics,
                         executor_factory=factory)
        self.assertEqual(rc, 1)

    def test_lock_is_taken_before_state_is_read(self) -> None:
        cfg = self._config([self._benchmark_job()])
        cfg.path.write_text(json.dumps({
            "schema_version": 1, "jobs": [self._benchmark_job()],
        }), encoding="utf-8")
        state_path = self.base / "state.json"
        state_path.write_text("not json", encoding="utf-8")
        lock = self.base / "busy2.lock"
        with refresh_lock(lock):
            rc = run_cli([], out=io.StringIO(), err=io.StringIO(),
                         repo_root=_REPO, config_path=cfg.path,
                         state_path=state_path, lock_path=lock,
                         analytics_cfg=self.analytics)
        # busy lock wins: the corrupt state is never read by a second
        # invocation while the first holds the lock
        self.assertEqual(rc, 1)
        # without the lock the corrupt state is a state/config error (2)
        rc2 = run_cli(["--dry-run"], out=io.StringIO(), err=io.StringIO(),
                      repo_root=_REPO, config_path=cfg.path,
                      state_path=state_path, lock_path=lock,
                      analytics_cfg=self.analytics)
        self.assertEqual(rc2, 2)

    def test_failed_job_exit_1(self) -> None:
        cfg = self._config([self._benchmark_job()])
        cfg.path.write_text(json.dumps({
            "schema_version": 1, "jobs": [self._benchmark_job()],
        }), encoding="utf-8")
        factory = lambda *a, **kw: _StubExecutor([(
            cfg.jobs[0],
            refresh.JobOutcome(name="aider-smoke", kind="benchmark",
                               status=STATUS_CAPPED, reason=REASON_COST_CAP,
                               partial_path=str(self.base / "p" / "partial.json")),
            True,
        )])
        out = io.StringIO()
        rc = run_cli([], out=out, err=io.StringIO(), repo_root=_REPO,
                     config_path=cfg.path, state_path=self.base / "state.json",
                     lock_path=self.base / "lock", analytics_cfg=self.analytics,
                     executor_factory=factory)
        self.assertEqual(rc, 1)
        self.assertIn("capped (cost_cap)", out.getvalue())

    def test_sigterm_during_run_exits_143_and_restores_handler(self) -> None:
        import signal

        cfg = self._config([self._benchmark_job()])
        cfg.path.write_text(json.dumps({
            "schema_version": 1, "jobs": [self._benchmark_job()],
        }), encoding="utf-8")

        class InterruptedExecutor:
            def run(self, *, force=False, only_job=None, now=None):
                os.kill(os.getpid(), signal.SIGTERM)
                raise AssertionError("SIGTERM handler did not unwind the run")

        factory = lambda *a, **kw: InterruptedExecutor()
        before = signal.getsignal(signal.SIGTERM)
        err = io.StringIO()
        rc = run_cli([], out=io.StringIO(), err=err, repo_root=_REPO,
                     config_path=cfg.path, state_path=self.base / "state.json",
                     lock_path=self.base / "lock", analytics_cfg=self.analytics,
                     executor_factory=factory)
        self.assertEqual(rc, 143)
        self.assertIn("terminated", err.getvalue())
        self.assertIs(signal.getsignal(signal.SIGTERM), before)

    def test_format_outcome_lines(self) -> None:
        cfg = self._config([self._benchmark_job()])
        job = cfg.jobs[0]
        skipped = format_outcome(job, None, False)
        self.assertIn("skipped (not due)", skipped)
        ok = refresh.JobOutcome(
            name=job.name, kind=job.kind, status=STATUS_OK,
            run_dir="/runs/x", spend_usd=0.5, spend_provenance="measured",
            elapsed_sec=3.0,
        )
        self.assertIn("ok — run /runs/x", format_outcome(job, ok, True))


if __name__ == "__main__":
    unittest.main()
