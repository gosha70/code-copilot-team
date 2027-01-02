# Origin alignment check: product-build-benchmark (after the review in depth)

Date: 2027-01-02 14:23 UTC

Supersedes the record of 2027-01-02 02:45. The same origin sources: issue 658 and `origin/2026-12-31-owner.md`.

## What changed since, against the origin

- The job, the four arms, the checklist, who judges and what is reported are unchanged.
- Two rules of the operator are stricter, so that no arm gets a permission another one is refused.
- The tools find more: overrides of the decided settings, other instruction files, a driver's file that is not as
  decided, and more ways to a billed call. This serves the owner's rule that nothing is billed.
- The owner chose Sonnet 5.6 as the builder in every arm. It is what CCT's build agent runs on as shipped, so the two
  earlier decisions, one builder everywhere and CCT as shipped, fit together again.
- Every arm builds in the permission mode CCT's driver starts its sessions in, `acceptEdits`, and no longer in `default`.
  The arms are alike and the driver is as shipped. The owner confirmed it on 2027-01-01.
- Every launch of a model is checked before it starts, in the folder it runs in. A launch that cannot be
  written down is not made, and afterwards the record is held against the session files.
- The sandbox for shell commands is off in every arm, as Claude Code and CCT ship it. This serves the comparison of arms.
- A session that is taken up again keeps the stage of its plan: `plain-plan` cannot build before the customer approved
  its plan, and the approval of that very plan must be on record. Every launch is held to the lines it added to its session file and to
  the model it was given, and nothing of a launch runs on after its end. These keep the arms alike, as the owner asked.

## Mismatches

Unchanged from the 17:00 record of 2026-12-31: one whole product and not a suite of small features, and judgement by
hand and not by executable checks, both by the owner's later instruction; repetitions decided after the pilot; the
existing benchmark harness is not reused; tokens are also shown as dollars; no one-page summary and no partner guide.

Verdict: aligned
Confidence: medium
