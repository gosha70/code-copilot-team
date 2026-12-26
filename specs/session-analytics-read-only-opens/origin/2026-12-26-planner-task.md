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
