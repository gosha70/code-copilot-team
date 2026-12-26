---
spec_mode: full
feature_id: driver-lands-reviewed-work
risk_category: integration
status: approved
date: 2026-12-25
issue: https://github.com/gosha70/code-copilot-team/issues/629
---

# Spec: what an auto-build run lands was reviewed

The auto-build driver promises that what a run lands was tested and
reviewed. Two cases break the second half:

1. **A rerun over an earlier attempt.** A phase is started again on a fresh
   ledger (`--start-phase`) while an earlier attempt's commits are on the
   branch. The task check counts the files that attempt changed, but the
   phase's review starts at the new phase start, so the earlier attempt's
   work is in no review request.
2. **A completed phase is taken on trust.** `--resume` skips a phase the
   ledger has as done without looking at the branch. After a reset, the run
   lands without the phase's work. After a commit by hand between two phases,
   or after the last one, the run lands with a commit no review saw.

A third defect came in while this was planned, from the group working on the
supervisor, and is small enough to ride along:

3. **A start without `--resume` over a ledger that exists is not refused** on
   the attended profiles. It runs over the stopped run's ledger.

The pull request closes no issue. Issue #629 stays open.

## What was seen and reproduced

All on this branch at `5feb38b`, with the suite's mock sessions and
reviewers, in a copy outside the repository.

| Case | Steps | Result with the driver as it is |
|---|---|---|
| 1, `advisory` and `pr` | One phase, two files. Attempt 1 commits both and stops before its review passes. The ledger is removed; `--start-phase 1`; the session adds one line to one file | exit 0; the review request has the one line; the other file's content is in it 0 times; under `pr` it is pushed |
| 2, `pr` | One phase completes; the push is rejected. The branch is put back to before the phase; `--resume` | exit 0, a pull request opened, the phase's file not on the remote, no session and no review run |
| 2, `advisory` | Two phases; the run stops between them (phase cap). The branch is put back to before phase 1; the cap is raised; `--resume` | exit 0, "2 phase(s)", phase 1's file not in the tree |
| 3, `advisory` and `pr` | A run stops as `test_failure`. The driver is started again without `--resume` | the stopped ledger's status becomes `testing`, three sessions run, the attempt parks into a private `.attempt-…` directory, and the first stop stays unresolved. With `--start-phase 1` and a session that builds the phase, the run lands over the stopped ledger |

## Terms

- **Phase start**: the commit a phase started at, `phase_base_ref` in the
  ledger. It does not change in this spec.
- **Review start**: the commit a phase's review diff starts at. Today it is
  always the phase start.
- **Spec directory**: the feature's `specs/<feature-id>/` or pitch directory.
  Every commit the driver makes for its own records changes files there only.
- **Phase commit of an attempt**: a commit whose subject is
  `feat(<feature-id>): phase <n> — <title> [auto-build]`, the test the task
  check's allowance for earlier attempts already uses.
- **Review record of a phase on the branch**: a commit whose subject is
  `docs(<feature-id>): phase <n> review artifact [auto-build]`. The phase
  gate makes it after the phase's review passed or a person approved a
  bypass, and at no other time.
- **The run's last review**: the commit the last review of this run ended at,
  `reviewed_head` in the ledger (FR-5).
- **Commits of a completed phase**: the commits after its phase start up to
  and including its `last_reviewed_ref`.

## User Scenarios

### US1: A rerun's review shows the earlier attempt no review saw (Priority: HIGH)

**Given** a phase started on a fresh ledger, with an earlier attempt at the
same phase on the branch that no review record of the phase follows
**When** the phase is reviewed
**Then** the review request holds that attempt's changes as well as the
rerun's, and the run goes on as it does today, with no stop and no person

### US2: A rerun over a reviewed attempt runs as today (Priority: HIGH)

**Given** a phase started on a fresh ledger, whose earlier attempt on the
branch is followed by a review record of the phase
**When** the rerun's session builds its part
**Then** nothing changes: the task check counts the earlier files, the
review starts at the phase start, and the run lands

### US3: A completed phase whose commits left the branch stops the resume (Priority: HIGH)

**Given** a stopped run with a completed phase, and a branch that no longer
has that phase's commits or commits making the same changes
**When** the owner runs `--resume`
**Then** the resume is refused before anything runs, names the phase and the
commits, and gives a way on that ends in a landed run

### US4: What was committed after the last review is reviewed before it lands (Priority: HIGH)

