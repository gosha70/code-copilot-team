# Tasks: a packet handed over with uncommitted changes works; a routed attempt stopped after its result goes on

One phase. It leaves `test.command` passing. The rules for the sessions are
in the phase's group below, because the group is what a session is given.

## US1: The packet starts from the owner's state and is measured against it; a recorded decision is applied at the next start

Spec: FR-1 to FR-17; SC-1 to SC-27.

Rules for the build session and every fix session:

- Do not edit `specs/routing-dirty-packet-and-restart/spec.md` or `plan.md`.
  The driver discards an uncommitted edit to either, and an edit you commit
  yourself stops the run at the origin gate. If one of them is wrong, say so
  in your final message and build what the spec says.
- Change only the files in the table. Nothing else under `scripts/`, nothing
  under `shared/`, `adapters/`, `specs/packet-check-hidden-changes/` or a
  `.claude/` directory; no schema; not `scripts/auto-build-loop.sh`.
- Build what the requirements say and nothing beside them: no new option, no
  new terminal reason, no change to the envelope's keys or digest, the
  allowlist match, the safety floor, the size of the line budget or the
  thrash rules, no cleanup of code you pass through. What spec.md lists
  under "What this does not cover" stays as it is.
- plan.md describes a prototype that met the criteria. It is a way, not the
  requirement: the criteria of spec.md decide. Where plan.md says "not
  prototyped", nobody has run it yet.
- Tests first. Every criterion marked "fails today" in spec.md must be seen
  failing against the unchanged scripts before you change them. Quote the
  failing lines in your final message. Do not use `git stash` (the stash is
  shared with other worktrees); write the tests, run them, then write the
  fix.
- Do not run `sudo`, `git push` with a force option or `git reset --hard`,
  and do not run a recursive forced `rm` yourself, in any form: not in a
  script you run by hand, a fixture or a throwaway repository. In fixtures
  use `rm -r` on a directory the test made, or `rm` and `rmdir`. The suites'
  own cleanup, written as the suites already write it, is fine. The
  supervisor's revert of a packet worktree and its discarding of its own git
  directory are product code: write them, and let the suites run them in
  the suites' throwaway repositories; do not run them by hand.
- Never run `tests/test-hooks.sh`, a harness launcher (`claude-code`,
  `codex-code`, `pi-code`, `kiro-code`, `cct start`), `cmux`, `osascript` or
  the `ollama` CLI. No model call.
- Git configuration in a test is always a throwaway repository's own, or a
  file in the test's temporary directory named by `GIT_CONFIG_GLOBAL`. Never
  `git config --global` without that variable set, and never a `git config`
  whose working directory is this repository.
- A configured program in a fixture (an external diff, a `textconv`, a
  filter) appends one line to a marker file under the test's temporary
  directory, or transforms its input, and does nothing else. No fixture
  sends or raises a signal: the stop of SC-20 is a stand-in `cat` that exits
  137. Find the real `cat` and the real `git` with `command -v` before the
  stand-in's directory goes on `PATH`; their places differ between macOS and
  Linux.
- The code must run on macOS (bash 3.2, BSD tools) and on Linux (bash 5, GNU
  tools), as root too. No fixture may depend on `chmod` alone. `$(…)` drops
  NUL bytes and trailing newlines: that is Part A's defect, so do not put a
  diff, a patch or a file's content through one, in the scripts or in a
  test that compares bytes (use `cmp`, or hash the file).
- The supervisor runs under `set -euo pipefail`. A command whose failure is
  an answer must be in an `if`, or followed by `||`. An empty array under
  `set -u` needs the `${a[@]+"${a[@]}"}` form the script already uses.
