---
feature_id: agentic-records
date: 2026-12-07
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

The phase-4 changes add step-based storage (`agent_record`/`agent_step`), a nullable `is_error` to represent unreported tool outcomes, redaction of stored steps with recomputed capabilities, and a schema-15 refusal path for older stores. The design is coherent and well-tested, but there are a few correctness concerns around the `turn_seqs` legacy path, the `_redacted_attributes` handling of non-string values, and the `_step_input` round-trip under `none` mode.

## Findings

- [warning] f-1f18af74: A legacy record's turn step is keyed by `compat.ATTR_ROLE` presence, but the code assumes `compat.ATTR_SEQUENCE_NUM` is always present on such a step. If a legacy step carries `ATTR_ROLE` without `ATTR_SEQUENCE_NUM` (or with a non-int value), this raises `KeyError`/`ValueError` and aborts ingest. The compat layer should guarantee both, but the store should not trust that invariant silently. (scripts/session_analytics/relational/store.py)
- [warning] f-4ce53fd9: Nested string values inside dict/list attributes are not redacted — only top-level string values pass through `redact_text`. A step attribute like `{"detail": {"cmd": "secret"}}` or `{"items": ["secret"]}` would be stored verbatim under `code`/`metadata-only`, violating rule 7. The test only covers a top-level string. (scripts/session_analytics/relational/store.py)
- [warning] f-6e620383: Under `none` mode, `_step_input` writes `json.dumps(step.input, ..., default=str)`. On read-back, `json.loads` will produce a dict whose values may differ from the original (e.g., non-JSON-serializable objects became strings). The round-trip test passes only because inputs are plain dicts. This is acceptable but the asymmetry (write uses `default=str`, read does not) means a caller cannot rely on exact equality for exotic inputs. (scripts/session_analytics/relational/records.py)
- [warning] f-7c4f2e75: `THOUGHT` is in `_TURN_TEXT_STEP_TYPES`, so its text is redacted with `redact_text` (fence-aware). But `THOUGHT` steps are not part of any turn under the Studio rule, and `capabilities_after` under `metadata-only` sets `thinking=False`. The stored thought text is still written (redacted), which is consistent with "store every step", but the capability flag now claims thinking is not available while the (redacted) thought text is present. This is a semantic mismatch worth confirming against the spec. (scripts/session_analytics/relational/store.py)
- [warning] f-55bc2a31: The Postgres query uses `current_schema()` and `table_name = ?`/`column_name = ?`. If the store was created in a non-default schema (search_path differs), `current_schema()` may not match the schema the table lives in, silently returning `None` and skipping the refusal — allowing a NOT NULL `is_error` to persist and later inserts with `None` to fail at runtime. (scripts/session_analytics/relational/db.py)
- [note] f-c476934c: Using `True`/`False`/`None` as dict keys works because `hash(True)==hash(1)` and `hash(False)==hash(0)`, but if `tc.result_is_error` is ever a non-bool truthy value (e.g., `1` from a legacy adapter), `_RESULT_STATUS[1]` hits `True`'s entry — fine — but `_RESULT_STATUS[2]` would `KeyError`. The `RawToolCall.result_is_error` type is `Optional[bool]`, so this is safe today, but a defensive `_RESULT_STATUS.get(tc.result_is_error, C.STATUS_COMPLETED)` would be more robust. (scripts/session_analytics/relational/store.py)
- [note] f-970adabd: The delete-then-insert is not wrapped in a savepoint; if an insert fails mid-way (e.g., a step with a duplicate `seq`), the transaction is left with the record row upserted and steps partially deleted. Since the caller owns the transaction and will presumably roll back, this is acceptable — but the docstring should state that a failure leaves the transaction dirty and the caller must roll back. (scripts/session_analytics/relational/store.py)
- [note] f-25883a4c: `strip_ids = lambda rows: [r[1:] for r in rows]` assumes the surrogate `id` is always the first column. This is true for the current DDL but brittle; a column reorder would silently make the test pass on wrong data. (scripts/session_analytics/tests/test_agent_steps.py)
- [note] f-8d8765fd: The stored record has no `source_files` column, so a loaded record's `source_files` is empty. Any consumer relying on `source_files` after load will see a different record than was ingested. This may be intentional (files are transient), but it should be documented on `load_agent_record`. (scripts/session_analytics/relational/records.py)
- [note] f-9dddcea9: The message says "Session Analytics is unreleased and has no migration" — good — but the `_NULLABLE_COLUMNS` refusal path does not mention that the store may be a *fresh* store created by an older code version in the same process. Minor; the message is adequate. (scripts/session_analytics/relational/db.py)
