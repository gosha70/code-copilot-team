# Origin alignment check: product-build-benchmark (after the second review of PR 692)

Date: 2026-12-31 18:30 UTC

Supersedes the 17:00 record. The same origin sources, and the owner's decision on the builder added to
`origin/2026-12-31-owner.md`.

## What changed since 17:00, against the origin

- The builder is pinned as the owner said: `claude-sonnet-5` at `medium`, in every arm and in the driver's sessions.
  Issue 658 asks to "pin model/backend ... configuration".
- Every attempt records what is in effect on its own machine and which models really answered. Issue 658 asks to
  "record ... actual model/tool usage".
- The no-billing rule of the owner is checked on every launch and passes only on a plan login.
- The milestone is signed only after a trial that passed, or as a recorded override.

## Mismatches

Unchanged from the 17:00 record: one whole product and not a suite of small features, and judgement by hand and not
by executable checks, both by the owner's later instruction; repetitions decided after the pilot; the existing
benchmark harness is not reused; tokens are also shown as dollars; no one-page summary and no partner guide.

Verdict: aligned
Confidence: medium
