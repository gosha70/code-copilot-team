---
feature_id: review-followups-633-634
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
target_ref: fix/spec-restore-increments-followups
rounds_completed: 3
attempt_count: 1
bypass: false
---

# Peer Review: review-followups-633-634 — Build Phase

**Reviewer**: deepseek
**Scope**: both
**Rounds**: 3
**Verdict**: PASS

## Summary

Round 3 review of the review-followups-633-634 build phase. The builder's dispute of the Round 2 blocking finding (f-a6451403) is correct on inspection: the SC-10 loop reuses `$S629_SCRIPT` created at the SC-7/SC-8 block, and the `rm -f "$S629_SCRIPT"` at the end of the SC-10 loop is the first removal after its creation — the earlier `rm -f` calls belong to separate blocks that each create their own script. The remaining Round 2 items were warnings/notes and are appropriately deferred or not-applicable. The diff builds all eight tasks of US1; I found one minor correctness concern in the new `spec_files_owned` helper and one in the `keep_discarded_diff` error path, neither blocking.

## Findings

- [note] f-3157e9ed: `spec_files_owned` runs `git -C "$PROJECT_DIR" ls-tree -z HEAD -- "$SPEC_REL/" 2>/dev/null  (scripts/auto-build-loop.sh)
- [note] f-b991c83e: `keep_discarded_diff` creates `$out` empty under `set -C` and then redirects `git diff ... > "$out"` in the parent shell (not under `set -C`). This is correct: the file exists and is owned by this call, so the redirect truncates it. If `git diff` fails, the file is removed and the caller falls back to "could not be kept". The `-L` check in the loop guards against a dangling symlink at the target name. No issue. (scripts/auto-build-loop.sh)
- [note] f-2bc99ee4: The `absent` message is set when `$rec` is not in the commit's path list AND `$PROJECT_DIR/$rec` does not exist. If the record was missing at commit time but a later step recreated it before this check runs, `absent` would be empty and the journal would not say the record was missing. In practice the check runs immediately after the commit, before any recreation, so this is not reachable in the current flow. Flagged for awareness only. (scripts/auto-build-loop.sh)
- [note] f-86fd6a68: Confirmed the builder's dispute: the SC-10 loop at the end of the "#629" section reuses `$S629_SCRIPT` created in the SC-7/SC-8 block, and the `rm -f "$S629_SCRIPT"` after the SC-10 loop is the first removal after its creation. The earlier `rm -f` calls belong to separate blocks that each create their own script. The Round 2 blocking finding f-a6451403 is resolved as disputed-correct. (tests/test-auto-build-loop.sh)
- [note] f-2997f5c5: The doc's "Known and left alone" paragraph matches the implementation: `git mv plan.md plan2.md` leaves `plan2.md` staged and landing in the phase commit; a session-created increment file is kept and judged by the origin gate. No change required. (docs/auto-build.md)
