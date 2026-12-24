---
spec_mode: full
feature_id: harness-refinement-pilot
risk_category: safety
justification: |
  The script decides which harness files a candidate may edit and runs a
  program that spends money under a budget. A mistake in either is a safety
  defect, and the change touches more than two files.
status: approved
date: 2026-12-24
issue: https://github.com/gosha70/code-copilot-team/issues/550
origin:
  issue: https://github.com/gosha70/code-copilot-team/issues/550
  user_messages:
    - "2026-12-23 (comment on the issue): adopt the D1 to D11 planning defaults for a manual pilot with one candidate; every guardrail diff requires human review in every version; planning is authorized; implementation and paid model runs require separate approval"
    - "2026-12-24: auto-build every open issue that has no assignee, three at a time; each issue gets a planner, a builder and a code reviewer; the owner reviews the pull requests by hand in the morning"
    - "2026-12-24, as relayed to the planner by the orchestrating session: stop holding this issue and build it. Taken as the implementation approval; it is not the approval of a paid run"
  origin_claim: |
    An RFC: an optional loop that records a baseline trace of a coding task,
    lets an editor propose limited structured edits to spec-workflow
    instructions, guardrail rules and tool guidance, runs candidates in
    isolation from the main workspace, reports behavioural contrast with
    pass/fail and regression signals, applies only accepted edits after
    validation behind a human-review gate, and stores lessons; with a config
    flag, docs and tests; no model weights, no autonomous editing of
    arbitrary code, no replacing of safety rails. The owner then adopted the
    merged design (`specs/harness-refinement-loop/`): Option 1, a manually
    triggered pilot with one candidate, the plugin-evaluation loop, edits
    limited to workflow and tool-guidance skills (never a safety rule, hook,
    permission profile or gate), a person reading every guardrail diff in
    every version, a budget the starter passes and the loop never raises,
    every proposed, accepted and rejected edit recorded with its evidence,
    and a pull request as the only way an edit lands. Implementation is
    approved; a paid run is not.
---

# Plan: the tooling of the one-candidate harness refinement pilot (issue #550)

Approved under the owner's standing instruction of 2026-12-24 for this batch
(plan and implement without a human in the loop; the owner reviews the PR),
and the owner's instruction, relayed by the orchestrating session, to build
this issue. No paid run is approved.

## Where this differs from the design's pilot plan

| The design's plan says | This plan | Why |
|---|---|---|
| The candidate's plugin comes from "a detached worktree of the candidate" | Both trees are exported with `git archive` into a temporary directory | Same tree, and the repository's `.git` is not written. Checked: the export plus the generator reproduces the committed `adapters/` |
| The command "takes a candidate branch or diff" | A commit only | One form is enough |
| "Eval cases, written and reviewed before any run" | Not in this change | They need grader and fixture features never run here and cannot be loaded without a paid run; the owner's comment puts them in the next review (spec, "What stays open") |
| "One owner-authorised real run ... written up as `findings.md`" | The command and what to look for are written down; the run is the owner's | No paid run is approved |
| "Docs: a section in `docs/`" | A guide page of its own | No existing guide is about this |
| A wiki-first target and a $1.98 five-case estimate | The first run proposed is master against itself on the three existing cases, estimated $1.19 | It is the cheapest run that answers the design's open question (do two copies compare cleanly, at what cost), and needs no new case |

Nothing here reverses a decision of the design. Its requirements FR-1 to
FR-9 bind this change as written.

## Files

| File | Change |
|---|---|
| `scripts/harness-probe.sh` | New. The three subcommands (spec FR-1 to FR-29) |
| `tests/test-harness-probe.sh` | New. SC-1 to SC-10 with a stand-in evaluation program |
| `tests/test-counts.env` | `TEST_HARNESS_PROBE_EXPECTED_PASS` |
| `docs/repo-structure.md` | A line for the script and a line for the suite with its count |
| `.github/workflows/sync-check.yml` | A step that runs the suite |
| `docs/harness-refinement.md` | New guide (FR-31) |
| `scripts/session_analytics/config_data/learn-sections.json` | The guide's path in the "guides" section, which is what registers a guide |
| `docs/README.md`, `llms.txt` | Regenerated from the registry (`scripts/generate-readme-inserts.sh`, `scripts/generate-llms-txt.sh`); never edited by hand |
| `CHANGELOG.md` | One entry under `[Unreleased]`, "Added" (FR-32) |

No file under `shared/`, `adapters/` or any `.claude/` directory changes, so
`scripts/generate.sh` has nothing to regenerate.

## The script

Bash with `set -euo pipefail`, `jq` for every JSON read and write, in the
manner of `scripts/pre-pr-check.sh` and `scripts/cooldown-supervisor.sh`.
The spec's requirements are the interface; this section says only how the
parts fit.

1. **Resolve.** Repository root from `git rev-parse --show-toplevel`; base
   and candidate to commit ids with `git rev-parse --verify <ref>^{commit}`.
2. **Check** (FR-5 to FR-8). Ancestry with `git merge-base --is-ancestor`.
   The changed entries come from the raw, NUL-separated diff of the two
   commit ids with rename detection off, which gives each entry's two
   modes, its status and its path; the removed-line count of FR-6.5 comes
   from the numeric diff summary, and the base file's line count from the
   base blob. The four guardrail names and the path rule are constants at
   the top of the script. All reasons are collected before the script
   decides, so one refusal names every path.
