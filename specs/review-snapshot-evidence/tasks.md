# Tasks: the review snapshot is copied without a pipe, and a snapshot that fails says which step failed

One phase. It leaves `test.command` passing. The rules for the sessions are
in the phase's group below, because the group is what a session is given.

## US1: The snapshot in steps, its failure message and record, and the suite's failure line

Spec: FR-1 to FR-10; SC-1 to SC-12.

Rules for the build session and every fix session:

- Do not edit `specs/review-snapshot-evidence/spec.md` or `plan.md`. The
  driver discards an uncommitted edit to either, and an edit you commit
  yourself stops the run at the origin gate. If one of them is wrong, say so
  in your final message and build what the spec says.
- **Do not write that this change fixes the stop that was seen**, in a code
  comment, a test name, the changelog or a commit message. The cause is not
  proven. Say what was seen, what is guessed, and what the change does
  (spec.md, the section of that name). Never write a closing verb (closes,
  fixes, resolves, in any form) directly before an issue or pull-request
  number; write "pull request 645" or "(#645)".
- Change only the files in the table. Not `scripts/auto-build-loop.sh`, not
  `scripts/cooldown-supervisor.sh`, not `scripts/harness-probe.sh`, nothing
  under `shared/` and nothing under a `.claude/` directory: other groups are
  working on those scripts now.
- In `tests/test-auto-build-loop.sh` change only the body of `assert_exit`
  (the function near the top). Add no function, no assertion and no
  scenario; another group is editing the rest of that file. Its pinned count
  (`TEST_AUTO_BUILD_LOOP_EXPECTED_PASS`, and its line in
  `docs/repo-structure.md`) must not be touched.
- `tests/test-review-loop.sh` pins its assertion count in two places:
  `TEST_REVIEW_LOOP_EXPECTED_PASS` in `tests/test-counts.env` and the
  `test-review-loop.sh` line of `docs/repo-structure.md` (239 before this
  work). Every time the number of its assertions changes, in the build or in
  a later fix, move both to the same number. Touch no other line of those
  two files.
- The code must run on macOS (bash 3.2, bsdtar, BSD tools) and on Linux
  (bash 5, GNU tar), as root too. No fixture may depend on `chmod` alone. No
  fixture raises a real signal: a stand-in that models a broken pipe ignores
  SIGPIPE and exits with the code 141. Fixtures stay in the test's temporary
  directories.
- Do not run `sudo`, `git push` with a force option or `git reset --hard`,
  and do not run a recursive forced `rm` yourself, in any form: not in a
  script you run by hand, a fixture or a throwaway repository. The suite's
  own cleanup of its temporary directories, written as the suite already
  writes it, is fine.
- Never run `tests/test-hooks.sh`, a harness launcher, `cmux`, `osascript`
  or the `ollama` CLI.
- While you work, run `tests/test-review-loop.sh` whole (about a minute):

  ```bash
  t=$(mktemp -d); HOME="$t" LC_ALL=en_US.UTF-8 bash tests/test-review-loop.sh
  ```

  The driver suite takes 40 to 46 minutes. While you work, run its first
  sections alone (under a minute; they drive the runner through passing,
  failing and breaker rounds) from a copy outside the repository:

  ```bash
  t=$(mktemp -d)
  sed -n '1,/^echo "=== US2: caps ===/p' tests/test-auto-build-loop.sh | sed '$d' > "$t/part.sh"
  sed "s#^SCRIPT_DIR=.*#SCRIPT_DIR=\"$PWD/tests\"#" "$t/part.sh" > "$t/cut.sh"
  mkdir -p "$t/bin" "$t/home"
  printf '#!/bin/sh\nexit 1\n' > "$t/bin/cmux"
  cp "$t/bin/cmux" "$t/bin/osascript"
  chmod +x "$t/bin/cmux" "$t/bin/osascript"
  HOME="$t/home" PATH="$t/bin:$PATH" LC_ALL=en_US.UTF-8 bash "$t/cut.sh"
  ```

  It prints 61 `PASS:` lines and no `FAIL:` line (it has no summary: the cut
  ends before it). Run the whole suite once, in the foreground, before you
  finish; the driver runs it again as part of `test.command`.
- SC-1 must fail on the runner as it is before your change. Write the tests
  first, run them against the unchanged runner, and only then change the
  runner; quote the failing lines of SC-1 in your final message. Do not use
  `git stash` (the stash is shared with other worktrees).
- In `CHANGELOG.md`, describe a Markdown link in words; do not write a
  literal example of link syntax, even inside a code span (the docs site
  reads it as a link). Add one new entry under `[Unreleased]`, "Changed";
  amend no existing entry.

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 1 | | Tests for SC-1 to SC-7 after the existing snapshot tests, written first and SC-1 seen failing on the unchanged runner; the pinned count in both places (SC-8, SC-9) | `tests/test-review-loop.sh`, `tests/test-counts.env`, `docs/repo-structure.md` | build | [ ] |
| 2 | | The snapshot as three steps with no pipe between the archive's writer and reader, for the repository and for the project that is not one; the archive, the list and the captured error output removed before a reviewer runs; the comment above the step says why, without claiming a cause (FR-1 to FR-4) | `scripts/review-round-runner.sh` | build | [ ] |
| 3 | | The failure function: the fatal line with step and status, the last 20 lines of the step's error output or the line for none, on stderr and in `snapshot-error.txt` in the review directory; a stale record removed when a snapshot starts; exit 4 whatever happens to the record (FR-5 to FR-7) | `scripts/review-round-runner.sh` | build | [ ] |
| 4 | | `assert_exit` of the driver suite prints, on a failure, the stop lines or the last 5 lines of `OUTPUT`, in the exact form of FR-8; nothing else in the file changes (FR-8, FR-9; SC-10, SC-11) | `tests/test-auto-build-loop.sh` | build | [ ] |
| 5 | | The changelog entry: what was seen, what is guessed, what the change does (FR-10, SC-12) | `CHANGELOG.md` | build | [ ] |

**Checkpoint US1**
- [ ] Under the pipe stand-in the round passes and the reviewer sees every file; on the unchanged runner the same test fails
- [ ] A snapshot that lost a file stops the round with exit 4 before any reviewer, and names the step, its status and its error output on stderr and in `.cct/review/snapshot-error.txt`
- [ ] When a reviewer starts, the snapshot directory holds `workspace/` and nothing else
- [ ] `git diff 5feb38b -- tests/test-auto-build-loop.sh` shows changes only inside `assert_exit`, and the suite's pinned count is unchanged
- [ ] No text says the stop that was seen is fixed; `test.command` passes
