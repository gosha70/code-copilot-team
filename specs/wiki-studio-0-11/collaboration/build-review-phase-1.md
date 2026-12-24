---
feature_id: wiki-studio-0-11
date: 2026-12-22
status: final
phase: build
mode: review
subject_provider: claude
peer_provider: deepseek
peer_profile: deepseek
runner_fingerprint: ae8dc147cf1264834bab35d116b6ab96b06618f438763cde3a90621d78036dba
verdict: PASS
blocking_findings_open: 0
target_ref: chore/620-wiki-studio-0.11.0
rounds_completed: 1
attempt_count: 1
bypass: false
---

# Peer Review: wiki-studio-0-11 — Build Phase

**Reviewer**: deepseek
**Scope**: both
**Rounds**: 1
**Verdict**: PASS

## Summary

The diff moves the wiki-studio pin from 0.9.0 to 0.11.0 across the requirements lock, env lib, setup script, CI comment, and both test suites, and rebuilds the schema copy, fixtures, and policy record. The mechanical pin changes look consistent and the schema reconciliation is documented in detail. I could not independently verify the wheel SHA-256, the upstream tag commit, or the PyPI attestation from this review context, and the schema/fingerprint regeneration is only checkable by re-running the suite.

## Findings

- [warning] f-d708f31d: The wheel SHA-256 (`50674a11…`) and the claimed upstream tag commit (`b69e1e31…`) cannot be verified from the diff alone; the task explicitly requires reading the hash, tag commit, and attestation from PyPI and `git ls-remote` and stopping if they differ from spec.md. If any of these were transcribed rather than read, the lock would pin the wrong bytes or misattribute provenance. (scripts/wiki-requirements.txt)
- [warning] f-7ea341de: The new fingerprint `4313b339…` must equal the SHA-256 of the three fingerprinted overrides as shipped in the 0.11.0 wheel. A mismatch would fail `tests/test-wiki-schema.sh` and, worse, silently diverge the project copy from the package if the test is skipped. (tests/fixtures/wiki-schema/fingerprint.txt)
- [warning] f-5a15487c: The patch's line numbers were updated for the 0.11.0 `lint-rules.md`, but the patch must apply cleanly against the installed package's copy. If the context lines drifted, `git apply`/`patch` in the suite will fail or apply at the wrong offset. (tests/fixtures/wiki-schema/retained-delta.patch)
- [note] f-b7169895: The table claims `WIKI_MAINTAINER.md` has "2 hunks, 17 lines only in CCT, 186 only upstream" and that its two category-1 hunks "no longer apply". The diff shows the file was replaced wholesale with upstream text plus a new "Memory tools" section — worth confirming the "Memory tools" section is upstream's, not a CCT addition, since the table classifies the whole file as category 3 (adopted). (knowledge/wiki/schema/POLICY.md)
- [note] f-a43a47ca: The adopted upstream sentence references `docs/knowledge-contract.md`, Findings — a path in the wiki-studio repo, not in CCT. This is upstream text adopted verbatim, so it is correct per the reconciliation policy, but a CCT reader following the link will not find it locally. (knowledge/wiki/schema/lint-rules.md)
- [note] f-1cddbdb2: The suite still builds a `0.8.0` wheel for the "wrong version" case, which is correct (0.8.0 stays per FR-3). Confirm no assertion still expects `0.9.0` anywhere in the two suites — a grep for `0\.9\.0` in `tests/` should return nothing outside historical comments. (tests/test-wiki-setup.sh)
- [note] f-ccd4cb48: Only comments changed; the version comparison logic reads `WIKI_STUDIO_VERSION` from `wiki_env.sh`, so the functional change is in `wiki_env.sh`. This is correct, but confirm no hardcoded `0.9.0` remains in `setup-wiki.sh` outside comments. (scripts/setup-wiki.sh)
