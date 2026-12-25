---
feature_id: review-followups-633-634
spec_mode: full
risk_category: integration
justification: |
  Five small corrections from one review. The one that matters changes which
  files the auto-build driver restores during an unattended run and writes a
  new file into the run ledger, so full mode.
status: approved
date: 2026-12-24
issue: none
origin:
  transcripts:
    - specs/review-followups-633-634/origin/2026-12-24-review-followups.md
  origin_claim: |
    An external reviewer (a separate agent, not the owner) approved PR #633
    and PR #634 and left five comments as follow-ups, to be corrected in one
    small pull request from master after both merged. For #634: "in
    `session_discard_spec_edits`, also restore every tracked file in the spec
    directory matching `s[0-9]*-plan.md` / `s[0-9]*-spec.md` whose prefix is
    `s` plus digits only, and name them in `spec_files_rule`"; "before the
    checkout, write `git diff HEAD -- "$rel"` to a file in the phase's ledger
    directory and name that file in the journal line"; "build the message
    from the files that existed, or refuse the resume when the named record
    is missing"; and for `git mv plan.md plan2.md`, "none needed now; note it
    under 'Known and left alone'". For #633: "when
    `fm_top_field "$INC_PLAN" "origin"` is non-empty, print a second line".
    The owner's order: "the increment-file restore is the one item that
    matters; the four nits can ride along."
---

# Plan: review follow-ups for the increment spec artifacts and the driver's stops

Approved under the owner's standing instruction of 2026-12-24 for this batch
(plan and implement without a human in the loop; the owner reviews the PR),
and the owner's order, passed on with the review, to correct these items in
one small pull request from master.

The reviewer is a separate agent, not the owner. This pull request is linked
to no issue.

## Files

| File | Change | Requirement |
|---|---|---|
| `scripts/auto-build-loop.sh` | the set of files `session_discard_spec_edits` puts back; the kept diff and the journal and stderr lines that name it; `spec_files_rule`; the journal and stderr lines of `commit_parked_review_record`; the comment of FR-5 | FR-1 to FR-11 |
| `scripts/check-origin-alignment.sh` | one more stderr line in the increment origin check; the comment of FR-5 | FR-5, FR-13 |
| `scripts/validate-spec.sh` | the comment of FR-5 at `increment_prefixes`, nothing else | FR-5, FR-14 |
| `tests/test-auto-build-loop.sh` | scenarios for SC-1 to SC-10 and SC-14 to SC-16 in the "#629" section | SC-1 to SC-11, SC-14 to SC-16 |
| `tests/test-counts.env`, `docs/repo-structure.md` | the driver suite's pinned count, the same number in both | SC-13 |
| `tests/test-origin-alignment.sh` | assertions for SC-12 | SC-12 |
| `docs/auto-build.md` | "Sessions, Resumes and Review Stops": the files put back, the kept diff, the resume line, the two cases left alone; the sentence on a session that ends in an error | FR-12, FR-15 |
| `shared/skills/auto-build-loop/SKILL.md` and its four generated copies | the loop step's sentence on the owner's spec files | FR-15 |
| `CHANGELOG.md` | the two `[Unreleased]` entries amended | FR-15 |

No other file changes. In particular: nothing under a `.claude/` directory,
no file of Session Analytics or Studio, and no `spec.md` or `plan.md` of
another feature.

## Design

### The files put back (FR-1 to FR-3)

`SPEC_FILES_OWNED` stays the list of the two base names. The function that
walks it also walks the increment files HEAD has: the names of the file
entries directly in the spec directory of HEAD's tree (one `git ls-tree` of
`HEAD` for that directory, file entries only), kept when the name is an
increment prefix followed by `-plan.md` or `-spec.md`. The prefix test is the
one both gates use, `^s[0-9]+$` on what precedes the suffix. Each name then
goes through the same steps a base name goes through today (HEAD has it; git
reports a change for it; keep the diff; restore from HEAD; journal).

Because the list comes from HEAD, a file the session deleted is on it and a
file the session created is not, which is the base files' behaviour.

The driver runs under the system Bash of macOS as well; an empty list must
not end the script under `set -u` (the origin gate's increment loop has a
comment on this).

### The kept diff (FR-6 to FR-9)

