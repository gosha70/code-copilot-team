---
spec_mode: full
feature_id: driver-lands-reviewed-work
risk_category: integration
justification: |
  It moves where a phase's review starts, adds a review before a run lands
  and a refusal on resume, in the driver every unattended run depends on.
status: approved
date: 2026-12-25
issue: https://github.com/gosha70/code-copilot-team/issues/629
origin:
  issue: https://github.com/gosha70/code-copilot-team/issues/629
  transcripts:
    - specs/driver-lands-reviewed-work/origin/2026-12-25-unreviewed-work.md
  user_messages:
    - "2026-12-25: continue working on the next issues. You are allowed to init a group of agents - each group works on each issue: you can use Fable for plan and final CR; otherwise - use Opus 5.6 with appropriate effort"
  origin_claim: |
    The auto-build driver promises that what a phase lands was tested and
    reviewed, and two cases break it. Pull request #643 recorded the first:
    "A rerun session can still land an earlier attempt's file without a
    review. Start a phase on a fresh ledger over an earlier attempt's
    commits; if the new session changes one line, the task check counts the
    earlier files, and the review does not show them." Pull request #645
    recorded the second: "The driver skips a completed phase and does not
    check that its commits are still on the branch." The task asks for "the
    smallest rule that makes the promise true in both cases without breaking
    the runs that are legitimate today": "a rerun whose earlier attempt was
    already reviewed to PASS must not be stopped or built again"; prefer
    what "needs no person when the work can simply be reviewed"; for the
    second case, check "that the recorded phase commits (or their content)
    are on HEAD, and that nothing after the last reviewed commit lands
    unreviewed", keep to what the ledger records if that suffices, and make
    old ledgers work. "Every new stop must tell the owner a way on" followed
    to its end under advisory and pr, in agreement with the messages the run
    can already print. "Do not weaken any gate." Issue #629 stays open.
---

# Plan: what an auto-build run lands was reviewed

Approved under the owner's instruction of 2026-12-25, verbatim: "continue
working on the next issues. You are allowed to init a group of agents - each
group works on each issue: you can use Fable for plan and final CR;
otherwise - use Opus 5.6 with appropriate effort". The owner reviews the pull
request and is the only one who merges.

The pull request closes no issue (`pr.closes` is `"none"`).

## Files

| File | Change | Requirement |
|---|---|---|
| `scripts/auto-build-loop.sh` | a group of small functions before `write_review_context`; `run_phase` (the review start, the summary line, the done write); the resume dispatch; the landing; the two recovery arms; `hand_commit_problem`; one refusal beside the "--resume but no ledger" one | FR-1 to FR-15, FR-17 to FR-19 |
| `scripts/lib/run-report.sh` | one condition of the phase table | FR-19 |
| `tests/test-auto-build-loop.sh` | scenarios in the "#629" section; the SC-12 scenario of the earlier feature; the fixture of its amended-commit scenario; the unit fixture of the pull request body | SC-1 to SC-15, SC-17 to SC-20 |
| `tests/test-counts.env`, `docs/repo-structure.md` | the driver suite's pinned count | SC-16 |
| `docs/auto-build.md` | see Documentation | FR-16 |
| `shared/skills/auto-build-loop/SKILL.md` and its four generated copies | steps 4 and 5, the resume section | FR-16 |
| `CHANGELOG.md` | one new entry under `[Unreleased]`; one clause of an unreleased entry | FR-16 |

Nothing under a `.claude/` directory. No other script. FR-18, FR-19, SC-18
to SC-20 and the row for `scripts/lib/run-report.sh` came from the external
review, after the build.

## Design

Three rules, one idea: a review starts where the last review ended, and a
completed phase is skipped only while the branch still has it.

A prototype of this design was run in a copy outside the repository; what
it showed is under "What was tried". Its patch was the starting point of the
build and was taken out of this directory after it (it is in the history, in
the commit that added this plan). It is not the specification: `spec.md` is.

### Where a phase's review starts (FR-1 to FR-4, FR-12)

`run_phase` fixes the phase start as it does today and records the phase.
Right after that write, one function records the review start when the phase
has none. It reads two things:

- the earlier attempt: one pass, oldest first, over the subjects of the
  commits from the task check's history base to the phase start. A phase
  commit of this phase is remembered unless one is already remembered; a
  review record of this phase forgets it. What is remembered at the end is
  the oldest unreviewed phase commit, and the review starts at its parent.
