# Tasks: the tooling of the one-candidate harness refinement pilot (issue #550)

One phase. It leaves `test.command` passing. A build or fix session must not
edit `spec.md` or `plan.md` of this feature: the rules are in the phase's
group below, because the group is what a session is given.

## US1: The probe command, its tests and its guide

Spec: FR-1 to FR-32; SC-1 to SC-11.

Rules for the build session and every fix session:

- Do not edit `specs/harness-refinement-pilot/spec.md` or `plan.md`. An edit
  to either stops the run at the origin gate. If one of them is wrong, say
  so in your final message and build what the spec says.
- **Never start a paid evaluation.** Do not run `claude plugin eval`, in any
  form, with the real `claude`, and do not run `scripts/harness-probe.sh run`
  without `CCT_PROBE_CLAUDE_BIN` set to a stand-in script. `claude --help`,
  `claude plugin eval --help` and `claude plugin validate <dir>` start no
  model and are allowed. The first real run is the owner's.
- Do not write eval cases, and do not change anything under `shared/`,
  `adapters/` or a `.claude/` directory.
- `tests/test-harness-probe.sh` pins its assertion count in two places:
  `TEST_HARNESS_PROBE_EXPECTED_PASS` in `tests/test-counts.env` and its line
  in `docs/repo-structure.md`, which must read `test-harness-probe.sh`,
  spaces, the count, then `harness refinement pilot tests (#550)`. Every
  time the number of assertions changes, in the build or in a later fix,
  move both.
- A guide is registered by adding its path to the "guides" section of
  `scripts/session_analytics/config_data/learn-sections.json`. Then run
  `bash scripts/generate-readme-inserts.sh` and
  `bash scripts/generate-llms-txt.sh` and keep what they write to
  `docs/README.md` and `llms.txt`; never edit those two by hand. The guide's
  first heading is its title and its first paragraph is its one-line
  description in the index.
- In `docs/` and `CHANGELOG.md`, describe a Markdown link in words; do not
  write a literal example of link syntax, even inside a code span (the docs
  site reads it as a link).
- Call the budget a launch budget that runs in flight can pass. Do not
  write "ceiling", "hard limit" or "hard cap" for it anywhere. Do not state
  or imply that a real evaluation has been run with the script, that two
  plugin copies compare cleanly on a real model, or what a run costs beyond
  the estimate the spec gives.
- Every command the guide shows gets the cheapest real check before you
  finish: run `--help`, `check` and, with a stand-in, `run` and `decide`.
  The paid command of "The first pilot run" is shown, labelled as not run.
- Never write a closing verb (closes, fixes, resolves, in any form) directly
  before an issue number. Refer to "issue #550" or "(#550)".
- Never run `tests/test-hooks.sh`, a harness launcher, `cmux`, `osascript`
  or the `ollama` CLI. Test fixtures stay in temporary directories and never
  raise a real signal (use exit codes 128+N).
- The suite must pass on Linux as well as macOS: no macOS-only options.

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 1 | | The script: `check`, `run` and `decide` as the spec's FR-1 to FR-29 state, laid out as plan.md "The script" describes | `scripts/harness-probe.sh` | build | [ ] |
| 2 | | The suite for SC-1 to SC-10 with a stand-in evaluation program, throwaway repositories and hand-made result files; a failing `claude` first on `PATH`; the pinned count in both places; the script and the suite listed in the repository structure page; the CI step | `tests/test-harness-probe.sh`, `tests/test-counts.env`, `docs/repo-structure.md`, `.github/workflows/sync-check.yml` | build | [ ] |
| 3 | | The guide (FR-31), registered and indexed; the changelog entry (FR-32); SC-11 | `docs/harness-refinement.md`, `scripts/session_analytics/config_data/learn-sections.json`, `docs/README.md`, `llms.txt`, `CHANGELOG.md` | build | [ ] |

**Checkpoint US1**
- [ ] A candidate outside the allowed skill files is refused with every path named, and nothing is built or started
- [ ] A complete run starts the evaluation program twice, on two separate copies under the temporary directory, and leaves nothing but the run directory under `.cct/`
- [ ] No invocation is given more than the budget passed, and a run that reaches it is `partial` with no verdict but `inconclusive`
- [ ] Every run, refused, partial or complete, has a record; `accepted` needs an `improved` complete run
- [ ] The real `claude` was never called by the suite; `test.command` passes
