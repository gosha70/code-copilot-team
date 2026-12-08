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

The change migrates the auto-build ledger storage from four dedicated `expectation_*` tables to the generic `run`/`run_expectation`/`observation`/`run_agent` tables via a new `AutoBuildLedgerSource` RecordSource, and removes the old DDL. The mapping is careful and well-tested, but there are a few correctness and design concerns around the rescan/upsert path, the `_store_run` re-read of stored state, and the `selected_ids` refusal behavior.

## Findings

- [warning] f-dfd816a4: `stored_results` counts observations by `run_ref` and `ordinal IS NOT NULL`, but `new_results` counts by `expectation_id` from `run.observations`. If a run's observations include any non-verifier carried observations (e.g. a `change.verdict` added by `set_verdict` before a rescan), the count comparison is fine per-expectation, but the `stats.results_stored` delta uses `max(0, count - stored)` which silently under-reports when the ledger's verifier count shrinks — the surplus rows are not deleted here (unlike the old `_store_results` which did `DELETE ... verifier_ordinal >= len(rows)`). Verify `upsert_run` replaces observations wholesale; if it does not, stale `not_met` rows can survive a rescan and corrupt `roll_up`. (scripts/session_analytics/expectations.py)
- [warning] f-1d73e7ed: `already_recovered` is computed as `sum(1 for text in stored_expectations.values() if text is not None) == expected`, where `expected = len(run.expectations)`. But `stored_expectations` is keyed by `expectation_id` from `run_expectation`, and `run.expectations` comes from the freshly-read ledger. If the ledger gained a new FR since the last scan, `expected` grows while `stored_expectations` still has the old count, so `already_recovered` is False and recovery re-runs — correct. But if the ledger *lost* an FR, `expected` shrinks and the equality can spuriously hold, skipping recovery for the remaining FRs. Also `stored_expectations` values are `statement` text, not `statement_source`, so a stored `unavailable` (NULL) is indistinguishable from "not yet stored". (scripts/session_analytics/expectations.py)
- [warning] f-479dd342: When `source == UNAVAILABLE and held is not None`, the code does `stats.statements_unavailable -= entry_count` and `stats.statements_recovered += entry_count`. But `held` is the stored `statement` text; if the stored row was `unavailable` (NULL), `held is None` and the branch is skipped — correct. However if the stored row was `recovered` but the *current* recovery produced a *different* verified text, the code keeps `held` (the old text) rather than the new one, silently discarding a fresh verified recovery. The old code did the same, but the comment says "one verified recovery replaced by another" — that path is now unreachable because `held is not None` short-circuits before `text` is used. (scripts/session_analytics/expectations.py)
- [warning] f-83deaec2: `selected_ids` raises `UnknownAdapterError` for a dedicated source, but `archive()` and `discover_sessions()` now call it. `archive` previously accepted any adapter id; a caller passing `auto-build` to `archive` now gets a hard error instead of a no-op. This is a behavior change beyond the stated scope (ingest refusal) and may break existing scripts that pass a broad copilot list including `auto-build`. (scripts/session_analytics/registry.py)
- [warning] f-460625fe: `candidates.sort(reverse=True)` sorts tuples `(evaluated_at_or_ingested, run_id, ingested_at)`. When `evaluated_at` is None, the first element is `ingested_at` (a string), so the sort key mixes `evaluated_at` and `ingested_at` values — matching the old `COALESCE(evaluated_at, ingested_at)`. But the third element `ingested_at` is only used as a tiebreaker after `run_id`, so two runs with the same `evaluated_at` sort by `run_id` descending, not by `ingested_at` descending as the docstring claims ("newest stored first among equals"). (scripts/session_analytics/expectations.py)
- [warning] f-d5af69a1: `int(phase)` will raise `ValueError` if a slot's role is `phase-<non-numeric>` (e.g. a future `phase-x` role, or a malformed ledger). The test `write_five_sessions` creates a `phase-x` directory but the session inside it has no phase role (it's `nophase`), so this path is untested. A ledger with a `phase-abc` directory would crash `list_runs`. (scripts/session_analytics/expectations.py)
- [warning] f-7d3119ca: `cutoff = _epoch(since)` and `if cutoff is not None and mtime < cutoff: continue`. The docstring says "inclusive on the newest ledger file", but `mtime` is `max` over file mtimes, and the comparison is `< cutoff` (so `== cutoff` is included — correct). However `_epoch` may return a float with sub-second precision while `mtime` from `st_mtime` also has sub-second precision; the test uses whole-second epochs to avoid this, but real callers passing ISO strings with microseconds could see off-by-one inclusion. Minor, but worth a note. (scripts/session_analytics/sources/auto_build.py)
- [note] f-6f0b5c2b: `if any(e.id == fr for e in expectations): continue` skips a duplicate FR entry, but the `results_for(ledger_run, fr)` call is inside the loop *after* the dedup check, so a contract listing the same FR twice with different `statement_sha` silently keeps the first and drops the second's results. The old code iterated `_verifier_set` and would have processed both (though `UNIQUE(run_ref, fr)` would have collided). Worth confirming the contract never lists an FR twice with different shas. (scripts/session_analytics/sources/auto_build.py)
- [note] f-b5908767: The code re-reads `ingested_at` from the existing row and re-writes it after `upsert_run`. This is a workaround for `upsert_run` overwriting `ingested_at`. A cleaner fix would be for `upsert_run` to preserve `ingested_at` on update (as it presumably does for `created_at`-like fields), avoiding the extra UPDATE and the risk of a race if two ingests run concurrently. (scripts/session_analytics/expectations.py)
- [note] f-5143a789: The test asserts `again.runs_stored == 1` but the old code's `runs_stored` counted only newly-inserted runs; here `_store_run` returns True for an update too, so `runs_stored` counts updates. The test name says "changes nothing else" but `runs_stored` semantics changed. Confirm the CLI/API consumers of `runs_stored` expect "seen and stored" vs "newly inserted". (scripts/session_analytics/tests/test_auto_build_source.py)
- [note] f-af3c69e5: The README says "a store that has them keeps them unread" — but the DDL file is deleted, so `apply_ddl` no longer creates them, and existing stores retain them. The note is accurate but should also mention that `expectations` re-stores runs into the new tables, so a user who ran the old command and then upgrades will see duplicate data (old tables + new tables) until they drop the old ones manually. (scripts/session_analytics/README.md)
- [note] f-878b5b80: `state = obs.state.value` then `"state": C.EXPECTATION_UNKNOWN if obs.state is ExpectationState.WAIVED else state` — the intermediate `state` variable is only used in the else branch; inline it for clarity. (scripts/session_analytics/expectations.py)
