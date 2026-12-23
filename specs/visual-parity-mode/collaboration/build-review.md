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
rounds_completed: 1
attempt_count: 1
bypass: false
---

# Peer Review: visual-parity-mode — Build Phase

**Reviewer**: deepseek
**Scope**: both
**Rounds**: 1
**Verdict**: PASS

## Summary

The diff builds all five US3 tasks: the skill's Parity mode section, the agent critic's parity steps and output row, the harness template docs and team-review command, the regenerated adapter copies, and the auto-build doc plus CHANGELOG entry. The generated copies are byte-identical to `shared/skills/visual-review/SKILL.md` and the agent copies match `claude_code/.claude/agents/visual-reviewer.md`, so task 11's regeneration is consistent. The main correctness concern is that the skill and agent prose describe harness behaviour (validation order, `sizeMismatch`, `parity/` emptying, `CCT_VISUAL_REQUEST` ignoring the variables, the six-image cap) that must match `src/parity.ts` and `src/runner.ts`; the checkpoint's "variables checked against `runner.ts` by name" is not evidenced in the diff, and one documented claim — that a run failing a gate "compares nothing" — is worth verifying against the runner's actual ordering.

## Findings

- [warning] f-3bb99dfe: The skill states "A run that fails a gate compares nothing," but the loop diagram places the pixel diff after the a11y gate and screenshots and the structural score after the critic; if the runner exits on a gate failure before parity, this is accurate, but if parity runs before the critic's gate verdict the sentence is wrong. Verify against `src/runner.ts` ordering. (shared/skills/visual-review/SKILL.md)
- [warning] f-38a4ce38: The skill asserts `parity/` is emptied at the start of every run and that `sizeMismatch` is reported, and the agent file asserts `parity` appears in `critique-request.json` with `judged: true` entries and a `parity.threshold` field. None of these field names or behaviours are exercised by any test in this diff; the checkpoint's "variables checked against `runner.ts` by name" is not shown. (shared/skills/visual-review/SKILL.md)
- [warning] f-053438eb: The agent is told to read `parity` from `critique-request.json` and score each `judged: true` comparison, but the skill says the runner critic also sends the reference image in its paid vision call. If the agent critic is the one running (no API key path), the `parity` array may be absent or `unjudged`; the agent text does not say what to do when `parity` is missing entirely (as opposed to present-but-unjudged). (claude_code/.claude/agents/visual-reviewer.md)
- [warning] f-8d9f369a: PROJECT.md says `PARITY_THRESHOLD` is "Read only when `REFERENCE_DIR` is set," but the skill says the run stops when `PARITY_THRESHOLD` is not a whole number 0–100 — without qualifying that this validation only applies when `REFERENCE_DIR` is set. A reader setting `PARITY_THRESHOLD=abc` with parity off could expect a stop that does not happen, or vice versa. (shared/templates/ui-harness/PROJECT.md)
- [note] f-7160f7f4: The skill claims "the other screenshots fill what is left of the limit of six, and diff images are never sent." This is a precise contract on the runner critic's image budget; if `src/runner.ts` uses a different cap or sends diff images, the skill misleads the critic about what it will receive. (shared/skills/visual-review/SKILL.md)
- [note] f-ee8449d2: The entry says "the critic scores structural parity ... and a route below `PARITY_THRESHOLD` (default 80) fails" but omits that `unjudged` also fails and that the pixel score never gates — both are load-bearing behaviours a user relying on the changelog would miss. (CHANGELOG.md)
- [note] f-edee7d6e: The added sentence is a single very long line appended to an already long bullet; it is correct but hard to scan and duplicates the skill's parity paragraph almost verbatim, creating a second place to keep in sync. (shared/templates/ui-harness/commands/team-review.md)
