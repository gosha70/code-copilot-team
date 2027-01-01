# Origin alignment check: product-build-benchmark (after reading the Claude Code documentation)

Date: 2027-01-01 04:17 UTC

Supersedes the record of 2026-12-31 23:29. The same origin sources: issue 658 and `origin/2026-12-31-owner.md`.

## What changed since, against the origin

- The job, the four arms, the checklist, who judges and what is reported are unchanged.
- Every arm gets one file of common settings. The models behind the aliases in CCT's agent files are pinned, so that all
  arms build on the builder the owner chose. Issue 658 asks to "pin model/backend ... configuration".
- That pin shows that two of the owner's decisions do not fit together: this builder in every arm, and CCT as shipped. The
  plan says so and leaves it to the owner (point 1 of `arms.md`).
- CCT's permission lists are kept and its mode is changed from `dontAsk` to `default` in every arm, so that CCT can ask
  its questions. This is a departure from CCT as its `balanced` tier ships; the owner is asked to confirm it, and the
  report says it.
- The account's own connectors and the publishing tool are switched off in every arm.

## Mismatches

Unchanged from the 17:00 record: one whole product and not a suite of small features, and judgement by hand and not
by executable checks, both by the owner's later instruction; repetitions decided after the pilot; the existing
benchmark harness is not reused; tokens are also shown as dollars; no one-page summary and no partner guide.

Verdict: aligned
Confidence: medium