One step before the restore, inside the same function, so every caller gets
it: the phase directory is `$LEDGER_DIR/phase-$CURRENT_PHASE`; the file name
is `discarded-<basename>-<k>.diff` with the first free `<k>` from 1; the
content is git's diff of that one path against HEAD (against HEAD's blob when
the path is no longer in the index), followed by the index's diff against HEAD
when the staged text is neither HEAD's nor the working tree's. If there is no
current phase, the directory or the file cannot be written, or the content is
empty, the step reports failure and the restore goes on. A directory that is
not empty and stands in the file's place is moved to the phase directory
before that, as `discarded-<basename>-<k>.dir`, because the checkout would
delete what is in it; if it cannot be moved, the file is not restored. The journal detail keeps its present
beginning (the path, a colon, the present sentence), so existing readers and
assertions that look for the path still match, and then either names the
diff file relative to the project or says the change could not be kept.

The base names and increment names are a closed set of plain names, so the
diff file's name needs no escaping.

### The resume line (FR-10, FR-11)

`commit_parked_review_record` keeps its checks and its commit. After a
successful commit it reads the paths of that commit from git and writes the
journal detail and the stderr line from them. If the record the ledger names
is not among them and the file does not exist, the detail adds that the named
record was not there to commit. Nothing else in the function changes.

### The origin gate's second line (FR-13)

In the increment loop of `scripts/check-origin-alignment.sh`, in the branch
that prints "must include at least one of issue, urls, transcripts" for an
increment plan: when `fm_top_field` gives a value for that plan's `origin`,
one more `echo` to stderr with the sentence of FR-13, before the `exit 5`.

### The comments (FR-5)

Three short comments, one at each place the prefix is tested, each naming the
other two places and the "Increment Artifacts" section of
`shared/skills/spec-workflow/SKILL.md` as the statement of the rule, and
saying that the "#629" section of the driver suite checks the driver against
the origin gate.

## Test strategy

- **Driver (SC-1 to SC-11):** new scenarios in the "#629" section of
  `tests/test-auto-build-loop.sh`, built with that section's helpers
  (`setup_project`, `single_phase`, `s629_origin`, a mock session script).
  A fixture with increments needs, committed before the run: `s2-plan.md`
  with a block-form origin that has an issue, a `spec_mode` of
  `lightweight`, a `feature_id` and a `status`; `s2-spec.md` with the three
  required sections; and an alignment record whose file name sorts after
  the one `s629_origin` writes, committed after the increment files. SC-2
  runs the real origin gate through the driver, which is what makes it the
  agreement check. SC-9 may be tested on the function alone, the way the
  section already tests `review_rounds_json`.
- **Origin gate (SC-12):** assertions beside the existing increment cases of
  `tests/test-origin-alignment.sh` (the inline-internal case exists and gains
  the message assertions; an inline-issue case is added).
- **Counts:** every assertion added to the driver suite moves
  `TEST_AUTO_BUILD_LOOP_EXPECTED_PASS` in `tests/test-counts.env` and the
  `test-auto-build-loop.sh` line of `docs/repo-structure.md` (2086 before
  this change). `tests/test-origin-alignment.sh` is not pinned.
- **Docs and generated files:** `scripts/generate.sh` after the skill edit;
  `scripts/check-doc-accuracy.sh` and the site content step.

## test.command

One command, run from the worktree root under a throwaway `HOME`, with
failing `cmux` and `osascript` stubs first on `PATH`, node 24 next, and
`LC_ALL=en_US.UTF-8`: the generation suite; a check that
`scripts/generate.sh` leaves `adapters/` unchanged; the docs gate and the
site content step; the pinned count compared with `docs/repo-structure.md`;
`tests/test-origin-alignment.sh`; `tests/test-validate-spec-increments.sh`;
and the driver suite last. It is the command of
`specs/driver-unattended-stops/automation.json` with the two gate suites
added. `timeout_sec` is 5400.

## Phases

One phase (US1). The driver suite is the long part of `test.command` and
runs after the build and after every fix, so the work is not split.

## Risks

- **The prompt rule changes for every run** (FR-4). A test that compares a
  prompt with stored text has to be read before it is updated; no assertion
  is loosened.
- **The journal detail of `session_spec_edit_discarded` grows** (FR-8). It
  keeps its beginning, so a reader that looks for the path still finds it.
- **A diff of the owner's spec text sits in the ledger.** The ledger is
  local and git-ignored, and it already holds the build prompt, which embeds
  `spec.md`.
- **The driver suite takes more than half an hour** and must be run in full
  once before the phase is done.
- **`validate-spec.sh` and the origin gate still disagree on an inline
  increment origin** (decision 3 of the spec).
