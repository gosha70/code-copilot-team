# Tasks: harness-refinement-loop (#550)

The owner adopted the D1–D11 planning defaults on 2026-12-23 and
confirmed human review of every guardrail diff in every version.
Option 1 is authorized for planning only. This draft has no build tasks.

## Remaining steps

1. Review the proposed first behaviour, fixture, regression cases and
   aggregate launch budget in `plan.md`. Grant implementation and paid-run
   approval separately before those activities start.
2. In an authorized pilot, verify that results from two separate plugin
   copies compare cleanly, and report the observed cost and any regressions.
3. If a real candidate later lands, record the landing SHA and use the
   verified D8 workflow for the accepted lesson. Keep every decision
   and its evidence in the run record.

Issue #550 tracks implementation. Epic #552 tracks the cross-repository
work. D11's later auto-apply choice is deferred until the pilot has evidence.
