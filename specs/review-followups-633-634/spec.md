---
feature_id: review-followups-633-634
spec_mode: full
status: approved
date: 2026-12-24
issue: none
origin:
  transcripts:
    - specs/review-followups-633-634/origin/2026-12-24-review-followups.md
---

# Spec: review follow-ups for the increment spec artifacts and the driver's stops

There is no GitHub issue. The origin is an external review of two pull
requests, PR #633 (increment spec artifacts, issue #631) and PR #634 (stops of
the auto-build driver, part of issue #629), made on 2026-12-24. **The reviewer
is a separate agent, not the owner.** It approved both and left five comments
as follow-ups; the owner passed the review on with the order: merge both, then
correct these in one small pull request from master. Both are merged
(`ef58461`, `3c1c0d8`) and this branch is cut from master at `3c1c0d8`. The
review's text is kept verbatim in `origin/2026-12-24-review-followups.md`.

This pull request is linked to no issue: issue #629 stays open, and issue
#631 is already closed.

The scope is the reviewer's five comments and nothing else. Each was
reproduced on this branch before it was planned (see "What was reproduced").
The reviewer's own weighting: the increment-file restore is the one item
that matters; the other four are nits.

## Terms

- **Increment prefix, increment file**: as the "Increment Artifacts" section
  of `shared/skills/spec-workflow/SKILL.md` and the "Terms" of
  `specs/increment-spec-artifacts/spec.md` define them. The prefix is a
  lower-case `s` followed by one or more digits and nothing else (`s2`,
  `s10`, `s02`); `s2a-plan.md`, `s2-draft-plan.md`, `s2.1-plan.md` and
  `s-plan.md` are not increment files.
- **The owner's spec files** (new here): of a feature's spec directory,
  `spec.md`, `plan.md`, and every increment's `<prefix>-plan.md` and
  `<prefix>-spec.md`. These are exactly the files whose age
  `scripts/check-origin-alignment.sh` compares with the alignment record.
- **Put back**: what the driver does today to an uncommitted session change
  in `spec.md` or `plan.md`: the file is restored as HEAD has it
  (`session_discard_spec_edits` in `scripts/auto-build-loop.sh`).
- **Ledger, phase directory**: the run's ledger directory
  (`.cct/auto-build/<feature-id>/` by default) and its `phase-<n>/`
  directory, where the driver already keeps the phase's prompts, session
  results and test logs.

## User Scenarios

### US1: A session's edit to an increment file does not stop the run, and what it wanted is kept (Priority: HIGH)

A feature has an increment beside its base files (`s2-plan.md`,
`s2-spec.md`). During an unattended run a build session adds a sentence to
`s2-plan.md`. Today that edit lands in the phase commit, the alignment record
becomes older than `s2-plan.md`, and the run stops at `origin_gate` after
the phase: the stop PR #634 removed for `spec.md` and `plan.md`. After this
change the edit is put back like an edit to `plan.md`, the run goes on, and
the owner finds the session's change as a diff file in the phase directory,
named in the journal.

The same pull request carries the review's smaller points: the journal line
of the `origin_gate` resume names the files its commit really holds; the
origin gate says why it refuses an increment whose `origin:` is written
inline; and the guide records what is known and left alone.

## Requirements

### Which files are put back (review comment 1)

- **FR-1 The owner's spec files.** `session_discard_spec_edits` puts back
  `spec.md` and `plan.md` as today and, in addition, every file HEAD has
  directly in the feature's spec directory whose name is `<prefix>-plan.md`
  or `<prefix>-spec.md` with an increment prefix. The names are taken from
  HEAD, not from the working tree, so an increment file a session deleted is
  put back too. Only files count, not a directory of that name. A feature
  without increment files behaves exactly as before.
- **FR-2 Same places, same handling.** Nothing about when the put-back runs
  changes: when a build, test-fix or review-fix session returns, and at every
  stop where the driver puts back `spec.md` and `plan.md` today. An increment
  file is handled as a base file is: only an uncommitted change is undone; a
  file HEAD does not have is left as it is; a change the session committed
  itself is not undone and the origin gate judges it; each file put back is
  journaled as `session_spec_edit_discarded` and reported on stderr; a file
  that cannot be put back is journaled as `artifact_error` and reported on
  stderr. A spec file a session replaced with a directory is put back too: a
  directory that has anything in it is first moved to the phase directory
  (FR-6), because putting the file back would delete what is in it. If it
  cannot be moved, it stays as it is and the file is not put back.
- **FR-3 What is not put back.** `<prefix>-tasks.md` is never put back, when
  a session returns or at a stop: neither gate compares it with the record,
  and the driver does not read it (it builds the base `tasks.md` only), so an
  edit to it can neither stop the run at the origin gate nor be read as an
  owner's cut. It is treated as any other file a session changed. The base
  `tasks.md` is handled as before. A file whose prefix is not an increment
  prefix (`s2a-plan.md`) is not put back.