**Given** a stopped run and a commit made on its branch after the run's last
review, between two phases or after the last one
**When** the owner runs `--resume`
**Then** the next phase's review starts at the run's last review, or, with no
phase left, the range gets its own review before the landing gates

## Requirements

### Where a phase's review starts

- **FR-1** The review start of a phase is fixed once, when the phase first
  starts on this ledger, and is kept in the ledger as
  `.phases[<n>].review_base_ref`. It is written for every phase, also when it
  equals the phase start. The gating review and every advisory review of the
  phase start their diff there. A phase the ledger already has without the
  field (a ledger from before this change) gets it on its next start by the
  same rules; they depend only on the phase start and the ledger's completed
  phases.
- **FR-2 (earlier attempt)** Among the commits after the place the feature
  branch left its base branch (the task check's history base) and up to the
  phase start, read oldest first: a phase commit of an attempt at this phase
  is *unreviewed* until a review record of this phase follows it. When an
  unreviewed one remains at the phase start, the review start is the parent
  of the oldest one.
- **FR-3 (after the run's last review)** When the ledger gives a last review
  (FR-5) and the tree outside the spec directory differs between that commit
  and the phase start, the review start is that commit. A difference that
  cannot be computed counts as a difference.
- **FR-4** When FR-2 and FR-3 both apply, the review start is FR-3's commit
  if it is an ancestor of FR-2's, else FR-2's. When neither applies it is the
  phase start, as today.

### The run's last review

- **FR-5** The ledger keeps `reviewed_head`, a commit. It is set to HEAD when
  a phase is marked done (the same write that sets `last_reviewed_ref`), when
  a recovery review of a resume ends, passed or accepted by a person, and its
  artifact is committed (the coverage recovery and the artifact recovery), and after FR-9's review. A
  ledger without it (from before this change) is read as the
  `last_reviewed_ref` of the completed phase that finished last
  (`finished.epoch`; without that field, the highest phase number).
  `last_reviewed_ref` keeps its meaning and its one writer.

### A completed phase on `--resume`

- **FR-6** On every `--resume` of a run that is not already complete, before
  any stop is resolved and before any session, test or review runs, the
  driver checks every phase the ledger has as done. The branch is the run's
  branch (`branch.name`), or HEAD when that branch does not exist. A phase
  passes when its `last_reviewed_ref` is in the branch's history, or when
  every commit of the phase has a commit on the branch that makes the same
  change (`git cherry`, which is how a rebase or a cherry-pick that changes
  nothing is told from one that does; merge commits are not compared).
  Without `last_reviewed_ref` the last entry of the phase's `commits`, then
  its `build_commit`, stands in; a done phase with none of the three is not
  checked.
- **FR-7** When a phase does not pass, the resume is refused as the driver
  refuses a resume today ("Error: cannot resume — " and the message; exit 1;
  the ledger, the stop and the branch unchanged), with one of two messages,
  for the lowest such phase. `<K>` is the phase, `<branch>` the run's branch,
  `<ref>` the first 12 characters of the phase's reviewed commit.

  When the repository does not have that commit:

  > phase `<K>` is done in this run's ledger, but this repository does not
  > have `<ref>`, the commit the phase was reviewed at, so the driver cannot
  > tell whether `<branch>` still has the phase's work. Bring that commit back
  > with a fetch from a repository that has it, then --resume

  Otherwise, `<list>` being the commits without a counterpart (12 characters
  each, comma-separated) and `<old>` the commit to go back to:

  > phase `<K>` is done in this run's ledger, but `<branch>` has neither its
  > commits `<list>` nor commits that make the same changes, as after a reset,
  > or a rebase or an amend that changed them. To go on, put the old history
  > back: (1) 'git branch `<name>`' keeps the branch as it is now; (2) 'git
  > checkout -B `<branch>` `<old>`' (`<found>`); (3) 'git cherry-pick' each
  > commit that only the kept branch has and that you still want, not its
  > copies of commits the old history already has; (4) --resume (attended
  > profiles). Work amended into one of the phase's commits needs 'git
  > cherry-pick -n' and a commit of its own in (3).

  `<old>` is the newest entry of the branch's reflog that has the reviewed
  commit in its history, and `<found>` is then "the branch's last commit that
  has `<ref>`, where phase `<K>` was reviewed". When the reflog has none,
  `<old>` is the reviewed commit itself and `<found>` is "where phase `<K>`
  was reviewed". Under a profile that pushes, the message ends with: " If the
  branch as it is now is already pushed, force-push the old history yourself
  before (4): the driver never force-pushes."
- **FR-8** The driver's text still has no `--force`: the suite counts it.

### What changed after the last phase's review

- **FR-9** After the phase loop and before the landing test gate: when the
  ledger gives a last review and has a completed phase, and the tree outside
  the spec directory differs between the run's last review and HEAD, the
  driver runs the review loop over that range, filed under the completed
  phase that finished last. It is a review like a phase's: a FAIL gets fix
  sessions and their tests, a breaker stops the run as it does in a phase,
  and `/review-decide` works on it. Its ledger directory is
  `phase-<k>/landing-review-<first 12 characters of the last review>`.
- **FR-10** When that review ends, the driver appends an entry to
  `automation-summary.md` headed "### Changes after the last phase's review",
  which names the range and says either that it was reviewed to PASS, naming
  a copy of the review kept as
  `collaboration/build-review-landing-<first 12 characters>.md`, or that a
  person accepted it through `/review-decide approve` and where the
  reviewer's findings are. It never says PASS for a bypass. It commits the
  spec directory (`docs(<feature-id>): landing review artifact
  [auto-build]`; a git failure stops the run as `git_anomaly` with
  `parked_head`), then sets `reviewed_head` to HEAD. The landing gates run
  after it, so `test.command` runs on the head that lands.
- **FR-11** The reviewer is told what it is looking at, at the top of the
  section "What This Phase Was Meant to Build":
  - for a phase whose review start is not its phase start: that the diff
    starts before the phase's start, why (FR-12's reason), and to review all
    of it;
  - for FR-9's review: that it is of what changed on the branch after the
    run's last review and not of the phase, that the phase's own work was
    reviewed before, and that the task group is context only, so a task is
    not to be reported as not built.

### What the records say

- **FR-12** When a review start is not the phase start, the ledger has
  `.phases[<n>].review_base_why`, one of two sentences:
  - "an earlier attempt at this phase is on `<branch>` before the phase
    start, and no review record of the phase follows it"
  - "the tree outside `<spec directory>` changed after the run's last review,
    at `<12 characters>`, and before this phase started"

  The driver journals `review_start_moved` with the phase, both commits and
  the sentence, prints the same on stderr, and the phase's entry in
  `automation-summary.md` has a line "Review range: from `<12 characters>`,
  before the phase start, because `<sentence>`."
- **FR-13** FR-9's review is journaled as `landing_review` when it starts
  (the range) and `landing_reviewed` when it ends (the range and FR-10's
  outcome), and printed on stderr both times.
- **FR-18 (caps before landing)** After FR-9's review, or when none was
  needed, and before the landing gates, the driver re-reads the cost cap from
  the live config (attended profiles) and checks the cost and wall-clock caps,
  as at a phase gate. At a cap the run stops as `cap_exceeded` with the
  message a phase gate gives. The review has its record, its summary entry
  and `reviewed_head` by then, so a resume does not repeat it, and the check
  is made on every way to the landing: a resume with the cap still crossed
  stops again.
- **FR-19 (what a person accepted)** `/review-decide approve` on FR-9's
  review, or on a recovery review of a resume, sets `bypass_approved` on the
  completed phase it is filed under. The pull request body and the run
  report's phase table therefore call a phase bypassed only when the archived
  summary of the phase's own review has `bypass: true`, the test behind the
  phase's line in `automation-summary.md`. The pull request body lists every
  accepted review that is not a phase's own under "Not reviewed to PASS, but
  accepted by a person (`/review-decide approve`):", with what it was of and
  where its findings are in the run ledger.

### The stop this makes unnecessary

- **FR-14** The `git_anomaly` stop "files its task rows name were changed
  only by an earlier attempt, before the phase start …, so the phase's review
  would not show them" (FR-10 and SC-12 of
  `specs/driver-incomplete-and-manual-commit`) is removed. With FR-2 the
  review shows them when no review record covers them, so the statement is
  no longer true, and its two ways on are no longer needed. In that
  situation the commits by hand are taken as the phase's commit under the
  remaining conditions, and the task check judges the phase with its
  allowance, as it does when the session's own commit follows.
