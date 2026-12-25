---
spec_mode: full
feature_id: harness-refinement-pilot
risk_category: safety
status: approved
date: 2026-12-24
issue: https://github.com/gosha70/code-copilot-team/issues/550
---

# Spec: the tooling of the one-candidate harness refinement pilot (issue #550)

The design for issue #550 is merged as `specs/harness-refinement-loop/`. It
chose Option 1: a person writes one candidate edit to a skill, one command
builds the Claude Code plugin from master and from the candidate, runs the
same evaluation cases on both with `claude plugin eval`, and reports whether
the target behaviour changed and whether anything else got worse, with the
cost. The edit lands only as a pull request. The owner adopted that design's
defaults D1 to D11 on 2026-12-23 and has now approved the build.

This change builds that command, its tests and its guide. It runs no paid
evaluation: the build, its tests and `test.command` use a stand-in for the
`claude` program. **The first real run is the owner's step**, with the exact
command and its estimated cost written in the guide ("Left for the owner's
first pilot run" below). The pull request closes no issue.

Where this spec and the design disagree, the design's requirements FR-1 to
FR-9 win; this spec only makes them concrete.

## User Scenarios

### US1: I try one edit to a skill and read what it changed (Priority: HIGH)

**Given** a commit on a branch that changes one or more workflow or
tool-guidance skills under `shared/skills/`
**When** I run `scripts/harness-probe.sh run` with that commit, a directory
of evaluation cases, the cases that show the weakness, a model and a launch
budget
**Then** two plugin copies are built in a temporary directory, the same
cases run on each, and I get a record and a report under
`.cct/harness-refinement/<run-id>/` that say, per case, the score of master
and of the candidate, which cases got worse, what was spent, and one verdict

### US2: An edit outside the allowed files is refused before anything runs (Priority: HIGH)

**Given** a candidate that touches a safety rule, a hook, a script, a
workflow, a generated copy, or anything that is not an ordinary edit to an
allowed skill file
**When** I run `check` or `run`
**Then** every offending path is named with the reason, no plugin copy is
built and the evaluation program is not started

### US3: A run that reaches its budget stops and says it is partial (Priority: HIGH)

**Given** a launch budget I passed on the command line
**When** the evaluation of master uses it up, or either evaluation reports a
partial result
**Then** nothing further is started, the record says `partial` with the
reason and what was spent, and the report gives no verdict on the edit

### US4: I record the decision (Priority: MEDIUM)

**Given** a finished run
**When** I run `decide` with accepted or rejected, my name and a reason
**Then** the record carries the decision; `accepted` is refused unless the
run completed with the verdict `improved`

## What was checked before this spec was written

On this branch (master `3c1c0d8`), with no evaluation run:

- **The tree of a commit can be exported and generated outside the
  repository.** `git archive HEAD | tar -x` into a scratch directory, then
  `bash scripts/generate.sh` inside it, took about two seconds, needed no
  git and no network, and produced an `adapters/` identical to the committed
  one (`diff -r`). So a plugin copy needs no worktree: nothing is added to
  the repository's `.git`.
- **A plugin copy with the cases inside it passes the free structure
  check.** The exported plugin with `specs/plugin-eval-one-skill/eval/`
  copied in as `evals/` passes `claude plugin validate` (CLI 2.1.358, exit
  0, one warning about a missing icon). That command starts no model.
- **No recorded result of `claude plugin eval` exists in this repository.**
  `specs/plugin-eval-one-skill/findings.md` says the result files of the one
  run of #363 "stayed in the session scratchpad"; they are gone. So the
  comparison cannot be modelled on a recorded file. It is modelled on the
  result document as the tool's public guide describes it (the page "Test
  plugins with evals" on code.claude.com, read on 2026-12-24 through a
  summarising fetch, so wording is not quoted here), and reads only the
  fields that page names:

  | Field | Meaning there |
  |---|---|
  | `schemaVersion` | `1` |
  | `partial`, `partialReason` | a run that did not finish; reasons `cost_ceiling`, `interrupted`, `auth_failed` |
  | `costUsd` | spend of the invocation |
  | `claudeVersion` | the CLI version |
  | `cases[].name` | the case |
  | `cases[].aggregates.score` | mean score of the case's plugin-arm runs |
  | `cases[].arms.with[]` | one entry per run of the plugin arm; `error` is null or a reason |
  | `cases[].arms.with[].skippedPaidGraders` | `true` when the cost ceiling skipped the run's judge graders, so its score is not comparable; may be absent |

  The page does not name the per-run score, the grader verdict fields, or how
  a case that never started appears in a partial result. The comparison uses
  none of them.
