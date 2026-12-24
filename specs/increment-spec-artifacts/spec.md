---
spec_mode: full
feature_id: increment-spec-artifacts
risk_category: integration
status: approved
date: 2026-12-23
issue: https://github.com/gosha70/code-copilot-team/issues/631
origin:
  issue: https://github.com/gosha70/code-copilot-team/issues/631
  transcripts:
    - specs/increment-spec-artifacts/origin/2026-12-23-issue-631.md
  user_messages:
    - "2026-12-24: auto-build every open issue that has no assignee; planner, builder, code reviewer, then a pull request and a DeepSeek review; the owner reviews the pull requests by hand"
  origin_claim: |
    Increment SDD artifacts live beside a shipped feature's base docs in the
    same specs/<feature-id>/ directory, named s<N>-plan.md + s<N>-spec.md +
    s<N>-tasks.md. Both repo gates read only the base plan.md / spec.md, so
    they report PASS while an increment's artifacts go unchecked.
    validate-spec.sh: validate s<N> increments sharing a spec dir:
    s<N>-plan.md frontmatter (spec_mode in full/lightweight, feature_id,
    status draft/approved, origin: present) + s<N>-spec.md required sections
    (User Scenarios / Requirements / Constraints, no unresolved [NEEDS
    CLARIFICATION]) + s<N>-tasks.md for full. Additive: only matches files
    named s[0-9]*-plan.md. check-origin-alignment.sh: every s<N>-plan.md
    must carry an origin: block with at least one identifier (issue / urls /
    transcripts); the latest alignment record must not be older than
    s<N>-plan.md or s<N>-spec.md (exit 4 stale otherwise). validate-spec.sh
    has diverged significantly in CCT: port the same checks into CCT's
    validate_spec_dir / staleness sections rather than applying the diff
    verbatim.
---

# Spec: both spec gates read increment artifacts (#631)

## Background

A feature that has shipped can get a later increment whose plan, spec and
tasks sit beside the base files in the same directory, as `s2-plan.md`,
`s2-spec.md` and `s2-tasks.md`. Today `scripts/validate-spec.sh` and
`scripts/check-origin-alignment.sh` read only `plan.md` and `spec.md`. A
directory can therefore pass both gates while its increment has no origin,
no spec, an unresolved clarification marker, or a spec amended after the
alignment record was written.

Issue #631 carries two patches made in another repository. They are the
proposal, not the code: this repository's `validate-spec.sh` has diverged,
and its `check-origin-alignment.sh` no longer dates files the way the patch
does (see FR-11).

Nothing in this repository knows the increment convention yet: no script,
skill or doc names it, and no directory under `specs/` has such a file.

## Terms

- **Increment prefix**: the letter `s` in lower case followed by one or more
  decimal digits and nothing else: `s2`, `s10`, `s02`.
- **Increment file**: a regular file directly inside a spec directory named
  `<prefix>-plan.md`, `<prefix>-spec.md` or `<prefix>-tasks.md`.
- **Base files**: `plan.md`, `spec.md`, `tasks.md` of the same directory.
- **Spec directory**: `specs/<id>/` or `specs/pitches/<id>/`, as both scripts
  resolve it today, under `CCT_SPECS_DIR` when that is set.

| File name | Is it an increment file? |
|---|---|
| `s2-plan.md`, `s10-plan.md`, `s02-plan.md` | yes |
| `s2a-plan.md`, `s2-draft-plan.md`, `s2.1-plan.md` | no: the prefix is not `s` plus digits only |
| `s-plan.md` | no: no digit |
| `S2-plan.md` | no: upper case |
| a directory named `s2-plan.md` | no: not a regular file |

A file that is not an increment file is ignored by the new checks, as every
file other than the base files is ignored today.

## User Scenarios

**US-1. An increment with a gap fails `validate-spec.sh`.** A maintainer adds
`s2-plan.md` and `s2-spec.md` to a shipped feature's directory and runs
`bash scripts/validate-spec.sh --feature-id <id>`. The base files are
reported as before. The increment gets one more line: a pass naming
`<id>/s2`, or a failure that names the file and the rule it breaks. CI's
`validate-spec.sh --all` reports the same line.

**US-2. An increment without an origin fails the origin gate.** The
maintainer runs `bash scripts/check-origin-alignment.sh <id>`. An
`s2-plan.md` with no `origin:` block, or with a block that has no issue, URL
or transcript, exits 5 and names `s2-plan.md`.

