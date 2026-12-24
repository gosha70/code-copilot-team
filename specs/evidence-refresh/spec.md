# Spec: scheduled, capped refresh of routing calibration and benchmark evidence (#574)

Routing calibration and benchmark figures go stale as models, providers and
the harness change. Studio already renders stale calibration figures struck
through and void, and the gates wait at `insufficient_data`, until someone
re-runs the evaluation by hand. Benchmark baselines age the same way. This
feature adds a one-shot, capped refresh command: a config block names the
evaluation sets and benchmark subsets to refresh, their cadence, and the
per-run spend and time caps; `cct refresh` runs what is due; results land
as new evidence sets and benchmark results with provenance, so the
Calibration panel and Benchmark tab pick them up and stale banners clear.
Refresh produces evidence only and never touches live routing.

## User Scenarios

- **US1 — configure, off by default.** An operator writes refresh jobs in
  `~/.cct/refresh.json`: one or more routing-evaluation sets (scenario
  presets such as `hybrid-routing`) and/or benchmark subsets (benchmark,
  backend, model, task subset), each with a `cadence_sec` and explicit
  `caps.cost_usd` and `caps.wall_clock_sec`. With no file (or no jobs)
  nothing runs.
- **US2 — see the plan first.** `cct refresh --dry-run` prints which jobs
  are due now, when the others are next due, each job's estimated cost and
  duration from its recorded history (or `unknown` when there is none),
  and the caps it will run under. It runs nothing and writes nothing.
- **US3 — scheduled tick.** An OS scheduler (cron, launchd, systemd timer)
  or CI calls `cct refresh` on a fixed schedule. Only jobs whose cadence
  has elapsed run; the command exits. CCT runs no daemon. A concurrent
  invocation refuses and nothing queues.
- **US4 — routing refresh.** A routing-evaluation job runs the scenario
  through the real production routing supervisor and backends — the
  preset's declared provider failure events are injected deterministically
  while healthy attempts run the real backend; a declared `success` event
  injects no transcript — and publishes a new valid evidence set under its
  configured evidence root, carrying provenance (harness version, registry
  digest, provider, model, task set revision). Before spending anything the
  preset and registry are checked against the ordered arc the evidence-set
  publisher requires (an initial preferred record before a
  `quota_exhausted` failover trigger on a later ordinary task, an ordinary
  task strictly between that quota task and the next delegate — no
  delegate before the quota, a delegate task after it, an ordinary task
  after the delegate, a tier1-only control, and a reconciler independent of
  the tier-2 builder). The shipped `hybrid-routing` preset has that shape
  and is exercised end to end through the live harness. It then re-runs the held-out calibration evaluation
  so the persisted report binds the new corpus and the Calibration panel
  stops rendering it stale. Earlier sets are kept; the new set joins the
  corpus as history.
- **US5 — benchmark refresh.** A benchmark job runs the named task subset
  on the named backend/model under the configured runs root, correlates
  the run into the store, and the Benchmark tab shows the new attempts.
  Provenance (harness version, provider, model) is recorded beside the
  result.
- **US6 — a cap stops the run; a partial is never a verdict.** A job that
  reaches its cost cap or wall-clock cap stops, records a partial result
  marked partial (which cap, spend and time reached, provenance), and
  stops there. A partial is not a valid evidence set, is not served to
  the Calibration panel, is not ingested into the store, and never reads
  as a verdict.
- **US7 — failures and provider pressure.** A failed or capped job is not
  retried until its cadence and failure backoff have elapsed; other due
  jobs still run. Routing evaluation respects the supervisor's provider
  cooldowns and backoff instead of bypassing them.
- **US8 — evidence only.** Refresh never changes the routing registry,
  routing state, or a routing decision, and promotes no policy.

## Requirements

