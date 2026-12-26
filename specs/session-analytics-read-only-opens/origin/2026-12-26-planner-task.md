# What the orchestrating session asked of the planner (2026-12-26)

These are the orchestrating session's words, in short, not the owner's. The
owner's instruction is in `2026-12-26-owner-instruction.md`.

**The defect.** Session Analytics opens a store in a mode that can create or
change it on paths that only read. Pull request 650 fixed the graph open in
the pipeline status and listed the rest:

1. `scripts/session_analytics/pipeline_jobs.py`, `status()`: opens the
   relational store create-capable and runs `apply_ddl` on every poll of
   `/api/pipeline/status`.
2. `scripts/session_analytics/api/server.py`, `db()`: every GET opens SQLite
   create-capable. App creation also applies the DDL once; decide whether
   that stays, and say why.
3. The similarity step in `api/server.py` opens the graph create-capable, so
   it creates an empty graph when there is none, before it says that the
   graph is not built.

Look for the same fault elsewhere (command-line commands that only read, the
MCP server, export, snapshot), list what is found, and include only what is
the same small fault.

**What must not break.**

- A fresh install, `start` and `setup`: a person who has no store yet must
  still get one where they do today, and Studio must still show its "no
  sessions yet" state, not an error. Work out what each page shows for an
  absent store, an empty one, one with an older schema, and one that is
  unreadable or locked, before and after.
- An older store still gains its missing tables in place at the point where
  it does today, and a status read that arrives before that must not fail.
- PostgreSQL keeps working.
- WAL and locks: a read-only SQLite open of a store in WAL mode, or while an
  ingest is writing, must work. Prove it with real processes.
- Endpoints that write (settings, labels, verdicts, jobs) still can.

If making every GET read-only costs more than it is worth, plan "never
creates, never applies DDL on a read" instead and argue it.

**Shape.** Reproduce each case first on throwaway stores. The smallest
complete fix; one phase if it fits; tests that fail on master. The CHANGELOG
entry goes at the end of the `[Unreleased]` "Fixed" list. The pull request
closes no issue. Nobody merges but the owner.

## Correction after the first version of the plan (2026-12-26)

Also the orchestrating session's words, in short. The first version left
the Studio's "Load sessions" off while the store was missing, because the
session list answered 503. That regresses a feature to remove a side effect,
which the repository's rules forbid, and removing the store and loading
again is something the owner does. Two ways a store can be missing are
certain: a SQLite DSN whose file does not exist, and one whose file has 0
bytes. In both nothing is loaded, so the session-list route lists with
nothing loaded and answers 200, without creating or touching anything. A
server that is down, a file that is not a database, and any other failure
stay a 503 as today. Check that nothing else on the Analysis page keeps the
button off when `store_reachable` is false, and that pressing it then
creates the store, also from the 0-byte file. Add the test that walks the
whole path.