- **FR-15** Nothing else in the task check, in the allowance for earlier
  attempts, or in what `--resume` takes as work committed by hand changes.
  The resume's own measure still leaves the allowance out.

### A start over a ledger that exists

- **FR-17** A start without `--resume` (and not a dry run) when the feature's
  ledger has a `state.json` is refused before anything runs, with the two
  lines `init_ledger` already has for it: "Error: ledger already exists for
  '`<feature-id>`' (`<path of state.json>`)." and "Use --resume to continue,
  or remove the ledger dir to start over." Exit 1; the ledger, the branch and
  the working tree are unchanged, and no session runs. `init_ledger` holds
  the same refusal, but the attended path calls it only when there is no
  ledger, so it never fired there; under `unattended` it already does.
  `--start-phase` without `--resume` is refused the same way: a rerun on a
  fresh ledger moves or removes the old one first.

### Documentation

- **FR-16** `docs/auto-build.md`: "Earlier attempts" in "A Phase That Skips
  Its Tasks"; in "Sessions, Resumes and Review Stops", the paragraph on work
  committed by hand (condition 4's remark that an earlier attempt's commits
  are not in the review's diff, and the third `git_anomaly` case), the
  sentence in "A branch rewritten while the run is stopped" that says the
  driver does not look for a completed phase, and a new paragraph for
  FR-1 to FR-13 with what is not covered; in "The Review View", the clause
  that gives the ledger not tying a recovery review to a commit as the reason
  (the view still reads `last_reviewed_ref` only). The `auto-build-loop`
  skill: steps 4 and 5 and the resume section, with its generated copies.
  The guide also says, where it describes a rerun on a fresh ledger, that a
  start without `--resume` over a ledger is refused (FR-17).
  The guide's cost section and its paragraph on bypassed phases say what
  FR-18 and FR-19 change. `CHANGELOG.md`: a new entry under `[Unreleased]`, and the one clause of the
  unreleased entry "two more stops that needed a person's hands" that
  describes the stop FR-14 removes.

## Constraints

### What this does not cover

- **Commits by hand before a fresh ledger's review start.** A run on a fresh
  ledger has no record of what was reviewed before it. Commits made by hand
  before the phase start are not in its review, as on any first run over a
  branch that already has commits. That includes commits by hand an earlier
  attempt took in before its own phase commit, and a file of a reviewed
  earlier attempt that a person changed afterwards, before the rerun started.
- **An earlier attempt whose work is not in a phase commit.** An attempt
  whose phase commit was a commit by hand (the driver took it, and made no
  `feat(…)` commit) is not recognised as an attempt, by this rule or by the
  task check's allowance.
- **The spec directory.** Changes there are not counted when the trees are
  compared: the driver's own records live there, and the origin gate judges
  `spec.md` and `plan.md`. A moved review start still shows them, because the
  diff is of the whole tree.
- **Content, not history, after the last review.** FR-3 and FR-9 compare
  trees. A commit made after the run's last review and taken off the branch
  again changes nothing. A reviewed change that is taken off the branch after
  a phase completed, by a revert or by dropping a commit made after
  `last_reviewed_ref`, is shown to the next review as a removal; nothing
  stops the run for it. Only the commits of a completed phase are checked
  one by one (FR-6).
- **A rebase that resolved a conflict in a completed phase's commit, or an
  amend of one,** changes that commit, so the resume is refused and the old
  history has to come back, though the phase's content may all be there. A rebase that changed none of them goes on, and the next review
  shows the upstream's changes, as the guide already says for the phase in
  progress.
- **The diff limit.** A review request holds at most `review.diff_max_lines`
  lines of the diff; a moved review start makes the diff longer. The limit
  and what happens at it are unchanged.
- **A ledger edited by hand.** Every driver version has written
  `last_reviewed_ref` in the same write as `done`.
- **Recovery reviews.** The two recovery reviews of a resume keep their
  request as it is; only FR-9's review gets the paragraph of FR-11.
- **Session Analytics** reads `bypass_approved` and still shows a phase as
  bypassed when a person accepted FR-9's review or a recovery review filed
  under it.
- **Which stop a bypassed phase was accepted at**, when a person accepted
  both the phase's review and a later one filed under it: the ledger has one
  `bypass_approved` per phase, so the pull request body and the run report
  name the later stop. The phase's record and its summary line name the
  right one.
- **The force push** that FR-7's message and the rejected-push message leave
  to the owner cannot be run in this session and is not tested.
- `unattended` runs end on a stop and are resumed only where they are today.

### What NOT to build

- No new option, no new `automation.json` key, no new stop reason.
- No change to `scripts/review-round-runner.sh`, to the task check's
  allowance, to the messages of the lost phase start, the rejected push or
  the merge in the range, or to Session Analytics.
- No check of a completed phase by content beyond `git cherry`.
- No change to another group's script (`scripts/cooldown-supervisor.sh`, the
  harness probe).