- The messages: the refusal of FR-4 keeps today's words (`does not apply
  cleanly at its base commit`). The new ones state what was checked and
  nothing else; add no advice and no next step. The tests look for these
  words, so use them: `does not read back as the packet's base commit with
  its recorded diff` (FR-5); `recorded diff` in the refusal of a recorded
  diff that changed inside a run (FR-4); `could not be read` in the build's
  refusal (FR-1).
- The suites check the scripts' text. Before you move or reword a line of
  `scripts/cooldown-supervisor.sh` or `scripts/lib/routing-packet.sh`,
  search the suites for it. Known checks: `tests/test-routing-config.sh`
  counts exact lines of the supervisor (the "G/streams", "G/codex" and
  "G/staging" groups, the `rr_result` calls, the `rt_tmp_track` calls);
  `tests/test-routing-delegation.sh` and `tests/test-routing-failover.sh`
  grep it for some lines; `tests/test-cooldown-supervisor.sh` ("no
  destructive git") refuses, in the supervisor's source, comments included,
  the word `git` after a character that is not a letter, then white space,
  then one of `commit push merge branch worktree checkout reset rebase tag
  clean`; exactly one `trap … EXIT`. Spell a packet worktree's git commands
  only through the wrapper pull request 657 added, which takes the
  subcommand from its arguments, and word comments around it.
- Three suites pin their assertion count in two places:
  `tests/test-counts.env` (`TEST_ROUTING_PACKET_EXPECTED_PASS`, 102 before
  this work; `TEST_ROUTING_DELEGATION_EXPECTED_PASS`, 357;
  `TEST_ROUTING_FAILOVER_EXPECTED_PASS`, 260) and the suite's line in
  `docs/repo-structure.md`. Every time the number of assertions of one of
  them changes, in the build or in a later fix, move both to the same
  number. Touch no other line of those two files.
- In `tests/test-routing-failover.sh`, `sup_run` writes a `tasks.md` with
  every task checked each time it is called. The cases of SC-22 with an
  unchecked task need their own way to leave one unchecked at the second
  start.
- In `docs/` and `CHANGELOG.md`, describe a Markdown link in words; do not
  write a literal example of link syntax, even inside a code span (the docs
  site reads it as a link). Never write a closing verb (closes, fixes,
  resolves, in any form) directly before an issue or pull-request number;
  write "pull request 657" or "(#657)". Every command the documentation
  shows must be one a criterion runs (`--delegate` with and without
  `--packet`, `git add -N`).
- `CHANGELOG.md`: two new entries, the first two items under `[Unreleased]`,
  "### Fixed": one for Part A, one for Part B. Each says what was wrong,
  what happens now, and what stays refused (a packet an earlier version
  built from a worktree with uncommitted changes; a result an earlier
  version wrote). Edit no other entry.
- While you work, run the suites you touch, with a throwaway home:

  ```bash
  t=$(mktemp -d); mkdir -p "$t/home"
  HOME="$t/home" LC_ALL=en_US.UTF-8 bash tests/test-routing-packet.sh        # about 10 s
  HOME="$t/home" LC_ALL=en_US.UTF-8 bash tests/test-cooldown-supervisor.sh    # about 45 s
  HOME="$t/home" LC_ALL=en_US.UTF-8 bash tests/test-routing-config.sh         # about 1.5 min; holds the text checks
  HOME="$t/home" LC_ALL=en_US.UTF-8 bash tests/test-routing-failover.sh       # about 2.5 min
  HOME="$t/home" LC_ALL=en_US.UTF-8 bash tests/test-routing-delegation.sh     # 4 to 8 min
  ```

  `tests/test-routing-recovery.sh` (about 4 min), `tests/test-routing-tasks.sh`
  and the two routing-eval test modules run in `test.command`; run them once
  yourself after the supervisor change. Do not run
  `tests/test-auto-build-loop.sh`: nothing here touches what it tests.

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 1 | | Part A tests for the packet library, written first and seen failing where spec.md says so: the capture's bytes and round trip, the hostile configuration, the failed capture, the check of the recorded diff by its bytes, a packet as an earlier version made it, a submodule (SC-1 to SC-7); the pinned count in both places | `tests/test-routing-packet.sh`, `tests/test-counts.env`, `docs/repo-structure.md` | build | [ ] |
| 2 | | Part A in the library: the capture as bytes in a file, with the content FR-1 lists, refused when it cannot be read; `rp_artifact_check` on the file's bytes (FR-1 to FR-3) | `scripts/lib/routing-packet.sh` | build | [ ] |
| 3 | | Part A tests for the supervisor, written first: the owner's edits inside and outside the allowlist, the budget and the rewrite rule, a session that undoes an owner's edit, the three reconcile verdicts, `apply.whitespace`, a worktree that does not read back, a worktree found without a session, an earlier version's packet, a recorded diff changed inside a run, a main worktree changed after the build (SC-8 to SC-17); the pinned count in both places | `tests/test-routing-delegation.sh`, `tests/test-counts.env`, `docs/repo-structure.md` | build | [ ] |
| 4 | | Part A in the supervisor: the starting state in the supervisor's own git directory, computed before a worktree exists and again each time, only from a recorded diff that still has its hash; the worktree before the first session; the listing, the counts, the hashes, the patches, the revert and the reconciler's copy against the starting state (FR-4 to FR-9) | `scripts/cooldown-supervisor.sh` | build | [ ] |
| 5 | | Part B tests, written first: the result's keys, each recorded decision from both ends of the window, a recorded success under each `--on-incomplete` and under `--max-attempts 1`, a recorded policy termination, a result without the key (SC-19 to SC-24); the pinned count in both places | `tests/test-routing-failover.sh`, `tests/test-counts.env`, `docs/repo-structure.md` | build | [ ] |
| 6 | | Part B: `schema_version` in the ordinary result; a recorded success ends as the run would have; a recorded policy termination stands; the envelope check otherwise untouched (FR-11 to FR-16) | `scripts/cooldown-supervisor.sh` | build | [ ] |
| 7 | | The docs of FR-10 and FR-17 and the two changelog entries | `docs/llm-routing.md`, `CHANGELOG.md` | build | [ ] |

**Checkpoint US1**
- [ ] A packet built while the main worktree has uncommitted changes (text, binary, deleted, staged new) is verified, with `changed_lines` counting the session's lines only; the person's git configuration neither breaks the recorded diff nor runs a program
- [ ] The owner's edits are never a scope violation and are in no hash and no patch; a session that undoes one is refused; a revert leaves the owner's edits in the packet worktree; the accepted patch applies in the main worktree
- [ ] A recorded diff that does not apply is refused before any worktree exists; a worktree that does not read back as the starting state is refused before any session and removed; a worktree found without a session is not used as found; a recorded diff changed inside a run is refused
- [ ] A packet built on a clean worktree has the digest, the outcome, the hashes and the messages of the branch this is built on; no existing assertion changed
- [ ] An ordinary routed attempt stopped after its result is applied once at the next start, for each decision, without a second launch of the stopped attempt; a recorded success ends the run as it would have ended; a recorded policy termination ends it with exit 6
- [ ] A result without `schema_version` is still refused as indeterminate, with nothing launched and nothing written
- [ ] The three pinned counts agree in both files; the two changelog entries are the first under "Fixed"; `test.command` passes
