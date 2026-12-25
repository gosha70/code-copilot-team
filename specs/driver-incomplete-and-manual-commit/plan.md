---
spec_mode: full
feature_id: driver-incomplete-and-manual-commit
risk_category: integration
justification: |
  It changes which stop a phase gets and lets a resume continue a phase from
  commits no session made, in the driver every unattended run depends on.
status: approved
date: 2026-12-24
issue: https://github.com/gosha70/code-copilot-team/issues/629
origin:
  issue: https://github.com/gosha70/code-copilot-team/issues/629
  user_messages:
    - "2026-12-23: auto-build every open unassigned issue; the owner reviews the pull requests"
  origin_claim: |
    Issue #629 collects auto-build driver stops that needed a person's
    hands; each can be fixed on its own. Two are taken here, both seen in
    the run of issue #630. (1) A build session said with an
    `AUTO-BUILD-INCOMPLETE:` line that it could not do a task; the tests
    failed, the driver ran all three test-fix sessions and parked
    `test_failure`, reading the line only after tests pass. Expected: the run
    stops for what the session said before it spends fix sessions. (2) After
    a person committed the missing work, `--resume` ran the build session
    again, which had nothing to change, and the run parked `git_anomaly`.
    Expected: the phase continues from the commit, reviewed as part of the
    phase, with no new build session.
---

# Plan: two more stops of the auto-build driver

Approved under the owner's standing instruction of 2026-12-23 for this batch
(auto-build every open unassigned issue; the owner reviews the pull
requests).

## Files

| File | Change | Requirement |
|---|---|---|
| `scripts/auto-build-loop.sh` | the test loop, the phase commit, two resume arms, a few small functions, the phase's summary entry | FR-1 to FR-16 |
| `tests/test-auto-build-loop.sh` | scenarios in the "#629" section | SC-1 to SC-12 |
| `tests/test-counts.env`, `docs/repo-structure.md` | the driver suite's pinned count | SC-13 |
| `docs/auto-build.md` | see Documentation | FR-17 |
| `shared/skills/auto-build-loop/SKILL.md` and its four generated copies | loop steps 3 and 4, two rows of the resume table | FR-17 |
| `CHANGELOG.md` | one new entry under `[Unreleased]`, "Fixed" | FR-17 |

Nothing under a `.claude/` directory.

## Design

A prototype of this design was run in a scratch copy; what it showed is under
"What was tried". It is not on the branch.

### Stop 1 (`run_phase`, the loop after "Tests with bounded fix sessions")

After a failing run is recorded and journaled, and only for the first
attempt, read `session_incomplete_note` over `build-result-1.json` and
`build-result-2.json`. If it gives a line, `dispose "incomplete_phase"` with
FR-2's detail and FR-3's history. Reading it once keeps
`task_marker_midline` from being journaled at every attempt.

`dispose` already discards the session's edits to `tasks.md` and the spec
files, and leaves everything else in the tree.

### Stop 2

**Which commits.** One function lists the commits by hand after a base,
oldest first: `git log --reverse --no-merges <base>..HEAD` limited to paths
outside the spec directory, each passed to `is_session_commit`. One function
says why a range cannot be used (conditions 2 and 3): `merge-base
--is-ancestor`, `rev-list --merges`, `diff --quiet` outside the spec
directory.

**Whole work.** `phase_task_gaps` gets an optional third argument that leaves
out its "earlier attempt" part, which counts files changed before the phase
start. Those files are not in the review's diff, so neither a resume nor an
empty phase commit may lean on them (SC-12). The resume's measure also leaves
out files that only a session's own commit changed (SC-11). Existing callers
are unchanged. Its `skip` answer counts as
"cannot be told", not as whole.

**On resume.** One function, given the phase, the escalation's name and the
log of a green run when the arm has one, returns at once when the phase has
a `build_commit` or no `phase_base_ref`, or there is no commit by hand. It
then applies FR-7, FR-8, FR-12, FR-14 and FR-13 in that order. Callers:

- the `test_failure|build_session_error|git_anomaly` arm, after its test run
  and before `resolve_escalation`, for the two reasons other than
  `build_session_error`. Stops with a `parked_head` belong to a phase whose
  commit exists, so the function returns at once for them.
- the `incomplete_phase` arm, in the case where the phase has no
  `build_commit`, before `freeze_accepted_cuts`.

It records before the escalation is resolved: an interruption between the two
leaves the stop open and the phase commit set, and the next `--resume` goes
on to review from the same phase start.

**Why `run_phase` needs little change.** With `build_commit` set it already
skips the build session and goes to the task check, then to the review with
`phase_base_ref` as its base.

**At an empty phase commit (FR-10).** `driver_commit` returns 1 for "nothing
to commit" and 2 for a git failure; today both reach the same stop. Keep the
return code. The incomplete-line stop stays first. Then, only for 1 and only
with commits by hand, take them or add the reason to the `git_anomaly`
detail: HEAD is not where it was before the attempt's build session, the range
cannot be used, or a file counts only through the "earlier attempt" part. With
none, the detail stays exactly as it is. When the driver's own commit succeeds
and commits by hand exist, record `hand_commits`, or `hand_commits_merged`
when the range has a merge (FR-15).
The journal line must not say that no build session ran in this case.

**Records.** `build_commit`, `commits`, `hand_commits` (or
`hand_commits_merged`), `test_rc`,
`test_log`, `task_check` and `task_gaps` under `.phases[n]`. The log name
`test-by-hand-<escalation>.log` matches the evidence list's `test*.log`, so
the review view shows it without a change there.

**Summary (FR-16).** One line in the block `phase_gate` appends.

## Documentation

- "A Phase That Skips Its Tasks": the stop with failing tests in "The task
  check"; the last sentences of "Resuming a park", which today say the build
  session runs again when nothing was committed by the driver.
- "Sessions, Resumes and Review Stops": a paragraph for each stop, with the
  conditions, the partial case, the merge case, what the ledger records and
  what is not covered.
- "Guidance Inbox", "When a note is read": the FR-17 sentence.
- Skill: step 3 (the line stops before test-fix sessions), step 4, and the
  `test_failure` / `build_session_error` / `git_anomaly` and
  `incomplete_phase` rows of the resume table.

## Test strategy

New scenarios use the section's helpers and the suite's mocks.
`MOCK_CLAUDE_RESULT` carries the line; `MOCK_CLAUDE_ARGV_LOG` counts sessions
(one `ARGV` line each; the driver's version check writes none). A reviewer
profile that copies `{review_request}` to a file shows what was reviewed (the
suite has examples, `CUT_CAPTURE_PROFILE` among them, defined outside the
"#629" section). Each scenario must run when the "#629" section is run alone.

## What was tried

The prototype ran the situations of SC-1 to SC-12 as ad hoc scenarios, and
the stops, sessions and landings came out as the spec asks. It did not have
the summary line (FR-16), the final wording of the messages, or the advice
about a merge (FR-10).

The suite's sections on parked resumes, issues #586, #609, #610, #570 and
#575 and the "#629" section were run against it, cut out of the suite. 35
assertions fail in those cut-out sections, the same 35 with the unchanged
driver, because the cuts leave out setup the sections share. So no existing
assertion was seen to change; the full suite was not run against the
prototype.

## test.command

The command of `specs/review-followups-633-634/automation.json`, unchanged:
the driver suite under a throwaway `HOME` with failing `cmux` and `osascript`
stubs, the generated-file check, the docs gate and site content step, the
pinned-count comparison and the two gate suites. The planner ran every part
except the full driver suite, and the "#629" section alone.

## Phases

One. The driver suite takes more than half an hour and runs after the build
and after every fix.

## Risks

- **A phase that used to be rebuilt after a manual fix now is not.** That is
  the point of the change. The task check's file measure, green tests and
  the review over the whole diff stand between it and a landing.
- **The base branch is still moving** in the same driver file. Line numbers
  are not given here, and the pinned count must be computed, not copied.
- **`advisory` stops earlier** in the case of decision 1 of the spec.
