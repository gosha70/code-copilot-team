# Tasks: a Session Analytics read never creates a store and never changes its schema

One phase. It builds the whole group and leaves `test.command` passing.

## US1: Looking at a page does not make or change a store

Spec: FR-1 to FR-12; SC-1 to SC-4. Plan: "Design", "Files", "Test strategy".

Rules for the build session and every fix session:

- Do not edit `specs/session-analytics-read-only-opens/spec.md` or
  `plan.md`, or anything under `origin/`. An edit there stops the run. If
  the spec looks wrong, build what it says and say so in your final message.
- Do not change `scripts/session_analytics/relational/`,
  `scripts/session_analytics/graph/`, `studio/`, any command in
  `scripts/session_analytics/cli.py`, or any driver script under `scripts/`
  (another group is changing those). Use the existing `SQLITE_MODE_RW`; add
  no open mode and no helper. Do not use `SQLITE_MODE_RO` on these paths:
  spec.md, decision 1, says why.
- Creating the app keeps its creating open and its `apply_ddl`, with the
  same handling of `SchemaMismatch` and of a store it cannot reach (FR-7).
  It must not go through `db()` any more, because `db()` no longer creates.
- Never open a store you did not create in a temporary directory. The
  owner's stores are under `~/.cct` and in the main checkout's `.env`: do
  not read them, not even through a default path. Do not start or stop a
  Studio or API server; the tests use FastAPI's `TestClient`.
- Run Session Analytics tests only with a throwaway home directory and no
  `CCT_` variable, from the repository root:
  `ub=$(python3.11 -m site --user-base); env -u CCT_HOME -u CCT_SA_DB HOME=$(mktemp -d) PYTHONUSERBASE="$ub" PYTHONPATH=scripts:packages/agentic-records:. LC_ALL=en_US.UTF-8 python3.11 -m pytest -p no:dash -p no:cacheprovider -q <test files>`
  (the whole suite takes about five minutes). Also run the new module once
  under the other runner:
  `python3.11 -m unittest discover -s scripts/session_analytics/tests -p 'test_read_never_creates.py'`
  with the same variables.
- The new test module imports `session_analytics.tests` before any other
  import of the package. No test uses `chmod`, and no fixture raises a real
  signal: the writer that "dies" leaves with `os._exit(137)`.
- No model call: no judge, no embedding backend, no `claude` or other agent
  command. Do not run `claude-code`, `codex-code`, `pi-code`, `kiro-code`,
  `cct start`, `cmux`, `osascript`, the `ollama` command or
  `tests/test-hooks.sh`.
- Never run `rm -rf`, `sudo`, `git reset --hard` or a forced push, in any
  form, anywhere, including in a test or a fixture.
- In `CHANGELOG.md`, add one entry as the last item of the "Fixed" list of
  `[Unreleased]` (just before the "Changed" heading) and touch no other
  line: another group adds its entry at the start of the same list. Write
  no Markdown link in it.
- When you run the new module before the source changes, to see T1 to T9
  fail, the run can print its summary line and then not exit (kuzu's exit
  handler, after the unfixed similar step created a graph). The summary
  line is the result. Send the output to a file, not a pipe, and if the
  process is still there after the summary, stop that one process by its
  id. After the fix this does not happen.
- No existing test should need a change (FR-11). If one fails, look for the
  cause in your change first.
- Before you finish: run the new module under both runners, then
  `test.command` whole, and check SC-3 with
  `git diff master -- scripts/session_analytics/relational scripts/session_analytics/graph studio`
  (it must print nothing).

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 1 | | The new test module with T1 to T9 and G1 to G5 (FR-10), written first and run to see T1 to T9 fail and G1 to G5 pass before any source file changes | `scripts/session_analytics/tests/test_read_never_creates.py` | build | [ ] |
| 2 | | `status()` opens the store without creating it and applies no schema (FR-1); drop the import that becomes unused | `scripts/session_analytics/pipeline_jobs.py` | build | [ ] |
| 3 | | `db()` opens without creating (FR-2); the app-creation step opens in the creating mode itself (FR-7); `/api/config` applies no schema (FR-3); the similar step refuses an absent graph path before any open, with the message of FR-5; the comments beside each changed line say what is now true | `scripts/session_analytics/api/server.py` | build | [ ] |
| 4 | | `discover_sessions` takes a keyword argument, default as today, that makes it open without creating and skip `apply_ddl`, and, for a SQLite file that is absent or has 0 bytes, list every session as not loaded without opening or writing anything at that path (comparing against an empty in-memory store is enough); any other unreadable store still raises, so the route still answers 503; the session-list route sets the argument; `ingest --list` does not (FR-4) | `scripts/session_analytics/ingest/pipeline.py`, `scripts/session_analytics/api/server.py` | build | [ ] |
| 5 | | The MCP server's `_db()` opens without creating; `run()` is not changed (FR-6, FR-7) | `scripts/session_analytics/mcp/server.py` | build | [ ] |
| 6 | | The CHANGELOG entry (FR-12) | `CHANGELOG.md` | build | [ ] |
