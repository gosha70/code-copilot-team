# Origin alignment check — evidence-refresh

Checked after review round 2 fixes on #621 at 0632f84.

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
> `interrupted` record with backoff; SIGTERM/Ctrl-C kills the running
> child and backend and exits 143/130) and estimates, live routing
> evaluation whose ordered-arc preflight requires an ordinary task between
> the quota-exhausted task and the next delegate (no delegate before the
> quota) and whose shipped `hybrid-routing` preset has that shape, with
> declared failure events replayed through the supervisor's seam and the
> real backend as passthrough through the live harness in EVERY role
> (ordinary, sweep, delegate and reconcile — the last two in stdin mode;
> declared `success` events are not replayed), replay attempts counted as
> `min(claim-* files, stream-count)` so real spend after a replayed
> failure keeps its measured cost, automatic held-out calibration
> re-evaluation, benchmark subsets whose run dirs carry an `in_progress`
> partial marker removed only on clean completion (failed/capped runs
> rewritten marked, never ingested), children bounded by an ABSOLUTE wall
> deadline plus grace with process-group kill on timeout/interrupt/any
> exception (the harness forwards signals to the backend group, refuses
> to launch once the deadline passed, and keeps `wall_clock_cap` as the
> reason on a nonzero exit after it), measured spend charged for failed
> invocations, backend stderr captured on a separate pipe, never in the
> priced transcript, its scrubbed tail written to a named side file on
> failure, scrubbed failure reasons in state, state read under the lock,
> provenance in the evidence manifest and refresh ledger, and scheduler
> docs. No daemon and no live-routing writes.

Mismatches:
  - none. The review-round fixes (comments 1–7 in round 1 and round 2 on
    #621) stay inside the origin: the shipped preset publishes a valid
    evidence set through the live harness with real spend accounted after
    replayed failures, delegate/reconcile backend stderr cannot enter the
    priced transcript, children cannot outlive the wall deadline or an
    interrupt, and the sidecar preserves failure evidence outside the
    transcript.

Verdict: aligned
Confidence: high
