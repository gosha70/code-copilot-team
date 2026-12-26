# Origin: two ways an auto-build run lands work no review saw

There is no issue for exactly this work. It comes from three places, quoted
below: the task the orchestrating session gave the planner on 2026-12-25,
the description of pull request #643 and the description of pull request
#645. Issue #629 is the issue those pull requests belong to; it stays open
whatever this pull request does. The owner's instruction for the batch is
quoted last.

The reviewers named in the quotes are separate agents, not the owner.

---

## The task, as the orchestrating session wrote it (2026-12-25)

> The problem. The auto-build driver (scripts/auto-build-loop.sh) promises
> that what a phase lands was tested and reviewed. Two cases break it:
>
> 1. A phase is rerun on a fresh ledger (`--start-phase N`) over an earlier
>    attempt's commits, and the rerun session changes something small.
>    `phase_task_check` counts the earlier attempt's files through the
>    allowance in `phase_task_gaps`, but the review's diff starts at the new
>    phase start, so files of the earlier attempt can be landed and pushed
>    with no review having seen them. Reproduced: exit 0, extra.sh in the
>    review request 0 times. The same happens when commits by hand come
>    before such a session. The empty-commit path already stops for this
>    (`hand_commit_problem`, SC-12 of specs/driver-incomplete-and-manual-commit).
> 2. A phase marked done is skipped on `--resume` without checking that its
>    commits are still on the branch, and `last_reviewed_ref` is written but
>    never read. After a reset, a rebase or a cherry-pick on a stopped run's
>    branch, a run can land without a completed phase's work, or with commits
>    no review saw. Reproduced in review of pull request 645: exit 0, the
>    session's file not on the remote, no session and no review run.
>
> What to decide and plan: the smallest rule that makes the promise true in
> both cases without breaking the runs that are legitimate today. The
> allowance exists for a reason (search the repository for wiki-studio cycles
> 14 and 15 and issue #609): a rerun whose earlier attempt was already
> reviewed to PASS must not be stopped or built again. Weigh at least: (a)
> stop and name the files, as the empty-commit path does; (b) show the review
> what it has not seen, for example by starting the review's diff before the
> earlier attempt or adding those files to the request; prefer the one that
> needs no person when the work can simply be reviewed. For case 2, weigh
> checking that the recorded phase commits (or their content) are on HEAD,
> and that nothing after the last reviewed commit lands unreviewed, against
> the review records the driver already keeps; keep it to what the ledger
> already records if that suffices, and make old ledgers work. If case 2
> turns out to need a much larger design, plan case 1 and say so honestly
> instead of forcing it.
>
> Every new stop must tell the owner a way on that you have followed to its
> end, under advisory and pr, and must agree with the messages the same run
> can already print (the lost phase start, the rejected push, the merge in
> the range). Do not weaken any gate.

## Pull request #643, "Seen while doing this, older than this change, not fixed", item 1

> **A rerun session can still land an earlier attempt's file without a
> review.** Start a phase on a fresh ledger over an earlier attempt's commits;
> if the new session changes one line, the task check counts the earlier
> files, and the review does not show them. Reproduced.

The same description, under "What still stops the run":

> The review must see everything a phase lands.

## Pull request #645, "Known and left alone"

> The driver skips a completed phase and does not check that its commits are
> still on the branch. That is older than this change; the guide now says so.

## The owner's instruction for the batch (2026-12-25, verbatim)

> continue working on the next issues. You are allowed to init a group of
> agents - each group works on each issue: you can use Fable for plan and
> final CR; otherwise - use Opus 5.6 with appropriate effort
