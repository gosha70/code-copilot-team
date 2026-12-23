# Origin alignment check — evidence-refresh

Checked after review round 1 fixes (seven comments on #621 at 21e09f7).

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
> The delivered feature adds `~/.cct/refresh.json`, `cct refresh` with
> `--dry-run`/`--force`/`--job` and single-flight locking, cadence state
> (attempt recorded `in_progress` first; a leftover becomes a failed
> `interrupted` record with backoff) and estimates, live routing
> evaluation with declared failure events replayed through the supervisor's
> seam and the real backend as passthrough (declared `success` events are
> not replayed), an ordered-arc + registry preflight before spending,
> automatic held-out calibration re-evaluation, benchmark subsets whose
> run dirs carry an `in_progress` partial marker removed only on clean
> completion (failed/capped runs rewritten marked, never ingested),
> bounded child process groups killed at the wall deadline plus grace,
> measured spend charged for failed invocations and synthetic replay
> attempts excluded from spend, backend stderr dropped from the classified
> transcript, scrubbed failure reasons in state, state read under the
> lock, provenance in the evidence manifest and refresh ledger, and
> scheduler docs. No daemon and no live-routing writes.

Mismatches:
  - none. The review-round fixes (comments 1–7 on #621) stay inside the
    origin: the main routing path publishes with deterministic failover,
    failed benchmark runs are never ingested, caps bound running children,
    interrupts/crashes are recorded with backoff, failed spend is charged,
    backend stderr cannot poison transcripts, and state/reasons are safe.

Verdict: aligned
Confidence: high
