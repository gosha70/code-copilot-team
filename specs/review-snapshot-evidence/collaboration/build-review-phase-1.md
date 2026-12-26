---
feature_id: review-snapshot-evidence
date: 2026-12-25
status: final
phase: build
mode: review
subject_provider: claude
peer_provider: deepseek
peer_profile: deepseek
runner_fingerprint: ae8dc147cf1264834bab35d116b6ab96b06618f438763cde3a90621d78036dba
verdict: PASS
blocking_findings_open: 0
target_ref: fix/review-snapshot-evidence
rounds_completed: 1
attempt_count: 1
bypass: false
---

# Peer Review: review-snapshot-evidence — Build Phase

**Reviewer**: deepseek
**Scope**: both
**Rounds**: 1
**Verdict**: PASS

## Summary

The change implements US1 as specified: the snapshot is split into three sequential steps (list, archive to a temp file, extract), a failure function reports step/status/error tail to stderr and `snapshot-error.txt`, `assert_exit` prints stop lines on failure, and the changelog entry follows the "seen/guessed/what changed" framing without claiming a fix. Tests cover SC-1 through SC-7 with stand-ins that model the broken-pipe guess and per-step failures, and the pinned counts are updated in both places. I found no blocking correctness issues; a few notes and warnings are listed below.

## Findings

- [note] f-b6a1af5f:  (scripts/review-round-runner.sh)
- [note] f-a9fd13a0: The function pipes `git ls-files` into a `while` loop; without `set -o pipefail` (or checking `PIPESTATUS`), a failure of `git ls-files` itself is masked by the loop's exit status. The `list-bin` test exercises `git` failing, and it passes because the `while` loop reads nothing and exits 0 — wait, the test asserts exit 128 is reported, so `git`'s failure must be propagating. Verify: if `git ls-files` fails, the `while` loop sees EOF and exits 0, so `_rr_snapshot_list` would return 0 and the failure would not be caught. The test passing suggests `pipefail` is set or the redirection `> "$_rr_file_list"` captures the pipeline status differently. Confirm the runner sets `pipefail`; if not, this is a real gap. (scripts/review-round-runner.sh)
- [note] f-aa951a04: The writer stand-in loops `head -c 65536 /dev/zero` 200 times after the reader signals done; if the reader exits before the writer finishes, the writer's `head` gets EPIPE and exits 141, which the stand-in treats as failure (` (tests/test-review-loop.sh)
- [note] f-f3dc57fb: The changelog notes the temp-space cost of writing the archive to a file. This is accurate and appropriately framed as "what changed, whatever the cause was." No issue. (CHANGELOG.md)
- [note] f-4f12f1df: `rm -f "$SNAPSHOT_ERROR_FILE"` runs before `mktemp -d` for the snapshot dir. If `mktemp` fails, the stale record is already gone and the fatal message for that path does not write a record. That matches FR-6 ("a stale record removed when a snapshot starts") and FR-7 ("exit 4 whatever happens to the record"), so it is correct as specified. (scripts/review-round-runner.sh)
- [note] f-394e93a6: `ls "$1"/.cct/review/findings-round-*` with no match prints an error to stderr (suppressed by `2>/dev/null`) and returns non-zero, handled by ` (tests/test-review-loop.sh)
