# Changelog

All notable changes to this project are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project aims
to follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Releases are cut from git tags (`vX.Y.Z`); `pi install git:…@<tag>` installs the
advisory content and `pi-code` (via `scripts/setup.sh --pi`) installs the
enforced runtime. See `adapters/pi/docs/quickstart.md`.

## [Unreleased]

### Upgrade notes

- **The two old locations are no longer read. Migrate before you upgrade.**
  Run `cct home migrate` for `~/.code-copilot-team`, and `pi-code migrate` in
  each project that still has `.code-copilot-team/config.toml`, then
  `./scripts/setup.sh --sync`. If you upgrade first, nothing is lost: a command
  that needs a file still in an old place stops and names the command that
  moves it. Setup stops before it installs; Session Analytics and `pi-code` do
  not start, so a project you opted out is not ingested and your security
  settings are not replaced by defaults; nothing creates a new file that would
  hide the old one. `cct home` and `cct doctor` list what is left (#594).
- **A `CCT_SA_DB` in `.env` may name the old home.** Setup before 2.1 wrote
  that path. Session Analytics stops on it and prints the new path to use.
- **The wiki runs wiki-studio 0.11.0: run `bash scripts/setup-wiki.sh` after
  you pull.** The lock now pins `wiki-studio==0.11.0` by hash (it was 0.9.0),
  and `./scripts/wiki` refuses any other installed version, naming that
  remedy. `./scripts/setup.sh` also runs it, before the adapters. Without a
  CCT checkout (the Claude Code plugin alone, or copied adapter files),
  nothing installs it for you: install `wiki-studio==0.11.0` yourself, and
  `/promote-lesson` checks `wiki-studio --version` before it lints. The
  `[mcp]` extra is still not installed (#620).

### Added
- **`cct build` runs in its own clone from a fixed harness copy (#671 Part A).**
  `scripts/auto-build-isolated.sh` clones the owner checkout into its own
  directory (independent `.git`, hooks, config, refs and objects; no
  hardlinks or alternates; untracked/ignored files such as `.env` are not
  copied) with the owner ledger linked at `.cct/auto-build`, copies
  `scripts/` and `shared/` into a read-only snapshot taken at launch, and
  runs the driver and every helper from that snapshot. The driver verifies
  the isolation before any ledger, session or admission and refuses to
  start (exit 1) when the snapshot, its hash, the clone's independent Git
  directory, the absence of alternates, or the distinct owner checkout is
  missing; a remote pointing at the owner checkout is refused. The owner
  checkout is never checked out, committed to or pushed from; a landed
  run exports `reviewed.patch` to the owner ledger. Resume requires the
  existing clone. `setup.command` in `automation.json` runs once in the
  clone before the first session and stops the launcher (exit 1, no paid
  session) when it fails; the owner's `.venv` is never linked or copied.
  A `.cct/` ignore rule (or other local exclude rules) kept only in the
  owner's `.git/info/exclude` is carried into the clone. A pre-isolation
  ledger without a clone is refused
  with the exact `--set-aside-legacy-ledger` command, which moves the old
  ledger aside without deleting it. Every isolated stop names the clone
  path and the exact resume command: owner decisions after a stop (caps,
  the independence exception, milestone sign-off, `/review-decide`, tags)
  are applied in the clone. Same-user access to paths outside the clone
  and database/credential isolation remain out of scope for Part A (Part
  B sandboxing; issue #671 stays open).

- **Advisory reviewers run on a gating PASS too (#670).** Configured
  `gating: false` reviewers run on every gating round, including the round
  that returns PASS; their findings are recorded under a separate `advisory`
  block in `loop-summary.json`, in the PASS review artifact's
  `## Advisory findings (non-gating)` section, and in the run report's
  `### Advisory findings`, without changing the gating verdict, findings or
  review state. Each advisory invocation is debited (measured or estimated)
  and counts against the cost cap; an unhealthy provider is skipped at
  preflight, and a failing or timed-out advisory invocation is debited once
  and never stops the run. Multiple gating reviewers (including a second
  gating reviewer for R3 phases) remain unsupported.

- **The pipeline of the SaaS delivery benchmark, on toy tasks and without any
  spending.** `python3 -m benchmarks.adapters.saas_delivery fixture --out DIR`
  runs two arms on two toy tasks with stand-ins for the agents, grades the
  saved trees with checks that were sealed while the attempts ran, and prints
  the paired comparison with every denominator. Attempts that failed, timed
  out, were stopped by their budget, were void or could not be judged each have
  their own row, and an unknown is never counted as a pass. A stage refuses to
  start an attempt beside a readable copy of the checks. No model has been run
  with it (issue 658).
- **The arms of the SaaS delivery benchmark, shown with a stand-in for the
  model.** Each attempt of `plain`, `plain-recheck` and `cct` runs in a virtual
  machine of its own, records every file it loaded before its first session, and
  brings back its trees, transcripts, usage and, for `cct`, the auto-build
  driver's ledger. `python3 -m benchmarks.adapters.saas_delivery dry --out DIR`
  runs all three without a model or a key. `freeze`, `start`, `resume`, `end` and
  `grade` run a stage; a paid one is refused unless its manifest is committed and
  pushed, and `report --pilot` counts a pilot's attempts only when the two
  manifests allow it. The report now also counts the fix sessions that answered a
  review, which the driver's `fix_sessions` leaves out (issue 658).
- **A trial of the SaaS benchmark's arms, and a second isolation probe.**
  `trial --out DIR --budget-usd 15` runs the three arms once each on a toy task
  with the real Claude Code and reviewer, before a paid attempt can be lost to a
  wrong option, and answers from the records whether they work together. It has
  not been run. The probe is now repeated when an attempt is over, and a machine
  that the agent left open makes the attempt contaminated (issue 658).
- **Validation of the SaaS benchmark's tasks before any run.**
  `python3 -m benchmarks.adapters.saas_delivery validate --out DIR` grades each
  task's reference solution, its starting state and its wrong solutions, and
  records which check caught what. Real tasks start from a pinned commit of
  `fastapi/full-stack-fastapi-template`, whose tools, images and package caches
  are now in the prepared machine (issue 658).
- **The probe of the one-candidate harness refinement pilot.**
  `scripts/harness-probe.sh check` says whether a candidate commit edits
  only allowed skill files (an existing `shared/skills/<name>/SKILL.md`, not
  a guardrail skill, not rewritten whole) and names every path it refuses.
  `run` exports the base and the candidate with `git archive` into a
  temporary directory, builds a plugin copy from each with its own
  `scripts/generate.sh`, checks that the copies differ only in the edited
  skills, runs `claude plugin eval` on both under one launch budget passed
  on the command line (runs in flight can pass it), and writes a record and
  a report with a verdict (`improved`, `regression`, `no_change` or
  `inconclusive`) under `.cct/harness-refinement/<run-id>/`. Any run of a
  case that ended with an error makes the verdict `inconclusive`. `decide`
  records a person's decision; `accepted` needs a complete `improved` run,
  and an accepted edit lands only as a pull request. No real evaluation has
  been run with it: its tests use a stand-in for `claude`, and the first
  paid run is left to the owner, with its command and estimated cost in the
  new guide, `docs/harness-refinement.md` (#550).
- **The evaluation cases for the refinement pilot's first behaviour.**
  `specs/harness-pilot-target-cases/eval/` holds six cases for
  `scripts/harness-probe.sh run`. Two targets ask whether the agent reads
  the wiki index and the linked workflow page before raw sources; a fallback
  case, where the wiki is silent, and the three existing `copyright-headers`
  cases guard against regressions. All graders are free ones. No real
  evaluation has been run with these cases: whether they load in the tool,
  and whether master shows the weakness, stays open until the owner's first
  paid run. `docs/harness-refinement.md` lists what is unproven and gives
  the proposed command and its estimated cost (#550).
- **A wiki page from an accepted skill edit.**
  `knowledge/wiki/workflows/auto-build-session-builds-every-task.md` records
  the change PR #614 made to the `auto-build-loop` skill: a build session
  builds every task of its group, and only the owner cuts. It is the first
  page landed with `./scripts/wiki propose --harness-edit` and
  `./scripts/wiki promote`, so it comes with the promote's audit archive
  under `knowledge/wiki/.audit/proposals/`. It was a trial of wiki-studio's
  accepted-edit record (gosha70/wiki-studio issue 203).
- **How often an auto-build phase that reported done was contradicted.** The
  Studio's Runs tab, `session-analytics runs` and `GET /api/runs` now count,
  per run and for all runs, the phases whose build session handed over its
  work as done and that the ledger contradicts: the first test run failed,
  or a file the phase's task rows name was left unchanged. The rate is always
  printed with its two counts, beside the human verdict on the run's PR. The
  first review round's FAIL is counted beside the rate and not in it, because
  a review finding is not proof that work was unfinished. A session that
  wrote the `AUTO-BUILD-INCOMPLETE:` line did not report done and is counted
  apart. A check that a ledger did not record is unknown, never clean, and
  keeps the phase out of the rate. Read the figure as a floor: a phase can
  pass both checks and still be unfinished. It is derived from the ledgers on each
  request, with no model call and nothing stored. This is the first of the
  two parts of issue #649; the second is an estimate for interactive
  sessions. See `docs/session-analytics-cookbook.md`, section 8.6.
- **An estimate of how often an agent's "done" is contradicted in an
  interactive session.** The judge and a person can now label two more things
  on a user turn: that it follows the agent saying the work is finished
  (`follows_completion_claim`), and that it says otherwise
  (`completion_claim_contradicted`). `labels sample` and `labels import` carry
  the two columns, and `labels agreement`, `GET /api/judge/agreement` and the
  Studio's Judge quality card show their agreement like that of the other
  labels, with one line: the estimated rate with its counts and both kappas,
  or `no estimate` and what is missing. Below 20 decided claims, or 20 pairs
  for either label, no rate is given. A schema-15 store gains two tables in
  place (schema 16) and loses nothing. The judge's prompt asks for two more
  keys, so use a named run for a comparison across this change. This is the
  second of the two parts of issue #649. No figure comes with it: the number
  is the owner's to produce, with a judge run and their own labels, by the
  procedure in the [cookbook](docs/session-analytics-cookbook.md), §7.1, which
  also says what the estimate leaves out.
- **`/cooldown`, the cooldown report and the cycle retro read a `cut` scope
  as cut by decision (issue #630).** `/cooldown` sets the cut scopes aside
  before it suggests an outcome, names only `uphill` and `downhill` scopes as
  unfinished, and its bet log line names each cut scope as cut by decision.
  The `cooldown-report` agent now reads `hill.json` of the closed cycle's
  pitches and lists every cut scope, with its note, under a new
  `## Scopes cut by decision` section, never as carryover. The `cycle-retro`
  agent shows a cut scope with its note, lists it under the circuit breaker
  section as cut by decision, and does not call a pitch `partial` for its
  cuts alone. `docs/auto-build.md` explains how the `cut` status differs from
  the cut line of `tasks.md`. The status itself came with #609; a new
  `tests/test-hill-cut-readers.sh` pins every reader to it.
- **Capped, scheduled refresh of calibration and benchmark evidence.**
  `cct refresh` runs the jobs in `~/.cct/refresh.json` whose cadence has
  elapsed: a routing-evaluation preset publishes a new evidence set (with
  harness/provenance in its manifest) and re-runs the held-out calibration
  evaluation so stale banners clear, and a benchmark subset runs into the
  runs folder and is correlated into the store. Every job requires
  `caps.cost_usd` and `caps.wall_clock_sec`; a run that hits a cap records
  a marked partial (a hidden `.partial-*` entry, or a `partial.json` marker
  written at run start and kept on failure that `correlate` skips; a failed
  run is marked too and never ingested) and never a verdict; an interrupted
  attempt becomes a failed state record with backoff; child processes and
  their backends are killed at the absolute wall deadline or on
  Ctrl-C/SIGTERM; replay attempts are not priced, so a real attempt after
  a replayed failure keeps its measured cost; backend stderr never reaches
  the cost transcript and a failed backend's scrubbed stderr goes to a
  named side file; delegate and reconcile legs run the same live harness.
  `cct refresh --dry-run` prints
  the plan and history-based estimates. Off by default, no daemon, and
  read-only toward live routing (#574).
- **The visual review checks that a change matches its screen.** A new
  rubric item, Local consistency, compares the new and changed regions of a
  screen that existed at the phase base with the components already beside
  them: surface treatment, type roles, spacing rhythm, iconography, chart
  palette. Name the changed routes in `CHANGED_ROUTES` and the base app's
  address in `BASE_URL`; the harness saves a before render of each into
  `tmp/ui-review/before/`. `[Blocker]` and `[High]` findings fail, unless
  the difference follows a change recorded in `DESIGN.md`;
  `PHASE_SCOPE=redesign` skips the item. The auto-build driver's visual
  gate does not run it (#573).
- **The visual review can measure a rebuild against the screen it
  replaces.** Parity mode, off unless `REFERENCE_DIR` is set, reads a
  reference PNG per route and breakpoint (`<REFERENCE_DIR>/<name>@<width>.png`,
  for example `design/reference/reports@1440.png`). The harness writes a
  pixel score and a diff image into `tmp/ui-review/parity/`, as a signal
  only; the critic scores structural parity (layout, hierarchy, content
  present) and a route below `PARITY_THRESHOLD` (default 80) fails. Where a
  reference conflicts with a `DESIGN.md` token, the token wins and the
  conflict is listed. A confidential reference can live in a git-ignored
  directory. No new package; the auto-build driver's visual gate does not
  run it (#572).
- **Share a Studio view as one HTML file.** `session-analytics export
  --format html --view sessions|runs|routing|benchmark` writes a page that
  opens with no network and no API, with a banner saying when it was taken
  and that it does not refresh. Only a fixed list of fields can be in it:
  session text only with `--with-text`, and error messages, tool inputs and
  outputs, developer ids and the store's address never, and every home
  folder in a path is written as `~`. Projects opted out
  since ingest are left out, of the totals too (#571).
- **Every auto-build run ends with one report.** A run that lands, parks,
  pauses, terminates or is aborted writes `run-report.md` in its ledger: the
  outcome and whether `--resume` can continue it, each phase's review, cost
  and time, the total against the cap, verification, escalations with who
  resolved them, and what is left for a person to do. A landed run, and a
  termination that cannot be resumed, also carry it in
  `automation-summary.md`, without the recorded error text. The ledger now
  records cost and time per phase, how an escalation was resolved, and
  whether a termination can be resumed (#570).
- **Steer a running auto-build with a note.** `cct run note <feature-id>
  "…"` leaves a note in the run's inbox (`.cct/auto-build/<id>/inbox/`). The
  driver reads it only when the next phase's build session is about to start,
  keeps a copy and its SHA-256 in the ledger, and gives it to that phase's
  build, fix and review sessions as advice. The driver cannot verify who wrote
  a note, since a session can write to the inbox too: one that arrived while
  the run was going is taken in and marked so. A note cannot change the spec, the
  tasks, the checks or the caps: no gate reads it, a cut line in a note is not
  a cut, and a session asked for such a change is told to decline and say so.
  The driver refuses what is not a note (a symlink, an empty, oversized or
  non-UTF-8 file, one past the per-phase bound). `unattended` runs read the
  inbox only with `guidance.enabled: true` in `automation.json`, which also
  sets the two bounds. The run report lists every note, refusal and unread
  note; the committed copy carries no note text (#575).
- **`agentic-records` is published to PyPI.** Publishing an
  `agentic-records-vX.Y.Z` GitHub release starts
  `.github/workflows/publish-agentic-records.yml`, which uploads that
  release's wheel to <https://pypi.org/project/agentic-records/> unchanged,
  by PyPI trusted publishing, so PyPI and the GitHub release carry the same
  file with the same SHA-256; it can also be run by hand for a release
  already published. The package's `pyproject.toml` gains its README as the
  long description, project links, keywords and classifiers, which reach
  PyPI from the next version; 0.1.0 is uploaded as it was released.
  `docs/releasing.md` gives the one-time setup: a trusted publisher on PyPI,
  and a `pypi` environment on GitHub that only the owner can approve and
  only `master` or an `agentic-records-v*` tag can use.
- **The release map is generated.** `scripts/generate-release-map.sh X.Y.Z`
  writes `docs/visual/cct-X.Y.Z-release-map.html` from one template, the
  release's `## [X.Y.Z]` CHANGELOG section (its summary, counts, highlights
  and upgrade notes), the feature catalog (the tool matrix) and a short notes
  file, `scripts/release-map/notes/X.Y.Z.md`, for the narrative. The page is
  one file that opens offline, with no web fonts. `--check` fails on a page
  that is behind its sources, on every pull request and in
  `scripts/check-doc-accuracy.sh`; `frozen: true` in the notes marks a
  finished page after the tag. The 2.1.0 and 2.2.0 maps stay as they were
  built. A fenced block that is not closed, and a second `### Highlights`
  or upgrade notes group, stop the command with the file and the line
  instead of writing a page that lost them. `docs/releasing.md` gives the
  notes format and when to run it (#576).
- **A review page for one auto-build run.** Each card of the Studio's Runs
  tab links to `/runs/<key>`, which shows where the run stands (both
  staleness rules: a quiet driver is not called running, and commits made
  after the last recorded review mark the gates `stale` and are listed),
  what it waits for (the recorded human actions, the `/review-decide`
  choices and what each does, the sign-off line, the resume command, as
  text to copy), what changed since the last human checkpoint (the start or
  a `--resume`: changed files by name from git and the reviewer's findings,
  labelled as the reviewer model's), and every gate of every phase and of
  the run in one of seven states: passed, failed, parked, bypassed,
  inconclusive, missing or stale. Every item links to the file it stands
  on, from a closed list. The page reads the ledger, the spec directory and
  git on each request, stores nothing, enforces nothing and has no control
  that makes a decision. Two read-only routes back it,
  `GET /api/runs/{key}/review` and `GET /api/runs/{key}/evidence/{id}`, and
  one setting, `auto_build.evidence_max_bytes`, caps the text one evidence
  request returns. This is the first step of issue #532; the VS Code
  companion extension of its second step is the entry below, and the view
  is not in the HTML snapshot export. Every file the page reads, evidence
  included, is opened one path component at a time below the ledger or the
  spec directory: a symlink anywhere below it, or a file with more than one
  hard link, reads as absent, and a phase key that is not a number reaches
  no path. The record's `notices`, shown as a banner, say when `state.json`
  has a version the view does not know or phase keys it did not read, and
  when the run is archived: the page still lists the commands recorded for
  it, which act on the project's current run. See
  `docs/auto-build.md`, "The Review View".
- **A VS Code companion for the review page.**
  `packages/vscode-review-companion/` is a VS Code extension with six
  commands: open the review page of the workspace's auto-build run in an
  editor tab, open the run's `spec.md`, open one of its evidence files,
  open one of the files it changed (listed by phase, from the record),
  show what the run waits for as read-only text (the recorded reason and
  human actions word for word, the `/review-decide` choices, the sign-off
  line, the resume command), and type `/review-decide approve|reject|retry`
  or `scripts/auto-build-loop.sh <feature-id> --resume`, when the record
  carries it, into its own terminal without a line end. It finds the run
  in the workspace's `.cct/auto-build/` and `.cct/auto-build-archive/` and
  takes everything else from `GET /api/runs/{key}/review`. An archived run
  can be read but is offered no command, since the commands act on the
  project's current run; the page marks it as archived and still lists the
  commands recorded for it. It writes no
  file, runs no command and decides nothing: gates, caps and decisions
  stay the driver's. Its two settings accept only a
  loopback `http` URL, with machine scope, and its only requests are the
  two `GET`s for the record and the page. Names and paths from the ledger
  or the record are used only when they stay inside the workspace. It is
  installed from a checkout with `code --install-extension`, not from a
  marketplace. Unit tests run under Node's own test runner, a source scan
  fails on a file write, a process start or another request, and an
  in-editor test installs the packaged `.vsix` into a separate VS Code
  with a throwaway profile and checks the commands inside it. It was run
  on VS Code 1.151.1 on macOS only; the new CI workflow runs the type
  check, the unit tests and the packaging, and does not run it in an
  editor. This is the second step of issue #532. See
  `docs/auto-build.md`, "The Review View".
- **Both spec gates read a feature's increment files.** A later increment
  sits beside the base files as `s<N>-plan.md`, `s<N>-spec.md` and
  `s<N>-tasks.md`, where `s<N>` is a lower-case `s` and digits only (`s2`,
  `s10`; `s2a-plan.md` is ignored). Once the base passes,
  `validate-spec.sh` gives each increment one line: its plan needs an
  `origin:` key, `spec_mode` `full` or `lightweight`, a `feature_id` and a
  `status` of `draft` or `approved`; its spec needs the three sections
  `## User Scenarios`, `## Requirements` and `## Constraints` and no
  unresolved marker; a `full` increment needs its tasks; a spec or tasks
  file without its plan fails. `check-origin-alignment.sh` exits 5 when an
  `s<N>-plan.md` has no `origin:` with an issue, URL or transcript (an
  increment has no `internal` exemption; for an `origin:` written inline, a
  second line says an increment's origin must be the block form) and exits 4
  when the latest record
  is older than an `s<N>-plan.md` or `s<N>-spec.md`, dated by the same
  commit-order rule as the base files; one record covers the base and every
  increment, so an `internal` base with increments needs one. A directory
  without increment files gives the same output as before. The auto-build
  driver does not build increments: it builds the base `tasks.md` and stops
  at its gates when an increment fails them (#631).

### Fixed

- **`pi-code` refuses to start when a config file cannot be read.** One
  malformed line in `~/.cct/config.toml` or the project's `.cct.toml` made
  the loader drop the whole file and carry on with the built-in defaults, so
  `security.deny_network` and `security.sandbox_required` silently became
  `false` and nothing was printed. An enforced launch now checks the files
  first and exits 78 with the file, the line and the kind of error; a symlink
  whose target is missing, or a file that is not a regular file, counts as
  unreadable. `worktree run` checks the project files in the new worktree
  and, if one cannot be read or the launch stops before pi starts,
  removes the worktree, its branch and the ledger entry. The launch is
  also refused when the check cannot run, so an enforced launch now needs
  `node` 22.6 or later on `PATH`; `pi-code doctor` fails without it, and on a
  config file that cannot be read. `--no-cct` still starts, and
  `--no-project-config` skips the project files. TOML parse errors no longer
  repeat the file's text, which could be a key (#618).
- **A build session that is resumed is counted once against the cost cap.** When
  a session stops at its limit of turns, the auto-build driver resumes it, and
  Claude Code from 2.1.277 then reports the session's whole total, not only the
  resumed part. The driver added that to what it had already counted: 6.00
  resumed to 9.50 became 15.50, and the run could stop at `caps.cost_usd` too
  early. It now debits the difference, in the run's ledger and in the usage
  record of a routed run. An older Claude Code reports only the resumed part,
  which is still debited whole; the version in the session's own messages
  decides (issue 658).
- **A first install no longer names the maintainer as the developer.**
  `adapters/claude-code/setup.sh` wrote the maintainer's name and email address
  into `~/.claude/CLAUDE.md` where that file did not exist. It is never
  overwritten, so if yours was written by an earlier setup, remove its
  `## Identity` section yourself.
- **The auto-build driver never commits its own `.cct/` ledger.** Preflight
  refuses a checkout where `.cct/` is tracked or not ignored, naming the fix,
  and every driver commit leaves `.cct/` out of the index; the review runner
  ignores `.cct/` in its dirty check and a refusal before review is reported
  as `git_anomaly`, not as a missing findings file (issue #666). A
  `cap_exceeded` stop between a passed review and the phase gate now commits
  its pending review record on resume (issue #629, item 2).
- **The peer-review stop hook ignores an auto-build run's review state.**
  When `.cct/review/state.json` carries `run_attempt` and the auto-build
  ledger shows that run parked or active, the hook exits 0 and leaves the
  state untouched instead of blocking an interactive session with unsafe
  `/review-submit` advice (issue #672).
- **An oversized auto-build phase stops before the review instead of being
  silently truncated.** The driver measures the phase diff against
  `review.diff_max_lines` before invoking a reviewer and stops as
  `review_oversized`, naming the line count, limit, source and what to do;
  resume only once the diff fits the limit in force; an unmeasurable diff
  stops before review as `review_unmeasurable` instead of reaching the
  runner as an empty diff (issue #669).
- **Review provenance records the model that actually ran, and reviewer
  independence is checked on it.** Builder models come from session results
  (`modelUsage` or a backend-supplied model; unverified otherwise), and an
  interactive `/review-submit` session reads its builder model from the Claude
  session transcript instead of self-reporting. A reviewer model counts as
  established only when reported by the provider (openai-compatible, ollama,
  or the claude CLI's JSON result with `--output-format json`, added by the
  runner to a bare claude CLI command and set in the shipped profile
  template); a configured profile model or a CLI that
  reports none counts as unverified after the review. Identity is compared
  after normalising case, `[1m]`-style suffixes, provider prefixes and date
  suffixes. Every round records both models in state, findings, summary,
  review record and run report. A same-model or unverified reviewer is refused
  as `review_independence` unless `automation.json` declares
  `review.allow_same_model.reason` — shown in every record, never allowed for
  an R3 phase, and refused when a config phases override or an unmapped task
  group hides the R3 check. `automation.json` is an owner file (an uncommitted
  session edit is discarded like `spec.md`/`plan.md`); existing parked runs
  are backfilled on resume and otherwise stop at the same check (issue #667).
- **A slow link no longer fails the document check.** A link that still times
  out after the retries is a warning, which `scripts/check-doc-accuracy.sh`
  repeats on its last line; a dead link fails as before, and so do more than
  five timeouts at once, because then the links were not checked. A badge that
  was slow to load had stopped an auto-build run.
- **`--delegate` says which untracked files it left out.** A task handed over
  without a new file that was never staged failed for no visible reason. When
  it builds the packet, the supervisor prints how many untracked paths stay
  behind and names up to five. See `docs/llm-routing.md`, "What a packet starts
  from".
- **A task handed over with uncommitted changes in the main worktree works.**
  `--delegate` recorded those changes in a form git could not apply, so the
  packet was almost always refused; where it was not, your own edits were
  judged as the packet's work, and a second run could start without them. The
  recorded diff now applies whatever your git configuration says, binary files
  included, and the packet starts from your state and is measured against it.
  Your edits are no scope violation, use none of the line budget, stay in the
  packet worktree after a revert, and are in no patch, so an accepted patch
  applies in your main worktree. Untracked files and submodule changes do not
  travel. A packet that an earlier version built from a worktree with
  uncommitted changes is almost always refused still, by `--delegate` and
  `--reconcile`, as `packet_artifact_invalid`, because its recorded diff does
  not apply; `--delegate` without `--packet` builds a new one. Where that diff
  does apply and the packet was verified, `--reconcile` refuses it as
  `packet_digest_mismatch`. See `docs/llm-routing.md`, "What a packet starts
  from" (#657 is the scope check this builds on).
- **An ordinary routed run stopped just after a session goes on at the next
  start.** The supervisor wrote the session's result without the version that
  its own recovery asks for, so a run stopped between the result and its
  checkpoint was always refused as `routing_attempt_indeterminate`. The next
  start now applies the recorded decision once and does not launch the stopped
  attempt again. A recorded success ends the run as it would have ended, and a
  recorded policy termination ends it with exit 6. Still refused: a result
  that an earlier version wrote, which has no version.
- **A delegated packet can no longer hide a change from its scope check.**
  The supervisor asked the packet worktree's own git state what had changed,
  and the session being checked can write that state. A file or an edit
  hidden through `info/exclude`, the repository's configuration, an index
  flag, a sparse checkout, a replaced object or a replaced `.git` file was
  accepted, and a planted filter or file-system monitor ran. The supervisor
  now lists, hashes, patches and reverts a packet worktree through a git
  directory of its own.
  - Also refused by name: a repository or any `.git` entry below the top of
    the worktree, unless its directory is ignored; content in a submodule's
    directory; a `.gitignore` or `.gitattributes` the packet writes, even an
    allowlisted one (in a new directory that ignores its own content, as a
    tool's cache does, it is only reported); and a protected test file or
    verifier script in another letter case.
  - Ignored files do not fail a packet. The journal reports them as
    `packet_ignored_files`.
  - A revert or a promotion no longer reaches the main repository through a
    replaced `.git` file or a link in the worktree's place, and `diff
    reverted` is said only when a new listing finds nothing left. When an
    accepted patch cannot be applied to the packet worktree, `--reconcile`
    puts the provisional work back and says so; it used to exit with that work
    reverted.
  - A packet whose session or verifiers changed the repository's git settings
    (configuration, hooks, included files, a submodule's git directory) is
    refused, before the supervisor's next git command there could run a
    planted program. The message names the files; nothing is undone, so
    inspect them first. A change of your own meanwhile (`git push -u`, a new
    branch that tracks a remote one) refuses the packet too and costs one
    rerun. It detects a planted setting and does not prevent one.
  - A packet attempt that was stopped after its result was written, before
    its checkpoint, is now recovered at the next start. It was always refused
    as indeterminate.
  - **Before you delegate:** set filters and `core.autocrlf` in your
    user-level git configuration. A repository that sets them only in its own
    configuration, or uses a sparse checkout, is refused as
    `packet_artifact_invalid` before any session. Packet delegation now needs
    git 2.29, and stops at the start with an older one. See
    `docs/llm-routing.md`, "What the scope check reads", which also lists what
    is not covered.
- **Five known defects of the auto-build driver, its supervisor and the
  harness probe.**
  - With `--routing`, the cooldown supervisor reads a driver stop from the
    driver's record. A stop for a person that quoted "rate limit",
    "unauthorized" or "usage limit reached" was launched again, disabled the
    profile or cooled its quota pool; it now parks at once and changes neither.
    A session that ended on the usage limit and a reviewer's provider error are
    still acted on.
  - The scope check of a delegated packet reads every changed path as it is. An
    allowed file whose name has a non-ASCII letter, a quote or a backslash was
    refused. A file moved out of a place the packet may not touch was accepted,
    and so was a worktree whose changes could not be listed. A moved file now
    counts as a removal and an addition toward the 400-line budget. A
    reconciler that adds a file no longer ends the supervisor without a word.
  - The record of a hand-made fix whose review the owner accepted said
    `verdict: PASS`: it was a copy of an earlier review. It now says
    `status: bypassed`, names the approval and lists the reviewer's findings.
  - `scripts/harness-probe.sh` exports a commit through a file instead of a
    pipe, which could fail a complete export, and a failed export names its
    step and exit status in the record.
  - The review instructions said the reviewer's snapshot is made with `cp -R`;
    it is made with `tar` from a list of files.
- **An auto-build run writes its report with jq 1.6 too** (Debian 12); that jq
  refused two variable names in `scripts/lib/run-report.sh`, and the run had no
  `run-report.md`.
- **The cooldown supervisor can start a run, and leaves a person's stop to the
  person (issue #629).** `scripts/cooldown-supervisor.sh` passed `--resume` on
  every launch, which the driver refuses when the feature has no ledger; it now
  launches the driver without it until there is one. A driver ledger it found
  earlier and no longer finds parks the supervisor instead of starting the
  feature over. And it reads a stop from the driver's escalation record, not
  from words in the output: a stop that quoted a session saying "quota" was
  waited out and the driver launched again. A session that ended on the usage
  limit, and a reviewer whose provider error matches the usage-limit pattern,
  are still waited out and resumed; a milestone pause and every other park stop
  at once and say what decided it, and a landed run whose output mentions a
  rate limit is no longer relaunched. With `--routing`, a failed launch is read
  by the routing rules, from the driver's record when the driver left one. See
  `docs/auto-build.md`, "Under the Cooldown Supervisor". The other open items of
  issue #629 stay open there.
- **`scripts/harness-probe.sh` writes its record with jq 1.6 too** (Debian
  12); that jq rejected a variable name, and a paid run left no record (#550).
- **auto-build: a run lands only what a review saw (issue #629).** A phase run
  again on a fresh ledger over an earlier attempt that no review record
  follows is now reviewed from before that attempt; its files used to land
  without being in any review request. A commit made on the branch after the
  run's last review is reviewed with the next phase, or, after the last phase,
  in a review of its own before the landing test gate; the cost and wall-clock
  caps are checked once more after it. An earlier review of the same range
  that cannot be moved aside stops the run as `git_anomaly` before that review
  starts. When a person accepts that review, or a
  resume's recovery review, the pull request body and the run report no longer
  call the phase it is filed under bypassed, and the body lists what was
  accepted. `--resume` checks that
  the run's branch still has every completed phase's commits, or commits that
  make the same changes, and otherwise refuses, before anything runs, with the
  steps that put the old history back; it used to skip the phase and land
  without its work. And a start without `--resume` over a ledger that exists
  is refused under the attended profiles too; it used to run over the stopped
  run's ledger. New in the ledger: `review_base_ref`, `review_base_why` and
  `reviewed_head`; in the journal: `review_start_moved`, `landing_review` and
  `landing_reviewed`. See `docs/auto-build.md`, "What a run lands was
  reviewed", which also lists what is not covered. The other open items of
  issue #629 stay open there.
- **auto-build: two more stops that needed a person's hands (issue #629).**
  A build session that ends with an `AUTO-BUILD-INCOMPLETE:` line and leaves
  `test.command` failing now stops the phase at once as `incomplete_phase`,
  under every profile, with the session's words, the test log and no test-fix
  session spent; it used to run every test-fix session and stop as
  `test_failure` without mentioning the line. And `--resume` after a
  `test_failure`, `git_anomaly` or `incomplete_phase` stop before the phase
  commit takes work committed by hand as the phase's when it changes every
  file the phase's uncut task rows name, has no merge since the phase start
  and passes the tests (a file only a session's own commit changed does not
  count): no build session runs, and the review covers every commit since the
  phase start (`hand_work_taken`, `hand_commits`, a
  `Commits by hand:` line in the summary). The rerun build session used to
  find nothing to change and stop as `git_anomaly` every time. A partial
  commit says what is missing (`hand_work_not_taken`) and the build session
  builds the rest; a build session that changes nothing after commits by hand
  takes them instead of stopping as `git_anomaly`, unless HEAD moved
  during the attempt. After a rebase or an amend that takes the
  phase start out of the branch's history, the stop and the resume name the
  branch's last commit that has it and say how to put that history back; a
  push rejected because the remote branch has commits the local one does not
  have says to fetch and look at them, and that only the owner force-pushes. A
  task row also matches a changed file whose name git quotes (a non-ASCII
  character, a quote or a backslash). See `docs/auto-build.md`,
  "Sessions, Resumes and Review Stops". The other open items of issue #629
  stay open there.
- **The Session Analytics test suite no longer opens your own graph store.**
  Run on a developer's machine, 13 of its tests opened
  `~/.cct/session-analytics-graph`, the developer's own store, for writing,
  or created an empty one there. The store stayed readable, but its
  modification time changed. The suite now gets a home of its own before any
  test runs, does not use a store the checkout's `.env` or a `CCT_*` variable
  names, and fails if a test leaves a store or a settings file in that home. The cause was in the product:
  `/api/pipeline/status`, which Studio's Analysis page polls, opened the graph
  store for writing to count its nodes. It now opens it read-only, and an
  absent store stays absent.
- **The docs gate runs the site's content step, and that step leaves code
  alone (issue #629, item 5).** `site/build-content.mjs` read link syntax
  shown as an example inside a code span as a real link, and failed the site
  build on its target; nothing before the pull request ran that step. It now
  stages a link target or an `<img>` source inside a code span or a fenced
  block exactly as written, and links outside code as before. A `# ` comment
  in a code block is no longer removed as if it were the page's title, so the
  site's home page shows step 1 of the install example again; every other
  published document is staged byte for byte the same. A few rare
  shapes, such as a fence line inside an HTML comment, can still be taken for
  code; the spec lists them as known limits.
  `scripts/check-doc-accuracy.sh` runs the step in every mode,
  `--counts-only` included: an `ok:` line with the number of documents
  checked, or the step's output and a `DRIFT:` line. It uses the step's new
  `--check` flag, which reports the same errors but deletes and writes
  nothing, so two runs in one checkout do not disturb each other. It needs
  node 16 or later; without one the step is a printed `SKIPPED`, repeated on
  the last line, and with `CI` set that is a tooling error (exit 2). The
  `doc-accuracy` workflow sets up node 22. The other items of issue #629
  stay open.
- **auto-build: four rough edges of an unattended run's stops are fixed
  (issue #629).** A build, test-fix or review-fix session's uncommitted edit
  to the feature's `spec.md`, `plan.md` or an increment's `s<N>-plan.md` or
  `s<N>-spec.md` is put back when the session returns and at every stop
  (`session_spec_edit_discarded`), so it no longer reaches the phase commit
  and stops the run at the origin gate; an edit the session commits itself
  still does, and the three prompts say not to edit these files. The
  session's change is first kept as a diff in the phase's ledger directory
  (`discarded-<file name>-<k>.diff`, never overwritten, with what was only
  staged as well), named in the journal; a directory a
  session put in a spec file's place is moved there too
  (`discarded-<file name>-<k>.dir`), so nothing in it is deleted.
  `--resume` after an `origin_gate` stop commits the stopped phase's review
  record itself, two named files on the run's branch
  (`review_record_committed`, which names the paths the commit holds and says
  when the named record was not there), where it used to refuse on the
  unclean tree every time. A test failure after a review fix gets one
  test-fix session before the run stops as `test_failure` (`review_fix_tests`), and the
  review-fix prompt says a change to the tests must move every place their
  number is pinned. A `review_breaker` stop of the review loop reports, for
  each round, how many blocking findings were new and how many repeated
  (`review_rounds`). No gate judges anything differently. The guide also says
  what `test.command` has to cover: a check CI runs and it does not is first
  seen on the pull request. See `docs/auto-build.md`, "Sessions, Resumes and
  Review Stops". The other items of issue #629 stay open there.
- **The origin-alignment record's age no longer depends on the checkout.**
  `check-origin-alignment.sh` compared file modification times, so a
  checkout, a `git switch` or a fresh clone could turn "stale" into
  "passes" and back for the same commit. When the record, `plan.md` and
  `spec.md` are tracked and unmodified, the commits that last touched them
  decide (one commit touching both is fresh); an uncommitted edit still
  falls back to modification times. `origin-divergence.md` is dated the same
  way. Exit codes and messages are unchanged. And `--resume` after a
  milestone pause now checks the record first: an edit to `plan.md` or
  `spec.md` at the pause refuses the resume (exit 1, the run still
  milestone-paused) with the record named and `/origin-check` as the
  remedy, instead of parking it as `origin_gate`.
- **A review-fix session that rightly changes nothing no longer parks the run.**
  When the round's findings are false and the fix session disposes of every
  blocking one as `disputed`, `deferred` or `not-applicable` in its
  resolution file, calling none `fixed`, the driver journals `fix_no_change`
  and runs the next review round over the same head with those
  dispositions. A no-change session with no dispositions, or one that calls
  a finding fixed, still parks as `git_anomaly`.
- **The `pr` profile can open a pull request that closes nothing.**
  `pr.closes: "none"` in `automation.json` (validated by
  `validate-automation-config.sh` and the schema) leaves the closing
  keyword out of the PR's title and body, audits it with
  `pre-pr-check.sh --closes none`, and requires `closingIssuesReferences` to
  be empty after the PR is opened. Without the key, the close target is
  still `pr.closes` or the plan's origin issue.
- **A hill-chart scope is `done` when the last phase naming it lands.** The
  driver waited for every other phase naming the scope, including earlier
  ones a `--start-phase` run never had in its ledger, so the scope stayed
  `downhill` with the note "phase N started". Only later phases are waited
  for now, and the note names the phase that landed.
- **auto-build: a build session can no longer take a pitch cut on its own and
  land the phase as done (#609).** In one run a session read a cut's note in
  `tasks.md` as an instruction, built one line of one task and reported the
  phase done "under cut 2"; the tests, the reviewer and the hill chart all
  passed it. The build prompt now says the session builds every task of its
  group, that a cut is the owner's decision alone, and that a task the
  session will not build is named on a line starting
  `AUTO-BUILD-INCOMPLETE:`. After the phase commit and before review, the
  driver compares the files the phase changed with the File(s) column of its
  task rows: a file never changed, or that line, stops the phase as
  `incomplete_phase` under `pr`, `merge` and `unattended`, and is recorded
  and shown to the reviewer under `advisory`. Task tables that name no files
  are skipped with a note; a bare name after a full path in the same cell is
  that path's sibling, and a rerun's earlier attempt at the phase counts as
  done. Task rows and cut lines count as the owner's commits give them: an
  owner's correction of a row is heard on `--resume`, and a session's edit
  never counts, even in a commit the session made itself (the driver records
  HEAD around every session). The owner states a cut with a
  `<!-- cut: tasks N,M (owner, YYYY-MM-DD) -->` line in `tasks.md`. Every review request of a phase carries its
  task group and the accepted cuts, and calls an omitted task without one a
  blocking finding. The hill chart gains a `cut` status (`/hill <scope> cut`,
  the template schema, `validate-pitch.sh`, which now checks `hill.json`
  statuses); the driver never moves a cut scope and never marks a scope
  `done` for a phase the check stopped or flagged. See `docs/auto-build.md`,
  "A Phase That Skips Its Tasks".
- **auto-build: a run's start phase, its dry run and a rerun's phase review
  (#610).** The ledger keeps the phase a run started at, and a plain
  `--resume` continues from it instead of going back to phase 1; an
  explicit `--start-phase` on resume still wins and becomes the stored
  start. A ledger from before this keeps its lowest recorded phase as the
  start. `--dry-run` now plans what the real run does: phases before the
  start phase and phases done in the ledger (on `--resume`) are marked
  skipped, and a `--max-phases` cap shows where the run parks
  (`cap_exceeded`, or a policy termination under `unattended`) instead of
  "finalizing". A run that reviews a phase an earlier run already
  reviewed (a fresh ledger started mid-plan) keeps the earlier
  `build-review-phase-<n>.md` and writes its own
  `build-review-phase-<n>-rerun-<k>.md`; the summary entry and the PR body
  name the run's own record, and the summary says where the earlier one
  is. Within one run the record is still written once.

- **A finished Codex launch is no longer searched for.** Each resume and
  `cct llm sessions --harness codex` read the first line of every Codex
  session file since the oldest `codex-code --llm` launch still open, and an
  interactive launch, or one that failed to start, stayed open for good. A
  launch now records its process, and is settled once that has ended and
  nothing new is found for it. One that started no session is listed as
  ended (`ended` in the JSON). Launches stamped earlier stay open (#565).
- **`scripts/pre-pr-check.sh` audits only the commits the PR adds.** The
  commit-message close-keyword audit ranged from the local `--base` branch,
  so a local `master` or `main` behind its remote put already-merged
  commits into the audit, and the merge commit of an earlier PR failed the
  check with its own issue number. A bare `--base` now resolves to the
  branch's configured upstream, else `origin/<base>`; an explicit ref such
  as `origin/main` is used as given; the base, merge-base and range used are
  printed. With only a local branch it is used as before. A warning names
  any remote's ref of the same branch that is ahead of the base used (in a
  fork checkout, `upstream/master` ahead of `origin/master`), with the
  `--base` to pass instead. A `--base` that names nothing is a
  usage error (exit 2) instead of a silent pass. The script still never
  fetches. The auto-build driver, which passes a bare branch name, gets the
  same fix (issue #608).
- **A dead app no longer counts as alive until it is reaped.** The auto-build
  driver's readiness gate checked the app's process group with `kill -0`,
  which also succeeds for a zombie. In a container whose process 1 reaps
  late, the gate could accept an answer from another process for a second or
  two after the app had died. A group whose members are all zombies is now
  gone; where `ps` cannot answer, the group still counts as alive (#605).
- **`cct start` runs Claude in whatever terminal you start it from.** cmux is
  a terminal of its own, so the launcher no longer sends a session out of
  iTerm2, Terminal or an editor's terminal because `cmux` is the saved (or
  macOS default) session backend: from any interactive terminal that is not
  cmux, Claude starts in that terminal, and `--shell cmux` still opens a new
  cmux workspace. Inside cmux or tmux nothing changes, and a saved `tmux`
  still opens a tmux session. `direct` can now be saved as the backend in
  `~/.claude/launcher.json`, and setup offers it. When the saved backend is
  not installed, a terminal runs the session instead of the launcher
  stopping. A launch with no terminal attached (a script, a pipe) works as
  before. A full setup run without a terminal keeps the backend already
  saved instead of resetting it to the platform default. Your installed
  launcher picks this up after `./scripts/setup.sh --sync`.

- **`agentic-records` 0.1.1 documents itself on PyPI.** 0.1.0's wheel was
  built before `pyproject.toml` named the README, so its PyPI page shows the
  one-line summary only, and a released version's page cannot be changed.
  0.1.1 carries the README as its description. The README now opens with
  `pip install agentic-records` and a quick start, and links the worked
  example, the design issue and this changelog for readers outside the
  repository; `pyproject.toml` adds a Changelog link. **No record, rule or
  schema changed.** Only the version did: `CONTRACT_VERSION`, each schema's
  `x-contract-version`, `vocab/activities.json` and each built-in evaluator's
  `version` (so a built-in evaluation's `evaluator_version`) say 0.1.1. A
  test that pins `CONTRACT_VERSION == "0.1.0"` fails on 0.1.1 by design, and
  a source declaring 0.1.0 still conforms (the kit compares major and
  minor). Two tests keep
  it from happening again: the install test fails when a built wheel lacks
  the README as its Markdown description, and a new test runs the quick
  start as written and checks it prints what the README says.
- **Looking at a Studio page no longer creates a Session Analytics store or
  changes its schema.** The pipeline status, `GET /api/config` and the list
  under "Load sessions" created the database when it was missing and added
  tables to an older one; the other pages that read it and the MCP tools left
  an empty file, and "Find similar sessions" made an empty graph before it
  said that the graph is not built yet. None of them does now. Starting the
  API (or the MCP server) still creates the store and brings an older one up
  to date; if the API could not reach the store when it started, the next
  status check that does finishes this. If a SQLite file goes missing while
  the API runs, the pages say that the store is not reachable instead of "0
  sessions", and the list under "Load sessions" shows every session as new:
  loading creates the store. If the tables of a PostgreSQL database are
  dropped while the API runs, the list is refused, and `session-analytics
  ingest` or a restart creates them again.

### Changed

- **A review snapshot that fails says which step failed.** Seen: once, in a
  full run of the driver suite, a run stopped with exit 4, and its reason was
  lost because the suite deletes its projects. Guessed, not proven: the
  review runner's copy of the project went through a pipe between two `tar`
  processes, and a reader that stops early can make the writer fail although
  every file arrived; that was reproduced only with a stand-in for `tar`.
  What changed, whatever the cause was: `scripts/review-round-runner.sh` now
  lists the files, writes the archive to a temporary file and reads it back,
  one step after the other, with no pipe between the two `tar` runs. A step
  that fails still stops the round with exit 4 before a reviewer runs, and
  the runner now names the step, its exit status and the last 20 lines of its
  error output, on stderr and in `snapshot-error.txt` in the review directory
  (`.cct/review/` by default). While the copy is made it needs as much
  temporary space again as the project's sources. In
  `tests/test-auto-build-loop.sh`, an unexpected exit code now prints the
  stop lines of the last captured output under the failure.
- **The Runs list says `bypassed` for a phase a person accepted without a
  passing review.** A phase accepted through `/review-decide approve` (the
  state has `bypass_approved`, or its review summary has `bypass: true`)
  reported the summary's verdict as `review_verdict`; it now reports the
  word `bypassed`, in the Runs tab, `session-analytics runs show` and the
  HTML snapshot, so a bypass never reads as a reviewer's verdict.
- **The wiki commands behave as wiki-studio 0.11.0 does.** The schema
  fingerprint is now `4313b339…`; it was `db33e494…`.
  `citation-rules.md`, `ingest-rules.md` and `page-types.md` in
  `knowledge/wiki/schema/` were replaced by the package's 0.11.0 text, so
  every proposal the engine writes from now on records the new
  fingerprint (`knowledge/wiki/schema/POLICY.md` has the reconciliation).
  `WIKI_MAINTAINER.md` now describes a propose, promote and approve loop.
  `/promote-lesson` still edits the wiki directly and leaves the diff for
  you to review, and it now says that a person approves wiki pages: an agent
  does not run `wiki-studio approve`.
  `./scripts/wiki propose` lists up to five similar existing pages for each
  new page, as `similar:` lines on stderr. The list is advisory: no exit code
  changes. `WIKI_STUDIO_SIMILAR_PAGES=off` turns it off, and any value other
  than `on` or `off` makes a verb that reads the wiki exit 1 (`lint` does;
  `--version` does not). `./scripts/wiki findings` checks each page's cited
  `path:` with `sha:` against git, read-only and offline, and reports two
  new kinds, `source-not-at-revision` and `source-revision-changed`. Its
  `revision check:` line says whether the check ran. A shallow clone is
  skipped, not reported, and `lint` does not run this check. Two verbs are
  new through the launcher: `./scripts/wiki similar <page>` takes a path
  inside `knowledge/wiki/` (such as `workflows/run-wiki-ingest.md`) and lists
  the pages most like it, and `./scripts/wiki nightly` is a propose-only pass
  that prints one report and never promotes or approves. It drafts proposals
  only when given an explicit `--backend` (#620).

## [2.2.0]

Every harness can run a session on the LLM you pick. `--llm` now works with
Claude Code, Codex, Pi and Kiro; a target is tested before a launch uses it,
and a session resumed by its id comes back on the target it started on.
Routing profiles can name a catalog target, and Harness Studio gains an LLMs
tab. A new package, `agentic-records`, defines the records Session Analytics
stores and evaluates; it is versioned and released on its own. Session
Analytics applies a project's current settings to export, and to archived text
and stored analyses after a re-ingest, and auto-build no longer lands a session
cut off by a usage limit or a run over its cost cap.

### Highlights

- **`--llm` on every harness.** `codex-code`, `pi-code` and `kiro-code` take
  `--llm <target>` as `claude-code` does. `cct harness start <harness>` and
  `cct harness exec <harness>` start any of them, and `cct harness explain
  <harness> --llm <target>` prints the launch without running it (#400).
- **A target is tested before a launch uses it.** `cct llm test <target>`
  runs the harness once on the target and records what worked. A `--llm`
  launch needs a passing test, or `--allow-unverified`. `cct llm
  compatibility` gives each target's state and the reason, and `cct doctor`
  gains an LLM catalog section (#400).
- **A session keeps its target.** A `--llm` session is stamped with its
  target when it starts, a resume by its id runs it on that target again,
  and `cct llm sessions` lists them (#400).
- **A project can limit its targets.** `[llm] allowed = [...]` in a project's
  committed `.cct.toml` refuses any other target (#400).
- **Routing can use catalog targets.** A routing profile may name `llm` and
  `binding`; the supervisor launches it through the launchers' `--llm`, and
  only while its target's test stands (#400).
- **LLMs in Harness Studio.** The LLMs tab shows each target, its launch
  state and its launch plan, and edits the catalog's non-secret fields
  through `cct llm edit`. Studio never starts a harness (#400).
- **A record contract for agent harnesses.** `packages/agentic-records`
  0.1.0 defines agent records, runs, observations and evaluations, with JSON
  Schemas and a conformance kit. Session Analytics stores records, reads
  Kiro's stream-json output, and gains `session-analytics evaluate` and
  `session-analytics eventlog` (#583, #592). The package is released
  on its own, as `agentic-records-v0.1.0`.
- **Active time beside wall clock.** The session page, the Sessions list and
  the Overview show active time, and the judge is told both (#422).
- **A project's current settings hold for stored text.** `export`, and
  archived text and stored session analyses after a re-ingest, follow a
  project opted out or tightened after its sessions were stored (#487, #514,
  #515).
- **Auto-build stops where it should.** A session cut off by a usage limit
  is not taken as a finished phase (#586), a run parks when it crosses its
  cost cap (#503), and the review diff limit can be set per run (#504).

### Upgrade notes

- **Update a release clone to the tag, then refresh the install:**
  `git fetch origin tag v2.2.0 && git switch --detach v2.2.0`, then
  `./scripts/setup.sh --sync --claude-code`, adding `--pi`, `--codex` or
  `--kiro` for each launcher you use. A clone of `master` updates with
  `git pull --ff-only`.
- **Refresh the Studio's dependencies:** `cd studio && npm install`. They
  are installed on first run only, so an existing install keeps `semver`
  7.8.5, which a moderate advisory affects, until you do (see Security).
- **Recreate the Session Analytics store.** It is schema 15, with no
  migration, and an older store is refused with this remedy. Copy the store
  file first, then delete it (or drop the Postgres schema) and run
  `session-analytics ingest --full`. Human feedback and labels, the verdicts
  on auto-build runs, the judge's labels and analyses, and any session whose
  transcript is no longer on disk do not come back (#583).
- **Test your LLM targets.** No target has a test that counts after the
  upgrade (the rule table is version 5), so the first `--llm` launch of each
  is refused, naming `cct llm test`; `--allow-unverified` launches it
  untested. The same holds for resuming a session started on it (#400).
- **Resume a `--llm` session by its id.** `--llm` with `--continue`, the
  resume picker, `--from-pr`, `--teleport` or `--session-id` is refused;
  use `--resume <id>`, and fork it to move it to another target. A session
  started on 2.1 has no stamp, so `--resume <id> --llm <target>` is refused
  for it: resume it without `--llm`, or fork it onto a target (#400).
- **A Claude Code `--llm` launch needs Claude Code 2.1.305 or later.** An
  older `claude` reads `unavailable` in `cct llm compatibility`, and the
  launch is refused (#400).
- **A Claude Code `--llm` launch clears `CLAUDE_CODE_EXTRA_BODY`,** so other
  fields you passed through it are dropped there, and a managed one clears
  `CLAUDE_CODE_SIMPLE`; pass `--bare` instead if you relied on it (#540).
- **`session-analytics export` applies each project's current settings.** A
  project opted out after its sessions were stored has no rows, and a
  tightened one's text leaves as the metadata-only marker; `--raw` writes the
  store as it is. A script that exports gets different output (#487).
- **A `projects` entry keyed by a Windows path now applies.** One written
  with backslashes never matched before, so an `ingest: "off"` project was
  stored; recreating the store re-ingests under it (#538).
- **The example catalog's `spark-qwen` reaches vLLM directly.** The target
  behind a gateway is now `gateway-qwen`. A catalog copied from 2.1.0's
  example keeps its old meaning.
- **Templates are installed whole on every install.** Local edits under
  `~/.claude/templates/` are replaced, and `ui-harness` is an add-on that
  `cct init` refuses (#498).
- **The legacy locations are still read.** 2.1.0 said that 2.2 would stop
  reading `~/.code-copilot-team` and a Pi project's
  `.code-copilot-team/config.toml`. 2.2.0 keeps both fallbacks; a later
  release removes them (#594). `cct home migrate` and `pi-code migrate` move
  what is left there.

### Added

- **Codex takes `--llm`.** `codex-code`, installed by
  `./scripts/setup.sh --codex`, runs `codex` with your arguments, unchanged, and
  with `--llm <target>` runs the session on a catalog target: the model,
  provider and endpoint go to Codex as `-m` and `-c` overrides right after
  `codex`, ahead of your arguments, for an interactive session, `exec`,
  `resume <id>` and `fork <id>` alike. Nothing is written to Codex's
  configuration and nothing is exported; `cct harness explain codex --llm
  <target>` prints the overrides. A `codex` binding needs an
  `openai-responses` endpoint, and takes `reasoning_effort`. A launch is
  refused before Codex runs when the target has not passed a test (unless
  `--allow-unverified`), when an argument would change the model or
  provider it selects, for a `-c` after the subcommand (Codex would drop
  the selection's), when Codex would pick the session (`resume --last`, the
  picker, a name), and for `-C`. A binding with no credential removes
  `CODEX_API_KEY`, which Codex would otherwise send to its endpoint. Codex names its sessions itself, so a
  launch is stamped under a launch id and names its provider
  `cct-<binding>-<launch id>`, which Codex records in the session file, so
  the session is matched to its own launch at the next resume or `cct llm
  sessions --harness codex`, whenever its first message came, and so is a
  second conversation in one interactive session. A session resumed by its
  id keeps its target; one started on a catalog target that has no stamp
  is refused, since Codex would resume it on its own default provider, and
  a fork onto its target is the way on (a `cct-` id that no binding has
  may be a provider of your own: plain `codex resume` resumes it). `cct llm test <target> --harness codex` runs
  `codex exec` on the canary with a guard hook that stops it after four tool
  calls; for that run, any hook enabled in your own Codex configuration also
  runs without its trust review, and the test says so. Codex shows neither
  the model the endpoint reports nor an output cap, so those two
  capabilities are not applicable to it. Part of #400.

- **Pi takes `--llm`.** `pi-code`, installed by `./scripts/setup.sh --pi`,
  runs `pi` as before, and with `--llm <target>` runs the session on a
  catalog target, through Anthropic Messages, Chat Completions or Responses.
  The launch registers the target as a provider for that launch alone, with
  an extension CCT ships (`-e …/llm/provider.js --provider cct-<binding>
  --model <model>`, ahead of your arguments), from names and a URL in
  `CCT_PI_PROVIDER`: Pi reads the key from your own variable, and nothing is
  written to your Pi agent directory. `cct harness explain pi --llm
  <target>` prints it. A `pi` binding takes `max_output_tokens` and
  `thinking`. On an OpenAI protocol the launch removes `OPENAI_ORG_ID` and
  `OPENAI_PROJECT_ID`, which Pi would send to the endpoint as headers. A
  launch is refused before Pi runs when the target has not passed a test
  (unless `--allow-unverified`), when an argument would change the
  provider, model or key it selects, when Pi would pick the session
  (`--continue`, `--resume`, a prefix to `--session` or `--fork`), and for
  a `--session-id` of your own: the launcher chooses the session's id and
  stamps it, so `pi-code --session <id>` resumes a session on its own
  target, as does a `--session` prefix that names one stamped session
  alone, and `--fork <id>` starts a new one on any; a session saved with
  `--session-dir` is found there. CCT's subagents, once enabled, run on
  the launch's target too. `cct llm test <target> --harness pi` runs
  `pi -p` on the canary with a guard extension that blocks every other
  tool call and ends the run after four turns that ask for a tool, and a
  run the guard never watched decides nothing; your own Pi extensions load
  for that run, as in a launch. Pi records only the model it was set to,
  so `model_identity` is not applicable to it. Part of #400.

- **Kiro takes `--llm`.** `kiro-code`, installed by
  `./scripts/setup.sh --kiro`, runs `kiro-cli` with your arguments,
  unchanged, and with `--llm <target>` runs a Kiro session on a catalog
  target. Kiro serves its own models under its own login, so a `kiro`
  binding names a `managed` provider's model, one of the ids `kiro-cli chat
  --list-models` lists, and the launch passes `chat --model <model>` ahead
  of your arguments, and nothing else: no variable is set or removed and
  nothing is written to Kiro's settings. `cct harness explain kiro --llm
  <target>` prints it. A binding with an endpoint is `unsupported`. A launch
  is refused before Kiro runs when the target has not passed a test (unless
  `--allow-unverified`), for `--model`, when Kiro would pick the session
  (`-r`, the resume picker), and for anything that starts no session or
  none on this machine (another subcommand, the session and model lists,
  `--cloud`). Kiro names its sessions itself, so a launch is stamped under a
  launch id and matched to the session Kiro started, on its v2 or v3
  engine, by its directory, start time and model, at the next resume or
  `cct llm sessions --harness kiro`; two sessions that fit one launch are
  never guessed between. A
  session resumed by its id (`kiro-code --resume-id <id>`) is put back on
  its target, with that target's `--model`. `cct llm test <target> --harness
  kiro` runs `kiro-cli chat --no-interactive` on the canary, with a guard
  agent whose preToolUse hook blocks every other tool call and stops Kiro
  after four, and a command Kiro ran that the hook never let through makes
  the test decide nothing; it sends real prompts to Kiro's service under
  your login, says so, and deletes the session Kiro saved for it; without a
  login it stops before anything is sent, and decides nothing. Headless Kiro shows neither the model it served nor a stream, so
  those two capabilities are not applicable to it. Kiro is a column of the
  feature catalogue now: every feature but the LLM catalog is `unsupported`
  on it, or `n/a` where the feature runs outside any adapter. Part of #400.

- **One way to start any harness, and the LLM catalog in Studio.** `cct
  harness start <harness>` starts a session through that harness's
  installed launcher, with or without `--llm`: Claude Code's opens a cmux
  or tmux pane, as `cct start` does, and codex-code, pi-code and kiro-code
  run in the terminal you are in. `cct harness exec <harness>` runs the
  session in this shell and never in a multiplexer; for Claude Code it
  passes the launcher's new `--shell direct`, which runs claude in the
  current shell. `cct llm edit` lists the catalog's non-secret fields and
  changes them in place: a provider's display name, an llm's model and
  descriptions, and a binding's tuning keys, never an endpoint, a
  credential, a provider's kind or what a binding uses. Only the edited
  lines change and comments stay; the result is validated first, and the
  file is replaced atomically, refused when it changed since the hash the
  edit was made against. An edit that changes a model or tuning keys names
  each target whose test it voids, to be tested again. Studio gains an
  **LLMs** tab: the targets, their launch states, the launch `cct harness
  explain` describes, a form for those fields, saved through `cct llm
  edit`, and the command to copy. A refused save shows the command's own
  reason. Studio never starts a harness. Part of #400.

- **Routing profiles can name an LLM catalog target.** A profile in the
  routing registry may say `llm = "<id>"` and `binding = "<id>"`: its
  backend, provider, model, endpoint, credential and data policy then come
  from the catalog, and one written beside `llm` is refused as a conflict,
  as is a binding on a harness routing does not launch (Kiro). The
  catalog's providers accept `data_policy` (`approved-cloud` or
  `local-only`), which such a profile takes. The profile is selected only
  when its target has passed `cct llm test` and the worktree's `[llm]`
  allow-list, where it has one, names it, and the supervisor launches it
  through the launchers' `--llm`: claude-code -p, pi-code -p, and
  codex-code exec instead of the raw codex binary. Each resolves, gates and
  stamps the session, and the journal and the attempt's started record
  carry the target and the launch-identity digest the stamp records. The
  supervisor checks the target's test again before every selection, against
  the catalog as it is then, so a long run skips a target whose test no
  longer stands; one whose provider, model, endpoint, credential or data
  policy changed is not selected again in that run, which keeps the record
  it started with. The routing probe
  runs such a profile with `--llm` too, scrubs the target's credential from
  what it prints, and removes the stamp the launcher writes for the probe's
  session. `cct routing status` marks such a profile with its target, and
  `cct routing explain` rejects one whose target has not passed its test, as
  selection does. A registry with no such profile runs as before and needs
  no catalog; while one does, a missing or invalid catalog stops routing for
  the whole registry. The last slice of #400.

- **Active time is shown beside wall clock, and the judge is told both.**
  The session page has an Active time tile that names the idle cutoff and
  how many gaps it measured and skipped, for a missing timestamp and for a
  timestamp earlier than the one before. The Sessions list gains Duration and
  Active columns, both sortable, and the Overview gains Avg active time,
  averaged over the sessions that have a figure and saying how many that is.
  The API carries `active_seconds` and `active_cutoff_seconds` on a session
  (the session page adds `active_gaps_measured`, `active_gaps_unstamped` and
  `active_gaps_negative`) and `avg_active_seconds` and `active_sessions` on
  the Overview totals. The cutoff is an optional argument, resolved once by
  the Studio API and the MCP server, and passed on to the ingest and the judge
  the Studio server starts; the sessions list returns it once at the top.
  `session_facts` names wall clock and active time. Everything reads
  `session_activity` at the configured cutoff; a session with no row there
  shows as unknown, never as 0. `duration_seconds`, the noise rule and the
  schema are unchanged. Closes #422.
- **See a `--llm` launch before it runs.** `cct harness explain claude-code
  --llm <target>` prints the launch plan from the resolver the launcher
  itself uses: every variable the launch sets (a credential by the variable
  it is copied from, and whether that is set), every variable it removes,
  the state, and why the launch would be refused. It never prints a value:
  an endpoint is its origin. `cct llm show <llm>` shows one llm and what
  each of its bindings would launch. `cct llm list`, `show`, `validate` and
  `cct harness explain` take `--json`, described by
  `shared/schemas/llm-catalog-cli.schema.json`; a command that cannot
  answer (a usage error, no catalog, violations, an unknown llm) still
  prints the envelope, with an `error` field. The plan carries three
  digests (catalog, launch identity, options) that later slices key
  compatibility records and session stamps on. `pi-code --llm` is now
  refused as not implemented instead of being passed to Pi. Part of #400.
- **Each LLM target's compatibility, and why.** `cct llm compatibility`
  shows every catalog target as supported, unverified, unavailable,
  unsupported or incompatible, with the reason, computed from the catalog,
  the rule table (`shared/llm/compat-rules.json`, versioned), the installed
  `claude` and the test records under `${CCT_HOME:-~/.cct}/llm-compat/`.
  When a target was tested and something changed since (its launch identity,
  its options, the rules, or `claude` itself unless it is only newer), it
  reads unverified and says what changed. `cct doctor` gains an "LLM
  catalog" section. Records are written privately (`0600` in `0700`
  directories), atomically and under a lock. Part of #400.
- **A project can narrow which LLMs `--llm` may use on it.** An `[llm]`
  table with `allowed = ["<llm>", "<llm>@<binding>", ...]`, on one line, in
  the project's committed `.cct.toml` refuses any other target with exit 3,
  for a Claude Code launch and in `cct harness explain` (which gains
  `--project <dir>`). It only restricts: any other key under `[llm]`, and
  any other form of the list or of its header, is refused by name, and a
  `.cct.toml` that cannot be read refuses the launch. It is
  never read from `.cct.local.toml` or the legacy
  `.code-copilot-team/config.toml`, and a launch without `--llm` reads none
  of it. Pi's config lint accepts the table. Part of #400.
- **A `--llm` session keeps its target when resumed.** A Claude Code launch
  with `--llm` gives its session an id, prints it, and records the target
  under it before Claude Code starts: a private stamp under
  `${CCT_HOME:-~/.cct}/llm-sessions/claude-code/`, with names and digests
  only. `--resume <id>` then runs the session on that target, with or
  without `--llm`, after resolving it again. A resume with another target
  (the refusal names both), or after the target's endpoint, model or
  credential changed, is refused with exit 3. To move a session to another target,
  fork it: `--resume <id> --fork-session --llm <target>`. `cct llm
  sessions` lists the stamped sessions with each one's target, model,
  state, project, and whether it can be resumed now; a session reads
  `established`, with the model Claude Code's transcript names, once that
  transcript records a reply. Part of #400.
- **Test an LLM target with `cct llm test`, and a `--llm` launch needs the
  test to pass.** `cct llm test <target>` runs Claude Code once, headless,
  on the target, with the environment a launch of it gets, and records
  what each capability did: the credential, the model the endpoint
  reports, streaming, the system prompt, a tool call and its result, the
  output, a clean exit, the binding's `max_output_tokens`, and reasoning
  and image input where the llm declares them. A model alias the endpoint
  resolves, as `opus` comes back as `claude-opus-4-8-20261001`, passes
  when the reported name holds the requested one as whole parts, and the
  record keeps it; a later test that reports another passes too, and says
  the alias moved. Each run ends after four turns, so an endpoint that
  keeps asking for tools stops after a few requests; that stop decides
  nothing, but a capability that already failed still fails the test, as
  a command beyond the test's own does before a timeout, a crash, an
  error or a refused credential. A
  Claude Code that refuses `--max-turns` runs the test without it, and
  says so, and `--json` gives `turn_limit` as `null`. Each
  run is cut off after 120 seconds (`CCT_LLM_PROBE_TIMEOUT_SEC`), and
  nothing of the credential is kept. The endpoint under test answers as
  the model, so Claude Code may run only the test's own script: a hook
  blocks any other tool call, whatever your permission rules allow, and
  the test fails if the endpoint asks for one. The test refuses, naming
  the cause, when your settings turn hooks off (`disableAllHooks`), or
  `CLAUDE_CODE_SIMPLE` or `CLAUDE_CODE_SAFE_MODE` is set;
  `--without-guard` runs it anyway, unguarded. A Claude Code launch with
  `--llm`, or a resume that restores a session's target, now goes ahead
  only on a target whose test passed. `cct llm list`, `cct llm show` and
  `cct harness explain` show that tested state, in their `--json` as
  `launch_state` beside the static `state`. `--allow-unverified` launches
  an untested target, with a notice that the session's stamp records, and
  never an incompatible one, whose latest test failed with nothing changed
  since. A test that passed on an older Claude Code still counts, with a
  notice; any other change since, a tuning option or the rule table
  included, needs a new test. **Upgrade note:** no target has a test yet,
  so the first `--llm` launch after upgrading is refused, naming `cct llm
  test` and `--allow-unverified`. Part of #400.

- **A record contract for agent harnesses, and Session Analytics on it
  (issue #583).** The new package `packages/agentic-records` (contract
  version 0.1.0, standard library only, installable offline) defines agent
  records and their steps, runs, expectations, observations, feedback,
  evaluations and event-log events, eight rules (a missing fact is `None`,
  never zero; every source declares what it can show; no timestamp is
  invented; native statuses are kept verbatim; lineage comes only from native
  identifiers; tool names and activities are data; redaction comes before the
  first write; `kind` and `driver` are separate), JSON Schemas, a registry
  that also loads sources, evaluators, projectors and sinks from
  `agentic_records.*` entry points, and a conformance kit. Session Analytics
  now stores records: the Claude Code, Aider and Pi adapters keep working
  through a compatibility layer, the auto-build ledgers and the benchmark
  attempts are read as runs, and `session-analytics list` shows each source's
  capabilities. New sources: **`kiro-stream-json`**, read from a root you
  configure (`sources."kiro-stream-json"`, default none) and derived from one
  recorded capture of `kiro-cli 3.8.1`, which may need a second pass against
  other versions. New commands: **`session-analytics evaluate`** runs the
  built-in evaluators (`headless.trajectory`, `headless.efficiency`,
  `run.expectations`) and stores their evaluations, and **`session-analytics
  eventlog`** writes an OCEL 2.0 JSON event log, with ids, activities, times
  and a few status attributes and no step text, tool input or output. Under the
  default `code` redaction `headless.trajectory` is `not_measurable`, because
  it needs tool input. Two defects are corrected: lineage detection no longer runs
  on a source that does not declare native turn identifiers, so another
  source's file is never read as a Claude Code transcript, and a tool result
  that completed with no reported outcome is stored with `is_error` NULL
  instead of "not an error". A native session whose project cannot be
  established (a Kiro session with no permission prompt names none) is held to
  the strictest project setting: stored under the strictest redaction mode
  configured, and not stored at all when any project is `ingest: off`; it is
  counted as `sessions_unplaced_withheld`. A file holding several sessions is
  gated per session (ingest and `archive`), so one appended to it is ingested
  without `--full`. A plugin source that cannot be instantiated (its factory
  raises, even `SystemExit`) is skipped and logged by every command that runs
  every source, and shown by `list` as unavailable; one you name with
  `--copilot` is an error naming only the exception class; a built-in that
  cannot still fails. Integer columns a source's values can reach are `BIGINT`
  (step, token, duration and benchmark-result columns), and the same project
  rule holds when a stored session is read out. **Limit:** rule 8 (human-interaction metrics
  need `driver` human) is enforced for contract evaluators only; Session
  Analytics' existing judge KPIs are not gated on `driver`.

- **A worked `agentic-records` source, and three fixes from its review
  (issue #592).** `packages/agentic-records/examples/acme_ci_records.py` is a
  source for an invented CI harness that depends on `agentic-records` only; a
  test runs it through the conformance kit, the built-in evaluators and the
  event log, and "Writing a source for your harness" in the package README
  explains it. The conformance kit now refuses a step that claims a stamped
  `ts_basis` with a `ts` that is not an ISO-8601 time with a time of day, so a
  source that passed with an empty or date-only `ts` no longer does. A stored
  auto-build run that cannot be listed is logged, by row id and reason, instead
  of being skipped silently. `session-analytics evaluate --out` writes a
  temporary file and renames it into place, so a failed write keeps the
  previous file; it therefore needs a directory it can write to, and checks
  that before anything is stored.

### Security

- **A routing probe's backend can run the canary's command and nothing
  else.** A `cct routing tick` probe of a tool-profiled Claude Code profile
  pre-approved every shell command and accepted edits, so a hostile or
  compromised endpoint could ask Claude Code to run a command of its own
  in the same tool call as the canary's, and it ran without asking. The
  canary's command is now a script in the probe's private directory: the
  probe allows that command alone, accepts no edits, and gives Claude Code
  the guard hook `cct llm test` uses, which blocks every other tool call
  whatever your own permission rules allow; a backend that asks for any
  other command fails the probe. A Claude Code probe also ends after four
  turns, so a backend that keeps asking for tools stops after a few
  requests. When your settings turn hooks off (`disableAllHooks`, or
  `CLAUDE_CODE_SIMPLE` or `CLAUDE_CODE_SAFE_MODE`), the probe still runs,
  and the tick's journal on stderr records `probe_guard_off` (#549).
- **Archived text follows a project's current settings after a re-ingest.**
  When a project was tightened and `ingest --full` re-recorded its sessions,
  the outbound floor compared the session's new recorded mode with the
  current one, found nothing to do, and let the archived rows through. Those
  rows keep the mode they were written under until `archive --full`. Session
  analysis, Ask `session_turns` and `search_text`, and MCP
  `get_session_details` then sent that archived text as stored. Archived text
  is now judged by its row's own recorded mode against the project's current
  mode, so it leaves as the metadata-only marker. The upgrade alone closes
  the gap, with no re-archive needed. Affects 2.1.0; until you upgrade, run
  `archive --full` after tightening a project (#514).
- **A stored session analysis follows a project's current settings after a
  re-ingest.** An analysis quotes what its judge was sent and survives a
  re-ingest, but it recorded no mode. After a tightening and `ingest
  --full`, Ask `session_analyses` therefore returned one stored while the
  project was looser as stored, with or without an archive. Each analysis
  now records the loosest mode of the session text its judge was sent, in
  a new table (schema 14, created in place, so no store is recreated).
  Ask judges the stored result and error by that mode against the project's
  current one.
  - An analysis stored before this has no recorded mode and counts as
    `none`, so under a stricter project it leaves as the metadata-only
    marker until it is run again.
  - Affects 2.1.0; until you upgrade, re-run a tightened project's analyses
    from Studio after `archive --full` (#515).
- **The Studio's `semver` is 7.8.6.** `semver` 7.8.5, which Next.js loads
  through `sharp`, has a regular-expression denial of service in range
  parsing (GHSA-rfgr-cjwv-66j6, moderate). The Studio's lock file now
  resolves 7.8.6. There `semver` parses the version strings of installed
  packages, not user input. The Studio installs its dependencies on first
  run only, so an existing install keeps 7.8.5 until `cd studio && npm
  install`.

### Changed

- **The Session Analytics store is schema 15: recreate it.** There is no
  migration. Delete the SQLite file (or drop the Postgres schema) and run
  `session-analytics ingest --full`; an older store is refused with that
  remedy. Recreating loses human feedback and labels, the verdicts on
  auto-build runs, the judge's labels and analyses, and any session whose
  source transcript is no longer on disk, so keep a copy of the store file
  first (issue #583).

- **The LLM rule table is version 5: test your targets again.** The table's
  `codex` row no longer requires `model_identity` or `limit_controls`, which
  Codex cannot show, its `pi` row no longer requires `model_identity`, which
  Pi cannot show, its `kiro` row no longer requires `model_identity` or
  `streaming`, which headless Kiro cannot show, and a changed table changes
  its version (FR-14), which is one for the whole table. So every target
  whose test passed under version 2 reads `unverified`, Claude Code's
  included although its row did not change, until `cct llm test <target>`
  passes again; until then its launch, and the resume of a session started
  on it, needs `--allow-unverified`. Part of #400.
- **`session-analytics export` applies each project's current settings.** A
  project opted out (`ingest: "off"`) or tightened to a stricter redaction
  mode after its sessions were ingested was exported as stored, planted
  secrets included. Export now applies the floor that every path sending
  session text off the machine applies, reading the settings under both of
  the project's keys.
  - An opted-out project's sessions have no row in any table of session data.
    A linked benchmark outcome stays, with `session_ref` empty and a
    `run_dir` under the project emptied, as is a session's
    `benchmark_run_dir`.
  - A tightened project's stored text leaves as the metadata-only marker,
    with `redaction_mode` reading `metadata-only`.

  One stderr line per changed table gives the counts, never a name, and
  `--raw` writes the store as it is. This supersedes the 2.1.0 upgrade note
  "`export` still writes what the store holds" (#487).
- **`--llm` with `--continue`, the resume picker, `--from-pr`,
  `--teleport` or `--session-id` is refused.** For each of the first four
  Claude Code chooses the session (it acts on `--continue` even beside
  `--resume <id>`), so the selection could switch that session's model;
  the refusal names `--resume <id>` instead. The arguments are read as
  Claude Code's option parser reads them: `c` in `-cd` or `-pc` is
  `--continue`; `-pr <id>` is `-p --resume <id>`, a resume of that
  session; and an option that requires a value takes the next argument,
  so `--append-system-prompt --resume <id>` starts a new session. The
  launcher chooses a `--llm` session's id itself, and the refusal says to
  drop `--session-id`. Without `--llm`, a stamped session resumed by id
  beside any of these is refused too, since Claude Code would resume
  another session on its target; otherwise nothing changes, and where
  stamps exist, a `--continue` or the picker prints a note that it checks
  no target. Part of #400.
- **`claude-code --resume <session-id>` resumes that session.** The
  launcher read the id as a project directory and stopped ("Directory …
  does not exist"); it now passes it to Claude Code. Part of #400.
- **Claude Code older than 2.1.305 reads unavailable** in `cct llm
  compatibility`: from that version Claude Code retries a request without
  tool search when a gateway refuses it (the version #399 relied on). The
  rule table is now version 2, and a `--llm` launch on an older Claude
  Code is refused. Part of #400.
- **The example LLM catalog reaches vLLM directly.** A vLLM build that
  serves the Anthropic Messages API needs no gateway in front for Claude
  Code, so `shared/templates/llm/llms.toml.example` has a `spark-qwen`
  target whose endpoint is the vLLM server itself, with the
  `rejects-dynamic-tools` quirk (vLLM 0.28.1rc1 answers 400 to a
  `tool_reference` block). The target behind a gateway stays, renamed
  `gateway-qwen`, for a server that speaks only OpenAI's protocols or a
  vLLM build that fails the DGX Spark cookbook's trailing-system test.
  `docs/llm-catalog.md` and the cookbook say which to use. A catalog
  copied from 2.1.0's example keeps the old meaning: its `spark-qwen`
  still reaches the gateway.
- **A `--llm` launch clears `CLAUDE_CODE_EXTRA_BODY`.** Claude Code merges
  `CLAUDE_CODE_EXTRA_BODY` into every request body, so a `model` field in
  it replaced the model a launch selected, with or without the
  `rejects-dynamic-tools` quirk. It is cleared whole: anyone who passed
  other fields through it, such as a routing or metadata field for their
  endpoint, loses them on a `--llm` launch, and no binding key sets them
  yet. `ANTHROPIC_PROFILE` and `CLAUDE_CODE_API_BASE_URL` were tested and
  stay on both kinds of launch; a profile is one of Claude Code's own
  sign-in forms. These are the first three of #540's 71 variables, each
  decided by a run of Claude Code 2.1.332 against a stub
  (`capture-claude-env.sh`). Part of #540.
- **The account and identity settings stay on a `--llm` launch.**
  `ANTHROPIC_CONFIG_DIR`, the workload identity federation settings
  (`ANTHROPIC_FEDERATION_RULE_ID`, `ANTHROPIC_ORGANIZATION_ID`,
  `ANTHROPIC_WORKSPACE_ID`, `ANTHROPIC_SERVICE_ACCOUNT_ID`,
  `ANTHROPIC_SCOPE`) and `CLAUDE_CODE_FEDERATION_CACHE_DIR` were tested
  against Claude Code 2.1.332. On an `api` launch none of them reached the
  endpoint or a decoy, since the launch's credential wins. On a managed one
  they are one of Claude Code's own sign-in forms and come before a stored
  login: with the rule ID and organization ID inherited and no identity
  token, the session asks for one. `ANTHROPIC_CONFIG_DIR` names the store
  whose `active_config` picks a profile, as `ANTHROPIC_PROFILE` does. No
  launch changes. Seven more of #540's 71 variables, from the same
  capture. Part of #540.
- **The provider-switch settings stay on a `--llm` launch.** The 17
  settings that belong to Bedrock, Vertex, Foundry, Mantle and the Claude
  Platform on AWS and Google Cloud, such as `ANTHROPIC_AWS_API_KEY`,
  `ANTHROPIC_VERTEX_PROJECT_ID` and the `CLAUDE_CODE_SKIP_*_AUTH`
  variables, were tested against Claude Code 2.1.332. The launch removes
  every provider switch, and with none set they changed nothing on an
  `api` launch, and nothing at a managed launch's first connection. No
  launch changes. 17 more of #540's 71 variables, from the same capture.
  Part of #540.
- **Claude Code's own sign-in settings stay on a `--llm` launch.** The 12
  that belong to its sign-in, such as `CLAUDE_CODE_CUSTOM_OAUTH_URL`,
  `CLAUDE_CODE_OAUTH_CLIENT_ID` and `CLAUDE_CODE_SESSIONS_OAUTH_TOKEN`,
  were tested against Claude Code 2.1.332. Set together on an `api`
  launch they changed neither the request nor its credential. Two of
  them, the custom OAuth endpoint and the OAuth client ID, change where an
  expired stored login is refreshed, which the launch never selects (an
  endpoint outside the approved ones leaves such a login unrefreshed on an
  `api` launch and stops a managed session); the other ten showed no
  effect a headless run could read, and the record says so. No launch changes. 12 more of #540's 71 variables, from the
  same capture. Part of #540.
- **A managed `--llm` launch clears `CLAUDE_CODE_SIMPLE`.** Inherited from
  a shell or a parent session, it puts Claude Code in its bare mode, which
  left a stored login, an OAuth token and a settings file's `apiKeyHelper`
  unused, so a managed launch was not logged in. It is removed there and
  kept on an `api` launch. A settings `env` block that sets it now refuses
  a managed `--llm` launch, as for any variable the launch removes. Anyone
  who relied on it with an API key passes `--bare` instead. `cct llm test`
  and the routing probe now judge a managed target by the environment its
  launch leaves, so the variable in your shell no longer counts as hooks
  turned off there. The rest of
  #540's variables stay: credentials a host supplies, other services'
  endpoints, `CLAUDE_CODE_EXTRA_METADATA`, and the resolver settings
  `HOSTALIASES`, `LOCALDOMAIN` and `RES_OPTIONS`. Closes #540.

### Fixed

- **A build session cut off by a usage limit no longer passes as a finished
  phase.** The auto-build driver took a session's result on `subtype:
  "success"` alone. A session the account's usage limit had cut off mid-phase
  carried that subtype, so its partial work was tested, committed and reviewed
  as the phase; the fix session after the review returned only the limit
  message, with `is_error: true` under the same subtype, changed nothing, and
  the run ended `git_anomaly`. Now a result with `is_error: true` is never a
  completed session, and neither is a non-error result whose stream has the
  harness's own `rate_limit_event` saying the limit was reached. The driver
  now passes `--verbose`, without which the CLI leaves that event out, and a
  session that extra usage carries past the limit is not stopped. Either stops
  the run as `build_session_error` before anything of the session is tested,
  committed as the phase or reviewed, with the first line of the session's
  text in the detail; build, test-fix and review-fix sessions are checked
  alike. A session that reports finishing inside the harness's grace
  allowance is stopped too, since its text cannot be told from a cut-off
  one's. The usage-limit pattern of `cooldown-supervisor.sh` moves to
  `scripts/lib/supervisor-defaults.sh`, where the driver reads it to name an
  error result a usage limit, and the supervisor classifies an attended park
  of this kind as one. See
  [A Session That Did Not Finish](docs/auto-build.md#a-session-that-did-not-finish)
  (#586).
- **A woken run now resumes on the profile that recovered.** `cct routing tick
  --wake` relaunches a parked run once a profile has passed its recovery
  probes. The relaunched run, though, still counted that profile as already
  tried in the eligibility window it parked in. It rejected the profile,
  parked again under the next generation and launched nothing, so a wake
  never resumed work. Now the launch that acknowledges a wake starts a new
  eligibility window, journaled as `routing_wake_window`. Request-local
  exclusions and retry budgets carry over, as after an eligibility sleep.
  The reset is saved with the wake's generation, so it happens once per
  wake, even when the supervisor stops before saving it (#578).
- **`ask` no longer returns a path from an opted-out project on Windows.** The
  check that drops a graph value naming an opted-out project looked for the
  project's path followed by a literal `/`, so a file inside the project,
  written with backslashes as Windows stores it, was not recognised and went to
  the Ask model. `OutboundPolicy.names_project` now decides it by whole path
  components after `os.path.normcase(os.path.normpath(...))`, so either slash
  style, a trailing separator and (on Windows and macOS) letter case name the
  same project, and a path inside a longer value (`Edited C:/Users/me/repo/a.py`,
  a `file:///` URL, a long-path prefix) is named too. Export's check for a
  benchmark run directory uses it too, in place of its own copy. Closes #548.
- **A lock that cannot be taken no longer removes another writer's.** The
  six shell locks of #530 removed their lock directory after the last of
  their failed attempts to create an owner file. By then the directory
  there could be another writer's, made a moment before, which then
  failed in turn. A take now undoes only a lock it held: when the owner
  file it created cannot be written, that file goes, then the directory
  while empty, as before. A directory whose owner file it never created
  is left, and the error names it. An owner file whose write failed and
  which cannot be removed either is now reported, with the lock it leaves
  held, where before it was left standing for a holder unannounced; the
  state-file lock refuses on it at once. Every caller now says why a lock
  could not be taken. The routing tick no longer reports a lock it could
  not write, its own or the routing-state lock, as held by another
  writer: it exits 1 for it, and keeps exit 3 for contention (#541).
- **A state-file write that fails no longer prints the file's content.**
  When the file refused the write, as on a full disk or past a file size
  limit, bash 3.2's own `printf` still printed what it could not write to
  the caller's stdout, even one sent to `/dev/null`: the record's target
  names and digests, in a stream that may carry JSON. The write failed all
  the same and left no temporary file. The content now reaches the file
  through `cat`, which reports its own failure, as the owner-file write
  does since #541. The files written are byte for byte the same (#542).
- **A project setting filed under a Windows path now applies.** A `projects`
  entry keyed by the repository path was matched to git's
  `rev-parse --show-toplevel` by exact string. On Windows git prints
  `C:/Users/me/repo`, so an entry written with backslashes never matched: an
  `ingest: "off"` opt-out was ignored and the session was stored, and a
  redaction mode or trace-archive setting fell back to the global one. Keys
  that are paths are now compared after `os.path.normcase(os.path.realpath(...))`,
  so either slash style, a trailing separator, a symlink, an 8.3 short name and
  (on Windows) letter case name the same repository. Ids are still compared
  as written. Two spellings of one repository in `projects` hold the stricter
  setting. Closes #538.
- **Two writers waiting on one dead writer's routing-state lock no longer
  both take it.** `rs_lock` judged the lock stale and removed it, so a
  second waiter that had judged it too then removed the first one's new
  lock and took it as well. It now frees a stale lock under a guard
  (`<state>.lock.reclaim`, created exclusively) after judging the lock
  again, as the state-file lock does. A guard left by a writer killed
  inside it is waited for and named. A waiter that read the lock's age just
  before another waiter freed it no longer refuses it as having an
  unverifiable owner: it reads the owner first, and waits (#534).
- **Six shell locks admit one holder where `mkdir` is not exclusive.** The
  routing-state locks (the state write, its scheduler variant, the tick),
  the probe ledger's, a routed supervisor's run lock and the auto-build
  ledger's took the lock when `mkdir` succeeded. uutils' `mkdir` (Ubuntu's
  coreutils since 25.10) can tell two simultaneous callers both that it
  made the directory, so two writers could hold one lock: lost routing
  state and ledger updates, or two supervisors on one ledger. Each lock is
  now held by its owner file, created exclusively after the `mkdir`, and
  keeps its own rules for a lock it finds held. Two files read an mtime
  BSD-first: on GNU/Linux, `stat -f %m` reads `%m` as a second file and
  prints a file-system report. There, a routing writer waiting on a lock
  died at the arithmetic, and the status line printed an error and never
  refreshed its git cache. Both read GNU-first now, and a value that is not
  a number is never used (#530).
- **A routed supervisor that starts while another is taking the run lock
  names the running one.** The lock is taken in two steps, its directory
  and then the owner's pid. A second supervisor arriving between them found
  no pid and refused with "owner is unverifiable", advising removal of the
  lock while its owner ran, which would let a third start beside it. It now
  re-reads the pid for about a second and reports the supervisor already
  running; a lock that stays without a pid is still refused as
  unverifiable (#507).
- **A fresh install installs the same project templates as `--sync`, and
  the `ui-harness` add-on is no longer a project type.** `setup.sh
  --claude-code` copied eleven templates by name, and only the parts it
  named, so `ui-harness`, whose own instructions copy it from
  `~/.claude/templates/ui-harness/`, and `domain-pack`'s `.gitignore`
  arrived only with `--sync`. After a sync, `cct templates` listed the
  add-on among the stacks and `cct init ui-harness` started a project from
  it. Both paths now run one installer over every `shared/templates/`
  folder that has a `PROJECT.md`; `cct templates` lists `ui-harness` under
  *Available add-ons*, and `cct init` refuses it, printing the copy steps
  from its instructions. Each template is now redeployed whole on every
  install, as `--sync` already did, so local edits under
  `~/.claude/templates/` are replaced (#498).
- **An auto-build run no longer finishes over its cost cap.** The cap was
  checked before each session, so spend in a run's last phase had no later
  check: a run that crossed `caps.cost_usd` there reviewed, committed and
  finished, and on `pr` or `merge` published, over its cap. One run with a
  $150 cap ended at $157.63. Spend is now also checked before every review
  round and at every phase gate, so the run parks `cap_exceeded` right after
  the invocation that crosses the cap (#503).
- **The review diff limit can be set per run in `automation.json`.** The
  limit on the diff a reviewer is shown, 500 lines by default, could be
  raised only with `CCT_REVIEW_DIFF_MAX_LINES`, which has to be set again on
  every resume, and a data-heavy phase the reviewer could not judge parked
  as `review_inconclusive` without saying how far over the limit its diff
  was. `review.diff_max_lines` now sets the limit, frozen with the run's
  config so `--resume` keeps it; the variable still wins and the default
  stays 500. The inconclusive stop gives the diff's line count against the
  limit and where the limit came from (#504).

## [2.1.0]

The harness now has one name on the command line and one home on disk, and the
model is a per-session choice. `cct start` opens a session, `~/.cct` holds
everything CCT keeps for a user, and `--llm` runs one session on a configured
target with nothing exported in a shell. Session Analytics applies a project's
privacy settings on every path that sends stored text off the machine. The
wiki engine is the `wiki-studio` package instead of a copy carried here, and a
pull request to this repository merges only after its head is reviewed.

### Highlights

- **The LLM is picked per session.** `cct start --llm <target>` runs that one
  session on a target from `${CCT_HOME:-~/.cct}/llms.toml`. The endpoint,
  credential and model are set in the process that becomes `claude` and
  nowhere else, and a launch that cannot honour the target is refused with
  the reason before Claude Code starts. Claude Code only in this release
  (#479, the first slice of #400).
- **One home and one project file.** User files live under `~/.cct`, and a Pi
  project's committed configuration is `.cct.toml`. Both legacy locations are
  read through the 2.1.x line; `cct home migrate` and `pi-code migrate` bring
  over what is left in them (#411, #460).
- **`cct` is the command.** `cct start` opens a session, `cct init` and
  `cct sync` create and update a project from a template, and every other
  launcher command has a `cct` name too. `setup.sh --claude-code` puts
  `cct` on `PATH`, and the Claude Code plugin is named `cct` (#410).
- **Session Analytics privacy holds after ingest.** A project tightened or
  opted out is honoured at once by the judge, session analysis, Ask,
  embeddings and the MCP server. Every ingest entry point reads the same
  configuration, and a project's settings apply under both its `project_ids`
  id and its repo path, the stricter one holding. Canary secrets in a fixture
  session fail the build when one of those paths sends what the mode removes
  (#457, #473, #477).
- **Active time is stored per session.** Schema 13 adds one table in place,
  and `session-analytics gaps` shows where an idle cutoff falls on your own
  store (#422).
- **wiki-studio is the wiki engine.** The in-repo copy is deleted, and the
  five wiki verbs run the `wiki-studio==0.9.0` wheel pinned by hash (#384).
- **Auto-build is stricter about what it lands.** A run lands only when
  `test.command` passes on the final head, never writes onto a closed PR,
  reports a review bypass as a bypass, and moves the pitch's hill chart as
  phases land (#403, #427, #404, #405).
- **Reviewed before merged.** The owner's `reviewed` label becomes a required
  status on a pull request's head, and CodeQL runs on pull requests from
  forks.

### Upgrade notes

Nothing has to be recreated. The Session Analytics store moves from schema 12
to 13 in place, and both legacy locations are still read.

- **Refresh the install after pulling:**
  `./scripts/setup.sh --sync --claude-code`, adding `--pi` if you use
  `pi-code`. The Claude Code refresh installs the launcher that knows
  `--llm` and the `cct` shim in `~/.local/bin`, and removes the peer-review
  defaults an earlier setup wrote into `~/.claude/settings.json`, which
  overrode the `--peer-review` flag (#410, #479, #481).
- **Refresh the Studio's dependencies:** `cd studio && npm install`. They
  are installed on first run only, so an existing install keeps Next.js
  15.5.28, which three advisories affect, until you do (see Security).
- **Move the user home when convenient.** `~/.code-copilot-team` is read
  through the 2.1.x line, and 2.2 removes the fallback. First refresh every
  adapter you installed (`./scripts/setup.sh --sync --claude-code`, adding
  `--pi` if you use `pi-code`) and close running `pi-code` sessions: an
  older `pi-code` points `CCT_HOME` at the legacy home and would recreate
  it after the move. `cct doctor` lists what is still served from the
  legacy home, and `cct home migrate --dry-run` previews the move. On the
  same filesystem `cct home migrate` moves each entry. With `CCT_HOME` on
  another filesystem it copies each entry into the home, keeps the legacy
  one, exits 1, and names what to check and remove by hand (#411).
- **Move a Pi project's configuration.** `.code-copilot-team/config.toml` is
  read through the 2.1.x line as well. `pi-code migrate [dir] --dry-run`
  previews the move to `.cct.toml`. 2.2 removes this fallback together with
  the user-home one (#460).
- **Re-ingest where a stricter setting should have applied.** Before this
  release the Studio's ingest step and the quickstart ignored the configured
  redaction mode and opt-outs, and a `projects` entry keyed by a
  `project_ids` id was ignored for a checked-out repo.
  `session_analytics ingest --full` rewrites each stored session's previews
  under your configuration. It skips an opted-out project and does not delete
  what is already stored for it: to drop those sessions, point Session
  Analytics at a new, empty store and run `ingest --full` there (#473, #477).
- **`export` still writes what the store holds.** A project opted out or
  tightened after its sessions were ingested is honoured at once on every
  path that leaves the machine, but `session-analytics export` writes the
  stored rows as they were recorded. Until #487 changes that, a full
  re-ingest rewrites a tightened project's stored previews before you
  export, and only a new store leaves an opted-out project out.
- **Declare where aider sessions live.** They are no longer discovered under
  `~`. Set `sources.aider` in `~/.cct/session-analytics.json`, or
  `CCT_SA_SOURCE_AIDER`, to the directory that holds your aider projects
  (#402).
- **The Claude Code plugin is `cct`.** Install it with
  `/plugin install cct@code-copilot-team`; its components are `/cct:shape`
  and `cct:build`. A copy installed under the earlier `code-copilot-team`
  name keeps working until uninstalled (#410).
- **Use a documented permission tier.** `cct permissions` now accepts only
  `default`, `balanced`, and `relaxed`, matching `cct init --permissions`. A
  tier created by adding another JSON file under `~/.claude/permissions/` is
  refused. Choose one of the three tiers and keep project-specific additions
  in `.claude/settings.local.json`; if the old custom tier was shared across
  projects, those additions must now be managed separately for each project
  (#493).
- **The wiki verbs need the `wiki-studio` wheel.** `scripts/setup.sh`
  installs it into the checkout's `.venv` for an adapter installed from a
  checkout (Python 3.11–3.13), and `./scripts/wiki` names the remedy when it
  is missing. `WIKI_INGEST_BACKEND` is deprecated in favour of
  `WIKI_STUDIO_BACKEND` and is still honoured, with a warning (#384).
- **With `--llm`, take the provider variables out of your shell profile:**
  `ANTHROPIC_BASE_URL`, `ANTHROPIC_AUTH_TOKEN` and the model variables.
  Without `--llm` a launch is unchanged (#479).
- **`CCT_HARNESS_STAMPS` must be a path the hook and the analytics read the
  same way.** A value with `~`, a relative path and, on Windows, a path
  without a drive are refused with the form to use (#434).
- **Regenerate routing evidence published from Windows.** Sets published
  before this release may carry the OS username in path spellings the scrub
  missed.

### Added

- **Pick the LLM per session: `--llm`.** `cct start --llm <target>` (and
  `claude-code --llm <target>`, interactive or `-p`) runs that one session
  on a target from a catalog you configure once,
  `${CCT_HOME:-~/.cct}/llms.toml`: Anthropic by Claude Code's own login,
  DeepSeek, a local Ollama model, or anything behind a gateway. The
  endpoint, credential and model are set in the process that becomes
  `claude` and nowhere else, and competing variables (another credential,
  Claude Code's own credentials on a third-party endpoint, custom headers,
  provider and gateway switches, a subagent model, another model's
  tuning) are removed from it, so nothing is exported in a shell and
  nothing a shell exports redirects the session. A credential is named by
  its environment variable, never written in the catalog, and a command
  typed into cmux or tmux carries the target id only. A launch is refused
  before Claude Code starts, with the reason, when the target is unknown,
  its endpoint speaks another protocol, its credential is not set, or a
  `settings.json` `env` block would override its endpoint, credential or
  model (tuning in a settings file is noted, not refused). `cct llm list` shows the
  targets and `cct llm validate` checks the file by line and name. Without
  `--llm` a launch is unchanged. Remove `ANTHROPIC_BASE_URL`,
  `ANTHROPIC_AUTH_TOKEN` and the model variables from your shell profile,
  and refresh the installed launcher with
  `./scripts/setup.sh --sync --claude-code`. This is the first slice of
  the catalog in #400: Claude Code only, no compatibility probe and no
  per-session record yet. See `docs/llm-catalog.md` (#479).
- **Simplest complete change.** `copilot-conventions` now carries an
  ordered reuse ladder (no new code, existing project code, the standard
  library or platform, an already-used dependency, and only then the
  simplest complete custom design), with two invariants: a smaller change
  is complete only when every caller still works, and simplicity never
  weakens safety. `coding-standards` states that configuration wins over a
  tiny in-code default. `memkernel-memory` retains only selective,
  high-value decisions, and `CODE_REVIEW.md` requires a removal or
  replacement finding to name the replacement and the requirement it keeps
  satisfied. Delivered to every adapter through its existing path (#389).
- **A project's Pi configuration is `.cct.toml` at the repo root.** The
  committed configuration moves from `.code-copilot-team/config.toml` to
  `.cct.toml`, with the personal override `.cct.local.toml` (never
  committed) and the `pi-code init` manifest `.cct-init.json` beside it;
  `.cct/` stays untracked runtime state. `pi-code init` writes the new
  files and makes sure `.cct/` and `.cct.local.toml` are ignored, deciding
  with `git check-ignore`. `pi-code migrate [dir] [--dry-run]` is the only
  mover: it never overwrites, makes sure `.cct.local.toml` is ignored
  when it moves one, makes no git change, and refuses (exit 1) when an
  ignore rule would hide `.cct.toml` or `.cct-init.json`.
  `pi-code doctor` names legacy files and ignore problems. The legacy
  files are still read through the 2.1.x line: **2.2 removes the
  fallback**, together with the user-home one (#460).
- **One harness home: `~/.cct`.** Every reader in bash, Python and
  TypeScript resolves a user file through one rule,
  `${CCT_HOME:-~/.cct}/<entry>`, with `CCT_HOME` as the one override.
  Through the 2.1.x line a top-level entry absent from `~/.cct` but present
  in the legacy `~/.code-copilot-team` is served from there, reads and
  writes alike, so a directory is never split between the homes; `cct doctor` and
  `setup.sh` list what is still served that way, and `cct home migrate`
  (`--dry-run` to preview) moves it, never overwriting and never deleting.
  **2.2 removes the fallback**: a legacy file is then not found and the
  message names the migrate command. The per-project
  `.code-copilot-team/` directory is unchanged. See `docs/cct-home.md` (#411).
- **Auto-build moves the pitch's hill chart.** A driver-built Shape-Up
  cycle (`claude-code build <pitch-id>`, resolved under
  `specs/pitches/<id>/`) moves each scope `downhill` when a phase naming
  it starts and `done` when the last phase naming it lands through the
  driver's gates, committing `hill.json` per landed phase and ending the
  automation summary with a `Hill chart:` line. The phase-to-scope
  mapping is the `(S<n>)` token in each `## US<n>:` heading; a phase
  without one, or naming a scope the chart lacks, is refused at
  preflight. Feature runs without `hill.json` are unchanged (#405).
- **wiki-studio is the wiki engine.** CCT no longer carries its own copy:
  `scripts/wiki_ingest/` (10,344 lines) and the Bash linter
  `knowledge/wiki/scripts/lint-wiki.sh` are deleted, and the five verbs
  (`ingest`, `promote`, `query`, `lint`, `audit-flush`) run the
  `wiki-studio==0.9.0` wheel pinned by hash in
  `scripts/wiki-requirements.txt`. `scripts/setup-wiki.sh` installs it into
  the checkout's `.venv` (Python 3.11–3.13; `scripts/setup.sh` runs it for
  every adapter installed from a checkout, warns when it cannot, and fails
  only with `--wiki`); `./scripts/wiki` runs that venv's package and
  refuses, naming the remedy, when it is missing or another version;
  `cct doctor` reports it under **Wiki** with the schema fingerprint and
  manifest mode. The project schema is reconciled with the package's
  (`knowledge/wiki/schema/POLICY.md`; the one retained divergence is the
  launcher name) and its fingerprint pinned. Four new suites prove the
  managed install, the launchers, the schema and the five-verb contract;
  the wiki workflows install the wheel they test on 3.11, 3.12 and 3.13.
  `/promote-lesson` stays free-text and lints through the launcher;
  `wiki-first-query` stays a direct, model-free read; plugin-only installs
  are told the exact prerequisite rather than promised a managed one.
  Backend selection is `--backend`, else `WIKI_STUDIO_BACKEND`, else the
  deprecated `WIKI_INGEST_BACKEND` (still honoured, with a warning), else
  auto-detect; the launcher passes the environment through. The bump
  procedure is `knowledge/wiki-studio-dependency.md` (#384).
- **`cct start [path] [launcher args…]`** opens a harness session through the
  installed `claude-code` launcher, so starting a session is spelled with the
  harness's own name. Without an installed launcher it exits 2 and names
  `setup.sh --claude-code` (#410).
- **`cct` on `PATH`.** `setup.sh --claude-code` installs a `~/.local/bin/cct`
  shim next to the launcher, with the checkout path baked in and
  `CCT_REPO_DIR` as the override. A shim whose checkout has moved exits 2
  and names the remedy, and `cct doctor` checks the shim's target (#410).
- **Every launcher command has a `cct` name.** `cct init <type> [path]`,
  `cct sync [path]`, `cct build <feature-id>`, `cct permissions <tier>
  [dir]` and `cct playwright [dir]` run the installed `claude-code`
  launcher's command of the same name, passing every argument through as
  `cct start` does, and `cct templates` lists the templates `cct init`
  accepts (the launcher's `list`; `cct list` stays the feature index).
  The README, the guides, the summary `setup.sh --claude-code` prints
  and the launcher's own hints now show the `cct` forms. `claude-code
  <command>` keeps working.
- **A configured Claude Code gateway is diagnosed, not guessed.** When
  `ANTHROPIC_BASE_URL` is set and neither `CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS`
  nor `ENABLE_TOOL_SEARCH` is, the `claude-code` launcher prints a notice
  when it starts a session (interactive or `-p`, not on `help` or `list`)
  naming the fallback that avoids the dynamic `tool_definition` block
  DeepSeek's endpoint rejects (422 before inference) and the fresh-session
  requirement; `cct doctor` reports the same under **Gateway**, names only.
  The DGX cookbook documents the failure signature and the fallback (#399).

- **Close-keyword audit for hand-opened PRs.** The `phase-workflow` skill
  gains "Opening a Pull Request": run `scripts/pre-pr-check.sh` before
  `gh pr create`, confirm `closingIssuesReferences` after, and put none of
  GitHub's nine keyword forms before an issue a later PR must close. The
  script accepts `--closes none` for a PR that closes nothing, so docs and
  chore PRs can run the audit too. The `copilot-conventions` Git
  Discipline carries the rule (#408).

- **Three rule gaps from the wiki-studio retrospective of 2026-11-04.**
  `infra-verification`: every command a page shows gets the cheapest real
  check (`pip install --dry-run`, `--help`, a parse); "not executed in CI"
  is a label, not an exemption. `coding-standards` Self-Audit: precedent
  claims about earlier releases, tags or PRs are checked against the
  source before they are written. `safety`: PR existence and state come
  from `gh pr list` / `gh pr view`, never from the session's last action
  (#409).

- **The Runs page links each phase of an auto-build run to the session it
  ran.** The run payload carries, per phase, the native session id the
  driver read from the launcher's result (`build-result-*.json`) and the
  store session it resolves to when loaded, matched with the copilot
  (a routed run's recorded backend; each auto-build copilot in turn for
  an unrouted run); the phase line links to the session page when it is
  loaded and says "session not loaded" with the native id on hover when
  it is not (#415).

- **A PR merges only after its head is reviewed.** `.github/workflows/review-gate.yml`
  (the mechanics of wiki-studio's review gate) turns the owner's `reviewed`
  label into the commit status `External review on record` on the PR's
  head; a new commit drops the label and fails the status for the new head.
  The master ruleset requires the status once the owner adds it (playbook
  "Review gate"). The workflow runs on `pull_request_target` and never
  checks out or runs PR code, which the structure suite pins.
  CONTRIBUTING.md explains what contributors see.
- **CodeQL runs on pull requests from forks.** `.github/workflows/codeql.yml`
  replaces GitHub's default CodeQL setup, which never scans a fork PR and
  so left a required `CodeQL` status no fork PR could satisfy. The
  workflow runs on `pull_request` with the read-only token, scans the
  same four language groups with `build-mode: none`, and ends in one job
  named `CodeQL`. The cutover from default setup is a settings operation
  written up step by step in `docs/github-hardening-playbook.md`;
  CONTRIBUTING.md states the fork-PR policy.
- **The hardening audit reads rulesets.** `scripts/check-github-hardening.sh`
  inspected classic branch protection only and reported "no branch
  protection" against this repository's ruleset. It now reads whichever
  source the branch has, names any ruleset that grants a bypass, and a
  gh-stub suite pins both readings (`tests/test-github-hardening.sh`).

- **`session-analytics gaps` shows where an idle cutoff falls on your
  store.** It prints the inter-turn gap percentiles split by the turn that
  ends each gap (human message, tool result, assistant, harness-written)
  and the active hours at 2, 5, 10, 15 and 30 minutes (`--cutoff`,
  `--exclude-noise`, `--json`), so the active-time default can be checked
  against more than one store. Like `graph`, it counts every session
  unless `--exclude-noise` is given, and gaps, stamps and percentiles
  follow the response-time card's rules (`mcp.tools`). Read-only; a
  SQLite store is opened read-only. The capped sum lives in `session_analytics/activity.py`,
  which the stored active-time figure will reuse (#422).
- **Active time is stored per session (schema 13).** A new
  `session_activity` table holds each session's active seconds at the
  idle cutoff, with the gaps it measured and the gaps it skipped for a
  missing stamp or a backwards clock, so a figure can say what it rests
  on. It is computed with the same functions as `gaps`. Ingest writes
  it; a schema-12 store gains the table in place and is filled from the
  stored turn timestamps when it is next opened, with no recreate and no
  re-ingest. The cutoff is `sessions.idle_cutoff_seconds`
  (`CCT_SA_SESSIONS_IDLE_CUTOFF_SECONDS`, default 900); rows are kept
  per cutoff, so changing it needs no re-ingest either.
  `duration_seconds` is unchanged (#422).

### Fixed

- **A fresh install has the permission profiles.** `setup.sh --claude-code`
  copied the `balanced` and `relaxed` profiles and the per-stack deny
  extras into `~/.claude/permissions/` only on `--sync`. On a fresh install
  `cct permissions balanced` therefore failed as an "unknown permission
  tier", and `cct init --permissions balanced` failed because the profile
  was not found, until the next `--sync`. Both paths now copy them, and a
  missing profile file is reported as missing, with the command that
  installs it. `cct permissions` now accepts only the three documented
  tiers, as `init` already did; a `.json` file of another name placed in
  `~/.claude/permissions/` no longer works as a tier (#493).
- **The Analysis funnel's zero counts clear the contrast floor.** A stage
  with nothing in it was drawn in amber at 3.19:1 on white, below the
  4.5:1 the release gate enforces. It is now 5.02:1.
- **The Studio's per-project redaction card says what it shows.** The
  Settings card titled "Effective per-project redaction" lists the mode each
  project's stored sessions were recorded under, which is not the mode in
  effect once a project is tightened or opted out. It is now "Recorded
  per-project redaction", with a "Recorded redaction" column. Its text used
  to say a config change affects future ingests. It now says that tightening
  a project's mode or opting it out applies at once to everything sent off
  the machine, that stored previews change only on a full re-ingest, and
  that an opted-out project's stay in the store until you start a new one
  (#488).
- **Session Analytics: a project's settings apply under its `project_ids`
  id and under its repo path.** A session's settings were looked up under
  one key: its git repo root whenever the directory was a checkout, and a
  `project_ids` rule only when that failed. So a `projects` entry keyed by
  an id, as the documented example does, was silently ignored for a
  checked-out repo: a `metadata-only` override or an `ingest: "off"`
  opt-out did not apply at ingest or on the outbound paths. Both keys are
  now read everywhere a project's setting is: at ingest, on every path
  that sends stored text off the machine, for the steering-file excerpts
  of a session analysis, in the trace archive and in the heartbeat sweep.
  When a project has an entry under both, the stricter setting holds: it
  is opted out if either entry says `ingest: "off"`, otherwise the
  stricter of the two `redaction_mode`s applies, and it is archived only
  if both set `trace_archive: true`. An entry keyed by a repo's absolute
  path keeps working, inside a broad rule too (#477).
- **Studio and quickstart ingest apply the configuration.** Studio's
  pipeline ingest step and the first-run ingest in `session_analytics start`
  ignored the configured redaction mode, per-project overrides and
  `ingest: "off"` opt-outs, project-id rules, pricing and developer id. A
  store or project configured `metadata-only` got prose previews, and an
  opted-out project was ingested. Every ingest entry point now resolves the
  same configuration as `session_analytics ingest`. **If you ingested through
  Studio or quickstart with a stricter mode configured, re-ingest with
  `session_analytics ingest --full`**: it rewrites each stored session's
  previews under your configuration. A full re-ingest skips an opted-out
  project but does not delete what is already stored for it; to drop those
  sessions, point Session Analytics at a new, empty store and run
  `ingest --full` there (#473).
- **`claude-code --peer-review` turns peer review on.** `setup.sh` wrote
  `CCT_PEER_REVIEW_ENABLED=false`, `CCT_PEER_PROVIDER` and
  `CCT_PEER_TRIGGER` into the `env` block of `~/.claude/settings.json`, and
  Claude Code applies that block over the environment it is started with.
  The values the launcher's flag passed were replaced before any hook saw
  them, so the stop hook never ran a review, and nothing said the flag had
  been ignored. Setup no longer writes those keys, and
  `./scripts/setup.sh --sync --claude-code` removes the defaults an earlier
  version wrote; a value you changed yourself stays, and setup names it.
  `--peer-review-off` now passes `false` to the session rather than relying
  on that default (#481).
- **`cct home migrate` output is safe to paste back into a shell.** It
  printed `moved: x -> /path/x`; pasted into zsh, the `>` opened
  `/path/x` for writing before the unknown command `moved:` failed, which
  emptied the file just migrated. Lines now read `moved x into /path`,
  and no line `migrate` or `--dry-run` prints contains `>`, `<`, `|`,
  `;`, `&`, `$` or a backtick. A regression test migrates a non-empty
  profile with backups and a ledger and compares every file's sha256;
  `docs/cct-home.md` documents recovering an emptied file (#463).
- **The home-path scrub no longer leaves the username when the home
  follows a letter.** The left boundary added to the home match kept
  `scrub_text` from touching a home that came straight after a word
  character, which is where it sits after a JSON `\n` or `\t` and after
  an ANSI colour code (`\x1b[32m`), so a worktree path in a logged
  message or coloured output shipped the OS username in published
  evidence. The match has no left boundary again; text that only ends
  in the home's spelling (`x/home/gosha/y`) now reads `x~/y`, which
  hides a little more and leaks nothing.
- **The home-path scrub catches every spelling of the home directory.**
  `scrub_text` collapsed only the exact `str(Path.home())` spelling to
  `~`, so on Windows a username shipped in published routing evidence
  when a path appeared with a lowercase drive letter, with doubled
  backslashes inside JSON text, with forward slashes, or in the Git Bash
  `/c/Users/...` or WSL `/mnt/c/Users/...` form. One pattern now covers
  them all, case-insensitively for a drive path, stops at a name
  boundary so a sibling such as `/home/gosha_old` is left alone, and
  rewrites the path tail with `/` separators so the scrubbed form is the
  same POSIX text on every operating system and hashed evidence matches
  across them.
  Reported privately by a Windows contributor. Evidence sets published
  from Windows before this fix may still carry the username in those
  spellings; regenerate them.
- **The graph builds on Windows.** `GraphDatabase.copy_from` put the CSV
  path into Kùzu's `COPY ... FROM '<path>'` literal as `str(path)`, so a
  Windows path's backslashes failed the Cypher parser and
  `session-analytics graph` exited 3 on every Windows machine. The path
  now goes in as `as_posix()`, which Kùzu reads on every platform, and a
  test pins the statement for a Windows path on any OS (#434).
- **`CCT_HARNESS_STAMPS` can no longer split the ledger.** The hook writes
  to the value as Bash reads it and the analytics opened it as Python
  reads it, so the two could be reading different files: on Windows
  `/tmp/x` and `/c/Users/x` are other folders to Git Bash than to Python,
  a `~` was expanded by the analytics only, and the repo `.env` moved the
  reader while the hook never read it. The variable is now read from the
  process environment only and kept exactly as written; a value the two
  sides read differently (`~`, a relative path, and on Windows a path
  without a drive) is refused with the form to use, such as
  `C:/Users/you/.cct/harness-stamps.jsonl`. The default is spelled with
  forward slashes (#434).
- **auto-build finalize never writes onto a closed PR.** The driver looked
  the branch's PR up with `gh pr view <branch>`, which also returns closed
  and merged PRs, and updated it without reading its state; a run landed
  with "PR #88 updated" while #88 was closed. Only an open PR is adopted
  now (`gh pr list --head --state open`, or the ledger's PR if still
  open); a closed ledger PR is journaled `pr_stale` and a new PR is
  opened, a merged one parks. An adopted PR gets the configured title and
  close marker after the same `pre-pr-check.sh` audit as a created one
  (#427).
- **auto-build lands only when `test.command` passes on the final head.**
  A run landed with phase test logs ending in a coverage FAIL and nothing
  in the ledger saying what the driver had seen. The driver now records
  every test attempt's exit code (`phases[n].test_rc`, event
  `phase_tests`), re-runs `test.command` once at landing before anything
  is pushed or opened as a PR (`landing.test_rc`, event `landing_tests`),
  and parks with `test_failure` when that run fails (#403).
- **auto-build keeps one review record per phase and reports a bypass as a
  bypass.** Each phase's `build-review.md` is kept as
  `collaboration/build-review-phase-<n>.md`; the automation summary and the
  PR body say `bypassed (escalation esc-N)` for a phase accepted through
  `/review-decide approve` instead of "Review: PASS" (#404).

- **The review runner runs the test a gating finding claims fails before
  it counts.** A blocking finding naming a pytest node id or a test file
  under the project is checked by running it; a passing run marks the
  finding `test_claim.disputed` (kept in the record with the evidence,
  not counted as blocking), and a FAIL that rested only on disputed
  claims is recorded as PASS with `verdict_override`.
  `CCT_REVIEW_CHECK_TEST_CLAIMS=false` turns it off (#406).

- **`/shape` and the plan agent ask the owner from the main session.**
  Claude Code removes `AskUserQuestion` from every subagent even when it
  is listed in `tools:`, so the `pitch-shaper` and `plan` agents could
  never ask the open decisions they were told to ask. They now list each
  open decision with a default (`## Open decisions` in the pitch,
  `### Open decisions` in the plan), and `/shape` asks them in the main
  session and records the answers before reporting (#407).
- **Session Analytics reports a bad configuration value as one line.**
  `CCT_SA_REDACTION=bogus`, a non-numeric `CCT_SA_JUDGE_WORKERS` or
  `CCT_SA_EMBED_WORKERS`, or a malformed `~/.cct/session-analytics.json`
  reached the user as a Python traceback from inside the configuration
  loader. Each now prints one `error:` line that names the value, the
  variable, or the file with its line and column, and the command exits 2
  (#450).
- **Session Analytics reports a store it cannot open as one line.**
  `team status` and `runs` printed the database driver's traceback and
  exited 1. A command that cannot open its store now prints
  `error: cannot open the store: <where>: <reason>` and exits 3, and
  `doctor` puts the same text in its report. A PostgreSQL connection
  string is shown as `user@host:port/dbname` only, and one that cannot be
  parsed is not echoed at all, so a password in it never reaches the
  terminal (#452).
- **A PR opened by auto-build closes its issues.** The `pr` profile put
  `(Closes #N)` in the PR title only, and GitHub reads closing keywords
  from the body and commit messages, never the title, so the PR was opened
  with no linked issue. The body now carries one `Closes #N` line per
  close target. After creating or adopting the PR the driver reads the
  issues GitHub linked to it and parks with `pr_error` unless they are
  exactly the close targets; into a base that is not the default branch,
  where GitHub links nothing, it warns instead. `scripts/pre-pr-check.sh`
  fails when a `--closes` issue has no close keyword in the body (#471).
- **The feature index no longer claims adapter support that is not
  delivered.** `memkernel-memory`, `ralph-loop`, `project-templates` and
  `ui-design-harness` are `unsupported` on Windsurf and Aider, whose
  generated rules carry only the always-on skills, and `memkernel-memory`
  is `advisory` on Pi. The feature-catalog suite now requires every
  `advisory` or `enforced` claim on a skill-backed feature to find one of
  its skills in what that adapter delivers.
- **The routing-eval replay delivers each event once on any `mkdir`.** The
  generated replay script claimed an event index with `mkdir`. The uutils
  `mkdir` on Ubuntu 26.04 reports success for a directory that already
  exists, so two concurrent runs could replay the same event. The claim is
  now bash's exclusive create (#459).

### Changed

- **Session Analytics: a project's privacy change applies to what leaves
  the machine at once.** The per-turn judge, session analysis, Ask,
  embeddings and the MCP server read stored text under the stricter of the
  mode it was ingested with and the project's current mode. A project
  tightened after ingest sends a `metadata-only` marker in place of each
  stored text and a reduced error type. A project now set to
  `ingest: "off"` sends nothing: no text, marker, row or id, and no list or
  breakdown names it. Studio's own pages are unchanged. Canary secrets
  planted in a fixture session and project now fail the build if any of
  these paths sends what the mode removes, and a coverage check fails when
  a module calls a judge, embedding or MCP transport without canary
  coverage (#457).
- **CONTRIBUTING.md states the spec-first process.** A "Spec-First for
  Features" section says to agree on scope in the issue, to create
  `specs/<feature-id>/` from the SDD templates with `status: draft` and
  the `origin:` block, to validate it with `scripts/validate-spec.sh`, and
  to open the spec PR before the implementation PR; the stale "README
  test-count lines" item now names `docs/repo-structure.md` and
  `tests/test-counts.env`. The PR template asks for the linked issue and
  the approved plan; the feature-request template asks for the
  `spec_mode` (#441).

- **memkernel decision records in the `memkernel-memory` skill.** The skill
  carries the decision record form (`requirement`, `chosen`, `rejected`,
  `evidence`, `revisit-when`) and the three rules (recall before building,
  check evidence before reuse, ask on conflicting decisions) from memkernel's
  instructions template, pinned to memkernel commit `4ac307e`
  (gosha70/memkernel#57, merged in gosha70/memkernel#118) so the skill works
  without network access and an old CCT release cannot drift with upstream
  `main`. Adapters regenerated.
- **Aider sessions are discovered only under a declared root.** The packaged
  `sources.aider` default was `~`, which made every load and listing walk
  the whole home directory. It is now unset; set `sources.aider` in
  `~/.cct/session-analytics.json` or `CCT_SA_SOURCE_AIDER` to the directory
  that holds your aider projects (#402).
- **Session duration states its definition.** The session header's
  Duration tile, the Overview's average, the judge's session facts and
  the noise-threshold documentation say the figure is wall clock, first
  entry to last, with no idle cutoff. The Overview's "Median agent
  response" card prints the basis sentence the API already returned. An
  active-time figure with a stated idle cutoff is stored per session in
  this release (#422, under Added); no page shows it yet (#414).
- **The Claude Code plugin is named `cct`.** Plugin components are now
  `/cct:shape` and `cct:build`; install with `/plugin install
  cct@code-copilot-team`. Copies installed under the earlier
  `code-copilot-team` name keep working until uninstalled (#410).

### Security

- **Studio dependency advisories cleared.** Three moderate advisories
  affect `next` up to 15.5.28: an SVG rejection bypass in image
  optimization (GHSA-7qx7-33qx-rqx2), HttpOnly cookie exposure through an
  internal response header on Edge runtime routes (GHSA-f3mh-rxg3-f5g2),
  and cross-client response injection in self-hosted applications that
  forward fetched responses (GHSA-pc58-hwjq-p385). `next` moves 15.5.28 →
  15.5.29. A fourth, quadratic-time selector parsing in the build-time
  `postcss-selector-parser` below 6.1.5 (GHSA-rj75-hqrm-r3gf), is cleared
  by 6.1.6. `npm audit` in `studio/` now reports no advisory, runtime or
  build-time. An existing Studio install keeps the old versions until
  `npm install` is run in `studio/` again.
- **The benchmark's LiteLLM proxy pin moves to a patched release.**
  `scripts/requirements-litellm-proxy.txt` pinned `litellm[proxy]==1.95.0`,
  which two advisories affect: privilege escalation to proxy admin through
  cross-domain reuse of the salt key (GHSA-7hp6-4w63-5g45, high), and an
  authenticated SSRF that can exfiltrate provider credentials
  (GHSA-3cv6-jpf6-8222, medium). The pin is now 1.100.4, the first release
  patched for the first and past the fix for the second; `fastapi` stays
  at 0.139.2. The proxy is started only by the Anthropic-vs-vLLM
  benchmark, in an ephemeral venv, bound to 127.0.0.1.

## [2.0.0]
 The harness learned to run unattended, to route work across models, and to
show its own work. Six real unattended builds shaped the autonomy engine — and
two features in this release, developer aliases and cap alerts, were built by
it. Policy-driven routing met all 33 of its amended acceptance criteria.
The Harness Studio grew from six pages to twelve. The documentation became a
generated, gated site with a `cct` command in front of it.

### Highlights

- **Policy-driven LLM routing.** Execution profiles, Tier-1 failover, bounded
  Tier-2 delegation with Tier-1 reconciliation, probe-verified recovery and
  failback, calibration gates with a shadow recommender, and Codex as an
  execution backend.
- **Harness Studio.** A session page with real transcript text, a
  trace tree, feedback and lineage; Ask, Graph, Similar, Team, Runs and Guides;
  comparison by harness version; expectations and how they came out.
- **Unattended auto-build, run-tested.** A frozen verification contract
  (coverage, runtime conformance, visual), a cost cap that is discoverable,
  live and raisable mid-run, a reviewer probed at admission through the
  real review path, resume at the review step, and one fallback to the next
  healthy reviewer. Outcomes are recorded in the driver's own words, with the
  human verdict on the resulting PR kept beside them.
- **Documentation and a CLI front door.** A feature catalog with maturity and
  per-adapter support, a published docs site, `cct features`, `cct doctor` and
  `cct config`, a Codespace guided tour, and an experimental `llms.txt`.
- **A team store.** One shared Postgres store, a live registry, cross-developer
  rollups, budgets and runaway detection.

### Breaking changes and upgrade notes

- **The Session Analytics store must be recreated.** The store schema moved
  from version 2 to version 12, and two of those steps (8 and 10) add columns
  to existing tables, which create-if-absent DDL cannot add in place. A store
  created by v1.1.0 is refused at startup with the remedy printed. Before
  upgrading, export anything you need with your v1.1.0 checkout: a session
  whose transcript has since been pruned cannot be re-ingested. Then delete
  the SQLite file, or point `CCT_SA_DB` at a new empty dedicated PostgreSQL
  database. Recreate an existing PostgreSQL database or schema only after
  confirming it contains no unrelated data. Finally run
  `session-analytics ingest --full`. From schema 11 onward, additions are
  additive tables and indexes and land in place.
- **`CCT_SA_DSN` is now `CCT_SA_DB`, and `--dsn` is now `--db`** (#315). The
  old names are still read, so nothing breaks today; new configuration should
  use the new ones.
- **Studio navigation changed.** Dashboard is now **Overview**, Analysis is
  **Analysis pipeline**, and Learn is **Guides**. The Agents page was removed
  (#307). Search was replaced by Ask (#320), then returned as its own page with
  every filter the store can answer and full-text search (#371 A2).
- **`phase_violation` is no longer collected or published** (#300). The label
  was ungrounded; anything reading it will find it absent.
- **The Claude Code plugin's `hooks.json` layout changed** (#363). Hook events
  are nested under `"hooks"`. The previously shipped plugin did not load, so
  there is no working installation to migrate — reinstall it.
- **The README was restructured** (#214): v1.1.0 had 725 lines; v2.0.0 has
  299, with the deep reference moved into guides under `docs/`. Deep links
  into the old README sections no longer resolve.
- **An INCONCLUSIVE review with no blocking finding now stops an unattended
  run for recovery** rather than starting a fix session (#342).
- **The Studio needs Node 20.9 or later** (#382). The patched Next.js
  resolves `sharp` to 0.35.5, which requires it; Node 20.0–20.8 is no longer
  supported.

### Added

#### Session Analytics and the Studio

- **The session page is real (#306, Studio Phase 1)** — open one session and
  read its transcript text, per-turn latency, and three judge-generated
  analyses (Agent Tuning, Prompt Coaching, Efficiency) with turn references
  and configuration diffs. No terminal, no canned strings.
- **Noise-aware metrics (#307, Studio Phase 2)** — a query-time noise filter applied to
  every list and aggregate (probe runs, temp directories,
  too-short sessions) with the exclusion count shown; agent response time as a
  dashboard KPI with its measured n; ten endpoints that had no UI surfaced
  where they answer a question.
- **Guides (#309, Studio Phase 3)** — the project's own documentation in the
  Studio, from a closed docs registry, and every Agent Tuning or Efficiency
  finding links to the page that explains how to fix it.
- **Ask (#320)** — a question about your own sessions, in words, answered by
  the configured judge model through read-only lookups over the store. Every
  lookup is shown so the answer can be checked.
- **Graph (#319, #311)** — pick a session or a project and see what it is
  connected to, with the relationship written on every edge, drill-downs and
  a catalogue of questions. In recorded local runs, `graph --rebuild` took
  67 minutes and 9.2 GB peak memory on a 90k-turn store before the rewrite,
  versus 2.7 seconds and 568 MB on a 96k-turn store afterward. The rewrite
  replaced approximately 271k `MERGE` statements with 18 `COPY FROM` loads.
- **Similar sessions (#285, #287, #293, #318)** — a session embedding
  pipeline, similarity over it, and a Similar tab that runs itself; embedding
  and similarity are pipeline steps with Settings → Embeddings.
- **Benchmark explains itself (#321)** — the page says what a benchmark run
  is, and linking runs to sessions is a pipeline step with a setting rather
  than a CLI command printed on a page.
- **Judge validation (#313)** — a rubric run can be named and repeated over
  the same turns; human labels survive re-ingest; `labels agreement` reports
  per-label agreement with n and Cohen's kappa.
- **Ranked search over archived traces (#65 E10)** — tokenized and ranked,
  replacing substring matching once measured recall showed the need: on a real
  62k-turn archive one query went from 1 result to 27.
- **Predictive analytics and label correlation (#65 E4, E10)** — what
  comparable past sessions actually cost, and historical pass rate; read-only.
- **Per-developer aggregates (#65 E1)** and **phase-process analytics
  (#301)** — per-developer rollups, and descriptive metrics over the Pi
  runtime's recorded workflow: phases seen, movements, oscillations, rework.
- **Trace tree (#371 A1)** — under each turn, its tool calls with their
  results and the time until each result; subagent runs nested under the turn
  that started them.
- **Search and filters (#371 A2)** — every filter the store can answer is
  reachable from the Studio: date range, tag, developer, cost, model, tool,
  label and harness.
- **Feedback as a general record (#371 A3)** — a named, typed judgement on a
  session, a turn or a tool call, with a rationale, a source (human, judge or
  code) and supersession, and a control for it in the Studio.
- **Harness version, stamped and compared (#371 A4)** — a `SessionStart` hook
  records the harness version and commit and digests of the instructions and
  provider configuration, and the CLI version is read from the transcript;
  sessions can then be grouped by any of them and compared on turns, errors,
  priced cost and judge score, each with its coverage. Answers "did the new
  skill change anything".
- **Expectations (#371 A5)** — what an unattended run was required to achieve,
  frozen at admission, and how each requirement came out: `met`, `not_met` or
  `unknown`. An unevaluated requirement is never counted as a failure, and a
  rate is null — never zero — when nothing was evaluated.
- **Session threads (#371 A6)** — which session was resumed from which, proven
  by turn identifiers the transcript preserves and never inferred from timing.
  Forks, joins and ambiguous ends are flagged, not resolved. An empty answer
  states whether lineage was assessable at all before it states that none was
  found.
- **The team store (#174)** — one shared Postgres store every developer's
  ingest writes to; a live registry of who is active and on what; cross-
  developer rollups; a Team tab. Budgets, runaway detection and alerts are
  derived from the rows on every read and never stored, so the audit trail is
  the store itself. Developer aliases fold duplicate identities at read time
  (#331, built unattended).
- **A user cookbook** for Session Analytics (#315), including ports, the judge
  on a LAN host, and troubleshooting.
- **The Analysis pipeline is a selection-first flow.** Pick sessions in the
  Load step (with their native session ids shown), load them, and the judge and
  KPI steps run over exactly that selection — a selection that matches nothing
  loaded is refused, never widened to the whole store. With sessions selected
  the judge is included by default, the turn cap applies per selected session,
  and "Run all" waits until the session listing is known. A judge run that
  labels nothing fails the step with the reason, and a mostly failed run leads
  its message with the failure count, in the failure colour.
- **Agent Tuning is grounded in the session's real harness.** The judge is
  given the names of the project's actual steering and configuration files
  (AGENTS.md, CLAUDE.md, `.claude/…`, `.cursor/…`), a harness stamp, and short
  excerpts of the steering files only, redacted under the stricter of the
  session's recorded mode and the project's current one. Proposed file paths
  are checked against that listed set — a path the inventory does not contain
  is marked as unchecked, not presented as copy-ready.
- **Studio navigation, Settings and session pages.** Two-level navigation with
  section memory; Settings as collapsible, visually distinct groups with each
  probe inside its card; session properties behind a labelled Details button
  beside the title; a sortable session id column; and the off-network judge
  warning beside Run all, with bare hostnames, `.local`/`.lan` names, RFC 1918,
  link-local, CGNAT and IPv6 unique-local/link-local addresses treated as local.
- **Routing shows what the supervisor will actually do.** The page reads the
  registry and validates it through the same constrained validator the
  cooldown supervisor runs, reporting an invalid registry rather than a
  sanitized guess; the Benchmark page explains a run before listing one.

#### Documentation and the `cct` command

- **Feature catalog (#214 Phase 2)** — one source for what the harness offers
  a user, how mature each feature is, which release carries it and how each
  adapter delivers it; validated, and rendered into `docs/features.md`. The
  capability matrix is gated on pull requests.
- **Provider profile schema and a generated configuration reference (#214
  Phase 2.3)** — configuration has a schema where it had none, and one
  generated reference.
- **Documentation site (#214 Phase 4)** — the repository's own docs rendered
  and published to GitHub Pages, with a gate on what the site omits.
- **`cct features`, `cct doctor`, `cct config` (#214 Phase 5)** — the catalog
  on the terminal; whether this machine is ready and what each installed
  adapter says about itself; validate configuration and explain any key — what
  it does, its default, the value in effect, and who owns it.
- **Codespace guided tour, experimental `llms.txt`, and a README demo (#214
  Phase 6)** — a zero-local-setup tour; a Markdown index of the documentation
  for language models; a demo rendered in a container and checked before it
  is drawn.
- **Documentation accuracy gate (#211)** — a drift gate over the documentation
  so a claim that stops being true fails a pull request.
- **Developer cookbook (#265)** — the project's own lifecycle, in self-driven
  and harness-driven modes. **Auto code review cookbook (#347)**, served in
  Guides.

#### Claude Code plugin

- **Skills, agents and commands generated from their sources (#363)** — the
  plugin carried seven hand-copied hook scripts and nothing else, and one copy
  had already drifted. It is now generated. Effort is set in the shipped
  agents' frontmatter.

#### Pi

- **`unattended` profile** — an opt-in profile so a long unattended build does
  not stall on ask-gated prompts, while every deny rule, protected path,
  security floor and sandbox requirement stays intact.
- **Claude settings generated from the shared permission profile** — Claude's
  permission posture comes from the same file Pi imports, closing the
  cross-harness drift.
- **Durable continuity report** and unattended diagnostics — the state a
  resumed or supervised session re-reads.
- **Cooldown-resume supervisor** — a harness-neutral outer loop that keeps a
  long unattended build alive across usage-limit pauses, with no token-limit
  logic embedded in any adapter.
- **`pi-code provenance`** — version, install identity and capability and
  trust posture in one read-only diagnostic.
- **Extension templates and programmatic hook recipes (#179)** — a
  `.pi/extensions/` guardrails starter with deterministic gates.

#### Working agreements

- **Target alignment in agent reviews (#269, #376)** — an always-on rule that
  maps agent-produced work back to the originating goal; a handoff is
  classified `on-target`, `overcomplicated` or `off-target`, and the
  independent reviewer fails material scope or architecture drift.

#### Unattended autonomy

- **Unattended autonomy, run-tested (#190 §12, increment D as the data
  scoped it, and the fixes six real runs demanded)** — Six real
  unattended runs (2026-09-09 → 12) on two small features; the engine
  changed after each. Run surface: the Studio **Runs** tab, `/api/runs`
  and the `runs` CLI read every auto-build ledger on each request —
  outcome in the driver's own words (`landed` / `terminated_policy` /
  none yet, never pass/fail), disposition, rounds, cost against cap with
  the estimated portion distinct, verifier state, policy decisions — and
  keep the one fact a ledger cannot write, the **human verdict** on the
  resulting PR (`auto_build_verdict`: merged unmodified / with fixes /
  rejected), which outlives the ledger (#333); a resumed run shows its
  probe answer, any round-time fallback and its earlier terminations
  (#344/#345). **Reviewer probe at admission** (#334): one small request
  through the real review path must come back with a parseable verdict
  before a build is paid for. **Provider pricing** (#337):
  `price_usd_per_mtok_input/_output` in `providers.toml` make an
  OpenAI-compatible reviewer *measured* — a conservative calculated
  cost at peak cache-miss rates written before the answer is judged;
  missing usage keeps the estimate. **Cap alerts** (#338): a run at 80 %
  / 100 % of its cost or wall-clock cap shows among the Team tab's
  alerts and in `team status|alerts`. **Increment D, scoped from the
  runs, not from §13:** D1 (#339) — a round whose reviewer ran and
  produced no review is retried once with the next healthy provider in
  the subject's `fallback_chain` (gating rounds only; a verdict is
  final; both invocations debited); D2 (#340) — a `terminated_policy`
  run resumes at the review step when the reason is a provider failure,
  a review breaker or an inconclusive review, the phase's build commit
  is still the branch head and the frozen base its ancestor
  (re-admission incl. the probe; every earlier termination kept under a
  dated name). Fixes the runs exposed: the review-runner snapshot copies
  only what git knows about (#327); review state is bound to the
  attempt, phase and base that wrote it (#329); a reasoning model is
  asked for an answer, not a hidden monologue — vLLM's and DeepSeek's
  thinking switches both sent (#330, #339); the summary states intent
  before the push and the outcome after (#332); a provider-error round
  is debited like the invocation it was (#336); artifact commits stage
  and commit only the feature's spec directory, and a termination names
  what the aborted session left uncommitted rather than publishing it
  (#341); an INCONCLUSIVE review with no blocking finding stops for
  review recovery instead of driving a fix session (#342). Deferred
  under the evidence rules, not rejected: §5 bounded progress, §7
  per-phase contract drift, §12 calibrated presets, §13 adjudication
  and builder swap. Decisions recorded: the runtime-conformance
  evaluator's contract lives in `providers.toml`
  (`conformance_command`), so no `spec-conformance` agent file and no
  per-adapter capability declaration were added; per-template coverage
  floors ship as C1's verification presets. Suites: review-loop 127 →
  213, driver 1086 → 1206, session-analytics +`test_auto_build_runs`.

- **Driver-owned visual verification gate (#239, increment C3 of #190
  §6)** — `verification.visual` in `automation.json` (schema-validated,
  closed: `command`, `artifact`, `url`, `timeout_sec`,
  `skip_is_failure`; an operator `required_when_ui_in_scope` is rejected
  by name because UI-in-scope is DERIVED from any `kind: visual` mapping
  in `specs/<feature>/verification.yaml`). **Migration:**
  `verification.conformance.app` MOVED to `verification.app` — the old
  location is refused by name with a migration message, never silently
  ignored — because the one driver-launched application instance is now
  shared by both runtime consumers (conformance evaluator + visual
  harness; `visual.url` must be same-origin with the resolved app
  address). The preflight initialiser freezes the shared `contract.app`
  (interface resolved at freeze) and the visual contract — criteria
  sha-pinned from the spec, command side all-null when unconfigured so
  a visual mapping without a config block PARKS at the gate instead of
  waiving. The landing gate runs the harness in a detached throwaway
  worktree at HEAD under C1's environment discipline (paths rebound,
  cost channel withheld), debits the conservative per-invocation
  estimate IMMEDIATELY after the harness returns and before any
  evidence check (the harness is arbitrary project code: never a
  measured cost, and a run that destroys its own evidence is still
  charged; a refused ledger write disposes `cost_accounting_failed`),
  re-proves containment/freshness/worktree integrity, imports evidence
  into the ledger as a publication, and reads the verdict in a fixed
  order ending in per-criterion `pass|fail|skip|unreached` —
  `unreached` always red, non-zero harness exit always fatal,
  `passed` pinned to the per-criterion detail, and identity with the
  frozen criteria enforced by the same validator as conformance.
  `skip_is_failure` (default TRUE, frozen) makes a degraded or
  mode-less result fail even when it claims `passed: true`; freezing
  `false` is the only landing path for degraded runs, journalled as a
  waiver with every waived criterion marked in
  `verification-results.json`. Failures dispose `visual_gate` on the
  shared commit-bound recovery arm, carrying the critic's critique and
  actionable fixes. The ui-harness runner composes every artifact from
  the driver's request (positional criterion identity, exact
  cardinality, `passed` derived — never asserted — and an agent-scored
  run with a pending request refuses with no artifact rather than
  fabricate verdicts). Driver suite 890 → 1034; new visual-harness
  contract suite (87).

- **Runtime conformance evaluator for autonomous builds (#242, increment
  C2 of #190 §6)** — `verification.conformance` in `automation.json`
  (schema-validated, closed; `required` rejected by name because it is
  DERIVED from `verification.yaml`; http(s) same-origin `app.interface` /
  `ready.url`; integer-second bounds). Admission flips from refusing
  `runtime_conformance` mappings to screening the evaluator: it must
  resolve in providers.toml, DECLARE `conformance_command` (with the
  `{review_request}` placeholder — reviewer health is not conformance
  capability), and pass its healthcheck, which now runs only after
  governance and after the canonical verification capture. The contract
  lifecycle keys on a verification-wide predicate (coverage block OR a
  finalized artifact), and the preflight initialiser freezes the
  deterministic verifier set and the conformance contract — evaluator,
  app, resolved interface, criteria with their `statement_sha` — from ONE
  validated capture shared with admission. The landing verifier gate
  (after coverage, before finalize/push/PR) EXECUTES every frozen
  deterministic verifier, launches and stops the application itself
  (own process group, launch-bound readiness, TERM→KILL teardown proven
  on every exit including signals), invokes the evaluator once through
  its `conformance_command` with a driver-authored request, and accepts
  only an exact identity multiset of the frozen criteria in a single
  fenced JSON block. Evidence lands in `verification-results.json` as
  FR → per-verifier results, written atomically; a mutated checkout
  (tracked or untracked) disposes `git_anomaly` and suppresses the
  termination commit/push; failures dispose `conformance_gate` (sharing
  C1's commit-bound recovery arm) or `provider_unavailable` with
  evaluator-scoped provenance that resume re-checks. Evaluator
  invocations debit the same caps as reviewers through the adapter cost
  channel (measured from the cost file; the conservative estimate applies
  only where estimates are active — always under `unattended`, opt-in for
  attended runs), with a checked ledger write — an unrecorded cost
  disposes `cost_accounting_failed` (park attended / terminate
  unattended), one of the reasons that publish `resumable: false` and
  refuse `--resume` rather than forgive unrecorded spend. Driver suite 673 → 890.

- **Frozen coverage contract for autonomous builds (#222, increment C1 of
  #190)** — `verification.coverage` in `automation.json` (schema-validated;
  `test`/`app`/`visual`/`conformance` rejected by name until their
  increments ship): preset resolution from
  `shared/templates/<preset>/verification-preset.json` with per-key config
  override and sha256 provenance; preflight contract initialiser freezes
  the fully resolved contract (command, parser, artifact, floors,
  `max_regression_pct`, `timeout_sec`, `floor_enforced_at`, captured
  brownfield baseline) into the run ledger behind an atomic per-feature
  init lock, with attempt-scoped rollback on ordinary refusal and
  attempt-private evidence bundles when the canonical ledger cannot be
  claimed; driver coverage gate at `phase`/`landing` reads only the
  in-memory pinned contract (disk drift parks), collects fresh evidence
  in a throwaway worktree at HEAD (FR-5a containment both sides,
  `CCT_PROJECT_DIR`/`CCT_SPECS_DIR` rebound, `OLDPWD` dropped), enforces
  absolute floors plus point-based brownfield regression, fails closed on
  missing metrics, and parks/terminates naming the measured number and
  floor; attended coverage parks are resumable with commit-bound recovery
  (anything past the last reviewed HEAD needs its own review PASS —
  including recovery of failed required-artifact commits), an
  escalation-stack drain with verified progress and corruption/gap-refusing
  scans, and resolve-before-consume `/review-decide` handling; `git
  worktree prune` fires at every throwaway-worktree creation site
  (admission, brownfield capture, and the coverage gate), site-scoped
  under `CCT_ADMISSION_TEST_IN_PLACE=1`, non-fatal and journalled even
  when git fails silently. Driver suite 399 → 620.

- **Unattended admission control + traceability (#193, increment B of
  #190)** — `specs/<feature>/verification.yaml` requirement→verifier
  evidence graph (`shared/schemas/verification.schema.json` contract,
  canonical FR normalizer/hasher in `scripts/lib/verification-common.sh`,
  deterministic draft generator `scripts/generate-verification-draft.sh`);
  `validate-spec.sh --unattended` admission bar (two-way coverage,
  `statement_sha` recomputation against `spec.md`, executable-verifier
  resolution, governance-before-execution ordering, `test.command`
  proven in a throwaway worktree, C-owned checks surfaced as DEFER);
  the driver's increment-A test seam replaced by real admission bound
  to the EFFECTIVE config — an admitted `unattended` run executes for
  the first time, a refusal is an un-admitted exit-1. Review-cost
  measurement moved to the out-of-band `CCT_REVIEW_COST_FILE` adapter
  channel (in-band text envelopes are never measured); capability-
  downgraded runs report their effective state honestly in summary,
  ledger, and triage. Behavior note: ALL `--resume` invocations
  (attended included) now parse every config value from the frozen
  ledger snapshot — the parked-resume arms (caps/pr/merge refreshes)
  are the sanctioned channel for post-freeze edits; other live-file
  edits are ignored on resume by design.

- **Unattended policy core + metering (#191, increment A of #190)** —
  terminal-outcome vocabulary in the auto-build driver (`landed` /
  `terminated_policy` exit 6 / `failed`); terminate-only disposition
  dispatch for the new `unattended` profile (fail-closed at config load
  until increment B ships admission control) with mandatory
  `termination.json` + `triage-report.md` artifacts and journaled
  best-effort commit/push; `automation.json` schema_version 2
  (`shared/schemas/automation.schema.json`) + dedicated jq validator
  gating every run (`origin_gate` locked to terminate in all
  increments); full cost accounting — review rounds emit per-invocation
  cost and debit the same `caps.cost_usd`, with conservative flagged
  estimates for unmetered invocations; `cooldown-supervisor.sh` treats
  exit 6 as terminal (never cooled down or relaunched, including across
  supervisor re-invocations on the same ledger). Attended profiles are
  byte-identical, with one deliberate exception: a reviewer backend that
  genuinely reports measured cost now debits `caps.cost_usd` on every
  profile (previously silently free); estimates stay opt-in for
  attended configs and inactive for v1.

- **The cost cap is discoverable, live, and raisable mid-run (#201)** — a
  run inherited a **$25 default** the README never mentioned, showed no
  spend while in flight, and could not have its cap raised without first
  being parked. Now: a "Cost & safety caps" README section (default, where
  it lives, the `cap_exceeded` park, `--resume` semantics); a per-phase
  line — `[auto-build] phase 1 complete — $4.24 spent of $25.00 cap
  ($20.76 left)` — that names the estimated portion when there is one, so a
  conservative estimate never reads as measured spend; and a phase-gate
  re-read of `caps.cost_usd` from the live config for attended profiles, so
  a raise applies without waiting to be parked (announced on stdout,
  journalled as `cap_updated`, frozen snapshot updated). Deliberately
  narrow: only `caps.cost_usd`, only at phase gates (never mid-phase, so a
  session's budget cannot move under it), only positive values (a `0` is
  ignored rather than zeroing the budget), and never for `unattended` —
  (a LOWER cap is honoured too, and enforced on the spot: the gate
  re-checks immediately, so an over-budget run parks there instead of
  committing and finishing `done`) —
  such a run stays bound to the config it was ADMITTED against (#193), and
  an unaudited mid-run policy change would break that binding.
  **Upgrade note:** the cost cap was silently INERT before the #197/#198
  result-parsing fix — spend evaluated to `0`, so `caps.cost_usd` never
  accrued or triggered. Anyone on an older version was not protected by it.

#### LLM routing

- **Codex execution backend (#109)** — `codex` is now an executable
  backend, not merely an accepted registry name. Routed model AND
  provider are bound (`--model`, `-c model_provider=`), the routed
  identity outranks any ambient override, and preflight checks the
  codex binary rather than falling through to the claude branch.

  Codex speaks JSONL while the supervisor's result boundaries are
  line-anchored plain text, so a codex round keeps TWO views: the raw
  JSONL drives failure classification and the usage-limit scan (a rate
  limit appears in an error event, never in the agent message), and a
  decoded text view drives verdict parsing and the operator transcript.
  Both are scrubbed; neither replaces the other. Codex stderr is kept
  out of the parsed stream entirely — this repo captured live that its
  prompt echo can forge a verdict — and is scrubbed, attached to the
  attempt transcript, and cleaned via the single EXIT handler.

  Result normalization requires exit 0, a completed turn, no error
  event, and a thread identity before reporting success; a refused cost
  debit disposes as `cost_accounting_failed` like every other call
  site. Recorded deviation and known limitations in
  `specs/routing-codex-backend/plan.md`.

- **Calibration gates + shadow kNN recommender (#266, E3 of #109)** —
  the #109 §12 promotion conditions made executable as five gates
  (`telemetry_complete`, `labeled_volume`, `heldout_evaluated`,
  `false_downgrade`, `floors_authoritative`), each reporting
  pass / fail / insufficient_data with its measured value, its
  operator-declared threshold, and *addressable* evidence locators the
  Studio opens through the existing read-only surfaces; the overall
  verdict is `calibrated` only when every gate passes, and nothing acts
  on it. Reports bind to `corpus_id` + `policy_id` (the full evaluation
  policy, including both policy-source digests), and either mismatch
  makes a report stale — stale satisfies no gate and renders as void,
  not merely old. Adds a deterministic similarity (kNN) recommender
  served **beside** the E2 dominance recommendation: pre-routing
  features only (the *declared* trial count, never the observed record
  count), refusal instead of imputation, current-policy filtering
  before ranking, conservative ties, and full neighbour provenance that
  resolves across sets. Held-out evaluation is leave-one-task-out
  through the same recommender the API serves; the false-downgrade
  denominator counts judged recommendations only, with refusals,
  tier-unresolved predictions, and unevaluable examples each reported
  separately so none dilutes the rate, and the safety baseline is the
  *highest* tier the chain engaged. Eligibility mirrors the production
  selector — the effective policy composed as `rc_effective` composes
  it, filtered by role and route class as `rt_select` filters it — so a
  suggestion is admissible only if the router could have selected that
  profile for a task of that route class. Shadow-only by construction
  and proven: no production routing script can name a calibration
  symbol, the production config reader knows none of the new keys, and
  every write lands under the analytics-owned calibration root. E1
  gains two optional labeled artifacts (`task-descriptors.json`,
  `profile-policy.json`) derived at publication; pre-addition sets load
  as unlabeled. A new `session-analytics calibrate` command is the
  supported way to produce the held-out evaluation report the gates
  read — without it three of the five gates are structurally
  unreachable — and its write is isolation-checked before any byte:
  the calibration root may not overlap a routing-evidence root in
  either direction, compared resolved so a symlink or `..` cannot walk
  around it. `agreement` is rendered beside the five verdicts
  because no gate consumes it and it is the only figure separating a
  useful recommender from a safe-but-inert one.

- **Shadow-mode routing analysis (#261, E2 of #109)** — session
  analytics consumes E1's published evidence sets read-only and
  derives per-task shadow recommendations, served through the
  analytics API and a Studio **Routing** tab. The recommendation
  contract: a closed outcome trichotomy (`switch_profile` only under
  positive two-axis dominance AND the availability guard — the
  suggested profile must appear admissible in the router's own
  durable candidate evidence; `no_change_recommended` means the
  evidence *concluded*; `insufficient_data` means it *cannot
  conclude* and is never collapsed into no-change), a confidence
  grade carrying its complete basis (trials, per-trial two-axis
  agreement, component mask, unevaluated trials, insufficiency refs)
  that the serving gate re-derives whole from canonical evidence, and
  figure provenance for the recommendation quality/cost figures and
  their deltas (decision 9: direct figures name their exact artifact
  pointer, deltas name both operands, one identity-bound resolver
  validates and recomputes before serving; confidence statistics
  carry no pointers — their gate is the recomputation above). E1 gains the set-atomic publication entrypoint
  (`publish_evidence_set`): stage → validate with the consumer's own
  loader → one atomic rename, with referenced evidence files scrubbed
  at publication and the manifest hashing the scrubbed bytes, the
  manifest bound to exactly the records' canonical reference set, and
  execution-proven per-leg identity. Every evidence locator is
  followable through a closed read-only artifact surface; invalid
  sets surface with sanitized closed codes, never skipped; configured
  roots and server-side set paths are never serialized (sets are
  addressed by opaque content id, home-prefixed paths collapse at
  write time). **Shadow-only by construction** (plan
  decision 11, inherited from E1's decision 10): no key the router
  reads, no policy surface, no code path that changes a routing
  decision — routing shell suites pass unmodified at their pins and
  the diff guard holds — and learned/kNN routing remains out until
  #109's explicit calibration gates are met. See
  `scripts/session_analytics/README.md` § Routing evidence.

- **Routing-quality measurement substrate (#260, E1 of #109)** — the
  hybrid routing benchmark scenario driven through the UNMODIFIED
  production supervisor and tick CLI, with the #109 §12 arc proven
  per trial from harvested routing-run records alone. A `cct_router`
  figure is never emitted uncontrolled: the report requires
  `always_best`, `always_cheapest`, and `oracle` control arms
  (optional `oracle_budget`), selected from an exhaustive
  `task × profile × trial` outcome matrix bound to a five-component
  reuse fingerprint the router evidence must match before any
  comparative figure exists. `quality_fn: v1` (fixed weights, one
  global selection-independent component mask, renormalization, Q
  withheld on a missing primary outcome) is reported beside the full
  #109 metric vector — no AIQ scalar. Insufficiency is first-class
  and contagious: unpriced or unreconciled evidence is never rendered
  as zero (unreconciled delegation surfaces as insufficiency in the
  arm's sequence-dependent rows, which sit outside `quality_fn`), the
  Pareto frontier is withheld whole on any Q or cost-basis violation
  rather than partially drawn, and an insufficient control refuses
  the report.
  Evidence persists only through a write-time redaction gate —
  literal runtime credential values (resolved from the executed
  registry's `credential_env` references, never by enumerating the
  environment) scrubbed before pattern-based defense in depth, with a
  measurement-view guard proving redaction can never alter
  fingerprints or measurement semantics — into canonical,
  byte-reproducible artifacts. Measurement-only by construction
  (plan decision 10): no runtime routing authority, enforced by an
  executable diff guard over the production routing files. See
  `benchmarks/README.md` § Routing-quality evaluation.

- **Probe-verified routing recovery + failback (#257, increment D of
  #109)** — the seven-state circuit store now has durable probe
  schedules and a verified exit from cooldown/auth-disabled states;
  D-managed cooldowns become `probe_due`, never silently selectable
  on time alone. Ships real bounded inference/tool canaries with
  pre-launch accounting reservation, secret scrubbing, closed honest
  outcomes, provider-reset/Retry-After/rate-limit/backoff timing, and
  abandoned-probe reconciliation; whitespace-normalized, parsed
  run-specific success evidence that cannot be satisfied by echoed
  prompts or discarded by non-JSON notices; live-supervisor recovery
  without requiring cron; globally locked, cron-idempotent
  `cct routing tick --due --once [--wake]`; fixed structured wake
  reconstruction using code-owned default authority under a per-park
  generation claim (non-default grants require manual resume), live run locks, and
  durable startup acknowledgement; boundary-only preferred-profile
  failback with independent preferred-health and active-tenure dwell;
  reconcile-on-recovery through increment C before the switch; and
  explicit `cct routing enable <profile-id>` as the sole
  auth-disabled exit. Registry policy promotes `failback`,
  `healthy_probes_required`, and `minimum_profile_dwell_sec`;
  repository `routing.recovery` remains restriction-only with
  `wake_enabled` and `auto_failback_enabled`. `degraded`, timer
  generators, attended wake, and `max_switches_per_task` remain
  deliberately deferred.

- **Tier-2 bounded delegation + reconciliation (#254, increment C of
  #109)** — deliberate cost/capability routing: send explicitly
  bounded tasks to a cheaper or local Tier-2 model BY POLICY, even
  while Tier-1 is healthy, and make the work authoritative only
  through Tier-1 reconciliation. COMPATIBILITY FIRST: everything is
  opt-in behind `--routing` plus the new per-packet flags; without
  them the supervisor, driver, selector, and ledgers are unchanged
  (legacy suite 37/0 and increment-B suite 186/0 pass unmodified,
  modulo two disclosed source-count pin bumps). The rule is
  load-bearing everywhere: Tier-2 is delegated bounded work, never
  another unrestricted failover target. Ships: the constrained
  `routing-tasks.yaml` metadata artifact with a nine-category
  structural safety floor (admission + packet build; glob authority
  by intersection; a per-path authority predicate that covers files
  not yet existing); immutable content-addressed packets whose
  verifier commands are verbatim, grammar-constrained, and
  byte-equivalent from record to execution (LF/CR/NUL refused at the
  pre-decode transport boundary); `--delegate` bounded execution in
  a dedicated worktree with driver-owned scope/budget/verifier
  verdicts, bounded repair, three named thrash reasons, and
  full-digest crash-safe recovery; `verified_provisional` ledger
  state that satisfies NO completion gate; `--reconcile` — a
  crash-safe promotion boundary (judgment in a disposable copy;
  canonical provisional state immutable until a committed verdict)
  with fail-closed reviewer independence and driver re-verification
  of every acceptance; the `routing.tier2.delegation_enabled` repo
  restriction (promoted refused→implemented→behaviorally-tested;
  `recovery` stays refused until increment D); and task-addressed
  `cct routing explain --feature --task` rendering effective
  candidate legality (increment A's recorded deviation resolved).
  Suite growth: new `tests/test-routing-delegation.sh` (171) and
  `tests/test-routing-packet.sh` (99); `test-routing-tasks.sh` 154;
  automation-config 181 → 186.

- **Tier-1 LLM failover (#251, increment B of #109)** — the cooldown
  supervisor gains an EXPLICIT opt-in `--routing` mode (without the
  flag, behavior is byte-identical — proven by the untouched legacy
  suite); a supervised build now CONTINUES on the next eligible
  Tier-1 profile when its provider becomes unavailable. Every failed
  attempt is classified through increment A's frozen nine-cause
  taxonomy and acted on by a TOTAL normative table with
  epoch-anchored, replay-deterministic deadlines: quota exhaustion
  cools the whole quota pool to the provider reset (bounded fallback
  when reset evidence is absent); rate limiting retries the same
  profile exactly once; auth disables one profile; request-local
  causes stay request-local; denied/unknown fail closed and are
  never rerouted around. Selection is a deterministic total order
  (tier → priority → profile id) over the effective policy, journaled
  per candidate, tier1-only (Tier-2 is increment C). Crash safety is
  a frozen five-step ordering of durable artifacts with TWO
  independent attempt-id idempotency domains (circuit state +
  control budgets); indeterminate attempts are never replayed and
  never assumed failed; a valid result without its checkpoint applies
  the RECORDED decision without relaunching, bound to the persisted
  identity under a versioned closed envelope. No session crosses
  profiles; credential values live only in child environments and
  child output is secret-scrubbed before persistence. Model identity
  is tri-state (verified / fail-closed mismatch / explicitly
  unverified). Reviewer independence is re-evaluated at every launch
  with provider identity as the primary signal and one closed
  journal tri-state; the active builder identity lands in the run
  ledger (`routing_identity`, present only when routed) and the
  peer-review request. New suite `tests/test-routing-failover.sh`
  (186); driver suite 1034 → 1037. The codex execution adapter and
  probes/recovery (`routing tick`) remain later increments.

- **Execution-profile routing foundation (#248, increment A of #109)**
  — the DECLARATIVE layer for policy-driven tiered LLM routing;
  deliberately inert at runtime (no build is routed, no provider
  invoked, no state written; driver, cooldown supervisor, and reviewer
  `providers.toml` untouched — absence of the registry changes
  nothing). Ships: the user-level registry
  `~/.code-copilot-team/routing.toml` (a constrained TOML dialect —
  unsupported constructs rejected by name, never approximated;
  `schema_version = 1` required; closed profile shape over the
  backend/provider/model/tier/priority/quota-pool vocabulary; tiers
  CLOSED at `tier1|tier2`; credential/endpoint REFERENCES only, with
  value-shaped secrets refused as defense in depth; `[policy]` accepts
  only what A consumes — behavior-bearing keys refused until their
  increment ships); the trust-asymmetric `automation.json` `routing`
  block (restriction-only by construction: profile/credential/
  endpoint/identity/capability definition refused by name, `tier2`/
  `recovery` refused until shipped); the effective-policy merge
  proving `effective_candidates(user, repo) ⊆ candidates(user)` over
  canonical collision-free executable-identity tuples (roles are a
  set; both-layers-enable; disabled ⇒ empty; unknown repo ids and
  route classes are named violations); the normalized backend-result
  contract (`shared/schemas/routing-result.schema.json`: cause
  taxonomy `quota_exhausted | rate_limited | unavailable | transport
  | auth | invalid_request | denied | execution | unknown`,
  bidirectional success/failure invariant, classifier with explicit
  precedence over a captured real-output corpus — HTTP status alone
  never determines cause, `denied` needs an affirmative policy
  signal, `unknown` fails closed); and the read-only `cct routing
  validate | status | explain` commands (T3 validation before
  composition; purity proven under a network shim; credential
  PRESENCE only, `set` = non-empty). **Increment B owns cause→action
  and all runtime failover behavior** — nothing in A selects,
  probes, or executes. New suite `tests/test-routing-config.sh`
  (157); automation-config 161 → 181.

### Fixed

- **Text on light surfaces is readable (#387)** — the hint shown when the
  API cannot be reached measured 2.53:1, and four `<code>` chips declared
  no colour at all and inherited whatever surrounded them, as low as
  4.34:1. Each now carries its own, measured rather than inferred: the
  earlier sweep replaced one Tailwind token, which cleared the floor on
  white but not on every surface.
- **The Sessions list says how long it is (#383)** — the page showed 50
  sessions and never said there were more. `/api/sessions` takes `offset` and
  returns `total`; the page shows "Showing a–b of n" with previous and next.
- **A long session can be read (#383)** — a session of 8,775 turns was drawn
  at once, 114,652 DOM nodes. The timeline draws 100 top-level turns a page,
  and a `#turn-N` link opens the page that holds the turn.
- **The current tab is marked (#383)** — highlighted, with
  `aria-current="page"`.
- **Explanatory text is readable (#383)** — notes, denominators and empty
  states were 2.56:1 on white; they are now 4.76:1.
- **Routing packets bind to the schema's verifier kind (#109)** —
  `routing-packet.sh` and `routing-tasks.sh` selected verifiers by matching a
  record's kind against the string `test`, which is a field name and never a
  kind. Every schema-conformant `verification.yaml` was refused, so no Tier-2
  delegation packet could be built for a real feature. The suites were green
  because their fixtures emitted the same non-schema kind; they now bind to
  the schema's closed vocabulary.
- **Embeddings offer only models that can embed (#322)** — and a chat model
  chosen by mistake is named as the cause.
- **`AGENTS.md` budget comes from the adapter's installed cap (#296)** — with
  the headroom visible.
- **Cost coverage counts only price-eligible turns (#65 E1)** — and a load
  failure is no longer hidden.
- **Codex's provider is recorded as unestablished rather than guessed
  (#281)**.
- **A crash-parked review breaker is recoverable by supported commands
  (#233)**.
- **pytest stays out of the polyglot fixture tree (#268)**.

- **Review runner: read-only directories no longer poison verdicts** — the
  snapshot sandbox is built with tar (deferred directory modes, `.git`
  excluded at source) instead of `cp -R`, snapshot setup failures map to
  RUNNER_ERROR instead of a `set -e` exit 1 that read as a FAIL verdict,
  and cleanup never decides the exit code.

- **Auto-build sessions: prompts on stdin, not argv (#234)** — a fix
  prompt carrying a large findings file exceeded ARG_MAX and died E2BIG
  before the session started; both the claude and pi backends now pass
  the prompt on stdin, and fix prompts drop the reviewer's `raw_output`
  transcript (the findings file retains it).

- **The `max_rounds` breaker is no longer a dead end (#227)** — three
  defects together made it terminal. (1) Round numbering is deliberately
  monotonic, so a CUMULATIVE ceiling made `/review-decide retry`
  structurally impossible: with `current_round=5` and `max_rounds=5` the
  next round was already over the limit and the breaker re-tripped before
  the reviewer ran. The budget is now per ATTEMPT, anchored by the runner
  itself rather than by the slash command, so retry gets a fresh budget
  while numbering stays monotonic. (2) `review.max_rounds` shipped in the
  template but was never read — the driver only set `CCT_REVIEW_MAX_ROUNDS`
  for the advisory pass, so the gating loop always used the built-in 5 and
  raising it in `automation.json` did nothing (the same class as #205's
  `loop_timeout_sec`); it is now read and passed through, env still
  overriding. (3) Finding ids hash the description, so a reviewer that
  reworded produced fresh ids every round, `consecutive_fixed` never
  incremented, and the stale-finding breaker never fired — the loop read N
  "new" findings instead of one stuck reviewer. Staleness is now bucketed
  by `(file, category)`, which ignores prose; finding ids are unchanged
  because dispositions are keyed by them.
- **The benchmark's LiteLLM proxy dependencies are pinned (#220)** — the
  Anthropic-vs-vLLM benchmark installed an unconstrained
  `litellm[proxy]>=1.50` into a fresh venv on every run. litellm's own
  `proxy` extra allows `fastapi<1.0,>=0.136.3`, and fastapi 0.141.1 removed
  `get_flat_dependant`, which litellm imports at module scope — so the proxy
  crashed at startup (`ImportError: cannot import name 'get_flat_dependant'`,
  then `No module named 'proxy_server'`) and a previously working benchmark
  broke with no CCT change. Verified in clean venvs: fastapi 0.141.1
  reproduces the crash, 0.139.2 imports fine. Pins now live in
  `scripts/requirements-litellm-proxy.txt` with the reason and the upgrade
  procedure beside them; `pip check` runs right after provisioning so a
  conflicting resolution fails where the message names packages; every proxy
  failure path reports the resolved python/litellm/fastapi versions; and
  `tests/test-litellm-proxy-deps.sh` guards the pins in CI, with `--online`
  provisioning a real clean venv as the acceptance test.
- **`setup.sh --playwright` is no longer silently ignored (#212)** — the root
  parser's `*)` branch assigned unknown arguments to `PROJECT_DIR`, so the
  flag became a phantom project directory and the Claude adapter was invoked
  without it, while two docs told users the command installs the Playwright
  MCP server. Worse than a rejection: users believed it was installed. The
  flag is now forwarded to the claude-code adapter, exits nonzero with a
  pointer to the adapter when the resolved tool set cannot carry it — or
  when no tools are detected at all, which is the docs' own bare
  `setup.sh --playwright` and used to exit 0 saying "No tools detected" —
  and appears in `--help`. `--playwright` with `--sync` or `--memkernel` is
  rejected at the wrapper with the adapter's own wording, instead of
  regenerating everything and only then failing downstream. The class defect is fixed with
  it: anything starting with `-` is a flag by definition and exits nonzero
  naming itself, so a misspelled tool flag can no longer run a different
  installation than the one asked for. A positional project dir is
  unchanged.
- **The driver's wall-clock cap no longer bills parked time either (#210)**
  — #205 fixed the review-loop clock; the driver's own guard had the
  identical defect. `totals.started_epoch` was reset only on the
  `cap_exceeded` resume path, so resuming from `review_breaker`,
  `git_anomaly`, `provider_unavailable`, `test_failure` or `origin_gate`
  inherited the original start time and billed the human's turnaround
  against `caps.wall_clock_sec`. A real run was killed at **17886s of
  14400s** having done ~25 minutes of actual work. The reset now lives in
  the common resume path alongside the review-loop reset, so both guards
  restart together and cannot drift apart again; `cap_exceeded` resume
  behaviour is unchanged. Semantics are per-attempt, matching the review
  loop post-#207. Both resets live in one helper (`reset_run_clocks`) called
  from every successful resume path — including the `milestone-paused` arm,
  which bypasses `resume_parked()` entirely and therefore still billed a
  human's sign-off wait until it was wired in.
- **A verbose reviewer no longer destroys the findings file (#209)** — the
  reviewer's entire output travelled as a `jq --arg`, so a verbose reviewer
  (codex echoes the prompt plus its reasoning, captured with `2>&1`) blew
  past `ARG_MAX`; jq died with "Argument list too long" and, because the
  call sat inside a heredoc command substitution with no exit check, the
  findings file was written as an **empty 1-byte file** while the console
  still reported `findings written` and `Verdict: FAIL (blocking: 2)`. A
  real review with blocking findings was destroyed silently, and the fix
  session was then composed from nothing — the #204 phantom-findings shape
  from a new cause. The output now travels by file (`--rawfile`), jq writes
  to a temp file whose exit status is checked and whose result must parse
  before it is moved into place (a failure is a loud exit, never a
  plausible-looking artifact), and the driver refuses to compose a fix
  prompt from a findings file that is missing, empty, or not a JSON object —
  parking with a reason that names the file instead of dispatching a no-op
  fix session that would later park as `git_anomaly`.
- **The review loop's clock no longer bills time spent parked (#205)** —
  three defects from one real run. (1) `loop_start` was set when review
  state was initialised and carried verbatim through every round, so the
  900s wall-clock counted the time a run sat **parked waiting for a
  human**. Parking exists to invite that intervention, and every park
  reason needs an action taking longer than 15 minutes, so resuming
  tripped the breaker **instantly** — zero review rounds ran, and the
  human had to run `/review-decide retry` just to clear a timer that had
  measured their own thinking time. The clock now restarts on a
  successful resume, mirroring the driver's own guard. (2) Two producers
  wrote `breaker-tripped.json` with two key names — the runner `breaker`,
  the driver `breaker_type` — and the driver read only the latter, so
  **every** runner breaker was reported as `'unknown'` while the file
  plainly said `"timeout"`; it now reads either, which also fixes files
  already on disk. (3) The loop wall-clock is now configurable as
  `review.loop_timeout_sec` in `automation.json` (default 900) instead of
  env-only, with a non-numeric value falling back rather than being
  evaluated as `0` and tripping on the first round. Note
  `review.round_timeout_sec` is a different knob and remains inert —
  documented rather than silently rewired.
- **A broken reviewer is no longer reported as a review verdict (#204)** —
  a non-zero reviewer process exit means the reviewer never ran, but it
  was mapped onto `FAIL`, the same vocabulary as a genuine rejection. The
  driver could not tell "reviewer is broken" from "your code has
  problems": it spawned fix sessions against **zero findings**, made
  unplanned commits, burned rounds and money, and parked as a misleading
  `git_anomaly`. Observed on a real run: 2 wasted rounds, 2 fix sessions,
  1 unplanned commit, ~$4 of a $6.76 budget, because codex exited on a
  one-line usage error. Now the verdict is `INCONCLUSIVE` (fail-closed),
  `findings-round-N.json` records `provider_error` with the exit code and
  message, and the round exits **3** — parked by the driver as
  `provider_unavailable`, naming the provider and its error, with no fix
  session and no burned round. A reviewer *timeout* (124/143) was the same
  class and previously exited 1; it now exits 3 too. A failed invocation
  is also no longer charged the conservative unmetered estimate (the
  observed run was billed `$2.0 estimated` for a reviewer that never ran);
  genuinely measured cost is still debited. A real review that fails the
  code still exits 1 and records no `provider_error`. Every provider
  failure — including one that produces NO output, and including a
  timeout — writes the findings artifact before exiting, because the
  driver reads the provider, exit code and message out of it.
- **A provider's echoed prompt is no longer parsed as its review (#200)**
  — providers are captured with `2>&1`, and a CLI that echoes its prompt
  (codex exec does) fed the request's own `### Verdict` section and its
  literal `FINDING|<severity>|...` format line back into the parser. The
  round runner took the FIRST `### Verdict` block, so the echoed
  instruction "State exactly one of: PASS, FAIL, or INCONCLUSIVE" became
  the verdict — PASS. The blocking-severity override masked this whenever
  a `blocking` finding was parsed, so the escape window was a review that
  fails on non-blocking grounds: reproduced end-to-end, a model verdict of
  FAIL with warning-only findings produced a **successful** round. The
  echoed format line also recorded a phantom finding with severity
  `<severity>` (stable id, so it polluted the stale-findings breaker), and
  the duplicated real findings made `jq --argjson` receive a multi-line
  `first_seen_round`, crashing the runner with exit 2 — the code its own
  header documents as BREAKER_TRIPPED — leaving no findings file and no
  breaker file. Now: a verdict is a bare `PASS`/`FAIL`/`INCONCLUSIVE`
  alone on the line after a line holding only `### Verdict`, parsed by one
  shared implementation (`scripts/lib/review-verdict.sh`) for both
  runners; placeholder findings are rejected by shape (not by a severity
  allow-list, which would silently drop misspelled real findings);
  findings are deduplicated by id; and the blocking override is kept as
  defence in depth.
  Crucially, **both requests now describe the verdict shape in prose and
  never instantiate it**. Ordering across the merged `2>&1` stream is not
  a contract — an echoed request can land after the answer as easily as
  before it — so "take the first block" and "take the last block" are
  equally unsound. A request that is parseable at all is a forged verdict
  waiting for buffering to change. The regression that pins this is a
  provider whose entire output is the real request echoed verbatim: it can
  only ever be INCONCLUSIVE.
  **Behaviour change:** a review with no `### Verdict` section is now
  INCONCLUSIVE instead of matching the bare word `PASS` anywhere in the
  output ("the tests pass", "password"). `scripts/peer-review-runner.sh`
  had only that bare-word match and its own request contains the string
  "A verdict: PASS, FAIL, or INCONCLUSIVE", so a prompt-echoing provider
  verdicted PASS unconditionally on an artifact the driver hard-gates on;
  it now requests an explicit `### Verdict` section and parses it the same
  way. Peer reviewers that never emitted such a section will report
  INCONCLUSIVE until they do — a failed gate, never a silent pass.
- **The shipped Codex reviewer command actually runs (#199)** — the
  provider template (and the README block users copy from) configured
  codex with `--quiet --prompt-file`, flags that no longer exist, so
  every codex review round failed on an unknown flag. Replaced with
  `codex exec --color never -s read-only --skip-git-repo-check -
  < {review_request} 2>/dev/null`, chosen from a recorded capture of
  codex-cli 0.147.0 (`specs/codex-provider-command/verification/`), not
  from `--help`. Two things only execution revealed: the runner strips
  `.git` from its snapshot sandbox and codex refuses to start outside a
  git repo, and codex echoes the whole prompt to stderr — which the
  runner merges via `2>&1`, making the echoed "State exactly one of:
  PASS, FAIL, or INCONCLUSIVE" the first `^### Verdict` block. Captured
  live: a review the model returned **FAIL** parsed as **PASS**, with a
  phantom finding from the echoed template line. The template had no
  test coverage at all; it now has guards for each flag and for
  `{review_request}` across every shipped `cli` provider.
- **Successful build sessions no longer park (#197)** — the driver
  parsed `claude -p --output-format json` as a single result object,
  but the current CLI emits a JSON array of messages (result = the
  `type=="result"` element): `.subtype` on the array read "unknown" and
  parked every succeeded phase, cost read 0 (caps never accrued), and
  `session_id` read empty (breaking `--resume` chaining). Both session
  backends now slurp-normalize all three real shapes — the claude
  message array, pi's JSON-LINES stream, and the legacy object — via
  `session_result_obj()`;
  the test suite's mock CLI emits the array shape by default so every
  driver path is exercised against the real output, with legacy-object,
  344-element captured-scale, and resume-chaining regressions. The same
  normalization is folded onto the review runner's `CCT_REVIEW_COST_FILE`
  reader, which a cli provider may legitimately point at a whole CLI
  result: a stream carrying more than one cost-bearing document used to
  yield a multi-line cost that blanked the cost state and wrote
  `findings-round-N.json` as a 1-byte file (still passing downstream
  `-f` checks) — reproduced driving the driver to exit 6. Unlike the
  driver, the cost reader keeps NO tail fallback: that channel is a
  trust boundary where a promoted non-result document would forge a
  measurement and suppress the conservative estimate.
- **Autonomous builds run through the branded launcher (#195)** — the
  auto-build driver's Claude backend defaulted to the generic `claude`
  binary while the PI backend correctly used `pi-code`, so unattended
  sessions skipped the launcher's config (BUN_OPTIONS ipv4-first fix,
  project permission tier/hooks, transcript logging). `CCT_CLAUDE_BIN`
  now defaults to `claude-code`; the launcher gained a headless
  passthrough (`-p`/`--print`/`--version` forward verbatim to `claude`
  — no cmux/tmux, the prompt is never treated as a path) and a branded
  autonomous entry, `claude-code build <feature-id> [driver args]`, so
  no-human-in-loop intent never needs
  `--dangerously-skip-permissions`. `pi-code` is unchanged.

### Security

- **Studio dependency advisories cleared (#382, #385)** — all 20 open
  Dependabot advisories were in `studio/package-lock.json`, two of them
  critical: unauthenticated remote code execution in Next.js
  (GHSA-2xp9-vwfh-vxw4, GHSA-p293-qw3h-jr36). Two further advisories then
  reached the runtime tree and were cleared in turn: cache poisoning of
  SSG/ISR pages (GHSA-4jqv-mc3x-m676, GHSA-mcj8-r9mp-w47p) and an
  event-loop denial of service in `source-map-js` (GHSA-68fv-2mgg-jv7q).
  `next` moves 15.5.20 → 15.5.28, the `postcss` pin 8.5.10 → 8.5.23, and
  `source-map-js` is pinned to 1.2.2. No advisory reaches a runtime
  dependency. The remaining build-time advisories are the Tailwind 3
  toolchain, whose only fix is a breaking major; they take their input
  from the repository's own config and stylesheets, never from a request.
- **The connection probe never writes to its target (CodeQL 14)** — the
  Settings "Test Connection" endpoint takes a caller-supplied database
  address, and probing an unrelated SQLite database added the full schema to
  it. The probe now opens read-only.
- **Route failures are curated, not leaked (CodeQL 21–23)** — three
  routing-calibration routes let exceptions reach the caller with their stack
  traces.
- **Environment scrubbing at the spawn boundaries (#173)** — name-based
  scrubbing wherever the harness spawns a child process.

## [1.1.0]

Pi adopted as a first-class **enforced** coding-agent harness alongside Claude
Code, with honest capability reporting throughout.

### Added

- **Launcher & install** — `pi-code` launcher (upstream-`pi` resolution,
  version gate ≥ 0.79.0, recursion guard, `--no-cct`/`--profile`/`--project`/`--`
  passthrough); `scripts/setup.sh --pi`; advisory `pi install …@<tag>`.
- **Config & profiles** — layered TOML config (defaults < profile < global <
  trusted project < project-local < env < cli < session), fail-closed trust
  gating (FR-004a), monotonic security floor (P7), 8 built-in profiles, and
  `pi-code doctor`/`config`/`config explain`/`features`/`export`/`resources`.
- **Skills, prompts, always-context** — generated from `shared/`; command→prompt
  conversion; always-on context bundle.
- **Enforced workflow** — SDD risk classification + phase state machine;
  lifecycle-event schema with honest `degraded`/`unsupported` reporting; the
  allow/ask/deny permission engine with deterministic headless resolution;
  protected paths + protected operations; peer review + verification gates.
- **Agents (Slice D)** — neutral agent manifests + Claude-agent importer;
  out-of-process subagent child-session runner (model/thinking/tools/isolation/
  timeout/cancel enforced); worktree manager (isolation, ownership-conflict
  detection, tamper-safe ledger, safe cleanup); worker verification + redacted
  analytics correlation; team controller (identities, single-claimant ledger,
  plan approval, controlled shutdown) + team status/synthesis/recovery.
- **Durability (Slice E)** — session-state checkpoint/recovery, memory promotion
  with secret controls, MCP provider, sandbox detection + fail-closed gate,
  auto-build Pi backend.
- **Release & docs** — Pi analytics adapter → neutral CCT format; generated
  capability compatibility matrix (`shared/capabilities/COMPATIBILITY.md`);
  security battery + cross-adapter contract; quickstart / configuration /
  security-model / migration / extension-development guides;
  `specs/pi-harness-adoption/lessons-learned.md`; CycloneDX SBOM
  (`adapters/pi/sbom.cdx.json`), checksums, and this changelog.

### Security

- Fail-closed defaults throughout: unknown trust → untrusted; unresolved
  required gate → block; required sandbox absent → block. Secret redaction
  before persistence across memory, analytics, and team messages. Tamper-safe
  ledgers reconcile their invariants on load.

### Notes — honestly degraded (not faked)

Pi lacks some native primitives; these are reported `degraded`/`unsupported` in
the capability registry, never as a fake pass: no observable Stop/compaction
event (verification/session-state gates fire at explicit CCT actions), the
runtime cannot itself create a sandbox (detects + rejects), and teams have no
live transport/UI. See `shared/capabilities/COMPATIBILITY.md`.
