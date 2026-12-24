---
spec_mode: full
feature_id: evidence-refresh
risk_category: integration
justification: |
  Spends provider money unattended under operator caps, writes evidence
  sets the calibration gates read, adds a `cct refresh` command and a new
  user config file, and touches routing eval, benchmark runner, session
  analytics ingest and docs.
status: approved
date: 2026-12-22
issue: https://github.com/gosha70/code-copilot-team/issues/574
origin:
  issue: https://github.com/gosha70/code-copilot-team/issues/574
  user_messages:
    - "2026-12-22: 'Start working on the next issue in https://github.com/gosha70/code-copilot-team/issues'"
    - "2026-12-22: chose #574 (calibration refresh); #618 is Nosherwan's"
  origin_claim: |
    A capped, scheduled re-run of the evaluations behind the Calibration
    panel and Benchmark tab: a config block naming which evaluation sets
    and benchmark subsets to refresh, a cadence, and per-run spend and
    time caps in the same shape as automation.json caps; a `cct`
    subcommand to run one refresh (`cct refresh --dry-run` prints the
    plan and its estimated cost), plus docs for wiring it to cron,
    launchd, a systemd timer or CI on a schedule (CCT runs no daemon);
    results land as new evidence sets with provenance (harness version,
    provider, model) so the Calibration panel and Benchmark tab pick them
    up and stale banners clear on their own; a run that hits a cap
    records a partial set marked as such, never a verdict; read-only
    toward live routing; off by default.
---

# Plan: scheduled, capped refresh of routing calibration and benchmark evidence (#574)

## Shape

One one-shot command, `cct refresh`, over one operator config file. The
command never launches work itself that the existing systems do not
already own: routing evaluation is `benchmark_runner.routing_eval`'s
`publish_evidence_set`, calibration is
`session_analytics.routing_calibration.run_evaluation`, benchmark subsets
are `benchmark_runner.run_benchmark`, and correlation is
`session_analytics.correlate`. The new layer is config validation,
cadence/state, single-flight locking, cap accounting with partial
recording, and the production glue that makes a routing evaluation run
end-to-end against real backends.

`spec_mode: full`: it spends money unattended and writes evidence gates
read.

## Where this sits in the existing layers

- **Config** — decided: a dedicated `~/.cct/refresh.json` beside the
  other hand-written CCT configs, JSON with a closed schema; absent file
  (or empty `jobs`) is off.
- **Core logic** — `scripts/session_analytics/refresh.py`: config and
  state dataclasses, validation, due/backoff/estimate math, cap
  accounting, job runner, partial writing. It imports
  `benchmark_runner.routing_eval` read-only and `session_analytics`
  configuration/calibration/correlate.
- **CLI** — `scripts/lib/cct_refresh.py` (same shape as
  `scripts/lib/cct_config.py`), dispatched by `scripts/cct refresh`.
