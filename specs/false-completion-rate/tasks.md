# Tasks: a counted false-completion rate for auto-build runs (issue 649, part 1)

Two phases. Each builds its whole group and leaves `test.command` passing.
The rules for the sessions are repeated in each group, because the group is
what a session is given.

## US1: The classification, the run record, the terminal lines and the hand-check

Spec: FR-1 to FR-12, FR-14, FR-16 to FR-18. Plan: "How it fits what exists",
"Test strategy" 1 to 6.

Rules for the build session and every fix session:

- Do not edit `specs/false-completion-rate/spec.md` or `plan.md`, or anything
  under `specs/false-completion-rate/hand-check/` or `origin/`. An edit there
  stops the run. If the spec looks wrong, build what it says and say so in
  your final message.
- Do not touch `scripts/auto-build-loop.sh`, `tests/test-auto-build-loop.sh`
  or `docs/auto-build.md`.
- No model call anywhere: no judge, no reviewer, no `claude` or other agent
  command in code or in a test. Do not run `claude-code`, `codex-code`,
  `pi-code`, `kiro-code`, `cct start`, `cmux`, `osascript`, the `ollama`
  command or `tests/test-hooks.sh`.
- Do not read or write `~/.cct`, and do not start or stop a Studio or API
  server that is already running. Tests build their ledgers in a temporary
  directory.
- Never run `rm -rf`, `sudo`, `git reset --hard` or a forced push, in any
  form, anywhere.
- Run Session Analytics tests only with a throwaway home directory, from the
  repository root. With the real one, a test of the existing suite opens the
  graph store under the owner's `~/.cct`:
  `ub=$(python3.11 -m site --user-base); HOME=$(mktemp -d) PYTHONUSERBASE="$ub" PYTHONPATH=scripts:packages/agentic-records:. python3.11 -m pytest -p no:dash -p no:cacheprovider -q scripts/session_analytics/tests/test_completion_claims.py`
  (name the test files you need; the whole suite takes about five minutes).
- Copy the two hand-check files with `cp`. Do not open them in an editor and
  do not reformat them: a test compares the copies with the originals byte
  for byte.
- `expected-review.json` is regenerated the way the head of
  `test_run_review.py` says, not edited by hand. Read its diff before you
  finish: it may hold only the new keys.
- A missing, unreadable or older record gives `unknown`. If you find yourself
  writing a default of `held`, stop: the spec forbids it.

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 1 | | The words (`held`, `contradicted`, `unknown`; the five states; the three check names) and the pattern of the "attempt 1" test event as constants, next to the ledger constants | `scripts/session_analytics/constants.py` | build | [ ] |
| 2 | | The classification of one phase (FR-1 to FR-8), the counts of a list of phases and the sum of several counts (FR-9, FR-10), and the lines of FR-14 as text, in one pure module that reads no file | `scripts/session_analytics/api/completion_claims.py` | build | [ ] |
| 3 | | `claim` on each phase item, `completion_claims` on each run and on the list summary (FR-11): read `findings-round-1.json`, the stop records and the events inside the ledger and pass them to the module of task 2; the lines in `render_list` and `render_run` (FR-12) | `scripts/session_analytics/api/auto_build.py` | build | [ ] |
| 4 | | Copy `specs/false-completion-rate/hand-check/ledgers.json` and `expected.json` unchanged | `scripts/session_analytics/tests/fixtures/completion_claims/ledgers.json`, `scripts/session_analytics/tests/fixtures/completion_claims/expected.json` | build | [ ] |
| 5 | | The tests of plan.md "Test strategy" 1 to 6: the hand-check through `list_runs`, `render_list` and `GET /api/runs`; the copies equal the originals; one test per case of FR-17; the arithmetic; the sample run's three phases by name; the unchanged fields and the snapshot | `scripts/session_analytics/tests/test_completion_claims.py` | build | [ ] |
| 6 | | Regenerate the sample run's record with the new fields (FR-18) | `scripts/session_analytics/tests/fixtures/review_view/expected-review.json` | build | [ ] |

