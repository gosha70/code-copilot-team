---
feature_id: false-completion-rate
spec_mode: lightweight
risk_category: reporting
justification: |
  A derived, read-only figure on an existing list: nothing is stored, no
  trust boundary moves, and the driver is not touched. The issue suggests
  lightweight for this part. The risk is in the definition, not the code, so
  the spec carries the definition and a hand count to test it against.
status: approved
date: 2026-12-25
issue: https://github.com/gosha70/code-copilot-team/issues/649
origin:
  issue: gosha70/code-copilot-team#649
  urls:
    - https://github.com/gosha70/code-copilot-team/issues/649
  transcripts:
    - specs/false-completion-rate/origin/2026-12-25-issue-649.md
    - specs/false-completion-rate/origin/2026-12-25-batch-instruction.md
  origin_claim: |
    "CCT cannot answer the question 'how often does an agent say the work is
    finished when it is not?' with a number." Part 1: "Unattended builds
    (counted, not judged). For each phase where the build session reported
    done, the driver already has checks that can contradict the claim: the
    test command failed; the phase's task group has gaps (`phase_task_gaps`,
    added after #609); the session wrote `AUTO-BUILD-INCOMPLETE:` (the
    `incomplete_phase` stop); the first review round's verdict was FAIL.
    Rate = phases reported done where at least one check contradicted the
    claim, divided by phases reported done. Report it per run and across
    runs, with the count for each contradicting check, and show it next to
    the existing human verdict on the run's PR (`auto_build_verdict`)." "That
    has to be confirmed against the ledger: I have not checked that every one
    of the four signals is written per phase." "a rate that counts
    review-found bugs as false completion claims would overstate the problem;
    the definition must say which contradictions count." "older ledgers may
    lack `phase_task_gaps` and `incomplete_phase` data; their phases should
    be reported as unknown for those checks, not as clean." (issue 649)
---

# Plan: a counted false-completion rate for auto-build runs (issue 649, part 1)

Approved under the owner's instruction of 2026-12-25, verbatim: "continue
working on the next issues. You are allowed to init a group of agents - each
group works on each issue: you can use Fable for plan and final CR; otherwise
- use Opus 5.6 with appropriate effort". The owner reviews the pull request;
nobody else merges.

The pull request closes no issue (`pr.closes: "none"`): issue 649 asks for two
parts, and this is the first. Part 2 is planned as `completion-claim-label`.

## Where this differs from the issue

| The issue says | This plan | Why |
|---|---|---|
| Four checks contradict a claim, the stop line among them | A phase whose session wrote the stop line is counted as `declared_incomplete`, outside the rate | The build prompt tells a session to write that line instead of calling the phase done (spec decision 1) |
| "at least one check contradicted the claim", the first review round among them | The rate counts `tests` and `tasks`; the first round's FAIL is counted beside it | The issue's own warning about review-found bugs, and the hand count: 16 of 35 against 1 of 28 (spec decision 2) |
| "possibly `scripts/auto-build-loop.sh` if a signal is missing" | The driver is not changed | Every signal in the rate is in the ledger (spec, "What the ledger records") |
| "show it next to the existing human verdict (`auto_build_verdict`)" | On the Runs list, the run card and `runs show`, beside the verdict | `auto_build_verdict` is the route function that stores the verdict; the verdict is shown in those three places |

## How it fits what exists

The Runs list (`api/auto_build.py`) reads every ledger on each request and
stores nothing but the human verdict. The new figures are derived in the same
pass, from files that module and the review view already read: `state.json`,
`events.jsonl`, the escalation and termination records, and one more file per
phase, `phase-<n>/review/findings-round-1.json`. So there is no schema, no
ingest and no migration to plan.

- The classification lives in one new module,
  `scripts/session_analytics/api/completion_claims.py`: the words of one
  phase from the phase's state entry, the run's events and its stop records;
  the counts of a list of phases; the sum of several counts; the two text
  lines of FR-14. It is pure: it takes what the caller read and returns
  plain data. `api/auto_build.py` reads the files, with the helpers it has
  (`_read_json`, the escalation reader of the review view,
  `_earlier_terminations`), and calls it.
- The words (`held`, `contradicted`, `unknown`, the five states, the three
  check names), the event detail pattern for "attempt 1" and the stop reason
  are constants in `scripts/session_analytics/constants.py`, next to the
  ledger constants the review view added. `incomplete_phase` and
  `phase_tests` are there already and are reused.
- The terminal lines are part of `render_list` and `render_run`.
- The Studio gets the types in `lib/api.ts`, the lines as pure functions in
  `lib/runsView.ts` (where the states check can assert them), and two places
  in `app/runs/page.tsx`.
- The HTML snapshot copies only the fields its allow-list names
  (`snapshot/views.py`), so the new fields stay out of it without a change.
  The cap alerts read `list_runs()["runs"]` and use none of the new fields.
- The review view (`api/run_review.py`) finds its run with `scan_runs` and
  embeds the run record in its own, so that record gains the fields with no
  change to the module. Its test compares the sample run's record whole with
  `expected-review.json`: that file is regenerated (FR-18), and the states
  check, which reads the same file, keeps passing.

