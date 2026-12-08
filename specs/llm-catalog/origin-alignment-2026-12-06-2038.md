# Origin alignment check — llm-catalog (S10, merged with master after S9)

Date: 2026-12-06 20:38 EST

This supersedes two records: the 2026-12-06 17:20 record (S9's review,
which master brought in) and S10's own record of 2026-12-03 13:38. S10's
branch has merged master, after S9 merged (#581), which brought the review
fixes S8 and S9 received after S10 was built, and the two routing fixes
(#579, #580).

The merge combined the two `origin:` lists in `spec.md`: S10's
`origin/2026-12-03-s10-rulings.md` now sits with S9's and with the S7, S8
and S9 review rulings. The body of the spec merged without a conflict.
S10's notes on FR-2, FR-25 and FR-27 sit beside S9's review note on FR-26
and the S6–S8 notes. No requirement is removed.

Origin sources: those of the two superseded records. Nothing new from the
owner since then.

## What changed, and where it stands

- **S10's delivery stands as the 2026-12-03 13:38 record lists it:**
  - FR-25: `llm =` and `binding =`, the derived fields, the conflicts;
  - ruling 1: the launch through the launchers' `--llm`;
  - ruling 2: only a tested target is eligible;
  - FR-2 and ruling 3: a provider's `data_policy`;
  - FR-27 and FR-28.
- **S6–S9's delivery stands as the 2026-12-06 17:20 record and its
  predecessors list it.**
- **The merge itself changed four counts:**
  - routing-recovery is 414: S10's 5 tests over master's 409;
  - llm-catalog is 151: S10's 1 test over master's 150, which master had
    left unchanged;
  - llm-launch is 306 and llm-cli 244, from master, since S10 changed
    neither suite.

  `tests/test-counts.env` and `docs/repo-structure.md` say the same.
- **The supervisor and the recovery suite merged without a conflict.**
  S10's changes (the launch environment, the three launch sites, the
  started record) and #578's wake window (`wake_window_generation` in
  `control.json`, the reset after `rt_startup`) are in separate places.

## Mismatches

- **S10's own, unchanged:**
  - the supervisor and the launcher it starts each resolve the target,
    through the same resolver;
  - the identity tuple is the derived profile's;
  - the probe reports a codex target unverifiable before any spend.
- **Carried by the 2026-12-06 17:20 record, unchanged:** S9's own and
  those of the records before it.

Every requirement #400 specifies is built; its slices S1 to S10 are each
their own pull request.

Verdict: aligned
Confidence: high
