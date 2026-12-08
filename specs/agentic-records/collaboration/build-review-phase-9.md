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

The phase 9 work adds a default projector, process selection, and an OCEL 2.0 JSON sink, plus an `eventlog` CLI command that applies the #487 outbound floor. The design is careful about privacy (no text/input/output in events), determinism (sorted keys, atomic writes), and failure isolation (unreadable rows counted, not fatal). I found a few correctness and design concerns worth addressing before merge, but nothing that blocks the overall approach.

## Findings

- [warning] f-b365a667: When an attribute mixes `integer` and `float`, the declared type is `float`, but integer values are written as-is (Python `int`), so the JSON value is `1` not `1.0`. The test `test_mixed_value_kinds_are_declared_and_written_consistently` only checks the declared type, not that the written value is a float. A strict OCEL consumer validating `type: float` against `1` may reject it. (packages/agentic-records/agentic_records/builtin/ocel.py)
- [warning] f-f9ed39d5: `_kind` raises `ValueError` for non-scalar attribute values (e.g. a dict or list in `event.attributes`). The projector only emits scalars today, but the sink is a public registered sink and a third-party projector could pass a `LogEvent` with a nested attribute, turning a data issue into a hard failure of the whole export. (packages/agentic-records/agentic_records/builtin/ocel.py)
- [warning] f-f35ede0f: When a record's `run_key` matches multiple runs and none holds the record in its agent slots and none shares the record's source, `_resolve_run` returns `None`, so the step events link the run object by `record.source_id` (see `_step_events`). That produces a `run` object id that does not correspond to any actual `Run` in the store, silently creating a phantom object. The test `test_a_record_projected_without_its_run_links_the_run_only_by_key` covers the no-run case but not the ambiguous-multi-run case. (packages/agentic-records/agentic_records/builtin/projector.py)
- [warning] f-6b66126a: The floor check inspects `EventObject.type == ENTITY_STEP` and splits `obj.key` on `STEP_KEY_SEP` to recover the record key. This couples the CLI's privacy filter to the projector's internal id format (`"<source_id>:<native_id>#<seq>"`). If the projector's id scheme changes, the floor silently stops filtering step targets — a privacy regression with no test failure. (scripts/session_analytics/eventlog.py)
- [warning] f-62803a43: `policy.names_project(run_key)` is checked before `load_run`, but the run's `source_id` is not consulted. A benchmark run whose `run_key` is a bare attempt id (not a path) but whose `source_id`/agents reference an opted-out project would still be loaded and projected. The test only covers the path-in-key case. (scripts/session_analytics/eventlog.py)
- [note] f-1aa9d289: `apply_ddl(db)` is called inside the try, but `OutboundPolicy.load` and `_load_items` run before `db.close()`. If `apply_ddl` raises `SchemaMismatch`, the `finally` closes the db — good. But `Database.connect` itself is outside the try, so a connect failure leaves no cleanup needed (fine). No bug, but the `apply_ddl` call is redundant if `ensure_initialized` already ran in the CLI; harmless but worth a comment. (scripts/session_analytics/eventlog.py)
- [note] f-9502b126: The sink raises `ValueError` on duplicate event ids rather than deduplicating or counting. For a large store this is a hard failure on a single bad row. Given the CLI's "one bad row never stops the pass" philosophy, consider whether duplicate ids should be counted and skipped instead. (packages/agentic-records/agentic_records/builtin/ocel.py)
- [note] f-83bcb0c0: As noted above, the test asserts the declared type is `float` but does not assert the written integer value is a float. This is the gap that lets the first finding through. (packages/agentic-records/tests/test_ar_projector.py)
- [note] f-6a460cec: The docstring says "integers and floats together" map to `float`, which is accurate for the declared type but does not state that integer values are written as integers. Clarify the written form. (packages/agentic-records/agentic_records/builtin/ocel.py)
- [note] f-8dbd96f5: `stats: dict = {}` is untyped; the rest of the codebase uses `dict[str, int]`. Minor consistency. (scripts/session_analytics/cli.py)
