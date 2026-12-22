# Tasks: scheduled, capped refresh of routing calibration and benchmark evidence (#574)

Each task block lands green on its own. Contracts live in `plan.md`; this
file references them and does not restate them.

## US1 — Configuration, state, cadence, CLI skeleton

**Read first:** `specs/evidence-refresh/plan.md` sections "Config",
"State, cadence, estimates", "CLI"; `spec.md` FR-1..FR-3.

- [ ] `scripts/session_analytics/refresh.py`: config dataclasses
      (`RefreshConfig`, `RefreshJob`, `Caps`), closed-schema validation
      with `RefreshConfigError`, CCT-home path resolution with the
      legacy-home refusal note.
- [ ] State load/atomic save (`~/.cct/refresh-state.json`), due and
      bounded failure-backoff math, history-based dry-run estimates,
      single-flight `fcntl.flock` on `~/.cct/refresh.lock`, injectable
      clock.
- [ ] `scripts/lib/cct_refresh.py` argparse CLI (`--dry-run`, `--force`,
      `--job`), output lines, exit codes 0/1/2; `scripts/cct` dispatches
      `refresh` and lists it in help; `--dry-run` writes nothing.
- [ ] Tests in `scripts/session_analytics/tests/test_refresh.py`:
      absent file = off; unknown keys, bad caps/cadence/names, unknown
      preset/adapter/backend/task, evidence-root membership and missing
      DSN/runs root refused before any job runs; due/not-due/force/job;
      backoff and reset; estimates unknown without history; lock refusal;
      dry-run side-effect free.

## US2 — Caps, partial results, ingest guard

**Read first:** `plan.md` section "Caps and partial results";
`spec.md` FR-6, FR-7.

- [ ] Budget type (deadline, cost cap, accumulated spend + provenance,
      `check`/`charge`, `BudgetExceeded`) in `refresh.py`.
- [ ] Partial writers: routing hidden directory
      `<evidence_root>/.partial-<job>-<stamp>/partial.json` + completed
      artifacts; benchmark `partial.json` marker in the run directory;
      state records `{"kind": "partial", ...}`.
- [ ] `scripts/session_analytics/correlate.py`: skip run records under a
      partial-marked directory tree (helper + tests); evidence discovery
      still ignores the hidden routing partial.
- [ ] Cost resolution helper: measured transcript `total_cost_usd` →
      estimate from `stats.json` tokens × operator price table →
      unavailable; unavailable stops as `spend_unaccountable`.
- [ ] Tests: cost cap, wall-clock cap and unaccountable spend each stop a
      job and write a marked partial; `load_evidence_sets` does not see
      the routing partial and gate verdicts are unchanged; correlate
      ingests nothing from a marked run.

## US3 — Routing-evaluation job

**Read first:** `plan.md` section "Routing-evaluation job"; the existing
`scripts/benchmark_runner/routing_eval/evidence_set.py`,
`scenario.py`, `supervisor_runner.py`, and
`scripts/session_analytics/routing_calibration.py::run_evaluation`.

- [ ] `scripts/benchmark_runner/routing_eval/live_harness.py`: real-backend
      child dispatching claude-code/codex/pi (and catalog `--llm`) like
      the supervisor's packet branch; prompt from stdin or the worktree's
      `specs/*/benchmark-prompt.md`; raw transcript to stdout; exit code
      preserved.
- [ ] `scripts/benchmark_runner/routing_eval/refresh_runner.py`: derive
      preferred/tier-2/reconciler from the validated registry; fresh
      baseline worktree; `task_set_revision` and `toolchain_digest`;
      call `publish_evidence_set`.
- [ ] Optional budget/time hooks in `publish_evidence_set`,
      `run_hybrid_scenario`, `run_profile_cell`, `SupervisorRunner`
      (defaults preserved): check before each invocation, charge after,
      remaining wall bounds `--max-wall-sec`, live sleep command for real
      cooldowns; `BudgetExceeded` carries completed records/cells.
- [ ] `refresh.py` routing-eval job: publish into the configured evidence
      root, then run `run_evaluation(cfg)`; record set id, provenance,
      and evaluation outcome; history preserved (identical set id is an
      idempotent no-op); never write the registry or routing state.
- [ ] Tests in `scripts/benchmark_runner/tests/test_routing_eval_refresh.py`
      and `test_refresh.py`: live-harness argv/prompt per backend with
      fake CLI binaries; budget stops mid-sweep/mid-scenario and exposes
      partials; determinism/sensitivity of revisions and digests; a
      completed job publishes a valid set with provenance and clears
      calibration staleness; registry/routing state untouched.

## US4 — Benchmark job and correlate

**Read first:** `plan.md` section "Benchmark job"; `run.py`,
`correlate.py`, `cli.py _cmd_correlate`.

- [ ] `run_benchmark` optional attempt guard: `before_attempt`,
      `remaining_wall_seconds` (caps timeout), `after_attempt(attempt_dir)`;
      default behavior unchanged; harness contracts stay dollar-free.
- [ ] `refresh.py` benchmark job: validate adapter/backend/tasks/runs
      root/DSN; run subset; charge spend per attempt; on success run
      `correlate.run` into the store; on cap/failure mark partial and do
      not correlate; record run dir and provenance.
- [ ] Tests: stub adapter/backend end-to-end into a temp SQLite store
      producing `benchmark_result` rows; partial run not ingested;
      attempt guard order and timeout bounding; repeated runs accumulate.

## US5 — Docs, example, counts, review

**Read first:** `spec.md` FR-9; `docs/llm-routing.md`,
`docs/session-analytics-cookbook.md`.

- [ ] Docs sections in `docs/llm-routing.md` and
      `docs/session-analytics-cookbook.md` (config, dry-run, cap/partial
      rule, scheduler examples: cron, launchd, systemd timer, scheduled
      CI).
- [ ] Example config committed (`shared/templates/refresh/refresh.json.example`
      or equivalent); `cct help` text; CHANGELOG entry.
- [ ] Update `tests/test-counts.env` and `docs/repo-structure.md` together
      if any shell suite assertion count or component count changes.
- [ ] Run `scripts/validate-spec.sh --all`, the session-analytics suite
      (python3.11), benchmark_runner tests, affected shell suites;
      refresh the origin-alignment record (`scripts/check-origin-alignment.sh
      evidence-refresh`); set plan `status: approved` once the owner
      approves the bundle (open decisions resolved 2026-12-22).
