# Origin alignment check — driver-incomplete-and-manual-commit

Checked 2026-12-25 06:33 UTC by the orchestrating session (not by
the owner), after the follow-ups of the external review of PR #643 changed
spec.md.

Origin: https://github.com/gosha70/code-copilot-team/issues/629; the owner's
standing instruction for this batch; the two stops of the issue #630 run as
its ledger records them; and the external review of PR #643 (a separate agent,
not the owner).

Origin claim:
> Issue #629 collects auto-build driver stops that needed a person's hands.
> Two are taken here: (1) the run should stop for what a build session said it
> could not do before it spends test-fix sessions; (2) after a person commits
> the missing work, `--resume` should continue the phase from it, reviewed as
> part of the phase, with no new build session. The review of PR #643 adds:
> when the branch was rebased or amended while the run was stopped, the stop
> must say how to go on, and must not list other people's commits as made by
> hand; and a changed file with a non-ASCII name must match its task row.

Working claim:
> spec.md binds (1) as FR-1 to FR-4 and (2) as FR-5 to FR-12, the records as
> FR-13 to FR-16 and the documentation as FR-17. FR-7, FR-10, FR-15, FR-16 and
> SC-14 now say what happens when the phase's start is no longer in the
> branch's history: the way on is given, the start is not moved, and no commit
> is listed as made by hand.

Mismatches:
  - The issue's text does not list these two stops. Both came with the
    orchestrating session's task, as the first record says.
  - The rest of the issue is not built here, so the pull request closes no
    issue.

Neither reverses anything the issue or the review asks for.

Verdict: aligned
Confidence: high

Checked by reading the issue, the review's comments in full, and the spec.md
and driver changes since the record of 2026-12-25 01:30 UTC.