- No file under a `.claude/` directory.
- bash 3.2 with BSD tools and bash 5 with GNU tools, as the rest of the
  driver; names compared with `-z` where the driver compares names.

## Key Entities

| Where | Field or event | Written |
|---|---|---|
| `state.json` | `.phases[<n>].review_base_ref` | once, when the phase first starts |
| `state.json` | `.phases[<n>].review_base_why` | with it, only when it is not the phase start |
| `state.json` | `.reviewed_head` | phase done; a recovery review passed; after the landing review |
| `events.jsonl` | `review_start_moved`, `landing_review`, `landing_reviewed` | FR-12, FR-13 |
| ledger | `phase-<k>/landing-review-<12>/` | the landing review's own state |
| spec directory | `collaboration/build-review-landing-<12>.md` | a landing review that passed |
| `automation-summary.md` | "Review range:" line; "### Changes after the last phase's review" entry | FR-12, FR-10 |

## Success Criteria

Assertions in the "#629" section of `tests/test-auto-build-loop.sh`, with
the suite's mock sessions and reviewers and a reviewer profile that keeps
every request. "Lands" is exit 0. Where a criterion names both profiles, it
is asserted under `advisory` and under `pr`.

- **SC-1** (both) An attempt commits every file of the phase and stops
  before a review passes; the ledger is removed; `--start-phase` with a
  session that adds one line. The run lands; the request holds a line only
  the earlier attempt wrote; `review_base_ref` is the parent of that
  attempt's phase commit and differs from `phase_base_ref`;
  `review_start_moved` is journaled; the summary has the "Review range:"
  line; the request has FR-11's sentence.
