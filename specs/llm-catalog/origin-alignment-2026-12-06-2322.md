# Origin alignment check — llm-catalog (S10, the review of PR 582)

Date: 2026-12-06 23:22 EST

This supersedes the 2026-12-06 21:52 record. The review of PR 582 at
`ea4d339` found two things to fix before merge and three nits. The owner
ruled on the nits on 2026-12-06, and `origin/2026-12-06-s10-review-rulings.md`
records the rulings and the two fixes; `spec.md`'s `origin:` lists it. FR-25
gains an S10 review note. No requirement is removed.

Origin sources: those of the 21:52 record, and the owner's rulings of
2026-12-06 on the review of PR 582.

## What changed, and where it stands

| The finding | The ruling | Delivered in |
|---|---|---|
| The probe did not scrub an llm profile's credential | a defect: fixed | `scripts/lib/routing-probe.sh`: the target's credential, named by its variable, is scrubbed from the child's output, as `rt_launch_env` has the supervisor do |
| The new tests failed under a caller's gateway variables | a defect: fixed | the routing failover, delegation and recovery suites start without the caller's Anthropic gateway variables, as CI does |
| Nit 1: the gate read once per run | "Check before each selection" | `rc_llm_gates_refresh` (`scripts/lib/routing-config.sh`) and `rt_refresh_llm_gates` (`scripts/cooldown-supervisor.sh`), before the build, delegate and reconcile selections |
| Nit 2: a probe of an llm profile leaves a stamp | "The probe removes its stamp" | `rb_probe_stamps_remove` (`scripts/lib/routing-probe.sh`): only the stamps whose project is the probe's own directory |
| Nit 3: an invalid catalog stops all routing | "Say so in the guide" | `docs/llm-routing.md`; behaviour unchanged |

FR-25's ruling 2 of 2026-12-03 (only a tested target is eligible) now holds
for every selection in a run, not only the first.

## Mismatches

- **Carried by the 2026-12-06 21:52 record, unchanged.**

Every requirement #400 specifies is built; its slices S1 to S10 are each
their own pull request.

Verdict: aligned
Confidence: high
