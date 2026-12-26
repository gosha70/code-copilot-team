---
feature_id: driver-known-defects
spec_mode: full
status: approved
date: 2026-12-26
issue: none
origin:
  transcripts:
    - specs/driver-known-defects/origin/2026-12-26-owner-instruction.md
---

# Spec: five known defects of the auto-build driver, its supervisor, the harness probe and the review instructions

There is no GitHub issue. The origin is the owner's answer of 2026-12-26
("Yes fix them") to a list of small known defects, kept verbatim in
`origin/2026-12-26-owner-instruction.md`. The defects were disclosed as left
open in pull requests #647, #648 and #651. The pull request closes no issue.

This bundle covers the driver half of that list. The Session Analytics item
of the same list is another group's pull request and is not touched here.

The five are independent repairs. None changes a design:

| Part | Where | The defect |
|---|---|---|
| A | `scripts/cooldown-supervisor.sh`, routed mode | a stop for a person is read as a provider failure when its text holds a provider word |
| B | `scripts/cooldown-supervisor.sh`, the packet scope check | names git quotes are refused; a rename hides the path it removes; a listing that fails checks nothing |
| C | `scripts/auto-build-loop.sh`, the recovery review's record | the record of a review a person accepted is a copy of an earlier PASS |
| D | `scripts/harness-probe.sh`, the export of a commit | a pipe between `git archive` and `tar`; a failure does not name its step |
| E | `shared/skills/review-loop/SKILL.md` and one guide | they say the review snapshot is made with `cp -R` |

## What was reproduced (2026-12-26, master `19ed7b1`, macOS, bash 3.2)

Everything below was run from copies of this tree outside every worktree,
with stand-in drivers, sessions, reviewers and evaluation programs. No model
was called.

**Part A.** The supervisor with `--routing --profile advisory`, beside the
stand-in driver of `tests/test-cooldown-supervisor.sh`, one profile `alpha` in
pool `poolA`:

| The driver's stop | On master |
|---|---|
| exit 4, `incomplete_phase`, the detail quotes "the rate limit value is not specified" | class `rate_limited`: waits, launches the driver again |
| exit 4, `incomplete_phase`, quotes "the fixture timed out handling" | class `transport`: waits, launches again |
| exit 4, `review_breaker`, quotes "an unauthorized caller reaches the handler" | class `auth`: profile `alpha` is written **disabled** in the routing state |
| exit 4, `incomplete_phase`, quotes "usage limit reached" | class `quota_exhausted`: pool `poolA` is put in a one-hour cooldown |
| exit 4, `incomplete_phase`, quotes "disk quota" or "the size" | class `unknown`: parks (`routing_unknown_failure`) |
| exit 3, a milestone pause that prints "the rate limiter" | waits, launches again |
| exit 1 over a ledger that reads `parked`, the refusal quotes "rate limit" | waits, launches again |
| exit 4, `provider_unavailable`, "HTTP 429 Too Many Requests", after output that quotes "hit your usage limit" | class `quota_exhausted` from the quoted words, not `rate_limited` from the provider's error |

Real provider failures, on master: exit 4 `build_session_error` with the
detail `the session ended on a usage limit … "You've hit your 5-hour limit …"`
is `quota_exhausted` (the pool cools, the run fails over); exit 4
`provider_unavailable` with "HTTP 429 Too Many Requests" alone is
`rate_limited` (one retry on the same profile); exit 4 `build_session_error`
with the detail `the session hit the usage limit before it ended … "Your usage
limit was reached, …"` is `unknown` and parks, because the routing patterns do
not match those words.

By reading the driver at `19ed7b1`: for a `build_session_error` or a
`provider_unavailable` stop, the words of the failed session or provider
reach the driver's output only as part of the stop's detail. A session's
output goes to its result file, and the review runner prints the same
provider message the detail carries. No other line the driver or the runner
prints for such a stop was found to carry them.

**Part B.** The supervisor with `--routing --delegate`, the fixture of
`tests/test-routing-delegation.sh` (allowlist `src/target.py` and
`src/util/*`), every verifier passing:

