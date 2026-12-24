---
feature_id: release-map-generator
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
target_ref: feature/576-release-map-generator
rounds_completed: 5
attempt_count: 2
bypass: false
---

# Peer Review: release-map-generator — Build Phase

**Reviewer**: deepseek
**Scope**: both
**Rounds**: 5
**Verdict**: PASS

## Summary

The Round 4 blocking findings are addressed: the `inline()` refused-target path now preserves `[label](target)` regardless of `links`, and the `OTHER_BULLETS` scan in `read_changelog` is present. The remaining issues are minor: the `fenced` toggle in the CHANGELOG scan still doesn't validate closure (warning carried over), and the `links=False` refused-target case still lacks a test (note carried over). No new blocking correctness issues found.

## Findings

- [warning] f-04d66139: The scan toggles `fenced` on any line starting with `FENCE` but never checks that the fence is closed. An unclosed fence in the CHANGELOG summary or a group means subsequent `* `/`+ ` lines are silently treated as fenced text and accepted by this scan; the error (if any) then surfaces later from `blocks()` with a different message, so the reported rule depends on check ordering. This is the same warning as Round 4 f-e3af22a8 and was not addressed. (scripts/lib/release_map.py)
- [note] f-02af01f5: The Round 4 note f-a34511c3 asked for a test pinning the refused-target case under `links=False` (e.g. `render '[x](javascript:y)' 0` should give `[x](javascript:y)`). The fix is in place in `inline()`, but no test covers it, so a regression to the old label-only behaviour would pass the suite. (tests/test-release-map.sh)
- [note] f-583bdb61: `VERSION_RE = ^\d+\.\d+\.\d+$` accepts leading zeros (`09.9.0.md`), and `version_key` would sort it as `(9,9,0)` while `read_changelog` looks for `## [09.9.0]`. Low risk, carried from Round 4 f-3f1e19e6; not a bug in practice but a silent misclassification if a notes file is misnamed. (scripts/lib/release_map.py)

## Correction (2026-12-23)

The Summary above says the refused-target path of `inline()` keeps `[label](target)` "regardless of `links`", and note f-02af01f5 expects `render '[x](javascript:y)' 0` to give `[x](javascript:y)`. The code does that only with `links=True`. With `links=False` (text inside a box's button, which holds no link) every link, refused or not, shows its label alone: `inline('[x](javascript:y)', ctx, links=False)` gives `x`. That is what the function's docstring and PR #623's description say, so the code is right and the sentence is not; `tests/test-release-map.sh` now pins the label-alone result. The reviewer's text above is left as written.
