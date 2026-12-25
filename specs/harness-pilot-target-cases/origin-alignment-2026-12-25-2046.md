# Origin alignment check — harness-pilot-target-cases

Checked 2026-12-25 (UTC time in the file name) by the planner of the batch
(not by the owner).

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
> copies of the three copyright cases); a Node checker that applies the
> case format and the grader pass conditions of the tool's public guide,
> without a model; tests of both on hand-made traces and through the probe
> with its stand-in; a guide section with the proposed paid command, its
> estimate and the list of what stays unproven. No paid run in the build,
> the tests or `test.command`. The probe script is not changed.

Mismatches:
  - The design says "Verify that the eval output exposes read order or an
    equivalent deterministic signal before spending." The tool has no free
    mode, so this is verified only against the tool's public guide and by
    applying the guide's pass conditions to hand-made traces. The spec says
    so and lists it first among what stays unproven.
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
