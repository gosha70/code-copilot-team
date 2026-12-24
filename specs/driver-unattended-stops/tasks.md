# Tasks: stops of the auto-build driver found in an unattended batch (issue #629)

One phase. It leaves `test.command` passing. A build or fix session must not
edit `spec.md` or `plan.md` of this feature: the rules are in the phase's
group below, because the group is what a session is given.

## US1: Sessions, resumes and review stops

Spec: FR-1 to FR-20; SC-1 to SC-14.

Rules for the build session and every fix session:

- Do not edit `specs/driver-unattended-stops/spec.md` or `plan.md`. An edit
  to either stops the run at the origin gate. If one of them is wrong, say so
  in your final message and build what the spec says.
- `tests/test-auto-build-loop.sh` pins its assertion count in two places:
  `TEST_AUTO_BUILD_LOOP_EXPECTED_PASS` in `tests/test-counts.env` and the
  `test-auto-build-loop.sh` line of `docs/repo-structure.md`. Every time the
  number of assertions changes, in the build or in a later fix, move both.
- The suite takes about half an hour. While you work, run the scenarios you
  add or change on their own (the helpers at the top of the suite can be
  sourced into a scratch script outside the repository); run the whole suite
  once before you finish.
- `shared/skills/auto-build-loop/SKILL.md` has generated copies. After
  editing it run `bash scripts/generate.sh` and keep what it writes.
- In `docs/` and `CHANGELOG.md`, describe a Markdown link in words; do not
  write a literal example of link syntax, even inside a code span (the docs
  site reads it as a link).
- Never write a closing verb (closes, fixes, resolves, in any form) directly
  before an issue number. Refer to "issue #629" or "(#629)".
- Never run `tests/test-hooks.sh`, a harness launcher, `cmux`, `osascript`
  or the `ollama` CLI. Test fixtures stay in temporary directories and never
  raise a real signal (use exit codes 128+N).

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 1 | | Spec files a session edited: put back when a session returns and at the stops where `tasks.md` is discarded, journaled; the sentences in the build, test-fix and review-fix prompts, with the test-fix prompt composed in one function (FR-1 to FR-6, FR-15) | `scripts/auto-build-loop.sh` | build | [ ] |
| 2 | | The `origin_gate` resume commits the stopped phase's review record, two named files, on the run's branch only (FR-7 to FR-10) | `scripts/auto-build-loop.sh` | build | [ ] |
| 3 | | One test-fix session when `test.command` fails after a review fix, with its own ledger file names and the `review_fix_tests` event (FR-11 to FR-14) | `scripts/auto-build-loop.sh` | build | [ ] |
| 4 | | `review_rounds` in the history and a clause in the detail of the two `review_breaker` stops of the review loop; `null` and a plain statement when the counts cannot be computed (FR-16 to FR-18) | `scripts/auto-build-loop.sh` | build | [ ] |
| 5 | | Tests for SC-1 to SC-13; the "origin gate mid-run" scenario has its session commit the `plan.md` edit; the pinned count in both places | `tests/test-auto-build-loop.sh`, `tests/test-counts.env`, `docs/repo-structure.md` | build | [ ] |
| 6 | | Docs: a section in the guide for FR-1 to FR-18 and the paragraph of FR-19 on what `test.command` has to cover; the matching sentences in the skill's loop steps and its regenerated copies; the changelog entry under `[Unreleased]` (FR-19, FR-20, SC-14) | `docs/auto-build.md`, `shared/skills/auto-build-loop/SKILL.md`, `adapters/claude-code/plugin/skills/auto-build-loop/SKILL.md`, `adapters/cursor/.cursor/rules/auto-build-loop.mdc`, `adapters/github-copilot/.github/instructions/auto-build-loop.instructions.md`, `adapters/pi/resources/skills/auto-build-loop/SKILL.md`, `CHANGELOG.md` | build | [ ] |

**Checkpoint US1**
- [ ] A session's uncommitted edit to `spec.md` or `plan.md` never reaches a driver commit, and the origin gate still stops an edit the session committed itself
- [ ] `--resume` after an `origin_gate` stop with a fresh record goes on without a commit made by hand
- [ ] A test failure after a review fix gets exactly one test-fix session
- [ ] A `review_breaker` stop from the review loop reports new and repeated blocking findings for each round, and no stop's reason changed
- [ ] `bash scripts/generate.sh` leaves nothing to commit; `test.command` passes
