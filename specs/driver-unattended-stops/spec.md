---
spec_mode: full
feature_id: driver-unattended-stops
risk_category: integration
status: approved
date: 2026-12-24
issue: https://github.com/gosha70/code-copilot-team/issues/629
---

# Spec: stops of the auto-build driver found in an unattended batch (issue #629)

Issue #629 lists five things that stopped an auto-build run, or let a defect
through, while seven issues were built unattended on 2026-12-23, and two
smaller ones. Each needed a person's hands. This change settles the three
that are driver defects with a clear fix (items 1, 2 and 3), gives the person
deciding a review stop the one fact the issue asks for (item 4, the smaller
of its two options), and documents what `test.command` has to cover (part of
item 5). It leaves the rest open and says so below. The pull request closes
no issue.

Items 1 to 4 were reproduced on this branch (master `b7ee26e`) with the
driver suite's mock sessions before this spec was written; "Today" in each
section is what that reproduction showed.

No gate is weakened. The origin gate, the review gate and the test gate judge
exactly what they judge today. What changes is what a session is told, what
the driver does with a session's edits to two files, what the driver does
with its own review record on one resume, how many test-fix attempts follow a
review fix, and what a review stop reports.

## User Scenarios

### US1: A session's edit to the plan does not stop the run (Priority: HIGH)

**Given** a run whose plan has an origin and a fresh alignment record
**When** a build or fix session adds a sentence to `plan.md` or `spec.md`
**Then** the driver puts the file back as committed before it tests, commits
or reviews anything, records that it did, and the run goes on; the origin
gate still runs after the phase and passes because the two files are as the
owner left them

### US2: A resume from an origin stop does not trip on the driver's own files (Priority: HIGH)

**Given** a run parked `origin_gate` after a phase whose review had passed
**When** the owner commits a fresh alignment record and runs `--resume`
**Then** the driver commits the phase's review record itself and the run
goes on, with no commit made by hand

### US3: A review fix that breaks the tests gets one repair attempt (Priority: MEDIUM)

**Given** a review-fix session that leaves `test.command` failing (for
example it added assertions and moved one of two pinned counts)
**When** the driver runs the tests after it
**Then** one test-fix session is given the failing output, and the run parks
`test_failure` only if the tests still fail after that

### US4: A review stop says whether the reviewer kept moving (Priority: MEDIUM)

**Given** a run stopped as `review_breaker` after several review rounds
**When** I read the stop
**Then** it says, for each round, how many blocking findings were about a
place no earlier round had named and how many were about a place an earlier
round had named, so I can tell "the code is not converging" from "the
reviewer raises something new every round"

## Requirements

"The spec files" below means the feature's own `spec.md` and `plan.md`, in
the directory the driver already reads them from (`specs/<feature-id>/`, or
the pitch directory for a Shape-Up pitch).

### Item 1: a session's edit to the spec files

Today: the build session's edit to `plan.md` is committed with the phase,
and the phase gate parks `origin_gate` ("alignment record older than plan.md
(stale)").

- **FR-1** When a build, test-fix or review-fix session returns to the
  driver, an uncommitted change it left in a spec file that HEAD has (an
  edit or a deletion) is undone: the file is put back as HEAD has it. This
  happens before the driver tests, commits or reviews anything the session
  wrote.
- **FR-2** The same is done at every stop where the driver already discards
  a session's uncommitted `tasks.md` edit (a stop during a phase, a signal
  that ends a session, a session whose commits could not be recorded), so
  that a stop never leaves a session's edit to a spec file in the working
  tree for the owner to commit as their own.
- **FR-3** Each file put back is journaled as `session_spec_edit_discarded`,
  naming the file, and reported on stderr. If a file cannot be put back the
  driver journals `artifact_error` and goes on; the origin gate then decides
  as it does today.
- **FR-4** A spec file that HEAD does not have is not removed. A change the
  session committed itself is not undone. In both cases the origin gate
  decides, as today.
- **FR-5** The build prompt, the test-fix prompt and the review-fix prompt
  each say: do not edit this feature's `spec.md` or `plan.md`; the driver
  discards such an edit; if one of them is wrong or a finding asks for a
  change to it, say so in the final message (and, in a review-fix session,
  dispose the finding `deferred` with what should change) so the owner can
  decide.