- the run's last review (FR-5), when the tree outside the spec directory
  differs between it and the phase start.

The call of the review loop in `run_phase` passes the recorded review start
in place of the phase start. Nothing else reads it: the task check, the work
committed by hand, the review context's task group and the hill chart keep
the phase start. The review loop binds a parked review's state to the base
it was started with, so a phase parked in review by an older driver and
resumed by this one gets a fresh loop only if its review start moves.

The reviewer's paragraph (FR-11) is written at the top of the file
`write_review_context` already produces, in both of its branches.

### The run's last review (FR-5)

`reviewed_head` is one top-level field. The done write in `run_phase` sets it
with `last_reviewed_ref`. Each of the two recovery arms of `resume_parked`
sets it after its review passed and its artifact commit was made; without
that, a landing stop repaired by hand would be reviewed twice, once by the
arm and once before landing. The reader falls back to the completed phase
that finished last.

### A completed phase on `--resume` (FR-6 to FR-8)

One function walks the done phases in order and returns the message for the
first that fails. It is called in the resume dispatch, after the status is
read and before the `case`, for every status but `done`, and its message
goes to `refuse_resume`. That is before `resume_parked`, so no arm runs its
tests or its recovery review on a branch that has lost a phase, and before
preflight, which is why the function reads the run's branch and not HEAD.

`git cherry <branch> <reviewed commit> <phase start>` prints a `+` line for
each commit of the phase with no counterpart on the branch. It is not run
when the reviewed commit is in the branch's history. The phase start is left
out of the command when the repository does not have it.

The message's steps are those of the lost phase start
(`lost_start_problem`), so a run that prints one and later the other gives
the same way on. That function's text must not change: the suite asserts it.

### What changed after the last phase's review (FR-9, FR-10, FR-13)

One function, called once between the phase loop and `landing_test_gate`.
It sets `CURRENT_PHASE` to the phase it files the review under, as the
recovery arms do, so that a breaker inside it is stamped with that phase and
`/review-decide approve` is scoped to it. On the next `--resume` the tree
still differs, the function runs again with the same directory and base, and
the review loop takes the bypass or the retry from the live review state.

Whether the review ended in a bypass is read from the `loop-summary.json`
the loop moved into the directory, as `phase_review_line` reads it.

The caps are checked in the main flow after that function returns, not
inside it: `--resume` of a `cap_exceeded` stop compares the metered spend
only, so a stop made by estimated spend would otherwise be passed by a plain
`--resume`, when the review is no longer there to run (FR-18).

What a person accepted is read from the archived `loop-summary.json` of each
review loop under the phase's ledger directory, by one small function that
`phase_review_line` and the pull request body share (FR-19).

### The stop that goes (FR-14)

`hand_commit_problem` loses its last clause and the variable it used.
`resume_hand_work` and `hand_work_gaps` do not change.

### A start over a ledger that exists (FR-17)

Reported by the planner of the supervisor's group while this plan was
written, and reproduced here. `init_ledger` refuses a start without
`--resume` when `state.json` exists, but the attended path calls it only
when the file is absent. The refusal is made once more where the driver
already refuses "--resume but no ledger", after the governance checks and
before the admission gate, the ledger and preflight: nothing of this start
has written a ledger by then, so a `state.json` there is an earlier run's.
`init_ledger` keeps its own refusal for two starts that race.

## Messages that one run can print together

