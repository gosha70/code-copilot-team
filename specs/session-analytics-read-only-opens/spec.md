---
feature_id: session-analytics-read-only-opens
spec_mode: full
status: approved
date: 2026-12-26
origin:
  transcripts:
    - specs/session-analytics-read-only-opens/origin/2026-12-26-owner-instruction.md
    - specs/session-analytics-read-only-opens/origin/2026-12-26-planner-task.md
---

# Spec: a Session Analytics read never creates a store and never changes its schema

The owner approved fixing this defect, as it was put to them: "some pages
that only read still open a store in a mode that can create or change it.
#650 fixed the graph store in the status check, but not the others." There
is no issue. Pull request 650 named three places; this spec covers them and
three more of the same kind found by reading every store open in the
package.

## What happens today

Measured on throwaway stores at master `19ed7b1` (Python 3.11, SQLite
3.40.1, kuzu 0.11.3), each store in its own temporary directory and a
throwaway home.

| Read | Store before | Store after |
|---|---|---|
| `pipeline_jobs.status()` (every poll of `GET /api/pipeline/status`) | no file | a 454,656-byte store with the whole schema; the answer says `store_reachable: true` |
| the same | an empty file (0 bytes) | filled to 454,656 bytes |
| the same | a schema 15 store | two tables added, stamped 16 |
| `GET /api/config` | no file, or an empty file | the same as above |
| `GET /api/pipeline/sessions` (the list under "Load sessions") | no file | the whole schema, through `discover_sessions` |
| any other `GET` that reads the store (nine tried, for example `/api/dashboard/kpis`, `/api/sessions`, `/api/runs`) | no file | an empty file is created; the answer is a 500 |
| the "Find similar sessions" step with no graph | no graph file | a 16,384-byte empty graph at the graph path (and its parent directory, when that is missing); only then does the step fail with "the graph is not built yet" |
| any MCP tool | no file | an empty file is created |

The API creates the store and applies the schema once, when the app is
created. So in a normal run the store is there before the first page loads,
and none of the reads above has anything to create. They matter when the
store is not there at that moment: it was removed or replaced while the API
ran, or the start could not open it. Then a page that only reads brings an
empty store into being where a person's sessions used to be, says "0
sessions", and nothing records that it happened.

An existing store at the current schema is not changed by any of these
reads: the 63 `GET` routes of the app were called over a store with
sessions (40 answered 200; the others were refused for want of a valid
argument or a graph), and its bytes were the same afterwards.

## User Scenarios

### US1: Looking at a page does not make or change a store (Priority: HIGH)

As the person whose sessions are in the store, when I open a Studio page,
ask an MCP tool, or start a step that needs a graph I have not built, I want
nothing to be created and no schema to be applied, so that a store that is
missing or old is reported as it is, and is not replaced by an empty one.

**Acceptance.** With the store file absent, each read in the table above
leaves the directory as it was. With an empty file or a schema 15 store put
in place after the API started, each read leaves its size, modification time
and bytes as they were. A person who starts the API with no store still gets
one, and an older store still gains its tables, at the start.

## Requirements

### The reads

- **FR-1.** `pipeline_jobs.status()` opens the relational store without
  creating it and applies no schema: after the open, every statement it
  sends is a `SELECT`. For a store that is
  absent, or has no tables, it returns as it does today for a store that did
  not answer: `store_reachable` false and zero counts. It raises nothing.
  For a store whose schema is older but that has the tables it reads, it
  returns the counts and `store_reachable` true, and leaves the store as it
  was.
- **FR-2.** The API's per-request open (`db()` in `api/server.py`) never
  creates a SQLite store. This is one opener for every route, reading or
  writing; a route that writes still writes to a store that exists.
- **FR-3.** `GET /api/config` applies no schema. Its readiness block reports
  `store_reachable` false for a store that is absent or has no tables.