- **SC-2** (both) As SC-1, but the rerun's session first changes nothing
  (the run stops as today), a person commits one line, and on `--resume` the
  session adds a line: the run lands and the request holds the earlier
  attempt's line and the person's.
- **SC-3** (both) The scenario of SC-12 of
  `specs/driver-incomplete-and-manual-commit`, up to the second `--resume`:
  the session changes nothing again. The commits by hand are taken
  (`hand_work_taken`), the run lands, and the request holds the earlier
  attempt's file. The assertions of that scenario that expect the removed
  stop are replaced by these; no other existing assertion changes.
- **SC-4** (both) Run 1 lands a phase; its ledger is moved away;
  `--start-phase` with a session that adds one line. The run lands;
  `review_base_ref` equals `phase_base_ref`; no `review_start_moved`; the
  request holds the new line and not the earlier attempt's content.
- **SC-5** The existing scenario "#609 review: a rerun on a fresh ledger
  counts the earlier attempt's files" still lands, and the replay of the
  wiki-studio cycles still passes its assertions unchanged.
- **SC-6** (both) Two phases; the run stops between them; the branch is put
  back to before phase 1. `--resume` exits 1 with FR-7's second message,
  runs no session and no review, and leaves the stop unresolved. After steps
  (1) and (2) as printed, `--resume` lands the run with both phases' files
  in the tree, and under `pr` on the remote.
- **SC-7** Two phases; phase 2 stops (failing tests); a file is amended into
  the branch's last commit, which is phase 1's. `--resume` is refused with
  FR-7's second message, whose `<old>` is the commit before the amend; after
  (1), (2) and (3), with the amended work brought over by `git cherry-pick
  -n` and a commit of its own, `--resume` lands the run with no session run,
  and the review request holds the amended work. This is the fixture of the
  existing scenario "the work amended into the driver's commit the phase
  started at (SC-14)". That scenario keeps every assertion word for word and
  gets a milestone pause after phase 1, so that the commit it amends is the
  driver's sign-off commit, which is no phase's; its run then ends after one
  more sign-off.
- **SC-8** Two phases; the run stops between them; the branch is rebased on
  a base branch that has a new commit. `--resume` is not refused; phase 2's
  `review_base_ref` is the run's last review and its request holds the
  upstream's file. Under `advisory` the run lands. Under `pr` it stops at
  the rejected push with the message the driver has today, word for word.
- **SC-9** (both) Two phases; the run stops between them; a person commits a
  line outside the spec directory. `--resume` lands; phase 2's request holds
  the line; the summary has the "Review range:" line with FR-12's second
  sentence. With only a commit inside the spec directory, the review start
  is the phase start and nothing is journaled.
- **SC-10** After the last phase: under `pr` a rejected push, under
  `advisory` a milestone pause; a person commits a line. `--resume` runs no
  session and exactly one review, whose request holds the line and FR-11's
  paragraph; the run lands; the summary has the entry of FR-10 naming the
  kept copy, which is committed; `landing_review` and `landing_reviewed` are
  journaled; `reviewed_head` is the commit that holds the entry.