- **FR-1 — Configuration (off by default, closed schema).**
  `~/.cct/refresh.json` (the CCT home, honoring `CCT_HOME`; an entry left
  in the legacy home refuses with the `cct home migrate` note). Shape:
  `schema_version: 1` and `jobs: [...]`. The document and every job object
  are closed: unknown keys, wrong types, duplicate job names and empty
  names are refused. Every job requires:
  - `name` — unique, path-safe;
  - `kind` — `routing-eval` or `benchmark`;
  - `cadence_sec` — a number greater than 0;
  - `caps` — exactly `cost_usd` and `wall_clock_sec`, each a number
    greater than 0, both required with no defaults (the `automation.json`
    cap shape).
  Kind-specific fields are closed too:
  - `routing-eval`: `preset` (a shipped preset name under
    `benchmarks/presets/`, or a path) and `evidence_root` (must resolve
    to one of the configured `routing_evidence_roots`);
  - `benchmark`: `benchmark` (registered adapter), `backend` (registered
    backend family), `model` (string), `tasks` (non-empty list; every id
    must exist in the adapter), `runs` (positive integer, schema default
    1) and optional `attempt_timeout_sec` (positive integer).
  The whole configuration and every path it names (preset, registry,
  adapter/backend/tasks, evidence root, runs root, store DSN, calibration
  root and policy sources) are validated before the first job runs; one
  broken job refuses the invocation before any spend.
- **FR-2 — `cct refresh` command.** A `cct` subcommand, listed in
  `cct help`. `cct refresh` runs each due job once, in config order.
  `--dry-run` prints the plan and estimates and writes nothing. `--force`
  runs every configured job regardless of cadence. `--job <name>` limits
  the invocation to one configured job. Exit codes: 0 every due job
  completed (or nothing was due), 1 at least one job failed or was capped,
  2 usage or configuration error. One invocation holds a single-flight
  lock; a concurrent invocation refuses (exit 1), never queues and never
  touches state or evidence.
- **FR-3 — Cadence, state, estimates.** `~/.cct/refresh-state.json` is
  written atomically and records per job: last attempt time, status
  (`in_progress` | `ok` | `capped` | `failed`), reason (credential values,
  secret patterns and home prefixes scrubbed), elapsed seconds, spend and
  its provenance, the resulting evidence set id or run directory or
  partial label, and the consecutive-failure count. An attempt is
  recorded `in_progress` before the job runs; a leftover `in_progress`
  record is a failure interrupted by signal or crash, normalized to
  `failed` with reason `interrupted` and the normal backoff on the next
  invocation, so a job killed on every tick cannot spend on every tick.
  A job is due when it has never run or `now >= next_due_at`. Success sets
  `next_due_at` to attempt time plus `cadence_sec`; failure or a cap sets
  it to attempt time plus `cadence_sec` plus a bounded exponential failure
  backoff. Dry-run estimates come only from recorded history; without
  history the estimate is explicitly unknown, never fabricated. State is
  read only while holding the single-flight lock for a real run.
- **FR-4 — Routing-evaluation refresh.** A `routing-eval` job: loads and
  validates the scenario preset with the existing scenario-config
  validator; validates the registry with the production validator; derives
  the evaluation parameters from that registry (preferred profile from
  `[policy] preferred_profile`, tier-2 profiles from declared
  `capability_tier = tier2`, reconciler = preferred profile — nothing
  caller-fabricated); prepares a fresh throwaway baseline worktree;
  derives `task_set_revision` from the adapter's task set and pinned
  revision, and `toolchain_digest` from the harness identity; then runs
  the existing `publish_evidence_set` entrypoint into the job's evidence
  root using the real backend seam (set-atomic publication, write-time
  redaction, manifest validation, unchanged evidence-set schema). Every
  role that executes the backend — ordinary, sweep, delegate and
  reconcile — runs through the live harness; delegate and reconcile feed
  the supervisor's stdin prompt to it. After a
  set is published it runs the held-out calibration evaluation
  (`run_evaluation`) so the persisted report binds the new corpus; an
  evaluation failure is reported on the job while the published set
  stays. A new set never overwrites another: identical content is an
  idempotent no-op, different content gets its own content id, and history
  accumulates so a verdict flip stays visible as a flip.
