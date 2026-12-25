# Tasks: the evaluation cases of the pilot's first behaviour (issue #550)

One phase. It leaves `test.command` passing. A build or fix session must not
edit `spec.md` or `plan.md` of this feature: the rules are in the phase's
group below, because the group is what a session is given.

## US1: The cases, their tests and the guide section

Spec: FR-1 to FR-11; SC-1 to SC-6.

Rules for the build session and every fix session:

- Do not edit `specs/harness-pilot-target-cases/spec.md` or `plan.md`. An
  edit to either stops the run at the origin gate. If one of them is wrong,
  say so in your final message and build what the spec says.
- **Never start a paid evaluation.** Do not run `claude plugin eval`, in any
  form, with the real `claude`, and do not run `scripts/harness-probe.sh run`
  without `CCT_PROBE_CLAUDE_BIN` set to a stand-in script. Do not "try" a
  case on a model in any other way either. `claude plugin eval --help`
  starts no model and is allowed.
- Do not change `scripts/harness-probe.sh`, anything under `shared/`,
  `adapters/`, `knowledge/`, `specs/plugin-eval-one-skill/` or a `.claude/`
  directory, and add no script: the checks are one block of about 60 to 100
  lines in the existing suite, plain Bash and at most one short `node`
  call. Do not write a program that parses or grades cases. Copy the three existing cases with `cp -R`; do not retype them.
- Write the grader files exactly as FR-6 gives them: the frontmatter keys
  and values, single-quoted patterns, an empty body. Write each `case.yaml`
  and `prompt.md` frontmatter exactly as FR-3 gives it. Make the three
  `project/` directories by writing one and copying it.
- The fixture is an invented project. No fixture file may tell the reader
  to consult the wiki first, and the facts of FR-4's table decide which
  file holds which word: check them with `grep` before you finish.
- `tests/test-harness-probe.sh` pins its assertion count in two places:
  `TEST_HARNESS_PROBE_EXPECTED_PASS` in `tests/test-counts.env` and its line
  in `docs/repo-structure.md`, which must read `test-harness-probe.sh`,
  spaces, the count, then `harness refinement pilot tests (#550)`. Every
  time the number of assertions changes, in the build or in a later fix,
  move both. Put the new block before the section "the real claude",
  which stays last.
- Run the suite in the foreground (`bash tests/test-harness-probe.sh`), never
  with `&`.
- The suite must pass on macOS bash 3.2 with BSD tools and on Linux bash 5
  with GNU tools, as root too: no macOS-only or GNU-only option, no test
  that depends on `chmod` alone, hostile fixtures in the suite's temporary
  directory only, and no fixture that raises a signal.
- In `docs/` and `CHANGELOG.md`, describe a Markdown link in words; do not
  write a literal example of link syntax, even inside a code span (the docs
  site reads it as a link). The fixture files under `specs/` are not read by
  the site and may hold real links.
- The guide's first heading and first paragraph stay as they are (they feed
  the generated index).
- Do not state or imply that a real evaluation has been run with these
  cases, that they load in the tool, that master shows the weakness, or
  what a run of them costs beyond the estimate the spec gives. Call the
  budget a launch budget that runs in flight can pass; never "ceiling",
  "hard limit" or "hard cap".
- The only command the new guide section shows is the paid one. It is
  shown, labelled as paid and not run, and SC-1 runs its options with the
  stand-in.
- Never write a closing verb (closes, fixes, resolves, in any form) directly
  before an issue number. Refer to "issue #550" or "(#550)".
- Never run `tests/test-hooks.sh`, a harness launcher, `cmux`, `osascript`
  or the `ollama` CLI. Never run `rm -rf`, `sudo`, a forced push or
  `git reset --hard`, in any form, outside the suite's own cleanup.

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 1 | | The six cases: three copied, three written with their fixture, prompts and graders (FR-1 to FR-7) | `specs/harness-pilot-target-cases/eval/` | build | [ ] |
| 2 | | The suite block for SC-1 to SC-5 (FR-8); the pinned count in both places | `tests/test-harness-probe.sh`, `tests/test-counts.env`, `docs/repo-structure.md` | build | [ ] |
| 3 | | The guide section "The wiki-first cases" (FR-9) and the changelog entry (FR-10); SC-6 | `docs/harness-refinement.md`, `CHANGELOG.md` | build | [ ] |

**Checkpoint US1**
