# The instruction this plan was written under

Recorded 2026-12-23 by the planner. The planner did not hear the owner
directly: this is the instruction as the batch's planner brief states it.

> The owner's instruction for this batch (2026-12-22): plan and implement
> every open, unassigned issue without a human in the loop; agents may
> commit and push, never merge; the owner reviews the PRs by hand tomorrow.

The task given to this planner for issue #532 added:

> If the pull request will not complete every MVP acceptance item of the
> issue, the pull request must not close the issue: set `pr.closes` to
> `"none"` in `automation.json`, say in the spec which items it delivers and
> which remain, and list the remainder as follow-up work for the owner to
> file. A merged PR that says it closes an issue must fully address it.

and, on the VS Code extension:

> plan it only if it can be built AND tested here without publishing
> anything, without a marketplace account, and without launching the
> owner's real editor [...] If that cannot be done honestly, leave the
> extension out of this pull request and say so.