- **FR-6** `tasks.md` is handled as today: an uncommitted session edit is
  discarded at a stop and is not touched when a session returns.

### Item 2: the review record after an `origin_gate` stop

Today: after the owner commits a fresh alignment record, `--resume` prints
`origin gate cleared (exit 0)` and then refuses with `Error: worktree is not
clean`. The only uncommitted path is the driver's own
`specs/<feature-id>/collaboration/` directory, and every further `--resume`
refuses the same way.

- **FR-7** When `--resume` finds an `origin_gate` stop whose origin check now
  passes, and the stopped phase's review had finished, the driver commits
  that phase's review record before it goes on: the file the ledger names as
  the phase's review record and `collaboration/build-review.md`, and nothing
  else. The commit is journaled as `review_record_committed`.
- **FR-8** The commit is made only on the run's own branch. With nothing
  pending (an `origin_gate` stop at preflight, or a record already
  committed), nothing is committed and the resume behaves as today.
- **FR-9** A git failure in that commit refuses the resume and leaves the
  stop unresolved, as the other resume arms do for their own commits.
- **FR-10** Any other uncommitted path is left alone, and the resume then
  refuses on the unclean tree as it does today.

### Item 3: tests that fail after a review fix

Today: the run parks `test_failure` ("tests failed after review fix") the
first time, with the fix session's work uncommitted.

- **FR-11** When `test.command` fails after a review-fix session, the driver
  runs one test-fix session, given the failing command and the tail of its
  output as the test-fix session after a build is, and runs `test.command`
  again. If it passes, the round goes on as if the first run had passed, and
  the one fix commit holds both sessions' work.
- **FR-12** If the tests still fail, the run stops as `test_failure`. The
  detail still contains the words `tests failed after review fix` and names
  the phase, the round and the last log; the history records that one
  test-fix session ran.
- **FR-13** There is one such attempt for each review-fix session. It does
  not count as a review-fix session against
  `build.max_fix_sessions_per_phase` in the review loop; it is added to the
  phase's `fix_sessions` count in the ledger, as a test-fix session after a
  build is. It is a session like any other: spend is checked before it, its
  cost is debited, the rule for a session that did not finish applies, and
  the phase's guidance block is in its prompt.
- **FR-14** Each run of `test.command` after a review fix is journaled as
  `review_fix_tests` with the phase, the round, the attempt, the exit code
  and the log. The existing `phase_tests` event and the phase's `test_rc` and
  `test_log` fields keep their meaning (the test gate after the build) and
  are not written here.
- **FR-15** The review-fix prompt says that the driver runs the project's
  test command after the session, and that a change to the tests must also
  update every place the project pins their number or lists them.

### Item 4: what a review stop reports

Today: the stop says `max fix sessions (N) exhausted in phase P` and nothing
about the findings.

- **FR-16** A `review_breaker` stop raised by the review loop, either the
  driver's own (fix sessions exhausted) or one the review runner tripped,
  carries a count for each round that has a findings file in the live review
  state (`.cct/review/`): the number of findings of severity `blocking` in
  that file, how many of them are **new** and how many **repeated**. A finding is
  repeated when an earlier round had a finding with the same file, category
  and location, which is the identity the review runner already keeps for
  its stale-finding breaker (the repeat key in the review state); otherwise
  it is new. A reworded finding about the same place is therefore repeated,
  and a finding about another place in the same file is new.
- **FR-17** The counts are in the stop's history as `review_rounds`, a list
  of `{round, blocking, new, repeated}`, and in one clause of the stop's
  detail, so the terminal line, the run report and the notification show
  them. Under `unattended` the termination carries the same detail and
  history.
- **FR-18** The counts never change whether a stop happens, which stop it
  is, or what `/review-decide` may do with it. If they cannot be computed
  (the review state or a findings file is missing or unreadable, or a
  finding has no repeat key), the stop is raised as today, `review_rounds`
  is `null`, and the detail says the counts could not be computed.

### Item 5 (part): what `test.command` has to cover

