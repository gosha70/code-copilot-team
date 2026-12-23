---
feature_id: visual-parity-mode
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
target_ref: feature/572-visual-parity-mode
rounds_completed: 2
attempt_count: 1
bypass: false
---

# Peer Review: visual-parity-mode — Build Phase

**Reviewer**: deepseek
**Scope**: both
**Rounds**: 2
**Verdict**: PASS

## Summary

The diff implements US2 (tasks 5–7) of the visual-parity-mode feature: `REFERENCE_DIR`/`PARITY_THRESHOLD` config with FR-4 refusals and FR-5 warning, parity comparisons and diff images after the gates, `critique-request.json` parity block, the vision request with image budget and prompt, `parity` on every artifact after the comparison step, the stub browser's `STUB_SHOT_PNG` copy, and the end-to-end tests with the updated assertion count. The Round 1 blocking findings were disputed/not-applicable with sound reasoning that holds up against the code, and the new code is correct on the paths I traced. I found no blocking issues; a few warnings and notes remain.

## Findings

- [warning] f-619b5ca8: The duplicate reference-name check only compares `referenceName(route, widths[0])`. Two routes that collide at a different breakpoint (e.g. `/a-b` and `/a_b` at 1440 but not at 375, or vice versa) would not be refused, and the later `expected`/`present` lookup would silently map one reference file to two routes, with `compareWithReferences` finding the same screenshot for both and the second comparison overwriting the first's diff image. The check should run over every `(route, width)` pair, not just `widths[0]`. (shared/templates/ui-harness/harness/src/runner.ts)
- [warning] f-7d47b23c: The diff file name is `${label}.diff.png` where `label = shotLabel(ref.route, ref.width)`. If two routes collide in `shotLabel` (the `\W+` → `_` mapping, e.g. `/a-b` and `/a_b` both → `a_b`), the second comparison overwrites the first's diff image and the artifact's `diff` path for the first comparison points at the second's pixels. The FR-4 duplicate-name check uses `referenceName`, which keeps case and may not collide the same way as `shotLabel`. (shared/templates/ui-harness/harness/src/runner.ts)
- [warning] f-6396acb4: The builder's dispute of f-51192cc2 is correct per FR-14 (screenshots counted, not every image), and `sent` is the set of distinct screenshot paths. However, `sent.size` can exceed `MAX_CRITIC_AFTER_IMAGES` when there are more than six judged comparisons (the seven-judged test sends 14 images), and `Math.max(0, ...)` correctly clamps to 0. This is fine, but the `sent` set includes `paired` (AFTER images) and `judged` screenshots; if a judged screenshot is also in `paired`, it is counted once, which is correct. No change needed — noting for the record that the arithmetic is sound. (shared/templates/ui-harness/harness/src/runner.ts)
- [note] f-4d0f2e48: `unjudgedParity(parity, reason)` returns `undefined` if `parity` is undefined, so the `parity` key is omitted from the artifact when parity is off. This matches FR-2 (today's keys only). Correct. (shared/templates/ui-harness/harness/src/runner.ts)
- [note] f-61d1bdfc: The vision stub is now killed after the parity e2e tests instead of before section 6. This is required because the parity tests use the vision stub. The `run_parity` helper relies on the stub being alive; if any test in section 6c fails before the kill, the stub leaks until the script exits. Acceptable for a test script, but a `trap` would be more robust. (tests/test-ui-harness.sh)
- [note] f-f7fc22f0: The count matches `tests/test-counts.env` (343). Consistent. (docs/repo-structure.md)