| When | Lines | Agreement |
|---|---|---|
| `--resume` refused by FR-7 | only FR-7's message; nothing else of the run has started | it gives the steps of the lost phase start's message, in the same order and words |
| A phase start lost and a completed phase before it | FR-7's refusal comes first and alone; once the old history is back, the phase start is in it too | following FR-7's step (2) takes the branch to the newest reflog entry that has the reviewed commit, which is the entry the lost phase start's message names when the phase had started before the rewrite |
| A clean rebase with a completed phase | the resume's existing lines on the lost phase start; `review_start_moved` for the phase in progress only if it starts after the rebase; under `pr` the rejected push's message | the rejected push's message tells the owner to check that the branch has every completed phase; the driver has checked their commits at this resume, which the guide now says |
| Work committed by hand over an earlier attempt | on the resume, `hand_work_not_taken` (the resume's measure leaves the earlier attempt out), the build session, then `hand_work_taken`; `review_start_moved` was printed when the phase first started | "the review covers every commit since the phase start" stays true: the review starts before it |
| A completed phase's last commit amended while the next phase is stopped | FR-7's refusal, alone. Before this change: the lost phase start's lines and stop | both give the same four steps and the same `git cherry-pick -n` advice; the refusal comes before a session is spent |
| A merge after the run's last review | no stop; the next review's range holds what the merge brought | the message about a merge in the range is for a merge after the phase start, and is unchanged |

## Documentation

- "A Phase That Skips Its Tasks", "Earlier attempts": an attempt with no
  review record after it is put in the rerun's review.
- "Sessions, Resumes and Review Stops", "Work committed by hand after a
  stop": condition 4's remark and the third `git_anomaly` case.
- The same section, "A branch rewritten while the run is stopped": the
  sentence that says the driver does not look for a completed phase, and
  where the old history is put back for a completed phase.
- The same section, a new paragraph: the three rules, the two messages of
  FR-7, the ledger fields and events, and "What this does not cover" of the
  spec.
- "The Review View", the second staleness rule: one clause.
- Where the guide tells how a run is started again on a fresh ledger: that a
  start without `--resume` over a ledger is refused.
- Skill: step 4 (the earlier-attempt reason goes), step 5 (where the review
  starts, the review before landing), the resume section (the completed
  phase check).
- `CHANGELOG.md`: a new entry; in the entry "two more stops that needed a
  person's hands", the clause "or a named file was changed only by an earlier
  attempt, which the review would not show".

## Test strategy

New scenarios go in the "#629" section and use its helpers and the suite's
mocks. A reviewer profile that appends every request to one file shows what
each review was given; `MOCK_CLAUDE_ARGV_LOG` counts sessions. The stops
after a completed phase are made with what the suite already has: the phase
cap (`phases.max_phases`) between two phases, a milestone pause, a push
rejected because the remote branch has another commit. A branch is put back
with `git checkout --detach`, `git branch -f` and `git checkout`; no
scenario runs `git reset --hard`, `rm -rf` on anything but its own temporary
directories through the suite's cleanup, or any push with a force flag.

Each message's steps are run as printed (the command is taken from the
output), under each profile it is printed for, to a landed run.

## What was tried

The prototype has every requirement but the documentation. Against it, with
the suite's mocks, in a copy outside the repository:

- The three reproductions of the spec no longer land unreviewed or
  incomplete work.
- The situations of SC-1 to SC-15 and SC-17 came out as the spec says, under the
  profiles each names. The refusal's steps were followed as printed to a
  landed run for a reset, for a changed phase commit and for a repository
  without the commits.
- The suite's scenarios were cut into eight consecutive sections, each run
  against the prototype and against the unchanged driver, and the outputs
  compared. Nine assertions differ, all in the two scenarios the spec
  replaces or re-fixtures (SC-3, SC-7). About 1,900 of the 2,384 assertions
  passed with both; the others fail in a cut section with both drivers,
  because the cut leaves out setup the sections share, and were not judged.
  No scenario met the refusal of FR-17.

Not tried: the whole suite; Linux; the `merge` and `unattended` profiles; the
Pi and Codex backends; a real reviewer; the force push the messages leave to
the owner.

## test.command

The command of `specs/driver-incomplete-and-manual-commit/automation.json`,
unchanged: the generated-file check, the docs gate and site content step,
the pinned-count comparison, the two gate suites and the driver suite, under
a throwaway `HOME` with failing `cmux` and `osascript` stubs. The planner
ran every part except the driver suite.

## Phases

One. The driver suite takes about 45 minutes and runs after the build and
after every fix.

## Risks

- **An existing scenario that commits by hand after a completed phase, or
  starts twice over one ledger,** now behaves differently. The cut sections
  showed none beyond the two the spec names, but about a fifth of the
  suite's assertions could not be judged that way.
- **A longer diff.** A moved review start can pass `review.diff_max_lines`;
  the request is cut there as today.
- **A reviewer that reads the earlier attempt as out of scope.** The
  paragraph of FR-11 is the guard; no real reviewer was tried.
- **`git cherry` on a long history.** It compares the commits that only one
  side has; after a rebase onto a far newer base that is every upstream
  commit since the fork.
- **The base branch moves** in the shared files (`CHANGELOG.md`,
  `docs/auto-build.md`, the pinned count). Line numbers are not given here,
  and the pinned count must be computed, not copied.
