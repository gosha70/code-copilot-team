# Deliberate divergence from the origin — ide-review-view

Written 2026-12-23 by the planner of this batch. **The owner has not read or
confirmed this.** It is here so that the divergence is visible at every gate
and in the pull request, where the owner can accept or reject it.

## What diverges

Issue #532 asks for a local review view and then a thin VS Code companion
extension. This feature builds the review view and not the extension.

## Why

1. The issue orders the work in those two steps itself ("Start with ...
   Then add ..."), so the view is a complete first increment.
2. The batch runs with nobody at the machine and may not start the owner's
   editor. An extension could be written, but only its pure functions could
   be tested; the repository's rule is that an executable artifact is run at
   least once before it is committed. An extension that has never run in an
   editor would be an unverified claim of "done".
3. The task for this issue said to leave the extension out in that case, and
   that a pull request which does not complete every MVP acceptance item
   must not close the issue.

## What follows from it

- `automation.json` has `"pr": {"closes": "none"}`. Issue #532 stays open.
- `spec.md`, "What this delivers of #532", lists each MVP acceptance item
  and what remains, and the follow-up work for the owner to file.
- If the owner does not accept this split, the resolution is theirs:
  rescope, or hold the pull request until the extension exists.
