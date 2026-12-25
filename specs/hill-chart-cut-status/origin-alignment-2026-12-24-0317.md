# Origin alignment check — hill-chart-cut-status

Checked 2026-12-24 03:17 UTC, before implementation, by the planner of the
batch (not by the owner).

Origin: https://github.com/gosha70/code-copilot-team/issues/630 (no comments),
and the owner's standing instruction for this batch.

Origin claim:
> A pitch's circuit breaker can cut a scope, by the owner's decision.
> `hill.json` has no status for that: a scope is `uphill`, `downhill` or
> `done`. Ask: a `cut` status for a scope in the hill-chart schema
> (`hill-chart.json`), accepted by `validate-pitch.sh`, settable by `/hill`,
> and read by `/cooldown` and the cooldown report as "cut by decision", not
> as unfinished work. The driver should never set it; only the owner's
> decision does.

Working claim:
> specs/hill-chart-cut-status/{spec.md,plan.md,tasks.md} record that the
> schema, the validator, `/hill` and the driver already meet the ask on
> master (commit 8feba49, issue #609) and build the rest as FR-1..FR-13:
> `/cooldown` sets cut scopes aside in all three outcomes and names them in
> the bet log line; the `cooldown-report` agent reads `hill.json` and writes a
> "Scopes cut by decision" section, never carryover; the `cycle-retro` agent
> reports a cut as the owner's decision; the guides explain the `cut` status
> beside the cut line of `tasks.md`; one contract test pins every reader, the
> hand-kept copies and the driver's two chart writes.

Mismatches:
  - none that drops or reverses a requirement of the issue. Two differences
    are recorded in plan.md ("Where this differs from the issue"): the status
    is not added, since it exists; and the cycle retro, which the issue does
    not name, is included as the other reader of a closed cycle's chart. The
    driver is not changed: the issue's sentence about it already holds and is
    covered by the driver suite. One question is left to the owner (plan.md,
    "Follow-up for the owner").

Verdict: aligned
Confidence: high

Checked by re-reading issue #630 in full against spec.md, plan.md and
tasks.md, and by reading on this branch: the schema, both copies of the
validator, the five Shape-Up commands, the four Shape-Up agents in both
authored copies, the four pitch and retro templates, the driver's hill
functions and its "#609 part 4" tests, `docs/auto-build.md` ("A Phase That
Skips Its Tasks", "Hill Chart") and `docs/shape-up-workflow.md`.
