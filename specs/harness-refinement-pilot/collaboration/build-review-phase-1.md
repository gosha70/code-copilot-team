---
feature_id: harness-refinement-pilot
date: 2026-12-24
status: final
phase: build
mode: review
subject_provider: claude
peer_provider: deepseek
peer_profile: deepseek
runner_fingerprint: ae8dc147cf1264834bab35d116b6ab96b06618f438763cde3a90621d78036dba
verdict: PASS
blocking_findings_open: 0
target_ref: feature/550-harness-refinement-pilot
rounds_completed: 2
attempt_count: 1
bypass: false
---

# Peer Review: harness-refinement-pilot — Build Phase

**Reviewer**: deepseek
**Scope**: both
**Rounds**: 2
**Verdict**: PASS

## Summary

Round 2 re-review of the harness refinement pilot probe. The Round 1 blocking finding (f-28594082) was disputed by the builder with a coherent argument that the spec's "budget minus what the base reported spending" is satisfied by rounding the base cost up (so the two budgets never exceed the passed budget), and the guide was updated to match; the new tests pin the sub-micro-dollar and zero-cost cases. I checked the remaining code paths for correctness and found no new blocking defects; a few warnings and notes remain.

## Findings

- [warning] f-17449991: The builder's dispute of f-28594082 is defensible, but the tolerance `- 0.001` is applied to `$c * 1000000` before `ceil`. For a cost whose micro-dollar value is an exact integer plus a tiny positive float residue (e.g. `1.19` stored as `1.1900000000000002`), `1.1900000000000002 * 1000000 - 0.001 = 1190000.0000000002 - 0.001 = 1189999.999...`, which `ceil`s to `1190000` — correct. But for a cost like `1.1900004`, `1.1900004 * 1000000 - 0.001 = 1190000.4 - 0.001 = 1190000.399`, `ceil` → `1190001`, so the candidate gets `1.309999`. That matches the new test and the guide. The tolerance is fine for the stated cases, but the comment "with a tolerance for binary noise" is slightly misleading: the tolerance is 0.001 micro-dollars, which is 1000x smaller than the smallest sub-micro-dollar digit the test exercises (`0.4` micro-dollars). A cost with a sub-micro-dollar residue smaller than 0.001 (e.g. `1.1900000004`) would round *down* to `1190000` and hand the candidate `1.31`, exceeding what is left by 0.0000004. Not a practical concern for real `costUsd` values, but the tolerance should be documented as "absorbs float representation noise, not sub-micro-dollar spend". (scripts/harness-probe.sh)
- [warning] f-82228688: The whole-file-rewrite check uses `removed` from `git diff-tree --numstat`, which counts lines removed. For a file with `base_lines` lines, "removes at most half" is checked as `removed * 2 > base_lines`. For an odd `base_lines` (e.g. 9), removing 5 lines gives `10 > 9` → refused, removing 4 gives `8 > 9` false → allowed. That is "at most half" rounded down, which is the conservative reading. Fine. But `base_lines` is computed with `awk 'END { print NR }'` on `git cat-file blob`, which counts a trailing newline as ending the last line — a file with no trailing newline has `NR` equal to the number of lines, a file with a trailing newline also has `NR` equal to the number of lines. Consistent. No defect; noting for the record. (scripts/harness-probe.sh)
- [warning] f-49ee7e46: If `cost_micros_up` returns a value larger than `BUDGET_MICROS` (base spent more than the budget, which the tests exercise with `base-over`), `remaining` is negative. The code then checks `[[ "$remaining" -le 0 ]]` and stops with `partial`, which is correct. But `usd_from_micros` is never called with a negative value because the stop happens first. Good. However, `cost_micros_up` uses `jq -rn --argjson c "$1"` — if `$1` is a very large number (e.g. `1e20`), `jq`'s `ceil` may lose precision. The budget is capped at 9 integer digits (`BUDGET_MAX_INTEGER_DIGITS=9`), so `BUDGET_MICROS` fits in a 64-bit integer, but `base_cost` is not capped. A malicious or buggy stand-in reporting `costUsd: 1e20` would produce a `remaining` that overflows bash arithmetic. Not a real-world concern (the tool reports real costs), but worth a guard. (scripts/harness-probe.sh)
- [note] f-193ec2b6: As noted in Round 1 (f-be81b555), hidden case directories are skipped. The builder's "not-applicable" is reasonable. No change needed. (scripts/harness-probe.sh)
- [note] f-71b31348:  uniq -u  (scripts/harness-probe.sh)
- [note] f-d37476ad: The new sub-micro-dollar test (`1.1900004` → `1.309999`) and zero-cost test (`0` → `2.5`) are present and pin the disputed behavior. The assertion count was updated to 208 in both `tests/test-counts.env` and `docs/repo-structure.md`, and `tests/test-shared-structure.sh` was bumped to 37. Consistent. (tests/test-harness-probe.sh)
- [note] f-2032231a: The guide now says the candidate's budget is "rounded down to the micro-dollar so the two never add up to more than the budget". This matches the code and resolves f-b6ef3e04. The wording "rounded down" is accurate for the candidate's budget (which is `budget - ceil(base_cost)`), though strictly it is the base cost that is rounded up. A reader could misread "rounded down" as applying to the base cost. Minor. (docs/harness-refinement.md)
- [note] f-5b669de8: The Round 1 note f-9cd82087 was fixed with an explicit `if [[ "$rc" -eq 0 ]]; then rc="$EXIT_INCOMPLETE"; fi`. Good. (scripts/harness-probe.sh)
