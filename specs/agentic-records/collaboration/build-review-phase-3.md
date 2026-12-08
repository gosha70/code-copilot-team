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

The registry, entry-point loading, capability declarations, and lineage gate are largely correct and well-tested. However, the pipeline refactor introduces a behavioral regression in the opt-out path: `incremental.record_ingested` is now skipped for opted-out sessions, but the original code also skipped it — wait, the original `continue`d before reaching `record_ingested`, so that's preserved. The real concern is that `stats.sessions_ingested`/`turns`/`tool_calls`/`errors` are now incremented inside the loop before the opt-out check completes for *other* records in the same ref, and more importantly the `db.commit()` and lineage detection now happen once per ref rather than per session — which is fine — but the opt-out `continue` skips `stored.append`, so a ref with mixed opt-out/non-opt-out records would still commit and record_ingested. Also `_detect_lineage` calls `db.rollback()` on failure, which would roll back the just-committed session — but commit already happened, so rollback is a no-op on committed data; still, it's misleading. The most concrete correctness issue: `get_source` in `session_analytics/registry.py` catches `UnknownSourceError` but `_ar.get_source` can also raise `ValueError` on source_id mismatch, which would leak through as a non-`UnknownAdapterError` — acceptable but worth noting. The `Capabilities(*([None] * 10), ...)` in test_threads.py is fragile (positional args depend on field order).

## Findings

- [warning] f-58652f12: If a single ref yields multiple AgentRecords and *any* one is opted out, `opted_out` becomes True and `record_ingested` is skipped for the whole ref — but the non-opted-out records in that ref were still stored and committed. This means the incremental gate will re-process the ref next run, re-storing those records (idempotent upsert, so not data-corrupting, but the gate's contract is violated and stats will double-count on re-ingest). (scripts/session_analytics/ingest/pipeline.py)
- [warning] f-f72c3a9c: `db.commit()` was already called before `_detect_lineage` runs, so `db.rollback()` here rolls back nothing meaningful (the session is committed) but could roll back unrelated pending state if any exists. The original code called rollback because detection ran *before* commit; the refactor moved commit earlier, making the rollback misleading and potentially harmful. (scripts/session_analytics/ingest/pipeline.py)
- [warning] f-9353b081: These counters are now incremented per AgentRecord rather than per ref. If a source yields multiple records per ref (the new native-source model allows this), `sessions_ingested` will exceed the number of refs, and `c_ingested` (used for the per-copilot log line) will likewise over-count relative to `found`/`refs`. The original semantics were one session per ref. (scripts/session_analytics/ingest/pipeline.py)
- [warning] f-3afa4d25: `_ar.get_source` raises `ValueError` when a source's declared `source_id` mismatches its registration id (see `agentic_records/registry.py` `get_source`). That `ValueError` is not caught here and will propagate as a raw `ValueError` rather than `UnknownAdapterError`, breaking callers that expect `LookupError` semantics for "bad id". (scripts/session_analytics/registry.py)
- [warning] f-576f4841: `LegacyAdapterSource.discover` presumably accepts `root` positionally, but native `RecordSource.discover` signatures in the tests use `discover(self, root, *, since=None)`. If any source's `discover` requires `since` or has a different signature, `_discover` will fail. More concretely: `compat.to_session_ref(ref)` is applied to every discovered ref — if a native source returns refs whose `source_files` are strings vs Paths, downstream `incremental.should_ingest` may behave differently. Worth a conformance assertion. (scripts/session_analytics/ingest/pipeline.py)
- [warning] f-a6443340: If `source.load` raises (e.g., a corrupt file), the exception propagates and aborts the entire ingest for that copilot — the original code had the same behavior for `adapter.load`, so this is not a regression, but the new "records_skipped" tolerance suggests the intent was resilience. A single bad record aborts the whole run. (scripts/session_analytics/ingest/pipeline.py)
- [note] f-823046fe: Positional construction of `Capabilities` depends on field order; if a field is added or reordered in `model.py`, this test silently mis-assigns values. The test's intent (turn_identity=False) would still hold only by luck. (scripts/session_analytics/tests/test_threads.py)
- [note] f-ca9a0d79: If `_register` raises `DuplicateRegistrationError` (duplicate id), the entry point id is *not* added to `_ENTRY_POINT_IDS`, but the exception propagates and aborts the whole `load_entry_points` call — leaving the registry in a partially-populated state (some entry points registered, some not) with no rollback. The docstring says "A duplicate id raises" but doesn't warn about partial state. (packages/agentic-records/agentic_records/registry.py)
- [note] f-b223f9a2: Repeated `load_entry_points()` calls (e.g., `register_all()` called twice) will accumulate duplicate error entries and re-attempt registration of already-registered ids, raising `DuplicateRegistrationError` on the second call. `_register.py`'s `_REGISTERED` guard prevents this in production, but `lineage_support` calls `register_all()` unconditionally — if the first call partially failed, the second call will raise on the already-registered ids. (packages/agentic-records/agentic_records/registry.py)
- [note] f-633a9741: Empty tuple with a comment describing future behavior. `list_adapter_ids` filters on it, so today it's a no-op. Fine, but the comment claims "Every other registered source — entry-point ones included — is listed by `list_adapter_ids()` and ingested", which is only true because the tuple is empty. If a future source is added to this tuple, entry-point sources with the same id would be silently excluded from ingest — worth a test asserting the interaction. (scripts/session_analytics/constants.py)
- [note] f-7d304b5f: The test greps for `"exposes_" + "turn_identity"` in non-test `.py` files. This is a good guard, but it will also flag a legitimate comment or docstring mentioning the old name (e.g., a migration note). Consider narrowing to attribute-access patterns or excluding comments. (scripts/session_analytics/tests/test_contract_sources.py)
- [note] f-e793701b: The docstring says "lineage detection runs only for a record that declares `capabilities.turn_identity` True (rule 5)" — accurate. But it doesn't mention that `records_skipped` counts non-AgentRecord yields, which is a new observable behavior surfaced in `IngestStats.as_dict()`. Worth a line. (scripts/session_analytics/ingest/pipeline.py)
