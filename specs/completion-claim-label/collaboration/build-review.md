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

The diff covers all seven tasks of US2 (8–14): the `completion_claims` type on the agreement report, the line under the Judge quality card, the states-check coverage for both the estimate and the withheld-rate cases, the cookbook section 7.1, the command-parsing test, the README tables/schema note, and the CHANGELOG entry. The implementation is consistent with the spec's constraints (no percentage computed in the card, no example figure in the cookbook, no literal Markdown link example, `[Unreleased]` entry names #649 without a closing verb). I found no blocking correctness defects; a few warnings and notes follow.

## Findings

- [warning] f-4d14afaa: The new guard suppresses the "share no turns" message only when *every* label has `n === 0`. If a person filled only one of the two claim labels (e.g. `follows_completion_claim` has `n > 0` but `completion_claim_contradicted` has `n === 0`), the guard is false and the table renders — which is correct — but if the person filled *neither* claim label and only the nine are zero, the message still shows, which is also correct. However, the guard does not consider `report.completion_claims.claims`/`decided`: a report where the judge decided claims but the person typed nothing has `labels.every(n===0)` true and `turns_shared === 0`, so the "share no turns" message hides the `completion_claims.line` that would say "no estimate: … 0 pairs". Consider also checking `report.completion_claims.decided === 0` or always rendering the line when `turns_shared === 0` and the line is non-empty. (studio/components/JudgeQuality.tsx)
- [warning] f-3b7b9a3a: The assertion hard-codes the table's percentages as `"90% 100% 80% 95%"` and the line's as `13.5%`. This is brittle: any change to the fixture's `labels` array (order, count, or values) or to the line's formatting (e.g. rounding) will fail the check for reasons unrelated to the feature. It also does not verify that the percentage comes *only* from the line — a stray `%` elsewhere in the card would be caught, but a change in the line's own text would not be distinguished from a card-computed percentage. (studio/scripts/states-check.mjs)
- [note] f-2d17f1cc: The test asserts `len(commands) == section.count(self.PROGRAM)`, which catches a command not on its own line, but it does not assert that the four commands are in the order the prose describes (judge → sample → import → agreement). A reordering that still parses would pass. It also does not check that the `--limit` and `--n` values are present, though the spec only requires the commands to parse (SC-8). (scripts/session_analytics/tests/test_completion_claim_labels.py)
- [note] f-9d851464: The paragraph says "The line says how many pairs there are; the answer is a larger sample, imported under the same labeler name." This is accurate, but it does not mention that a larger sample must be drawn with `--only-labelled-by rubric:<run>` again and that re-importing under the same labeler name will *replace* the earlier answers for turns present in both CSVs (per the README's "deletes a person's answers for a turn only when every label cell of its row is blank"). A reader who re-samples a superset and imports under the same name is fine, but one who imports a *different* sample under the same name will lose the earlier turns' answers. (docs/session-analytics-cookbook.md)
- [note] f-32659685: The entry says "Below 20 decided claims, or 20 pairs for either label, no rate is given." This matches the README and the spec's `min_pairs`. It also says "The judge's prompt asks for two more keys, so use a named run for a comparison across this change." This is consistent with the cookbook and README. No issue; noted for completeness that the entry correctly avoids a closing verb before #649 and gives no example figure. (CHANGELOG.md)
- [note] f-5b8a1378: The interface types `claims`, `decided`, `contradicted` as `number  (studio/lib/api.ts)
