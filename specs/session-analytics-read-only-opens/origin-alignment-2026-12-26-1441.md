# Origin alignment check — session-analytics-read-only-opens

Checked 2026-12-26 14:41 UTC by the planning session (not by the
owner), after spec.md and plan.md were written.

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
> They use the existing non-creating open. Creating the app, the
> command-line commands and the load step keep creating and applying, so a
> fresh install and an older store behave as today. One phase, one new test
> module, one CHANGELOG entry, no Studio change.

Mismatches:
  - The origin says "a mode that can create or change it". The fix removes
    the creating and the schema changes, but the open it uses can still
    write to a store that exists; a read-only open was measured and rejected
    because it cannot recover a store after an interrupted load (spec.md,
    decision 1). No read was found that writes to an existing store.
  - The fix has a cost the origin does not mention: when the store is
    missing while the API runs, the pages now say so, and it takes
    `session-analytics ingest` or a restart to create it, where today a
    poll made an empty one (spec.md, decision 3).
  - Command-line commands that only read still create and apply (spec.md,
    "Found and not included"). The origin speaks of pages.

Verdict: aligned
Confidence: medium

Medium because the first two points are the planner's choices and the owner
has not seen them. Checked by reading every store open in the package, by
reproducing each read on throwaway stores at master 19ed7b1, by running a
prototype of the change against the whole suite, and by reading the Studio
pages for what they show when a store does not answer.
