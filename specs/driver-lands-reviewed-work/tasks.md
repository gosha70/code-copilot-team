# Tasks: what an auto-build run lands was reviewed

One phase. It leaves `test.command` passing. The rules for the sessions are
in the phase's group, because the group is what a session is given.

## US1: A review starts where the last one ended, and a completed phase is skipped only while the branch has it

Spec: FR-1 to FR-19; SC-1 to SC-20.

Rules for the build session and every fix session:

- Do not edit `specs/driver-lands-reviewed-work/spec.md` or `plan.md`: the
  driver discards the edit, and one you commit yourself stops the run at the
  origin gate. If one is wrong, say so in your final message.
- Change no file under a `.claude/` directory. Nothing here needs one.
- Change no script but `scripts/auto-build-loop.sh`, and one condition in
  `scripts/lib/run-report.sh` (task 9). Other groups are working
  in `scripts/cooldown-supervisor.sh` and in the harness probe.
- The build started from a prototype's patch in this directory, taken out
  after the build. Every hunk was to be read against `spec.md`, which decides
  where the two differ.
- A message that tells the owner what to do is code. The two messages of
  FR-7 are given word for word in the spec; keep them so. For each, the test
  takes the command from the driver's output, runs it as printed, and goes on
  to a landed run, under each profile the spec names.
- The text of the lost phase start's message (`lost_start_problem`), of the
  rejected push (`push_way_on`) and of the merge in the range must not
  change. The suite asserts them.
- The driver may hold no `--force` text at all, in code, comments or
  messages: two checks of the suite count it. Write "force-push".
- Never run `git reset --hard`, `rm -rf`, `sudo` or a push with a force
  flag, in any form: not in a test, a fixture or a throwaway repository. A
  fixture puts a branch back with `git checkout --detach`, `git branch -f`
  and `git checkout`. The suite's own cleanup lines stay as they are.
- `tests/test-auto-build-loop.sh` pins its assertion count in two places:
  `TEST_AUTO_BUILD_LOOP_EXPECTED_PASS` in `tests/test-counts.env` and the
  `test-auto-build-loop.sh` line of `docs/repo-structure.md`. The base branch
  moves this number too, so compute it: the value now in
  `tests/test-counts.env`, plus the assertions you add, minus those you
  replace, confirmed by the count the full suite prints. Whenever the number
  of assertions changes, in the build or a later fix, move both.
- The driver suite takes about 45 minutes. While you work, run its "#629"
  section alone from a copy outside the repository:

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
  once before you finish, in the foreground.
- Add the new scenarios inside the "#629" section, and make each one run
  when that section is run alone. Do not loosen an existing assertion. The
  only existing assertions that change are those of the scenario "an earlier
  attempt's files are not counted for work committed by hand (SC-12)", which
  SC-3 of this spec replaces. The scenario "the work amended into the
  driver's commit the phase started at (SC-14)" keeps its assertions word for
  word and gets a new fixture, as SC-7 says. If any other existing scenario
  starts the driver a second time without `--resume` over a ledger it left,
  that start is now refused (FR-17): move the ledger away in the fixture, as
  the "#609" and "#610" scenarios do, and say so in your final message.
- The code must run on macOS bash 3.2 with BSD tools and on Linux bash 5
  with GNU tools, as root too. No fixture may depend on `chmod` alone. Read
  names with `-z` where they are compared.
- After editing `shared/skills/auto-build-loop/SKILL.md` run
  `bash scripts/generate.sh` and keep what it writes.
- In `docs/` and `CHANGELOG.md`, describe a Markdown link in words; do not
  write a literal example of link syntax, even inside a code span. Keep your
  edits to the lines of this feature: other groups edit `CHANGELOG.md`,
  `docs/auto-build.md`, `docs/repo-structure.md` and `tests/test-counts.env`
  at the same time.
- Never write a closing verb (closes, fixes, resolves, in any form) directly
  before an issue or pull-request number. Write "issue #629" or "(#629)".
- Never run `tests/test-hooks.sh`, a harness launcher, `cmux`, `osascript`,
  the `ollama` CLI, a real `claude plugin eval` or `scripts/harness-probe.sh
  run`. Fixtures stay in temporary directories and never raise a real signal
  (use exit codes 128+N).

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 1 | | A phase's review start: fixed once, moved before an earlier attempt that no review record follows, or to the run's last review when the tree changed since; the reviewer's paragraph, the ledger fields, the journal and summary lines (FR-1 to FR-4, FR-11, FR-12) | `scripts/auto-build-loop.sh` | build | [ ] |
| 2 | | `reviewed_head`: written at a phase's done write, after each recovery review, after the landing review; read with the fallback for a ledger from before (FR-5) | `scripts/auto-build-loop.sh` | build | [ ] |
| 3 | | `--resume` checks every completed phase against the run's branch and refuses with the messages of the spec (FR-6 to FR-8) | `scripts/auto-build-loop.sh` | build | [ ] |
| 4 | | What changed after the last phase's review is reviewed before the landing gates, with its summary entry, kept copy and events (FR-9, FR-10, FR-13) | `scripts/auto-build-loop.sh` | build | [ ] |
| 5 | | The earlier-attempt clause of `hand_commit_problem` goes (FR-14, FR-15) | `scripts/auto-build-loop.sh` | build | [ ] |
| 6 | | A start without `--resume` over a ledger that exists is refused before anything runs (FR-17) | `scripts/auto-build-loop.sh` | build | [ ] |
| 7 | | Scenarios for SC-1 to SC-15 and SC-17, SC-3 in place of the earlier feature's SC-12 scenario; the pinned count in both places | `tests/test-auto-build-loop.sh`, `tests/test-counts.env`, `docs/repo-structure.md` | build | [ ] |
| 8 | | The guide, the skill with its regenerated copies, a new changelog entry and the one clause of the unreleased entry (FR-16) | `docs/auto-build.md`, `shared/skills/auto-build-loop/SKILL.md`, `adapters/claude-code/plugin/skills/auto-build-loop/SKILL.md`, `adapters/cursor/.cursor/rules/auto-build-loop.mdc`, `adapters/github-copilot/.github/instructions/auto-build-loop.instructions.md`, `adapters/pi/resources/skills/auto-build-loop/SKILL.md`, `CHANGELOG.md` | build | [ ] |
| 9 | | From the external review: the caps before the landing gates, and what the pull request body and the run report say when a person accepted a review that is not the phase's own; their scenarios and FR-4's (FR-18, FR-19; SC-18 to SC-20) | `scripts/auto-build-loop.sh`, `scripts/lib/run-report.sh`, `tests/test-auto-build-loop.sh`, `docs/auto-build.md`, `CHANGELOG.md` | build | [ ] |

**Checkpoint US1**
- [ ] A rerun over an earlier attempt that no review record follows lands with that attempt's changes in the review request
- [ ] A rerun over a reviewed attempt runs as before
- [ ] `--resume` on a branch that lost a completed phase's commits is refused, and its steps, run as printed, end in a landed run
- [ ] A commit made after the run's last review is in a review request before the run lands
- [ ] `bash scripts/generate.sh` leaves nothing to commit; `test.command` passes
