---
feature_id: completion-claim-label
spec_mode: full
risk_category: schema
justification: |
  A change to the judge's prompt and label list, two new tables and a schema
  version, a change to what the human-label import deletes, and a figure a
  reader will quote. The store holds labels a person typed and judge results
  that cost model calls, so what the change does to an existing store is the
  main risk. Full mode.
status: approved
date: 2026-12-25
issue: https://github.com/gosha70/code-copilot-team/issues/649
origin:
  issue: gosha70/code-copilot-team#649
  urls:
    - https://github.com/gosha70/code-copilot-team/issues/649
  transcripts:
    - specs/completion-claim-label/origin/2026-12-25-issue-649.md
    - specs/completion-claim-label/origin/2026-12-25-batch-instruction.md
  origin_claim: |
    "CCT cannot answer the question 'how often does an agent say the work is
    finished when it is not?' with a number." Part 2: "Interactive sessions
    (estimated). No record marks the turn where an agent says 'done', or
    whether that held. Add a label such as `completion_claim_contradicted`
    to the judge rubric and to `human_label`, so the judge's agreement with
    a person can be computed the same way as for the existing labels. Report
    this figure as an estimate, with the agreement number beside it." "a
    separate spec for part 2, which changes the judge rubric and the label
    schema." "Part 2 depends on judge quality." (issue 649)
---

# Plan: two judge labels for completion claims in interactive sessions (issue 649, part 2)

Approved under the owner's instruction of 2026-12-25, verbatim: "continue
working on the next issues. You are allowed to init a group of agents - each
group works on each issue: you can use Fable for plan and final CR; otherwise
- use Opus 5.6 with appropriate effort". The owner reviews the pull request;
nobody else merges.

This branch is stacked on `feature/649-false-completion-rate` (part 1). It
uses none of part 1's code; the order matters only for `CHANGELOG.md` and
the cookbook, which both parts edit. `pr.closes` is `[649]` (spec decision
6).

## Where this differs from the issue

| The issue says | This plan | Why |
|---|---|---|
| "a label such as `completion_claim_contradicted`" | Two labels, both on the user's turn | One label has no denominator, or hides the disagreement about whether there was a claim (spec, "Two labels, not one") |
| "to the judge rubric and to `human_label`" | In the rubric file and in what a person types; stored in two new tables | A column on `human_label` forces a recreate, which deletes typed labels (spec, "What happens to a store") |
| "Report this figure as an estimate, with the agreement number beside it" | One line in the agreement report; no rate at all below 20 decided claims or 20 pairs per label | A rate with a kappa over six pairs beside it would still be quoted |

## Design

**Rubric and parsing.** `Rubric` gains `claim_labels`, loaded from the new
key of the rubric file (no default in code: a rubric file without the key is
an error at load, like a missing `bool_labels`). `TurnLabels` gains a mapping
for the two, empty by default so the three judge backends, which build
`TurnLabels` themselves for an error or an empty answer, need no change.
`parse_labels` fills it for a parsed answer.

**Tables.** One DDL file, `018_claim_label.sql`, added to the list in
`relational/db.py`, and `_SCHEMA_VERSION = 16` with a note in the version
history like those of 11 to 14: two new tables, no column on an existing
one, create-if-absent is the whole migration. Table names are constants.
Nothing joins `_REQUIRED_COLUMNS` or `_NULLABLE_COLUMNS`.

**Writes.** `runner._write_label` writes the judge's claim row beside the
`heuristic_label` row when the answer parsed. `store._delete_children`
deletes a session's judge claim rows on the line after its `heuristic_label`
rows. `human_labels.import_labels` follows FR-8 to FR-11; `sample_columns`
adds the two names.

**Reads.** `agreement._read_labels` returns, per turn key, the nine labels
and the two, taking the union of turns that have either row for the source.
`agreement()` loops over `bool_labels` then `claim_labels` with the code it
has, and adds `completion_claims` from one new function that counts the
judge run (FR-14), applies FR-15 and builds the line (FR-16). `MIN_PAIRS` is
reused; no new threshold or setting.

**Studio.** `AgreementReport` gains `completion_claims`;
`JudgeQuality.tsx` prints `line` under the table. The states check gets
reports with and without an estimate.

## Files