| The packet's change | On master |
|---|---|
| adds `src/util/café.py`, `src/util/a"b.py` or `src/util/a\b.py` (all allowed) | refused, `packet_scope_violation`: the name is compared as git quotes it |
| moves `lib/keep.py` (not allowed) to `src/util/keep.py` | **verified**: only the new path is checked; 3 changed lines counted |
| moves `tests/test_keep.py` (protected) to `src/util/keep.py` | **verified** |
| deletes `lib/keep.py` (the same removal without the move) | refused |
| on a failing round, moves `src/target.py` to `src/util/t.py` | no rewrite refusal; a repair round starts (deleting it instead is refused as `packet_thrash_rewrite`) |
| writes `evil.py` (not allowed) and leaves an `index.lock` in the worktree's git directory, or a file git cannot read | **verified**, 0 changed lines: staging fails, the listing is empty, nothing is checked |

With a prototype of FR-10 the refusal of the last case printed "diff
reverted" while `src/target.py` was still modified in the packet worktree:
the revert fails on the same lock and its exit status is not read.

**Part C.** The driver with mock sessions: phase 1 done and reviewed to PASS,
the landing test gate stops the run, the owner commits a fix, the review of
that commit trips the breaker, the owner approves it, the run lands. On
master `collaboration/build-review-phase-1-artifact-recovery-<attempt>-esc-1.md`
is byte-identical to `build-review-phase-1.md` (`verdict: PASS`, `bypass:
false`), and the ledger's journal reads "delta … passed review". The same
record is wrong in a second way: with `CCT_REVIEW_COLLAB_DIR` set, a recovery
review that does pass is written to that directory and the record is still a
copy of the spec directory's `build-review.md`, phase 1's review.

**Part D.** `harness-probe.sh run` in the fixture of
`tests/test-harness-probe.sh`, stand-ins first on `PATH`:

