# Origin alignment check — completion-claim-label

Checked 2026-12-26 03:39 UTC by the planning session (not by the
owner), after spec.md and plan.md were written.

Origin: issue 649, copied to
specs/completion-claim-label/origin/2026-12-25-issue-649.md (filed by the
owner's account), and the batch instruction in
specs/completion-claim-label/origin/2026-12-25-batch-instruction.md

Origin claim:
> Part 2 of issue 649: no record marks the turn where an agent says "done"
> or whether that held. Add a label such as completion_claim_contradicted to
> the judge rubric and to human_label, so the judge's agreement with a person
> can be computed the same way as for the existing labels. Report the figure
> as an estimate, with the agreement number beside it. It needs its own
> spec, because it changes the judge rubric and the label schema, and it
> depends on judge quality.

Working claim:
> spec.md adds two yes/no labels on the user's turn to the rubric file and
> its one prompt, stores them in two new tables beside heuristic_label and
> human_label so that an existing store opens in place with nothing lost,
> adds them to the sample CSV and the import (which deletes a person's
> labels only on a wholly blank row), appends them to the agreement report
> computed as for the nine labels, and adds one line that gives the rate
> with its counts and both agreement figures, or says there is no estimate.
> The judge run and the hand labels are the owner's, as a procedure in the
> cookbook; the build runs no model.

Mismatches:
  - The issue names one label; the spec has two, because one gives no rate
    per claim or hides the disagreement about whether there was a claim
    (spec.md, "Two labels, not one"). The issue's wording, "a label such
    as", leaves this open.
  - The issue says "to human_label". The labels are not columns of that
    table: a column would force the store to be recreated, which deletes
    the labels a person typed. They are stored in a table of their own and
    typed through the same CSV (spec.md, decision 2). The purpose, a
    person's labels compared with the judge's in the existing way, is met.
  - The feature delivers the means and a procedure, not a measured figure:
    that needs a judge run and hand labels on the owner's store. The pull
    request is set to close issue 649 on the reading that the issue asks for
    the means (spec.md, decision 6); the owner may read it otherwise.

Verdict: aligned
Confidence: medium

Medium because the second and third points are the planner's reading of the
issue and the owner has not seen them. Checked by reading the issue, the
rubric file, the judge runner and parser, the human-label sample and import,
the agreement module, the schema version history and the re-ingest path.