**US-3. Amending an increment makes the alignment record stale.** The
maintainer amends `s2-spec.md` after the latest `origin-alignment-*.md`
record. The origin gate exits 4 and names `s2-spec.md`, in a fresh clone as
well as in the checkout where the edit was made.

**US-4. A directory without increment files is untouched.** Every bundle
that exists today gives the same output and the same exit code from both
scripts as before the change.

## Requirements

### Which files (both scripts)

- **FR-1.** Both scripts find increments by the increment prefix defined
  under Terms, and by nothing looser. The files in the "no" rows of the
  table are not read, not reported and do not change any result.
- **FR-2.** A spec directory with no increment file gives, from both
  scripts, the same standard output, standard error and exit code as
  before this change.

### `scripts/validate-spec.sh`

- **FR-3.** Whenever a spec directory is validated and its base validation
  passes, every increment in it is validated too: by `--feature-id`, by
  `--all`, for a top-level directory and for a pitch directory, and by
  `--unattended` (which runs the same validation first). For this script an
  increment exists when any of its three files exists. When the base
  validation fails, the directory fails as it does now; whether its
  increments are then also reported is not specified.
- **FR-4.** An increment is valid when all of these hold. The first rule
  that fails gives one `[FAIL]` line and ends that increment's validation:
  1. `<prefix>-plan.md` exists;
  2. its frontmatter has a top-level `origin:` key;
  3. its `spec_mode` is `full` or `lightweight` (`none`, any other value and
     a missing field are refused);
  4. its `feature_id` is not empty;
  5. its `status` is `draft` or `approved`;
  6. `<prefix>-spec.md` exists;
  7. `<prefix>-spec.md` has the headings `## User Scenarios`,
     `## Requirements` and `## Constraints`, in either mode;
  8. `<prefix>-spec.md` has no unresolved clarification marker, by the same
     pattern the base check uses;
  9. when `spec_mode` is `full`, `<prefix>-tasks.md` exists.
- **FR-5.** A valid increment gives exactly one `[PASS]` line, whose text
  after the tag is
  `<dir>/<prefix>: increment artifacts valid (spec_mode=<mode>, status=<status>)`,
  where `<dir>` is the directory's base name. The text of a `[FAIL]` line
  starts with `<dir>/<prefix>:` after the tag and names the file concerned
  (`s2-plan.md`, `s2-spec.md` or `s2-tasks.md`).
- **FR-6.** Every increment of a directory is reported: one invalid
  increment does not stop the next one from being validated. Any `[FAIL]`
  makes the script exit 1, as now, and the counts in the `Results:` line
  include the increment lines.
- **FR-7.** The fields are read from the increment's own plan. Nothing is
  compared with the base plan: an increment may have another `spec_mode` or
  `status` than the base, and its `feature_id` only has to be present. A
  base with `spec_mode: none` may have increments.

### `scripts/check-origin-alignment.sh`

For this script an increment exists when its `<prefix>-plan.md` or its
`<prefix>-spec.md` exists; `<prefix>-tasks.md` is not read, as `tasks.md`
is not.

- **FR-8.** Every failure the script reports today for the base `plan.md`
  (missing file, missing or malformed `origin:`, `type: unrecoverable`, an
  `internal` origin without a reason, no identifier) is reported first and
  unchanged, whatever the increments hold.
- **FR-9.** After the base, each increment's origin is checked, and a
  failure exits 5 with a line on standard error that starts with
  `  ✗ <feature-id>: ` and names the file:
  1. `<prefix>-spec.md` exists without `<prefix>-plan.md`:
     `<prefix>-spec.md is present without <prefix>-plan.md`;
  2. the plan has no `origin:` key, neither as a block nor inline:
     `<prefix>-plan.md is missing an origin: block`;
  3. the origin has none of `issue`, a non-empty `urls` list, a non-empty
     `transcripts` list:
     `<prefix>-plan.md origin: must include at least one of issue, urls, transcripts`.

  The identifiers are read from the block form only, as for the base. An
  increment has no exemption: `type: internal` and `type: unrecoverable`
  are not read for it, so an increment origin that carries one of them and
  no identifier fails rule 3.
- **FR-10.** All increments' origins are checked before the record is
  looked for, so exit 5 wins over exit 4. When several increments fail,
  which one is named is not specified; the exit code is.
