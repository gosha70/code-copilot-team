---
date: 2026-12-07
speaker: owner (gosha70), in the orchestrating Claude Code session
subject: how issue #583 is to be planned and built
---

# Owner instruction — plan and auto-build #583

Verbatim, typos included:

> Please review and plan the auto-build of this enhancment:
> https://github.com/gosha70/code-copilot-team/issues/583
>
> I would like you to try to build this without a human in-the-loop (CCT
> should have enough capabilities for doing autonomous build) - for the
> second code review use DeepSeek; the plan and build must be done under
> the single orchestration but by different specialized agents/sessions.
> You are  allowed to create a worktree, commit, and push, BUT NOT MERGE
> !!!!

## What the orchestrating session took from it

These are the session's readings, not the owner's words:

- **No human in the loop** is read as the `unattended` auto-build profile:
  admission control, a finalized `verification.yaml`, fail-closed
  termination instead of parking, `merge.enabled: false`.
- **Plan approval is delegated.** The Plan Approval Gate is normally a
  human gate. The owner asked for the plan and the build to run under one
  orchestration with no human in the loop, so the orchestrating session
  reviews the plan agent's bundle and marks it approved, and says so in
  `plan.md`. The owner reviews everything at the pull request, which is
  never merged by the run.
- **"This enhancement" is the whole issue.** The repository's rule is that
  a merged pull request fully addresses its issue, so the seven slices the
  issue proposes are phases of one run and one pull request, not seven
  partial pull requests against #583.
- **Second code review = DeepSeek** is read as the cross-provider gating
  reviewer of every phase (`review.reviewers[0].provider: deepseek`). The
  first review is a Claude review specialist, a different session from the
  builder.
- **Different specialized agents/sessions:** the `plan` agent writes this
  bundle; fresh headless build sessions started by
  `scripts/auto-build-loop.sh` write the code; reviewers are separate
  again.
- **Commit and push are allowed; merge is not.** No tag, release or
  package publication is part of this run either.