3. **Build** (FR-9 to FR-11), once per side: export, run the exported tree's
   generator with its output discarded, require
   `adapters/claude-code/plugin/.claude-plugin/plugin.json`, copy the plugin
   out, copy the cases in. Then compare the two copies recursively and hold
   the list of differing files to the changed skills.
4. **Evaluate** (FR-14 to FR-18). One function runs one side and returns its
   exit code; the result file is read with `jq`. The subtraction for the
   candidate's budget is done by `jq`, not by the shell, so decimals are
   exact enough and no locale is involved.
5. **Compare** (FR-19 to FR-22). One `jq` program takes the two result
   files, the target names and the facts of the run (complete or not, base
   equal to candidate) and returns the comparison object of the record.
   Shape checks come first and each failure is a reason.
6. **Record** (FR-23 to FR-26). The run directory is created only after the
   arguments parse and the run id is accepted. `record.json` is written once
   at the end of `run` from the collected facts (through a temporary file in
   the run directory and a rename), also on every early stop: a single exit
   path writes the record and removes the work directory.
7. **Decide** (FR-27 to FR-29). Reads and rewrites `record.json` the same
   way and appends to `report.md`.

The work directory is removed by an exit trap. The script never calls
`git worktree`, `git checkout`, `git fetch`, `git push`, or anything that
writes a ref.

## Test strategy

One suite, `tests/test-harness-probe.sh`, in the style of
`tests/test-pre-pr-check.sh` (its assert helpers, the count check at the
end). No model is called anywhere.

- **Throwaway repositories.** A fixture repository is made with `git init`
  in a temporary directory. It holds a `.gitignore` with `/.cct/` as this
  repository's has, a few skills under `shared/skills/`
  (two allowed, plus `safety`), a hook file under `adapters/`, a workflow
  file, a copy of the real `scripts/harness-probe.sh` path as a tracked file
  (so that "an edit to the script itself" is a candidate), and a small
  `scripts/generate.sh` of its own that writes
  `adapters/claude-code/plugin/` from the skills the way the real one does
  for skills (a verbatim copy) plus a `plugin.json`. Hostile candidates are
  commits on branches of that repository. The script under test is always
  the real one in this checkout, run with the fixture repository as its
  current directory.
- **The stand-in evaluation program.** A shell script the suite writes into
  its temporary directory. It appends its arguments and working directory
  to a log, finds its side from the plugin path, and copies a result file
  the suite prepared for that side to the path after `--json`, then exits
  with the code the suite set for that side. It can also be told to write
  nothing. A second script named `claude`, first on `PATH`, logs and exits
  97; the suite asserts its log is empty at the end.
- **Result fixtures.** Written by the suite with `jq -n` in the documented
  shape (spec, "What was checked"). The suite's header says they follow the
  tool's public guide and that no recorded run exists in the repository.
- **Isolation** (SC-4): `HOME` and `TMPDIR` are empty directories inside the
  suite's temporary directory; the assertions are on the file system and on
  git's own listing of refs and worktrees before and after.
- **The real generator** (SC-6): the suite exports this checkout's `HEAD`
  with `git archive` into a temporary directory, makes it a repository with
  one commit, and runs a base-against-itself `run` there with the stand-in.
  This is the one place the real `scripts/generate.sh` runs, inside the
  work directory.
- The suite runs on Linux in CI: no macOS-only options of `sed`, `stat`,
  `date`, `mktemp` or `readlink`.

What the tests cannot show is in the spec under "Left for the owner's first
pilot run", and nothing in the guide or the changelog claims it.

## `test.command`

Runs under a throwaway `HOME`, with the node 24 path first and a `claude`
first on `PATH` that fails, so nothing in it can reach the real CLI:
`bash -n` on the script and the new suite when they exist, the pinned count
against `docs/repo-structure.md`, `tests/test-readme-inserts.sh` (the docs
index and `llms.txt` are generated blocks), `scripts/check-doc-accuracy.sh`,
and the site content step.

## Risks

| Risk | Handling |
|---|---|
| The real result file is not in the shape the public guide describes | The comparison reads eight named fields, checks each, and says `inconclusive` with the reason instead of guessing; the first paid run is where it is found out, and the spec says so |
| A test or the driver reaches the real `claude` and spends | The suite sets its own stand-in and puts a failing `claude` first on `PATH`; `test.command` does the same; the script reads `CCT_PROBE_CLAUDE_BIN`, never the driver's `CCT_CLAUDE_BIN` |
| The budget wording drifts to "ceiling" or "hard limit" | FR-18; the guide and report say "launch budget" and that runs in flight can pass it |
| The allowed set is read as covering gates | It is the design's set (four guardrail skills excluded); the spec lists the gate-describing skills that remain editable as a decision for the owner |
| The candidate's generator is trusted to build its plugin | FR-6 refuses any candidate that changes anything but allowed skill files, so the candidate's generator is the base's, byte for byte; FR-10 then holds the built copies to the same rule |
| `.cct/` is git-ignored, so the record of a rejected edit exists only on the machine that ran it | As the design's D3(a) and D8 have it; the guide says to attach `report.md` to the pull request of an accepted edit, and that a rejected edit's record is local |
| A new guide trips a count pinned elsewhere | `test.command` runs the docs gates and the README inserts suite; Session Analytics' docs test only sets lower bounds |
| The lychee link check in `check-doc-accuracy.sh` needs the network | As in every other bundle of this batch; a flake is a rerun, not a code fault |