- **FR-19** `docs/auto-build.md` says that `test.command` is the only
  project check the driver runs: a check that CI runs and `test.command`
  does not (a documentation build, a link check, a generated-file check) is
  first seen on the pull request, so it belongs in `test.command`.

### Documentation

- **FR-20** `docs/auto-build.md` and the auto-build skill describe FR-1 to
  FR-18 as behaviour, and the changelog has an entry under `[Unreleased]`.

## Constraints

### What stays open in issue #629

| Item | Status after this change |
|---|---|
| 1. A session edits `plan.md` | Settled for an uncommitted edit (FR-1 to FR-6). A session that commits the edit itself, or a `test.command` that writes the file, still reaches the origin gate, which stops the run as it should. |
| 2. Review record untracked after `origin_gate` | Settled for `origin_gate` (FR-7 to FR-10). By reading the code, a `cap_exceeded` stop raised between a passed review and the phase gate leaves the same record uncommitted. That case was not reproduced and is not changed here. |
| 3. Pinned count moved in one place | The driver half is settled (FR-11 to FR-15). A session that leaves the tree dirty at a `test_failure` stop still has to be committed or discarded by a person before `--resume`; that is the documented rule for `test_failure`. |
| 4. New blocking findings every round | Reporting only (FR-16 to FR-18). The other option, telling the reviewer to raise only what an earlier fix introduced or left open, changes what the gating reviewer is asked to judge. That is the owner's decision and is not made here. |
| 5. Docs site build outside the gates | Documentation only (FR-19). `site/build-content.mjs` still reads link syntax inside code spans, and `scripts/check-doc-accuracy.sh` still does not run the content step. Both are changes to the docs site and the docs gate, not to the driver, and belong in their own pull request. |
| A session cannot edit files under `claude_code/.claude/` | Open. The edit tool refuses the path as sensitive. The right answer is a permission the owner grants; a prompt that tells a session to write the file another way would route around that check. |
| `cooldown-supervisor.sh` always passes `--resume` | Open. Whether the supervisor may start a run that has no ledger, under its default `unattended` profile, is a decision about its posture. |
| Seen on 2026-12-24, after the issue was filed: test-fix sessions against a failure no session can fix | Open, recorded here only. A build session that was refused an edit for permission reasons said so with an `AUTO-BUILD-INCOMPLETE:` line; the tests then failed, the driver ran all three test-fix sessions, parked `test_failure`, and the resume refused on the tree the sessions had left. The driver reads that line only after the tests pass. Reading it earlier changes which stop a phase gets under each profile, so it is not a small change and is not planned here. |

### What NOT to build

- No change to `scripts/check-origin-alignment.sh`, to the origin gate's
  exit codes, or to when the gate runs.
- No change to the review runner (`scripts/review-round-runner.sh`), to the
  review request, or to any breaker's threshold.
- No change to `site/`, `scripts/check-doc-accuracy.sh` or
  `scripts/cooldown-supervisor.sh`.
- No file under a `.claude/` directory is changed. The skill's generated
  copies that this change touches are outside it.
- No new key in `automation.json`, no new command-line option.
- No general "commit whatever the driver left" step on resume: FR-7 names
  two files.

### Other constraints

- bash 3.2, as the rest of the driver.
- A run that meets none of these cases behaves as before, with one
  exception: the three prompts carry the new sentences (FR-5, FR-15).
- A stop's reason is never changed by this work.

## Key Entities

- **Spec files**: the feature's `spec.md` and `plan.md`, the two files the
  origin gate compares the alignment record with.
- **Review record**: the file the ledger names in
  `.phases[n].review_record`, with `collaboration/build-review.md`.
- **Repeat key**: the identity of a finding's place (file, category,
  location) in `.cct/review/state.json`.
- **`review_rounds`**: the per-round counts in a `review_breaker` stop's
  history.

## Success Criteria

All are assertions in `tests/test-auto-build-loop.sh`, run with the suite's
mock sessions and reviewers, except SC-14.

- **SC-1** A fixture with an origin issue and a fresh alignment record, and
  a build session that writes its file and appends to `plan.md`: the run
  lands (exit 0), no stop is recorded, the phase commit does not contain
  `plan.md`, `plan.md` at HEAD is what it was before the run, and
  `session_spec_edit_discarded` is journaled naming it.
