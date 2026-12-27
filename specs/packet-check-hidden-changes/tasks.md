# Tasks: the changed-files check of a delegated packet no longer asks git state the checked session can write

One phase. It leaves `test.command` passing. The rules for the sessions are
in the phase's group below, because the group is what a session is given.

## US1: The packet check reads its own git directory; the landing review checks its move

Spec: FR-1 to FR-15; SC-1 to SC-24.

Rules for the build session and every fix session:

- Do not edit `specs/packet-check-hidden-changes/spec.md` or `plan.md`. The
  driver discards an uncommitted edit to either, and an edit you commit
  yourself stops the run at the origin gate. If one of them is wrong, say so
  in your final message and build what the spec says.
- Change only the files in the table. Nothing under `scripts/lib/`,
  `shared/`, `adapters/` or a `.claude/` directory; no schema.
- Build what the requirements say and nothing beside them: no new option, no
  new terminal reason, no change to the allowlist match, the safety floor,
  the line budget or the thrash rules, no cleanup of code you pass through.
  The defect noted in spec.md under "What this does not cover" (a worktree
  kept after its recorded diff failed to apply) stays as it is.
- Tests first. Every criterion marked "fails on master" in spec.md must be
  seen failing against the unchanged script before you change the script.
  Quote the failing lines in your final message. Do not use `git stash` (the
  stash is shared with other worktrees); write the tests, run them, then
  write the fix.
- Do not run `sudo`, `git push` with a force option or `git reset --hard`,
  and do not run a recursive forced `rm` yourself, in any form: not in a
  script you run by hand, a fixture or a throwaway repository. In fixtures
  use `rm -r` on a directory the test made. The suites' own cleanup, written
  as the suites already write it, is fine. The supervisor's revert of a
  packet worktree and its discarding of its own git directory are product
  code: write them, and let the suite run them in the suite's throwaway
  repositories; do not run them by hand.
- Never run `tests/test-hooks.sh`, a harness launcher (`claude-code`,
  `codex-code`, `pi-code`, `kiro-code`, `cct start`), `cmux`, `osascript` or
  the `ollama` CLI. No model call.
- Git configuration in a test is always a throwaway repository's own, or a
  file in the test's temporary directory named by `GIT_CONFIG_GLOBAL`. Never
  `git config --global` without that variable set, and never a `git config`
  whose working directory is this repository.
- A planted program in a fixture appends one line to a marker file under the
  test's temporary directory and does nothing else. No fixture raises a real
  signal.
- The code must run on macOS (bash 3.2, BSD tools, a disk that ignores case)
  and on Linux (bash 5, GNU tools, a disk that does not), as root too. No
  fixture may depend on `chmod` alone. bash 3.2 has no `${x,,}`: fold case
  with `LC_ALL=C tr`. An empty array under `set -u` needs the
  `${a[@]+"${a[@]}"}` form the script already uses.
- A NUL-separated listing is read with `read -r -d ''` from a file or a
  process substitution. `$(…)` drops NUL bytes in bash.
- The supervisor runs under `set -euo pipefail`. A command whose failure is
  an answer (`check-ignore`, a listing that cannot be made) must be in an
  `if`, or followed by `||`. A variable the revert reads before any
  evaluation has run (`EVAL_VIOLATION` in the `rejected` path) may be unset.
- The new messages (FR-3, FR-4, FR-5, FR-9, FR-12 and the journal event of
  FR-7) state what was checked and nothing else. Add no advice and no next
  step: the stop that carries them already tells the owner what to do. The
  tests look for these words, so use them: `holds a .git entry`; `is a
  submodule directory that is not empty`; `is a git rule file`; `does not
  read back as that commit`; `could not be set aside`; the event name
  `packet_ignored_files`.
