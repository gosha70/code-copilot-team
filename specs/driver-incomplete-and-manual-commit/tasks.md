# Tasks: two more stops of the auto-build driver

One phase. It leaves `test.command` passing. The rules for the sessions are in
the phase's group, because the group is what a session is given.

## US1: An incomplete phase stops at once, and work committed by hand carries it on

Spec: FR-1 to FR-17; SC-1 to SC-13.

Rules for the build session and every fix session:

- Do not edit `specs/driver-incomplete-and-manual-commit/spec.md` or
  `plan.md`: the driver discards the edit, and one you commit yourself stops
  the run at the origin gate. If one is wrong, say so in your final message.
- Change no file under a `.claude/` directory. Nothing here needs one.
- `tests/test-auto-build-loop.sh` pins its assertion count in two places:
  `TEST_AUTO_BUILD_LOOP_EXPECTED_PASS` in `tests/test-counts.env` and the
  `test-auto-build-loop.sh` line of `docs/repo-structure.md`. The base branch
  moves this number too, so compute it: the value now in
  `tests/test-counts.env` plus the assertions you add, confirmed by the count
  the full suite prints. Whenever the number of assertions changes, in the
  build or a later fix, move both.
- The driver suite takes more than half an hour. While you work, run its
  "#629" section alone from a copy outside the repository:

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

  Its last check then reports an assertion-count drift, which is expected for
  a part of the suite; every other line must pass. Run the whole suite once
  before you finish.
- Add the new scenarios inside the "#629" section. Do not loosen an existing
  assertion.
- After editing `shared/skills/auto-build-loop/SKILL.md` run
  `bash scripts/generate.sh` and keep what it writes.
- In `docs/` and `CHANGELOG.md`, describe a Markdown link in words; do not
  write a literal example of link syntax, even inside a code span.
- Never write a closing verb (closes, fixes, resolves, in any form) directly
  before an issue or pull-request number. Write "issue #629" or "(#629)".
- Never run `tests/test-hooks.sh`, a harness launcher, `cmux`, `osascript` or
  the `ollama` CLI. Fixtures stay in temporary directories and never raise a
  real signal (use exit codes 128+N).

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 1 | | The incomplete line with failing tests stops the phase before any test-fix session, with the detail and history the spec gives (FR-1 to FR-4) | `scripts/auto-build-loop.sh` | build | [ ] |
| 2 | | `--resume` takes work committed by hand as the phase, or says why not and runs the build session (FR-5 to FR-9, FR-11, FR-12) | `scripts/auto-build-loop.sh` | build | [ ] |
| 3 | | An empty phase commit with commits by hand takes them; a git failure and a phase with none stop as today (FR-10) | `scripts/auto-build-loop.sh` | build | [ ] |
| 4 | | The journal, ledger and summary records (FR-13 to FR-16) | `scripts/auto-build-loop.sh` | build | [ ] |
| 5 | | Scenarios for SC-1 to SC-12; the pinned count in both places | `tests/test-auto-build-loop.sh`, `tests/test-counts.env`, `docs/repo-structure.md` | build | [ ] |
| 6 | | The guide, the skill with its regenerated copies, and a new changelog entry (FR-17) | `docs/auto-build.md`, `shared/skills/auto-build-loop/SKILL.md`, `adapters/claude-code/plugin/skills/auto-build-loop/SKILL.md`, `adapters/cursor/.cursor/rules/auto-build-loop.mdc`, `adapters/github-copilot/.github/instructions/auto-build-loop.instructions.md`, `adapters/pi/resources/skills/auto-build-loop/SKILL.md`, `CHANGELOG.md` | build | [ ] |

**Checkpoint US1**
- [ ] A build session's `AUTO-BUILD-INCOMPLETE:` line and failing tests stop the run with one session spent
- [ ] After the whole phase is committed by hand, `--resume` reviews and lands it with no build session
- [ ] Every commit since the phase start is in the diff the reviewer gets
- [ ] The ledger and the summary name the commits made by hand
- [ ] `bash scripts/generate.sh` leaves nothing to commit; `test.command` passes
