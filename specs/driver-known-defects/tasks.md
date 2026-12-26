# Tasks: five known defects of the auto-build driver, its supervisor, the harness probe and the review instructions

One phase. It leaves `test.command` passing. The rules for the sessions are
in the phase's group below, because the group is what a session is given.

## US1: Five repairs, their tests, the docs and the changelog

Spec: FR-1 to FR-21; SC-1 to SC-26.

Rules for the build session and every fix session:

- Do not edit `specs/driver-known-defects/spec.md` or `plan.md`. The driver
  discards an uncommitted edit to either, and an edit you commit yourself
  stops the run at the origin gate. If one of them is wrong, say so in your
  final message and build what the spec says.
- Change only the files in the table. Nothing under `scripts/lib/`, no
  schema, nothing under `scripts/session_analytics/` (another group is
  working there now), and nothing under a `.claude/` directory. The files
  under `adapters/` change only through `bash scripts/generate.sh`.
- These are five small repairs. Build what the requirement says in the lines
  plan.md names and nothing beside it: no new option, no new terminal
  reason, no change to the classifier or its patterns, no cleanup of code
  you pass through.
- Tests first. Every criterion marked "fails on master" in spec.md must be
  seen failing against the unchanged script before you change the script.
  Quote the failing lines in your final message. Do not use `git stash` (the
  stash is shared with other worktrees); write the tests, run them, then
  write the fix.
- Do not run `sudo`, `git push` with a force option or `git reset --hard`,
  and do not run a recursive forced `rm` yourself, in any form: not in a
  script you run by hand, a fixture or a throwaway repository. In fixtures
  use `rm -r` on a directory the test made. The suites' own cleanup, written
  as the suites already write it, is fine. The supervisor already reverts a
  packet worktree with `git -C … reset --hard` and `git -C … clean`: leave
  those two commands as they are and read their exit status (FR-11); do not
  run them by hand.
- Never run `tests/test-hooks.sh`, a harness launcher (`claude-code`,
  `codex-code`, `pi-code`, `kiro-code`, `cct start`), `cmux`, `osascript` or
  the `ollama` CLI. Never run a real `claude plugin eval`, or
  `scripts/harness-probe.sh run` without the probe suite's stand-in
  (`CCT_PROBE_CLAUDE_BIN`). No model call.
- The code must run on macOS (bash 3.2, BSD tools, bsdtar) and on Linux
  (bash 5, GNU tools), as root too. No fixture may depend on `chmod` alone.
  No fixture raises a real signal: a stand-in that models a broken pipe
  ignores SIGPIPE and exits with the code 141. No stand-in reads standard
  input. Fixtures stay in the test's temporary directories.
- A NUL-separated listing is read with `read -r -d ''` from a file or a
  process substitution. `$(…)` drops NUL bytes in bash.
- The new texts (the park's text of FR-2, the refusal of FR-11, the stop
  reasons of FR-17, the record of FR-12) state what was checked and nothing
  else. Add no advice and no next step to them: the driver's own stop already
  tells the owner what to do, and a second piece of advice beside it is a
  defect.
- In the supervisor suite, run the routed scenarios with `--profile
  advisory`: the supervisor's default profile is `unattended`, under which
  the same park ends `failed` with exit 5. The routing state file does not
  exist when nothing was written to it; "no disabled profile" and "no pool
  cooldown" must hold for a missing file too.
- The suites check the scripts' text. Before you move or reword a line of
  `scripts/cooldown-supervisor.sh`, search the suites for it. Known checks:
  no git mutation spelled without `-C` (`tests/test-cooldown-supervisor.sh`,
  "no destructive git"); the shapes of the `rr_result` calls, of the usage
  scan and of the temporary-file tracking at the delegate and reconcile
  sites (`tests/test-routing-config.sh`, "G/streams", "G/codex",
  "G/staging"); exactly one `trap … EXIT`. `scripts/auto-build-loop.sh` may
  hold no `--force` text.