- **FR-4 The prompts say so.** The rule the build, test-fix and review-fix
  prompts carry (`spec_files_rule`) names an increment's `s<N>-plan.md` and
  `s<N>-spec.md` beside `spec.md` and `plan.md`. The rest of the rule (the
  driver discards such an edit; say what is wrong in the final message; a
  review-fix session disposes the finding `deferred`) is unchanged.
- **FR-5 One rule in three places, and a check that they agree.** The
  increment prefix is tested in three scripts: `increment_prefixes` in
  `scripts/validate-spec.sh`, the increment loop of
  `scripts/check-origin-alignment.sh`, and now the driver. No second rule is
  introduced: the driver uses the same test (a lower-case `s` and digits
  only, for the suffixes `-plan.md` and `-spec.md`, the two the origin gate
  dates). Each of the three places carries a comment that names the other
  two and the statement of the rule (the "Increment Artifacts" section of
  `shared/skills/spec-workflow/SKILL.md`). The driver suite checks the
  driver against the real origin gate (SC-2), so the two cannot drift apart
  without a failing test.

### What was discarded is kept (review comment 2)

- **FR-6 The session's change is written to the phase directory first.**
  Before the driver puts a file back, it writes that file's difference from
  HEAD as plain patch text (no colour, no external diff tool) to
  `<ledger>/phase-<n>/discarded-<file name>-<k>.diff`, where `<n>` is the
  current phase, `<file name>` is the file's own name (`plan.md`,
  `s2-spec.md`) and `<k>` is the lowest number from 1 for which no such file
  exists. An existing file is never overwritten, so several sessions of one
  phase that each edit `plan.md` leave `discarded-plan.md-1.diff`,
  `discarded-plan.md-2.diff`, and so on, in the order they were discarded.
  A directory found in the file's place goes, whole, to
  `discarded-<file name>-<k>.dir` in the same phase directory, `<k>` chosen
  the same way.
- **FR-7 What the file holds.** Everything the session wrote in that file:
  the working tree's difference from HEAD, also when the session took the file
  out of the index (`git rm --cached`), and, when what is staged is neither
  HEAD's text nor the working tree's, the index's difference from HEAD after
  it, under the line `Staged, and not what the working tree held:`. For a
  deleted file it is the deletion of every line; content git treats as binary
  is written as text. There is no size limit: the file is no larger than the
  versions it compares, all already on the same disk, and the ledger is local
  to the machine.
- **FR-8 The journal names it.** The `session_spec_edit_discarded` detail
  still starts with the spec file's path and its present sentence, and then
  names the diff file by its path relative to the project. The stderr line
  names it too. If the diff cannot be written (the phase directory cannot be
  created or written, or no phase is current) or would be empty, no file is
  left, the spec file is put back all the same, and the detail says the
  discarded change could not be kept. Keeping the diff never decides whether
  the file is put back. If the put-back itself fails, the `artifact_error`
  detail and the stderr line name the diff that was kept, or say that the
  change could not be kept; when a directory that could not be moved is the
  reason, they say so and that the file is missing. When a directory was
  moved, both lines name where it went.
- **FR-9 Never committed, not listed as evidence.** The diff file (and a
  moved directory) lives in
  the ledger, which is outside every path the driver commits by name and is
  git-ignored like the rest of the ledger (`.cct/`); it has the same standing
  as the build prompt and the session results beside it. It is not added to
  the review view's evidence list
  (`scripts/session_analytics/config_data/run-evidence.json`); see
  decision 4.

### The resume's journal line (review comment 3)

- **FR-10 The line names what the commit holds.** After the `origin_gate`
  resume commits the stopped phase's review record
  (`commit_parked_review_record`), the `review_record_committed` detail and
  the stderr line name the paths that commit contains, read from the commit,
  and no other. When the record the ledger names is not among them because
  the file is missing, the detail says that the named record was not there
  to commit.
- **FR-11 No new refusal.** Which resumes go on and which are refused is
  unchanged. A resume whose named record is missing goes on as today: the
  phase gate that follows archives the record again or stops as
  `git_anomaly` (see decision 2).

### Known and left alone (review comment 4)

- **FR-12 The guide records two cases the put-back does not cover.** A
  session that runs `git mv plan.md plan2.md` gets `plan.md` back, and the
  staged copy `plan2.md` stays and lands in the phase commit, where the
  phase's reviewer sees it; the origin gate does not read it. A session that
  creates an increment file HEAD does not have (`s3-plan.md`) keeps it, as a
  session that creates `spec.md` does, and the origin gate judges it. Neither
  is detected or undone; no rename detection is built.

