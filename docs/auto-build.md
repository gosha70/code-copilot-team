# Unattended auto-build

The driver that builds an approved feature phase by phase outside a session, the gates that decide whether a phase lands (the caps that stop a run, the coverage contract, the runtime conformance evaluator, the visual verification gate) and the landing test gate before the run publishes, and how the driver opens its PR. The skill that drives it is [`auto-build-loop`](../shared/skills/auto-build-loop/SKILL.md); its cost and review settings are in the [configuration reference](configuration-reference.md).

## Isolation of a `cct build` run (#671 Part A)

`cct build` starts `scripts/auto-build-isolated.sh`, which runs the build in
its own clone and the driver from a fixed harness copy taken at launch:

- The clone lives under `${CCT_HOME:-~/.cct}/auto-build-isolated/<owner-hash>/<feature-id>/clone`.
  It is created with `git clone --no-local --no-hardlinks` and has its own
  `.git` directory, hooks, config, refs and object store (no alternates).
  Untracked and ignored files of the owner checkout (for example `.env`)
  are not copied. The owner's local branches and tags are copied as local
  refs; remotes keep the owner's URLs but a remote pointing at the owner
  checkout itself is never kept. Only `user.name`/`user.email` are copied
  into the clone's local config — no hooks, filters, aliases or other local
  config are shared with the owner checkout (the machine's global/system
  Git config still applies as it does to any repository). The owner's local
  exclude rules (`.git/info/exclude`, for example `.cct/` or `.venv/`) are
  carried into the clone's `.git/info/exclude`, which git clones do not
  inherit; if `.cct/` is still not ignored there the rule is appended, so
  the driver's own ignore check passes in the clone too.
- The clone has no `.venv`, `node_modules` or other ignored installs. An
  owner-declared `setup.command` in `automation.json` is run once in the
  clone before the first session; if it fails the launcher stops (exit 1,
  with its output in `setup.log` in the isolation root) before the driver
  or any paid session starts. The owner's `.venv` is never linked or
  copied — the command installs what the clone needs.
- Runs parked before isolation have a ledger but no clone. `--resume` and a
  fresh start refuse and name the exact set-aside command:
  `bash scripts/auto-build-isolated.sh <feature-id> --set-aside-legacy-ledger`
  moves the old ledger to a sibling `*.set-aside-<timestamp>` name (nothing
  is deleted) and leaves a fresh run to start in a new clone. The flag
  refuses when an isolated clone already owns the ledger.
- Owner decisions after a stop belong in the clone, never the owner
  checkout: caps and `review.allow_same_model` in the clone's
  `automation.json` (committed there), milestone sign-off in the clone's
  `automation-summary.md`, `/review-decide` run from the clone, and tags
  such as `a1b-vectors-approved` created in the clone. Every isolated stop
  (park, policy termination, milestone pause, refusal, interrupt) prints
  the clone path and the exact resume command from the owner checkout, and
  the escalation's actions repeat them; the driver never copies changes
  from the owner checkout into the clone.
- The harness (`scripts/` and `shared/`) is copied to a read-only snapshot
  under the same isolation root at launch; an incomplete copy is removed
  and refused, and the driver and every helper it invokes run from that
  snapshot. The snapshot path and SHA-256 of its driver are recorded in
  `isolation.json` in the run root. An edit to the live checkout during the
  run cannot change the running driver or its helpers.
- The run's ledger (`state.json`, events, review archives, run report)
  remains in the owner's `.cct/auto-build/<feature-id>` through a
  `.cct/auto-build` link inside the clone; review state `.cct/review` and
  review records stay in the clone. The owner checkout's refs, working
  tree and `.cct/review` are untouched.
- The driver verifies the isolation before any ledger, session or
  admission and exits 1 with `isolation is not in place` when the fixed
  snapshot is missing or its recorded hash differs, when it is not running
  from that snapshot, when the build directory is the owner checkout, when
  the clone's `.git` is not its own independent directory (a linked
  worktree or shared common directory is refused), when it has
  `objects/info/alternates`, or when a remote points at the owner checkout.
  The launcher also refuses a dirty owner checkout or a `.cct/` that is
  tracked/not ignored before cloning. `--resume` requires the existing
  clone and refuses to fall back to the owner checkout.
- A landed run exports its reviewed diff to
  `.cct/auto-build/<feature-id>/reviewed.patch` and keeps the clone for
  inspection; `--dry-run` runs the snapshot driver against the owner
  checkout without creating a clone.
- What this does not stop (Part B, stronger sandboxing): the session still
  runs as the owner's user, so it can read or write paths outside the clone
  by absolute path, connect to local services, sockets and ports, and read
  environment variables inherited from the shell (including any personal
  data or owner secrets exported there). Database/server/role credential
  isolation and a user/container sandbox are not part of Part A.

## Cost & Safety Caps

An autonomous build (`auto-build-loop.sh`, `cct build …`) runs under
spend and time caps declared in `specs/<feature-id>/automation.json`,
scaffolded from `shared/templates/sdd/automation-template.json`:

```json
"caps": {
  "wall_clock_sec": 14400,
  "cost_usd": 25
}
```

**The cost default is $25 and it is real money.** A single build phase can
cost several dollars on a large model, so a multi-phase feature can approach
that default. Set `caps.cost_usd` deliberately before launching rather than
inheriting it.

**Live visibility.** Every phase gate prints the running total:

```
[auto-build] phase 1 complete — $4.24 spent of $25.00 cap ($20.76 left)
```

A build session that is resumed at its limit of turns is counted once, although
Claude Code from 2.1.277 reports its whole total again. If the session's
messages do not name the version, the whole total is debited, so the count can
only be too high.

