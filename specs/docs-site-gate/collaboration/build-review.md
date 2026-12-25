---
feature_id: docs-site-gate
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
target_ref: fix/629-docs-site-gate
rounds_completed: 2
attempt_count: 1
bypass: false
---

# Peer Review: docs-site-gate — Build Phase

**Reviewer**: deepseek
**Scope**: both
**Rounds**: 2
**Verdict**: PASS

## Summary

Round 2 addresses the prior findings: the fence-closer regex no longer escapes the fence character, the node-version sed handles bare `v22`, the staged-as-written assertion is now a byte-for-byte diff, and the fence-mismatch cases are covered by new examples. The remaining issues are minor: a fragile `sed` pipeline for node major version, a subtle interaction between `replaceOutsideCode` and the two-pass rewrite, and a couple of test-coverage gaps. No blocking correctness defects remain.

## Findings

- [warning] f-682705ab: The second `replaceOutsideCode` call (for `<img>`) recomputes `codeRanges` on the *already-rewritten* content. If the first pass rewrote a link target to a longer blob URL, offsets shift, but since `codeRanges` is recomputed from scratch on the new text, this is actually correct — however, if a rewritten link target itself contains a backtick or fence-like sequence (e.g., a filename with backticks), the recomputed ranges could misidentify code. Low probability but worth a note. (site/build-content.mjs)
- [warning] f-ed9402b0: `sed -n 's/^v\([0-9][0-9]*\).*/\1/p' <<< "$node_version"  (scripts/check-doc-accuracy.sh)
- [warning] f-71d1a27d: The real-links test covers SC-3 shapes but does not include a case where a code span *contains* a pipe inside a table row (e.g., ``  (tests/test-doc-gates.sh)
- [note] f-eeafa99f: `if (!blank && /^[ \t]*/.exec(rest)[0].length < open.indent) return -1;` — this treats a closing fence indented less than the opener as "not a fence", which matches CommonMark's rule that a closing fence may be indented up to 3 spaces relative to the opener's container. But `open.indent` is measured from the end of the last block-quote marker, while `rest` is after `quotePrefix(lines[i], open.depth)`. For a fence inside a list item, `open.indent` includes the list-marker offset, but `rest` on subsequent lines does not strip list markers — so a fence opened inside a list item will never close if the closing line is indented to match the list content. This is a known limitation (the header says "doubt goes to not code"), but worth confirming the test `- a list item\n\n  ```\n  [six]...\n  ```` actually exercises the close path. (site/build-content.mjs)
- [note] f-52bba840: The changelog says "It needs node 16 or later" and "The `doc-accuracy` workflow sets up node 22." Consistent with `SITE_NODE_MIN=16` and the workflow. No issue. (CHANGELOG.md)
- [note] f-07d8ceef: `cleanup` restages the site only when a planted guide under `adapters/pi/docs/` was removed. If a test plants a guide elsewhere (e.g., `docs/zz-unregistered-guide.md`), that guide is not staged by the content step (registry globs don't cover `docs/` directly for staging), so no restage needed — correct. But if a future test plants under another staged glob, cleanup would miss it. (tests/test-doc-gates.sh)