- **Routing eval** — `scripts/benchmark_runner/routing_eval/`:
  - a new `live_harness.py`: the real-backend child used by refresh when
    the supervisor is not in replay mode. The supervisor's own default
    ordinary child is the auto-build driver, which expects an approved
    SDD feature and cannot run a generated benchmark task worktree; the
    live harness mirrors the supervisor's packet-branch invocations
    (claude-code, codex, pi, catalog `--llm`), reads the prompt from
    stdin when the supervisor supplies one (delegate/reconcile) or from
    the worktree's `specs/*/benchmark-prompt.md` (ordinary), and writes
    the raw backend transcript to stdout so the supervisor's existing
    model-identity, usage and cost readers work unchanged. Backend stderr
    is captured on a pipe, never merged into that transcript; on failure
    or timeout the scrubbed tail is written to `live-stderr-<pid>.log` in
    the feature's routing runtime directory (else `.cct/live-harness/`)
    and named in the failure reason, and on success it is discarded. The
    backend runs in its own process group; the harness forwards
    SIGTERM/SIGINT/SIGHUP to it, enforces an ABSOLUTE deadline
    (`CCT_REFRESH_WALL_DEADLINE_EPOCH`, so a late attempt outliving the
    outer kill cannot run past the job's wall cap) and refuses to launch
    a backend once the deadline has passed (exit 124).
  - a new `refresh_runner.py`: derives the production evaluation
    parameters from the registry (`preferred_profile` from `[policy]`,
    tier-2 profiles from `capability_tier = tier2`, reconciler =
    preferred), a fresh throwaway baseline worktree, `task_set_revision`
    (adapter task set + pinned revision digest) and `toolchain_digest`
    (harness identity digest), and calls `publish_evidence_set`.
  - optional budget hooks on `publish_evidence_set`,
    `run_hybrid_scenario`, `run_profile_cell` and `SupervisorRunner`
    (default off, existing callers unchanged): a budget object is checked
    before each invocation, charged with the invocation's resolved cost
    after it, and its remaining wall time bounds the supervisor's
    `--max-wall-sec`; the absolute deadline is also passed to the live
    harness. Each supervisor child runs in its own process group: at the
    deadline it gets SIGTERM, a short grace (`WALL_KILL_GRACE_SEC`), then
    SIGKILL, and on Ctrl-C/SIGTERM/any exception the child group is
    killed and reaped before unwinding; a live run passes the real sleep
    command instead of the test zero-sleep so provider cooldowns are
    honoured. A `BudgetExceeded` exception carries the completed
    records/cells for the partial record.
- **Benchmark runner** — `scripts/benchmark_runner/run.py`:
  `run_benchmark` accepts an optional attempt guard (duck-typed, default
  absent): `before_attempt()` may stop before the next attempt,
  `remaining_wall_seconds()` caps the attempt timeout, and
  `after_attempt(attempt_dir)` lets refresh charge the attempt's spend
  from its transcript/tokens. The harness contracts stay dollar-free.
- **Session analytics ingest** — `scripts/session_analytics/correlate.py`
  skips run records under a directory tree carrying the partial marker;
  `routing_calibration.run_evaluation` is called unchanged after a set is
  published.

## Config

`~/.cct/refresh.json` (resolved through the CCT home helpers; a legacy
`~/.code-copilot-team/refresh.json` refuses with the `cct home migrate`
note):

```json
{
  "schema_version": 1,
  "jobs": [
    {
      "name": "routing-hybrid",
      "kind": "routing-eval",
      "preset": "hybrid-routing",
      "evidence_root": "~/.cct/routing-evidence",
      "cadence_sec": 86400,
      "caps": {"cost_usd": 5.0, "wall_clock_sec": 3600}
    },
    {
      "name": "aider-smoke",
      "kind": "benchmark",
      "benchmark": "aider-polyglot",
      "backend": "claude-code",
      "model": "claude-sonnet-4-8",
      "tasks": ["python/bowling", "go/bowling"],
      "runs": 1,
      "cadence_sec": 86400,
      "caps": {"cost_usd": 2.0, "wall_clock_sec": 1800}
    }
  ]
}
```

Rules: closed keys at every level; `caps` has exactly `cost_usd` and
`wall_clock_sec`, both > 0 and required (no defaults — the
`automation.json` cap shape); `cadence_sec` > 0; `runs` optional default
1; names unique and path-safe. Validation resolves every referenced
thing before any job runs: preset file and `load_scenario_config`,
production registry validation (`cct routing validate` counterpart),
`evidence_root` membership in the session-analytics
`routing_evidence_roots`, adapter/backend registration and task ids,
`benchmark_runs_root` set for benchmark jobs, store DSN set, calibration
root and policy sources for routing-eval jobs. A broken job refuses the
whole invocation (exit 2) before anything is written or spent.

## State, cadence, estimates

`~/.cct/refresh-state.json`, atomic rewrite, one record per job:

```json
{
  "schema_version": 1,
  "jobs": {
    "routing-hybrid": {
      "last_attempt_at": "2026-12-22T12:00:00Z",
      "last_status": "ok",
      "last_reason": null,
      "last_elapsed_sec": 642.5,
      "last_spend_usd": 1.25,
      "last_spend_provenance": "measured",
      "last_outcome": {"kind": "evidence_set", "evidence_set_id": "..."},
      "consecutive_failures": 0,
      "next_due_at": "2026-12-23T12:00:00Z"
    }
  }
}
```

- The attempt is recorded `in_progress` before the job runs; a leftover
  `in_progress` record on the next invocation becomes a `failed`
  (`interrupted`) record with the normal backoff. State is read only while
  holding the single-flight lock. `run_cli` installs a SIGTERM handler
  during the run: it raises so the running child group is killed, the
  job records its partial/failed state, and the CLI exits 143 (Ctrl-C
  exits 130).
- Due when never attempted or `now >= next_due_at`.
- Success: `next_due_at = attempt_at + cadence_sec`, failures reset.
- Failure or cap: `next_due_at = attempt_at + cadence_sec + backoff`,
  `backoff = min(MAX, BASE * 2^(consecutive_failures-1))` with named
  constants in `refresh.py`.
- Estimates for `--dry-run` are only the last completed run's recorded
  spend and elapsed; without history they are `unknown`, never invented.
- Single-flight: an exclusive non-blocking `fcntl.flock` on
  `~/.cct/refresh.lock`; a held lock refuses (exit 1), nothing queues.
- Clock injection (`now`) for deterministic tests.

Decided: an invocation whose spend is neither measured nor priceable
stops the job and records the partial with `spend_unaccountable` — no
zero debit, no conservative estimate configuration.

## Caps and partial results

Each job carries a budget: wall deadline = start + `wall_clock_sec`; cost
cap = `cost_usd`; spend accumulated from resolved invocation costs. Before
each invocation: if the deadline has passed or spend >= cap, stop. Each
child invocation is bounded by the ABSOLUTE deadline (the remaining wall
time at launch, shrinking for later attempts; the live harness receives
the deadline epoch and launches nothing once it has passed). After each
invocation: charge its cost; unavailable cost stops with
`spend_unaccountable`, except that a nonzero exit after the wall
deadline keeps `wall_clock_cap`. In a live routing evaluation the
synthetic replay transcripts the preset's failure events create are not
priced: the replay attempt count is `min(claim-* files, stream-count)`,
so real passthrough attempts past the replay stream keep their measured
cost.

On any stop the job writes a partial marked `partial: true` with the
reason (`cost_cap` | `wall_clock_cap` | `spend_unaccountable`), caps,
spend + provenance, elapsed, and the artifacts completed so far. A run
that fails also writes a partial marked `run_failed` (both kinds; the
benchmark run dir is marked so correlate never ingests it). Both:

- A failed invocation's measured transcript cost is charged before its
  failure is raised (strict: unavailable spend raises
  `spend_unaccountable`); a wall-clock kill keeps the wall reason when no
  cost is available. Exception text stored in state is scrubbed of
  credential values, secret patterns and the home prefix.
- **routing-eval**: a hidden directory
  `<evidence_root>/.partial-<job>-<UTC stamp>/` holding `partial.json`
  plus completed records/cells written by the refresh runner. Evidence
  discovery already ignores dot-prefixed entries, so no loader, gate, or
  Studio payload can see it; it is never renamed into a set.
- **benchmark**: `partial.json` at the run directory root inside
  `benchmark_runs_root`, written `in_progress` the moment the run directory
  is created and removed only after the run completes and passes its final
  budget check; a cap or any failure rewrites it with its real reason.
  `correlate.iter_run_records` skips any run record whose ancestors (up to
  the runs root) carry this marker, so neither refresh nor a later Link
  click ingests it — not even a correlate that runs while the job is in
  flight, or after a crash. A run whose correlate failed after completing
  is left unmarked so a later correlate can ingest it.

A partial is recorded in the state as the job's `last_outcome`
(`{"kind": "partial", ...}`) and is never a verdict.

## Routing-evaluation job

1. Resolve the preset (`benchmarks/presets/<name>.json` or a path),
   `load_scenario_config`, and the cct_router arm's registry via
   `resolve_registry_path`.
2. Validate the registry with the production validator; derive
   `preferred_profile` (policy), `tier2_profiles` (declared
   `capability_tier: tier2`), `reconciler_id = preferred_profile`.
3. Prepare a temporary workdir and a fresh git baseline worktree;
   derive `task_set_revision` and `toolchain_digest`.
3b. Preflight the ordered arc against the preset and registry before any
   spend: a `quota_exhausted` failover event on a later ordinary task
   (not task 0, where failover would share the initial record), no
   delegate before the quota, an ordinary task strictly between the quota
   task and the next delegate (so the failover decision is made by an
   ordinary leg, not by a delegate), a delegate task after it with a
   following ordinary task, a tier1-only control, a second tier1 build
   profile, and a tier2 bounded-build builder independent of the preferred
   reconciler. The shipped `hybrid-routing` preset orders
   `python/book-store` (delegate) after `go/bowling` for this shape.
   Refuse up front, naming why.
4. Run `publish_evidence_set(..., budget=..., output_root=evidence_root,
   ordinary_harness_cmd=LiveHarness(live),
   delegate_harness_cmd=LiveHarness(live_stdin),
   reconcile_harness_cmd=LiveHarness(live_stdin),
   sweep_harness_cmd=LiveHarness(live), ...)`: the LiveHarness wrapper
   makes the supervisor replay the preset's declared failure outcomes
   deterministically and exec the real backend past the stream; declared
   `success` events are not replayed (the real backend runs) and are not
   stamped as injected. Delegate and reconcile run the same live harness
   in stdin mode (`live_harness_command(repo_root, stdin=True)`), so
   packet-branch backend stderr cannot enter the priced transcript there
   either.
   The completed set lands in `<evidence_root>/<set_id>/` through the
   existing atomic publisher; identical content is an idempotent no-op.
5. On success run `session_analytics.routing_calibration.run_evaluation`
   with the current session-analytics config so the persisted report
   binds the new corpus; record the evaluation outcome on the job without
   undoing the published set.
6. Write state. Never write the registry, routing state, or any routing
   profile.

Provenance: the evidence set's existing manifest fingerprint carries
provider/requested/effective model (`execution_identity`, observed from
the executed attempts), registry and preset digests, and
`toolchain_digest` binds the harness identity (version + commit from
`~/.cct/harness.json`, else the checkout's `package.json` version and
git commit) plus the Python runtime. The refresh state records harness
version, backend, provider, model.

`task_set_revision`: `sha256:` digest over canonical JSON of the
benchmark id, the sorted task ids, and the adapter's pinned dataset
revision when it exposes one (`REVISION` file / `pinned_revision()`).

## Benchmark job

1. Validate adapter, backend, task subset, `benchmark_runs_root` and DSN.
2. `run_benchmark(benchmark, backend, model, runs, runs_root,
   task_filter=tasks, attempt_timeout_seconds=..., attempt_guard=...)`.
3. The guard charges each attempt's spend after it is written: measured
   `total_cost_usd` from the attempt's transcript when present, else an
   estimate from `stats.json` tokens × the operator price table (the
   versioned price table / session-analytics pricing rates), else
   unavailable → stop. Remaining wall time caps the attempt timeout.
4. Success: run `correlate.run(db, runs_root)` so the attempts reach
   `benchmark_result` and the Benchmark tab. Decided: provenance
   (harness version, provider, model) lives in the refresh ledger and
   the existing run-record/model metadata; no `benchmark_result` column
   or Benchmark-tab UI change.
5. Cap or failure: mark the run directory partial and do not correlate.

## CLI

```
cct refresh [--dry-run] [--force] [--job <name>]
```

- `--dry-run`: prints the plan — each job's due state / next due, caps,
  history-based estimate or `unknown` — with no lock requirement, no
  state write, no artifacts.
- `--force`: ignore cadence (still validates the same config).
- `--job`: run only that job (still validates the whole config? plan
  says whole config validated; keep whole config validated so a typo
  elsewhere is not hidden).
- Output: one line per job with status (`ok` / `capped` / `failed` /
  `skipped (not due)`), spend, elapsed, and the evidence set id or run
  directory or partial label; errors name the config key or condition.
- Exit: 0 all due jobs ok / none due; 1 any due job capped or failed
  (including lock refusal); 2 usage or configuration error.

## Docs

- `docs/llm-routing.md`: refresh section for routing evaluation and
  calibration; cap/partial rule; read-only statement.
- `docs/session-analytics-cookbook.md`: refresh section for benchmark
  subsets and the Calibration/Benchmark tab path.
- Scheduler snippets: cron, launchd plist, systemd service+timer,
  GitHub Actions `schedule` (docs only).
- `scripts/cct` help text; committed example
  `shared/templates/refresh/refresh.json.example` (or docs example);
  CHANGELOG entry.

## Test strategy

- `scripts/session_analytics/tests/test_refresh.py` (unittest): config
  validation matrix; off by default; dry-run side-effect free; due /
  backoff / estimate math with injected clock; lock refusal; state
  atomicity; cap accounting for cost, wall-clock and unaccountable spend;
  partial files hidden from `load_evidence_sets` and skipped by
  `correlate`; routing job orchestration with injected publisher /
  calibration fakes plus provenance and history; benchmark job with the
  stub adapter/backend and a real temp SQLite store, asserting
  `benchmark_result` rows; failure backoff; `--job`, `--force`, exit
  codes.
- `scripts/benchmark_runner/tests/test_routing_eval_refresh.py`:
  `live_harness` argv construction and prompt selection for each backend
  (fake CLI scripts on PATH via the existing `CCT_*_BIN` envs, no real
  calls); budget hooks stop before/after cells and surface partial
  records; `task_set_revision` / `toolchain_digest` determinism and
  sensitivity; `run_benchmark` attempt guard order and timeout bounding;
  `correlate` partial skip.
- End-to-end test without paid calls: fixture adapter or stub + fake
  backend CLI through the refresh runner, proving a published valid set,
  fresh calibration report (stale cleared), and ingest. A second
  end-to-end case runs the shipped `hybrid-routing` preset's exact task
  order and event stream with a fake backend: every record's cost is the
  real attempt's measured 0.01 (quota record priced from its real attempt,
  never 0.0, never backend stderr's poison cost) and delegate/reconcile
  legs succeed through the live harness. Unit tests cover the absolute
  wall deadline (never launches once passed; shrinks for later attempts),
  SIGTERM forwarding to the backend group, the scrubbed stderr sidecar,
  the `min(claims, stream-count)` replay count, and the wall-clock reason
  on a nonzero exit after the deadline.
- Run `scripts/validate-spec.sh --all`, the session-analytics suite
  (python3.11), benchmark_runner tests, and any shell suites whose counts
  change; update `tests/test-counts.env` and `docs/repo-structure.md`
  together if shell assertion counts or file counts move.

## Risks

- **A live routing evaluation spends before a cap is noticed.** Spend is
  checked between invocations and remaining wall bounds each invocation;
  overshoot is bounded by one invocation, recorded honestly in the
  partial. Unaccountable spend stops rather than continuing uncapped.
- **A hung backend holds the lock or is orphaned.** Every supervisor/tick
  child and the live harness's backend are bounded by the job's ABSOLUTE
  deadline plus a small grace (`WALL_KILL_GRACE_SEC`) and their process
  groups are killed at it; the harness forwards Ctrl-C/SIGTERM/SIGHUP to
  the backend group, and the supervisor kills its child group on
  timeout, interrupt or any exception before unwinding. The command fails
  as a wall-clock partial (never `spend_unaccountable` for a deadline
  kill), the lock releases, and later scheduled runs proceed. Backend
  stderr is captured on a separate pipe, never enters the supervisor's
  classified/priced transcript, and lands in a scrubbed side file named
  in the failure reason only when the backend fails.
- **The live harness diverges from production backends.** It mirrors the
  supervisor's packet-branch invocations and is tested against fake
  binaries for each backend; the transcript format stays the supervisor's
  contract.
- **A partial leaks into gates or the store.** Hidden-dir discovery rule
  and correlate marker skip have dedicated tests.
- **Existing routing-eval callers break.** All new hooks are optional
  keyword arguments; defaults preserve current behavior and the frozen
  evidence-set schemas are untouched.
- **Config drift with session-analytics roots.** `evidence_root` must
  match a configured `routing_evidence_roots` entry and benchmark jobs
  need `benchmark_runs_root` + DSN; validation names the missing key.
- **Estimate misleads.** Dry-run shows history only and says `unknown`
  without it; caps are always shown.

## Order

1. Config + state + CLI skeleton (`refresh.py`, `cct_refresh.py`,
   `scripts/cct`) and validation tests.
2. Budget accounting and partial handling (routing + benchmark hooks,
   correlate skip), tests.
3. Routing-eval production runner (`live_harness.py`,
   `refresh_runner.py`, budget hooks) and calibration re-run, tests.
4. Benchmark job + correlate, fake-backend end-to-end test.
5. Docs, example config, CHANGELOG, counts, origin/alignment refresh,
   review and PR.

The four open decisions were resolved by the owner on 2026-12-22 (see
`spec.md` "Resolved decisions"); this plan and `spec.md` are approved
together before Build starts.
