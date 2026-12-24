---
feature_id: review-followups-623-627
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
target_ref: fix/release-map-review-view-followups
rounds_completed: 1
attempt_count: 1
bypass: false
---

# Peer Review: review-followups-623-627 — Build Phase

**Reviewer**: deepseek
**Scope**: both
**Rounds**: 1
**Verdict**: PASS

## Summary

The diff implements all five US1 tasks: `split_headings` now takes the path and raises on an unclosed fence at the opening fence's line, `read_changelog` refuses a second `### Highlights` or upgrade notes group, the tests cover the refusal cases plus the `links=False` pin and the corrected `git status` assertion, and the docs/CHANGELOG/collaboration correction are in place. The core logic is correct and the error messages match the spec. One correctness concern: the fence-tracking change in `split_headings` treats any line starting with `FENCE` as a toggle, which is unchanged from before, but the new "unclosed" detection now depends on that toggle being balanced — a fence line inside an already-open block (e.g. a longer fence or a line starting with ```` ``` ```` as content) would close it early and mask the unclosed error. This is a pre-existing limitation, not a regression, so it is a note rather than blocking.

## Findings

- [note] f-65f6bb24: `split_headings` toggles `opened` on any line starting with `FENCE`, so a line inside an open block that itself starts with ```` ``` ```` (e.g. a nested or longer fence, or literal backticks as content) closes the block early and the unclosed-fence error is not raised; the same toggle existed before, but the new error path inherits the limitation. (scripts/lib/release_map.py)
- [note] f-bc88e306: The new unclosed-fence tests hard-code line numbers (26, 52, 18, 84) tied to the fixture's exact layout; any fixture edit will break them with a confusing failure. (tests/test-release-map.sh)
- [note] f-f286a676: The duplicate `### Highlights` check uses `out["highlights"] is not None`, which is correct, but the upgrade check uses `out["upgrade"] is not None` and the error message says "the section already has upgrade notes" — consistent with FR-2. No issue; noting the asymmetry in message wording between the two errors is intentional per spec. (scripts/lib/release_map.py)
