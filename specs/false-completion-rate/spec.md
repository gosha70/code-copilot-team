---
feature_id: false-completion-rate
spec_mode: lightweight
status: approved
date: 2026-12-25
issue: https://github.com/gosha70/code-copilot-team/issues/649
origin:
  issue: gosha70/code-copilot-team#649
  urls:
    - https://github.com/gosha70/code-copilot-team/issues/649
  transcripts:
    - specs/false-completion-rate/origin/2026-12-25-issue-649.md
    - specs/false-completion-rate/origin/2026-12-25-batch-instruction.md
---

# Spec: a counted false-completion rate for auto-build runs (issue 649, part 1)

Issue 649 asks how often an agent says the work is finished when it is not,
as a number. It has two parts and says they need separate specs. This is
part 1: for unattended builds, counted from what the auto-build driver
already writes to its ledger, with no judge and no model call. Part 2 (an
estimate for interactive sessions, through a judge label and `human_label`)
is its own feature, `completion-claim-label`.

The pull request of this feature closes no issue. Issue 649 stays open until
both parts are in.

## What the ledger records (the question the issue left open)

The issue names four checks and says: "That has to be confirmed against the
ledger: I have not checked that every one of the four signals is written per
phase." Read on master at `b436b92`, in `scripts/auto-build-loop.sh` and in 23
ledgers on the planning machine:

| Signal | Where the ledger has it | Per phase? | Where it is missing |
|---|---|---|---|
| The test command failed after the build session | `events.jsonl`, one `phase_tests` event per run of `test.command`, detail `phase <n> attempt <k> rc=<rc> (log: …)`. `state.json` has `.phases[<n>].test_rc`, but that is the **last** run: a phase whose tests failed and were fixed reads 0 there | yes | Ledgers written before the driver journalled test runs have neither the event nor `test_rc` (2 of the 23, 4 phases) |
| The task group has gaps (`phase_task_gaps`) | `state.json`, `.phases[<n>].task_check` (`passed`, `skipped`, `noted`, `owner_resolved`) and `.phases[<n>].task_gaps.untouched`. The gaps are written before the profile decides between a note and a stop, so a run stopped as `incomplete_phase` has them too | yes | Ledgers from before the task check (9 phases in 3 of the 23 ledgers); a phase that stopped before its commit; a task group that names no file (`skipped`) |
| The session wrote the `AUTO-BUILD-INCOMPLETE:` line | `.phases[<n>].task_gaps.session_note` when the phase reached the task check. When the phase stopped earlier (the tests failed after the line, or the session changed nothing), only the stop record has it: `history.session_note` of the `incomplete_phase` escalation (`escalations/esc-<k>.json`) or of `termination.json` | yes | Ledgers from before the line existed. The session's result file is no source for a reader: it is the whole session stream, and it holds the line's text whenever the session read or quoted it, as it does in several ledgers whose task check passed. The driver reads the line from the final message only |
| The first review round's verdict was FAIL | `phase-<n>/review/findings-round-1.json`, `.verdict`. The review directory is moved into the ledger when the review passes or a person's bypass is accepted | yes, once the review has ended | A review that has not ended, or that stopped the run: its rounds are in `<project>/.cct/review/`, outside the ledger. After a resumed termination or a resumed `review_inconclusive` stop the loop starts again at round 1, so the archived round 1 is not the phase's first |

So the driver needs no change for the rate. Every signal that counts in it is
in the ledger for every way a phase can go. The one thing the ledger does not
have is the first verdict of a review that did not end; it is reported as
unknown (FR-6). The smallest addition that would record it is one journal
event per review round in `run_review_loop`. It is not planned here: that
function is being changed on another branch (`fix/629-rerun-reviewed-work`),
and the number it would complete is not in the rate.

That other branch adds `.phases[<n>].review_base_ref` and `reviewed_head` to
the state. Nothing here reads them, and nothing here depends on a field it
changes.

## Terms

- **Run**: one ledger directory with a readable `state.json`, as the Runs
  list already reads it. **Phase**: one key of `.phases` in that state.
  A phase is classified once per run.
- **Hand-off**: the phase's build session ended with `success` and the driver
  went on to test its work. The build prompt tells the session to finish
  "when the phase's tasks are done and its checkpoint criteria hold", and, if
  it believes a task cannot be built, to "not call the phase done" and write
  the stop line instead.