| Stand-in | On master |
|---|---|
| a `tar` that exits 7 | exit 4, status `failed`, stop reason "the script stopped before the run finished (exit 7)" |
| a `git` whose `archive` exits 9 | the same with "(exit 9)" |
| a `git archive` that has padding left to send after `tar` has read the whole archive (the model of pull request #648) | the same with "(exit 141)", although every file was extracted |

So a failure already stops the probe before anything is evaluated; what is
missing is the step's name, and the pipe can fail a complete export. No
failure of this pipe has been seen in a real run.

**Part E.** `shared/skills/review-loop/SKILL.md` line 135 and
`shared/docs/code-reviewer-assistant-guide.md` line 111 say `cp -R`. The
snapshot has been made with `tar` from a list of files since before pull
request #648.

## Terms

- **The driver's ledger**, **the stop record of a launch**, **plain mode** and
  **routed mode**: as in `specs/supervisor-launch-and-stops/spec.md`, "Terms".
  The stop record of a launch is the driver's highest-numbered escalation
  record when it is newer than the ones from before the launch, is a JSON
  object with `resolved` false and `reason` and `detail` strings.
- **The run's launch**: in routed mode, the launch `routing_iteration` makes:
  the driver, or `CCT_SUPERVISOR_HARNESS_CMD` in its place. Not the launches
  of `--delegate` and `--reconcile`, which start a backend session directly.
- **The classifier**: `rr_classify` in `scripts/lib/routing-result.sh`, reached
  through `rr_result`.
- **The recovery review**: the review the driver runs on `--resume` of a
  `test_failure`, `build_session_error` or `git_anomaly` stop that recorded
  the reviewed head, when the branch head has moved since (the "artifact
  recovery" arm of `resume_parked`). **Its record** is
  `collaboration/build-review-phase-<n>-artifact-recovery-<attempt>-<esc>.md`
  in the feature's spec directory.

## User Scenarios

### US1: Five repairs (Priority: MEDIUM)

- **Given** a routed supervised run, **when** the driver stops for a person
  and the stop quotes a session or a reviewer saying "rate limit",
  "unauthorized" or "usage limit reached", **then** the supervisor parks at
  once, launches nothing again, and changes no pool or profile state.
- **Given** a routed run, **when** a session ends on the usage limit or the
  reviewer's provider answers 429, **then** the routing rules act on it as
  they do today.
- **Given** a delegated packet, **when** it adds an allowed file whose name
  has a non-ASCII letter, a quote or a backslash, **then** the packet is
  accepted; **when** it moves a file that is not allowed, or a protected one,
  into an allowed place, **then** it is refused.
- **Given** a hand-made fix whose review the owner accepted, **when** the run
  lands, **then** the record of that review in `collaboration/` says it was
  accepted by a person and lists the reviewer's findings.
- **Given** a probe run, **when** the export of a commit fails, **then** the
  run stops with a record that names the commit's side, the step and its exit
  status.

## Requirements

### Part A: routed mode reads a driver stop from the driver's record

- **FR-1** After the run's launch exits with a status other than 0 and 6, the
  supervisor decides what the classifier reads, by the first row that
  applies:

  | The launch | The classifier reads | The note |
  |---|---|---|
  | exits 3 | nothing | `the driver paused at a milestone` |
  | exits 4, and its stop record has the reason `build_session_error` or `provider_unavailable` | that record's `detail`, and nothing else | none |
  | exits 4, with a stop record of another reason | nothing | `the driver parked with reason <reason>, escalation esc-<n>` |
  | exits 4, with no stop record | nothing | `no open escalation record of this launch was found in <the ledger's escalations directory>` |
  | exits another way, and the driver's ledger reads `parked`, `milestone-paused` or `terminated_policy` | nothing | `the driver's ledger <path of state.json> reads status <status>` |
  | exits another way otherwise | the launch's whole output, as today | none |

  The notes are the ones plain mode gives for the same exits. The rule holds
  whichever command the launch ran, as plain mode's does.
- **FR-2** "Nothing" is an empty text. The attempt then goes through the same
  steps as any failed attempt: its class is `unknown`, its action is to park
  with the reason `routing_unknown_failure`, and no pool or profile state is
  written for it. The text beside the reason is `<note>; the launch's output
  is not searched for a provider failure — no retry, no failover`, and it is
  the same text in the ledger's `last_reason`, in the journal, in the
  notification and on the printed line. As for every park of this reason
  today, an attended profile ends `parked` (exit 4) and `unattended` ends
  `failed` (exit 5).
- **FR-3** The stop record is found by one definition, shared with plain
  mode: the supervisor reads the driver's highest escalation number before
  the run's launch in routed mode too, and one piece of code selects the
  record for both modes. Plain mode's behaviour does not change.
- **FR-4** The attempt keeps a complete record: a `result-<n>.json` with its
  decision and a `checkpoint-<n>.json`, so the next start of the supervisor
  finds no attempt without a result. `transcript-<n>.log` is the whole
  output, as today. The `legacy_usage_fallback` field of the result is taken
  from the text the classifier read.
- **FR-5** When the classifier reads anything but the whole output, the
  journal has one `routing_driver_stop` event for the attempt that says what
  was read instead: the note, or the reason and escalation whose detail was
  read.
- **FR-6** Not changed: `scripts/lib/routing-result.sh`,
  `scripts/lib/routing-actions.sh`, the routing result schema, the closed
  list of terminal reasons, and the launches of `--delegate` and
  `--reconcile` (a backend session's output is the provider's own stream).

### Part B: the packet scope check sees every changed path, as it is

`rt_packet_evaluate` serves the delegate rounds and the reconciliation; one
change covers both.

- **FR-7** The changed paths are read as they are, whatever bytes they hold
  (a non-ASCII letter, a double quote, a backslash, a space), and compared
  that way with the protected patterns and the allowlist. The base content
  that the rewrite check counts is read by the same path; a path that is not
  in the base has none, and does not end the supervisor (on the reconcile path
  it did, with exit 128, for any file the reconciler added).
- **FR-8** A rename or a copy is never one entry: a moved file is a removal
  of the old path and an addition of the new one. Both paths go through the
  scope check, and both count in full toward the changed-line budget and the
  rewrite check, exactly as a deletion and an added file do today.
- **FR-9** The scope check and the line counts read one listing of the
  packet worktree's staged changes against the packet's base. Scope is still
  decided for every path before any verifier runs.
- **FR-10** If the changes cannot be staged or the listing cannot be made
  (the git command exits non-zero), the evaluation is a scope violation:
  `EVAL_VIOLATION` says that the changes in the packet worktree could not be
  listed, no verifier runs, and nothing is verified.
- **FR-11** The delegate round's refusal says `diff reverted` only when every
  command that reverts the packet worktree succeeded and git then shows no
  change in it (`git clean` leaves a nested repository). Otherwise it says that
  the worktree could not be reverted and still holds changes, and names the
  worktree's path. Both forms keep the words `scope is terminal even when
  verifiers pass`.

### Part C: the record of a recovery review a person accepted

- **FR-12** When the recovery review ended with a person's approval (its
  `review/loop-summary.json` in the run ledger has `bypass` true), its record
  is composed from that review's archived state and is never a copy of a
  `build-review.md`. It has: front matter with `feature_id`, `phase`,
  `status: bypassed`, the review's `verdict`, `bypass: true` and
  `bypass_approved:` with the escalation the ledger names for the approval; a
  heading that says it is the review of what was committed at a stop in that
  phase, with the two commits; the sentence that it was not reviewed to PASS
  and was accepted by a person through `/review-decide approve`; where the
  review's state is in the run ledger; and the findings of the review's last
  round, one per line, or a sentence that there is no findings file. It is
  committed with the recovery's review artifact, as the record is today.
- **FR-13** When the recovery review passed, its record is a copy of the
  `build-review.md` in the directory the runner was told to write to:
  `CCT_REVIEW_COLLAB_DIR` when that is set, the spec directory's
  `collaboration/` otherwise.
- **FR-14** The journal entries of the recovery review say what happened:
  `artifact_recovery_reviewed` reads "passed review" only for a PASS and says
  that a person accepted the review otherwise; `artifact_recovery_archived`
  does not call an accepted review's record "archived" from a PASS. The event
  names and their number do not change.
- **FR-15** Not changed: the phase's own record
  (`build-review-phase-<n>.md`, byte for byte), `automation-summary.md`, the
  pull request text, the run report, and the coverage recovery.

### Part D: the probe's export

- **FR-16** `build_side` exports a commit in two steps with no pipe between
  them: `git archive` writes the archive to a file in the run's work
  directory, outside the export's tree; `tar` then reads that file. The
  archive file is removed once it is read and is never in the plugin copy
  that is compared or evaluated.
- **FR-17** A step that exits non-zero ends the run through `finish`, before
  the generator and before any evaluation: status `failed`, exit 4, and the
  stop reason, exactly, `the <side> commit could not be exported: writing the
  archive failed (git archive, exit <status>)` or `the <side> commit could not
  be exported: reading the archive failed (tar, exit <status>)`, where
  `<side>` is `base` or `candidate`. The last 20 lines of the step's error
  output are printed to stderr before it. The record and the report are
  written and the work directory is removed, as for every `finish`.
- **FR-18** A complete run's record, report and exit status do not change.

### Part E: the wording

- **FR-19** `shared/skills/review-loop/SKILL.md`, "Read-Only Enforcement":
  the line about the working directory says what the runner does: a copy, in
  a temporary directory, of the files git tracks or leaves untracked and
  unignored (the whole tree when the project is not a repository), made with
  `tar`. `shared/docs/code-reviewer-assistant-guide.md`: "a `cp -R` snapshot"
  becomes "a snapshot copy". The copies under `adapters/` are regenerated
  with `scripts/generate.sh` and committed.

### Documentation

- **FR-20** `docs/auto-build.md`, "Under the Cooldown Supervisor": the item
  about `--routing` says what FR-1 and FR-2 do. `docs/llm-routing.md`, the
  bullet on bounded execution: one sentence that a moved file counts as a
  removal and an addition, and that a worktree whose changes cannot be listed
  is refused. `docs/harness-refinement.md`, step 2 of `run`: one sentence
  that a failed export stops the run with a record that names the step.
- **FR-21** `CHANGELOG.md`, `[Unreleased]`, "Fixed": one new entry, the
  **first** of that list, for the five parts; and in the existing entry "The
  cooldown supervisor can start a run, and leaves a person's stop to the
  person (issue #629)" the sentence "With `--routing`, a failed launch is
  read by the routing rules as before." is replaced by one that is true after
  this change. No other entry is edited and nothing is added at the end of
  the list.

## Constraints

- macOS (bash 3.2, BSD tools, bsdtar) and Linux (bash 5, GNU tools), as root
  too. No fixture depends on `chmod` alone. No fixture raises a real signal:
  a stand-in that models a broken pipe ignores SIGPIPE and exits 141.
- No file under a `.claude/` directory is edited by hand or needs to be. The
  copies `scripts/generate.sh` writes for Part E are under
  `adapters/claude-code/plugin/`, `adapters/cursor/.cursor/`,
  `adapters/github-copilot/.github/` and `adapters/pi/`.
- `scripts/session_analytics/` is another group's and is not touched.
- The suites hold text checks on the scripts. Known ones: the supervisor may
  spell no git mutation without `-C` (`tests/test-cooldown-supervisor.sh`,
  "no destructive git"); the shapes of the `rr_result` calls and of the usage
  scan at the delegate and reconcile sites are counted
  (`tests/test-routing-config.sh`, "G/streams" and "G/codex"); the driver may
  hold no `--force` text.

## Success Criteria

Each is an automated test in the named suite. "Fails on master" means the
test, run against the script as it is at `19ed7b1`, fails.

**Part A**, in `tests/test-cooldown-supervisor.sh`, routed, `--profile
advisory`, with the suite's stand-in driver:

- **SC-1 (fails on master)** `incomplete_phase` quoting "rate limit": one
  launch, exit 4, status `parked`; `last_reason` is `routing_unknown_failure:
  the driver parked with reason incomplete_phase, escalation esc-1; the
  launch's output is not searched for a provider failure — no retry, no
  failover`; the journal's `parked` entry, the notification and the printed
  line carry the same text.
- **SC-2 (fails on master)** `review_breaker` quoting "unauthorized": parked
  after one launch, and the routing state holds no disabled profile.
- **SC-3 (fails on master)** `incomplete_phase` quoting "usage limit
  reached": parked after one launch, and the routing state holds no pool
  cooldown.
- **SC-4 (fails on master)** exit 3 with "rate limiter" in the output, and
  exit 1 over a ledger that reads `parked` with "rate limit" in the output:
  each parks after one launch and its reason carries FR-1's note.
- **SC-5 (fails on master)** exit 4 with no stop record of the launch (an
  older open record is there) and "rate limit" in the output: parked after
  one launch; the reason says where it looked.
- **SC-6 (a real limit, unchanged)** `build_session_error` with the driver's
  "ended on a usage limit" detail: the attempt's class is `quota_exhausted`
  and the pool is cooling, as on master.
- **SC-7 (a real limit, unchanged)** `provider_unavailable` with "HTTP 429
  Too Many Requests": class `rate_limited`, one retry, the run resumes and
  ends `done` with two launches, as on master.
- **SC-8 (fails on master)** the same `provider_unavailable` stop after
  output that quotes "hit your usage limit": class `rate_limited`, and no
  pool cooldown.
- **SC-9 (unchanged)** exit 1 with no driver ledger and "HTTP 429 rate limit"
  in the output: one retry, as on master.
- **SC-10** After SC-1's park the supervisor is started again over a driver
  that now finishes: it resumes (`demo;demo --resume`) and ends `done`; no
  attempt is reported indeterminate. SC-1's `result-1.json` has
  `legacy_usage_fallback` null and the journal has one `routing_driver_stop`
  entry.

**Part B**, in `tests/test-routing-delegation.sh`, beside the scope tests:

- **SC-11 (fails on master)** a packet that adds `src/util/café.py`, one that
  adds a name with a double quote and one with a backslash: each is verified,
  and its changed-line count includes the added file.
- **SC-12 (fails on master)** a packet that moves a file outside the
  allowlist into `src/util/`: `packet_scope_violation` naming the old path.
  The same with a file under `tests/`: refused as protected.
- **SC-13 (fails on master)** on a failing round, an allowed file moved to
  another allowed path: `packet_thrash_rewrite` in round 1, naming the old
  path.
- **SC-14 (fails on master)** on a passing round, a 10-line file under
  `src/util/` moved to another name under `src/util/`: verified, and the
  changed-line count is 20 more than the packet's other changes (on master
  the move counts nothing).
- **SC-15 (fails on master)** a packet that writes a file outside the
  allowlist and leaves `index.lock` in the packet worktree's git directory:
  `packet_scope_violation` saying the changes could not be listed; no
  verifier ran; the message does not say `diff reverted`, names the packet
  worktree, and keeps `scope is terminal even when verifiers pass`.
- **SC-15a (fails on master)** a reconciler that accepts and adds an allowed
  file, with a plain name and with one git would quote: exit 0,
  `accepted_with_changes`, and the file is in the promoted worktree. A packet
  that makes a nested repository outside the allowlist is refused, and the
  message does not say `diff reverted`. Both came with the final code review.
- **SC-16** the existing scope violation (`evil.py`) still says `diff
  reverted`.

**Part C**, in `tests/test-auto-build-loop.sh`, beside the existing recovery
scenarios:

- **SC-17 (fails on master)** the scenario of "What was reproduced", Part C:
  the committed record has `status: bypassed`, `bypass: true`,
  `bypass_approved: esc-2`, no `verdict: PASS`, the reviewer's finding and
  the ledger path of the review; it differs from `build-review-phase-1.md`
  and from `build-review.md`; `build-review-phase-1.md` is byte-identical to
  what it was before the resume; the journal's `artifact_recovery_reviewed`
  entry does not contain "passed review".
- **SC-18 (fails on master)** a recovery review that passes with
  `CCT_REVIEW_COLLAB_DIR` set: the committed record is byte-identical to the
  `build-review.md` in that directory.
- **SC-19** the existing "#610" assertions on the recovery record of a
  passing review hold unchanged.

**Part D**, in `tests/test-harness-probe.sh`, with stand-ins put first on
`PATH` for one run each; no stand-in reads standard input:

- **SC-20 (fails on master)** a `tar` that exits 7 with a line on stderr:
  exit 4, status `failed`, the stop reason of FR-17 for `base`, "reading",
  "exit 7"; the stand-in's line is in the output; the evaluation stand-in was
  not started; the work directory is gone.
- **SC-21 (fails on master)** a `git` whose `archive` exits 9 and passes every
  other call through: the stop reason for "writing", "exit 9"; nothing
  started.
- **SC-22 (fails on master)** a `git` whose `archive`, when it writes to
  standard output, sends the archive, waits until the reader is done and then
  fails to send more (exit 141), with a `tar` that reads exactly the archive:
  the run is `complete`, exit 0.
- **SC-23** in a complete run the plugin copy the evaluation stand-in
  receives holds no archive file.

**Part E and the rest:**

- **SC-24** No file under `shared/` or `adapters/` holds "`cp -R` to temp
  dir" or "a `cp -R` snapshot"; `scripts/generate.sh` leaves `adapters/`
  unchanged (the staleness check of `test.command`).
- **SC-25** The pinned counts of `test-routing-delegation.sh`,
  `test-auto-build-loop.sh` and `test-harness-probe.sh` are the same number
  in `tests/test-counts.env` and in `docs/repo-structure.md`.
- **SC-26** `test.command` passes.

## What this does not cover

- **A usage limit the routing patterns do not name.** A session the driver
  stops with "hit the usage limit before it ended" parks under `--routing`,
  before this change and after it: the classifier's patterns do not match
  the driver's wording or the session's ("Your usage limit was reached").
  Teaching the classifier the driver's wording is new routing behaviour
  (which pool cools, for how long) and is not a repair.
- **A structured field for the limit**, as in
  `specs/supervisor-launch-and-stops/spec.md`.
- **The coverage recovery's journal entry.** `coverage_recovery_reviewed`
  also reads "passed review" whatever the review's end. Seen by reading, not
  reproduced; that recovery writes no record file. Left.
- **`CCT_REVIEW_COLLAB_DIR` and the phase's own record.**
  `archive_phase_review_artifact` and `verify_pass_gate` read the spec
  directory's `build-review.md` whatever that variable says. Not examined
  beyond reading.
- **The probe suite's own export** of this repository (`git archive` into
  `tar` in `tests/test-harness-probe.sh`) keeps its pipe: it is test code and
  a failure there fails assertions.
- **A packet's exact allowlist entry in another Unicode form than the file
  system's.** Names are compared byte for byte.
- **The Session Analytics item of the origin's list.**

## Decisions taken without the owner

1. **Under routing, a stop for a person parks as `routing_unknown_failure`,
   with the note in its text.** That is how such a stop without a provider
   word ends today. A reason of its own would add a member to the closed list
   of terminal reasons, which the wake logic and the schema read.
2. **For `build_session_error` and `provider_unavailable` the classifier
   reads the record's detail, not the whole output.** These are the two
   reasons under which the driver reports a session or a provider that
   failed, so the routing rules must still see them. The detail is narrower
   than the output: a provider word quoted earlier in the output no longer
   decides the class (SC-8).
3. **A moved file counts in full** toward the packet's line budget and the
   rewrite check. A packet that moves a large allowed file can now exceed the
   400-line budget where it did not. That is the same count a deletion and an
   added file get, and it is the only reading under which the removed path is
   checked.
4. **A listing that fails is a scope violation**, though the origin names
   only renames and quoted names. It is the same check being blind, in the
   lines this change rewrites, and it was reproduced as a verified packet
   with a file outside the allowlist.
5. **The recovery record's second fault (`CCT_REVIEW_COLLAB_DIR`) is
   repaired too**: it is the same file being a copy of an earlier PASS.
6. **One changelog entry** for the five parts, first in the list, plus the
   one sentence of the existing supervisor entry that would otherwise be
   false.
