# Origin alignment check — llm-catalog (S10, routing reference)

Date: 2026-12-03 13:38 EST

Supersedes the 2026-12-03 08:29 record. Slice S10 (#568), the last of #400,
lets a routing profile name an LLM catalog target (FR-25), under the
owner's three rulings of 2026-12-03, recorded in
`origin/2026-12-03-s10-rulings.md`, which `spec.md`'s `origin:` now lists.
`spec.md` gains S10 notes on FR-2, FR-25 and FR-27; no requirement is
removed.

Origin sources: the 08:29 record's, #568, #400's slice G (routing profiles
that reference the catalog), and the owner's rulings of 2026-12-03 (how a
routed llm profile launches, the gate on it, where its data_policy comes
from).

## What changed, and where it stands

| The requirement | Delivered in |
|---|---|
| FR-25: `llm =` and `binding =`; the derived fields; conflicts refused | `scripts/lib/routing-config.sh`: the parser's last step derives backend, provider, model, protocol, endpoint, credential and data_policy from the catalog, never over a field the profile wrote, which is named as a conflict; `binding` required; a Kiro binding refused |
| FR-25, ruling 1: routed, headless and interactive launches share the launch identity | `scripts/cooldown-supervisor.sh`, `scripts/auto-build-loop.sh`, `scripts/lib/routing-probe.sh`: claude-code -p, pi-code -p and codex-code exec with `--llm`; nothing wired by the supervisor; the journal and the started record carry the target and the launch-identity digest the stamp records |
| FR-25, ruling 2: only a tested target is eligible | `rc_effective` carries each llm profile's target and compatibility state, the worktree's allow-list applied as it is at launch (FR-24); `scripts/lib/routing-select.sh` skips one that is not `supported`, saying why |
| FR-2, ruling 3: a provider's `data_policy` | `scripts/lib/llm-catalog.sh` accepts it in routing's vocabulary; the "not implemented" guard that refused it is retired |
| FR-27: profiles without `llm` unchanged | no catalog read without an llm profile; existing profiles' fields, identity tuples and launches unchanged (the routing suites pass unchanged, with new checks beside them) |
| FR-28 | `docs/llm-routing.md` (the `llm =` form), `docs/llm-catalog.md` (`data_policy`, "In routing"), the example catalog, `cct routing status`, Studio's routing summary and page, the CHANGELOG |

## Mismatches

- **FR-25's "the supervisor resolves through the same resolver".** The
  supervisor resolves an llm profile's target to judge its eligibility and
  to journal its launch identity, and the launcher it starts resolves it
  again to launch it (ruling 1); both use `scripts/lib/llm-resolve.sh`, so
  the digests agree, and the stamp records the launcher's.
- **The identity tuple.** It is the derived profile's, in the same shape as
  a profile written out by hand, so context-limit observations keep their
  key; a change in the catalog (a model, an endpoint) changes the identity,
  as a hand edit of the profile would.
- **The probe.** It runs claude-code or pi for every profile; for an llm
  profile on codex, whose target claude-code would refuse, it reports
  unverifiable before any spend and names `cct llm test`.
- **Unchanged since the 08:29 record:** managed settings are not read; the
  native notice for a picked resume prints only where stamps exist.

Every requirement #400 specifies is now built; its slices S1 to S10 are
each their own pull request.

Verdict: aligned
Confidence: high