- **FR-4.** `GET /api/pipeline/sessions` lists without creating the store
  and without applying the schema. Two cases are certain to mean "nothing
  is loaded": a SQLite DSN whose file does not exist, and one whose file has
  0 bytes. In both the route answers 200 with every discovered session not
  loaded (`loaded` false, `store_id` null, `new` equal to `total`), and
  leaves the path as it found it: no file made, the empty file not touched.
  Any other store that cannot be read (a file that is not a database, a
  server that does not answer, a store without the tables for another
  reason) answers 503 with the reason, as today. So the Studio's "Load
  sessions" stays usable when the store went missing, and pressing it
  creates the store (the load step creates, as today). The command line's
  `ingest --list` is not changed: it still creates the store (see "Found
  and not included").
- **FR-5.** The "Find similar sessions" step, when nothing exists at the
  graph path, fails before it opens the graph. The message starts as today:
  "the graph is not built yet — run Build knowledge graph first". Nothing is
  created: not the graph, not its parent directory. A graph that exists but
  was never built is refused as today.
- **FR-6.** The MCP server's per-tool open (`_db()` in `mcp/server.py`)
  never creates a SQLite store.

### What stays

- **FR-7.** Creating the app (`create_app`) still opens the store in the
  creating mode and applies the schema once, with the handling it has today:
  a store that predates the schema in a way that cannot be repaired is
  refused (`SchemaMismatch` escapes), and a store that cannot be reached is
  logged and the app still starts. This is where `serve` and `start` create
  a store for a person who has none, and where an older store gains its
  missing tables. When the store could not be reached at the start, the
  next `GET /api/config`, `/api/pipeline/status` or `/api/pipeline/sessions`
  that reaches it finishes the start, once: it creates the store and applies
  the schema, as those three do today. After that no read does. When the
  schema cannot be applied to a store that answers (a PostgreSQL role that
  may not create tables), the three go on and read it. A store that predates
  the schema and is met only then is refused as at the start: the session
  list answers 503 with the remedy, status logs it, and config and status
  say that the store is not reachable.
  `mcp/server.py` `run()` keeps the same step for the MCP server.
- **FR-8.** `relational/db.py` and `graph/schema.py` are not changed. The
  open mode used is the existing `SQLITE_MODE_RW`, which `Database.connect`
  applies to SQLite files only: a PostgreSQL DSN and the in-memory SQLite
  DSN are opened exactly as before.
- **FR-9.** No Studio file changes. The fields the pages read keep their
  names and types; only their values differ in the cases of FR-1 and FR-3,
  and the pages already render `store_reachable: false`.

### Tests

- **FR-10.** New tests, in one new module that imports
  `session_analytics.tests` before anything else of the package. Each of T1
  to T9 fails on master `19ed7b1`, because there the read creates or changes
  the store; G1 to G5 pass on master and guard what must not break. G6 to G8
  came with the final code review (decision 3). A test
  that needs `fastapi` and `httpx`, `kuzu` or `mcp` is skipped with a reason
  where the package is missing, as the suite's other tests are.
  - T1. `status()` on an absent store: the directory stays empty,
    `store_reachable` is false.
  - T2. `status()` on an empty file: size, modification time and bytes
    unchanged.
  - T3. `status()` on a schema 15 store: unchanged, still stamped 15,
    `store_reachable` true.
  - T4. `status()` on a PostgreSQL DSN, with a stand-in `psycopg` module
    that records what it is sent: the DSN is passed as given and every
    statement is a `SELECT`.
  - T5. API, store removed after the app was created: after each of
    `/api/config`, `/api/pipeline/status`, `/api/pipeline/sessions`,
    `/api/dashboard/kpis`, `/api/sessions` and `/api/runs` the directory is
    still empty; config and status say `store_reachable` false.
  - T6. API, an empty file, and separately a schema 15 store, put in place
    after the app was created: the same six reads leave size, modification
    time and bytes unchanged.
  - T7. The similar step with no graph: the job ends failed with "not built
    yet" in its message, and the directory holds only the relational store.
  - T8. An MCP tool called through `build_server` on an absent store: the
    directory stays empty.
  - T9. The whole path, once with the store removed and once with it
    replaced by an empty file after the app was created, with one fixture
    session under a configured source root: the session list answers 200
    with that session not loaded and no store id, and the path is as it was
    (absent, or the same empty file with the same modification time);
    status says `store_reachable` false; `POST /api/pipeline/run/ingest`
    ends done; the dashboard then answers 200 and counts the session; the
    list then shows it loaded.
  - G1. Creating the app on an absent store creates it at the current schema
    version; the dashboard answers 200 with no sessions, and config and
    status say `store_reachable` true.
  - G2. Creating the app on a schema 15 store brings it to the current
    version in place, with the two claim-label tables.
  - G3. The session list over a file that is not a database answers 503 and
    leaves the file's bytes as they were.
  - G4. Real processes. While another process holds a write transaction
    large enough to spill to the file, in rollback-journal mode and in WAL
    mode, `/api/dashboard/kpis` answers 200 and status says
    `store_reachable` true.
  - G5. Real processes. After another process ended in the middle of such a
    transaction in rollback-journal mode (it exits with status 137 without
    committing; no signal is raised) and left its journal behind,
    `/api/dashboard/kpis` answers 200 and status says `store_reachable`
    true.
  - G6. With the store's directory missing at the start, each of the config,
    the status and the session list, once the directory is there, creates the
    store at the current schema and answers 200, and a data route does not;
    the store removed after that is not created again.
  - G7. When applying the schema fails on a store that holds a session, the
    six reads answer 200 and the store is reported reachable.
  - G8. With a store that predates the schema put in place after a start that
    did not reach it, the session list answers 503 with the remedy, status
    logs it, config and status say not reachable, and the store is unchanged.
- **FR-11.** No existing test changes. The whole Session Analytics suite
  passed, untouched, against the planner's prototype of this change (2,189
  passed), so a test of the existing suite that fails during the build
  points at the change, not at the test. The tests that cover writes
  through the API (session tags, feedback, the run verdict, the judge step)
  are among them.

