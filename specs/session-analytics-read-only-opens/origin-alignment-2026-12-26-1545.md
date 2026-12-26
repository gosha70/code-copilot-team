# Origin alignment check — session-analytics-read-only-opens

Checked 2026-12-26 15:45 UTC by the orchestrating session (not by the owner),
after the second round of the final code review. It replaces the records of
15:00, 15:36 and 15:40: a start that did not reach the store is finished by
the next poll that does, in the three routes that do it on master; a store
that takes no schema is still read; and one that predates the schema is
refused with its remedy (spec.md, FR-7, decision 3, G6 to G8).

Origin: the owner's answer of 2026-12-26 to the orchestrating session's list
of small known defects, copied to
specs/session-analytics-read-only-opens/origin/2026-12-26-owner-instruction.md.
There is no issue. What the orchestrating session then asked of the planner
is in specs/session-analytics-read-only-opens/origin/2026-12-26-planner-task.md
(its words, not the owner's).

Origin claim:
> "Session Analytics: some pages that only read still open a store in a mode
> that can create or change it. #650 fixed the graph store in the status
> check, but not the others." "Should I fix these small defects as the next
> batch, with the same process and one PR for the driver and one for Session
> Analytics?" The owner: "Yes fix them".

Working claim:
> spec.md makes six reads stop creating a store or applying its schema: the
> pipeline status, the API's per-request open, the readiness probe of
> /api/config, the session list of the Analysis page, the similar step's
> graph open when there is no graph, and the MCP server's per-tool open.
> They use the existing non-creating open. The session list answers
> "nothing is loaded" for a SQLite file that is absent or empty, so the
> Studio's "Load sessions" still works there and creates the store; any
> other unreadable store is a 503 as today. Creating the app, the
> command-line commands and the load step keep creating and applying, so a
> fresh install and an older store behave as today. One phase, one new test
> module, one CHANGELOG entry, no Studio change.

Mismatches:
  - The origin says "a mode that can create or change it". The fix removes
    the creating and the schema changes, but the open it uses can still
    write to a store that exists; a read-only open was measured and rejected
    because it cannot recover a store after an interrupted load (spec.md,
    decision 1). No read was found that writes to an existing store.
  - What a person loses is smaller than in the record of 15:00: only a store
    whose tables are dropped while the API runs needs `session-analytics
    ingest` or a restart (spec.md, decision 3).
  - Command-line commands that only read still create and apply (spec.md,
    "Found and not included"). The origin speaks of pages.

Verdict: aligned
Confidence: medium

Medium because the choice of a non-creating open instead of a read-only one
is not the owner's, who has not seen it. Checked by reading the change and by
running the new tests, also with each part of the late start taken out.
