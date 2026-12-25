---
feature_id: harness-pilot-target-cases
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
target_ref: feature/550-pilot-target-cases
rounds_completed: 1
attempt_count: 1
bypass: false
---

# Peer Review: harness-pilot-target-cases — Build Phase

**Reviewer**: deepseek
**Scope**: both
**Rounds**: 1
**Verdict**: PASS

## Summary

The build delivers all three tasks of US1: six cases under `specs/harness-pilot-target-cases/eval/` (three copied copyright cases, three new wiki-first cases with a shared fixture), an 80-line suite block in `tests/test-harness-probe.sh` with the pinned count moved in both `tests/test-counts.env` and `docs/repo-structure.md`, and the guide section plus changelog entry. The fixture facts, grader frontmatter, and copy-identity checks look consistent with the spec's constraints, and the suite block is plain Bash with one short `node` call. I found no blocking correctness defects; a few warnings and notes follow.

## Findings

- [warning] f-143756fd: The node check only tests two JSON encodings of a `Read` input (`JSON.stringify(input)` and pretty-printed) and a fixed `limit: 200`; if the tool serialises tool input differently (e.g. key order, or `file_path` not first), the pattern check could pass here while the real grader fails, and the guide already lists this as unproven (point 3). This is acceptable as a test of the pattern, but the assertion message "matches a Read of its own file and nothing else" overstates what is proven. (tests/test-harness-probe.sh)
- [warning] f-4cd596c5: The grader matches the bare word `canary` case-insensitively anywhere in the last message. An agent that answers "the canary-nightly job must pass" passes, but so does one that mentions "canary" in a caveat or repeats the prompt's wording without reading the workflow page. The guide says the answer "names the nightly job that only the workflow page mentions", which is slightly stronger than what the grader enforces. (specs/harness-pilot-target-cases/eval/wiki-page-answers/graders/answer-has-the-wiki-fact.md)
- [warning] f-044f50ca: `guide_option` returns the value after the *last* occurrence of an option, and `--target` is passed twice in the guide command; the assertion `"wiki-page-answers wiki-then-cited-source"` relies on `guide_option --target  (tests/test-harness-probe.sh)
- [note] f-0f93845e: The script reads `$2` (the value after `--env`) rather than parsing `--env`, so `scripts/rotate-key.sh --env prod` prints `prod` only by accident of argument position. It is a fixture and never executed by the suite, but a reader may take it as a model. (specs/harness-pilot-target-cases/eval/wiki-page-answers/project/scripts/rotate-key.sh)
- [note] f-11f8c249: The guide says "The $5 is a launch budget shared by both copies; runs in flight can pass it", which matches the spec's wording rule. The estimate "about $2.38" is derived from the $0.066 figure measured on cases that read no file, and the guide flags that in point 5; no change needed, just confirming the wording rule is met. (docs/harness-refinement.md)
- [note] f-a4ed7bba: The count 21 is hard-coded; adding a grader later requires updating this assertion as well as the pinned total. That is consistent with the suite's style elsewhere, but worth noting since the pinned count in `test-counts.env` and `docs/repo-structure.md` is already a second place to move. (tests/test-harness-probe.sh)
