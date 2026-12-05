# Origin alignment check — llm-catalog (S7, Pi)

Date: 2026-12-01 10:09 EST

Supersedes the 2026-11-30 18:26 record. Slice S7 (#562) gives Pi `--llm`,
under the owner's four rulings of 2026-12-01, recorded in
`origin/2026-12-01-s7-rulings.md`, which `spec.md`'s `origin:` now lists.
`spec.md` gains S7 notes on FR-14, FR-17, FR-18 and FR-22, and D11 its
ruling; no requirement is removed.

Origin sources: the 18:26 record's, #562, and the owner's rulings of
2026-12-01 (how the target is supplied, D11; whether the probe loads the
user's own extensions; the capability Pi cannot show; the turn limit).

## What changed, and where it stands

| The requirement | Delivered in |
|---|---|
| FR-22, D11: `pi-code --llm` through a one-launch extension (ruling 1), native passthrough | `adapters/pi/bin/pi-code`, `adapters/pi/runtime/llm/provider.js`, `scripts/lib/llm-adapters/pi.sh`; `verification/pi-capture.md` section 9: the request reaches the endpoint with only the named key, the agent directory is untouched, and a `cct-<binding>` entry in the user's `models.json` does not redirect it |
| FR-14: the `pi` row amended from the capture (ruling 3) | `shared/llm/compat-rules.json`: `model_identity` no longer required for `pi`; the table is version 4 |
| FR-17, D9: a stamp under the id the launcher chooses | `pi-code` passes `--session-id <id>`, which Pi creates (sections 3 and 12); `scripts/lib/llm-sessions.sh` promotes it from Pi's session file |
| FR-18, FR-19: resume rules | `pi-code`: `--session <id>`, and `--session-id` naming a stamped session, restore or refuse; `--continue`, `--resume` and a prefix to `--session` or `--fork` refused with `--llm`; `--fork <id>` |
| FR-15, FR-16: the probe (rulings 2 and 4) | `scripts/lib/llm-probe.sh`, `adapters/pi/runtime/llm/guard.js`: the user's extensions loaded, the guard blocking every call but the canary's, the four-turn abort; the real `pi`'s matrices in `verification/pi-probe-capture.md` |
| FR-30, D-S4-env | `OPENAI_ORG_ID` and `OPENAI_PROJECT_ID` removed on the OpenAI protocols (section 11) |
| FR-28 | `docs/llm-catalog.md` (a Pi section; it says the user's own extensions load for the test, as ruling 2 has them), the example catalog, the feature catalogue, the CHANGELOG |

## Mismatches

- **FR-22's clear-list.** Its text names Pi's built-in provider credential variables and `PI_CODING_AGENT_DIR`. D-S4-env, ruled after it, lets only evidence clear a variable. The capture shows two: on the OpenAI protocols Pi sends `OPENAI_ORG_ID` and `OPENAI_PROJECT_ID` to the endpoint as headers. No built-in credential or base URL variable reaches a registered provider's endpoint, and `PI_CODING_AGENT_DIR` is the user's agent directory, which ruling 1 uses as it is. The FR-22 note records this.
- **FR-22's binding keys.** Its text names `thinking`. The slice adds `max_output_tokens`, the registered model's `maxTokens`: the `pi` row still requires `limit_controls` (ruling 3 keeps it), and this is the key that sets the cap it checks.
- **Findings the rulings did not anticipate.** A registered model with no `maxTokens` goes out with no `max_tokens` at all (section 10), which Anthropic's API refuses, so the extension gives it Pi's own default, 16384. Pi sends the key as `x-api-key` on Anthropic Messages, so a Bearer endpoint there gets `authHeader: true`, and an `x-api-key` endpoint on an OpenAI protocol is `unsupported`. Pi runs no model without a key, so an endpoint with no credential gets a placeholder, as Claude Code's adapter does. Pi resumes the session `--session-id` names when it exists (section 4), so the launcher treats a stamped session's id there as a resume. Pi words an HTTP error by the protocol, and retries a 5xx or a reply that does not stream as a run of its own, so the probe reads all three wordings and the guard counts only the turns that ask for a tool (`verification/pi-probe-capture.md`); the turn limit is still ruling 4's, four turns, against an endpoint that keeps asking for tools. No requirement changes.
- **The version bump.** FR-14 changes `rule_version` with the table, so every target tested under version 3 reads `unverified` until tested again. That is FR-14's rule, and the CHANGELOG says it.
- **Unchanged since the 18:26 record:** managed settings are not read; a variant name still matches; a refused credential with no call beyond the canary's is an `unavailable` attempt; the native notice for `--continue` prints only where stamps exist. The stub gateway now speaks OpenAI Chat Completions too.

Verdict: aligned
Confidence: high
