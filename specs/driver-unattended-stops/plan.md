---
spec_mode: full
feature_id: driver-unattended-stops
risk_category: integration
justification: |
  The change is to the auto-build driver's handling of sessions, resumes and
  review stops, which is the contract every unattended run depends on, and it
  touches more than two files.
status: approved
date: 2026-12-24
issue: https://github.com/gosha70/code-copilot-team/issues/629
origin:
  issue: https://github.com/gosha70/code-copilot-team/issues/629
  user_messages:
    - "2026-12-24: auto-build every open issue that has no assignee, three at a time; each issue gets a planner, a builder and a code reviewer; after the reviewer approves, commit and open the pull request, then DeepSeek reviews it and its findings are addressed; the owner reviews the pull requests by hand in the morning"
  origin_claim: |
    Five things stopped an unattended auto-build run, or let a defect
    through, and each needed a person's hands; each can be fixed on its own.
    (1) A build or fix session can edit `plan.md`, and the run then stops at
    the origin gate; expected: a session's edit to `spec.md` or `plan.md`
    does not reach a driver commit, as the driver already restores a
    session's uncommitted `tasks.md` edits. (2) After an `origin_gate` park
    the phase's review record is left untracked and `--resume` refuses;
    expected: a resume from an `origin_gate` park commits the pending review
    artifact itself, or the park commits it before stopping. (3) A fix
    session moves the pinned count in one place and not the other and the
    run parks `test_failure`; expected: the fix prompt names the rule, and a
    `test_failure` after a review fix gives the session one fix attempt
    before it parks. (4) The gating reviewer can raise new blocking findings
    every round until the fix-session limit trips; options to weigh: give
    the reviewer the earlier rounds' findings with an instruction to raise
    only what an earlier fix introduced or left open, or record in the park
    whether each round's blocking findings were new or repeated. (5) A
    feature's `test.command` rarely includes the docs site build, which
    reads link syntax inside code spans; expected: the content step skips
    code spans and `check-doc-accuracy.sh` includes the content step. Also,
    smaller: a session cannot edit agent files under `claude_code/.claude/`
    with its edit tool, and `cooldown-supervisor.sh` always launches the
    driver with `--resume`.
---

# Plan: stops of the auto-build driver found in an unattended batch (issue #629)

Approved under the owner's standing instruction of 2026-12-24 for this batch
(plan and implement without a human in the loop; the owner reviews the PR).

## Where this differs from the issue

| The issue says | This plan | Why |
|---|---|---|
| Item 2: the resume commits the pending review artifact, or the park commits it | The resume commits it | It also repairs a run that is already parked, and an attended stop stays a step that commits nothing |
| Item 3: the fix prompt names the rule (a changed assertion count moves both pins) | The prompt says it without naming this repository's two files | The driver builds other projects too; the planner brief of this repository names the two files |
| Item 4: two options to weigh | The second (report new or repeated for each round); the first is left to the owner | The first changes what the gating reviewer is asked to judge |
| Item 5: change the site content step and `check-doc-accuracy.sh` | A paragraph in the guide only | Both are outside the driver; they belong in their own pull request |
| The two smaller items | Not built | Each needs an owner decision (spec.md, "What stays open") |

The pull request therefore closes no issue (`pr.closes` is `"none"`).

## What was confirmed on this branch first

Run against `scripts/auto-build-loop.sh` at master `b7ee26e` with the driver
suite's mock sessions and reviewers:

- Item 1: a build session that appends to `plan.md` gets the edit into the
  phase commit; the phase gate parks `origin_gate` (exit 4 of the origin
  check).
- Item 2: at that stop `specs/<id>/collaboration/` is untracked; after a
  fresh alignment record is committed, `--resume` refuses on the unclean
  tree, and so does every later `--resume`.
- Item 3: a review-fix session that breaks the tests parks `test_failure`
  at once, with no repair attempt.
- Item 4: the fix-session stop's detail and history say nothing about the
  findings. `.cct/review/state.json` at that stop holds, for each finding,
  its repeat key and the rounds it was seen in, and
  `.cct/review/findings-round-<n>.json` holds each round's findings with
  their severity.
- Item 5: `site/build-content.mjs` rewrites link syntax wherever it appears,
  and `scripts/check-doc-accuracy.sh` does not run it. Not changed here.

## Design

All code changes are in `scripts/auto-build-loop.sh`.

### Spec files a session edited (FR-1 to FR-6)

The driver has one function that discards a session's uncommitted
`tasks.md` edit at a stop. The same reasoning covers `spec.md` and
`plan.md`: the driver starts every phase, and every recovery that sets the
current phase, from a clean tree, so an uncommitted change in them is never
the owner's.

- At the stops where `tasks.md` is discarded today, the two spec files are
  put back as well (FR-2).