- The suites check the scripts' text. Before you move or reword a line of
  `scripts/cooldown-supervisor.sh`, search the suites for it. Known checks:
  the source may not hold the bare word `git`, white space, and then one of
  `commit push merge branch worktree checkout reset rebase tag clean`, in
  code or in a comment (`tests/test-cooldown-supervisor.sh`, "no destructive
  git"): spell a packet worktree's git commands only through the one
  wrapper, which takes the subcommand from its arguments, and word comments
  around it; the shapes counted by `tests/test-routing-config.sh`
  ("G/streams", "G/codex", "G/staging"); exactly one `trap … EXIT`.
  `scripts/auto-build-loop.sh` may hold no `--force` text.
- Two suites pin their assertion count in two places:
  `tests/test-counts.env` (`TEST_ROUTING_DELEGATION_EXPECTED_PASS`, 206
  before this work; `TEST_AUTO_BUILD_LOOP_EXPECTED_PASS`, 2593) and the
  suite's line in `docs/repo-structure.md`. Every time the number of
  assertions of one of them changes, in the build or in a later fix, move
  both to the same number. Touch no other line of those two files.
- In `docs/` and `CHANGELOG.md`, describe a Markdown link in words; do not
  write a literal example of link syntax, even inside a code span (the docs
  site reads it as a link). Never write a closing verb (closes, fixes,
  resolves, in any form) directly before an issue or pull-request number;
  write "pull request 655" or "(#655)".
- `CHANGELOG.md`: the new entry is the **first** item under `[Unreleased]`,
  "### Fixed". The only other edit is the one sentence FR-14 names, inside
  the entry that begins "auto-build: a run lands only what a review saw".
- While you work, run the suites you touch, with a throwaway home, and stay
  out of the long one:

  ```bash
  t=$(mktemp -d); mkdir -p "$t/home"
  HOME="$t/home" LC_ALL=en_US.UTF-8 bash tests/test-cooldown-supervisor.sh    # about 45 s
  HOME="$t/home" LC_ALL=en_US.UTF-8 bash tests/test-routing-delegation.sh     # about 3 min
  HOME="$t/home" LC_ALL=en_US.UTF-8 bash tests/test-routing-config.sh         # about 1.5 min; holds the text checks
  ```

  `test-routing-failover.sh` and `test-routing-recovery.sh` (about 3 and 5
  min) run in `test.command`; run them once yourself after the supervisor
  change.

  The driver suite takes 40 to 46 minutes. Do not run it whole while you
  work. Write the SC-23 scenarios as one section that uses only helpers
  defined before the suite's first scenario (`setup_project`,
  `single_phase`, `run_driver`, the `assert_*` functions) and helpers the
  section defines itself, put it just before the suite's final results
  banner, open it with a line that starts
  `echo "=== packet-check-hidden-changes:` and close it with the comment
  line `# end of packet-check-hidden-changes`. The route to a landing review
  is the one the scenario "the landing record is the landing review's" takes
  (search the suite for those words): a milestone pause after the only
  phase, a commit by the owner outside the spec directory, then `--resume`.
  The failing `mv` is a shim first on `PATH`, as in the suite's "#405"
  scenarios. Then the preamble and the section run alone from a copy outside
  the repository:

  ```bash
  t=$(mktemp -d)
  { sed -n '1,/^echo "=== US1: preflight rejections ===/p' tests/test-auto-build-loop.sh | sed '$d'
    sed -n '/^echo "=== packet-check-hidden-changes:/,/^# end of packet-check-hidden-changes/p' tests/test-auto-build-loop.sh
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
| 1 | | Part A tests, written first and seen failing where spec.md says so: a fixture whose base commit has ignore rules, a symbolic link, a submodule entry and an `eol=crlf` file; the scenarios for SC-1 to SC-22 beside the scope tests of T4.2 and the reconcile tests of T5; the "unlisted" scenario's fixture changed as SC-18 says; the pinned count in both places | `tests/test-routing-delegation.sh`, `tests/test-counts.env`, `docs/repo-structure.md` | build | [ ] |
| 2 | | Part A, the git directory: the three functions of plan.md (make it new, run git in it, make a listing), and every git command on `$PKT_WT`, `$CANON_WT` and `$RECON_WT` through them; `git worktree` commands on `$WORKTREE` stay (FR-1, FR-2, FR-10) | `scripts/cooldown-supervisor.sh` | build | [ ] |
| 3 | | Part A, the evaluation: `.git` entries below the top, submodule directories, rule files listed, or hidden in a directory of the base commit, ASCII case folded in `rt_packet_protected`, the count and journal event of ignored files; a listing that cannot be made is a refusal at every place (FR-2 to FR-7, FR-11) | `scripts/cooldown-supervisor.sh` | build | [ ] |
| 4 | | Part A, the revert and the fresh checkout: one revert function for the four places, `diff reverted` only after a new listing finds nothing; the listing of a just-created worktree before its recorded diff is applied, with the refusal and the removal of FR-9 (FR-8, FR-9) | `scripts/cooldown-supervisor.sh` | build | [ ] |
| 5 | | Part B tests, written first: one section of scenarios for SC-23, runnable alone by the cut above; the pinned count in both places | `tests/test-auto-build-loop.sh`, `tests/test-counts.env`, `docs/repo-structure.md` | build | [ ] |
| 6 | | Part B: in `review_since_last_review`, a failed move of the earlier review stops the run through `dispose "git_anomaly"` with `parked_head`, before the review starts (FR-12) | `scripts/auto-build-loop.sh` | build | [ ] |
| 7 | | The docs of FR-13 and the changelog of FR-14: what the check reads, refuses and reports, what a repository must be like, the oldest git, and what stays possible; one sentence for the landing review; one new first entry under `[Unreleased]` "Fixed" and one sentence in the landing review's entry | `docs/llm-routing.md`, `docs/auto-build.md`, `CHANGELOG.md` | build | [ ] |

**Checkpoint US1**
- [ ] A file or an edit hidden through `info/exclude`, the repository's or a worktree's configuration, an index flag, a sparse checkout, a replaced base or a replaced `.git` file is refused by name; no planted program runs with a packet worktree as its working directory
- [ ] A rule file that is listed or sits hidden in a directory of the base commit, a `.git` entry below the top that is not in an ignored directory, a filled submodule directory, and a protected name in another letter case are each refused by name
- [ ] An honest packet over a base with ignore rules, a symbolic link, a submodule entry and line-ending attributes is verified, reconciled and promoted with the hashes of master, and its ignored files are in the journal
- [ ] A revert leaves the main repository as it was and says `diff reverted` only when a new listing finds nothing; a checkout that does not read back is refused before any session and leaves no worktree
- [ ] An earlier landing review that cannot be moved aside stops the run before the review, under both profiles; under an attended profile `--resume` lands it after the cause is gone, and under `unattended` the run has ended and is not resumed
- [ ] The two pinned counts agree in both files; the changelog entry is the first under "Fixed"; `test.command` passes