Unmetered reviewer invocations are debited as flagged conservative estimates,
and the line says so when any estimate is included. The
[run report](#the-run-report) repeats the metered/estimated split.

**Reviewer fallback at round time (#190 D1).** A reviewer that passes its
healthcheck and the probe can still produce no review on the real request
(a broken CLI, a reasoning model with no content left): three of five real
unattended runs ended there while a healthy fallback sat unused, because
the profile's `fallback_chain` was consulted only at healthcheck time. Now,
when the provider's invocation exits non-zero, the same request goes once
to the next healthy provider in the subject's chain (never the failed one)
and its verdict gates the round. A verdict from the first provider is
final — the chain exists for "no review", never for a second opinion. Both
invocations are debited by the same rule as any invocation (measured when
the adapter reported a cost, else the estimate), the findings name who
failed and who answered,
and the driver journals `reviewer_fallback` as a policy decision the Runs
tab lists. If the fallback fails too, the round ends as before.

**Advisory reviewers run on a PASS too (#670).** Configured advisory
reviewers (`review.reviewers[]` with `gating: false`) run against the phase
diff on every gating round, including the round that returns PASS — not
only after a FAIL. After a FAIL their findings are folded into the fix
prompt; after a PASS they are recorded separately: `loop-summary.json`
gains an `advisory` block (`round`, `reviewers`, `findings`) while the
gating `verdict`, `findings` and review state are untouched, the PASS
review artifact gets an `## Advisory findings (non-gating)` section, and
the run report lists them under `### Advisory findings`. Each advisory
invocation is debited like a gating round (measured or estimated), so it
counts against `caps.cost_usd` and can park the phase at the cap. An
advisory provider that is unhealthy at preflight is skipped
(`advisory_skipped`); a runtime failure or timeout is debited once,
recorded under the reviewer's own name, and never changes the gating
verdict. Multiple gating reviewers (for example a second gating reviewer
on R3 phases) remain unsupported: `review.reviewers` still accepts exactly
one `gating: true` entry and the rest advisory.

**An oversized phase stops before the review (#669).** Before invoking a
reviewer, the driver measures the diff the runner would count
(`git diff <base> | wc -l`) against `review.diff_max_lines` (or
`CCT_REVIEW_DIFF_MAX_LINES`, else the default of 500). When it is over the
limit, the review is not started and no truncated diff is sent: the driver
stops as `review_oversized` (a park under attended profiles, a termination
under `unattended`), naming the diff's line count, the limit and where the
limit came from, and the ways on: split the task group into smaller phases
and start a new run, or raise the limit for this run with
`CCT_REVIEW_DIFF_MAX_LINES=<lines>` on `--resume` (the frozen
`review.diff_max_lines` stays in force for the run; editing
`automation.json` alone applies to a new run). `--resume` refuses while the
diff is still over the limit in force; once the diff fits, the review runs
over the whole diff. The check runs before every round, so a fix session
that grows the diff past the limit is caught before the next reviewer call.
If the diff cannot be measured at all (the base ref or repository state
cannot produce it), the driver stops as `review_unmeasurable` before the
review rather than let the runner receive an empty or "(no diff available)"
diff that could pass; a resume refuses until the diff can be measured.
`review_inconclusive` below still applies to a reviewer that could not
judge a diff within the limit, or to a round already in flight.

**Truthful model provenance and reviewer independence (#667).** The review
records the model that ran, not only its provider label. The driver reads the
builder model from each session's result (`modelUsage` canonical models, or a
backend-supplied `model` field) into the phase ledger and the review state; a
backend that reports no model (codex, Pi, or any result without a model) is
recorded `unverified`, never given the requested model in its place. An
interactive `/review-submit` session never self-reports its model: its
`session_id` names a Claude transcript and the runner reads the latest
assistant model from it (`reported`), otherwise the builder is `unverified`.

The review runner counts a reviewer model as established only when the
provider/adapter actually reports it (`reported`): openai-compatible and ollama
report the response's model, and a CLI provider that answers with Claude
Code's JSON result (`claude -p --output-format json`, as in the shipped
profile template; a bare `claude`/`claude-code` CLI command without
`--output-format` is given `--output-format json` so its reported model can be
read) reports its `.modelUsage`. A provider profile's `model`
field is shown as `configured` but is not proof: after the review a configured
model or a CLI that reports none counts as `unverified`. Model identity is
compared, not spelling: case, `[1m]`-style suffixes, provider prefixes
(`vendor/...`, `vendor....`), separators and date suffixes are normalised, and
two names one of which is a prefix of the other at a `-` boundary are treated
as possibly the same model and refused. Every round records both models,
their status, and the independence result in `findings-round-N.json`,
`state.json` (`round_models`), `loop-summary.json`, the collaboration artifact,
and the run report's Provenance section.

Before invoking a reviewer the runner refuses an already-known same-model
reviewer or an unverified builder; after the review it accepts only a
`reported` reviewer model and refuses a reviewer whose model equals the
builder's, or whose independence cannot be established. It exits 6 without
accepting a verdict; the driver stops as `review_independence` (a park under
attended profiles, a termination under `unattended`). A refusal before
invocation writes no findings file and debits nothing; a refusal after
invocation writes the round's findings with verdict `INDEPENDENCE_REFUSED` so
the measured cost is debited, then stops.

The owner may declare `review.allow_same_model: {"reason": "..."}` in
`automation.json`; the reason must be non-empty and the block accepts no other
key. Like `spec.md` and `plan.md`, `automation.json` is an owner file: an
uncommitted edit a build/test-fix/review-fix session leaves in it is discarded
(and its diff kept) when the session returns or the run stops, so a builder
cannot grant itself the exception. When the exception is used,
`independence: exception`, the reason (`independence_reason`: `same_model` or
`unverified_model`), and `same_model_exception_reason` appear in every review
record, including the run report. A record composed after a person accepted a
review through `/review-decide approve` copies these fields from the review
state. The exception is never allowed for an R3 phase, or when the phase's
task group cannot be mapped: the runner uses the driver's positional
phase-to-group mapping (the Nth `## US<n>:` group, whatever number is written
in the heading) and refuses the exception when a config `phases` override is
in force, the phase number is missing, or the group is not found. A phase
whose task group carries an `R3` risk marker in `tasks.md`
(e.g. `## US2: Account deletion (R3)`) never allows the exception; a different,
reported reviewer model is still independent on R3. On `--resume` from
`review_independence`, only `review.allow_same_model` is refreshed from the live
`automation.json` (providers.toml is read fresh by the runner); the rest of the
frozen review contract stays frozen.

Runs already parked before provenance was recorded, such as A1b, keep their
ledger and earlier records untouched. On resume the driver backfills the
builder model from the build/fix result files the run kept where it can, and
uses the current providers.toml model (or the adapter report) for the reviewer.
If either is unverified or the same, the review stops as `review_independence`
before any reviewer runs; the owner can add the `review.allow_same_model` reason
to `automation.json` (when the phase is not R3), give the reviewer a provider
that reports its model, or restart the run.

**An inconclusive review stops the round (run 6).** A reviewer that answers
INCONCLUSIVE with no blocking finding could not judge — it was shown a
truncated diff, or could not read it — and that is not review feedback.
The round stops for review recovery (`review_inconclusive`: a park under
attended profiles, a termination under `unattended`); no fix session is
run on a verdict that judged nothing, and it never becomes a PASS. The stop
gives the diff's line count against the limit on what the reviewer is shown,
and where that limit came from: `CCT_REVIEW_DIFF_MAX_LINES` if set, else
`review.diff_max_lines` in `automation.json`, else the default of 500 lines
(#504). Fix the cause and `--resume` runs the review again over the same
build commit. The run keeps the `review.diff_max_lines` it started with, so
to raise the limit for it, set `CCT_REVIEW_DIFF_MAX_LINES` on the
`--resume` command. The variable is not frozen: it is read again at every
start and resume.
INCONCLUSIVE with a blocking finding still has something to fix and keeps
the fix session.

**Resuming a terminated run at the review step (#190 D2).** Under the
unattended profile a `terminated_policy` run can be resumed when the fix
was outside the frozen contract: the reason is `provider_unavailable`,
`review_breaker`, `review_inconclusive`, `review_oversized` or `review_unmeasurable`, the phase's build commit is still the branch head, and
the frozen base is its ancestor. `--resume` then re-enters preflight (the
frozen admission record is reused, the reviewer probe runs again), keeps
`termination.json` and the triage report
under dated names, sets the failed round's review state aside, reopens the
outcome, and runs the review step again over the same commit — never the
build. Costs accumulate across the termination and the resume against the
same cap. A cap, an accounting, a runner or an origin termination still
needs a fresh run, as does a ledger that records no frozen base or whose
branch moved past the phase's commit; the triage report says which case
you may have, and `--resume` says why when it refuses.

**Pricing a hosted reviewer.** An OpenAI-compatible provider whose
`providers.toml` entry carries `price_usd_per_mtok_input` and
`price_usd_per_mtok_output` (both, in USD per million tokens) is measured
instead of estimated: the adapter prices the response's `usage` counts at
those rates and writes the figure to the cost channel, before it judges the
answer, so a reply that spent its budget on hidden reasoning still records
its tokens. Configure the provider's peak, cache-miss rates — the result is
a **conservative calculated cost**, never the exact bill when caching or
off-peak discounts apply. A response with no usable `usage` writes nothing
and the estimate applies. The second real unattended run (2026-09-10) was
the reason: a DeepSeek round billed at under a cent was debited at the $2
estimate.

**The reviewer probe (unattended only).** A healthcheck verifies an install
or a port — `codex --version` passed while `codex exec` was broken, and
`/v1/models` answered while the completions carried no content, and each
cost a real run its first review round. So at admission, after the gating
reviewer's healthcheck, an unattended run sends it one small review request
through the real review path (`review-round-runner.sh --probe`: the same
provider resolution and fallback chain, adapter command, sandbox, timeout
and verdict parser a round uses) and requires a parseable verdict back —
any of PASS, FAIL or INCONCLUSIVE, as the model wrote it. No verdict
terminates `provider_unavailable` before a build session is paid for; the
answer is kept in `<ledger>/reviewer-probe.json` and journalled as
`reviewer_probe`. The probe is one invocation and is debited like one:
metered when the adapter reports a cost, else the same per-invocation
estimate. It checks readiness, not review quality.

**When the cap is hit** the run parks rather than stopping dead:

```
[auto-build] PARK: cap_exceeded — cost cap: spent $24.10 metered + $2 estimated of $25
```

Raise `caps.cost_usd` in `automation.json` and re-run with `--resume`; the
resume path re-reads `caps` from the live config and restarts the wall-clock
guard.

Spend is checked before every build or fix session, before every review
round, at every phase gate, and once more before the landing gates. The invocation that crosses the cap still
finishes, since it cannot be stopped midway, so a run can end up to one
invocation over; it then parks before anything else runs, and never marks the
phase done or publishes over its cap.

**Raising the cap mid-run.** Config is frozen into
`.cct/auto-build/<feature-id>/config.snapshot.json` at launch, so most edits
to `automation.json` during a run are ignored by design. `caps.cost_usd` is
the exception: attended profiles (`advisory`, `pr`, `merge`) re-read it from
the live config **at each phase gate** and before the landing gates, so a raise applies without waiting to
be parked. The change is announced on stdout and journalled as `cap_updated`.
A non-positive value is ignored. A **lower** cap is honoured too — winding
an expensive run down is a legitimate action — and is enforced immediately:
if spend already exceeds the new value the gate parks `cap_exceeded` there
and then, rather than committing and finishing over budget. The
`unattended` profile does **not** re-read caps — such a run is bound to the
config it was admitted against, and an unaudited mid-run policy change
would break that binding; it must park or terminate to change a cap.

> **Upgrading from before v1.1?** The cost cap was silently inert in earlier
> versions: the driver parsed `total_cost_usd` from the reviewer CLI's result
> as a single object, but the current CLI returns an array, so spend
> evaluated to `0` and `caps.cost_usd` never accrued or triggered (fixed in
> #197/#198). If you relied on that cap for protection, you were not
> protected. Re-check the value you have set before your next run.

## Coverage Contract

An autonomous build can additionally enforce a **frozen coverage contract**
(#222, increment C1 of #190) declared in `automation.json`:

```json
"verification": {
  "coverage": {
    "command": "npm run coverage",
    "artifact": "coverage/coverage-summary.json",
    "parser": "istanbul",
    "baseline": "none",
    "min_line_pct": 80
  }
}
```

- **Frozen during preflight.** The preflight initialiser resolves floors
  (from `coverage.preset` naming
  `shared/templates/<preset>/verification-preset.json`, with
  `automation.json` overriding per key), captures the base branch's
  baseline for brownfield runs (`baseline: "admission"` names the point in
  the run, not the actor), and freezes the full contract into the run
  ledger. Every later gate reads ONLY that frozen copy — editing the
  preset, the config, or the on-disk contract after initialisation moves
  nothing, and tampering parks an attended run or terminates an unattended
  one.
- **Enforced at `floor_enforced_at`** (`landing`, the default, or `phase`),
  in a throwaway worktree at HEAD. That is side-effect isolation, not a
  security sandbox: harness-provided paths (`CCT_PROJECT_DIR`,
  `CCT_SPECS_DIR`) are rebound into the worktree, so ordinary writes never
  reach the canonical checkout, but arbitrary project code that goes
  looking for the real checkout is not confined. Floors are absolute;
  brownfield runs additionally fail on
  regression beyond `max_regression_pct`, measured in percentage points
  against the frozen baseline. A floor whose metric the artifact lacks
  fails closed.
- **Failure parks (attended) or terminates (unattended)**, naming the
  measured number and the floor. Attended parks are resumable: raise the
  coverage (or fix the tooling), commit, and `--resume` — anything
  committed past the last reviewed HEAD gets its own review PASS before
  the gate reruns.
- Parsers: `istanbul` and `lcov` (`cobertura`/`jacoco` are refused as not
  implemented in C1). `skip_is_failure` belongs to the visual gate below.

## Runtime Conformance Evaluator

A run can also require that mapped requirements be proven against the
**running application** (#242, increment C2 of #190 §6). Whether it is
required is DERIVED from `specs/<feature>/verification.yaml` — any `FR-N`
mapped to a `kind: runtime_conformance` verifier — never from a config
flag; an operator-supplied `conformance.required` is rejected by name.

```json
"verification": {
  "conformance": {
    "evaluator": "codex-eval",
    "timeout_sec": 600
  },
  "app": {
    "command": "npm start",
    "ready": { "url": "http://127.0.0.1:3000/health", "timeout_sec": 30 },
    "stop_timeout_sec": 10
  }
}
```

The application is declared at `verification.app`, one level up from the
evaluator, because the visual gate (#239, increment C3) consumes the same
running instance: the driver launches it once per landing gate however
many consumers read it. `verification.conformance.app` is refused by name
with a migration message — a silently ignored block would leave your
launch command inert.

- **The evaluator is a capability, not just a healthy provider.** Its
  providers.toml entry must declare `conformance_command` — an
  evaluator-specific command template (with the `{review_request}`
  placeholder) whose flags and tooling you grant for exercising a running
  app. A reviewer-only provider is refused by name: a read-only review
  profile or a plain prompt-in/text-out adapter can only fabricate runtime
  evidence. Unattended runs refuse at admission (exit 1, no ledger);
  attended runs park at the gate.
- **The driver owns the app.** It launches `app.command` in its own
  process group, captures output to the ledger, proves readiness, and
  stops the whole group (TERM→KILL) afterwards. Readiness is bound to THAT
  launch: the probe must FAIL before the app starts (an already-answering
  responder is unattributable), succeed within `ready.timeout_sec`, and
  the spawned group must still be alive when it does. The evaluator-facing
  address is `app.interface`, else `ready.url`; both must be http(s) and
  share an origin, and command-based readiness requires an explicit
  `app.interface`. The block is REQUIRED whenever `verification.conformance`
  or `verification.visual` is present, and validated by one shared
  implementation so both consumers enforce identical rules.
- **The landing gate executes, it does not infer.** After the coverage
  gate and before finalize/push/PR, every frozen `kind: deterministic`
  verifier is RUN (its own command, bounded), then the evaluator is
  invoked once with a driver-authored request carrying the frozen criteria
  and app interface. It must answer with exactly one fenced JSON block
  echoing every criterion's full tuple plus a `pass`/`fail` verdict and
  evidence; anything missing, duplicated, altered, invented, or malformed
  fails closed. `verification-results.json` records FR → per-verifier
  results, and an FR is green only when all its verifiers are.
- **The checkout may not move.** The gate requires an empty `git status`
  (untracked included) before and after; any mutation by a verifier, the
  app, or the evaluator disposes `git_anomaly`, and a tainted checkout
  suppresses the termination artifact commit and push.
- **Every invocation is accounted for** through the same cost channel and
  caps as reviewers. A measurement comes only from the adapter-written
  cost file; the evaluator's own text is never parsed as a measurement.
  Missing, malformed, or negative values debit the conservative
  per-invocation estimate only when estimates are ACTIVE — always for
  `unattended`, opt-in for attended runs via `unattended.budget`; with
  estimates inactive an unmetered invocation debits nothing, exactly as
  for reviewers. A cost the ledger cannot record disposes
  `cost_accounting_failed` (parking an attended run, terminating an
  unattended one), and that reason deliberately refuses `--resume`
  rather than forgive unrecorded spend.
- All bounds (`timeout_sec`, `ready.timeout_sec`, `stop_timeout_sec`) are
  positive INTEGER seconds — the gate enforces them with integer shell
  arithmetic, so a fractional value would be uncomputable rather than
  merely imprecise.

## Visual Verification Gate

A run whose spec maps any FR to a `kind: visual` verifier additionally
requires the **driver-owned visual gate** (#239, increment C3 of #190 §6).
As with conformance, the requirement is DERIVED from
`specs/<feature>/verification.yaml` — never from a config flag (an
operator-supplied `required_when_ui_in_scope` is rejected by name):

```json
"verification": {
  "visual": {
    "command": "npm run copilot:review",
    "artifact": "tmp/ui/critique-feedback.json",
    "url": "http://127.0.0.1:3000/",
    "timeout_sec": 900,
    "skip_is_failure": true
  },
  "app": {
    "command": "npm start",
    "ready": { "url": "http://127.0.0.1:3000/health", "timeout_sec": 30 },
    "stop_timeout_sec": 10
  }
}
```

`stop_timeout_sec` is **required** whenever `verification.app` is present —
`validate-automation-config.sh` refuses the config without it, and the driver
exits before the first phase. The conformance example above carries it too.

- **Frozen during preflight, and unskippable by omission.** The criteria
  (each FR's statement, sha-pinned) are frozen whenever the spec maps
  `kind: visual` — with no `verification.visual` block the command side
  freezes all-null and the gate PARKS rather than waives. `visual.url` is
  the harness's browser base, frozen and same-origin with the resolved
  app address; the shared `verification.app` block (one app object, one
  launch per landing gate) serves conformance and visual alike.
- **The harness runs isolated.** The command executes in a detached
  throwaway worktree at HEAD under C1's environment discipline
  (`CCT_PROJECT_DIR`/`CCT_SPECS_DIR` rebound, `OLDPWD` dropped, the
  review cost channel unset), bounded by `timeout_sec`. Afterwards the
  gate re-proves artifact containment, requires a freshly produced
  regular file, requires the worktree's HEAD unmoved and its tracked
  diff clean, and IMPORTS the evidence into the run ledger
  (`visual/critique-feedback.json` + `harness.log`) as a publication —
  a failed import never leaves an earlier run's PASS in place.
- **The verdict is read in a fixed order** over the ledger copy: closed
  shape → effective mode (absent = degraded) → cross-field consistency →
  `passed` must equal "every criterion is pass" → skip legality →
  `skip_is_failure` policy → exact identity with the frozen criteria →
  per-criterion verdicts (`pass|fail|skip|unreached`). `unreached` is
  ALWAYS red — no policy turns an abort into verification — and a
  non-zero harness exit is fatal even when the artifact reads green.
- **`skip_is_failure` defaults to true** and is frozen with the
  contract: a degraded or mode-less result FAILS even when it says
  `passed: true` — a skipped visual check is never a pass by absence.
  Freezing `skip_is_failure: false` is the only way a degraded run
  lands; the waiver is explicit, journalled, and every waived criterion
  is marked `waived` in `verification-results.json`, so a degraded pass
  is never indistinguishable from full verification. Failures dispose
  `visual_gate` (sharing the commit-bound recovery arm), carrying the
  critic's `critique:`/`fixes:` in the evidence.
- **ESTIMATE-metered, always.** The harness is arbitrary project code,
  so the cost channel is never handed to it and its output is never
  parsed as a measurement: every invocation debits the conservative
  per-invocation estimate when estimates are active (always under
  `unattended`, opt-in for attended runs) and nothing when inactive —
  debited immediately after the harness returns, BEFORE the evidence
  checks, so a failing or evidence-destroying run is still charged. A
  cost the ledger cannot record disposes `cost_accounting_failed`.
- **The isolation threat model is deliberate** (plan decision 10): the
  worktree protects the canonical checkout from persistent TRACKED-file
  mutation and keeps ordinary side effects out of your working copy. It
  is NOT a security sandbox — untracked-evidence forgery inside the
  worktree and swap-and-restore races by an active same-user process
  are out of scope. The gate bounds an unattended pipeline against a
  drifting or sloppy harness, not against a hostile local user.
- **The gate does not run Local consistency.** The `visual-review` rubric
  item that compares a changed screen with its render at the phase base
  (#573) is a standalone check the build agent runs with `npm run
  copilot:review`. Under `CCT_VISUAL_REQUEST` the harness ignores
  `CHANGED_ROUTES`, `BASE_URL` and `PHASE_SCOPE` with one warning line and
  writes the artifact the gate reads today, with no new key.
- **The gate does not run parity mode.** Comparing each screenshot with a
  reference image and scoring structural parity (#572) is a standalone
  check the build agent runs with `npm run copilot:review`. Under
  `CCT_VISUAL_REQUEST` the harness ignores `REFERENCE_DIR` and
  `PARITY_THRESHOLD` with one warning line of its own and writes the
  artifact the gate reads today, with no new key.

## A Session That Did Not Finish

A headless session's result can read `subtype: "success"` when the session
did not finish its work. Before anything a build, test-fix or review-fix
session wrote is tested, committed or reviewed, the driver reads two more
things in the result (#586):

- **An error result.** `is_error: true` is never a completed session,
  whatever the subtype. A request refused at the account's usage limit
  returns this way, with `api_error_status: 429` and the limit message as its
  text.
- **The usage limit reached mid-session.** The harness then gives the session
  a short grace allowance and cuts it off; the result is not an error. The
  driver goes by the harness's own record: a `rate_limit_event` in the
  session's stream with `rateLimitGraceActive: true` or `status: "rejected"`.
  Neither stops a session that extra usage carries on, since nothing is cut
  off there: `overageStatus` reads `allowed` or `allowed_warning` beside the
  grace flag, or `isUsingOverage` is true beside `rejected`.
  The session's text decides nothing. The harness asks a session in its
  allowance to say the limit was reached whether it finished or not, so a
  session that reports finishing there is stopped as well; the next session
  would normally meet the limit in any case. A session that ran near the limit without
  reaching it (`status: "allowed_warning"`) is not affected.

Either one stops the run as `build_session_error`, a park on the attended
profiles and a policy termination under `unattended`:

```
[auto-build] PARK: build_session_error — the session ended on a usage limit and did not complete (phase 5): "You've hit your 5-hour limit · resets 2:10am (America/New_York)" — its result reads subtype=success, is_error=true, api_error_status=429 (see <project>/.cct/auto-build/<feature-id>/phase-5/fix-result-1.json)
```

The detail quotes the first line of the session's own text. An error result
is called a usage limit when its status is 429 or its text matches the
usage-limit pattern of `scripts/cooldown-supervisor.sh`
(`CCT_SUPERVISOR_DEFAULT_USAGE_PATTERN` in
`scripts/lib/supervisor-defaults.sh`), and an error result otherwise.

The session is debited like any other. What it wrote stays in the working
tree, except an edit to `spec.md`, `plan.md` or an increment's
`s<N>-plan.md` or `s<N>-spec.md`, which is put back with its diff kept in the
phase's ledger directory (see "Sessions, Resumes and Review Stops" below): it
is not tested, not committed
as the phase and not reviewed. (A
termination's artifact commit takes the feature's spec directory, as it does
for every termination.)

To continue a parked run once the limit has reset, commit or discard what the
session left and rerun with `--resume`. As for every `build_session_error`,
`--resume` needs a clean working tree and a passing `test.command`; the
phase's build session then runs again, or the review does when the phase
commit already exists. An `unattended` run terminates, and like every
`build_session_error` termination it needs a fresh run.

Under `scripts/cooldown-supervisor.sh` with an attended `--profile`, the
supervisor reads the park's record: for a `build_session_error` whose detail
opens with the driver's own limit words ("the session ended on a usage limit"
or "the session hit the usage limit") it cools down and relaunches with
`--resume`. That continues without anyone when the
session left a clean tree and passing tests, as a build or review-fix session
refused on its first request does, and stops at the same refusal otherwise. Under the
supervisor's default `unattended` profile the driver exits 6, which the
supervisor treats as terminal.

The mid-session rule needs the claude backend's array result, which the CLI
prints only with `--verbose`, so the driver passes it. The pi backend carries
no `rate_limit_event`, so only an error result stops a session there. Codex results are read by their own rule:
any error event already fails the session.

## Under the Cooldown Supervisor

`scripts/cooldown-supervisor.sh <feature-id>` keeps a run alive over
usage-limit pauses. It launches the driver, reads each exit, and waits and
launches again, stops for a person, or ends (issue #629).

**It can start the run.** Before each launch it looks for the driver's ledger,
`.cct/auto-build/<feature-id>/state.json` in the worktree (or under
`CCT_AUTOBUILD_DIR`). With a ledger it launches the driver with `--resume`;
without one it launches it without, with the supervisor's `--profile` and
`--backend` either way. A first launch that ends before the driver wrote a
ledger is repeated the same way when the supervisor runs again. The supervisor
does not pass `--start-phase`, `--config` or `--max-phases`: if you need one,
start the driver yourself, and the supervisor then resumes that run. Its
default `--profile` is `unattended`, which the driver refuses for a feature
whose `automation.json` declares another profile: give the one it declares.

**A ledger that is gone is not started over.** When the supervisor has found
the driver's ledger once and no longer finds it, it launches nothing and parks
(exit 4), naming the path. It resumes the run once the ledger is back: restore
it, or start the driver yourself to make one.

**What each driver exit does.** A stop is read from the driver's record of that
launch (`escalations/esc-N.json` in its ledger), not from words in its output,
so a stop that quotes a session saying "quota" or "rate limit" still waits for
you:

| The driver | The supervisor |
|---|---|
| exits 6, a policy termination | ends `terminated_policy`, exit 6; it never relaunches |
| exits 3, a milestone pause | parks |
| exits 4, a session ended on the usage limit | cools down, then resumes |
| exits 4 with `provider_unavailable`, and the provider's error matches the usage-limit pattern | cools down, then resumes |
| exits 4 for any other reason, or with no record of this launch | parks |
| exits 0, and its ledger reads `done` | takes it as a clean exit |
| exits with another error, and its ledger reads `parked`, `milestone-paused` or `terminated_policy` | parks |
| exits any other way | searches the whole output for the usage-limit pattern: a match cools down; otherwise exit 0 is a clean exit and anything else parks |

A park says what decided it: the driver's reason and escalation, the milestone
pause, the status the ledger reads, or that no record of the launch was found.
`--max-attempts`, `--max-cooldowns` and `--max-wall-sec` bound every launch, a
first one included.

Three things to know:

- A Codex or Pi session that ends on a limit can stop without the driver
  naming the limit (`build session subtype=error`). The supervisor parks.
- With `--routing`, a failed launch is read by the routing rules instead of
  this table. For a `build_session_error` or `provider_unavailable` stop they
  get the detail of the driver's record, and nothing for a stop that needs a
  person: that one parks with `routing_unknown_failure` and says what decided
  it, with no retry and no failover. An exit that this table reads by
  searching the output is still read from the whole output. The first launch
  and the ledger that is gone work as above.
- After a clean exit the supervisor counts unchecked boxes in `tasks.md`. A
  run that landed still ends the supervisor `parked` when the file keeps some,
  a checkpoint list for example.

## A Phase That Skips Its Tasks

A pitch's circuit breaker can name cuts, each with a trigger ("cut 2: end of
week 2, if US4 has not started: drop the CLI option"). A cut is the owner's
decision alone. In one run a build session read a cut's note in `tasks.md`
as an instruction three days into the cycle, built one line of one task and
reported the phase done "under cut 2"; the tests passed, the reviewer passed
the small diff and the scope went to `done` (#609). The driver now holds each
phase to its task group in three places.

**The build prompt.** The session builds every task of its `## US<n>:`
group. A cut, scope drop or deferral named in the spec, the pitch or
`tasks.md` is never taken on the session's own reading of its trigger. A
session that believes a task cannot or should not be built ends its final
message with one line that starts `AUTO-BUILD-INCOMPLETE:` and names the
tasks and the reason, instead of reporting the phase done. The prompt lists
the owner-stated cuts in force for the phase.

**The task check.** After the phase commit and before any review, the driver
reads the task rows of the phase's group and the File(s) column of each row:
backticked paths, or comma-separated items without backticks; a directory
entry matches any file under it and an entry with `*` is a glob. A bare name
after a full path in the same cell is that path's sibling
(`` `src/x/config.py`, `tools.py` `` asks for `src/x/tools.py`), and a changed
file with that name anywhere also satisfies it: a deliberate leniency (a
planner's bare name may mean a file elsewhere), so a same-named file in
another directory can satisfy the row. The phase stops when the
session's result carries the marker, or when a file a task row names was not
changed at all between the phase's start and its commit. A session that
changed nothing and carries the marker stops the same way, not as
`git_anomaly`. A session that carries the marker and after which
`test.command` fails stops at once, under every profile, as
`incomplete_phase`, before any test-fix session runs (see "Sessions, Resumes
and Review Stops").

**Whose edits count.** The rows are read as the owner wrote them: as
`tasks.md` had them where the feature branch left its base branch (its merge
base with `branch.base`, else the run's base), with the row changes of every
owner commit since, oldest first. A commit is a session's when its subject has
`[auto-build]` (the driver commits the sessions' work under that tag) or when
the ledger recorded it as made while a session ran: the driver records HEAD
before and after every build and fix session, and a session that commits
itself is caught there (`session_commits`, journaled), also when the session
ends in a stop (an error result, a usage limit), which records it first. Those
commits are also kept in `auto-build-session-commits` in the repository's git
directory, with a fallback at `.cct/auto-build-session-commits` when that
write fails, so a fresh ledger on the same branch (an earlier ledger
archived) still reads them as the session's. Every other commit is
the owner's. So an owner who corrects a wrong path in a row and commits is
heard by the check and by `--resume`; a session that rewrites a row is not.
Each build attempt starts with fresh result files: a retry never reads an
earlier attempt's `build-result-*.json`.

**Earlier attempts.** A phase rerun on a fresh ledger (`--start-phase` after
an earlier run's attempt) has its earlier attempts' build commits on the same
branch, `feat(<id>): phase <n> — … [auto-build]`. The files those commits
changed count as done for the rerun, as long as they still differ from the
tree the earlier attempt started from at HEAD (an attempt the owner reverted
counts for nothing); the first attempt itself is judged on its own commit.
An attempt that no review record of the phase follows on the branch is put in
the rerun's review (see "What a run lands was reviewed" in "Sessions, Resumes
and Review Stops"). To start on a fresh ledger, move the old ledger directory
away first: a start without `--resume` over a ledger that exists is refused
under every profile, with or without `--start-phase`, before anything runs.

- A row whose File(s) cell is empty or `—` asks for nothing (an audit task,
  say), and a group with no table that has a File(s) column is skipped with a
  note in the journal (`task_check_skipped`), so a spec that names no files
  runs as before.
- Under `pr`, `merge` and `unattended` a stop is `incomplete_phase`: a park on
  the attended profiles, a policy termination (exit 6, fresh run) under
  `unattended`. Under `advisory` the gap is recorded instead
  (`task_check_noted`): the reviewer is told which files were never changed,
  the summary's phase entry says `Tasks: INCOMPLETE`, and the run goes on.
- The ledger keeps the result per phase (`task_check`: `passed`, `skipped`,
  `noted` or `owner_resolved`, and `task_gaps`), and the summary's phase entry
  has a `Tasks:` line.

**The owner states a cut** with a line in `tasks.md`:

```markdown
<!-- cut: tasks 19,20,22 (owner, 2026-12-16) -->
```

The task numbers are those of the `#` column, as numbers or `N-M` ranges
separated by commas or spaces; anything else ends the list, and a task the
list misses stays required. A cut line that names no task is journaled
(`cut_line_unparsed`) when the phase is checked. The rest of the line is free text. Cut lines follow
the same rule as the rows: those `tasks.md` had where the branch left its
base, then each owner commit's, oldest first (the cut lines it removes come
off, the ones it adds go on, even a line repeating one a session wrote). A
cut line in a session's commit never counts, whichever run wrote it. The driver also freezes the accepted set in the ledger
(`accepted_cuts`) at the check and at the owner's resume; the reviewer and
the summary read that set. A file a cut task names
is not asked for, unless another task of the group names it too.

**Resuming a park.** Either build the missing tasks or commit the cut line,
then `--resume`. With the phase's commit in place, `--resume` needs a clean
working tree and a passing `test.command`, and runs the file check again with
the rows and cut lines as the owner's commits now give them; it refuses, naming the files, while any is
still unchanged. Resuming is the owner's decision on anything the session
said with the marker; the reviewer and the summary are told the owner
resumed over it. The phase then goes on to its review, which covers the
owner's commits as well. When the stop came before the phase's commit,
`--resume` takes the work committed by hand as the phase's when it is the
whole phase and the tests pass (see "Sessions, Resumes and Review Stops");
otherwise, and when nothing was committed outside the spec directory (a cut
line alone), it runs the phase's build session again, and the prompt lists
the cuts now in force.

**The reviewer is told.** Every review request of a phase, gating and
advisory, carries a section "What This Phase Was Meant to Build": the group
as `tasks.md` had it when the phase started, every row whose File(s) the owner's
commits have changed, added or removed since (as the task check reads them), the owner-stated cuts the driver
accepts, and under `advisory` the files the check found unchanged. It says a
task the diff does not build is a blocking finding unless the driver lists it
as an owner-stated cut; a builder's statement that a cut applies is not one.
The driver passes the section to `review-round-runner.sh` as a file named by
`CCT_REVIEW_PHASE_CONTEXT`.

**The hill chart.** A phase the check stopped (and the owner resumed) or
flagged under `advisory` never marks any of its scopes `done` (one gap holds
every scope the phase names), and neither does any other phase, earlier or
later, that names the same scope; they stay `downhill` until the owner
sets them with `/hill`. A scope the owner cut with `/hill <scope> cut` is
never moved.

## Sessions, Resumes and Review Stops

Seven issues built unattended in one night stopped, or let a defect through,
in ways that each needed a person's hands (issue #629). The driver now
handles four of them itself, and two more stops the run of issue #630 showed.

**The driver's own ledger.** The driver's ledger lives under `.cct/` and is
never committed. Preflight refuses a checkout where `.cct/` is tracked or not
ignored, naming `.gitignore` or `.git/info/exclude` as the fix (#666); every
driver commit leaves `.cct/` out of the index even if the ignore is missing.
The review runner ignores `.cct/` in its dirty-worktree check, and a refusal
before any reviewer runs (a dirty worktree, exit 5) stops the driver as
`git_anomaly` naming the refusal, not as a review verdict with a missing
findings file.

**A session's edit to the spec files.** The feature's `spec.md` and
`plan.md` (in `specs/<feature-id>/`, or the pitch's directory), and every
increment's `s<N>-plan.md` and `s<N>-spec.md` beside them, are the owner's:
the origin gate compares the alignment record with them. A build
session that added a sentence to `plan.md` used to get it into the phase
commit, and the phase gate then stopped the run at `origin_gate` ("alignment
record older than plan.md (stale)"). Now, when a build, test-fix or
review-fix session returns, the driver puts back an uncommitted change the
session left in any of these files, an edit or a deletion, as HEAD has it,
before it tests, commits or reviews anything the session wrote. It does the
same at every stop where it discards a session's uncommitted `tasks.md` edit: a stop
during a phase, a signal that ends a session, and a session whose commits
could not be recorded. Each file put back is journaled as
`session_spec_edit_discarded` and reported on stderr; a file that cannot be
put back is journaled as `artifact_error` and reported on stderr, with the diff
that was kept (below) or the words that the change could not be kept, and the
origin gate decides as before.

- The increment files put back are the ones HEAD has directly in the spec
  directory whose prefix is a lower-case `s` and digits only, the rule both
  spec gates use (the "Increment Artifacts" section of the `spec-workflow`
  skill): `s2-plan.md` and `s10-spec.md`, not `s2a-plan.md`,
  `s2-draft-plan.md` or `s2.1-plan.md`. Because the names come from HEAD, an
  increment file a session deleted is put back too. An increment's
  `s<N>-tasks.md` is never put back: no gate dates it and the driver does not
  read it, so it is treated as any other file a session changed.
- Before a file is put back, the session's change to it is written as plain
  patch text to the phase's ledger directory as
  `discarded-<file name>-<k>.diff` (`discarded-plan.md-1.diff`,
  `discarded-s2-spec.md-1.diff`), `<k>` being the lowest number from 1 not yet
  used, so a file is never overwritten and several sessions of one phase that
  each edit `plan.md` leave `-1`, `-2` and so on, in order. It holds the
  working tree's difference from HEAD, also for a file the session took out of
  the index, and, when the session had staged another text than the one in the
  working tree, that text's difference after it, under the line "Staged, and
  not what the working tree held:". For a deleted file it holds the deletion of
  every line. The journal detail and the stderr line name the file by its path
  relative to the project. If it cannot be written (no current phase, or a
  phase directory that cannot be written) or would be empty (the session only
  took the file out of the index), the file is put back all the same
  and the detail says the discarded change could not be kept. The diff lives
  in the ledger, which is git-ignored and never committed, beside the phase's
  prompts and session results; it is not in the review view's evidence list.
- When a session replaced a spec file with a directory that has anything in
  it, the directory is first moved, whole, to the phase's ledger directory as
  `discarded-<file name>-<k>.dir`, because putting the file back would delete
  what is in it. The journal and stderr lines name where it went. If it cannot
  be moved, it stays as it is, the file is not put back, and the
  `artifact_error` line says that the file is missing.
- A spec file HEAD does not have is left as it is, staged or not, and a
  change the session committed itself is not undone. The origin gate judges both, and still
  stops a session's committed edit.
- The rule holds whatever the plan's origin type, and even when a task row
  names the file. A phase whose task is to edit its own plan loses that edit,
  and the task check finds the file unchanged: under `pr`, `merge` and
  `unattended` the phase stops as `incomplete_phase`; under `advisory` the gap
  is noted (`task_check_noted`) and the run goes on. A phase that changed
  nothing else stops before the task check, under every profile, because there
  is nothing to commit.
- `tasks.md` is handled as before: an uncommitted session edit is discarded
  at a stop and left alone when a session returns.
- The build, test-fix and review-fix prompts say not to edit `spec.md`,
  `plan.md` or an increment's `s<N>-plan.md` or `s<N>-spec.md`, that the
  driver discards such an edit, and that a session that finds one of
  them wrong, or a finding that asks for a change to one, says so in its final
  message so the owner can decide. A review-fix session disposes such a
  finding `deferred`, with what should change.
- Known and left alone: a session that runs `git mv plan.md plan2.md` gets
  `plan.md` back, and the staged copy `plan2.md` stays and lands in the phase
  commit, where the phase's reviewer sees it; the origin gate does not read
  it. A session that creates an increment file HEAD does not have
  (`s3-plan.md`) keeps it, as a session that creates `spec.md` does, and the
  origin gate judges it. Neither case is detected or undone.

**The review record after an `origin_gate` stop.** A phase gate that stops at
`origin_gate` after the phase's review passed leaves that phase's review
record uncommitted, and `--resume` used to refuse on the unclean tree however
often it ran. When `--resume` finds the origin check passing, it now commits
the record itself before it goes on: the file the ledger names
(`.phases[<n>].review_record`) and `collaboration/build-review.md`, and
nothing else, on the run's own branch only (`review_record_committed`,
journaled). The journal detail and the stderr line name the paths that commit
holds, read from the commit; when the named record was missing, so the
commit held `build-review.md` alone, the detail says that the named record was
not there to commit. The resume goes on either way. The phase gate then runs
again and commits its summary line as always; with the record missing, it
archives the record again from the review the run holds, or stops as
`git_anomaly`.

- With nothing pending (a stop at preflight, or a record already committed)
  nothing is committed and the resume goes on as before.
- A resume on any other branch, a git failure in that commit, or a ledger that
  names anything but a review record of that phase in `collaboration/` (or one
  behind a symbolic link) refuses the resume and leaves the stop unresolved.
- Any other uncommitted path is left alone, and the resume refuses on the
  unclean tree as before.

**The review record after a `cap_exceeded` stop.** A cap stop between a passed
phase review and the phase gate leaves the same pending review record. After
the cap check passes on `--resume` (the raised cap is in the live config), the
`cap_exceeded` resume arm commits the ledger-named record and
`collaboration/build-review.md` by the same validated rule as the `origin_gate`
resume, before resolving the escalation, so the clean-worktree preflight lets
the resume continue (issue #629, with #666). A stop with no pending record
commits nothing.

**Tests that fail after a review fix.** When `test.command` fails after a
review-fix session, one test-fix session runs, with the prompt a test-fix
session after the build gets (the failing command and the tail of its
output), and the tests run again. If they pass, the round goes on, and the
one fix commit holds both sessions' work. If they still fail, the run stops as
`test_failure`; the detail still says `tests failed after review fix` and
names the phase, the round and the last log, and the history has
`test_fix_sessions: 1`.

- There is one such attempt for each review-fix session. It is not a
  review-fix session against `build.max_fix_sessions_per_phase`; it adds one
  to the phase's `fix_sessions` in the ledger, as a test-fix session after
  the build does.
- It is a session like any other: spend is checked before it, its cost is
  debited, a session that did not finish stops the run, and the phase's
  guidance block is in its prompt.
- Each run of `test.command` after a review fix, pass or fail, is journaled
  as `review_fix_tests` with the phase, the round, the attempt, the exit code
  and the log. `phase_tests` and the phase's `test_rc` and `test_log` remain
  the test gate after the build.
- Its files in the phase's ledger directory are
  `fix-prompt-review-tests-<round>.md`, `fix-result-review-tests-<round>.json`
  and `test-fix-review-tests-<round>.log`.
- The review-fix prompt says that the driver runs the project's test command
  after the session, and that a change to the tests must also update every
  place the project pins their number or lists them.

**What a review stop reports.** A `review_breaker` stop raised by the review
loop, the driver's own (fix sessions exhausted) or one the review runner
tripped, says for each round that has a findings file in `.cct/review/` how
many blocking findings it had, how many were new and how many repeated. A
finding is repeated when an earlier round's findings file had a finding with
the same repeat key: the same file, category and location, the identity the
runner's stale-finding breaker already uses. A reworded finding
about the same place is therefore repeated, and a finding about another place
in the same file is new. The counts are in the stop's history as
`review_rounds`, a list of `{round, blocking, new, repeated}`, and in a clause
of its detail, so the terminal line, the run report and the notification show
them:

```
[auto-build] PARK: review_breaker — max fix sessions (3) exhausted in phase 2; blocking findings by round: round 1: 2 (2 new, 0 repeated); round 2: 2 (1 new, 1 repeated); round 3: 1 (0 new, 1 repeated); round 4: 1 (0 new, 1 repeated)
```

Rounds that keep repeating say the code is not converging; rounds that are
all new say the reviewer raises something new every round. Under
`unattended` the termination carries the same detail and history. The counts
never change whether a stop happens, which stop it is, or what
`/review-decide` may do with it. When they cannot be computed (the review
state or a findings file is missing or unreadable, a findings file is not
exactly one JSON object, or any finding, blocking or advisory, has no repeat
key), `review_rounds` is `null` and the detail says the counts could not be
computed.

**A session that says it could not do a task, and failing tests.** A build
session ended with an `AUTO-BUILD-INCOMPLETE:` line, the tests failed because
of what it left out, and the driver used to run every test-fix session and
stop as `test_failure`, never mentioning what the session had said. Now, when
`test.command` first fails after a build session whose result has that line,
the run stops as `incomplete_phase` at once, under every profile, with no
test-fix session run. The detail has the session's line, the exit code and
log of `test.command`, and says that the session's work is uncommitted in the
working tree. The ways on: finish the work, or state the cut in `tasks.md`,
commit it all on the run's branch and `--resume` (the next paragraph); or
remove what stopped the session, discard the uncommitted work and `--resume`
to run the build session again. The stop's history has `session_note`, an
empty `untouched` list, `last_log`, `test_rc` and `fix_sessions: 0`;
`phase_tests` and the phase's `test_rc` and `test_log` record the failure as
before. With passing tests, or without the line, nothing changes: the task
check reads the line as before, and failing tests get their test-fix
sessions. The driver cannot tell whether the failure is about the task the
session named, so under `advisory` a run that a test-fix session might have
repaired now stops.

**Work committed by hand after a stop.** A person who committed the missing
work and ran `--resume` used to get the phase's build session again, which had
nothing left to change, and a `git_anomaly` stop every time. A commit by hand
is a commit after the phase's start (`phase_base_ref`) that is not a merge,
not a driver commit and not one a session made (the same test the task check
uses for whose edits count), and that changes a path outside the spec
directory. The driver knows who committed, not who wrote the content: such a
commit may hold a session's uncommitted work, and the committer may be
another agent. On `--resume` from a `test_failure`, `git_anomaly` or
`incomplete_phase` stop of a phase that has no phase commit, the work
committed by hand is the phase's when all of these hold:

1. there is at least one commit by hand since the phase's start;
2. the phase's start is an ancestor of HEAD, with no merge commit between;
3. the tree outside the spec directory differs between the two;
4. every file the uncut task rows of the phase name differs between the
   phase's start and HEAD (the task check's measure, without its allowance
   for an earlier attempt's commits before the phase's start, which are not
   work done since the stop), and a commit that neither the driver nor a session
   made changed it. A file that only a session's own commit changed does not
   count until a commit by hand changes it too;
5. `test.command` passes on HEAD.

Then no build session runs for the phase. HEAD becomes the phase's commit,
and the phase goes on to its task check, its review from the phase's start
(so every commit since is in the reviewed diff) and its phase gate. When the
phase's last build session had written the `AUTO-BUILD-INCOMPLETE:` line, the
resume is the owner's decision on it: `task_check` is `owner_resolved`, the
line stays in `task_gaps`, the accepted cuts are frozen and the phase's hill
chart scopes are held. Without the line the ordinary task check runs.

- When there are commits by hand but condition 2, 3 or 4 does not hold, the
  driver says why on stderr, journals `hand_work_not_taken` with the reason
  (for a partial commit, the files still unchanged, and those only a
  session's own commit changed), and the phase's build session runs again as
  before. A group whose rows name no file cannot meet condition 4 and takes
  this path.
- When only the tests fail, `--resume` refuses with the log named and the
  stop unresolved. The tests run once per resume.
- With nothing committed, or only files in the spec directory (a cut line),
  the resume is as before. A `build_session_error` resume runs the build
  session again, because the session did not finish.
- When a build session finishes with passing tests, changes nothing and has
  no `AUTO-BUILD-INCOMPLETE:` line, and commits by hand meeting conditions 1
  to 3 exist, they become the phase's commit instead of a `git_anomaly` stop,
  and the task check judges missing files as it always does. A commit
  that a session made itself before the resume, after the phase's start, can
  land this way, reviewed with the rest. The stop is still `git_anomaly`, with
  the reason in the detail, in two cases:
  - HEAD moved while this attempt ran: a session committed its own work, or
    someone else committed meanwhile. Look at what was committed and, to
    change it, commit on top of it; then `--resume`.
  - Condition 2 or 3 fails. For a merge, take the merge out of the branch
    before `--resume`. Under `pr` and `merge` the driver has already pushed
    the branch at the stop and never force-pushes, so that needs your own
    force push first. For a phase start that is no longer in the branch's
    history, see "A branch rewritten while the run is stopped" below.

  A phase commit that fails for a git error is never replaced.
- Taking the work is journaled as `hand_work_taken`, naming the phase, each
  commit by hand, the HEAD taken, and any commit a session made itself in the
  same range. The phase in `state.json` has
  `hand_commits`, and `commits` has them and the HEAD taken, that HEAD last.
  On a resume the passing run is the phase's `test_rc` and `test_log`, the
  log kept in the phase's ledger directory as
  `test-by-hand-<escalation>.log`, and a `phase_tests` event says it followed
  work committed by hand. When a build session's own phase commit follows
  commits by hand, `hand_commits` is recorded too. The phase's entry in
  `automation-summary.md` then has a line `Commits by hand:` naming them. With
  a merge since the phase's start, or a phase's start that a rebase, an amend
  or a reset took out of the branch's history, they cannot be told from other
  people's commits: the phase has `hand_commits_merged` instead of
  `hand_commits`, and the line says why none is listed.
- Not covered: "whole work" is a check of changed files, not of content; a
  file touched but half done passes it, and the tests and the reviewer judge
  the content. The driver cannot tell an unrelated commit, a cherry-pick or a
  fast-forwarded branch from the phase's work: every commit since the phase's
  start, without a merge, is reviewed as part of the phase. A commit whose
  subject carries `[auto-build]`, or that the driver attributed to a session,
  is never a commit by hand. A test-fix session is not asked for the
  `AUTO-BUILD-INCOMPLETE:` line. `unattended` runs end on these stops and are
  not resumable, as before.
- Not covered: work for a later phase, committed at an earlier phase's stop.
  The earlier phase lands with it, and its review covers it. The later phase
  then starts with nothing left to build and stops as `git_anomaly` ("produced
  no changes") on every `--resume`. Commit only the stopped phase's work. If
  it has happened, commit by hand a change to every file the later phase's
  task rows name and `--resume`: the later phase takes that commit, and its
  review shows that change only.

**A branch rewritten while the run is stopped.** A rebase, `git commit --amend`
or a reset can leave the phase's start (`phase_base_ref`) outside the branch's
history. The phase's review starts from that commit, so the driver does not
move it: work committed by hand is not taken, and a build session that changes
nothing ends in `git_anomaly`, on every `--resume`, until the old history is
back. The stop's detail says how, with the branch's last commit that still has
the phase's start and no merge between, read from the branch's reflog (without
one, find it with `git reflog`; it is the phase's start itself when nothing was
committed after it):

1. `git branch <name>` keeps the rewritten branch under another name.
2. `git checkout -B <the run's branch> <that commit>` puts the old history
   back.
3. `git cherry-pick` each commit of the phase that only the rewritten branch
   has, such as one made after the rebase. Leave out its copies of commits the
   old history already has: such a pick stops because it is empty, or with a
   conflict when the rebase had one (`git cherry-pick --skip` leaves it out).
   Work amended into a commit whose subject has `[auto-build]` never counts as
   by hand under that subject: use `git cherry-pick -n` and commit it under
   your own.
4. `--resume`.

Under `pr` and `merge` the driver pushed the old history at the stop, so its
next push goes through. If you have pushed the rewritten branch since,
force-push the old history yourself before step 4. The resume gives the same
way on before it runs the phase's build session again; it does not refuse,
because a session that still has something to build completes the phase, with
the upstream's commits in the reviewed diff. Under `advisory` the run then
lands. Under `pr` and `merge` the driver's push is rejected, because the remote
still has the old history, and the run stops as `git_anomaly` until you
force-push the rewritten branch yourself
(`git push --force-with-lease <remote> <branch>`, which refuses when the remote
has moved since your fetch). Fetch and look first at the commits
the remote has and the branch does not: they can also be someone else's. A
commit you bring over from there is reviewed before the run lands. Do not follow
the four steps above at that stop: the phase is complete on the rewritten
branch, and the old history does not have it. If the branch was reset instead,
the driver finds out at the next `--resume`: it checks that the branch still
has every phase the run completed, and refuses when one is gone (the next
paragraph). The stop says what to do when the
remote branch, as last pushed or fetched, has commits the branch does not; a
push that fails for another reason says only that it failed. Rebase after the
run has landed.

**What a run lands was reviewed.** A phase's review starts at the phase's
start, and two things could lie outside every review: the work of an earlier
attempt at a phase that is run again on a fresh ledger, and a commit made on
the branch after the run's last review. And a phase the ledger has as done was
skipped without a look at the branch. Three rules cover this:

1. *Where a phase's review starts.* It is fixed once, when the phase first
   starts on a ledger (`review_base_ref` in the phase's entry in
   `state.json`). It is the phase's start, except in two cases. When an
   earlier attempt at the phase is on the branch and no review record of the
   phase (`docs(<id>): phase <n> review artifact [auto-build]`) follows it,
   the review starts before that attempt. When the tree outside the spec
   directory changed between the run's last review and the phase's start, it
   starts at that last review. When both hold, the earlier of the two counts.
   The ledger has the reason as `review_base_why`, the journal has
   `review_start_moved`, the phase's entry in `automation-summary.md` has a
   line `Review range:`, and the reviewer is told to review all of it. The
   run does not stop for it.
2. *What changes after the last phase's review.* When the tree outside the
   spec directory differs between the run's last review (`reviewed_head` in
   `state.json`) and HEAD, the driver reviews that range before the landing
   test gate. It is a review like a phase's: a FAIL gets fix sessions, a
   breaker stops the run, and `/review-decide` works on it. It is filed under
   the completed phase that finished last, in the ledger directory
   `phase-<k>/landing-review-<commit>`. An earlier review of the same range
   is kept beside it; when that one cannot be moved aside, the run stops as
   `git_anomaly` before the review starts. The summary gets an entry "Changes
   after the last phase's review", which names a kept copy of the review
   (`collaboration/build-review-landing-<commit>.md`) or says that a person
   accepted the range; the journal has `landing_review` and
   `landing_reviewed`. The caps are checked after it: a run it takes over a
   cap stops as `cap_exceeded` before anything lands, and the resume does not
   repeat the review. A commit made at a stop between a phase's review and
   the end of that phase counts as made after the review. A fix that the resume's own recovery review covered is
   not reviewed twice.
3. *A completed phase is skipped only while the branch has it.* On every
   `--resume`, before anything else runs, each completed phase's commits must
   be in the history of the run's branch, or the branch must have commits that
   make the same changes (`git cherry`), so a rebase that changed none of them
   goes on. Otherwise the resume is refused, with the ledger, the stop and the
   branch as they were. The refusal names the phase, its commits and the
   commit to go back to, and gives the four steps of the paragraph above, with
   one difference: step 3 takes each commit that only the kept branch has and
   that you still want. Work amended into one of the phase's commits needs
   `git cherry-pick -n` and a commit of its own. When the repository does not
   have the commit the phase was reviewed at (the ledger was copied to another
   clone, say), the refusal says so; fetch it from a repository that has it and
   `--resume`.

Not covered:

- Commits made by hand before a fresh ledger's review start: a run on a fresh
  ledger has no record of what was reviewed before it. That includes a commit
  by hand that an earlier attempt took in before its own phase commit, and a
  change a person made to a reviewed attempt's file before the rerun started.
- An earlier attempt whose phase commit was a commit by hand: it has no
  `feat(…)` commit, so neither this rule nor the task check sees an attempt.
- Changes in the spec directory do not move a review's start or bring on a
  review before landing. A review whose start moved still shows them.
- Rules 1 and 2 compare trees, not histories. A commit made after the last
  review and taken off again changes nothing. A reviewed change taken off the
  branch by a revert is shown to the next review as a removal; nothing stops
  the run for it.
- A rebase that resolved a conflict in a completed phase's commit, or an amend
  of one, changed that commit: the resume is refused although the content may
  all be there. After a rebase that changed none, the next review shows the
  upstream's changes too.
- A moved start makes the diff longer; `review.diff_max_lines` applies as
  before.

**What `test.command` has to cover.** `test.command` is the only project
check the driver runs. A check that CI runs and `test.command` does not, such
as a documentation build, a link check or a generated-file check, is first
seen on the pull request, after the run has landed. It belongs in
`test.command`. In this repository `scripts/check-doc-accuracy.sh` includes
the docs site's content step when a usable `node` is on `PATH`, so a
`test.command` that runs it needs no separate one.

## The Run Report

Every stop of a run (landed, parked, paused at a milestone, terminated or
aborted) writes one report to `.cct/auto-build/<feature-id>/run-report.md`,
and the terminal line and the notification name it. It gives the outcome and
whether `--resume` can continue the run; each phase's review, cost and elapsed
time; the total cost against the cap; the verification results; each
escalation and who resolved it; and what is left for a person to do. It is
rendered from the ledger alone, with no LLM call.

A landed run also carries the report in `automation-summary.md`, which the PR
links, between two `run-report` marker comments. So does a termination that
`--resume` refuses, when the driver owns the branch. A park, a pause and a
resumable termination leave that file alone: `--resume` needs a clean worktree
and an unmoved branch head.

The committed copy gives the reason for a stop but not the recorded error
text, which can hold provider output and local paths; that stays in the ledger
copy. A phase's cost is the difference between the run's totals when it
started and when it finished, so the phases and the "outside phases" line add
up to what the cap counted. A ledger from before the report has no such
record, and the report says "not recorded". A report that cannot be written is
journaled as `artifact_error` and changes nothing else.

## Guidance Inbox

Once a run starts, you can steer it without stopping it by leaving a note:

```bash
cct run note <feature-id> "use the existing RetryPolicy, don't add another"
```

The note is written to the run's inbox, `.cct/auto-build/<feature-id>/inbox/`
(the ledger root follows `CCT_AUTOBUILD_DIR`), and the command prints its path
and when the note will be read, as far as the ledger says. It starts no
session. You can also put a file there by hand: any name ending in `.md` that
does not start with a dot is a note, and every other entry is left alone.
Write the file elsewhere and move it in, so a half-saved note is not taken.
The command refuses, and writes nothing, for a feature with no `specs/<id>/`
or `specs/pitches/<id>/`, for empty text, and when git does not ignore the
inbox (a note there could be staged by a build commit). It warns, and still
writes, when the run records that it does not read the inbox.

**When a note is read.** Only immediately before a phase's build prompt is
composed: when a phase starts, and when `--resume` restarts a phase's build
session. Nothing else reads the inbox: not a turn-limit continuation, a fix
session, a review round, a resume that continues a phase past its build
commit, or one that continues a phase from work committed by hand (no build
prompt is composed for it). A note left during a phase, or while the run is stopped, waits for
the next such point; a note left after the last phase's build session started
is never read. Notes left before the run starts reach phase 1.

**What the driver does with it.** In name order, each entry gets the run's
next number. The driver copies an accepted note to `guidance/<k>.md` in the
ledger, records its SHA-256 in `state.json` (`guidance.notes`), journals
`guidance_received`, and only then removes the inbox file, and only if it
still equals the copy. A copy of a note the same phase already has, left by a
stop between the two, is removed and journaled as `guidance_duplicate`; the
same note left again for a later phase is a new note. The driver refuses, and
moves to `guidance/rejected/<k>`, an entry that is not a regular file (a
symlink or a directory is never opened), is larger than
`guidance.max_note_bytes`, is empty, holds a NUL byte or is not UTF-8, or
would exceed `guidance.max_notes_per_phase` (`guidance_rejected`). Intake
never stops a run: a failure is journaled as `artifact_error` and the entry
stays.

The phase's notes are given, as a quoted section after the phase's tasks, to
its build session, every test-fix and review-fix session of that phase, and
its reviewers. A phase sees only the notes it received. The section says the
notes were found in the run's inbox and are advice; that the driver cannot
verify who wrote them; that they cannot change the spec, the verification, the
phase's tasks or scope, or the caps; and that a note is never a cut. A session
asked by a note for such a change is told to build the phase as specified and
to add to its final message a line starting
`AUTO-BUILD-GUIDANCE-DECLINED: note <k>:` with the reason, which the driver
journals as `guidance_declined` (the session's own statement, not checked). A
reviewer is told to judge the diff as it would without notes: a note never
excuses a missing requirement, an unbuilt task, a removed or weakened test, or
a changed check. Every line of a note is quoted, whatever character ends it. A
ledger copy whose hash no longer matches is left out and journaled as
`guidance_mismatch`. A phase with no notes gets exactly the prompts it got
before this feature.

**Who wrote a note.** The driver cannot tell. A build session can write to the
inbox, and so can the tests and reviewers the driver runs. So the driver lists
the inbox when it starts and when it exits, and marks a note that arrived in
between, in the section, in the ledger (`during_run`) and in the run report:
"arrived while the run was going, so a session may have written it". Your own
note, left while a phase builds, gets the same mark and is still taken in. A
note left before the run starts, or while it is stopped, does not get it; after
a driver was killed, every note does. The mark does not cover a session that
edits the ledger itself: it can change a ledger copy and its recorded hash
together, or a note's record in `state.json`. Nor does it cover a process a
session left behind that writes to the inbox after the driver has stopped.

**Who reads the inbox.** `advisory`, `pr` and `merge` runs read it unless
`automation.json` sets `guidance.enabled: false`. An `unattended` run reads
it only with `guidance.enabled: true`. Otherwise the driver reads, moves and
hashes nothing, and journals `guidance_ignored` with the count. The keys are
read from the frozen config snapshot, so an edit during a run changes nothing.

**What is enforced, and what is not.** The driver is a shell script and cannot
tell what a note asks for. It enforces when the inbox is read and who reads
it, the shape of a note, that a note changes no input of any gate, that every
gate still runs, that every line of a note is quoted, that a copy which no
longer matches its recorded hash is withheld, that a note which arrived while
the run was going is marked, and that every note and refusal is recorded when
it is taken in. It does not enforce who wrote a note, whether a session
follows a note, or whether a session sees that a note asks for a contract
change: declining is an instruction to a model, not a check. What holds the
contract is that the gates read the frozen inputs and never a note. A
`<!-- cut: ... -->` line in a note is not an owner-stated cut, an
`AUTO-BUILD-INCOMPLETE:` line in a note stops nothing, and a session that
skips a task because a note said so is stopped (or, under `advisory`, noted)
by the task check like any incomplete phase. There is no keyword filter.

**Afterwards.** The run report's Guidance section lists each accepted note
(number, phase, SHA-256, size, and whether it arrived while the run was
going), each refused entry with its reason, each declined line, each withheld copy, whether the inbox was not read and why,
and how many notes are still in the inbox unread. The ledger copy also names
each note's file and gives the declined text; the committed copy gives no
note text, no declined text and no inbox file name. Notes stay on the machine
that ran the build: nothing under `.cct/` is committed.

## The Review View

Harness Studio has a page for one run, `/runs/<key>`, opened from the
"Review →" link on each card of the Runs tab (`./scripts/session-analytics
serve`, then `http://127.0.0.1:3000/runs/<key>`). It is the first step of
issue #532; the second is a VS Code extension that opens it from the editor
(see "The VS Code review companion" below). The page answers three questions from what the driver recorded: where the run
stands, what changed since a person last looked, and what it is waiting for.
Its sections, in order:

1. **Where the run is**: feature, run, branch, status, current phase, the
   last state write, and both staleness rules below.
2. **What needs a decision**, or one line saying nothing does (see "What
   it waits for").
3. **Since the last human checkpoint**: each phase that finished or stopped
   after it, with its two commit ids, its changed files and the reviewer's
   findings.
4. **Gates**, by phase and for the run, each with one of seven states.
5. **Evidence**: the run's files; a click shows a file's text and its path.

It reads the ledger, `specs/<feature-id>/` and git on every request
(`GET /api/runs/<key>/review`) and stores nothing. It polls while the run
has not concluded, as the Runs list does.

**It enforces nothing.** The page says once that it shows what the driver
recorded: the gates, caps and decisions are the driver's. It only reads. It
has no approve, retry, resume or verdict control, and its two routes accept
`GET` only. Decisions are made as before, with `/review-decide`, the
milestone sign-off line and `--resume`, which the page shows as text to
copy. A run under the `advisory` profile also says that a task gap or a
review finding was noted and did not stop the run.

**Gates and their states.** A gate is `phase-<n>/tests`, `phase-<n>/tasks`,
`phase-<n>/review`, `run/verifier/<FR>` or `run/landing-tests`. Each shows
its state, the ledger's own word for it (`test_rc=0`, `skipped`, `PASS`,
`green=false`), when that was recorded, and the files it stands on.

| Gate | passed | failed | inconclusive | missing |
|---|---|---|---|---|
| tests | `test_rc` is 0 | `test_rc` is not 0 | — | no `test_rc` |
| tasks | `task_check` is `passed` | `noted` | `skipped` | no `task_check` |
| review | the summary's verdict is `PASS` | any other verdict | the summary is unreadable or has no verdict | no summary |
| verifier (per FR) | `green` is true | `green` is false | — | mapped at admission, no result |
| landing tests | the newest `landing_tests` event has `rc=0` | another rc | the event has no readable rc | no such event |

- **parked**: an open escalation of the same phase whose reason is the
  gate's own stop reason (`test_failure` for tests, `incomplete_phase` for
  tasks, `review_breaker` for review; a `test_failure` whose history has
  `landing_rc` belongs to the landing tests). Any other open escalation is
  the run's stop and appears under "What needs a decision", not on a gate.
- **bypassed**: a person accepted the phase without the check passing. The
  review gate is bypassed when the state has `bypass_approved` for the
  phase or its review summary has `bypass: true`; the tasks gate when
  `task_check` is `owner_resolved` (the owner resumed after
  `incomplete_phase`). The gate names the escalation, who resolved it, when,
  and the resolution text, and links the escalation and the kept decision
  file. A bypass is never shown as passed. For the same reason the run
  record's `review_verdict` for such a phase is the word `bypassed`, so the
  Runs list, `session-analytics runs show` and the HTML snapshot do not
  print a reviewer verdict for it either.
- **stale**: the second staleness rule below.
- **missing**: nothing is recorded; the gate says what is absent. No state
  is guessed.

**Two staleness rules**, both from recorded facts:

1. *Status.* A run that has not concluded and whose last state write is
   older than `auto_build.active_window_seconds` (default 900) is not
   called running: the page says how long ago the driver last wrote.
2. *Evidence against the branch.* For a run that has concluded or is paused
   at a milestone, the reference is the newest `last_reviewed_ref` of a done
   phase. Commits on the run's branch after it whose subject lacks
   `[auto-build]` (the tag of every driver commit) came after the last
   recorded review. When there is one or more, every passed, failed,
   bypassed or inconclusive gate becomes `stale`, keeps its recorded word
   ("stale · was bypassed"), and the page lists those commits. A recovery
   commit made during a park is listed too, even when a recovery review or
   the review before landing covered it, because the view reads
   `last_reviewed_ref` only, not the ledger's `reviewed_head`.
   Only a later done phase clears it: once that phase's `last_reviewed_ref`
   has the commit in its history, the commit is no longer after the
   reference. Until then the gates stay `stale`. When the check cannot be made (no git work tree, no done phase, the
   branch or commit not in this checkout) the page gives the reason and
   does not call the run fresh.

**Human checkpoints** are the run's start (it was started under an approved
plan) and every `resumed` event in `events.jsonl` (a person ran `--resume`
after a decision, a sign-off or a fix); the ledger has no other record of a
person looking. A phase is "since the checkpoint" when it is not done or
finished after the last checkpoint; a done phase with no recorded finish
(an older ledger) is listed as "not recorded". Its changed files are
`git diff --name-status` between the phase's base and its last commit, with
files under `specs/<feature-id>/` marked. The diff itself stays in git.
The findings are the newest round's, labelled as written by the reviewer
model; a finding with no disposition is shown as open. Nothing on the page
is generated: there is no LLM call.

**What it waits for.** When the run is parked, paused at a milestone or
terminated, the page gives the reason, detail, phase and time, and for each
open escalation its recorded `human_actions` word for word and whether
`--resume` can continue it. An open `review_breaker` lists the three
`/review-decide` choices: approve (the phase is accepted on a bypass that
every report names), reject (the run is aborted, branch and ledger kept) and
retry (the review loop runs again). A milestone pause gives the sign-off
line `approved-by: <name> <date>`, the file it goes in
(`specs/<feature-id>/automation-summary.md`) and the resume command. A
termination gives its reason and links the run report, which says whether
it can be resumed.

**Evidence** is a closed list, `config_data/run-evidence.json` in Session
Analytics: the spec directory's `spec.md`, `plan.md`, `tasks.md`,
`automation.json`, `automation-summary.md` and `collaboration/*.md`; the
ledger's `state.json`, `events.jsonl`, `run-report.md`, `triage-report.md`,
`termination*.json`, `verification-results.json`, `landing-test.log`,
`reviewer-probe.json`, `escalations/*.json` and `conformance/*.log`; and per
phase `test*.log`, `review-context.md`, `advisory-findings-*.json`,
`review/loop-summary.json` and `review/findings-round-*.json`. Build and fix
session results, prompts and the config snapshot are not listed. A file is
served by its id from that list and never by a path, cut at
`auto_build.evidence_max_bytes` (default 262144). It is opened one path
component at a time below the ledger or the spec directory, and a listed
name is not served, and is shown as missing, when any part of its path
below that directory is a symlink (also one that points inside the
ledger), when it is not a regular file, or when the file has more than one
hard link. Its text is shown as it is on disk, except that the
project directory's absolute prefix is dropped; it is not redacted, since
it is served over the loopback API to the person whose machine holds it.
An item whose file is absent links nothing and says the file is missing.
The review view is not part of `session-analytics export --format html`.

The files the page is built from (the state, the events, an escalation, a
phase's review summary and findings, the frozen contract, the verification
results, the termination record) are opened under the same rules. A
refused file reads as an absent one: a gate is missing or inconclusive, an
escalation is open and unreadable, and no refused file makes a gate
passed. A phase key in `state.json` reaches a path only when it is ASCII
digits; a phase with any other key is left out of the page. The run's
card from the Runs list, which the record carries, reads its own files as
the Runs list does, except that such a key reads no file there either and
a parked run's escalation is opened under the same rules. Git runs with
`-c log.showSignature=false`, so a repository that sets
`log.showSignature` does not start its `gpg.program`.

**Notices.** The record's `notices` are shown in a banner each above the
first section, and nothing is shown when there are none. A notice says
that `state.json` has no `schema_version` or one the view does not know
(it knows 1), so a gate shown as missing may be the view not understanding
the file; how many phase keys were not read; or that the run is archived
(its ledger is under `.cct/auto-build-archive/`). The page of an archived
run still lists the commands recorded for it, and the notice says that
they act on the project's current run, not on that one.

**What the closed list does not do.** A session that can write in the
ledger can put any text in a file with a listed name. The list says which
names are read; it does not say who wrote them. So build and fix session
results are not listed, but a session could copy their text into a listed
file. A hard link whose other name was removed has one link and is served
like any other ledger file: it is not detected. A listed file someone
hard-linked on purpose is no longer served.

**The VS Code review companion.** `packages/vscode-review-companion/` is a
VS Code extension with six commands: open this page for the workspace's
run in an editor tab, open the run's `spec.md`, open one of its evidence
files, open one of the files a phase changed (as it is now, when the record
lists them), show what the run waits for as read-only text, and type one of two
existing commands (`/review-decide approve|reject|retry`, or
`scripts/auto-build-loop.sh <feature-id> --resume`) into its own terminal
without a line end, so a person runs it or not. It finds the run in the
workspace's `.cct/auto-build/` and `.cct/auto-build-archive/` (each
`state.json`), and takes everything else from
`GET /api/runs/<key>/review`, the same record the page shows; it computes
no state of its own. For an archived run it offers no command and says so:
the commands act on the project's current run. The page it opens marks such
a run with a notice and still lists the commands recorded for it. Like the page it enforces nothing and decides
nothing: it writes no file, runs no command, presses no Enter, and talks
only to a loopback API and Studio (`cctReview.apiUrl` and
`cctReview.studioUrl`, `http://127.0.0.1:8765` and `http://127.0.0.1:3000`
by default). The API must read this workspace's ledgers: for a project
other than the CCT checkout, start it with `CCT_SA_AUTO_BUILD_ROOT` set to
that project's `.cct` directory. It is installed from a checkout, not a
marketplace: in that directory `npm ci`, `npm run package`, then
`code --install-extension cct-review-companion.vsix`. It was run on VS Code
1.151.1 on macOS only, by its in-editor test (`npm run test:editor`), which
starts a separate VS Code with a throwaway profile; CI runs the package's
type check, unit tests and packaging, and not the in-editor test. The
package's `README.md` (`packages/vscode-review-companion/README.md`) has
the commands, the settings, the messages and what the test touches.

**Identifiers for the editor extension.** These are stable and are what
the extension of issue #532 uses:

| What | Identifier |
|---|---|
| Feature | its `feature_id` |
| Run | its attempt id, the `key` of `GET /api/runs` |
| Phase | its number |
| Gate | `phase-<n>/tests`, `phase-<n>/tasks`, `phase-<n>/review`, `run/verifier/<FR>`, `run/landing-tests` |
| Checkpoint | `start`, `resume-<k>` (the k-th `resumed` event) |
| Evidence file | `<area>--<path with / written as -->`, for example `ledger--phase-3--test-2.log` or `spec--tasks.md`; its project-relative path is in the record |
| Page | `/runs/<key>` in the Studio |
| HTML ids on the page | `phase-<n>`, `gates-run`, `gate-<gate id>` with each `/` of the gate id written as a single `-`, unlike evidence ids, which use `--` (`phase-2/review` gives `gate-phase-2-review`), `checkpoint-<id>`, `decision`, `evidence` |

The record (`GET /api/runs/<key>/review`) and one file's text
(`GET /api/runs/<key>/evidence/<evidence-id>`) are described in
`scripts/session_analytics/README.md`, "The review view of one run". A
committed sample run, `sample-greeting` under
`scripts/session_analytics/tests/fixtures/review_view/`, shows a reviewed
phase, a bypassed one and a parked one; the tests render the page from it.

## Landing Test Gate

After the last phase, and before the driver pushes or opens a PR, it runs the
project's `test.command` once more on the final head (#403). A non-zero exit
parks the run as `test_failure` with the head recorded as `parked_head`, so a
recovery commit made during the park is reviewed before `--resume` lands it.
A run with no `test.command` skips the gate. The log is
`.cct/auto-build/<feature-id>/landing-test.log`.

## Opening the PR (`pr` and `merge` profiles)

At finalize the driver composes the PR body, audits it, and opens or adopts
the PR:

- **Close targets** are `pr.closes` in `automation.json`, else the `issue:` in
  the plan's frontmatter; neither parks `pr_config`. The body carries one
  `Closes #N` line per target, because GitHub links closing keywords from the
  body and commit messages, never from the title; the title gets a
  `(Closes #N)` marker for the first target. `pr.closes: "none"` is for a
  PR whose origin issue must stay open: the title and body carry no
  closing keyword, the audit runs with `--closes none`, and the check
  below expects no linked issue.
- **Audit.** `scripts/pre-pr-check.sh` checks the commits, body and title
  before the PR is created or edited; a failure parks `pr_precheck`.
- **One open PR.** The driver adopts an existing PR only while it is open:
  the ledger's PR if it is still open, else an open PR for the branch. A
  ledger PR closed by hand is journaled `pr_stale` and a new PR opened; a
  merged one parks `pr_error` (#427).
- **What GitHub linked.** After creating or editing the PR it reads
  `gh pr view <n> --json closingIssuesReferences` up to three times,
  `CCT_PR_CLOSES_RETRY_SEC` apart (default 2), and parks `pr_error` unless the
  linked issues equal the close targets (#471). A PR into a base other than
  the repository's default branch only warns (`pr_closes_not_linked`):
  GitHub links closing keywords on the default branch alone.
- **Bypassed phases** are listed as bypassed in the body, each with its
  `collaboration/build-review-phase-<n>.md` record (or, for a phase an
  earlier run already reviewed, this run's `build-review-phase-<n>-rerun-<k>.md`),
  never counted as reviewed to PASS (#404). A phase counts as bypassed only
  when a person accepted its own review. What a person accepted in a later
  review filed under the phase (the one before landing, or a resume's recovery
  review) has a list of its own in the body: "Not reviewed to PASS, but
  accepted by a person". Session Analytics still shows such a phase as
  bypassed.

The driver never merges; under `merge` it arms GitHub's auto-merge, which
still waits for the review gate (see the `auto-build-loop` skill).

## Hill Chart (Shape-Up pitches)

A pitch keeps its SDD artifacts under `specs/pitches/<pitch-id>/`; the
driver resolves a bare id there when `specs/<id>/` does not exist, the
same rule `validate-spec.sh` and `check-origin-alignment.sh` use. When
that directory holds a `hill.json` (written by `/cycle-start`), the
driver moves the chart as phases land, so a driver-built cycle reaches
`/cooldown` with a true chart instead of every scope still `uphill`
(#405).

**The mapping is a planning fact, stated in the pitch.** Every phase
names its scope(s) with `(S<n>)` tokens in its `## US<n>:` heading in
`tasks.md` (or in the `phases.phases` override):

```markdown
## US1: Templates and validator (S1)
## US2: Agents (S2)
## US3: Commands (S2)
```

Preflight prints the mapping, `hill: phase 1 -> S1`, and refuses the
run before anything is built when a phase names no scope or names one
the chart does not have; a dry run predicts the same refusal. The
driver never infers a mapping. A scope that no phase names is allowed
and is left untouched. The mapping is frozen in the run's ledger
(`hill-map.tsv`); a `--resume` whose headings now map a phase to a
different scope is refused until the headings are restored or a new
run is started.

**Transitions.** When a phase's build session starts, each scope it
names moves `uphill → downhill` (the change rides the phase's build
commit). When a phase lands — after the review rounds, the phase gate
and the coverage gate, where the ledger marks it done — each scope it
names moves to `done`, unless a later phase also names it, in which
case it waits for that phase. The `done` change is committed on its own
as `docs(<pitch-id>): phase <n> hill chart [auto-build]`; a git failure
on that commit is retried once (`CCT_HILL_COMMIT_RETRY_SEC`, default 2)
and then journaled as `artifact_skipped` without parking, since the
next build commit or the final summary commit stages the file anyway.
The driver never moves a scope backwards and never re-stamps one that
is already at or past the target, so a scope you set with `/hill`
keeps its note. A scope the owner cut (`/hill <scope> cut`) is never
moved at all (journaled as `hill_scope_kept`), and a phase the task
check stopped or flagged never marks its scopes `done` (see "A Phase
That Skips Its Tasks"). A chart the driver cannot write at all parks the run
as `hill_chart_error`; a run never finishes over a stale chart. The
park leaves the phase at its coverage gate: repair `hill.json`, commit,
and `--resume`; the repair is reviewed like any coverage recovery and
the remaining scopes land once. An unattended run terminates instead
(exit 6) and needs a fresh run.

**At the end** the automation summary carries `Hill chart: S1=done
S2=done S3=uphill` and the journal a `hill_final` event with the same
text; `/cooldown` reads the chart as usual and still asks about a
partial cycle. The driver's gates are the verification that lets it
mark `done`; the `scope-executor` agent's rule that a human marks
`done` applies to session-driven cycles.

**Two records of a cut.** The `cut` status of a scope in `hill.json` is
the owner's record that a whole scope was cut; the owner sets it with
`/hill <scope> cut`, and `/cooldown`, the cooldown report and the cycle
retro read it as cut by decision, not as unfinished work. The cut line
in `tasks.md` (see "A Phase That Skips Its Tasks") is the owner's
statement that named tasks are not built; the driver's task check and
the phase reviewer read it. The driver and its build sessions write
neither. The driver decides what to build from `tasks.md` (its phase
list is `phases.phases` in `automation.json` when that is set), never
from a scope's status: a listed phase is built even when every scope it
names is `cut`, and those scopes stay `cut`. A cut line that covers all
of a phase's tasks does not skip the phase either: its session still
starts, and the run stops if that session changes nothing. To leave out
a phase that is not built yet, before the run remove its `## US<n>:`
group from `tasks.md` and renumber the groups after it, since phase
`<n>` takes its tasks from the group `## US<n>:`. If `phases.phases` is
set, take the phase out of that list as well.
