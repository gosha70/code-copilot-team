# Origin alignment check — driver-incomplete-and-manual-commit

Checked 2026-12-25 01:30 UTC by the orchestrating session (not by
the owner), after the code review changed spec.md and plan.md.

Origin: https://github.com/gosha70/code-copilot-team/issues/629; the owner's
standing instruction for this batch; and the two stops of the issue #630 run
as its ledger records them.

Origin claim:
> Issue #629 collects auto-build driver stops that needed a person's hands;
> each can be fixed on its own. Two are taken here: (1) the run should stop
> for what a build session said it could not do before it spends test-fix
> sessions; (2) after a person commits the missing work, `--resume` should
> continue the phase from it, reviewed as part of the phase, with no new
> build session.

Working claim:
> spec.md binds (1) as FR-1 to FR-4 and (2) as FR-5 to FR-12, the records as
> FR-13 to FR-16 and the documentation as FR-17, in one phase. The review
> narrowed (2): a file counts as a person's work only when a commit neither
> the driver nor a session made changed it; a phase does not land on a file
> that only an earlier attempt changed, because the review would not show it;
> and commits by hand are not listed when the range has a merge.

Mismatches:
  - The issue's text does not list these two stops. The first is recorded as
    open in specs/driver-unattended-stops/spec.md; the second was seen later
    in the #630 run. Both came with the orchestrating session's task.
  - The rest of the issue is not built here, so the pull request closes no
    issue. spec.md says what stays open.

Neither reverses anything the issue asks for. The narrowing keeps the review
gate whole; it takes no asked-for behaviour away.

Verdict: aligned
Confidence: high

Checked by reading the issue, the two review rounds, and the spec.md, plan.md
and driver changes since the record of 16:27.
