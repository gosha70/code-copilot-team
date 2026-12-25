---
spec_mode: full
feature_id: driver-incomplete-and-manual-commit
risk_category: integration
status: approved
date: 2026-12-24
issue: https://github.com/gosha70/code-copilot-team/issues/629
---

# Spec: two more stops of the auto-build driver (issue #629)

Issue #629 collects driver stops that needed a person's hands. Pull request
#634 settled some of them and recorded one more as open. The run of issue
#630 then showed that one again and a second behind it. This change settles
those two:

1. A build session says it could not do a task, the tests fail because of
   it, and the driver still runs every test-fix session and stops as
   `test_failure`, never mentioning what the session said.
2. A person commits the missing work and runs `--resume`; the driver starts
   the phase's build session again, the session has nothing left to change,
   and the run stops as `git_anomaly`, every time.

The pull request closes no issue.

## What was seen and reproduced

In the ledger of the #630 run (`advisory` profile): `phase_tests` fails four
times, three test-fix sessions each report that the edit is refused, the run
parks `test_failure`; the next day `resumed` ("tests green after manual
fix"), a new build session, tests green, and `git_anomaly` ("phase 1 build
session produced no changes").

Both were reproduced on this branch (`d98488f`) with the suite's mocks,
under `advisory` and `pr`: one build session plus every allowed test-fix
session, then `test_failure`; after a commit by hand, `--resume` ran one
session and stopped as `git_anomaly`; a further `--resume` did the same.

What the driver does with the session's line today:

| Tests after the build session | `advisory` | `pr`, `merge`, `unattended` |
|---|---|---|
| pass, something changed | the task check notes the gap, the run goes on | stops as `incomplete_phase` |
| pass, nothing changed | stops as `incomplete_phase` | the same |
| fail | line not read; test-fix sessions, then `test_failure` | the same |

Only the last row changes.

## Terms

- **The incomplete line**: a line of a build session's final message that
  starts with `AUTO-BUILD-INCOMPLETE:`, read as the task check reads it
  today (`session_incomplete_note`).
- **Phase start**: the commit the phase started at, in the ledger as
  `phase_base_ref`. The phase's review diff and task check start there.
- **Spec directory**: the feature's own `specs/<feature-id>/` or pitch
  directory.
- **Commit by hand**: a commit after the phase start that no driver commit
  and no recorded session made (`is_session_commit` says no), that is not a
  merge, and that changes a path outside the spec directory. The driver
  knows who committed, not who wrote the content: such a commit may hold a
  session's uncommitted work too, and the committer may be another agent.
- **The phase's whole work**: every file the uncut task rows of the phase
  name differs between the phase start and HEAD, and at least one commit
  after the phase start that neither the driver nor a recorded session made
  changed it. A file that only a session's own commit changed does not count
  until a commit by hand changes it too. The first half is the task check's own
  measure, without its allowance for an earlier attempt's commits before the
  phase start.

## User Scenarios

### US1: A session that says what it cannot do stops the phase at once (Priority: HIGH)

**Given** a build session that ends with the incomplete line
**When** `test.command` fails after it
**Then** the run stops as `incomplete_phase`, with the session's words, no
test-fix session run, and a message that says the work is uncommitted and
what to do next

### US2: Work committed by hand carries the phase on (Priority: HIGH)

**Given** a phase stopped before its phase commit, and a person who has
committed the whole phase on the run's branch with the tests green
**When** they run `--resume`
**Then** no build session runs; the phase goes on to its task check, its
review over everything since the phase start, and its phase gate; the ledger
and the summary say the work was committed by hand

### US3: Part of the work committed by hand is kept and the rest is built (Priority: MEDIUM)

**Given** the same stop and commits that leave a file of a task row unchanged
**When** they run `--resume`
**Then** the driver says which files are missing and runs the build session
as today; the review covers the commits by hand and the session's work

## Requirements

### Stop 1: the incomplete line when the tests fail

- **FR-1** When `test.command` first fails after a phase's build session and
  that session's result has the incomplete line, the run stops as
  `incomplete_phase`, under every profile, before any test-fix session.
- **FR-2** The stop's detail has the session's line, the exit code and log of
  `test.command`, and says that no test-fix session was run and that the
  session's work is uncommitted in the working tree. It names the ways on:
  finish the work, or state the cut in `tasks.md` as the existing message
  says, commit it all on the run's branch, then `--resume`; or remove what
  stopped the session, discard the uncommitted work, then `--resume` to run
  the build session again. As in the existing message, it says `--resume` is
  for attended profiles.
- **FR-3** The stop's history has `session_note`, an empty `untouched` list,
  `last_log`, `test_rc` and `fix_sessions` (0). `phase_tests` and the
  phase's `test_rc` and `test_log` are recorded for the failure as today.
- **FR-4** With passing tests, or without the incomplete line, nothing
  changes: the table above holds, and the test-fix sessions run as today.

### Stop 2: a resume after commits by hand

- **FR-5** `--resume` from a `test_failure`, `git_anomaly` or
  `incomplete_phase` stop of a phase with no phase commit takes the work
  committed by hand as the phase's work when all of these hold:
  1. there is at least one commit by hand since the phase start;
  2. the phase start is an ancestor of HEAD and no merge commit lies
     between them;
  3. the tree outside the spec directory differs between the two;
  4. the commits are the phase's whole work;
  5. `test.command` passes on HEAD.
- **FR-6** Then no build session runs for the phase. HEAD is recorded as the
  phase's commit, and the phase goes on to its task check, review and phase
  gate as after a build session's commit. The review's base is the phase
  start, so every commit since is in the reviewed diff.
- **FR-7** When there are commits by hand but condition 2, 3 or 4 does not
  hold, the driver says why on stderr, journals `hand_work_not_taken` with
  the reason, and the phase's build session runs again as today. A group
  whose rows name no file cannot meet condition 4 and takes this path. When
  the phase start is not an ancestor of HEAD, the way on of FR-10 is given
  here too, before the session runs, also with no commit by hand; the resume
  is not refused, because a session that still builds something completes the
  phase. The run then lands where the driver does not push. Under `pr` and
  `merge` the push of the rewritten branch is rejected and the run stops as
  `git_anomaly`. A failed push says so when the remote branch, as last pushed
  or fetched, has commits HEAD does not: to fetch and look at them first,
  because they can be someone else's, to check that the branch has every
  phase the run completed, which an older history may not, and that only the
  owner force-pushes. The line before the session says that the way on of FR-10 is
  for a session that changes nothing.
- **FR-8** When condition 5 alone fails, `--resume` refuses with the log
  named and the stop unresolved, as `test_failure` does today. The tests are
  not run a second time when that resume has already run them.
- **FR-9** With no commit by hand (nothing committed, or only files in the
  spec directory, such as a cut line), the resume is as today.
- **FR-10** When a build session finishes, the tests pass, it changed
  nothing, it did not write the incomplete line, and commits by hand meeting
  conditions 1 to 3 exist, those commits become the phase's commit as in
  FR-6 instead of a `git_anomaly` stop. The task check then judges missing
  files as it always does. The run stops as `git_anomaly` as today, with the
  reason added to the detail, when:
  - HEAD moved while this attempt ran: the detail says to look at what was
    committed, to commit on top of it to change it, and to run `--resume`;
  - condition 2 or 3 fails; for a merge the detail says to take the merge out
    of the branch before `--resume`, which needs the owner's own force push
    when the branch is already pushed (`pr` and `merge`). When the phase start
    is not an ancestor of HEAD (the branch was rebased, amended or reset), the
    driver does not move it, because the review starts from it: the detail
    names the branch's last commit that has it, with no merge between, from
    the branch's reflog, or says to find that commit with `git reflog`, and
    says how to put that history back and carry later commits over. It says so
    with no commit by hand too;
  - a file an uncut task row names is unchanged since the phase start and
    only the task check's allowance for an earlier attempt would count it:
    the phase's review would not show it. The detail names those files and
    what can be done about them.

  A phase commit that fails for a git error is never replaced this way.
- **FR-11** `build_session_error` stays as documented: the session did not
  finish, so its resume runs the build session again (FR-10 may then apply).
- **FR-12** When FR-5 applies and the phase's last build session had written
  the incomplete line, the resume is the owner's decision on it, as it is
  today when the phase commit exists: `task_check` is `owner_resolved`, the
  line is kept in `task_gaps`, and the accepted cuts are frozen. Without the
  line the ordinary task check runs.

### What the records say

- **FR-13** Taking the work is journaled as `hand_work_taken`, naming the
  phase, each commit by hand, the HEAD taken, and any commit a session made
  itself that lies in the same range. The phase in `state.json`
  has `hand_commits`, the list of those commits, and `commits` has them and
  the HEAD taken, with that HEAD last and none twice.
- **FR-14** On an FR-5 resume the phase's `test_rc` and `test_log`, and a
  `phase_tests` event that says the run followed work committed by hand,
  give the passing run. Its log is in the phase's ledger directory under a
  name starting `test`, and does not overwrite a log an earlier stop names.
- **FR-15** When commits by hand exist and a build session's own phase
  commit follows them (FR-7), `hand_commits` is recorded too. With a merge
  since the phase start, or a phase start that is not an ancestor of HEAD, it
  is not, because other people's commits cannot be told from the ones made
  here; `hand_commits_merged` is `true` instead. No message lists commits by
  hand in either case.
- **FR-16** The phase's entry in `automation-summary.md` has one line naming
  the commits by hand when `hand_commits` is not empty, or saying that a
  merge or a rewritten history keeps them from being listed when
  `hand_commits_merged` is set.

### Documentation

- **FR-17** `docs/auto-build.md`, the auto-build skill (its loop steps and
  its resume table) and `CHANGELOG.md` describe the above. Sentences there
  that say the build session always runs again after such a stop are
  corrected, including the guidance inbox's: a phase continued from work
  committed by hand composes no build prompt, so it reads no waiting note.

## Constraints

### What this does not cover

- A test-fix session that finds the failure unfixable is not asked for, or
  read for, the incomplete line. Without the line from the build session all
  allowed test-fix sessions run, as today.
- "Whole work" is a check of changed files, not of content. A file touched
  but half done passes it, as it passes the task check today; the tests and
  the reviewer are what judge content.
- The driver cannot tell an unrelated commit, a cherry-pick or a
  fast-forwarded branch from the phase's work: every commit since the phase
  start without a merge is reviewed as part of the phase.
- A commit whose subject carries `[auto-build]`, or that an interrupted
  driver had to attribute to a session, does not count as made by hand.
- `unattended` runs terminate on these stops and are not resumable, as today.

### What stays open in issue #629

What the gating reviewer is told to judge, permission for a session to edit
files under `.claude/`, and the supervisor always passing `--resume`: each is
the owner's decision. The docs site item is being built on another branch.

### What NOT to build

- No new option, no new `automation.json` key, no new stop reason.
- No change to the origin, review or coverage gate, or to the review runner.
- No commit of the session's partial work by the driver at a stop.
- No change to Session Analytics or Studio.
- No file under a `.claude/` directory.
- bash 3.2, as the rest of the driver.

## Success Criteria

Assertions in the "#629" section of `tests/test-auto-build-loop.sh`, with
the suite's mock sessions and reviewers, except SC-13.

- **SC-1** Under `advisory` and under `pr`: a build session with the
  incomplete line and failing tests stops (exit 4) as `incomplete_phase`;
  exactly one session ran; the detail has the session's words and says the
  work is uncommitted; the session's file is still uncommitted in the tree.
- **SC-2** Failing tests without the line still run the allowed test-fix
  sessions and stop as `test_failure`.
- **SC-3** From SC-1's stop, the missing file is written, everything is
  committed, and `--resume` lands the run (exit 0) with no session run,
  `task_check` `owner_resolved`, under both profiles.
- **SC-4** From SC-2's stop, the same: the run lands with no session run,
  `hand_work_taken` names the commit, `hand_commits` holds it, `test_rc` is
  0, the summary names the commit, and the captured review request contains
  a line that only the commit by hand added.
- **SC-5** A commit by hand that leaves a task row's file unchanged:
  `hand_work_not_taken` names the file, one build session runs, the run
  lands, and the review request holds both the hand-made and the session's
  content; `hand_commits` is recorded.
- **SC-6** A commit by hand of the whole phase plus a merge of another
  branch: the work is not taken, and the `git_anomaly` detail gives the merge
  as the reason. When part of the phase is committed by hand with a merge and
  the build session builds the rest, the run lands, `hand_commits` is not
  recorded and the summary says why.
- **SC-7** A task group with no File(s) column: the build session runs once,
  changes nothing, and the commits by hand are taken; the run lands.
- **SC-8** From SC-1's stop, the partial work discarded and only a cut line
  committed: the build session runs again.
- **SC-9** From SC-1's stop, everything committed but tests still failing:
  `--resume` refuses (exit 1), no session runs, the stop stays unresolved.
- **SC-10** A `git_anomaly` stop ("produced no changes"), then the phase
  built and committed by hand: `--resume` lands with no session run. With no
  commit by hand, the stop and its detail are as today.
- **SC-11** A build session that commits its own work, with nothing left to
  commit: still `git_anomaly`, also after `--resume`, and also when part of
  the phase was committed by hand before it. An unrelated small commit by
  hand after it does not make its files the person's work: the build session
  runs again, and only when it changes nothing are the commits taken (FR-10),
  with the session's commit named in `hand_work_taken`. A person who changes
  its files in a further commit is taken with no session run.
- **SC-12** On a fresh ledger started with `--start-phase` over an earlier
  attempt whose commits already hold every file, a stop and a small commit
  by hand: the work is not taken as whole (the earlier files are outside the
  review's diff), the build session runs, and when it changes nothing the run
  stops as `git_anomaly` naming the earlier file. Once a commit by hand
  changes that file too, `--resume` lands the run and the file is in the
  review request.
- **SC-13** The existing suite passes with no assertion loosened,
  `bash scripts/generate.sh` leaves nothing to commit, and the docs gate and
  site content step pass.
- **SC-14** Under `advisory` and `pr`: the branch rebased after a stop, with
  the whole phase committed by hand. `--resume` stops as `git_anomaly`, and
  the detail names the branch's last commit before the rebase; its way on,
  with a commit made after the rebase carried over, lands the run with no
  session run and nothing of the upstream's in the review request. The same
  for work amended into the driver's commit the phase started at. With part
  of the phase by hand and a rebase, a session that builds the rest lands
  under `advisory`, and no commit is recorded or listed as made by hand;
  under `pr` the run stops at the rejected push with the way on, and the
  remote keeps the old history. A push that fails for another reason gives
  no such advice.

## Decisions taken without the owner

1. **The line and failing tests always stop the phase**, even if the failure
   may be about another task. The driver cannot tell which it is, and under
   `pr`, `merge` and `unattended` the phase would stop at the task check
   anyway. The cost: under `advisory`, a run whose failure a test-fix session
   could have repaired now stops where it might have landed with a noted gap.
2. **`incomplete_phase` under `advisory` too.** The gap can be noted when the
   tests pass; with failing tests the run cannot go on.
3. **Partial work reruns the build session** instead of refusing the resume.
   That is today's behaviour and still builds the rest.
4. **A merge since the phase start keeps the work from being taken**, because
   the driver cannot separate the phase's commits from the merged ones.
5. **`git_anomaly` is included**, so a run already parked by the second stop,
   as #630's was, gets a way on.
6. **An owner who resumes over the line leaves the phase's hill chart scopes
   held**, as in the existing `owner_resolved` case.

## The test that failed once

`tests/test-auto-build-loop.sh`, "corrupt frozen contract error message",
failed once in a full run on a loaded machine. No cause was found, so nothing
is changed. The assertion compares a captured string in the shell (no pipe),
the output is captured whole by `run_driver`, and the fixture's directory is
its own. Run alone, six copies at a time, it passed 72 of 72. The failing
run's output was not kept, and the assertion does not print what it got.
