---
feature_id: driver-incomplete-and-manual-commit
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
target_ref: fix/629-driver-incomplete-and-manual-commit
rounds_completed: 1
attempt_count: 1
bypass: false
---

# Peer Review: driver-incomplete-and-manual-commit — Build Phase

**Reviewer**: deepseek
**Scope**: both
**Rounds**: 1
**Verdict**: PASS

## Summary

The diff implements US1 of the driver-incomplete-and-manual-commit feature: an `AUTO-BUILD-INCOMPLETE:` line plus failing tests now stops the phase as `incomplete_phase` before any test-fix session, and `--resume` takes work committed by hand as the phase's commit when it covers every file of the uncut task rows, has no merge since the phase start, and passes tests. The implementation is careful and well-documented, with matching tests for SC-1 through SC-12 and the pinned assertion count updated in both places. I found one correctness concern in the resume path's interaction with the `test_failure`/`git_anomaly` branch and one minor ordering issue in the `hand_commits` recording.

## Findings

- [warning] f-812cf2c4: In the `test_failure`/`git_anomaly` resume branch, `resume_hand_work` is called with `"$probe_log"` as the third argument, which is the log of the probe test run that already passed (the branch only reaches here after `run_tests` succeeded). That is correct for skipping a second test run, but the `probe_log` is then copied to `test-by-hand-<esc>.log` and recorded as the phase's `test_log`. If the probe run was against a different tree state than HEAD (e.g., the probe ran before a commit by hand was made in the same resume), the recorded log would not match the taken commit. Verify that `probe_log` is always produced after the hand commits exist on HEAD in this branch; if not, re-run tests inside `resume_hand_work` when the log's provenance is uncertain. (scripts/auto-build-loop.sh)
- [note] f-dca7003d: When the build session's own phase commit succeeds after commits by hand, `hand_commits_since "$base_ref"` is called after `driver_commit` has already created the phase commit. `is_session_commit` excludes driver commits by subject `[auto-build]`, so the phase commit itself is correctly excluded, but any commit by hand that happens to carry `[auto-build]` in its subject would also be excluded. This matches the documented rule ("A commit whose subject carries `[auto-build]` ... is never a commit by hand"), so it is consistent — noting only that the ordering means the phase commit is in the range being scanned and relies on the subject filter. (scripts/auto-build-loop.sh)
- [note] f-146834fc: The SC-12 scenario deletes the ledger directory and re-runs with `--start-phase 1` to simulate an earlier attempt's commits being outside the review diff. This exercises the `since-base` path of `phase_task_gaps` correctly, but the test does not assert that the earlier attempt's commits are actually excluded from the review diff (only that the small hand commit is not the whole phase). Consider adding an assertion that the reviewer's request does not contain the earlier attempt's content, to pin the "earlier attempts are not in the review's diff" claim from the docs. (tests/test-auto-build-loop.sh)
- [note] f-468e7140: The reflowed sentence about inbox notes now has an unusually long line ("prompt is composed for it). A note left during a phase, or while the run is stopped, waits for") that breaks the surrounding paragraph's wrapping. Cosmetic only. (docs/auto-build.md)
