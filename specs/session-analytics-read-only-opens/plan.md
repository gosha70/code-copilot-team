---
feature_id: session-analytics-read-only-opens
spec_mode: full
risk_category: data
justification: |
  A small change in four source files, but it decides when a person's store
  is created and when its schema is applied, and it touches the one opener
  behind every route of the API. A wrong choice shows up as pages that
  cannot read a healthy store. Full mode, one phase.
status: approved
date: 2026-12-26
origin:
  transcripts:
    - specs/session-analytics-read-only-opens/origin/2026-12-26-owner-instruction.md
    - specs/session-analytics-read-only-opens/origin/2026-12-26-planner-task.md
  origin_claim: |
    The orchestrating session to the owner: "Session Analytics: some pages
    that only read still open a store in a mode that can create or change
    it. #650 fixed the graph store in the status check, but not the others."
    "Should I fix these small defects as the next batch, with the same
    process and one PR for the driver and one for Session Analytics?" The
    owner: "Yes fix them".
---

# Plan: a Session Analytics read never creates a store and never changes its schema

Approved under the owner's answer of 2026-12-26, verbatim: "Yes fix them",
given to the orchestrating session's offer to fix these defects "with the
same process". That process is the owner's instruction of 2026-12-25,
verbatim: "It is merge continue working on the next issues. You are allowed
to init a group of agents - each group works on each issue: you can use
Fable for plan and final CR; otherwise - use Opus 5.6 with appropriate
effort". The owner reviews the pull request; nobody else merges.

## Where this differs from the task

The task's first suggestion was a read-only open for every `GET`. This plan
takes the alternative the task allowed: a read never creates a store and
never applies the schema, through the existing non-creating read-write open.
The reason is measured and is in spec.md, decision 1: a read-only connection
cannot roll back the journal a killed writer leaves, so pages would report a
healthy store as unreachable after an interrupted load.

## Design

One rule: **the store is created, and its schema applied, by a start or by a
write, never by a read.**

- The points that create and apply stay as they are: creating the app
  (`serve`, `start`), `run()` of the MCP server, the command-line commands
  that do so today, and the "Load sessions" step.
- The points that read stop doing either. Where they open a SQLite store
  they pass the existing `sqlite_mode=SQLITE_MODE_RW`, which refuses to
  create a file and otherwise behaves as the default open does. For a
  PostgreSQL DSN the argument has no effect; there the change is only that
  no schema statement is sent.
- An absent or table-less store then fails inside the read. Each read
  already has a path for a store that does not answer, and that path is
  reused, not extended: `status()` catches and reports `store_reachable`
  false; the readiness probe of `/api/config` does the same; the data
  routes answer 500 as they do today on their first read of such a store.
- The session list is the one read with a rule of its own, because the
  Studio's "Load sessions" waits for it: for a SQLite file that is absent or
  has 0 bytes it answers that nothing is loaded, without opening or making
  anything at that path. Every other unreadable store is a 503, as today.
  This keeps the way a person recovers today (remove the store, load again
  from the page) without the read creating anything.
- The similar step checks that something exists at the graph path before it
  opens anything, as the command line's `similar` does.

No new module outside the tests, and no new public name. One keyword argument is
added to `discover_sessions` so that the route can ask for the non-creating
behaviour while `ingest --list` keeps its own; its name is the builder's
choice, and its default keeps today's behaviour. A small private helper
beside it for "this SQLite file is absent or empty" is allowed; nothing is
added to `relational/db.py`.

## Files

| File | Change | Requirement |
|---|---|---|
| `scripts/session_analytics/pipeline_jobs.py` | `status()` opens non-creating and no longer calls `apply_ddl`; the import that becomes unused goes | FR-1 |
| `scripts/session_analytics/api/server.py` | `db()` opens non-creating; the app-creation step opens in the creating mode itself instead of through `db()`; `/api/config` no longer calls `apply_ddl`; the session-list route asks `discover_sessions` not to create; the similar step refuses an absent graph path before any open. The comments beside each say what is now true | FR-2, FR-3, FR-4, FR-5, FR-7 |
| `scripts/session_analytics/ingest/pipeline.py` | `discover_sessions` gains the keyword argument: when set, a non-creating open and no `apply_ddl`, and for an absent or 0-byte SQLite file a listing with nothing loaded and nothing written at that path | FR-4 |
| `scripts/session_analytics/mcp/server.py` | `_db()` opens non-creating | FR-6 |
| `scripts/session_analytics/tests/test_read_never_creates.py` (new) | T1 to T9, G1 to G6 | FR-10 |
| `CHANGELOG.md` | one entry at the end of the "Fixed" list of `[Unreleased]` | FR-12 |

