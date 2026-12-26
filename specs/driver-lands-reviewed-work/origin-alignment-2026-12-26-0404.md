# Origin alignment check — driver-lands-reviewed-work

Checked 2026-12-26 04:04 UTC by the orchestrating session (not by the owner),
after the final code review changed spec.md and plan.md.

Origin: https://github.com/gosha70/code-copilot-team/issues/629 (the issue
the work belongs to); the task of 2026-12-25 and the two pull-request
descriptions kept in origin/2026-12-25-unreviewed-work.md; the owner's
instruction for the batch, quoted there.

Origin claim:
> The driver promises that what a phase lands was tested and reviewed, and two
> cases break it: a rerun on a fresh ledger over an earlier attempt's commits
> lands that attempt's files with no review having seen them; and a phase
> marked done is skipped on --resume without a look at the branch, so a run
> can land without a completed phase's work or with commits no review saw.
> Wanted: the smallest rule that makes the promise true in both cases without
> breaking the runs that are legitimate today; a rerun whose earlier attempt
> was reviewed to PASS must not be stopped or built again; prefer what needs
> no person when the work can simply be reviewed; every new stop tells a way
> on that was followed to its end; no gate is weakened.

Working claim:
> spec.md binds the first case as FR-1, FR-2, FR-4 and FR-14 (the review
> starts before an earlier attempt that no review record follows; a reviewed
> one runs as today; the stop that named such files goes, because the review
> now shows them), and the second as FR-3 and FR-5 to FR-10 (a completed
> phase's commits are checked on --resume and a failed check refuses it with
> a way on; what changed after the run's last review is put in the next
> phase's review or reviewed before landing). FR-11 to FR-13 are the records,
> FR-16 the documentation. Old ledgers are read with fallbacks (FR-1, FR-5,
> FR-6).

Mismatches:
  - FR-17 (a start without --resume over a ledger that exists is refused) is
    not in the origin. The coordinator passed it on from another group's
    planner while this was planned, with the condition that it be taken only
    if small; it is one refusal and one scenario.
  - One new ledger field (reviewed_head) is added, where the task asks to
    keep to what the ledger records if that suffices. It does not suffice: a
    recovery review is not tied to a commit there. Decision 7 of the spec.
  - Two existing scenarios change: the earlier feature's SC-12 expects the
    stop FR-14 removes, and its amended-commit scenario gets another fixture
    with the same assertions (SC-3, SC-7).
  - Issue #629's own five items are not built here, so the pull request
    closes no issue.

None reverses anything the origin asks for.

Verdict: aligned
Confidence: high

Checked by reading the issue, the task, both pull-request descriptions, and
spec.md and plan.md as written, and against the prototype's runs.

What changed since the record of 2026-12-25 21:45: the caps are checked after
the review before landing, as at a phase gate (FR-18); a later review that a
person accepted no longer makes the pull request body and the run report call
the phase bypassed, and is listed on its own (FR-19); the rule for which of
two review starts wins has a scenario (SC-18). The prototype's patch is out
of this directory. All serve the same origin: what a run lands was reviewed,
and the records say truthfully by whom. The verdict stands.