- When a session returns to the driver, the two spec files are put back and
  `tasks.md` is left alone (FR-1, FR-6). This is done once, where all three
  backends return, before the session's commits are recorded and before any
  check that can stop the run on the session's result.
- Only a file HEAD has is put back; an untracked file is left (FR-4). Each
  file put back is journaled and reported (FR-3).
- The three prompts gain the sentences of FR-5. The test-fix prompt is
  composed inline today; it moves into one function so that the test-fix
  session after a build and the one after a review fix (below) are given the
  same prompt.

### The review record on an `origin_gate` resume (FR-7 to FR-10)

In the `origin_gate` arm of the resume, after the origin check passes and
before the stop is marked resolved: if the stopped phase has an archived
review in the ledger and the checkout is on the run's branch, commit the
ledger-named review record and `collaboration/build-review.md` with the
driver's own scoped commit (paths given, so nothing else is staged or
committed). "Nothing to commit" is not an error. A git failure refuses the
resume. The phase gate, which runs again on the resumed path, then appends
its summary line and makes its own commit as today.

### One test-fix attempt after a review fix (FR-11 to FR-15)

Where the review loop runs `test.command` after a review-fix session, a
failure is followed by one test-fix session (the shared prompt above, the
failing log's tail) and a second run of the tests. A second failure stops
the run with today's reason and wording, plus the number of test-fix
sessions in the history. The prompt, result and log files of this attempt
get names of their own in the phase's ledger directory, so they overwrite
neither the build's test-fix files nor another round's.

### What a review stop reports (FR-16 to FR-18)

One function reads the live review state: for each
`findings-round-<n>.json`, its `blocking` findings; for each, the file,
category and location its repeat key is made of, read from that file because
`state.json` keeps only the last key of a finding's wording; a finding is new
when no earlier round's findings share its repeat key. It prints the `review_rounds` JSON, or `null`
when anything it needs is missing or unreadable. The two `review_breaker`
stops raised inside the review loop (fix sessions exhausted, and a breaker
the runner tripped) add its output to their history and a short clause to
their detail. The stop for a missing or invalid findings file is left as it
is.

### State and ledger

- New journal events: `session_spec_edit_discarded`,
  `review_record_committed`, `review_fix_tests`.
- New history keys: `review_rounds` on the two `review_breaker` stops;
  the test-fix session count on the `test_failure` stop after a review fix.
- No existing event, field or stop reason changes meaning. Session
  Analytics reads `phase_tests` and the phase's test fields for the review
  view; they are not written by the new test runs.

## Requirement map

| Requirement | Where |
|---|---|
| FR-1 to FR-4, FR-6 | `scripts/auto-build-loop.sh`: the discard function and its call when a session returns |
| FR-5, FR-15 | `scripts/auto-build-loop.sh`: the three prompt composers |
| FR-7 to FR-10 | `scripts/auto-build-loop.sh`: the `origin_gate` resume arm |
| FR-11 to FR-14 | `scripts/auto-build-loop.sh`: the review loop's test step |
| FR-16 to FR-18 | `scripts/auto-build-loop.sh`: the two `review_breaker` stops of the review loop |
| FR-19, FR-20 | `docs/auto-build.md`, `shared/skills/auto-build-loop/SKILL.md` and its generated copies, `CHANGELOG.md` |
| SC-1 to SC-13 | `tests/test-auto-build-loop.sh`, with `tests/test-counts.env` and `docs/repo-structure.md` |

## Test strategy

- Every success criterion is one or more assertions in
  `tests/test-auto-build-loop.sh`, using the suite's project factory, mock
  sessions and mock reviewer profiles. Fixtures live in temporary
  directories; none raises a real signal.
- One existing scenario depends on behaviour this change removes: "origin
  gate mid-run" has a build session edit `plan.md` and expects the phase
  gate to stop the run. After FR-1 that edit is discarded. The scenario
  keeps its meaning (the phase gate stops a drift that happens during the
  build) by having the session commit its edit, which FR-4 leaves to the
  gate.
- The suite's pinned count moves with the added assertions, in both places.
- `test.command` runs the generation suite, checks `adapters/` is not stale,
  runs the docs gate and the site content step, checks the pinned count in
  the repository layout, and then runs the driver suite under a throwaway
  `HOME` with failing `cmux` and `osascript` stubs.

## Risks

- **A prompt changes for every run.** Any test that compares a prompt with a
  stored text or size has to be read before it is updated; a test must not
  be loosened to pass.
- **The driver suite takes about half an hour**, and it runs after the build
  and after every review fix. One phase keeps that to the minimum.
- **FR-1 changes what lands for a plan with `origin: type: internal`**
  (decision 2 in the spec).
- **FR-7 commits during a resume.** It is limited to two named files, to
  the run's branch, and to a phase whose review had finished.
- **The counts of FR-16 depend on the runner's review state.** They are read
  only, and their absence never changes a stop (FR-18).