- **SC-2** The same for a review-fix session that appends to `spec.md`
  (reviewer fails once, then passes): the fix commit does not contain
  `spec.md` and the run lands.
- **SC-3** The same for a test-fix session after a build that appends to
  `plan.md`.
- **SC-4** A session that ends in a stop (a result the driver refuses) and
  left an edit in `plan.md`: after the stop `git status` shows no change to
  `plan.md`.
- **SC-5** In a fixture whose plan needs no `spec.md` and whose HEAD has
  none, a session that creates `spec.md`: the file is still there after the
  session returns (FR-4).
- **SC-6** The build prompt, a test-fix prompt and a review-fix prompt saved
  in the ledger each name `spec.md` and `plan.md` and say the driver
  discards the edit; the review-fix prompt also carries FR-15.
- **SC-7** A session that commits its own edit to `plan.md`, with a passing
  review: the run parks `origin_gate` after the phase (the gate holds).
  After a fresh alignment record is committed, `--resume` lands the run
  (exit 0); the review record is in a commit, the tree is clean, and
  `review_record_committed` is journaled.
- **SC-8** The same stop with one more untracked file in the spec directory:
  `--resume` does not commit that file and refuses on the unclean tree.
- **SC-9** A review-fix session that breaks `test.command` and a test-fix
  session that repairs it: the run lands, exactly one more session ran, the
  fix commit holds both sessions' changes, `review_fix_tests` is journaled
  twice (a failure, then a pass), and the phase's `fix_sessions` is 1.
- **SC-10** A review-fix session that breaks `test.command` and a test-fix
  session that does not repair it: the run parks `test_failure`, the detail
  contains `tests failed after review fix`, and exactly one test-fix session
  ran. The existing test of the discarded `tasks.md` edit at this stop still
  passes.
- **SC-11** A reviewer that raises the same blocking finding every round:
  the `review_breaker` stop's `review_rounds` gives round 1 as one new and
  every later round as one repeated, and the detail carries the counts.
- **SC-12** A reviewer that raises a blocking finding about a different file
  every round: every round is one new, none repeated.
- **SC-13** A `review_breaker` stop tripped by the review runner carries
  `review_rounds` too. With an earlier round's findings file removed before
  the stop, the stop has the same reason, `review_rounds` is `null`, and the
  detail says the counts could not be computed.
- **SC-14** `docs/auto-build.md`, the skill and its generated copies, and
  the changelog describe the behaviour; `bash scripts/generate.sh` leaves
  nothing to commit; `bash scripts/check-doc-accuracy.sh` and the site
  content step pass.

## Decisions taken without the owner

1. **The pull request closes no issue.** Items 4 and 5 and the two smaller
   ones are not settled (table above), so `pr.closes` is `"none"` and issue
   #629 stays open for the owner to split or close.
2. **A session's edit to a spec file is discarded whatever the plan's origin
   type, and even if a task row names the file.** With `origin: type:
   internal` such an edit lands today; after this change it does not. The
   two files are the owner's in every run, and one rule is simpler to trust
   than a rule with exceptions. A phase whose task is to edit its own plan
   will lose that edit and be reported by the task check: it stops as
   `incomplete_phase` under `pr`, `merge` and `unattended`, and is noted
   (`task_check_noted`) while the run goes on under `advisory`. A phase that
   changed nothing else stops before the task check, under every profile,
   because there is nothing to commit.
3. **The review record is committed on resume, not at the stop.** The resume
   is where the refusal is, it also repairs runs that are already parked,
   and a stop stays a step that commits nothing under the attended profiles.
4. **One test-fix attempt after a review fix**, as the issue asks, not the
   `build.max_fix_sessions_per_phase` attempts the build gets: a review
   round already has its own limit.
5. **Item 4 is answered with counts, not with a change to the review
   request.** "New" and "repeated" use the runner's existing repeat key, so
   no second notion of "the same finding" is introduced.
6. **Item 5 gets a paragraph in the guide and no code.**
7. **The two smaller items are left open**, for the reasons in the table.