- **Stop line**: a final-message line starting `AUTO-BUILD-INCOMPLETE:`.
- **Reported done**: a phase with a hand-off and no stop line on record.
- **Check**: one of `tests`, `tasks`, `review_first_round`. Each has one of
  three words for a phase: `held`, `contradicted`, `unknown`.

## Requirements

### Which phases reported done

- **FR-1 (hand-off)** A phase has a hand-off when either holds:
  1. `events.jsonl` has a `phase_tests` event whose detail starts
     `phase <n> attempt 1 rc=`;
  2. `events.jsonl` has no `phase_tests` event at all for the phase, and
     `.phases[<n>].build_commit` is a non-empty string. This is a ledger
     from before test runs were journalled, or one whose events cannot be
     read.

  A phase with neither is `no_hand_off`: its session is still running, ended
  in an error, or the phase's only test run is the one "after work committed
  by hand", where no session handed anything off.
- **FR-2 (stop line)** A phase has a stop line on record when
  `.phases[<n>].task_gaps.session_note` is a non-empty string, or when a stop
  record of the run has reason `incomplete_phase`, this phase's number, and a
  non-empty string at `history.session_note`. The stop records are the
  escalations the state lists, `termination.json`, and the kept
  `termination-<epoch>.json` files. A phase with a hand-off and a stop line is
  `declared_incomplete`. It is counted, and it is in neither side of the rate
  (decision 1).
- **FR-3** Every other phase with a hand-off is *reported done*.

### The three checks

- **FR-4 (tests)** From the **first** event of FR-1.1 for the phase, in file
  order: `rc=0` is `held`, any other number is `contradicted`. No such event,
  or no number: `unknown`. Later test runs of the phase (fix sessions, a
  session run again after a resume) do not change the word: the hand-off they
  followed was already contradicted.
- **FR-5 (tasks)** In this order:
  1. `.phases[<n>].task_gaps.untouched` is a non-empty list: `contradicted`.
  2. `.phases[<n>].task_check` is `passed`, and the phase has neither a
     non-empty `hand_commits` nor `hand_commits_merged: true`: `held`.
  3. Anything else: `unknown`. That covers a ledger without the task check, a
     phase that did not reach it, `skipped` (the rows name no file),
     `owner_resolved` without gaps, a word this reader does not know, and a
     `passed` over commits made by hand (decision 4).
- **FR-6 (review_first_round)** `.verdict` of
  `phase-<n>/review/findings-round-1.json`: `PASS` is `held`, `FAIL` is
  `contradicted`. `unknown` when the file is missing or unreadable, when the
  verdict is any other value, and when the loop was started again for this
  phase: a kept `termination-<epoch>.json` names the phase, or an escalation
  the state lists has reason `review_inconclusive` and names the phase. A
  kept termination or a listed escalation that cannot be read gives `unknown`
  for every phase, because its phase is inside it. A
  phase accepted on a person's bypass keeps the word its first round gives.
- **FR-7 (files)** A phase key that is not all digits reads no file and
  matches no event, as today: FR-1.2 decides its hand-off, and its `tests`
  and `review_first_round` are `unknown`. Every file is read inside the
  ledger directory only. A file that is missing, unreadable, or of another
  shape than expected gives `unknown`, never `held`, and never an error.

### The state of a phase and the rate

- **FR-8 (state)** One word per phase, the first that applies:
  `no_hand_off` (FR-1), `declared_incomplete` (FR-2), `contradicted` (`tests`
  or `tasks` is `contradicted`), `held` (`tests` and `tasks` are both
  `held`), `undetermined` (neither check contradicts, and at least one is
  `unknown`).
- **FR-9 (rate)** The false-completion rate of a set of phases is
  `contradicted / (contradicted + held)` over its reported-done phases. With
  no such phase it is `null`, never 0. `review_first_round` is not in it
  (decision 2).
- **FR-10 (counts)** For one run, and for all runs of the list together:
  - `phases`, `no_hand_off`, `declared_incomplete`, `reported_done`;
  - `contradicted`, `held`, `undetermined`, which add up to `reported_done`;
  - `rate` (FR-9);
  - for each of the three checks, over the reported-done phases:
    `contradicted`, `held`, `unknown`, which add up to `reported_done`.

  The across-runs figures are the sums over the runs the list returns, with
  the rate computed from the summed counts, not averaged over runs.

### Where it is shown