### The origin gate's message for an inline increment origin (review comment 5)

- **FR-13 A second line that says why.** When
  `scripts/check-origin-alignment.sh` refuses an increment plan with
  "`<prefix>-plan.md` origin: must include at least one of issue, urls,
  transcripts" and that plan's `origin:` is written inline (a value on the
  `origin:` line itself, such as `origin: { issue: 631 }` or
  `origin: { type: internal, reason: x }`; a comment there is not a value),
  it prints a second line on
  stderr, indented like the script's other second lines:
  `an increment's origin must be the block form with an issue, urls or transcripts; type: internal is not accepted for an increment`.
  The first line, the exit code (5) and every other message and exit code of
  the script stay as they are. An increment whose `origin:` is a block
  without an identifier gets the first line only, as today.
- **FR-14 `validate-spec.sh` judges nothing differently.** It still passes
  such an increment: its rule for an increment's origin is that the key is
  present, and the form is the origin gate's to judge (see decision 3). It
  only gains the comment of FR-5.

### Docs

- **FR-15** `docs/auto-build.md` ("Sessions, Resumes and Review Stops", and
  the sentence in the section on a session that ends in an error) and the
  loop step in `shared/skills/auto-build-loop/SKILL.md`, with its generated
  copies, describe FR-1 to FR-12. `CHANGELOG.md` amends the two features'
  own `[Unreleased]` entries (the issue #629 entry under "Fixed" for FR-1 to
  FR-12, the "Both spec gates read a feature's increment files" entry for
  FR-13); there is no new entry, because both features are unreleased.

## Constraints / What NOT to Build

- No file under a `.claude/` directory is changed.
- No change to when the put-back runs, to what the origin gate or
  `validate-spec.sh` accepts, or to any exit code.
- No shared library for the increment rule and no refactor of the two gates:
  the two gates get a comment each (FR-5), and the origin gate one message
  line (FR-13).
- No rename detection, and no removal of files a session added (FR-12).
- No size cap, compression or rotation for the diff files; no new
  configuration key.
- No change to the review view, its evidence list or the run report.
- No new refusal of a resume (FR-11).
- The driver still does not build increments.
- `spec.md` and `plan.md` of `specs/increment-spec-artifacts/` and
  `specs/driver-unattended-stops/` are not edited: they record what those
  pull requests built.

## What was reproduced

On this branch at `3c1c0d8`, in throwaway projects made with the driver
suite's own helpers:

1. **Comment 1 holds.** A feature with a tracked, valid `s2-plan.md` and
   `s2-spec.md` and a fresh record: a build session that appended a line to
   `s2-plan.md` got it into the phase commit, and the run stopped with
   `origin_gate`, "check-origin-alignment.sh exit 4 after phase 1".
2. **Comment 2 holds.** The put-back journals the file's path only; nothing
   of the session's change is kept.
3. **Comment 3 holds, and is wider than described.** With the named record
   deleted before `--resume`, the commit held only
   `collaboration/build-review.md` and the journal said both were committed.
   The reverse also happens: with `build-review.md` missing, the commit held
   only the record and the journal again named both. In the first case the
   resume went on, the phase gate archived the record again and committed
   it, and the run completed.
4. **Comment 4 holds.** After `git mv plan.md plan2.md` in a build session,
   `plan.md` was put back and journaled, `plan2.md` was in the phase commit,
   and the run completed.
5. **Comment 5 holds.** An increment plan with `origin: { issue: 631 }`:
   `validate-spec.sh` printed `[PASS] ... increment artifacts valid`, and
   `check-origin-alignment.sh` exited 5 with the one line quoted in the
   comment.

## Success Criteria

In the "#629" section of `tests/test-auto-build-loop.sh`, each in a throwaway
project:

- **SC-1** A build session's uncommitted edit to a tracked `s2-plan.md`: the
  run completes (exit 0) with no stop; no commit of the run contains
  `s2-plan.md`; `session_spec_edit_discarded` names it.
- **SC-2 (the agreement check of FR-5)** One session appends a line to each
  of `s2-spec.md`, `s10-plan.md`, `s2-tasks.md`, `s2a-plan.md`,
  `s2-draft-plan.md` and `s2.1-plan.md`, all tracked, in a feature whose
  increments `s2` and `s10` are valid and whose record is fresh. The run
  completes with no stop under the real `check-origin-alignment.sh`; the
  first two are put back and journaled; the other four are in the phase
  commit with the session's line and are not journaled.
- **SC-3** An increment file a session deleted is back after the session,
  and the kept diff shows its lines as removed.
- **SC-4** An increment plan and spec a session created (HEAD has neither)
  are left in place and not journaled. What the run does next is the origin
  gate's decision and is not part of this criterion.
