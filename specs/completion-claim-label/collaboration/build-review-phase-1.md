---
feature_id: completion-claim-label
date: 2026-12-26
status: final
phase: build
mode: review
subject_provider: claude
peer_provider: deepseek
peer_profile: deepseek
runner_fingerprint: ae8dc147cf1264834bab35d116b6ab96b06618f438763cde3a90621d78036dba
verdict: PASS
blocking_findings_open: 0
target_ref: feature/649-completion-claim-label
rounds_completed: 1
attempt_count: 1
bypass: false
---

# Peer Review: completion-claim-label — Build Phase

**Reviewer**: deepseek
**Scope**: both
**Rounds**: 1
**Verdict**: PASS

## Summary

The diff implements all seven tasks of US1: the rubric key and two prompt lines, the `Rubric`/`TurnLabels`/parse plumbing, the two new tables with schema version 16, the judge's claim row write and re-ingest delete, the sample columns and import with blank-row-only withdrawal, the agreement entries and the `completion_claims` estimate with its line, and a thorough test file. The implementation is careful about the "only a blank row deletes a person's labels" rule and about keeping the claim tables out of `_REQUIRED_COLUMNS`/`_NULLABLE_COLUMNS`. I found no blocking correctness defects; a few warnings and notes follow.

## Findings

- [warning] f-43c56344: When both sources are human, `counts` is `{claims: None, decided: None, contradicted: None}` and the `too_few` loop still runs over `follows`/`contradicted`; if either has `n < MIN_PAIRS` the line becomes `no estimate: this compares two people's labels; a judge run is needed; not enough data (...)`, which is fine, but if both have `n >= MIN_PAIRS` and a kappa is None the reason text says "1 distinct answer over the N turns labelled by both" — accurate, but the `decided` check is skipped silently because `judge` is None, so the reason list can omit the missing-judge count entirely. This is consistent with the test `test_two_people_have_no_counts`, so it is intended; flagging only that the `reasons` list ordering (wrong_sources then too_few) is relied on by tests and should be documented as stable. (scripts/session_analytics/judge/agreement.py)
- [warning] f-4dc54fcc: The judge claim query joins `heuristic_label` on `(turn_id, rubric_name)` and filters `h.parse_status = PARSE_OK`, but does not restrict to the latest row per turn — `heuristic_label` has `UNIQUE(turn_id, rubric_name)` so there is at most one row, which is fine; however the join also does not filter `t.role = user`, so a judge claim row on an assistant turn (written by `_write_label` for every parsed turn, including assistant turns where the prompt says null) is read into the agreement pairs. The prompt instructs null on assistant turns, so in practice the value is None and `_compare` skips it, but a judge that returns `false` on an assistant turn would count it as a pair. `_count_claims` does filter `t.role = user`, so the two paths are inconsistent. (scripts/session_analytics/judge/agreement.py)
- [warning] f-d268b653: `has_labels` is true if the CSV has any of the nine bool columns, `sentiment`, or `interaction_quality`; `has_claims` is true if it has either claim column. A CSV with only `session_ref`, `sequence_num`, and one claim column is refused (missing the other claim column) — good. But a CSV with the nine columns and neither claim column is accepted and `has_claims` is False, so a wholly blank row withdraws only `human_label` and leaves `human_claim_label` untouched — this matches the docstring and the test `test_a_csv_from_before_the_two_columns_never_touches_the_claims`. No defect; noting that the `needed` list adds both claim columns whenever either is present, which is the intended "one of the two is refused" behaviour. (scripts/session_analytics/judge/human_labels.py)
- [note] f-9a00f606: When `overwrite` is False and a turn already has a `heuristic_label` row, the runner skips the turn entirely (selection excludes turns with a successful label), so no claim row is written — consistent. When `overwrite=True` and the new answer fails to parse, the early `return` keeps the earlier claim row, which the test `test_a_failed_answer_writes_none_and_keeps_an_earlier_one` pins and which matches the "no answer: an earlier claim row stays" comment. This is a deliberate choice; flagging that the kept claim row is then invisible to agreement (because `h.parse_status != PARSE_OK`), which the test also asserts (`claims == 0`). (scripts/session_analytics/judge/runner.py)
- [note] f-dbcc7abf: The per-label comparison loop was extracted into `_compare` and reused for both bool and claim labels; the `labels` list order is `bool_labels` then `claim_labels`, which `test_api.py` and `test_completion_claim_labels.py` pin at 11 entries. Good refactor. (scripts/session_analytics/judge/agreement.py)
- [note] f-2631a9d4: The test deletes rows from `copilot_turn` and `copilot_session` directly to reset between subtests; with foreign keys enabled this could fail if child rows remain, but the test deletes the claim and label tables first, so it works. It is a little fragile if a new child table is added later. (scripts/session_analytics/tests/test_completion_claim_labels.py)
- [note] f-639b445d: The two comment lines added to the `_comment` array mention `claim_labels` and the two tables; the prompt template change is exactly the two inserted lines between `rework_detected` and `sentiment`, matching the task's "change nothing else" rule. The `git diff` shows only the new key, the comment lines, and the two prompt lines. (scripts/session_analytics/config_data/heuristic-rubric.json)