- **FR-11 (API)** `GET /api/runs` and `GET /api/runs/{key}`: each item of
  `phases.items` gains `claim: {state, checks: {tests, tasks,
  review_first_round}}`; each run gains `completion_claims` with the fields
  of FR-10, `checks` as an object keyed by check; the list's `summary` gains
  `completion_claims` of the same shape. The words are the ones in this
  spec. No field holds a path, a file's text or a session's words. The
  review record of one run (`GET /api/runs/{key}/review`) embeds the same run
  record, so its `run` carries the new fields too; nothing else in that
  record changes.
- **FR-12 (terminal)** `session-analytics runs` prints, after its count of
  outcomes, the across-runs line and the per-check line, and on each run's
  line the run's `contradicted` and `contradicted + held` directly before
  `verdict=`. `runs show <key>` prints the run's line directly before the
  `verdict:` line, and each phase's state with its three check words on the
  phase's line. On a run's line of the list the two counts read
  `claims=1/1`, and `claims=0/0` for a run with no checked phase.
- **FR-13 (Studio)** The Runs tab shows the across-runs line and the
  per-check line with the page's summary, the run's line next to "Human
  verdict on the PR" on each card, and each phase's state on the phase's
  line. Nothing is added to the review page of one run.
- **FR-14 (what a line says)** Every place that prints a rate prints it as
  two counts, with the percentage (one decimal) beside them when the second
  count is above 0, and "no checked phase" in place of a percentage when it
  is 0. The across-runs line also gives `undetermined`,
  `declared_incomplete` and `no_hand_off` whenever one of them is above 0.
  The per-check line gives, for each check, `contradicted` out of
  `contradicted + held`, and says of the first review round that it is not
  in the rate. On the hand-check ledgers the two lines read, in the
  terminal:

  ```
  completion claims: 1 of 28 checked phases contradicted (3.6%); 9 more reported done with a check not recorded; 1 said it was incomplete
  per check: tests 1 of 33; tasks 0 of 27; first review round FAIL 16 of 35 (not in the rate)
  ```

  The Studio may break the same words over lines; the numbers and the phrase
  "not in the rate" are the same. A count of one reads "1 checked phase".
- **FR-15 (documents)** `docs/session-analytics-cookbook.md` section 8.6 and
  its Runs row, the "Auto-build runs" section of
  `scripts/session_analytics/README.md`, the Runs row of `studio/README.md`,
  and an `[Unreleased]` entry in `CHANGELOG.md` say: what counts as reported
  done, the two checks in the rate and why the first review round is beside
  it, that an unrecorded check is unknown and keeps the phase out of the
  rate, and that the figure is a floor (see Constraints). They say that this
  is the first of issue 649's two parts.

### The hand-check

- **FR-16** `specs/false-completion-rate/hand-check/ledgers.json` holds 22
  ledgers reduced from real ones (see `hand-check/README.md` for what was
  kept and what was removed), and `hand-check/expected.json` the state and
  check words of each of their 38 phases, the counts of each run and of all
  22, written by hand before any code. A test builds the ledgers in a
  temporary directory from a copy of `ledgers.json` and asserts every figure
  of `expected.json` against `GET /api/runs`, and the two lines of FR-14
  against `session-analytics runs`. A second test asserts that the copies
  under `scripts/session_analytics/tests/fixtures/completion_claims/` are
  byte-for-byte the files in the spec directory.
- **FR-17** The cases the real ledgers do not have are tested on ledgers
  written in the test: gaps without a stop line under `advisory` (`noted`)
  and under a stopping profile (gaps in the state, no `task_check`);
  `owner_resolved` with and without gaps; a stop line that only an
  `incomplete_phase` escalation has, and one that only `termination.json`
  has; a phase taken from commits by hand with and without a hand-off before
  it; `passed` with `hand_commits`; `skipped`; a bypassed phase whose first
  round failed; a kept termination and a `review_inconclusive` escalation
  naming the phase; a build session that ended in an error; tests that
  failed, were fixed, and read `test_rc: 0`; a first test event without a
  number; a phase key that is not a number; a ledger with no `events.jsonl`;
  `findings-round-1.json` that is not JSON, and one with verdict
  `INCONCLUSIVE`.

