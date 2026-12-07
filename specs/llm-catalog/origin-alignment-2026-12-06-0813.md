# Origin alignment check — llm-catalog (S9, merged with master after S8)

Date: 2026-12-06 08:13 EST

This supersedes two records: the 2026-12-05 10:13 record (S8's, which
master brought in) and S9's own record of 2026-12-03 08:29. S9's branch
has merged master, after S6, S7 and S8 merged (#560, #569, #577) and after
the two routing fixes (#579, #580).

The merge combined the two `origin:` lists in `spec.md`: S9's
`origin/2026-12-03-s9-rulings.md` now sits with S6's re-check and the S7
and S8 review rulings. The body of the spec merged without a conflict.
S9's notes on FR-6, FR-26, D14 and D15 sit beside the S6–S8 notes. No
requirement is removed.

Origin sources: those of the two superseded records. Nothing new from the
owner since then.

## What changed, and where it stands

- **S9's delivery stands as the 2026-12-03 08:29 record lists it:**
  - FR-6 and D15: `cct harness start` and `cct harness exec`;
  - FR-26 and D14: Studio's edits and page;
  - ruling 4: the LLMs tab;
  - FR-7;
  - FR-28.
- **S6–S8's delivery stands as the 2026-12-05 10:13 record and its
  predecessors list it.**
- **The merge itself changed two counts:**
  - llm-launch is 306, from master, since S9 changed no launch test;
  - llm-cli is 240: S9's 15 tests over master's 225, which master had
    left unchanged.

  `tests/test-counts.env` and `docs/repo-structure.md` say the same.

## Mismatches

- **S9's own, unchanged:**
  - `cct llm edit` is new in FR-6's list of commands;
  - `cct harness start` leaves the static check of the target to the
    launcher;
  - D14's "never spawns a harness" holds with each harness's
    `--version` check;
  - a first edit makes the CCT home 0700.
- **Carried by the 2026-12-05 10:13 record, unchanged:**
  - the mechanism of S8's ruling 2;
  - S8's and S7's own mismatches.

Verdict: aligned
Confidence: high
