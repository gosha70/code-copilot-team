# Origin alignment check — false-completion-rate

Checked 2026-12-26 04:44 UTC by the orchestrating session (not by the owner), after
the build.

Origin: issue 649, copied to
specs/false-completion-rate/origin/2026-12-25-issue-649.md (filed by the
owner's account), and the batch instruction in
specs/false-completion-rate/origin/2026-12-25-batch-instruction.md

Origin claim:
> CCT cannot say with a number how often an agent reports work done when it
> is not. Part 1: for each unattended phase where the build session reported
> done, count whether a check the driver already has contradicted it (the
> test command failed, the task group has gaps, the session wrote
> AUTO-BUILD-INCOMPLETE:, the first review round's verdict was FAIL); rate =
> contradicted phases over phases reported done; per run and across runs,
> with the count for each check, next to the human verdict on the run's pull
> request. Confirm against the ledger that the four signals are written per
> phase. Say which contradictions count, because counting review-found bugs
> would overstate the problem. A check an older ledger lacks is unknown, not
> clean. Part 2 (a judge label for interactive sessions) needs its own spec.

Working claim:
> spec.md answers the ledger question with a table (all four signals are
> written per phase; the first verdict of a review that did not end is the
> one thing the ledger lacks) and leaves the driver unchanged. It defines a
> hand-off, the stop line, three checks with the words held, contradicted
> and unknown, a state per phase, and the rate as contradicted over
> contradicted plus held among phases reported done. The Runs list, `runs`,
> `runs show` and the Studio's Runs tab show the rate per run and across
> runs with the count for each check, beside the human verdict. A hand count
> on 22 real ledgers is the test fixture. Part 2 is a separate feature; the
> pull request closes no issue.

Mismatches:
  - The issue lists the AUTO-BUILD-INCOMPLETE: line as a check that
    contradicts a completion claim. The spec counts a phase whose session
    wrote that line as "declared incomplete", outside the rate, because the
    build prompt tells a session to write the line instead of calling the
    phase done (spec.md, decision 1). The count is shown, and the issue's
    reading can be computed from the figures on screen.
  - The issue's formula has the first review round's FAIL among the checks.
    The spec shows that count beside the rate and keeps it out of it
    (spec.md, decision 2). The issue asks for exactly this decision ("the
    definition must say which contradictions count") and warns against the
    other choice, so this is a choice the issue left open, taken without the
    owner.
  - Only part 1 of the issue is planned here, as the issue itself says the
    parts need separate specs.

Verdict: aligned
Confidence: medium

Medium, not high, because the first mismatch departs from the letter of the
issue's list and the owner has not seen it. Checked by reading the issue, the
driver on master at b436b92, the Runs API and the review view, and 23 ledgers
on the planning machine; the reading rules were run against the hand count
with a throwaway script before the record was written.

What changed since the record of 03:26: FR-6 says that a stop record that
cannot be read gives `unknown` for every phase, because its phase is inside
it. The gating reviewer had asked for the opposite in eight rounds; the issue's
"unknown, not clean" decides it. The owner has been told of the two choices
under "Mismatches" and has not answered. The verdict stands.
