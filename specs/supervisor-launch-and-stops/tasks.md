# Tasks: the cooldown supervisor starts a run, and reads a stop from the driver's record

One phase. It leaves `test.command` passing. The rules for the sessions are in
the phase's group, because the group is what a session is given.

## US1: The supervisor starts a run and leaves a person's stop to the person

Spec: FR-1 to FR-18; SC-1 to SC-20. Read `spec.md` and `plan.md` in
`specs/supervisor-launch-and-stops/` first: the plan's "Design" and "Test
strategy" say where each change goes.

Rules for the build session and every fix session:

- Do not edit `specs/supervisor-launch-and-stops/spec.md` or `plan.md`: the
  driver discards the edit, and one you commit yourself stops the run at the
  origin gate. If one is wrong, say so in your final message.
- Change no file under a `.claude/` directory. Nothing here needs one.
- Do not change `scripts/auto-build-loop.sh`, anything under `scripts/lib/`,
  `tests/test-routing-*.sh`, `tests/test-counts.env` or
  `docs/repo-structure.md`. Two other groups are changing the driver and the
  harness probe at the same time. `tests/test-cooldown-supervisor.sh` has no
  pinned count.
- In `CHANGELOG.md` and `docs/auto-build.md`, touch only the lines the plan
  names: other changes of this batch edit the same files.
- The code must run on Bash 3.2 with BSD tools and on Bash 5 with GNU tools,
  as root too. Under `set -u`, Bash 3.2 fails on an empty array expanded with
  `"${a[@]}"`.
- `tests/test-cooldown-supervisor.sh` and `tests/test-routing-config.sh`
  count exact text in `scripts/cooldown-supervisor.sh`: one `EXIT` trap, no
  `git` followed by a mutating subcommand, two codex dispatch branches, and
  several counted lines of the routed launch. Read those checks before you
  add text to the script, and run both suites after.
- The supervisor's `--help` prints lines 13 to 33 of the script. Reword the
  header line about the default command in place; add or remove no line
  above line 34.
- Keep every existing assertion of `tests/test-cooldown-supervisor.sh` as it
  is. Add the new scenarios in a section of their own.
- Fixtures stay in temporary directories, are removed with the suite's own
  `rm -r`, never depend on `chmod`, and never raise a real signal (use exit
  codes 128+N). Never run `rm -rf`, `sudo`, a forced push or
  `git reset --hard`, in any form, a fixture included.
- Never run `tests/test-hooks.sh`, a harness launcher (`claude-code`,
  `codex-code`, `pi-code`, `kiro-code`, `cct start`), `cmux`, `osascript` or
  the `ollama` CLI. The tests launch a stand-in driver, never the real one.
- In `docs/` and `CHANGELOG.md`, describe a Markdown link in words; do not
  write a literal example of link syntax, even inside a code span.
- Never write a closing verb (closes, fixes, resolves, in any form) directly
  before an issue or pull-request number. Write "issue #629" or "(#629)".
- The routing suites take about ten minutes together. While you work, run
  `bash tests/test-cooldown-supervisor.sh` (a few seconds) and
  `bash tests/test-routing-config.sh`; run the whole `test.command` once
  before you finish.
- For SC-20, break each new rule once, see its scenario fail, restore it,
  and list rule and scenario in your final message.

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 1 | | The launch passes `--resume` only when the driver has a ledger, at both launch sites; a ledger that was found and is gone parks without a launch; the journal entry (FR-1 to FR-6, FR-17); the header line | `scripts/cooldown-supervisor.sh` | build | [ ] |
| 2 | | A driver exit is read from the driver's record before the output is searched, and a park says what decided it (FR-7 to FR-16) | `scripts/cooldown-supervisor.sh` | build | [ ] |
| 3 | | The stand-in driver and the scenarios SC-1 to SC-18 | `tests/test-cooldown-supervisor.sh` | build | [ ] |
| 4 | | The guide, the Pi page and a new changelog entry (FR-18) | `docs/auto-build.md`, `adapters/pi/docs/unattended-runs.md`, `CHANGELOG.md` | build | [ ] |

**Checkpoint US1**
- [ ] With no driver ledger the supervisor launches the driver without `--resume`, and with one it resumes
- [ ] A stop for a person parks at once, whatever words its text holds
- [ ] A session that ended on the usage limit is still waited out and resumed
- [ ] No rule launches the driver without passing the caps check
- [ ] The routing suites pass with their pinned counts unchanged; `test.command` passes