- **FR-5 — Benchmark refresh.** A `benchmark` job: runs the adapter's
  named subset through the existing benchmark runner (`run_benchmark`)
  into the configured `benchmark_runs_root` with the named backend,
  model, runs and optional attempt timeout; then correlates that runs
  root into the store through the same path as `session-analytics
  correlate`, so the Benchmark tab sees the attempts. The run directory
  is marked partial (`in_progress`) the moment it is created and the
  marker is removed only after the run completes and passes its final
  budget check; a cap or any failure rewrites the marker with its real
  reason, and correlate skips every partial-marked tree. A failed or
  capped run is never ingested.
- **FR-6 — Caps enforced, partial marked.** Every job runs under its own
  caps from its start: wall clock is an absolute deadline; cost is
  cumulative spend over its completed invocations. Every child
  invocation (the supervisor's `--max-wall-sec`, a benchmark attempt's
  timeout, and the absolute deadline the live harness's backend is given)
  is bounded by the deadline plus a small kill grace, and its whole
  process group is terminated at it; an invocation that starts after the
  deadline launches no backend. Ctrl-C/SIGTERM kills the running child
  and its backend and exits 130/143. Spend is checked before starting the
  next invocation. When a cap is hit the job starts no further work and
  records a partial marked `partial: true` with the reason
  (`cost_cap`, `wall_clock_cap`, or `spend_unaccountable`), the caps, the
  spend and time reached, provenance, and the completed artifacts. A
  failed run also records a partial marked `run_failed` (its paid work is
  retained, and a failed benchmark run is never ingested). A failed
  invocation's measured transcript cost is charged before its failure is
  raised (or the failure is `spend_unaccountable`), never debited as
  zero; a wall-deadline kill keeps the reason `wall_clock_cap` rather
  than `spend_unaccountable` when the killed transcript carries no cost. A partial
  routing result lives where evidence discovery cannot see it (a hidden
  partial entry) and is never a valid set, gate input, or served payload;
  a partial benchmark run carries the partial marker and correlate skips
  it. No partial is ever presented as a verdict.
- **FR-7 — Spend accounting and provenance.** An invocation's spend is
  resolved by the router-eval cost rule: a measured `total_cost_usd` from
  the backend transcript, else an estimate from token usage and the
  operator price table, else unavailable. Unavailable spend stops the job
  (the cost cap cannot be verified) and records the partial with
  `spend_unaccountable` — never a zero debit. In a live routing
  evaluation, the deterministic replay attempts injected for preset
  failure events are not priced; only real backend attempts' transcripts
  are, so a real attempt after a replayed failure is charged its own
  measured cost. Every job outcome and the
  evidence set record provenance: harness version (installed harness
  identity, `~/.cct/harness.json`, else the checkout's version and
  commit), backend, provider, model. In an evidence set, provider and
  model ride the existing manifest `execution_identity` and harness
  identity rides the existing `toolchain_digest`; the evidence-set schema
  does not change.
- **FR-8 — Cooldowns, backoff, no daemon, read-only toward routing.** No
  daemon, scheduler or installer — one one-shot command plus docs.
  Provider cooldowns and backoff owned by the routing supervisor are
  honoured: a live routing evaluation does not zero-sleep past a cooldown
  or reset routing state. Every child invocation (supervisor, tick, and
  the live harness's backend CLI) is bounded by the job's remaining wall
  time plus a small grace and its process group is killed at the deadline,
  so a hung backend can never hold the refresh lock forever. The live
  harness captures the backend's stderr separately and never forwards it
  into the transcript the supervisor classifies and prices; on failure or
  timeout it writes the scrubbed stderr tail to a side file outside
  `transcript-*.log` (under the feature's routing runtime directory,
  else `.cct/live-harness/`) and names that file in the failure reason,
  while a successful invocation discards stderr. It forwards
  SIGTERM/SIGINT/SIGHUP to the backend's process group so interrupting
  the refresh cannot leave an orphan backend. Failed or capped
  jobs wait cadence plus backoff.
  Refresh reads the routing registry and never writes the registry,
  routing state, profiles, or any key the router reads; it promotes no
  policy.
- **FR-9 — Docs and example.** `docs/llm-routing.md`,
  `docs/session-analytics-cookbook.md`, `cct help`, and the CHANGELOG
  describe configuration, dry-run, the cap/partial rule, and wiring the
  command to cron, launchd, a systemd timer, or a scheduled CI job. A
  committed example config shows both job kinds.

## Constraints / What NOT to Build

- No daemon, background process, in-process scheduler, or cron/launchd/
  systemd installer; documentation only.
- No change to production routing scripts, live routing behavior,
  registry schema, routing state, or promotion policy.
- No dollar-cost fields in the benchmark harness contracts
  (`BackendResult`, `backend_metadata`, shared benchmark schemas). Refresh
  keeps its own spend ledger and reads transcripts/tokens outside the
  harness.
- No change to evidence-set, outcome-matrix, report, routing-run, or
  calibration schemas; partial results are not evidence sets.
- No new external dependencies, no new npm dependencies, no new provider
  client.
- Partial results never reach calibration gates, Studio payloads, or the
  store.

## Key Entities

- **Refresh config** — `~/.cct/refresh.json`: `schema_version`, `jobs`
  (each job: `name`, `kind`, `cadence_sec`, `caps`, plus preset/evidence
  root or benchmark/backend/model/tasks/runs).
- **Refresh state** — `~/.cct/refresh-state.json`: per-job last attempt,
  status, reason, elapsed, spend + provenance, outcome id or partial
  label, consecutive failures, next due, and the last completed cost/time
  estimates.
- **Job outcome** — one row per job run: status (`ok` | `capped` |
  `failed`), reason, provenance (harness version, backend, provider,
  model), spend + provenance, elapsed, evidence set id or run directory,
  or partial label.
- **Partial record** — a marked-at-write result (`partial: true`, cap
  reason, caps, spend/time reached, provenance) that is never a valid
  evidence set, never ingested, never a verdict.
- **Provenance** — harness version/commit (from `~/.cct/harness.json`
  else the checkout), registry digest, provider, model, task set revision.

### Resolved decisions (owner, 2026-12-22)

1. **Config location:** `~/.cct/refresh.json` — the dedicated file,
   absent = off.
2. **Calibration evaluation:** a successful routing-evaluation job re-runs
   the held-out calibration evaluation in the same job, so the persisted
   report binds the new corpus and the stale banner clears on its own.
3. **Unaccountable spend:** when an invocation's spend is neither
   measured nor priceable, the job stops and records a partial with
   `spend_unaccountable`; it is never debited as zero and no estimate is
   fabricated.
4. **Benchmark provenance:** recorded in the refresh ledger and existing
   run-record/model metadata; no additive `benchmark_result` columns and
   no Benchmark-tab UI change.

## Success Criteria

- Configuration tests: absent file = off; unknown keys, missing/zero caps,
  bad cadence, duplicate names, unknown presets, unregistered adapters or
  backends, unknown task ids, and evidence roots outside
  `routing_evidence_roots` are all refused before any job runs.
- Dry-run tests: prints due and not-due jobs, next-due times, caps, and
  history-based estimates (or unknown); creates or modifies no state,
  evidence, runs, or partial files.
- Cadence and lock tests: a due job runs; a not-due job is skipped;
  `--force` runs it; a second concurrent invocation refuses; failure/cap
  sets the backoff next-due; a success resets it.
- Cap tests: a cost cap and a wall-clock cap each stop a job mid-run and
  write a partial marked `partial: true` with the reason, caps, and spend
  or time reached; the partial is not discovered by
  `load_evidence_sets`, changes no calibration gate verdict, and is not
  ingested by `correlate`; an unaccountable spend stops the same way.
- Routing refresh tests: a completed job publishes a new valid evidence
  set under the configured root with provenance, re-runs the calibration
  evaluation so the persisted report is no longer stale against the new
  corpus, keeps earlier sets (history), and never writes the routing
  registry or routing state.
- Benchmark refresh tests: a completed subset run lands under
  `benchmark_runs_root`, correlates into `benchmark_result` rows, and
  skips nothing it should not; a partial run is marked and not ingested.
- Docs and example config exist; `cct help` lists `refresh`; shell suite
  counts stay in sync with `tests/test-counts.env` and
  `docs/repo-structure.md` where they change.
