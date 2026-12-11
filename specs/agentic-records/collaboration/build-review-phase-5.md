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

The change moves the auto-build human verdict from a dedicated `auto_build_verdict` table into a `change.verdict` observation, adds a general run/observation store (`relational/runs.py`), and wires the ingest pipeline to persist `Run` objects. The design is coherent and well-tested, but there are a few correctness and robustness concerns around the observation value encoding, the `run_ref` backfill on first insert, and the `clear_verdict` error handling.

## Findings

- [warning] f-089ce974: Ints within 2**53 are stored as `float(value)` in `value_num`; on read `int(value_num)` recovers the value, but for values like `2**53` the float round-trip is exact only because of the bound check — however `2**53` itself is representable but `2**53+1` is not, and the boundary is `<=` so `2**53` goes through float. That is fine, but `-2**53` also passes; verify the boundary is intentional and documented (it is in constants). No action strictly required, but the asymmetry between `<=` and the comment "largest magnitude ... holds exactly" is worth a test at exactly `2**53` and `-(2**53)` — the test only covers `2**53` and `2**53+1`. (scripts/session_analytics/relational/runs.py)
- [warning] f-f3c21399: On first insert, the code backfills `run_ref` for pre-existing added observations matching the target. But it does not restrict to `name` or check that the target is a run — it matches any `ordinal IS NULL` observation whose target equals this run's ref. That is correct in intent, but if two different `Run` rows could ever share `(source_id, run_key)` (they can't, due to UNIQUE), it's fine. However the backfill runs inside the insert branch only; if a run is re-upserted after an early observation was added, the early observation already has `run_ref` set, so no issue. Acceptable, but the UPDATE lacks an index-friendly predicate beyond the target columns — `idx_observation_target` covers it. Note only. (scripts/session_analytics/relational/runs.py)
- [warning] f-604fbf5f: `clear_verdict` catches `ValueError` from `_verdict_target` and treats it as "no verdict was ever set". But `_verdict_target` calls `auto_build_run_key`, which raises `ValueError` for a bad `feature_id`/`attempt_id`. If a ledger exists with a malformed feature_id, `set_verdict` would raise (correctly, per the test), but `clear_verdict` silently no-ops. That asymmetry is defensible (clearing a non-existent verdict is a no-op), but the comment "No run key can be formed for this ledger, so no verdict was ever set" is only true if `set_verdict` also refused — which it does. Consistent. Note only. (scripts/session_analytics/api/auto_build.py)
- [warning] f-9a1ee733: `_verdict_rows` iterates all `change.verdict` observations for the source and keys by `attempt_id` attribute, silently skipping any without one. If a carried observation (from a Run) also has name `change.verdict` but no `attempt_id` attribute, it is skipped — good. But if two added observations for the same attempt exist (shouldn't happen because `set_verdict` deletes first), the last wins silently. Acceptable given the write path, but a defensive note or a `final`/ordering guarantee would harden it. (scripts/session_analytics/api/auto_build.py)
- [warning] f-605b065e: `_join_value` for `OBS_VALUE_INT` does `int(value_text) if value_num is None else int(value_num)`. If `value_num` is a float like `1.5` due to corruption, `int()` truncates silently. Similarly for float. Since the writer guarantees the invariant, this is defensive-only, but a stricter check (e.g., `float(value_num).is_integer()`) would catch corruption. Note. (scripts/session_analytics/relational/runs.py)
- [warning] f-897180fa: Non-finite floats are stored as `repr(value)` in `value_text` (`'inf'`, `'nan'`, `'-inf'`). `float('inf')` and `float('nan')` parse back correctly, so round-trip works. But `repr(float('nan'))` is `'nan'` and `float('nan') != float('nan')`, so equality-based round-trip tests must special-case NaN — the test does. Fine. Note only. (scripts/session_analytics/relational/runs.py)
- [warning] f-f98d7467: Runs are held in `ref_runs` and only written if `not opted_out`. But `opted_out` is set per-record based on project rules; a ref that yields both records and a Run — if any record opts out, the Run is dropped. The comment says "one opted-out record keeps it unwritten", which is the intended semantics. However, if a ref yields only Runs (no records), `opted_out` stays False and the Run is written regardless of overrides — the test `test_a_ref_that_yields_only_a_run_is_stored_whatever_the_overrides` confirms this is intentional. Consistent with the comment. Note only. (scripts/session_analytics/ingest/pipeline.py)
- [warning] f-3cd93d3f: On update, agents/subjects/expectations/carried observations are deleted and re-inserted. This changes their `id`s on every re-ingest, which is fine for the current readers (ordered by `id` within a run, and `seq`/`ordinal` preserve order). But any external consumer holding an `observation.id` across re-ingests would see it invalidated. Since `add_observation` rows are preserved (only `ordinal IS NOT NULL` deleted), added observations keep their ids — good. Carried observation ids churn. Acceptable given no external FK references them, but worth a note. (scripts/session_analytics/relational/runs.py)
- [note] f-bfa520f4: The test asserts `len(held) == 0 if value is None else 1`, but for `value_num` holding `0.0` or `0`, `c is not None` is True, so `0` counts as held — correct. For `value_bool=False`, `False is not None` is True — correct. Good coverage. (scripts/session_analytics/tests/test_record_runs.py)
- [note] f-b0542dee: The comment now clearly distinguishes carried vs added rows by `ordinal`. Good. But it says "run_ref is the target run when the target is a stored run, else NULL" for added rows — this is only true at insert time; the backfill in `upsert_run` later sets `run_ref` for added observations whose target run is subsequently stored. The comment should mention the backfill so readers don't assume `run_ref IS NULL` for added rows is permanent. (scripts/session_analytics/config_data/ddl/postgres/016_run.sql)
- [note] f-ef09e06b: The test uses `f"SELECT COUNT(*) FROM {C.TBL_OBSERVATION} WHERE name = '{C.OBS_CHANGE_VERDICT}'"` — string interpolation of a constant into SQL. Safe here (constant), but inconsistent with parameterized style used elsewhere; prefer `WHERE name = ?` with a param tuple. (scripts/session_analytics/tests/test_auto_build_runs.py)
- [note] f-861049db: `observations_named(db, target_type, source_id, name)` takes positional strings rather than an `EntityRef`-like filter. It's used by `_verdict_rows` to scan all runs of a source. Fine, but the name suggests it filters by name only; the `target_type`/`source_id` scoping is implicit. Consider renaming to `observations_of_source_named` or documenting. (scripts/session_analytics/relational/runs.py)
- [note] f-b2293171: `_dumps_plain` handles list/tuple via `to_dict` and mapping via `dict(value)`. For `run.artifacts` (a tuple of `ArtifactRef`), it produces a JSON list — good. For `run.attributes` (a dict), `dict(value)` shallow-copies — fine. But if `attributes` contains non-JSON-serializable values, `json.dumps` raises; that's acceptable (fail loud). Note only. (scripts/session_analytics/relational/runs.py)
- [note] f-c150bdad: Asserts `summary["unlabelled"] == 3` after setting and clearing a verdict on a run that also has a carried `change.verdict` observation. This confirms carried observations don't count as verdicts — good, but the magic number 3 depends on `ABT._Ledgers` fixture; a comment would help future readers. (scripts/session_analytics/tests/test_record_runs.py)
