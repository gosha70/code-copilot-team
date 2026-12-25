# Origin alignment check — hill-chart-cut-status

Checked 2026-12-24 20:44 UTC by the orchestrating session of the batch (not
by the owner), after the code review of the built branch. It replaces the
record of 03:17 UTC, which went stale when the review fix (commit 48b8ad4)
corrected the last bullet of FR-10 in spec.md.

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

What changed since the last record: how the guide tells an owner to leave
out a phase whose scope was cut. FR-10 said the driver decides what to build
"from `tasks.md` alone" and that the owner "also changes `tasks.md`". The
code reviewer showed that the first is not true when `phases.phases` is set,
and that the obvious change, a cut line over all of a phase's tasks, does
not skip the phase. FR-10 now says what to remove and renumber. This is
documentation of what the driver already does; no behaviour and no
requirement of the issue changed, and the driver is still not touched.

The verdict stands. Checked by re-reading issue #630 against the changed
FR-10 and the guide.
