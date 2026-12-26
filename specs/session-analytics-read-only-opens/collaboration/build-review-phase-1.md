---
feature_id: session-analytics-read-only-opens
date: 2026-12-26
status: final
phase: build
mode: review
subject_provider: claude
peer_provider: deepseek
peer_profile: deepseek
runner_fingerprint: ae8dc147cf1264834bab35d116b6ab96b06618f438763cde3a90621d78036dba
verdict: PASS
blocking_findings_open: 0
target_ref: fix/session-analytics-read-only-opens
rounds_completed: 1
attempt_count: 1
bypass: false
---

# Peer Review: session-analytics-read-only-opens — Build Phase

**Reviewer**: deepseek
**Scope**: both
**Rounds**: 1
**Verdict**: PASS

## Summary

The diff implements all six tasks of the group: the new test module (T1–T9, G1–G5), `status()` without create/DDL, `db()` without create with app-creation opening in creating mode, `/api/config` without DDL, the similar step's pre-open graph check, `discover_sessions(create=False)` with the absent/empty SQLite shortcut, the MCP `_db()` change, and the CHANGELOG entry. The core correctness of the read paths looks sound and the tests exercise the right invariants, but there are a few issues worth flagging around the `create=False` path's handling of non-SQLite stores, the `_holds_nothing_yet` shortcut's interaction with `apply_ddl`, and a couple of test-robustness concerns.

## Findings

- [warning] f-c2fe0576: When `create=False` and the store is a SQLite file that exists with non-zero size but is not a valid database (or is a Postgres store that is unreachable), `Database.connect(dsn, sqlite_mode=SQLITE_MODE_RW)` is called and then `apply_ddl` is skipped — good — but the subsequent queries in `discover_sessions` (e.g. reading `copilot_session`) will raise on a schema-less or corrupt store, which the route turns into 503. That matches FR-4's "any other unreadable store still raises", so this is acceptable, but note that a *valid* SQLite file with 0 tables (e.g. an empty file that was touched but never had DDL applied, size > 0 due to a header) will also raise rather than list everything as not loaded. Confirm this is intended per FR-4's "absent or has 0 bytes" wording; if a 4KB-header-only file should also list as not loaded, `_holds_nothing_yet` needs to check for absence of `copilot_session` rather than just size. (scripts/session_analytics/ingest/pipeline.py)
- [warning] f-27370916: The shortcut reassigns the local `dsn` to `SQLITE_PREFIX` and flips `create` to `True` so `apply_ddl` runs against the in-memory store. This works, but it silently mutates the caller-visible parameter name and makes the subsequent `Database.connect(dsn, sqlite_mode="" if create else SQLITE_MODE_RW)` read as if the caller asked to create. A reader following the code has to trace the reassignment to understand why `create` is now `True`. Consider a separate local (e.g. `effective_dsn`, `effective_create`) to keep the intent explicit and avoid future edits accidentally relying on the mutated `dsn`. (scripts/session_analytics/ingest/pipeline.py)
- [warning] f-8b307c6a: The test asserts `on_disk(self.dir) == {}` after each read, but `self.start()` was called once before the loop and `self.clear()` removes the store between reads. If any read path (e.g. `/api/sessions` or `/api/runs`) legitimately creates a `-wal`/`-shm` sidecar on a *successful* open of a store that exists, this test would not catch it because the store is absent. That's fine for T5's purpose, but T6 covers the present-store case only for `put_empty` and `put_old` — it does not cover a *current-schema* store. A read against a current-schema store that accidentally writes (e.g. a stray `apply_ddl` that is a no-op on current schema but still touches the file) would not be caught by T6. Consider adding a `put_loaded` case to T6's loop. (scripts/session_analytics/tests/test_read_never_creates.py)
- [note] f-d31a5c9e: The check uses `Path.exists()`, which returns `True` for a directory. If `graph_path` points at a directory (misconfiguration), the check passes and `GraphDatabase.connect` is called, which may then create files inside it or fail differently. A `is_file()` check would be more precise, though `exists()` is defensible since the graph path is expected to be a file path. Low risk. (scripts/session_analytics/api/server.py)
- [note] f-849f8c81: The comment is accurate and matches G5's rationale, but it is duplicated verbatim in `pipeline_jobs.py`'s `status()`. Duplicated rationale comments drift; consider a short pointer (e.g. "see db() in api/server.py") or a shared constant-level comment in `relational/db.py` if that file is editable by this group (it is not per the task rules, so duplication is acceptable here). No action required. (scripts/session_analytics/api/server.py)
- [note] f-c762a740: If the writer process hangs (e.g. blocked on a lock held by the test's own connection), `proc.wait(timeout)` raises `TimeoutExpired` and the process is left running. The test would fail but leak a process. Consider `proc.kill()` on timeout in the `finally` block to avoid orphaned writers in CI. (scripts/session_analytics/tests/test_read_never_creates.py)
- [note] f-e4aa2497: The entry is well-written and matches FR-12's requirement (no Markdown link, last item of the Fixed list). It mentions "Starting the API (or the MCP server) still creates the store" — verify this is true for the MCP server's `run()` path (task 5 says `run()` is not changed, so it should still create). The diff does not show `run()`, so this is an assumption; if `run()` does not create, the CHANGELOG overstates. (CHANGELOG.md)
