---
feature_id: agentic-records
date: 2026-12-08
status: final
phase: build
mode: review
subject_provider: claude
peer_provider: deepseek
peer_profile: deepseek
runner_fingerprint: ae8dc147cf1264834bab35d116b6ab96b06618f438763cde3a90621d78036dba
verdict: PASS
blocking_findings_open: 0
target_ref: feature/583-agentic-records
rounds_completed: 1
attempt_count: 1
bypass: false
---

# Peer Review: agentic-records — Build Phase

**Reviewer**: deepseek
**Scope**: both
**Rounds**: 1
**Verdict**: PASS

## Summary

The changes address prior review findings around atomic ingest, entry-point error handling, redaction of non-scalar attributes, and first-result-wins pairing in `group_turns`. The tests are thorough and the fixes look correct. A few minor concerns remain around the `_FAILURE` caching semantics in `_register.py` and the `_redacted_attribute` behavior for non-string scalars under redaction modes.

## Findings

- [note] f-e3facf56: Caching the exception object and re-raising it on subsequent calls means the traceback will point at the original raise site, which is fine, but the same exception instance is re-raised — if a caller mutates it (e.g., adds notes) or if the exception holds references to large objects, they persist for the process lifetime. Also, `_FAILURE` is only cleared by `unregister_all_for_tests`, so a transient failure (e.g., a plugin temporarily unavailable) permanently poisons the process until reset. (scripts/session_analytics/_register.py)
- [note] f-7ab1e3ff: Under `REDACT_CODE`/`REDACT_METADATA_ONLY`, non-string scalars (int/float/bool) are returned unchanged. That is correct for redaction (no secrets in numbers), but the docstring says "every other non-scalar value through it as its JSON text" — the code also passes through `None` and scalars unchanged, which matches intent. No bug, but the docstring could be clearer that scalars bypass redaction entirely. (scripts/session_analytics/relational/store.py)
- [note] f-2f8ce552: The `DuplicateRegistrationError` re-raise wraps the original with entry-point context, but the `except Exception` clause below it will not catch it (correct — it's re-raised). However, `_ENTRY_POINT_IDS[kind].add(ep.name)` and `registered[kind].append(ep.name)` are now only reached on success, which is correct. One subtlety: if `_register` partially mutates state before raising (e.g., registers then detects duplicate), the registry may be left inconsistent. Worth confirming `_register` is atomic. (packages/agentic-records/agentic_records/registry.py)
- [note] f-d47dad30: The test hard-codes signatures transcribed from the issue. This is good for FR-5, but if the issue text and code drift, the test will fail on the issue side rather than the code side — which is the intent. No action needed, just noting the maintenance cost. (packages/agentic-records/tests/test_ar_protocols.py)
- [note] f-a8508085: Switching from `reversed(list(calls.values()))` to `calls.values()` changes pairing from latest-unfilled to earliest-unfilled. Combined with the `pair[1] is None` guard in `group_turns`, this is consistent. But `calls` is a dict keyed by seq; iteration order is insertion order, which matches seq order only if steps are processed in seq order. If steps arrive out of order, "earliest" means "earliest inserted", not "lowest seq". (packages/agentic-records/agentic_records/compat.py)
- [note] f-462c2dd8: The test reconstructs a v14 store by regex-rewriting DDL. This is brittle if the DDL changes (e.g., column renamed). It also depends on `_column_not_null` being importable/stable. (scripts/session_analytics/tests/test_agent_steps.py)
