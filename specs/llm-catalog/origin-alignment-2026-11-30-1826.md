# Origin alignment check — llm-catalog (S6, Codex)

Date: 2026-11-30 18:26 EST

Supersedes the 2026-11-29 13:55 record. Slice S6 (#559) gives Codex
`--llm`, under the owner's four rulings of 2026-11-30, recorded in
`origin/2026-11-30-s6-rulings.md`, which `spec.md`'s `origin:` now lists.
`spec.md` gains S6 notes on FR-14, FR-17, FR-18 and FR-21; no requirement
is removed.

Origin sources: the 13:55 record's, #559, and the owner's rulings of
2026-11-30 (the probe's guard, its turn limit, the two capabilities Codex
cannot show, and how a session Codex names is stamped).

## What changed, and where it stands

| The requirement | Delivered in |
|---|---|
| FR-21, D10: `codex-code` with `--llm`, the `-c` overlay, native passthrough | `adapters/codex/bin/codex-code`, `scripts/lib/llm-adapters/codex.sh`; `verification/codex-capture.md` section 8 shows the overlay honoured for `exec`, `exec resume`, and the TUI's new session, `resume <id>` and `fork <id>` |
| FR-14: the `codex` row amended from the capture (ruling 3) | `shared/llm/compat-rules.json`: `model_identity` and `limit_controls` no longer required for `codex`; the table is version 3 |
| FR-17, D9: a stamp for the id Codex chooses (ruling 4) | `scripts/lib/llm-sessions.sh`: a launch stamp, matched by provider, project and start time, re-keyed, promoted from the session file; an ambiguous match claims nothing |
| FR-18, FR-19: resume rules | `codex-code`: `resume <id>` and `exec resume <id>` restore or refuse; `--last`, the picker and a name refused with `--llm`; `fork <id>` |
| FR-15, FR-16: the probe (rulings 1 and 2) | `scripts/lib/llm-probe.sh`: the guard under `--dangerously-bypass-hook-trust` and `-c features.hooks=true`, the four-call stop; the real `codex`'s matrices in `verification/codex-probe-capture.md` |
| FR-30, D-S4-env | `CODEX_API_KEY` removed for a binding with no credential (capture section 13) |
| FR-28 | `docs/llm-catalog.md` (a Codex section, the hooks side effect ruling 1 asks it to say), the example catalog, the feature catalogue, the CHANGELOG |

## Mismatches

- **FR-21's clear-list.** Its text names `OPENAI_API_KEY`, `OPENAI_BASE_URL` and `CODEX_HOME` overrides. D-S4-env, ruled after it, lets only evidence clear a variable, and the capture shows one: with no `env_key`, Codex sends `CODEX_API_KEY` to the endpoint. `OPENAI_*` never reach it, and the user's `CODEX_HOME` is used, as ruling 1 says. The FR-21 note records this.
- **A finding the rulings did not anticipate.** Codex drops every `-c` given before a subcommand when one follows it (capture section 15). `codex-code` refuses a `-c` after the subcommand with `--llm`, and the probe puts its own before `exec`. No requirement changes: it is what keeps FR-21's overlay in force.
- **The version bump.** FR-14 changes `rule_version` with the table, so every target tested under version 2 reads `unverified` until tested again. That is FR-14's rule, and the CHANGELOG says it.
- **Unchanged since the 13:55 record:** managed settings are not read; a variant name (`gpt-4o-mini` for `gpt-4o`) still matches; a refused credential with no call beyond the canary's is an `unavailable` attempt; the native notice for `--continue` prints only where stamps exist; the mock caps a run at 10 turns without the option. The stub gateway now speaks OpenAI Responses too.

Verdict: aligned
Confidence: high