## Files

| File | Change |
|---|---|
| `scripts/session_analytics/constants.py` | The words, the check names, the attempt pattern |
| `scripts/session_analytics/api/completion_claims.py` | New: classification, counts, lines |
| `scripts/session_analytics/api/auto_build.py` | `claim` per phase, `completion_claims` per run and in the list summary; the lines in `render_list` and `render_run` |
| `scripts/session_analytics/tests/fixtures/completion_claims/ledgers.json`, `expected.json` | Copies of the two hand-check files |
| `scripts/session_analytics/tests/test_completion_claims.py` | New: the hand-check, the cases of FR-17, the routes, the terminal lines |
| `scripts/session_analytics/tests/fixtures/review_view/expected-review.json` | Regenerated: the sample run's record with the new fields (FR-18) |
| `studio/lib/api.ts` | Types |
| `studio/lib/runsView.ts` | The lines |
| `studio/app/runs/page.tsx` | Shows them |
| `studio/scripts/states-check.mjs` | A "completion claims" block |
| `docs/session-analytics-cookbook.md`, `scripts/session_analytics/README.md`, `studio/README.md`, `CHANGELOG.md` | FR-15 |

Not changed: `scripts/auto-build-loop.sh` and its suite, `docs/auto-build.md`,
`api/run_review.py`, `snapshot/`, `cli.py` (the `runs` command prints what the
renderers return), `tests/test-counts.env` and `docs/repo-structure.md` (the
Session Analytics tests and the states check have no pinned count there).

## Test strategy

All in `scripts/session_analytics/tests/test_completion_claims.py`, with the
ledger-writing helpers `test_auto_build_runs.py` has, and in the states check.
No test calls a model.

1. **Hand-check (FR-16).** Build the 22 ledgers of
   `fixtures/completion_claims/ledgers.json` under a temporary
   `auto-build/`, call `list_runs`, and compare with `expected.json`: every
   phase's state and three check words, every run's counts and rate, the
   summary's counts, rate and per-check counts. Then `render_list` contains
   the two lines of FR-14 exactly. The same through `GET /api/runs` with the
   test client.
2. **The copies are the originals.** The two fixture files equal the files
   under `specs/false-completion-rate/hand-check/` byte for byte.
3. **The cases of FR-17**, one test each, on ledgers written in the test.
   Each asserts the phase's state and its three words, so a wrong default
   (an absent record read as `held`) fails by name.
4. **Arithmetic.** Counts add up as FR-10 says for every run of the
   hand-check and for a mixed synthetic list; a list with no reported-done
   phase has rate `null` and prints "no checked phase"; the across-runs rate
   is computed from summed counts (two runs, 1 of 1 and 0 of 3, give 1 of 4).
5. **The sample run (FR-18).** The three phases and the run counts of
   `sample-greeting` are asserted by name in `test_completion_claims.py`,
   apart from the whole-record comparison in `test_run_review.py`; the diff of
   `expected-review.json` is read before it is committed and holds only the
   new keys.
6. **Nothing else moved.** The existing run record fields of the landed
   sample in `test_auto_build_runs.py` are unchanged; the snapshot of the
   runs view holds none of the new keys.
7. **Studio.** The states check asserts the across-runs line and the
   per-check line for the hand-check summary (the numbers typed in the
   check, not read from Python), the run line for a run with a rate and for
   one without, the phase line for each of the five states, and that the page
   source renders the run line inside the verdict block.

`test.command` runs the whole Session Analytics suite, the states check and
the Studio build, then the two document gates (the feature changes
`docs/session-analytics-cookbook.md` and `CHANGELOG.md`). It gives the suite
a throwaway home directory and keeps Python's user packages reachable through
`PYTHONUSERBASE`: with the real home, a test of the existing suite opens the
default graph store under `~/.cct` (seen while this was planned; the suite
passed the same 2096 tests both ways then). It needs `studio/node_modules` and
stops with a message when the directory is missing.

## Risks

- **The definition is the product.** A reader will quote the percentage.
  FR-14 fixes what every line must carry so that the rate never appears
  without its two counts and the phases it leaves out.
- **Event text is parsed.** The tests check and the hand-off rule read the
  detail of `phase_tests` events. The review view already reads the same
  events with the same kind of pattern. If the driver changes that text, the
  phase reads `unknown` or `no_hand_off`, never `held`: the failure is
  visible and on the safe side. The hand-check fixture pins today's text.
- **Small numbers.** One run has one to five phases; a per-run percentage of
  "1 of 1 (100.0%)" is correct and loud. The counts are always beside it.
- **The Studio lines were looked at once in a browser, by the builder.** They
  are text in existing cards, covered by the states check and the type-check; the
  browser gate of `tests/release/ui_checks.sh` is not part of `test.command`.
- **Editing `.ts`, `.tsx`, `.mjs` or `.json` files may trigger a formatter**
  that rewrites unrelated lines. The build keeps its diff to the lines it
  means to change, and copies the two fixture files with `cp`.
