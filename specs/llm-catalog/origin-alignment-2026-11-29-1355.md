# Origin alignment check — llm-catalog (#549's switch in the S3 harness)

Date: 2026-11-29 13:55 EST

Supersedes the 2026-11-29 11:03 record. Since then, #558, the fix for
#549 in the routing probe, moved `cct llm test`'s guard hook, its
hooks-off check and its turn-limit refusal test into the shared
`scripts/lib/cct-canary.sh`, and added a stub gateway switch,
`separate-command`, which the S3 capture now runs too. `spec.md` FR-15's
list of switches names it; no requirement moves.

Origin sources: the 11:03 record's, and #549 with the owner's answers
of 2026-11-29 on #558, recorded in
`specs/routing-recovery/origin-alignment-2026-11-29-1354.md`.

## What changed, and where it stands

| The change | Delivered in |
|---|---|
| The guard, the hooks-off check and the refusal test, shared | `cct-canary.sh`: `cn_guard_settings`, `cn_hooks_off`, `cn_refused_option`; `llm-probe.sh` calls them, and `tests/test-llm-cli.sh` passes unchanged but for the pin on routing's prompt |
| A switch that asks for a command of its own in a call beside the canary's | `tests/fixtures/llm-stub-gateway.py`: `separate-command`; the capture's run on the real `claude` 2.1.332 is `fail`, `tool_call: fail`, the endpoint's own command never run |

## Mismatches

- **Unchanged since the 11:03 record:** managed settings are not read; a variant name (`gpt-4o-mini` for `gpt-4o`) still matches; the stub gateway speaks Anthropic Messages only; a refused credential with no call beyond the canary's is an `unavailable` attempt; the native notice for `--continue` prints only where stamps exist; the mock caps a run at 10 turns without the option.

Verdict: aligned
Confidence: high