### The record

- **FR-12.** One entry at the end of the "Fixed" list of `[Unreleased]` in
  `CHANGELOG.md`, in plain words: which reads no longer create a store or
  apply the schema, that starting the API still does both, and what a person
  sees and does when the store is missing while the API runs (the pages say
  it is not reachable; the list under "Load sessions" shows every session
  as new, and loading creates the store).

## Constraints

- No new open mode, no new helper in `relational/db.py`, no change to
  `apply_ddl`.
- No read-only (`SQLITE_MODE_RO`) open on these paths: see decision 1.
- No change to what a command-line command creates or applies.
- No change to the Studio, to the response fields of any route, or to the
  status codes of a route for a store that exists.
- No new dependency. No test may open a store it did not create in a
  temporary directory, or raise a real signal in a fixture.

## Found and not included

Every `Database.connect`, `apply_ddl` and `GraphDatabase.connect` in the
package was read. Besides the six fixed here:

- **Command-line commands that only read** (`doctor`, `export`, `search`,
  `team`, `ingest --list`, and the read actions of `runs` and `labels`) open
  in the creating mode and apply the schema. That is the package's stated
  rule ("every CLI command runs apply_ddl", in `create_app`), and for a
  person who uses only the command line it is where an older store gains its
  tables. `ingest --list` is run before the first load, when there is no
  store, and an existing test depends on that. Changing these means deciding
  what a read command says about a missing or older store, which is a change
  of behaviour and not the removal of a side effect.
- **Pipeline steps other than "Load sessions"** (graph, embed, similar,
  judge, KPIs) open the relational store in the creating mode. On an absent
  store they leave an empty file and fail on a missing table. They are steps
  that write, and they are not reached by opening a page.
- **`start`** (`quickstart.store_summary`) creates the store: that is its
  job.
- **Already non-creating:** `snapshot` and `gaps` (read-only opens), the
  connection test of Settings, the Graph page's routes, the cluster and
  similar-session reads of the API and of the MCP server, the Ask page's
  graph lookups.

## Key Entities

- **The relational store.** A SQLite file or a PostgreSQL database.
  `Database.connect(dsn)` creates a missing SQLite file;
  `Database.connect(dsn, sqlite_mode=SQLITE_MODE_RW)` refuses to, and reads
  and writes one that exists.
- **The graph store.** A kuzu database at the graph path.
  `GraphDatabase.connect` creates it and its parent directory.
- **`store_reachable`.** The flag in the pipeline status and in the
  readiness block of `/api/config` that lets a page say "not reachable"
  instead of "0 sessions".

## Success Criteria

- **SC-1.** T1 to T9 fail on master `19ed7b1` and pass on the branch; G1 to
  G5 pass on both. G6 to G8 pass on the branch; G6 fails when any of the
  three routes that finish a late start stops doing it.
- **SC-2.** `test.command` passes.
- **SC-3.** `git diff master -- scripts/session_analytics/relational
  scripts/session_analytics/graph studio` is empty.
- **SC-4.** Every row of the table in "What happens today" has a test among
  T1 to T9 that holds the store unchanged after that read.

