# Origin alignment check — review-snapshot-evidence

Checked 2026-12-26 00:26 UTC by the orchestrating session (not by the owner),
after the final code review changed spec.md and plan.md.

Origin: specs/review-snapshot-evidence/origin/2026-12-25-snapshot-stop.md
(a note of what is known about one intermittent stop; there is no issue; the
reviewer it quotes is a separate agent, not the owner)

Origin claim:
> One stop seen once, reason unknown. Best guess, not proven: the snapshot
> pipeline of scripts/review-round-runner.sh fails when the reading tar
> stops before the writer's padding arrives. Asked of any fix: record which
> side of the pipe failed and its error output; let the result decide, not
> the exit code alone, without hiding a copy that is really incomplete; and
> have the driver suite print the PARK line of a run that ends with an
> unexpected exit code.

Working claim:
> spec.md binds the three requests as FR-1 to FR-10 in one phase. The
> snapshot is made in three steps with no pipe between the archive's writer
> and reader; a failed step is named with its status and error output on
> stderr and in snapshot-error.txt in the review directory; assert_exit of
> the driver suite prints the stop lines of the last captured output. The
> spec states that the cause is not proven and forbids any text that says
> the stop was fixed.

Mismatches:
  - The second request reads "if every file arrived, the copy should count
    as done". The spec does not compare the copy with the project. It
    removes the pipe instead, so that a step cannot report a failure caused
    by another step's reading, and keeps every step's own failure fatal
    (spec.md, D1). The purpose of the request (a complete copy is not
    refused because of the pipe; an incomplete copy is never accepted) is
    met; its literal mechanism is not built. Recorded as a decision taken
    without the owner.

Verdict: aligned
Confidence: high

What changed since the record of 2026-12-25 21:38: a step's error output is
held in memory and not on the disk that may be full; the project that is not
a git repository has a test for a failed archive; the check of assert_exit is
in the review-loop suite, where it runs after this feature is merged too; and
control characters are dropped from the text. All serve the first and third
request. The mismatch above and the verdict stand.
