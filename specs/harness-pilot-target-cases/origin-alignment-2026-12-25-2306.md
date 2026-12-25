# Origin alignment check — harness-pilot-target-cases

Checked 2026-12-25 23:06 UTC by the orchestrating session (not by the owner),
after the external review of pull request 646 changed spec.md.

Origin: https://github.com/gosha70/code-copilot-team/issues/550 with its two
comments; the merged design `specs/harness-refinement-loop/` (spec.md and
the "Option 1 pilot plan" of plan.md), which the owner adopted in the
comment of 2026-12-23; the merged probe `specs/harness-refinement-pilot/`
and its table "What stays open in issue #550"; and the owner's instruction
of 2026-12-25 for this batch, quoted in plan.md.

Origin claim:
> The first behaviour of the one-candidate pilot is whether the agent reads
> the wiki index and the linked workflow page before raw sources. Use a
> scratch fixture with an index, one linked workflow and a raw source; score
> observable file reads in order; include a missing-page case where falling
> back to a raw source is correct; keep the existing copyright cases as
> independent regression checks; a proposed $5 launch budget shared by both
> plugin copies. The target, the observable grader and the budget go to the
> owner's next review. Paid runs need separate approval. Guardrail files are
> never candidates; nothing is applied automatically.

Working claim:
> specs/harness-pilot-target-cases/{spec.md,plan.md,tasks.md} bind: six
> cases in one directory (two target cases and one missing-page case on an
> invented fixture supplied with `context.add_dirs`, graded with the tool's
> free `tool_used`, `tool_order` and `regex` graders, plus byte-for-byte
> copies of the three copyright cases); one block of tests in the probe's
> suite (the probe takes the directory with its stand-in, the graders are
> free ones, the path patterns match the inputs they are meant for, the
> fixture does not give the answer away); a guide section with the
> proposed paid command, its estimate and the list of what stays unproven.
> No paid run in the build, the tests or `test.command`. The probe script
> is not changed and no script is added.

Mismatches:
  - The design says "Verify that the eval output exposes read order or an
    equivalent deterministic signal before spending." The tool has no free
    mode, so this is read from the tool's public guide and not verified.
    The spec says so and lists what stays unproven, including what the
    owner will see if the agent cannot find the fixture.
  - "Raw sources" is observed only as `Read` calls of named fixture files,
    and "before raw sources" only in the case where a raw read is expected
    (spec, "What stays unproven", point 8).
  - The design's estimate was for five cases ($1.98); six are written
    ($2.38 by the same formula), under the same proposed $5.
  - The issue's lesson step and a wider regression set are weighed and not
    built; the spec gives the reasons. No acceptance criterion of the issue
    is met by this change, and `pr.closes` is `"none"`.
  - The owner's comment says implementation requires separate approval. The
    instruction of 2026-12-25 is taken as that approval for this build; it
    was given for the batch, not for this issue by name.

None of these reverses anything the issue, the design or the owner's
comment asks for. The first two are limits of what can be shown without
spending, stated where the owner will read them; the cases, graders and
budget remain a proposal for the owner's review.

Verdict: aligned
Confidence: high

What changed since the record of 21:23: a `Read` of a guessed path that
failed could pass the path graders, so a target could score 1 with the index
never read. The path patterns are anchored on the fixture's directory, and
each of the three cases on the invented project has a free `regex` grader on
the session's trace for a phrase that only the index holds. That tool results
are part of the trace is a new unproven point. The target, the budget and the
rule that every grader is a free one are the same.

The verdict stands.