- **FR-11.** The latest alignment record must not be older than any
  increment's `<prefix>-plan.md` or `<prefix>-spec.md`. "Older" is decided
  by the rule the script already applies to `plan.md` and `spec.md`, with no
  second implementation of it: when both files are tracked and unmodified,
  the commits that last touched them decide, one commit touching both is
  not older, and an untracked or modified file falls back to modification
  times. A stale record exits 4 with the three lines the base check prints,
  the first being
  `  ✗ <feature-id>: alignment record older than <prefix>-plan.md (stale)`
  (or `<prefix>-spec.md`). The base files are compared first, as now.
- **FR-12.** A base whose origin is the `internal` exemption, in the inline
  form or the block form, keeps today's result (the exemption line, exit 0,
  no record needed) when the directory has no increment. When it has one,
  the script does not stop at the exemption: FR-9 and FR-10 apply, a record
  is required (exit 4 without one), FR-11 applies to the increment files,
  and the verdict of the record decides the exit code as for any directory.
  The exempt base's own `plan.md` and `spec.md` are not compared with the
  record.
- **FR-13.** One record covers the directory: the base and every increment.
  The verdict parsing, the divergence note and the exit codes 0 to 3 are
  unchanged.
- **FR-14.** The script stays compatible with Bash 3.2, the `bash` of macOS,
  under its `set -u`: a directory with no increment must not make it expand
  an empty array.

### What the driver does with increment files

- **FR-15.** `scripts/auto-build-loop.sh` is not changed. It has no notion
  of an increment: it builds the phases of the directory's `tasks.md` under
  the directory's `automation.json`, checks the `status` of `plan.md`, and
  gives `spec.md` to the build session. `s<N>-tasks.md` is not a phase
  source, and there is no `s<N>-automation.json`. What changes for a run is
  only what the two scripts now report, since the driver calls them: a run
  is refused at preflight when an increment in the directory is invalid, and
  the origin gate (preflight, after each phase, at a resume) stops a run
  when an increment has no origin or the record is older than an increment
  file. A build session that edits `s<N>-plan.md` or `s<N>-spec.md` therefore
  stops its run, as one that edits `plan.md` or `spec.md` does.

### Documentation

- **FR-16.** The convention and both gates' behaviour are documented where
  the base convention is: the spec-workflow skill (the file names, the
  prefix rule, what `validate-spec.sh` requires of an increment, and that
  the driver builds `tasks.md` only), the origin-confirmation skill (an
  increment plan carries its own `origin:` with an identifier and no
  exemption; one record covers base and increments; the record goes stale
  on an increment's plan or spec; the origins read and the working claim of
  a record cover each increment), and `docs/spec-driven-development.md` (the files in the directory listing and
  a short paragraph). The header comment and the usage text of each script
  say what it now reads. The generated copies under `adapters/` are
  regenerated. `CHANGELOG.md` gets one new entry under `[Unreleased]`,
  `### Added`. None of these says that the `/origin-check` command itself
  mentions increments: its text is not changed here (see "Left for the
  owner").

## Constraints

- No file under a `.claude/` directory is edited (`claude_code/.claude/`,
  `adapters/claude-code/.claude/`): no agent of this batch can write there.
  `scripts/generate.sh` is still run; with no source under `.claude/`
  changed it rewrites nothing there.
- No change to `scripts/auto-build-loop.sh`, `scripts/validate-collaboration.sh`
  (it reads only `collaboration/`), `scripts/validate-pitch.sh`, the Pi
  runtime, or any existing assertion of an existing suite.
- No new option, environment variable, exit code or configuration key.
- No increment file is added under `specs/` of this repository; every
  fixture lives in a temporary directory.
- No second dating rule: the increment files go through the function that
  dates `plan.md` and `spec.md`.
- `tests/test-hooks.sh`, a harness launcher, `cmux`, `osascript` and the
  `ollama` CLI are never run.

## What is not built

- **The driver building an increment.** Making `auto-build-loop.sh` take an
  increment (its `s<N>-tasks.md` as the phase source, its plan's `status`,
  its spec in the prompt, a config for it) is separate work with its own
  design questions. FR-15 states what the driver does until then.
- **The Pi runtime's gate.** `adapters/pi/runtime/workflow/sdd.ts` mirrors
  part of `validate-spec.sh` (it does not check `origin:`, the section
  headings or the `status` value today) and will not read increment files
  after this change. Its parity tests run over fixed fixtures with no
  increment file, so they stay true. Bringing it level is a follow-up.
- **Unattended admission for an increment.** `--unattended` proves
  `verification.yaml` against the base `spec.md` only.
- **The wiki pages** under `knowledge/wiki/`: what they say about the two
  scripts stays true; a page for the increment convention goes through the
  wiki's own promotion workflow.
- **A rule for near-miss names.** `s2a-plan.md` is ignored, not refused.

## Left for the owner

One file under `.claude/` describes what the origin gate reads and cannot
be edited by this batch. The gate and the origin-confirmation skill, which
the command points to as "the full protocol", are complete without it; the
command's step 4 just keeps naming the base files only. After this change
is merged, edit `claude_code/.claude/commands/origin-check.md`, step 4, in
three places, then run `bash scripts/generate.sh` (it updates the copies in
`adapters/claude-code/.claude/commands/`, `adapters/claude-code/plugin/commands/`
and `adapters/pi/resources/prompts/`):

1. Replace
   `is older than the most recent edit to` + "`plan.md` / `spec.md`." with:
   is older than the most recent edit to `plan.md` / `spec.md`, or to an
   increment's `s<N>-plan.md` / `s<N>-spec.md`.
2. After the bullet that begins "Read every link in the `origin:` block of",
   add the bullet:
   - Do the same for the `origin:` block of every `s<N>-plan.md` in the
     directory.
3. Replace the bullet "State the working claim (one paragraph derived from
   the current `spec.md`)." with:
   - State the working claim (one paragraph derived from the current
     `spec.md`, plus one sentence per increment derived from its
     `s<N>-spec.md`).