- **SC-11** The landing review fails once: one fix session, its commit, then
  the run lands. The landing review trips the breaker: the run stops as
  `review_breaker`; after `/review-decide approve`, `--resume` lands and the
  summary entry says a person accepted the range and does not say PASS.
- **SC-12** (both) The landing test gate fails, a person commits the fix,
  `--resume`: exactly one review runs (the recovery review), there is no
  `landing_review`, and the run lands.
- **SC-13** A ledger copied into a repository that does not have the phase's
  commits: `--resume` is refused with FR-7's first message; after a fetch of
  the branch from the repository that has them, it is refused with the
  second; after its steps the run lands.
- **SC-14** A ledger without `reviewed_head` and without any phase's
  `finished`: SC-9's first half and SC-6's refusal hold.
- **SC-15** (both) A milestone pause with a sign-off and nothing else:
  `--resume` runs the next phase with its review at the phase start and no
  extra review.
- **SC-17** (both) A run stops; the driver is started again without
  `--resume`, and once more with `--start-phase 1`: each exits 1 with FR-17's
  lines, no session runs, the ledger's status and its open stop are as they
  were, and no `.attempt-` directory appears. `--resume` then goes on as
  before.
- **SC-18** Two phases with, before phase 2, both an attempt at phase 2 that
  no review record follows and a commit by hand after the run's last review
  (FR-4). With the commit by hand first, `review_base_ref` is the run's last
  review; with the attempt first, made before phase 1's review, it is the
  parent of the attempt's commit. Each time the run lands with one review,
  whose request holds both.
- **SC-19** The landing review passes and its cost crosses the cost cap, or
  the wall-clock cap is over when it ends: the run stops as `cap_exceeded`
  before the landing test gate, with the review's record committed. With the
  cost cap as it was, `--resume` stops again with no review; with it raised,
  or after a wall-clock stop, `--resume` lands with no session and no review.
  With the cap raised at the pause before the review, the run does not stop.
- **SC-20** Under `pr`, a phase is reviewed to PASS and a person accepts the
  landing review, or the recovery review of a landing test failure, through
  `/review-decide approve`. The run lands; the pull request body says the
  phase was reviewed to PASS, lists what the person accepted and has no
  "bypassed"; the summary and the run report say PASS for the phase. The unit
  fixture of the pull request body (#404, #610) gets the archived review
  summary a bypassed phase has; its assertions do not change.
- **SC-16** The whole suite passes with no assertion loosened other than
  those SC-3 names; the pinned count is moved in `tests/test-counts.env` and
  `docs/repo-structure.md`; `bash scripts/generate.sh` leaves nothing to
  commit; the docs gate and the site content step pass; the driver still has
  no `--force`.

## Decisions taken without the owner

1. **Case 1 is reviewed, not stopped.** The review starts before the earlier
   attempt. A stop would need a person for work that can simply be reviewed,
   and the two ways on the old stop gave both ended in a review anyway.
2. **"Reviewed" for an earlier attempt means a review record of the phase
   follows it on the branch.** That keeps the reruns of wiki-studio cycles 14
   and 15 exactly as they are: each earlier attempt there is followed by its
   phase's review artifact commit. An attempt whose review passed but whose
   phase gate stopped before that commit is reviewed again by the rerun.
3. **A commit subject is trusted** to say what the driver made, as the task
   check already trusts it.
4. **A completed phase is checked by its commits, and a failed check refuses
   the resume** instead of becoming a new stop: nothing in the ledger
   changes, and the same `--resume` goes on once the history is back.
5. **A rebase that changes no commit of a completed phase goes on.** A plain
   ancestry test would stop every rebased run with a completed phase, which
   the guide describes today as a run that goes on.
6. **What changed after the last review is reviewed, between phases as part
   of the next phase's review and after the last phase in a review of its
   own.** A stop there could only say "--resume", to a person who has just
   run it.
7. **One new ledger field, `reviewed_head`.** `last_reviewed_ref` alone does
   not say that a recovery review covered a later commit, and the review
   view reads it with its present meaning.
8. **The start without `--resume` is refused where the driver already says
   it is**, with the same words. No scenario of the suite met the refusal when
   the suite was run in sections against the prototype, and the guide
   describes no second start over a ledger.
9. **The pull request closes no issue**: the rest of issue #629 is the
   owner's.
