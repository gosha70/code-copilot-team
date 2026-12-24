---
feature_id: increment-spec-artifacts
date: 2026-12-23
status: final
phase: build
mode: review
subject_provider: claude
peer_provider: deepseek
peer_profile: deepseek
runner_fingerprint: ae8dc147cf1264834bab35d116b6ab96b06618f438763cde3a90621d78036dba
verdict: PASS
blocking_findings_open: 0
target_ref: feature/631-increment-spec-artifacts
rounds_completed: 1
attempt_count: 1
bypass: false
---

# Peer Review: increment-spec-artifacts — Build Phase

**Reviewer**: deepseek
**Scope**: both
**Rounds**: 1
**Verdict**: PASS

## Summary

The diff implements all five US1 tasks: increment validation in `validate-spec.sh`, increment origin/staleness checks in `check-origin-alignment.sh`, the new test suite, the CI step, and the extended origin-alignment tests. The implementation is largely faithful to the spec, but there are a few correctness concerns around the `validate_increment` origin check (frontmatter boundary handling), the `BASE_EXEMPT` interaction with the "at least one identifier" check, and the `is_older` behavior when the record is missing for an exempt base with increments.

## Findings

- [warning] f-5261e03e: The origin-presence check uses `sed -n '/^---$/,/^---$/p'` which matches the *first* `---` to the *next* `---`. If the frontmatter contains a `---` inside a block scalar (e.g. an `origin_claim:  (scripts/validate-spec.sh)
- [warning] f-7f2e9183: When the base is `type: internal` and increments exist, `BASE_EXEMPT=1` causes the base's own identifier check to be skipped entirely (line `if [[ "$BASE_EXEMPT" -eq 0 && -z "$ORIGIN_ISSUE" ...`). That is intended for the exemption, but it also means a base with `type: internal` *and* a malformed/partial origin block (e.g. `type: internal` plus a stray `issue:` that is empty) is not validated. More importantly, the exemption path sets `BASE_EXEMPT=1` and falls through to the increment loop, but the base's `ORIGIN_TYPE` is still `internal` — if the increment loop passes and a record exists, the script proceeds to parse the verdict, which is correct. However, if the base is `type: internal` with a *reason* but the increment is missing an origin, exit 5 is correctly returned. The concern is narrower: the base's own origin block is never re-validated for well-formedness once exempted. Confirm this matches FR-11/FR-12 intent; if the spec requires the base's internal block to still be well-formed (reason present), that is checked earlier, so this is likely acceptable — flagging for confirmation. (scripts/check-origin-alignment.sh)
- [warning] f-f0a6d8f4: When the base is exempt (`BASE_EXEMPT=1`) and increments exist but no alignment record is present, the script reaches the "Find latest alignment record" block and exits 4 ("no alignment record found"). Test 13 asserts this. That is consistent with FR-13 ("the exempt base with increments" needs a record). However, the error message for a missing record does not mention that the record is required *because* increments exist — a user with an exempt base will be confused why a record is now required. This is a UX/correctness-of-message issue, not a logic bug. (scripts/check-origin-alignment.sh)
- [note] f-3cd902cc: The glob `"$SPEC_DIR"/s[0-9]*-plan.md` will also match `s2a-plan.md` and `s2-draft-plan.md`; the `[[ "$prefix" =~ ^s[0-9]+$ ]]` guard drops them correctly. But the `case "$name" in *-plan.md)` branch runs before the `*-spec.md` branch, so a file named `s2-spec.md` correctly falls to the `*)` branch. A file named `s2-plan.md` that is actually a directory is skipped by `[[ -f "$f" ]]`. This looks correct; noting for completeness that the `INCREMENTS` string is space-separated and iterated with unquoted `$INCREMENTS` under `set -u` — safe because prefixes are `s[0-9]+`. (scripts/check-origin-alignment.sh)
- [note] f-83426592: `validate_increment` always returns 0 so `set -e` does not abort; `validate_increments` iterates all prefixes. This is correct for "every increment reported" (FR-6). However, `validate_increments` uses `for prefix in $(increment_prefixes "$spec_dir")` — unquoted command substitution splits on whitespace, which is safe because prefixes are `s[0-9]+`. Fine. (scripts/validate-spec.sh)
- [note] f-b0e015cd: The `rule5` helper asserts `[FAIL] c5-$1/s2: $3` — the label format is `$id/$p` where `id` is the directory basename. For `c5-no-origin` the label is `c5-no-origin/s2`, matching. Good. But the `expect_line` uses `grep -qF` on the full output; if a later increment also fails with a similar prefix, the fixed-string match could still pass. Acceptable for these fixtures. (tests/test-validate-spec-increments.sh)
- [note] f-39525859: `increment_prefixes` iterates suffixes `plan spec tasks` and emits prefixes in glob order per suffix, so `s10` may appear before `s2` (lexicographic glob). The spec (FR-6) says "every increment reported" but does not mandate numeric order. Tests do not assert order. Acceptable, but if deterministic numeric ordering is desired, sort numerically. (scripts/validate-spec.sh)
- [note] f-deb080b8: The usage text now mentions increment files and the exit-5 condition for an `s<N>-spec.md` without its plan. Matches task 4's "the header comment and the usage text". Good. (scripts/check-origin-alignment.sh)