Not changed, and checked by SC-3: `scripts/session_analytics/relational/`,
`scripts/session_analytics/graph/`, `studio/`. No pinned count moves: the
Session Analytics suite is not in `tests/test-counts.env`, and
`docs/repo-structure.md` names the package, not its test modules.

## Test strategy

The new module is the proof; the existing suite is the regression net.

1. **The defect, per read (T1 to T8), and the whole path (T9).** Each test builds its store in its
   own temporary directory and compares what is on disk before and after the
   read: the directory listing for an absent store; size, modification time
   and a hash of the bytes for one that exists. An older store is made by
   creating a current one, dropping the two claim-label tables and stamping
   15. Each fails on master because the read creates or changes the store.
   T9 follows what a person does: the store goes missing (removed, or an
   empty file) while the API runs, the list still shows the sessions to
   load and creates nothing, the load creates the store, the dashboard
   counts the session. It names one fixture session through a configured
   source root, as the existing list test does.
2. **Both dialects (T4).** PostgreSQL cannot be run in the suite, so
   `status()` is given a PostgreSQL DSN and a stand-in `psycopg` module
   (placed in `sys.modules` for the test) whose connection records every
   statement. The test holds that the DSN arrives as given and that nothing
   but `SELECT` is sent. On master it fails on the first `CREATE TABLE`.
3. **What must not break (G1 to G3).** Creating the app still creates a
   store and brings an older one up; a file that is not a database is still
   a 503 from the session list and is not touched.
4. **Real processes (G4, G5).** A writer is a separate Python process
   started by the test: it opens the test's store, sets the journal mode,
   shrinks its page cache so the transaction spills to the file, begins an
   immediate transaction, inserts about ten megabytes, writes a marker file,
   and then either waits before it commits or leaves with `os._exit(137)`.
   The test waits for the marker and reads through the API. G5 is the test
   that would fail if these reads were ever switched to a read-only open; it
   says so in a comment.
5. **Both runners.** The module runs under `pytest` and under `unittest
   discover` with the tests directory as its start, and imports
   `session_analytics.tests` first (the suite's own home; `test_zz_suite_home`
   checks it).
6. **The whole suite**, then the doc checks, as `test.command` runs them.

Measured by the planner on a prototype kept outside the repository: T1 to T9
fail and G1 to G5 pass on master; all pass on the prototype; the whole suite
passes on the prototype in 4 min 54 s with no existing test changed.

## Risks

- **A route that today works only because a read made the store.** The six
  reads were the only ones that created a schema; the others already failed
  on an empty file. The suite found no dependent test. A start
  that did not reach the store is finished by the next request (decision 3
  of the spec).
- **The check of the file and the listing are not one step.** A store that
  appears between them is listed as not loaded once; the next refresh of the
  list corrects it, and a load of a session already stored is skipped as up
  to date.
- **A check before an open is not atomic.** In the similar step, a graph
  removed between the check and the open is created empty. The command line
  has the same order; the step must open for writing, so a non-creating open
  is not available for it.
- **Timing in the process tests.** The writer signals with a marker file and
  the test never sleeps a fixed time to wait for it; the waiting writer
  holds its transaction for two seconds, well inside SQLite's five-second
  wait. A slow machine makes the test slower, not wrong.
- **A run of the new tests on the unfixed code may not exit.** There the
  similar step creates a graph in a job thread, and kuzu 0.11.3's exit
  handler can then wait for ever after the summary is printed (seen when
  the output goes to a pipe). The summary is complete when it happens. With
  the fix no test of the module creates a graph, and the run exits.
- **`chmod` is not used by any test**, so the suite behaves the same as
  root.
- **Other groups.** Group G changes the driver scripts and adds its
  CHANGELOG entry at the start of the same "Fixed" list; this feature's
  entry goes at the end, so the two do not touch.