- Three suites pin their assertion count in two places: `tests/test-counts.env`
  (`TEST_ROUTING_DELEGATION_EXPECTED_PASS`, 186 before this work;
  `TEST_AUTO_BUILD_LOOP_EXPECTED_PASS`, 2575; `TEST_HARNESS_PROBE_EXPECTED_PASS`,
  317) and the suite's line in `docs/repo-structure.md`. Every time the number
  of assertions of one of them changes, in the build or in a later fix, move
  both to the same number. Touch no other line of those two files.
  `tests/test-cooldown-supervisor.sh` has no pinned count.
- In `docs/` and `CHANGELOG.md`, describe a Markdown link in words; do not
  write a literal example of link syntax, even inside a code span (the docs
  site reads it as a link). Never write a closing verb (closes, fixes,
  resolves, in any form) directly before an issue or pull-request number;
  write "pull request 647" or "(#647)".
- `CHANGELOG.md`: the new entry is the **first** item under `[Unreleased]`,
  "### Fixed". Add nothing at the end of that list: another pull request adds
  its entry there. The only other edit is the one sentence FR-21 names.
- While you work, run the suites you touch. Use a throwaway home and stay out
  of the long one:

  ```bash
  t=$(mktemp -d); mkdir -p "$t/home"
  HOME="$t/home" LC_ALL=en_US.UTF-8 bash tests/test-cooldown-supervisor.sh    # about 20 s
  HOME="$t/home" LC_ALL=en_US.UTF-8 bash tests/test-routing-delegation.sh     # about 2.5 min
  HOME="$t/home" LC_ALL=en_US.UTF-8 bash tests/test-harness-probe.sh          # foreground only, never with &
  ```

  After a change to `scripts/cooldown-supervisor.sh` also run
  `tests/test-routing-config.sh` (about 1.5 min), which holds the text
  checks; `test-routing-failover.sh` and `test-routing-recovery.sh` (about 3
  and 4 min) run in `test.command`.

  The driver suite takes 40 to 46 minutes. Do not run it whole while you
  work. Write the new driver scenarios as one section that uses only helpers
  defined before the suite's first scenario (`setup_project`, `single_phase`,
  `run_driver`, `fake_review_decide`, `FAIL_ALWAYS_PROFILE`, the `assert_*`
  functions), put it just before the suite's final results banner, open it
  with a line that starts `echo "=== driver-known-defects:` and close it with
  the comment line `# end of driver-known-defects`. Then the preamble and the
  section run alone, in about ten seconds a scenario, from a copy outside the
  repository:

  ```bash
  t=$(mktemp -d)
  { sed -n '1,/^echo "=== US1: preflight rejections ===/p' tests/test-auto-build-loop.sh | sed '$d'
    sed -n '/^echo "=== driver-known-defects:/,/^# end of driver-known-defects/p' tests/test-auto-build-loop.sh
  } > "$t/part.sh"
  sed "s#^SCRIPT_DIR=.*#SCRIPT_DIR=\"$PWD/tests\"#" "$t/part.sh" > "$t/cut.sh"
  mkdir -p "$t/bin" "$t/home"
  printf '#!/bin/sh\nexit 1\n' > "$t/bin/cmux"
  cp "$t/bin/cmux" "$t/bin/osascript"
  chmod +x "$t/bin/cmux" "$t/bin/osascript"
  (cd "$t" && HOME="$t/home" PATH="$t/bin:$PATH" LC_ALL=en_US.UTF-8 bash "$t/cut.sh")
  ```

  It prints `PASS:` and `FAIL:` lines and no summary (the cut ends before
  it). `test.command` runs the whole suite; run it whole yourself at most
  once, before you finish.

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 1 | | Part A tests, written first and seen failing where spec.md says so: the routed scenarios for SC-1 to SC-10 in the "#629" section, with the suite's stand-in driver and `kit_routed` | `tests/test-cooldown-supervisor.sh` | build | [ ] |
| 2 | | Part A: after the run's launch in routed mode, what the classifier reads by FR-1's table; an empty text for a stop that needs a person, with FR-2's text in the park; the stop record selected by one function for plain and routed mode, with the highest escalation number read before the launch; `legacy_usage_fallback` from the text read; the `routing_driver_stop` journal event (FR-1 to FR-6) | `scripts/cooldown-supervisor.sh` | build | [ ] |
| 3 | | Part B tests, written first: the packet scenarios for SC-11 to SC-16 beside the scope tests of T4.2; the pinned count in both places | `tests/test-routing-delegation.sh`, `tests/test-counts.env`, `docs/repo-structure.md` | build | [ ] |
| 4 | | Part B: `rt_packet_evaluate` reads one listing with the paths as they are and no rename entries, checks every path's scope before the counts, and makes a failed staging or listing a scope violation; the delegate round's refusal says `diff reverted` only when the revert succeeded (FR-7 to FR-11) | `scripts/cooldown-supervisor.sh` | build | [ ] |
| 5 | | Part C tests, written first: one section of scenarios for SC-17 and SC-18, runnable alone by the cut above; the pinned count in both places | `tests/test-auto-build-loop.sh`, `tests/test-counts.env`, `docs/repo-structure.md` | build | [ ] |
| 6 | | Part C: in the artifact-recovery arm of `resume_parked`, the record of a review a person accepted is composed from the review's archived state; a passed review's record is copied from the directory the runner wrote to; the two journal details say what happened (FR-12 to FR-15) | `scripts/auto-build-loop.sh` | build | [ ] |
| 7 | | Part D tests, written first: SC-20 to SC-23 with stand-in `tar` and `git` first on `PATH`; the pinned count in both places | `tests/test-harness-probe.sh`, `tests/test-counts.env`, `docs/repo-structure.md` | build | [ ] |
| 8 | | Part D: `build_side` exports through an archive file in two steps; a failed step ends the run through `finish` with FR-17's stop reason and the step's last 20 error lines on stderr (FR-16 to FR-18) | `scripts/harness-probe.sh` | build | [ ] |
| 9 | | Part E: the working-directory line of "Read-Only Enforcement" and the guide's sandbox line; then `bash scripts/generate.sh` and its output committed (FR-19, SC-24) | `shared/skills/review-loop/SKILL.md`, `shared/docs/code-reviewer-assistant-guide.md`, `adapters/claude-code/plugin/skills/review-loop/SKILL.md`, `adapters/cursor/.cursor/rules/review-loop.mdc`, `adapters/github-copilot/.github/instructions/review-loop.instructions.md`, `adapters/pi/resources/skills/review-loop/SKILL.md` | build | [ ] |
| 10 | | The docs sentences of FR-20 and the changelog of FR-21: one new first entry under `[Unreleased]` "Fixed" for the five parts, and the one sentence of the existing supervisor entry | `docs/auto-build.md`, `docs/llm-routing.md`, `docs/harness-refinement.md`, `CHANGELOG.md` | build | [ ] |

**Checkpoint US1**
- [ ] Under `--routing`, a driver stop for a person that quotes "rate limit", "unauthorized" or "usage limit reached" parks after one launch and writes no pool or profile state; a session that ended on the usage limit and a reviewer's 429 are classified as on master
- [ ] A packet with an allowed non-ASCII, quoted or backslashed name is verified; a move from outside the allowlist or from a protected path is refused naming the old path; a worktree whose changes cannot be listed is refused and the message does not claim a revert that failed
- [ ] The record of a recovery review a person accepted says `status: bypassed` with the approving escalation and the findings, and is not a copy of any `build-review.md`; the phase's own record is unchanged
- [ ] A failed export stops the probe before anything is generated or evaluated and names the side, the step and the exit status; a complete run is unchanged
- [ ] No "`cp -R`" snapshot wording is left under `shared/` or `adapters/`; `scripts/generate.sh` leaves `adapters/` unchanged
- [ ] The three pinned counts agree in both files; the changelog entry is the first under "Fixed"; `test.command` passes