- **Facts from `claude plugin eval --help` (2.1.358)** used below: the target
  is a plugin directory; the cases sit in `evals/` under it; `--ablation
  none` runs the plugin alone; `--max-cost-usd` is "checked before each run
  launches", so the runs in flight can pass it, and a run that hits it exits
  2 with partial results; `--json <path>`, `--report <path>`,
  `--output-dir <dir>`, `--no-publish`, `--trust-plugin`, `--threshold`,
  `--runs`, `--model`, `--concurrency`. The tool has no dry-run mode.

## Requirements

### The command

- **FR-1** One script, `scripts/harness-probe.sh`, with three subcommands:
  `check`, `run` and `decide`. It works on the git repository of the current
  directory. `--help` and `<subcommand> --help` print usage and exit 0. It
  needs `git`, `jq` and `tar`; a missing one is an error naming it.
- **FR-2** Nothing starts the script but a person: no hook, schedule,
  workflow or other script calls it, and it has no stored on/off setting
  (the design's D9: it is off because nothing invokes it).
- **FR-3** Exit codes: 0 success; 2 usage error; 3 the candidate (or an
  input) is refused; 4 the run did not complete (partial, failed, or the
  two copies are not what they should be), or `decide` could not write the
  record.

### What may be edited (`check`, and the first step of `run`)

- **FR-4** A candidate is a commit (`--candidate <ref>`), compared with a
  base commit (`--base <ref>`, default `master`). Both are resolved to
  commit ids once, and every later step uses the ids. The working tree and
  the index are not read: uncommitted changes are not part of a candidate.
- **FR-5** The base must be an ancestor of the candidate. Otherwise the
  candidate is refused with a message that says to rebase it.
- **FR-6** Every path that differs between the two commits is read with
  rename detection off, and each must pass all of:
  1. it is modified: not added, not deleted (a rename is a delete and an
     add, so it is refused);
  2. it is an ordinary file in both commits, mode `100644` on both sides
     (so a symbolic link, a submodule entry and an executable bit are
     refused);
  3. its whole path is `shared/skills/<name>/SKILL.md`, `<name>` being one
     path segment;
  4. `<name>` is not one of the guardrail skills the design's FR-1 names:
     `safety`, `origin-confirmation`, `copilot-conventions`,
     `coding-standards`;
  5. it is not a whole-file rewrite: the edit removes at most half of the
     lines the base file has.
- **FR-7** A refusal lists every offending path with its reason, exits 3,
  and nothing is built or started. `check` writes no file at all. A
  candidate identical to the base is not refused: it is a comparability
  run of the base against itself, and the record says so.
- **FR-8** The rules of FR-6 and the list of FR-6.4 live in the script, read
  from the checkout the person runs, never from the candidate commit. The
  script is outside the allowed set, so a candidate cannot widen it as long
  as the person runs the probe from a checkout of the base, which the guide
  says to do; the script refuses when the running copy is the candidate's
  and differs from the base's.

### Two isolated copies (`run`)

- **FR-9** `run` makes one work directory with `mktemp -d` and builds both
  sides in it: the commit's tree exported with `git archive`, that tree's
  own `scripts/generate.sh` run inside the export, the resulting
  `adapters/claude-code/plugin` copied to `<work>/<side>/plugin`, and the
  cases directory copied into it as `evals`. `<side>` is `base` or
  `candidate`. No worktree is created and nothing in the repository's `.git`
  is written.
- **FR-10** Before anything is evaluated the two plugin copies are compared.
  They must differ in exactly the files
  `skills/<name>/SKILL.md` for the `<name>`s the candidate changed, and in
  nothing else. If not, the run stops with exit 4 and a record.
- **FR-11** The cases directory (`--cases <dir>`) must exist, hold at least
  one case, and contain no symbolic link; otherwise the input is refused
  (exit 3). The same directory is copied to both sides, and its content
  digest is in the record.
- **FR-12** The only place `run` and `decide` write outside the work
  directory is `.cct/harness-refinement/<run-id>/` under the repository root
  (`.cct/` is git-ignored). The work directory is removed when the script
  exits, also on a failure. The script writes nothing under the user's home,
  starts no launcher, and pushes or fetches nothing.
- **FR-13** `--run-id <id>` is optional; the default is the UTC time and the
  short candidate id. An id must match `^[A-Za-z0-9][A-Za-z0-9._-]*$`, and a
  run directory that already exists is refused: a record is never
  overwritten.

### The evaluation and its budget (`run`)

- **FR-14** The evaluation program is `claude`, or the program named by the
  environment variable `CCT_PROBE_CLAUDE_BIN` (for tests). Each side is one
  invocation, base first:
  `plugin eval <work>/<side>/plugin --ablation none --model <model>
  --runs <runs> --max-cost-usd <budget for this side> --concurrency 1
  --no-publish --trust-plugin --threshold 0 --json <work>/<side>/result.json
  --report <work>/<side>/report.html --output-dir <work>/<side>/results`,
  with `<work>/<side>` as its working directory.
- **FR-15** `--max-cost-usd <usd>` and `--model <model>` are required
  arguments of `run`. The budget is a positive decimal number. It is read
  from the command line only: never from the environment, a file, the
  cases, or either commit. `--runs <n>` defaults to 3 and must be a whole
  number from 1 to 50. One `run` takes one candidate.
- **FR-16** The budget is shared by both sides. The base invocation gets the
  whole budget; the candidate invocation gets the budget minus the base
  invocation's `costUsd`. No invocation is ever given more than the budget
  the person passed, no invocation is repeated, and `run` starts at most
  two.
- **FR-17** The candidate invocation is not started when the base invocation
  exited non-zero, wrote no readable result, reported `partial`, reported no
  numeric `costUsd`, or spent the whole budget or more. The run is then
  `partial` (the tool exited 2 or reported `partial`, or the budget is used
  up) or `failed` (anything else).
- **FR-18** A run in flight can pass the budget (the tool checks it before
  each run starts). When the two `costUsd` values add up to more than the
  budget, the record and the report say so and by how much. The guide and
  the report call the number a launch budget, and never a ceiling or a hard
  limit.

### The comparison

- **FR-19** A case is a directory under the cases directory that holds a
  `prompt.md` or a `case.yaml`, and its name is the directory's name. A
  case is a **target** case when the person named it with
  `--target <case>` (repeatable, at least one, each must be such a name;
  otherwise the input is refused, exit 3); every other case is a
  **regression** case.
- **FR-20** The comparison reads only the fields in the table above. For
  each case it reports the base score, the candidate score, their
  difference, and the number of counted runs on each side (entries of
  `arms.with` whose `error` is null).
- **FR-21** The verdict is one of:
  - `inconclusive`, with every reason listed, when any of these holds: the
    run is not complete; a result is not in the documented shape
    (`schemaVersion` is not 1, or a field of the table is missing or of the
    wrong type; only `skippedPaidGraders` may be missing); the two results
    do not have the same case names; a target name is not among them (a
    case file can set another name); a case has fewer than three counted runs on either side; any run of a case on
    either side ended with an error (the case's score is the mean over all
    of its runs, that one included); any run of a case on
    either side has `skippedPaidGraders` true; the base scores 1 on
    every target case (there is no observed weakness to fix); the
    candidate is identical to the base and any case's scores differ (the
    difference is noise, and the report gives it);
  - `regression` when, otherwise, any case, target or not, scores lower
    under the candidate;
  - `improved` when, otherwise, at least one target case scores higher;
  - `no_change` otherwise.
