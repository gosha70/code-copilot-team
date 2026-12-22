# Origin alignment check — evidence-refresh

Checked 2026-12-22, before plan approval (re-run after recording the
owner's four decisions).

Origin: issue #574 — "scheduled, capped refresh of routing calibration and
benchmark evidence" (read in full via `gh issue view 574` this session).

Origin claim:
> A config block (e.g. in ~/.cct/ or the routing profile) that names which
> evaluation sets and benchmark subsets to refresh, a cadence, and per-run
> spend and time caps in the same shape as automation.json caps. A `cct`
> subcommand to run one refresh (`cct refresh --dry-run` prints the plan
> and its estimated cost), plus docs for wiring it to the OS scheduler
> (cron, systemd timer / launchd) or to CI on a schedule. CCT doesn't run
> a daemon. Results land in the store as new evidence sets with provenance
> (harness version, provider, model), so the Calibration panel and
> Benchmark tab pick them up and stale banners clear on their own. A run
> that hits a cap records a partial set marked as such, never a verdict.
> Read-only toward live routing. Off by default. `spec_mode: full`.

Working claim:
> The plan adds `~/.cct/refresh.json` (closed schema: jobs with kind
> routing-eval or benchmark, cadence_sec, explicit `caps.cost_usd` and
> `caps.wall_clock_sec`), `cct refresh` with `--dry-run`/`--force`/
> `--job` and single-flight locking, durable cadence state with estimates,
> production routing-eval publication through `publish_evidence_set` with
> a live backend harness plus an automatic held-out calibration re-run,
> benchmark subset runs through `run_benchmark` + `correlate`, cap
> enforcement that writes a marked partial never usable as a verdict,
> provenance in the evidence manifest, run files and refresh ledger, and
> scheduler documentation. No daemon and no live-routing writes.

Mismatches:
  - none. Owner decisions of 2026-12-22 resolved the four open points:
    `~/.cct/refresh.json`; automatic calibration re-run in the same job;
    unaccountable spend stops as a partial; benchmark provenance in the
    ledger and run files only.

Verdict: aligned
Confidence: high