## Acceptance Criteria

- **AC-1 (additive).** `bash specs/increment-spec-artifacts/check-additive.sh`
  exits 0. It runs both scripts as they were at the base commit and as they
  are now over this repository's `specs/` tree (`validate-spec.sh --all`,
  then both scripts for every directory) and fails on any differing output
  line or exit code. It is part of `test.command`.
- **AC-2.** The new suite `tests/test-validate-spec-increments.sh` passes and
  covers FR-1 to FR-7 with the cases listed in `plan.md`; CI runs it.
- **AC-3.** `tests/test-origin-alignment.sh` passes with its 26 existing
  assertions unchanged and the new cases of `plan.md` for FR-8 to FR-14,
  among them the commit-order cases: an increment spec amended in a later
  commit is stale although the record's modification time is newer, and a
  record committed after the increment files is fresh although its
  modification time is older.
- **AC-4.** Both suites pass when `bash` is 3.2 (it is on this host) and on
  CI's Bash 5.
- **AC-5.** `git diff <base> -- scripts/auto-build-loop.sh scripts/validate-collaboration.sh adapters/pi/runtime claude_code/.claude adapters/claude-code/.claude`
  is empty.
- **AC-6.** `bash scripts/generate.sh` leaves `adapters/` unchanged,
  `bash scripts/check-doc-accuracy.sh` is clean, and the site content step
  passes.

## Decisions taken without the owner

1. **The prefix is `s` plus digits only.** The issue's `s[0-9]*-plan.md` also
   matches `s2a-plan.md` and `s2-draft-plan.md`. The stricter rule keeps the
   change additive for any file that merely starts with `s` and a digit.
   Near misses are ignored, not refused.
2. **An increment's spec or tasks file without its plan fails** (FR-4 rule
   1, FR-9 rule 1). The issue's patch looks only for `s<N>-plan.md`, so a
   lone `s2-spec.md` would stay unchecked, which is the defect the issue
   reports.
3. **A lightweight increment needs all three headings**, `## User Scenarios`
   included, though a lightweight base needs two. This is what the issue
   states and what its patch does.
4. **An increment has no `internal` or `unrecoverable` exemption** (FR-9), as
   in the issue's patch.
5. **An exempt base with increments is still gated** (FR-12). The issue's
   patch puts its checks after the point where an `internal` base has
   already exited 0, so such a directory's increments would never be
   checked. This goes beyond the patch.
6. **Dating follows the script's current rule** (FR-11), not the
   modification times of the issue's patch, which was written against the
   script as it was before the commit-order change.
7. **The driver is left alone** (FR-15) and building an increment with it is
   not part of this work.
8. **The Pi runtime's gate is left alone.**
9. **The `/origin-check` command text is left for the owner**, because no
   agent of this batch can edit a file under `.claude/`. The issue asks for
   the two scripts; the pull request still closes it.
10. **`spec_mode: full`**: the issue names none; the change touches more than
   two files.

## For the owner

- Decisions 2 and 5 make the gates stricter than the patch running in the
  other repository. A directory there with a lone `s<N>-spec.md`, or with an
  `internal` base and an increment that has no record, passes its vendored
  copy and will fail this one.
- Decision 3: say so if a lightweight increment should need only
  `## Requirements` and `## Constraints`, like a lightweight base.
