---
feature_id: agentic-records
date: 2026-12-09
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

The changes are a large, well-tested hardening pass on the agentic-records feature: fail-closed handling of project-less native sessions, per-session incremental gating for shared files, integer-width widening to BIGINT, surrogate/NUL scrubbing, run guarding, and observation identity preservation across re-stores. The design is coherent and the test coverage is extensive. I found a few correctness and design concerns worth addressing, but nothing that blocks the merge outright.

## Findings

- [warning] f-c345819b: The change-detection guard `new is not old and new != old` skips rebuilding when a field's cleaned value compares equal to the old one but is a different object (e.g. a string that had a surrogate replaced but happens to equal the original after replacement is impossible, but a tuple/list rebuilt with equal contents is skipped). More importantly, `new != old` can raise for values whose `__eq__` is not total (e.g. numpy arrays, or a dataclass field holding a value with a broken `__eq__`), turning a scrub into an exception. Since scrub is the last line of defence against unstorable input, it must never raise. (scripts/session_analytics/ingest/scrub.py)
- [warning] f-ff083097: Cleaning mapping keys can collapse two distinct keys into one (e.g. `"a\ud800"` and `"a\udfff"` both become `"a\ufffd"`), silently dropping a value. For tool input/output this loses data without a count. (scripts/session_analytics/ingest/scrub.py)
- [warning] f-32f8e4cc: The dict comprehension silently drops duplicate identities: if two stored rows share an identity (possible when `_identity_value` returns the shared `("unserialisable",)` marker for two different non-serialisable values), only the last row id survives, and the earlier row is neither deleted nor updated — it is left with a negative ordinal after the `UPDATE ... SET ordinal = -ordinal - 1`, corrupting the run's observation list. (scripts/session_analytics/relational/runs.py)
- [warning] f-084fbe18: `set(wanted)` is recomputed inside the loop for every stored row (O(n²) on the number of observations). For a run with many observations this is a real cost on every re-store. (scripts/session_analytics/relational/runs.py)
- [warning] f-88f0b4f1: When a ref yields only Runs (no sessions), `stored_modes` is empty and `run_mode` falls back to `unplaced_policy.mode`. That is the strictest-project mode, which is correct for fail-closed, but the comment says "else the unplaced mode" — the code is right, the comment is misleading. More importantly, when a ref yields sessions under different modes (possible if a ref names multiple sessions with different projects), the run is redacted under the strictest of them, which is correct, but the run's own `source_id` may differ from the sessions' — the guard `run_guard.owns(copilot, run)` already enforces that, so this is fine. No fix needed beyond clarifying the comment. (scripts/session_analytics/ingest/pipeline.py)
- [warning] f-71551eca: An artifact ref is accepted if its key equals any artifact's path OR digest. A run could therefore carry an observation about an artifact whose key happens to equal another run's artifact digest (digests are content-addressed and can collide across runs). The check should require the artifact to be one of the run's own, which it does, but the `or digest` branch means a ref keyed by a digest is accepted even if the run's artifact is keyed by path — that is intended, but the `if ref.key` guard is redundant (an empty key would fail `in` anyway) and the semantics of "key is a path or a digest" should be documented. (scripts/session_analytics/ingest/run_guard.py)
- [warning] f-091fdd25: For a step ref whose key has no separator (malformed), `rpartition` returns `("", "", key)`, so `native_id` is `""` and `_stored` is called with an empty native id — which will not match, so the step is dropped. That is fail-closed and correct, but the `bool(native_id)` guard is only applied to the return, not to the `_stored` call; the call is still made with `""`. Harmless but wasteful. (scripts/session_analytics/ingest/run_guard.py)
- [warning] f-2e7d53b0: Two different (path, native_id) pairs can clean to the same key if the surrogate replacement collapses them (e.g. two session ids differing only in a surrogate). The gate would then treat them as one ref, and one session would be skipped forever. This is the same collision class as the scrub mapping-key issue. (scripts/session_analytics/ingest/incremental.py)
- [warning] f-27e2611a: The `originals` map is keyed by `id(clean_ref)`, which is only valid while `clean_ref` is alive. The refs are held in the `cleaned` list, so they stay alive for the duration of the loop — but `selection.apply(found)` may return a subset, and the loop iterates `refs`, looking up `originals.get(id(ref), ref)`. If `selection.apply` returns the same objects (it does, by identity), this works; if it ever copies them, the lookup silently falls back to the cleaned ref and the source is handed the cleaned id. The contract is fragile and undocumented. (scripts/session_analytics/ingest/pipeline.py)
- [note] f-5df9789e: The per-source count is keyed by `copilot` (the loop variable), which is the source id — correct — but the log line later iterates `stats.per_unplaced_source.items()` and prints `source_id`, which is the same value. Fine, but the field name `per_unplaced_source` and the local `copilot` are inconsistent; a reader may think `copilot` is the legacy adapter id. (scripts/session_analytics/ingest/pipeline.py)
- [note] f-e350a028: When `cli_override` is set, the project overrides are ignored entirely — including a project configured `ingest: off`. The `withhold` flag is still computed from `projects`, so a CLI override cannot un-withhold an opted-out project, which is correct. But the docstring says "an explicit cli_override ... replaces that fold", which could be read as "replaces the withhold decision too". It does not. (scripts/session_analytics/ingest/redaction.py)
- [note] f-9811c511: `str.isdigit()` returns True for non-ASCII digits (e.g. `"²"`, `"٣"`), and `_integer_text` requires `isascii()`, so a non-ASCII digit string is rejected — good. But a string like `"１２３"` (fullwidth) is `isdigit()` True and `isascii()` False, so it is rejected as "a row id" — which is the intended behaviour (it is not a valid row id). However, a key like `"1 2"` is not `isdigit()`, so it is treated as a well-formed key that matches nothing, and `list_feedback_for` returns `[]` rather than raising. That is consistent with the docstring ("Other text is a well-formed key that no observation has"), but a key with leading/trailing whitespace (`" 1"`) is also treated as well-formed and silently matches nothing. Consider stripping or rejecting whitespace-padded numeric keys. (scripts/session_analytics/feedback.py)
- [note] f-68e0a346: The test parses DDL with a regex (`CREATE_TABLE_RE`, `COLUMN_RE`) that assumes a specific formatting (two-space indent, `\n);` terminator). A future DDL edit that changes indentation or adds a trailing comment on the `);` line will silently make the test pass with fewer columns found (the `test_the_files_are_read` assertion catches total count, but not per-table). (scripts/session_analytics/tests/test_agent_steps.py)
- [note] f-96b68ed2: The changelog entry is a single very long sentence-chain covering many distinct behaviours (unplaced sessions, shared-file gating, plugin skip, BIGINT widening, read-side rule). It is hard to scan and will be hard to bisect later. (CHANGELOG.md)
- [note] f-bd13ae0a: `_LEGACY_IDS` is populated by `register_adapter`, but `_reset_for_tests` clears it. A caller that constructs a legacy adapter without going through `register_adapter` (e.g. a test that instantiates `LegacyAdapterSource` directly) will not be recognised as legacy, and its project-less sessions will be held to the strictest-project rule — a behaviour change for such callers. The `BUILTIN_LEGACY_COPILOTS` fallback covers the shipped ones, but not third-party legacy adapters. (scripts/session_analytics/registry.py)
- [note] f-bca96cac: `Expectation.statement` is redacted, but `Expectation.id` and `Expectation.authority` are not — correct, since they are identifiers/enums. However, `Observation.name` is not redacted either, and a source could put free text in a name. The docstring says "attributes, observation values and attributes, and expectation statements" — names are excluded by design, but a name like `"verifier.<secret>"` would leak. Consider whether names are guaranteed to be identifiers. (scripts/session_analytics/ingest/run_guard.py)
- [note] f-4ce14a7f: The negative-ordinal shuffle is a clever way to avoid unique-index collisions, but it rewrites every carried row on every re-store even when nothing changed. For a run with many observations and frequent rescans (auto-build), this is unnecessary write amplification. (scripts/session_analytics/relational/runs.py)