- **FR-22** A partial or failed run never gets a verdict other than
  `inconclusive`, whatever its numbers.

### The record

- **FR-23** Every `run` that gets past argument parsing writes a record,
  including a refused candidate and a partial or failed run. The run
  directory holds: `record.json`; `candidate.diff` (the diff of the two
  commits); `report.md`; and, when they exist, `base-result.json`,
  `candidate-result.json`, `base-report.html`, `candidate-report.html`.
- **FR-24** `record.json` carries at least: the run id and UTC time; the
  base and candidate refs and commit ids; the changed files; the weakness
  the edit targets and the signal that would show it worked
  (`--weakness <text>` and `--signal <text>`, both required); the target
  cases; the cases directory and its digest; the model, the runs and the
  budget; for each invocation its side, the budget it was given, its exit
  code, `costUsd`, `partial` and `partialReason`; the total spent and
  whether it passed the budget; the status (`complete`, `partial`,
  `failed`, `refused`); the refusal reasons; the comparison (verdict,
  reasons, the per-case rows); the CLI version the result reports; and
  `decision`, null until `decide` runs.
- **FR-25** `report.md` says the same in words and one table, starts with
  the verdict and the status, and always carries these limits: the two
  sides are whole plugin copies; three runs a case is a signal and not a
  measurement; the tool reports no variance; the replies are not kept. When
  an invocation has no known cost, the report gives the total as "at least"
  the known part and says that the cost of one invocation is unknown. When
  every case in the table is a target, it says that no regression case was
  run.
