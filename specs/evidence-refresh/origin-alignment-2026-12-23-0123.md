# Origin alignment check — evidence-refresh

Checked 2026-12-22 (UTC 2026-12-23), after implementation and before
commit; re-run after the owner approved the bundle and the decisions were
implemented.

Origin: issue #574 — "scheduled, capped refresh of routing calibration and
benchmark evidence" (read in full via `gh issue view 574`).

Origin claim:
> A config block (e.g. in ~/.cct/ or the routing profile) that names which
> evaluation sets and benchmark subsets to refresh, a cadence, and per-run
> spend and time caps in the same shape as automation.json caps. A `cct`
> subcommand to run one refresh (`cct refresh --dry-run` prints the plan
> and its estimated cost), plus docs for wiring it to the OS scheduler
> (cron, launchd, systemd timer) or to CI on a schedule. CCT doesn't run a
> daemon. Results land in the store as new evidence sets with provenance
> (harness version, provider, model), so the Calibration panel and
> Benchmark tab pick them up and stale banners clear on their own. A run
> that hits a cap records a partial set marked as such, never a verdict.
> Read-only toward live routing. Off by default. `spec_mode: full`.

Working claim:
> Delivered: `~/.cct/refresh.json` (closed schema; `caps.cost_usd` and
> `caps.wall_clock_sec` required explicit; `cadence_sec`; routing-eval and
> benchmark job kinds); `cct refresh` with `--dry-run`, `--force`,
> `--job`, single-flight lock, exit codes 0/1/2 and durable state in
> `~/.cct/refresh-state.json` with history-based estimates and failure
> backoff; routing-eval jobs derive registry profiles, run the scenario
> through the real supervisor/backends (a new live harness child for the
> ordinary role, the supervisor's packet branch for delegate/reconcile),
> publish a valid evidence set with provider/model in `execution_identity`
> and harness identity in `toolchain_digest`, then re-run the held-out
> calibration evaluation so the stale banner clears; benchmark jobs run
> the subset and correlate into the store; caps stop the job (wall bounds
> children, spend checked before each invocation, unavailable spend
> stops), writing a marked partial (hidden `.partial-*` directory under
> the evidence root, or a `partial.json` marker correlate skips) that is
> never a valid set, never ingested and never a verdict; docs, example
> config and CHANGELOG cover the config, the cap/partial rule and
> cron/launchd/systemd/CI wiring. No daemon; registry/routing state
> untouched.

Mismatches:
  - none. The owner's decisions of 2026-12-22 (config in
    `~/.cct/refresh.json`; automatic calibration re-run; unaccountable
    spend stops as a partial; benchmark provenance in the ledger and run
    files only) are implemented as decided.

Verdict: aligned
Confidence: high
