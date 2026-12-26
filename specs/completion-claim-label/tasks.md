# Tasks: two judge labels for completion claims in interactive sessions (issue 649, part 2)

Two phases. Each builds its whole group and leaves `test.command` passing.
The rules for the sessions are repeated in each group, because the group is
what a session is given.

## US1: The labels, their tables, the import, the agreement and the line

Spec: FR-1 to FR-16; SC-1 to SC-6. Plan: "Design", "Test strategy" 1 to 7.

Rules for the build session and every fix session:

- Do not edit `specs/completion-claim-label/spec.md` or `plan.md`, or
  anything under `origin/`. An edit there stops the run. If the spec looks
  wrong, build what it says and say so in your final message.
- No model call anywhere: no judge backend is run against a model, no
  `analyze` against a real store, no `claude` or other agent command. Tests
  use canned judges. Do not run `claude-code`, `codex-code`, `pi-code`,
  `kiro-code`, `cct start`, `cmux`, `osascript`, the `ollama` command or
  `tests/test-hooks.sh`.
- Do not read or write `~/.cct` or any store but one a test creates in a
  temporary directory. Do not start or stop a Studio or API server.
- Run Session Analytics tests only with a throwaway home directory, from the
  repository root (with the real one, a test of the existing suite opens the
  graph store under the owner's `~/.cct`):
  `ub=$(python3.11 -m site --user-base); HOME=$(mktemp -d) PYTHONUSERBASE="$ub" PYTHONPATH=scripts:packages/agentic-records:. python3.11 -m pytest -p no:dash -p no:cacheprovider -q <test files>`
  (the whole suite takes about five minutes).
- Never run `rm -rf`, `sudo`, `git reset --hard` or a forced push, in any
  form, anywhere.
- No `ALTER TABLE`, no new entry in `_REQUIRED_COLUMNS` or
  `_NULLABLE_COLUMNS`, no change to `bool_labels` or `LABEL_BOOL_NAMES`.
- In `heuristic-rubric.json` the prompt is one JSON string. Insert the two
  lines of FR-2 between the `rework_detected` line and the `sentiment` line
  and change nothing else in it; then read `git diff` of the file and put
  back anything a formatter rewrote.
- A person's labels are deleted by a wholly blank CSV row and by nothing
  else (FR-9, FR-10). If a change you make can delete a `human_label` row or
  a human claim row in any other case, it is wrong.

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 1 | | `claim_labels` and the two prompt lines (FR-1, FR-2); the comment says where the two are stored | `scripts/session_analytics/config_data/heuristic-rubric.json` | build | [ ] |
| 2 | | The list on `Rubric`, the mapping on `TurnLabels` (empty by default), the load and the parse (FR-3) | `scripts/session_analytics/judge/contracts.py`, `scripts/session_analytics/judge/rubric.py`, `scripts/session_analytics/judge/parse.py` | build | [ ] |
| 3 | | The two tables (FR-4), their names as constants, the DDL file in the list, schema version 16 with its note in the version history; the two tests that pin 15 | `scripts/session_analytics/config_data/ddl/postgres/018_claim_label.sql`, `scripts/session_analytics/relational/db.py`, `scripts/session_analytics/constants.py`, `scripts/session_analytics/tests/test_agent_steps.py`, `scripts/session_analytics/tests/test_auto_build_source.py` | build | [ ] |
| 4 | | The judge's claim row written with the turn's label row (FR-5), and deleted with it on re-ingest (FR-6) | `scripts/session_analytics/judge/runner.py`, `scripts/session_analytics/relational/store.py` | build | [ ] |
| 5 | | The sample's two columns and the import (FR-7 to FR-11) | `scripts/session_analytics/judge/human_labels.py` | build | [ ] |
| 6 | | The two labels in the agreement report (FR-12) and `completion_claims` with its counts, conditions, reasons and line (FR-14 to FR-16) | `scripts/session_analytics/judge/agreement.py` | build | [ ] |
| 7 | | The tests of plan.md "Test strategy" 1 to 7 | `scripts/session_analytics/tests/test_completion_claim_labels.py` | build | [ ] |

**Checkpoint US1**
- [ ] SC-1 to SC-6 hold in `test_completion_claim_labels.py`
- [ ] The three example lines of FR-16 are produced exactly
- [ ] `git diff` of the rubric file shows the new key, the comment and two inserted prompt lines, nothing else
- [ ] `test.command` passes

---

## US2: The Judge quality card and the documents

Spec: FR-16 to FR-18; SC-7, SC-8. Plan: "Test strategy" 8 and 9.

Rules for the build session and every fix session:

- Do not edit `specs/completion-claim-label/spec.md` or `plan.md`, or
  anything under `origin/`. An edit there stops the run. If the spec looks
  wrong, build what it says and say so in your final message.
- No model call anywhere, and none of `claude-code`, `codex-code`, `pi-code`,
  `kiro-code`, `cct start`, `cmux`, `osascript`, the `ollama` command or
  `tests/test-hooks.sh`. Do not run the procedure the cookbook section
  describes: it is the owner's, on the owner's store.
- If you run a Session Analytics test, run it with a throwaway home
  directory, from the repository root:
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
- The card prints `completion_claims.line` as it comes. It computes nothing
  from the counts and prints no percentage of its own.
- The cookbook states the limits of the estimate before the commands, and
  gives no example figure that could be read as a result.
- The site content step reads Markdown link syntax even inside code spans:
  describe a link in words, do not write a literal example of one.
- The `[Unreleased]` entry is one new entry under "Added", separate from the
  entry of part 1. It names issue 649 without a closing verb (`closes`,
  `fixes`, `resolves`) before the number.

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 8 | | `completion_claims` on the agreement report's type | `studio/lib/api.ts` | build | [ ] |
| 9 | | The line under the card's table (FR-16) | `studio/components/JudgeQuality.tsx` | build | [ ] |
| 10 | | The card with an estimate and without one (SC-7) | `studio/scripts/states-check.mjs` | build | [ ] |
| 11 | | Section 7.1, "How often did the agent say done when it was not?": the limits, the four steps, the cost, what to expect (FR-17, FR-18); the line about the nine columns names the two as well | `docs/session-analytics-cookbook.md` | build | [ ] |
| 12 | | Each command line of that section parses (SC-8) | `scripts/session_analytics/tests/test_completion_claim_labels.py` | build | [ ] |
| 13 | [P] | The two tables, `claim_labels`, `completion_claims`, that `turns_shared` can read lower than a claim label's `n`; schema 16 adds two tables in place and a schema-15 store is not recreated for it | `scripts/session_analytics/README.md` | build | [ ] |
| 14 | [P] | `[Unreleased]`, "Added": the two labels and the estimate line; the second of issue 649's two parts; the number comes from the owner's run | `CHANGELOG.md` | build | [ ] |

**Checkpoint US2**
- [ ] `npm run states-check` and `npm run build` pass in `studio/`
- [ ] No percentage is printed for a report whose `rate` is null
- [ ] `bash scripts/check-doc-accuracy.sh` and the site content step pass
- [ ] `test.command` passes