- **SC-5** At a stop during a phase (a session that ends in an error result
  after editing `s2-spec.md`), the file is put back and journaled.
- **SC-6** The build, test-fix and review-fix prompts name `s<N>-plan.md`
  and `s<N>-spec.md` in the rule on the spec files.
- **SC-7** After a session's edit to `plan.md` is put back,
  `phase-1/discarded-plan.md-1.diff` exists in the ledger and contains the
  session's added line as an added line; the journal detail names that file
  by its project-relative path; `git check-ignore` reports it ignored; and no
  commit of the run contains a path ending in `.diff`.
- **SC-8** Two sessions of one phase that each edit `plan.md` leave
  `discarded-plan.md-1.diff` and `discarded-plan.md-2.diff`, each with its
  own session's line, and two journal lines that name one each.
- **SC-9** When the diff cannot be written, the file is still put back and
  the journal detail says the change could not be kept.
- **SC-10** `--resume` after an `origin_gate` stop with the named record
  deleted: the `review_record_committed` detail names
  `collaboration/build-review.md`, does not say the record was committed,
  and says it was not there; the run completes and the record is in a later
  commit. With `build-review.md` deleted instead, the detail names the
  record only.
- **SC-11** The existing "#629" scenarios pass with no assertion loosened.
- **SC-14** On the put-back alone: a staged edit whose old text is back in the
  working tree, an edit to a file taken out of the index, a staged edit
  replaced by another one (both), and a line git takes for binary are each in
  the kept diff; the owner's git settings (colour, an external diff, a
  textconv) do not change it; an empty diff is not reported as kept and leaves
  no file.
- **SC-15** A build session replaces `s2-spec.md` with a directory that has an
  untracked file in it: the run completes, HEAD still has `s2-spec.md` as it
  was and no commit of the run touches it, the untracked file is in
  `phase-1/discarded-s2-spec.md-1.dir/` in the ledger, git ignores it, and the
  journal names that directory. On the put-back alone: an edit staged before
  the directory took the file's place is in the kept diff; when the directory
  cannot be moved it is left as it is, and an `artifact_error` and stderr say
  that the file is missing; a symlink to a directory is put back as a file is.
- **SC-16** A put-back that fails is journaled as `artifact_error` with the
  path of the diff that was kept, or with the words that the change could not
  be kept.

In `tests/test-origin-alignment.sh`:

- **SC-12** An increment with `origin: { issue: 631 }` and one with
  `origin: { type: internal, reason: x }`: exit 5, the first line as today,
  and the second line of FR-13. An increment whose block-form origin has no
  identifier, with or without a comment on the `origin:` line: exit 5 and no
  second line.

And:

- **SC-13** `test.command` passes: `adapters/` is not stale after
  `scripts/generate.sh`, the docs gates pass, and the pinned count of the
  driver suite is the same number in `tests/test-counts.env` and in
  `docs/repo-structure.md`.

## Decisions taken without the owner

1. **`s<N>-tasks.md` is left alone everywhere (FR-3).** The base `tasks.md`
   is discarded at a stop because the driver reads cut lines from it, and a
   dirty one at a resume could be taken for the owner's. The driver never
   reads an increment's tasks, and no gate dates it, so there is nothing to
   protect; restoring it would discard a session's work for no gain.
2. **Comment 3: the message is built from the commit; the resume is not
   refused (FR-10, FR-11).** The reviewer offered either. Refusing would turn
   a resume that completes today into a stop the owner has to clear by hand,
   for a state the next step already guards: the phase gate either archives
   the missing record again from the review the run holds or stops as
   `git_anomaly` ("refusing to report an older review as this run's"). A
   refusal would also leave the reverse case (only the record committed)
   with the same wrong line. Changing the words changes no outcome.
3. **`validate-spec.sh` keeps passing an inline increment origin (FR-14).**
   Its increment rule 2 is "a top-level `origin:` key", by the spec of PR
   #633; making it fail would change a gate's verdict, which the review did
   not ask for. The two gates therefore still disagree on such a file, as
   they do today; the origin gate's new line is where the reason is given.
4. **The diff files are not in the review view's evidence list (FR-9).**
   One more pattern in `run-evidence.json` is not a one-line change: the list
   is also written out in `docs/auto-build.md` and the Session Analytics
   README, the page and its tests would have to be run, and it would put
   text a session wrote into a served page. Left for a later change if the
   owner wants it.
5. **No size cap on a kept diff (FR-7).**
6. **The second line of FR-13 is printed for the inline form only**, as the
   comment asks. A block-form `type: internal` on an increment still gets
   the first line alone.
7. **The increment rule stays written out in each script (FR-5)**, with
   comments and one behavioural test, instead of one shared helper: a helper
   would mean refactoring both gates for a nit-sized follow-up.