## What a person sees, before and after

"At the start" is the creation of the app by `serve` or `start`.

| The store | Before | After |
|---|---|---|
| None, API started (a fresh install) | Created at the start. The Dashboard shows its "no sessions yet" card; the banner says the database is connected and holds no sessions. | The same. |
| Current schema, with or without sessions | Pages show it. | The same. |
| Older, repairable in place (schema 15) | Gains its tables at the start. | The same. |
| Older, not repairable | The API does not start and prints the remedy. | The same. |
| Removed, or left as an empty file, while the API runs | The first read of a data route is a 500. The next status poll, banner or session list creates an empty store, and within one refresh the pages show "0 sessions" for a store they made. | Nothing is created by looking. The banner says "No database yet"; the Dashboard shows the request's error; the Learn page says "not reachable"; the Analysis page shows the steps with no session count and lists every session as new, with "Load sessions" and "Run all" on. Loading creates the store, as does `session-analytics ingest` or a restart, and the pages follow at their next refresh. |
| Not openable at the start, openable later (a PostgreSQL server still coming up) | The next status poll creates the schema. | The same poll finishes the start, once. After that no read creates or changes the store (G6). |
| Opened well at the start, its tables gone later (a PostgreSQL schema dropped while the API runs) | The next status poll creates the schema. | The pages say not reachable and the session list answers 503: `session-analytics ingest` or a restart gives it its tables. |
| Not a database, or a file the process may not read | Status and config say not reachable; data routes are a 500. | The same. |
| Being written by another process | Reads answer; one that meets a writer holding the file exclusively waits for it, up to the five seconds Python gives SQLite by default. | The same (G4). |
| Left with a journal by a writer that was killed | The first read rolls the journal back and answers. | The same (G5). |

## Decisions taken without the owner

1. **"Never creates, never applies the schema on a read", not a read-only
   open.** The planner's task allowed either. A read-only open was measured
   and rejected:
   - The store runs in SQLite's rollback-journal mode (the package sets no
     journal mode). When a writer is killed in mid-transaction it leaves a
     journal that the next connection must roll back. A read-only connection
     may not, and fails with "attempt to write a readonly database" until
     some writer opens the store. Measured with two processes: read-only
     failed twice, the non-creating read-write open rolled back and read,
     and read-only worked after that. So a read-only status poll would
     report a healthy store as unreachable after an interrupted load, where
     today it recovers by itself.
   - The API has one opener for some sixty routes. Read-only for the `GET`
     routes means a second opener, an edit at each call site, and a proof
     for each that nothing beneath it writes.
   - It would buy nothing that was observed: no `GET` changed an existing
     store (63 routes called, 40 of them answering 200, bytes compared), and
     none answered differently under a read-only open.
   What is not guaranteed as a result: a future `GET` handler that issues a
   write would still write. The open does not forbid it.
2. **The schema is still applied when the app is created.** It is the one
   point where `serve` and `start` give a person a store and bring an older
   one up, and it is a start, not a read. Removing it would break the fresh
   install.
3. **A start that did not reach the store is finished by the next poll that
   does, once.** That is a start completed late and not a read that
   changes the store. The first version of this plan left it out, and the
   final code review showed what it cost: a PostgreSQL server that comes up
   after the API would have needed a restart, where today a poll is enough.
   What remains is a store whose tables are dropped while the API runs: the
   pages say not reachable and the session list answers 503 until
   `session-analytics ingest` or a restart. A missing or empty SQLite file
   keeps its way out in the Studio: the session list shows everything as new
   and "Load sessions" creates the store (FR-4). The Analysis page needs no
   change for it: its load buttons depend on the list and on nothing that
   reads `store_reachable`.
4. **`GET /api/pipeline/sessions` is included, `ingest --list` is not.** The
   route is a page read; the command is used before a store exists. One
   function serves both, so it gains one keyword argument that the route
   sets. How "nothing is loaded" is computed for a missing or empty file is
   the builder's choice, as long as nothing is written at the store's path;
   comparing against an empty in-memory store is the smallest way found.
5. **The MCP server is included.** It has the same shape as the API (the
   schema once at the start, then one creating open per call) and the same
   one-word fix.
6. **The feature id says "read-only opens"; the fix is non-creating opens.**
   The id was given with the task and is kept.
7. **The pull request closes no issue.** None was filed.
