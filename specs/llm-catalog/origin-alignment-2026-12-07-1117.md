# Origin alignment check — llm-catalog (S10, the re-check of PR 582)

Date: 2026-12-07 11:17 EST

This supersedes the 2026-12-06 23:22 record. The re-check of PR 582 at
`aec9814` found all five findings of the review fixed, and one new nit: the
gate read before each selection used the catalog the run started with, so it
saw a changed test record but not a model changed in the catalog file.

That fell short of the owner's ruling of 2026-12-06 ("Check before each
selection"), whose purpose is that a target whose test no longer stands is
skipped. It is fixed under that ruling, with no new one, and
`origin/2026-12-06-s10-review-rulings.md` now says so. FR-25's S10 review
note says what the check reads. No requirement is removed.

Origin sources: those of the 23:22 record. Nothing new from the owner since
then.

## What changed, and where it stands

| The finding | Delivered in |
|---|---|
| The gate read the catalog the run started with | `rc_llm_catalog_reload` (`scripts/lib/routing-config.sh`) parses the catalog again; `rt_refresh_llm_gates` (`scripts/cooldown-supervisor.sh`) calls it in the supervisor's own shell before each selection, so the gate and the launch identity journaled later both follow an edit |
| A catalog that becomes invalid during a run | `rc_llm_gates_refresh` refuses every llm profile, naming the catalog; the other profiles keep routing. At startup, an invalid catalog still stops routing for the whole registry, as the guide says |

## Mismatches

- **The profile's identity tuple keeps the startup derivation for the
  run.** A model edited during a run changes the target's launch identity,
  which the gate and the journal follow. The profile's identity tuple, which
  keys its context-limit observations, stays the one the run started with,
  as the tuple is the run's executable identity. The next run derives it
  from the catalog as it is then.
- **Carried by the 2026-12-06 23:22 record, unchanged.**

Every requirement #400 specifies is built; its slices S1 to S10 are each
their own pull request.

Verdict: aligned
Confidence: high
