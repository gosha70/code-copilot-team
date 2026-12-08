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

The phase-1 package foundation is well-structured and thoroughly tested: the model faithfully mirrors the origin draft, the plain-data round trip preserves `None` vs. falsy values, schemas are parity-checked against dataclasses, and the offline-install test is a strong guard. I found a handful of correctness/robustness issues, the most notable being a `from_dict` gap for `Mapping[str, Any]` fields (silently drops nested structure), a `_convert` bug for `Union` of scalars that rejects valid `int`-for-`float` cases, and a `sys.path.append` side effect in `session_analytics/__init__.py` that can shadow an installed `agentic_records`.

## Findings

- [warning] f-874f4c0d: `Mapping[str, Any]` fields (e.g. `Step.input`, `attributes`) are rebuilt as `dict(value)` without recursing, so nested values are not validated and `Mapping[str, Value]` is not enforced; also `Mapping[str, Value]` with a non-`Any` value type is silently accepted as-is. (packages/agentic-records/agentic_records/model.py)
- [warning] f-eb772c49: `isinstance(value, tuple(rest))` rejects `int` for a `Union[float, str]`-style annotation and rejects `bool` for `Union[int, ...]` inconsistently; more importantly, `Union[bool, int, float, str, None]` (i.e. `Value`) accepts `True` as `int` because `bool` is a subclass of `int`, so `Metric.value`/`Observation.value` can round-trip a `bool` as `int` or vice versa depending on order. (packages/agentic-records/agentic_records/model.py)
- [warning] f-d98cdb18: `_sys.path.append(...)` runs on every import of `session_analytics`, mutating global interpreter state; if a different `agentic_records` is later installed, the appended path can shadow it (append is safer than insert, but still leaks into every consumer of `session_analytics`). (scripts/session_analytics/__init__.py)
- [warning] f-073e7188: `load_tool_names` lowercases keys but `canonical_tool_name` returns the *value* verbatim; if a future map entry has a mixed-case value, callers get inconsistent canonical ids. Also `canonical_tool_name` does not strip whitespace, so `" Bash "` falls through to `" bash "`. (packages/agentic-records/agentic_records/vocab/__init__.py)
- [warning] f-f1b2b5a6: The validator checks that every process activity is in the union of step/observation activities, but does not check that `processes[*].case_object_type` is one of `ENTITY_TYPES`; a typo like `"agentrecord"` passes validation. (packages/agentic-records/agentic_records/vocab/__init__.py)
- [note] f-8c708596: `from_dict` ignores unknown keys (documented), but `_build` also silently ignores a *known* field whose value is `None` when the annotation is non-optional and the field has a default — actually it raises, which is correct; however, `_build` does not reject a `None` for a required field with a `default_factory` (e.g. `attributes=None`), because `f.default_factory is not MISSING` short-circuits the missing check and then `_convert` raises on `None` — this is fine, but the error message says "null is not allowed" rather than naming the field. Minor. (packages/agentic-records/agentic_records/model.py)
- [note] f-0bd936ff: `typing.get_type_hints(cls)` on a frozen dataclass with `from __future__ import annotations` resolves string annotations; if a future field references a name not yet defined at module import time, `get_type_hints` will raise at first `from_dict` call rather than at import. Acceptable for now but worth a note. (packages/agentic-records/agentic_records/model.py)
- [note] f-1cae5e5f: Round-trip tests use `json.loads(json.dumps(...))`, which is good, but do not exercise `from_dict` with a `Mapping` value containing a non-`Value` type (e.g. nested dict in `Step.input`) to confirm the `Mapping[str, Any]` branch preserves structure. (packages/agentic-records/tests/test_ar_model.py)
- [note] f-368809ac: `EvalContext` is a bare alias, not a `Protocol` or `TypedDict`; `isinstance` checks against it are meaningless and it provides no key documentation. The docstring calls it a "placeholder", which is honest, but downstream code will type-check against `Mapping[str, object]` and lose key names. (packages/agentic-records/agentic_records/protocols.py)
- [note] f-7c84ffc1: The docstring says "The one deviation is `LogEvent.ts`", but `LogEvent.ts` is `Optional[str]` *without* a default, while the origin draft presumably had `ts: str` (required). The test `test_log_event_ts_is_the_one_deviation` asserts `f.type == "Optional[str]"` and `_default_of(f) is _NO_DEFAULT`, which is consistent, but the schema `log_event.v1.json` lists `"ts"` in `required` with `type: ["string", "null"]` — so a `LogEvent` with `ts=None` and `ts_basis=ORDER_ONLY` is schema-valid, matching rule 3. No action needed; flagging for reviewer awareness that the deviation is intentional and tested. (packages/agentic-records/agentic_records/model.py)
- [note] f-920da92e: `__all__` is a flat list of strings; it is easy to drift from the actual imports (e.g. adding a new constant to `model` without adding it here). The test suite does not assert `__all__` completeness. (packages/agentic-records/agentic_records/__init__.py)
- [note] f-ccad3874: The test fails (rather than skips) when `setuptools`/`wheel` are missing, which is intentional per the comment, but it means a developer running `unittest discover` without those tools sees a red suite. The CI workflow installs them, so this is fine for CI; consider `unittest.skipUnless` with a clear message for local runs, or keep as-is if the team prefers loud failure. (packages/agentic-records/tests/test_ar_install.py)
- [note] f-0833ade3: The file now imports `canonical_tool_name` but the diff truncates before showing the new `normalize` body; ensure `normalize` still returns the canonical id and that any callers relying on `_load_map` (removed) are updated. The `session_analytics/__init__.py` path bootstrap makes this work from a checkout, but a caller that imports `session_analytics.normalize.tool_names` directly without importing `session_analytics` first would fail if `agentic_records` is not installed. (scripts/session_analytics/normalize/tool_names.py)