| File | Change |
|---|---|
| `scripts/session_analytics/config_data/heuristic-rubric.json` | `claim_labels`; the two prompt lines; the comment |
| `scripts/session_analytics/judge/contracts.py`, `judge/rubric.py`, `judge/parse.py` | The list on the rubric, the mapping on a turn's labels, the parse |
| `scripts/session_analytics/config_data/ddl/postgres/018_claim_label.sql` | New: the two tables |
| `scripts/session_analytics/relational/db.py` | The DDL file in the list; version 16 and its note |
| `scripts/session_analytics/constants.py` | The two table names |
| `scripts/session_analytics/judge/runner.py` | The judge's claim row |
| `scripts/session_analytics/relational/store.py` | Deleted with the session's judge labels |
| `scripts/session_analytics/judge/human_labels.py` | Sample columns; import (FR-8 to FR-11) |
| `scripts/session_analytics/judge/agreement.py` | The two labels in `labels`; `completion_claims` |
| `scripts/session_analytics/tests/test_completion_claim_labels.py` | New: the tests below |
| `scripts/session_analytics/tests/test_agent_steps.py`, `tests/test_auto_build_source.py` | The two places that pin schema version 15 |
| `studio/lib/api.ts`, `studio/components/JudgeQuality.tsx`, `studio/scripts/states-check.mjs` | Type, line, check |
| `docs/session-analytics-cookbook.md`, `scripts/session_analytics/README.md`, `CHANGELOG.md` | FR-17, FR-18 |

Not changed: the three judge backends, `export.py`, `judge/kpis.py`,
`judge/evaluations.py`, `correlate_labels.py`, `api/dashboard.py`,
`api/server.py` (the agreement route returns what `agreement()` returns),
`cli.py` (it prints the report), `mcp/`, the session page, the snapshot.

## Test strategy

In `test_completion_claim_labels.py`, on temporary SQLite stores, with the
canned judge pattern of `test_judge.py`. No model is called. Every run of the
suite uses a throwaway home directory (see tasks.md).

1. **An older store (SC-1).** Create a store, set its version row back to 15
   and drop the two new tables (the way `test_feedback.py` steps a version
   back), put judge results and human labels in it, dump both tables, open it
   again with `apply_ddl`: version 16, the two tables exist and are empty,
   the dumps are equal.
2. **Rubric and parse (SC-2).** The rubric loads both lists; every name of
   both lists is in the prompt; the eleven earlier key lines, the opening
   paragraph and the closing paragraph of the prompt are asserted verbatim
   from text typed in the test (not read from git history, which a shallow
   checkout lacks). Parse: both keys present; both absent; a string "true";
   a number.
3. **Runner (SC-2, FR-5).** A parsed answer writes both rows; a second run
   with `--overwrite` semantics replaces the claim row; a backend error
   writes no claim row and keeps the earlier one.
4. **Re-ingest (SC-6).**
5. **Import (SC-3, FR-8 to FR-11).** One test per rule: only the two filled
   over existing nine; only some of the nine filled over existing two; a
   wholly blank row; a CSV without the two columns, with a wholly blank row
   in it; a CSV with one of the two columns; a bad cell value with its line
   number; the result counts.
6. **Agreement (SC-4).** A store with a judge run and a labeler built so the
   figures are known by hand (the test states the 2×2 table in a comment);
   the nine labels' entries equal those of the same store without claim
   rows; a turn with only a human claim row is paired.
7. **The estimate and the line (SC-5).** Each condition of FR-15 failing
   alone, and together; two judge runs; two people; the three example lines
   of FR-16 exactly; `rate` null whenever the line starts "no estimate".
8. **Commands (SC-8).** Each command line of the new cookbook section is
   read from the document and parsed by the CLI's argument parser.
9. **Studio (SC-7).** The states check renders the card with an estimate
   (the line is in the markup) and without one (the line is in the markup,
   and the markup holds no percent sign that the estimate report did not
   have elsewhere). A report without `completion_claims` is not a case: the
   API and the Studio ship together.

`test.command` is the one part 1 uses: the Session Analytics suite with a
throwaway home, the states check, the Studio build, the two document gates.

## Risks

- **The instrument is weak, and that is not hidden.** Five hundred
  characters of each turn, the next reply only. The cookbook says so before
  the commands. A reader who skips it still gets a line that calls itself an
  estimate and names its agreement.
- **The prompt changes for every future judge run**, also for the nine
  labels. The old lines are byte-equal, but a model may answer them
  differently with two more keys asked. The procedure uses a named run, and
  the documents recommend one for any comparison across this change.
- **Thresholds withhold the rate often.** Pairs for the second label come
  only from user turns that follow a claim. That is the honest outcome of a
  small sample; decision 5 records the sampling option that was not built.
- **`turns_shared` and the two labels.** A person who types only the two
  labels for a turn has no `human_label` row, so `turns_shared` does not
  count it while the label's `n` does. FR-12 keeps `turns_shared` as it is;
  the card's "turns labelled by both" line can read lower than an `n`. The
  README says so.
- **Schema version pins.** Two tests assert 15. The CHANGELOG block of the
  record contract and its test say "schema 15" about that feature and stay.
- **Formatter.** Editing `.ts`, `.tsx`, `.mjs` or `.json` may rewrite
  unrelated lines; the rubric file's prompt is one long JSON string and must
  change only by the two inserted lines.