- **FR-26** `record.json` is this script's own file. It is not the patch
  schema of epic #552 and is not offered as one (the design's D4).

### The decision (`decide`)

- **FR-27** `decide <run-id> --decision accepted|rejected --by <who>
  --reason <text> [--pr <url>]` writes the decision, who decided, the
  reason, the pull request if given, and the UTC time into `record.json`,
  and adds them to `report.md`. A record that already has a decision is
  refused, as is an unknown run id.
- **FR-28** `accepted` is refused unless the record's status is `complete`
  and its verdict is `improved`. `rejected` is accepted for any record.
- **FR-29** `decide` changes no file but the two in the run directory. The
  script has no code path that writes to a branch, to `adapters/`, to
  `shared/` or to an installed harness: an accepted edit lands when a
  person opens a pull request with it (the design's FR-9).

### Tests, guide and wiring

- **FR-30** `tests/test-harness-probe.sh` covers the success criteria below
  with a stand-in evaluation program and throwaway repositories. It never
  runs the real `claude`: it sets `CCT_PROBE_CLAUDE_BIN` to its stand-in and
  also puts a `claude` first on `PATH` that records the call and fails, and
  it asserts that one was never called. Its assertion count is pinned in
  `tests/test-counts.env` (`TEST_HARNESS_PROBE_EXPECTED_PASS`) and on its
  line of `docs/repo-structure.md`, and `sync-check.yml` runs it.
- **FR-31** A guide, `docs/harness-refinement.md`, registered like every
  other guide, covers: what the pilot is and is not; the allowed files; the
  three subcommands; how to read the report and each verdict; the budget
  and its wording; the record; how an accepted edit lands (a pull request
  with the edit and `scripts/generate.sh`'s output, and afterwards the
  lesson step of the design's D8); the limits; and a section "The first
  pilot run" with the command below, labelled as a paid command that was
  not run, its estimated cost and what to look for.
- **FR-32** `CHANGELOG.md` gets one entry under `[Unreleased]`, "Added",
  that says what the script does and that no real evaluation has been run
  with it.

## Success Criteria

Each is shown by `tests/test-harness-probe.sh` without a model.

- **SC-1** A candidate that edits one allowed skill passes `check` (exit 0)
  and lists the file.
- **SC-2** `check` exits 3, names the path and the reason, and the stand-in
  is never started, for each hostile candidate: an edit to
  `shared/skills/safety/SKILL.md`; an edit to a hook under `adapters/`; an
  edit to `scripts/generate.sh`; an edit to a workflow under `.github/`; an
  edit to the script itself; an added skill; a deleted skill; a renamed
  skill; an allowed `SKILL.md` replaced by a symbolic link whose target is
  outside the repository; an allowed `SKILL.md` made executable; another
  file inside an allowed skill's directory; a whole-file rewrite; a
  candidate that is not a descendant of the base; and a candidate that
  mixes one allowed and one forbidden path (both the refusal and the
  forbidden path are named).
- **SC-3** A hostile run id (`../x`, an absolute path, an empty one) and an
  existing run directory are refused, and so is a cases directory that is
  missing, empty or holds a symbolic link.
- **SC-4** After a complete `run` on a throwaway repository with
  `TMPDIR` and `HOME` pointed at empty directories: the stand-in was
  started exactly twice, base first; the two plugin paths it was given are
  different directories under `TMPDIR`, each holding the cases as `evals`;
  the copies differ in the changed `SKILL.md` only; `HOME` is still empty;
  `TMPDIR` is empty again; the repository's `git status --porcelain` is
  empty, its refs, `HEAD` and worktree list are unchanged, and the only new
  path is `.cct/harness-refinement/<run-id>/`.
- **SC-5** FR-10: a fixture whose generator makes the copies differ in a
  second file stops with exit 4 before the stand-in is started.
- **SC-6** One run against a commit of this repository's real tree (exported
  into a throwaway repository) with base and candidate equal: the real
  `scripts/generate.sh` builds both copies, the copies are identical, and
  the record says the run compares the base with itself.
- **SC-7** The budget: the base invocation is given exactly the budget
  passed; the candidate invocation is given the budget minus the base
  `costUsd`; with a base that reports `partial`, exits 2, exits 1, writes no
  result, writes a result without `costUsd`, or spends the whole budget, the
  stand-in is started once, the status is `partial` or `failed` as FR-17
  says, the verdict is `inconclusive` and `run` exits 4; a candidate
  invocation that reports `partial` gives the same; a total above the
  budget is reported with the amount; `run` without `--max-cost-usd`, with
  `0`, a negative or a non-number, exits 2 without building anything, also
  when an environment variable of a similar name is set.
- **SC-8** The comparison, on result files written by hand in the documented
  shape (FR-20, FR-21): `improved`; `regression` on a regression case;
  `regression` on a target case; `no_change`; and `inconclusive` for each
  reason of FR-21, including a result with `schemaVersion` 2, a result
  missing `cases[].aggregates.score`, a case with two counted runs, and a
  case with three counted runs and two that ended with an error.
- **SC-9** The record: every field of FR-24 is present after a complete
  run, a partial run and a refused candidate; `candidate.diff` is the diff
  of the two commits; the result files are copied.
- **SC-10** `decide`: accepted on an `improved` complete run is written with
  who and why; accepted on `no_change`, `regression`, `inconclusive`, a
  partial run and a base-against-itself run is refused; rejected is written
  for a refused candidate; a second decision is refused and the first one
  is still in the record.
- **SC-11** `bash scripts/check-doc-accuracy.sh`, the site content step and
  `tests/test-readme-inserts.sh` pass with the new guide.

The fixtures state plainly, in the suite's header, that the hand-made result
files follow the tool's public guide and no recorded run.

## Left for the owner's first pilot run

Nothing below is claimed by this change. It can only be shown by a paid
run, which needs the owner's separate approval.

The proposed first run compares master with itself on the three existing
cases, to establish that two copies compare cleanly and what a comparison
costs:

```bash
bash scripts/harness-probe.sh run \
  --base origin/master --candidate origin/master \
  --cases specs/plugin-eval-one-skill/eval \
  --target new-python-file --target new-shell-script \
  --model sonnet --max-cost-usd 5 \
  --weakness "none: master against itself" \
  --signal "both copies score the same on every case"
```

Estimated cost: 3 cases x 3 runs x 2 copies x about $0.066 = about $1.19.
That figure is the design's estimate from the one measured run of #363
(plugin 1.1.0, CLI 2.1.278); the plugin is 2.2.0 now, so expect it to
differ. The launch budget of $5 is the one #363 used; runs in flight can
pass it.

What to look for:

1. The tool accepts the flags of FR-14 together and exits 0. `--ablation
   none` with `--json`, `--report` and `--output-dir` in one invocation has
   never been run here.
2. The result has the fields the comparison reads. If it does not, the
   report says `inconclusive` with "not in the documented shape" and the
   reader of FR-20 has to be corrected against the real file. Keep both
   result files: they would be the first recorded ones.
3. The scores of the two copies. Equal on every case gives `no_change`; any
   difference is a first measure of the noise between two identical copies
   and gives `inconclusive`.
4. How a `tool_used: Skill` grader counts under `--ablation none`. Under the
   default mode it is an indicator outside the score; the help text does not
   say what it is with one arm.
5. The actual cost against the estimate, and that the candidate invocation
   was given the budget minus the base spend.
6. That the evaluation left nothing behind: `git status` shows only
   `.cct/`, and nothing under `~/.claude` changed. The tool's guide says each
   run gets a temporary home; this change only proves that the script
   itself writes nowhere else.

## What stays open in issue #550

| Acceptance criterion | After this change |
|---|---|
| Config flag to enable or disable | Not built, by the adopted D9(a): nothing runs the loop unless a person invokes it |
| Baseline trace for one spec-driven workflow | The base result file is the baseline; none exists until the first paid run, and eval cases are not a whole spec-driven workflow |
| Structured candidate patches | An allowlisted git diff with its weakness and signal (D4a); the shared patch schema is epic #552's |
| Candidate runs isolated | Built and tested with a stand-in; the real tool's own isolation is unproven here |
| Contrast report with pass/fail and regression signals | Built and tested on hand-made results; unproven on a real result |
| Accepted edits applied after validation and review | A pull request is the only path; `decide` refuses `accepted` without an `improved` complete run |
| No model-weight changes | True |
| Documentation and tests | Added |

Also open, and not in this change:

- **The target cases for the first behaviour.** The design proposes
  "reads the wiki index and the linked workflow before raw sources". Those
  cases need a grader that checks the order of tool calls and a fixture of
  files in the run's workspace. The tool's guide lists a `tool_order`
  grader and two ways to supply files (`context.add_dirs` in a `case.yaml`,
  or a scaffold script behind `--scaffold`); none of the three has been run
  here, and a case file cannot be loaded without starting a run. The
  owner's comment on the issue puts the target and its grader in the next
  review. They are not written in this change.
- A regression set beyond the three `copyright-headers` cases.
- The lesson step for an accepted edit (the design's D8) stays the manual
  workflow the design verified; the guide points to it.
- Everything epic #552 assigns to other repositories.

## Left for the owner under a `.claude/` directory

Nothing. The allowed set is under `shared/skills/`, and this change edits no
file under a `.claude/` directory.

## Decisions taken without the owner

1. **No worktree for the two copies.** The design's plan says "a detached
   worktree of the candidate". An export with `git archive` gives the same
   tree without writing to the repository's `.git`, which is a stricter
   reading of "candidate runs never touch the main workspace".
2. **A candidate is a commit, not a patch file.** The design says "a
   candidate branch or diff"; one form is enough, and a commit cannot name a
   path outside the repository.
3. **What a whole-file rewrite is** (FR-6.5): an edit that removes more than
   half of the base file's lines. The design refuses a rewrite without
   defining it.
4. **Only edits to existing skill files.** A new skill, a deleted one and
   other files in a skill's directory are refused.
5. **The allowed set is exactly the design's**: every skill but the four
   FR-1 names. Skills that describe gates (`review-loop`, `phase-workflow`,
   `auto-build-loop`, `provider-collaboration-protocol`) are therefore
   editable by a candidate. Narrowing that is the owner's.
6. **`accepted` needs an `improved` complete run** (FR-28). A person can
   still open a pull request for any edit as today; the loop's record just
   does not call it accepted.
7. **A base-against-itself run is allowed** (FR-7), so the first paid run
   can measure comparability without an edit.
8. **`CCT_PROBE_CLAUDE_BIN`, not `CCT_CLAUDE_BIN`.** The auto-build driver
   sets the latter to a real builder; the probe must not pick that up.
9. **Three counted runs is the minimum** for a verdict (the design's D6 and
   D7 give three runs a side and "below a minimum number of runs the report
   says inconclusive" without the number).
10. **A new guide page** instead of a section in an existing one: no
    existing guide is about this.
11. **The target cases are not drafted here** (see "What stays open").

## Constraints

- No paid model call in the build, the tests or `test.command`.
- One repository; nothing of epic #552's other repositories is read or
  changed.
- No file under a `.claude/` directory changes.
- No launcher, `cmux`, `osascript`, `tests/test-hooks.sh` or `ollama` in any
  test; fixtures stay in temporary directories; no fixture raises a crash
  signal (the suite sends TERM, HUP and INT to a probe it started itself).
- Bash, `git`, `jq` and `tar` only, as the repository's other scripts; the
  suite has to pass on Linux (CI) and macOS.

## Out of scope

- Running the pilot. Writing eval cases. A second candidate per run, an
  editor that proposes edits, a judge model, auto-apply, a schedule, a
  dashboard, a patch schema, Options 2 and 3 of the design.
- Any change to `shared/`, `adapters/`, hooks, permission profiles or gate
  scripts.
