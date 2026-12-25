# Origin alignment check — supervisor-launch-and-stops

Checked 2026-12-25 16:24 by the planning session (not by the owner),
when the bundle was written.

Origin: https://github.com/gosha70/code-copilot-team/issues/629 ("Also seen,
smaller", second bullet; open, no comments); pull request
https://github.com/gosha70/code-copilot-team/pull/643 ("Seen while doing
this", item 2; merged); the owner's instruction for this batch. Both passages
are copied in origin/2026-12-25-issue-629-and-pr-643.md.

Origin claim:
> The supervisor always launches the driver with `--resume`, so it cannot
> start a run that has no ledger yet. And it can take a stop for a usage
> limit: if the session's words include one like "quota", it waits and
> restarts instead of stopping. Expected: the supervisor can start a run, and
> a stop that needs a person is left for the person, while a real usage limit
> is still waited out.

Working claim:
> spec.md binds the launch as FR-1 to FR-6, the reading of a driver exit as
> FR-7 to FR-16, the one message that gives a way on as FR-17 and the
> documentation as FR-18, in one phase that changes
> scripts/cooldown-supervisor.sh, its suite and three pages.

Mismatches:
  - The issue says the first launch "has to be the driver itself, and the
    supervisor takes over after the first park". That sentence describes the
    workaround, not what is wanted; the plan lets the supervisor make the
    first launch and keeps the workaround working.
  - The pull request names the word "quota". The plan covers every word of
    the supervisor's pattern and every driver exit the same search misread
    (a milestone pause, a refused resume, a landed run), because they are
    one search. Routed mode's own classifier has the same kind of defect and
    is left out; spec.md says so and why.
  - The task also named the quoted file names in the delegation packet's
    scope check, to be included only if the fix was as small as the driver's.
    It is not, and it is left out; spec.md gives the reason.
  - The pull request closes no issue: the rest of issue #629 is not built
    here.

None reverses anything the origin asks for.

Verdict: aligned
Confidence: high

Checked by reading the issue, the pull request, the supervisor and the
driver, by reproducing both defects on this branch, and by running a
prototype of the design against the supervisor's suite, the four routing
suites and the real driver with mock sessions.