**Checkpoint US1**
- [ ] Every figure of `expected.json` is asserted, and the two lines of FR-14 appear in `render_list` exactly as the spec prints them
- [ ] Each case of FR-17 has its own test that names the state and the three words
- [ ] The diff of `expected-review.json` holds only `claim` and `completion_claims`
- [ ] `test.command` passes

---

## US2: The Runs tab and the documents

Spec: FR-13 to FR-15. Plan: "Test strategy" 7.

Rules for the build session and every fix session:

- Do not edit `specs/false-completion-rate/spec.md` or `plan.md`, or anything
  under `specs/false-completion-rate/hand-check/` or `origin/`. An edit there
  stops the run. If the spec looks wrong, build what it says and say so in
  your final message.
- Do not touch `scripts/auto-build-loop.sh`, `tests/test-auto-build-loop.sh`
  or `docs/auto-build.md`.
- No model call anywhere, and none of `claude-code`, `codex-code`, `pi-code`,
  `kiro-code`, `cct start`, `cmux`, `osascript`, the `ollama` command or
  `tests/test-hooks.sh`.
- If you run a Session Analytics test, run it with a throwaway home
  directory, from the repository root (with the real one, a test of the
  existing suite opens the graph store under the owner's `~/.cct`):
  `ub=$(python3.11 -m site --user-base); HOME=$(mktemp -d) PYTHONUSERBASE="$ub" PYTHONPATH=scripts:packages/agentic-records:. python3.11 -m pytest -p no:dash -p no:cacheprovider -q <test files>`.
- Do not start, stop or restart a Studio or API server, and do not use ports
  3000 or 8765. This phase is checked by `npm run states-check` and
  `npm run build` in `studio/`, with
  `/Users/gosha/.nvm/versions/node/v24.11.1/bin` first on `PATH` when that
  directory exists.
- Never run `rm -rf`, `sudo`, `git reset --hard` or a forced push, in any
  form, anywhere.
- An edit to a `.ts`, `.tsx`, `.mjs` or `.json` file may trigger a formatter
  that rewrites lines you did not mean to change. After each such edit read
  `git diff --stat` for the file and put back every hunk that is only
  formatting.
- No line may call a phase "verified", "complete" or "correct" because its
  state is `held`; say that the two checks did not contradict it.
- The site content step reads Markdown link syntax even inside code spans:
  describe a link in words, do not write a literal example of one.
- The `[Unreleased]` entry is one new entry under "Added". It names issue 649
  without a closing verb (`closes`, `fixes`, `resolves`) before the number,
  and says this is the first of the issue's two parts.

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 7 | | The types of `claim` and `completion_claims` on the phase item, the run and the list summary | `studio/lib/api.ts` | build | [ ] |
| 8 | | The across-runs line, the per-check line and the run line as pure functions (FR-14), and the phase's state with its three words in the phase line | `studio/lib/runsView.ts` | build | [ ] |
| 9 | | The two summary lines with the page's summary; the run line next to "Human verdict on the PR" on each card (FR-13) | `studio/app/runs/page.tsx` | build | [ ] |
| 10 | | A "completion claims" block: the two lines for the hand-check summary with its numbers typed in the check, the run line with and without a rate, the phase line for each of the five states, and that the page source renders the run line inside the verdict block | `studio/scripts/states-check.mjs` | build | [ ] |
| 11 | | Section 8.6 and the Runs row: what counts as reported done, the two checks in the rate, why the first review round is beside it, unknown is never clean, the figure is a floor, part 1 of two | `docs/session-analytics-cookbook.md` | build | [ ] |
| 12 | [P] | The fields of FR-11 and their words in "Auto-build runs"; the Runs row | `scripts/session_analytics/README.md`, `studio/README.md` | build | [ ] |
| 13 | [P] | `[Unreleased]`, "Added": the counted false-completion rate on the Runs list | `CHANGELOG.md` | build | [ ] |

**Checkpoint US2**
- [ ] `npm run states-check` and `npm run build` pass in `studio/`
- [ ] The rate is never printed without its two counts
- [ ] `bash scripts/check-doc-accuracy.sh` and the site content step pass
- [ ] `test.command` passes
