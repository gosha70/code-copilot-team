---
feature_id: auto-build-guidance-inbox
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
target_ref: feature/575-auto-build-guidance-inbox
rounds_completed: 2
attempt_count: 1
bypass: false
---

# Peer Review: auto-build-guidance-inbox — Build Phase

**Reviewer**: deepseek
**Scope**: both
**Rounds**: 2
**Verdict**: PASS

## Summary

Round 2 review of the guidance inbox feature. The builder's resolutions to Round 1 findings are largely sound: the `GUIDANCE_GIVEN` dispute is correct (all four `run_session` callers set it immediately before the call, and resetting at the top of `run_session` would break FR-16), the `rm -f "$copy"` orphan fix is in place, and the dedup-scope deferral is a legitimate spec-contract question for the owner. I found one new correctness issue in the declined-line path and one minor robustness concern in the intake loop.

## Findings

- [warning] f-1340bb1e: `run_session` invokes `guidance_declined "$GUIDANCE_GIVEN" "${2:-}"` after dispatch, but `$2` is only the result file for callers that pass it as the second positional arg. The build call `run_session "$prompt" "$result"` and the test-fix call `run_session "$fixp" "$phase_dir/fix-result-tests-$attempt.json"` both pass it, and the review-fix call `run_session "$fixp" "$fixr"` does too — so this is currently safe. However, the max-turns continuation at line ~6436 (`run_session "$prompt" "$result"` again) is fine, but any future caller that omits `$2` will silently skip declined-line capture because `[[ -s "$f" ]]` fails on an empty path. Consider making the result file an explicit named parameter or asserting `$2` is non-empty when `GUIDANCE_GIVEN` is set. (scripts/auto-build-loop.sh)
- [warning] f-dd987e00: The intake loop reads `names` via `while IFS= read -r name; do ... done <<< "$names"`. Inside the loop, `state_set` is called and `k`/`accepted` are incremented. If `state_set` fails on a note, the code does `continue` after `rm -f "$copy"`, but `k` is not incremented — so the next note reuses the same `k` and overwrites the ledger copy path `$gdir/$k.md` that was just removed. This is benign (the copy was removed), but if the `rm -f "$copy"` itself fails silently (` (scripts/auto-build-loop.sh)
- [note] f-532d786b: `rg_block` checks `[[ ! -f "$copy"  (scripts/lib/run-guidance.sh)
- [note] f-c537be52: The dedup check `any((.guidance.notes // [])[]; .name == $nm and .sha256 == $s)` matches across all phases, not just the current phase. As the builder noted, this matches FR-10's wording. The crash-between-record-and-remove case is handled correctly by the `cmp -s` removal after recording. No defect; confirming the builder's deferral is reasonable. (scripts/auto-build-loop.sh)
- [note] f-0c437d24: The tamper test overwrites `.cct/auto-build/demo-feat/guidance/1.md` from within the build session scriptlet, then asserts the review context withholds it. This correctly exercises the hash-mismatch path. The test relies on the build session running before the review context is written, which is the actual driver order. Sound. (tests/test-auto-build-loop.sh)
