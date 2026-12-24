# Tasks: review follow-ups for the increment spec artifacts and the driver's stops

One phase. It leaves `test.command` passing. The rules for the sessions are
in the phase's group below, because the group is what a session is given.

## US1: Increment files are put back, what was discarded is kept, and the review's four nits

Spec: FR-1 to FR-15; SC-1 to SC-13.

Rules for the build session and every fix session:

- Do not edit `specs/review-followups-633-634/spec.md` or `plan.md`. On this
  driver an uncommitted edit to either is discarded when your session
  returns and is journaled; an edit you commit yourself stops the run at the
  origin gate. If one of them is wrong, say so in your final message and
  build what the spec says.
- Do not change any file under a `.claude/` directory. Nothing in this work
  needs one. Do not edit `spec.md` or `plan.md` of any other feature.
- `tests/test-auto-build-loop.sh` pins its assertion count in two places:
  `TEST_AUTO_BUILD_LOOP_EXPECTED_PASS` in `tests/test-counts.env` and the
  `test-auto-build-loop.sh` line of `docs/repo-structure.md` (2086 before
  this work). Every time the number of assertions changes, in the build or
  in a later fix, move both to the same number.
  `tests/test-origin-alignment.sh` is not pinned.
- The driver suite takes more than half an hour. While you work, run its
  "#629" section alone (a minute or two) from a copy outside the repository,
  under a throwaway `HOME` and failing `cmux` and `osascript` stubs, as
  `test.command` runs the suite:

  ```bash
  t=$(mktemp -d)
  sed -n '1,/^echo "=== US1: preflight rejections ===/p; /^echo "=== issue #629/,$p' tests/test-auto-build-loop.sh > "$t/part.sh"
  sed "s#^SCRIPT_DIR=.*#SCRIPT_DIR=\"$PWD/tests\"#" "$t/part.sh" > "$t/s629.sh"
  mkdir -p "$t/bin" "$t/home"
  printf '#!/bin/sh\nexit 1\n' > "$t/bin/cmux"
  cp "$t/bin/cmux" "$t/bin/osascript"
  chmod +x "$t/bin/cmux" "$t/bin/osascript"
  HOME="$t/home" PATH="$t/bin:$PATH" LC_ALL=en_US.UTF-8 bash "$t/s629.sh"
  ```

  Its last check then reports an assertion-count drift, which is expected
  for a part of the suite; every other line must pass. Run the whole suite
  once before you finish.
- Add the new driver scenarios inside the "#629" section, with that
  section's helpers. Do not loosen an existing assertion to make it pass;
  where the journal detail or a prompt gained text, the existing assertions
  that look for a path or a phrase should still hold.
- `shared/skills/auto-build-loop/SKILL.md` has generated copies. After
  editing it run `bash scripts/generate.sh` and keep what it writes.
- In `docs/` and `CHANGELOG.md`, describe a Markdown link in words; do not
  write a literal example of link syntax, even inside a code span (the docs
  site reads it as a link).
- `CHANGELOG.md`: amend the two existing `[Unreleased]` entries (the issue
  #629 entry under "Fixed", and "Both spec gates read a feature's increment
  files"); do not add a new entry.
- Never write a closing verb (closes, fixes, resolves, in any form) directly
  before an issue or pull-request number. Write "issue #629", "(#629)",
  "PR #634".
- Never run `tests/test-hooks.sh`, a harness launcher, `cmux`, `osascript`
  or the `ollama` CLI. Test fixtures stay in the test's temporary
  directories and never raise a real signal (use exit codes 128+N).

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 1 | | The files put back: `spec.md`, `plan.md` and every increment `-plan.md` and `-spec.md` HEAD has, by the gates' prefix rule; `s<N>-tasks.md` left alone; the prompt rule names the increment files (FR-1 to FR-4) | `scripts/auto-build-loop.sh` | build | [ ] |
| 2 | | Before each put-back, the file's diff against HEAD is written to the phase directory under a name that is never overwritten, and the journal and stderr lines name it; a diff that cannot be written does not stop the put-back (FR-6 to FR-9) | `scripts/auto-build-loop.sh` | build | [ ] |
| 3 | | The `review_record_committed` journal line and the stderr line of the `origin_gate` resume name the paths the commit holds, and say when the named record was not there; no new refusal (FR-10, FR-11) | `scripts/auto-build-loop.sh` | build | [ ] |
| 4 | | The origin gate's second line for an increment whose `origin:` is inline; exit codes and every other message unchanged (FR-13) | `scripts/check-origin-alignment.sh` | build | [ ] |
| 5 | | A comment at each of the three places that test the increment prefix, naming the other two and where the rule is stated; `validate-spec.sh` gets the comment and no other change (FR-5, FR-14) | `scripts/auto-build-loop.sh`, `scripts/check-origin-alignment.sh`, `scripts/validate-spec.sh` | build | [ ] |
| 6 | | Driver tests for SC-1 to SC-10 in the "#629" section, SC-2 being the check of the driver against the real origin gate; the pinned count in both places | `tests/test-auto-build-loop.sh`, `tests/test-counts.env`, `docs/repo-structure.md` | build | [ ] |
| 7 | | Origin gate tests for SC-12 | `tests/test-origin-alignment.sh` | build | [ ] |
| 8 | | Docs: the guide's "Sessions, Resumes and Review Stops" (files put back, the kept diff and its name, the resume line, the two cases known and left alone: a file moved with `git mv`, and an increment file a session creates) and its sentence on a session that ends in an error; the skill's loop step and its regenerated copies; the two changelog entries amended (FR-12, FR-15) | `docs/auto-build.md`, `shared/skills/auto-build-loop/SKILL.md`, `adapters/claude-code/plugin/skills/auto-build-loop/SKILL.md`, `adapters/cursor/.cursor/rules/auto-build-loop.mdc`, `adapters/github-copilot/.github/instructions/auto-build-loop.instructions.md`, `adapters/pi/resources/skills/auto-build-loop/SKILL.md`, `CHANGELOG.md` | build | [ ] |

**Checkpoint US1**
- [ ] A session's uncommitted edit to a tracked `s<N>-plan.md` or `s<N>-spec.md` never reaches a driver commit and no longer stops the run at the origin gate
- [ ] Every file put back leaves its diff in the phase directory, and the journal names it
- [ ] The resume's journal line names only what its commit holds
- [ ] The origin gate says why it refuses an inline increment origin; its exit codes are unchanged
- [ ] `bash scripts/generate.sh` leaves nothing to commit; `test.command` passes
