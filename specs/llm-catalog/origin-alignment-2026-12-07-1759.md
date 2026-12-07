# Origin alignment check — llm-catalog (S10, the second re-check of PR 582)

Date: 2026-12-07 17:59 EST

This supersedes the 2026-12-07 11:17 record. The re-check of PR 582 at
`d1f1661` found the previous nit fixed and nothing blocking, and one
follow-on nit that fix opened: the check before each selection followed an
edit of the catalog, but the run's record of the profile did not. The owner
ruled on 2026-12-07 ("Fix it here"), recorded in
`origin/2026-12-06-s10-review-rulings.md`; FR-25's S10 review note states
the rule. No requirement is removed.

Origin sources: those of the 11:17 record, and the owner's ruling of
2026-12-07.

## What changed, and where it stands

| The finding | Delivered in |
|---|---|
| An edited and re-tested target launched on values its run's record did not show | `_rc_llm_tuple_fields` (`scripts/lib/routing-config.sh`) derives the fields a profile's identity tuple takes from the catalog as it is then, as `_rc_derive_llm` and `rc_profile_tuple` do; `rc_llm_gates_refresh` refuses, for the rest of the run, a profile whose fields differ from the ones the run started with, naming them |

An edit outside those fields (an endpoint's auth header) that is tested
again still launches, and the launch identity journaled follows it, as the
11:17 record describes.

## Mismatches

- **The 11:17 record's mismatch is resolved.** That record noted that a
  profile's identity tuple kept the startup derivation while its target
  could be edited during the run. A profile whose tuple fields change is now
  refused for the rest of the run, so the tuple a run records is the one it
  launches with.
- **Carried by the 2026-12-06 23:22 record, unchanged.**

Every requirement #400 specifies is built; its slices S1 to S10 are each
their own pull request.

Verdict: aligned
Confidence: high