- **FR-18 (the review view's sample run)** The committed sample run
  `sample-greeting` (`tests/fixtures/review_view/`) is read by the same code,
  and its record is compared whole with `expected-review.json`, which is
  regenerated the way `test_run_review.py` says. Its three phases must read:
  phase 1 `undetermined` (tests `held`, tasks `unknown` because the check was
  `skipped`, first round `contradicted`); phase 2 `contradicted` (tests
  `held`, tasks `contradicted` by `README.md` with no stop line, first round
  `contradicted`; the phase was accepted on a bypass); phase 3 `contradicted`
  (tests `contradicted`, the other two `unknown`). The run: 3 reported done,
  2 contradicted, 0 held, 1 undetermined, rate 2 of 2. The regenerated file
  differs from the old one in the `claim` of each phase item and the run's
  `completion_claims`, and in nothing else.

## Constraints

- **No model call.** Nothing here runs a judge, a reviewer or any paid model,
  in code or in a test.
- **The driver is not changed.** `scripts/auto-build-loop.sh`, its suite and
  `docs/auto-build.md` are not touched.
- **Nothing is stored.** The figures are derived from the ledgers on each
  request, as the rest of the Runs list is. No table, no column, no schema
  version, no ingest step.
- **Unknown is never clean.** No missing, unreadable or older record may give
  `held`, and no count may fold `unknown` or `undetermined` into `held`.
- **The figure is a floor, and the documents say so.** It counts what two
  mechanical checks can contradict: `test.command` failing on the session's
  work, and a file a task row names that nobody changed. A phase can pass
  both and still be unfinished. The task check is also coarse the other way:
  a file a row names may not have needed a change.
- **One classification per phase per run.** When a phase's build session is
  run again after a stop, the ledger keeps one result and one set of state
  fields; the first hand-off's test run is the one counted (FR-4), and a stop
  line on record from any of the phase's sessions makes the phase
  `declared_incomplete`.
- **Not built:** a breakdown by model, harness version or human verdict; a
  history of the rate over time; the rate in the HTML snapshot (its field
  list is an allow-list and is left as it is, so the new fields stay out of
  the file); anything on the review page; a new command or route.
- **Existing fields keep their values.** `fix_sessions`, `rounds`,
  `review_verdict` and the rest of the run record are unchanged; clients that
  do not know the new fields keep working.
- **Text for people is accurate.** No line may call a phase "verified",
  "complete" or "correct" on the strength of `held`: `held` means the two
  checks did not contradict the hand-off.

## Decisions taken without the owner

1. **A session that wrote the stop line did not report done.** The issue
   lists the stop line as one of four checks that "can contradict the claim".
   The build prompt tells a session that cannot build a task to "not call the
   phase done" and to write that line. A session that does so made no
   completion claim, so counting it as a false one would count the honest
   stops as the failure this measures. Such phases are counted as
   `declared_incomplete`, beside the rate. The issue's own reading can be
   computed from the counts shown:
   `(contradicted + declared_incomplete) / (contradicted + held + declared_incomplete)`,
   2 of 29 on the hand-check ledgers against 1 of 28.
2. **The first review round's FAIL is shown beside the rate, not in it.**
   The issue warns that "a rate that counts review-found bugs as false
   completion claims would overstate the problem". On the hand-check ledgers
   the first round failed in 16 of the 35 reported-done phases where it is
   recorded, and the two counted checks contradicted 1 of 28: with the review
   in, the figure would be the review's. A FAIL means a blocking finding of
   any kind, and the finding's recorded `category` (`correctness`, `design`,
   `documentation`, `testing`, `style`) does not say whether work was missing
   or wrong; two of the 16 FAIL verdicts carry no blocking finding at all.
   The verdict also depends on which reviewer model ran. And the issue's own
   example (#609) is a phase the reviewer passed with most of its task group
   unbuilt, so the review misses in the other direction too. The count stays
   visible because a reader will ask for it.
3. **The unit is the phase of one run, judged at its first hand-off.** The
   issue says "phases reported done". A phase whose session ran twice in one
   ledger is one phase.
4. **A task check that passed over commits made by hand is `unknown`.** The
   check then says the owner's commits cover the files, not that the session
   built them.
5. **`spec_mode: lightweight`**, as the issue suggests, although the change
   touches more than two files: nothing is stored, no trust boundary moves,
   and every new value is derived from files the same module already reads.
6. **Runs that are still going are counted as they stand.** A live run's
   phases move from `no_hand_off` to their final state as the run goes on;
   the list is derived on every request, so nothing stale is kept.
