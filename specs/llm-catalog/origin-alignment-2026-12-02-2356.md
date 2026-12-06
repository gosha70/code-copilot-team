# Origin alignment check — llm-catalog (S8, Kiro)

Date: 2026-12-02 23:56 EST

Supersedes the 2026-12-01 17:10 record. Slice S8 (#566) gives Kiro `--llm`,
under the owner's five rulings of 2026-12-02, recorded in
`origin/2026-12-02-s8-rulings.md`, which `spec.md`'s `origin:` now lists.
`spec.md` gains S8 notes on FR-14, FR-15, FR-17, FR-18, FR-23 and D12; no
requirement is removed.

Origin sources: the 17:10 record's, #566, #400's naming of Kiro selection
(D12), the owner's rulings of 2026-12-02 (the stamps, the model a restored
resume passes, the capabilities Kiro cannot show, the probe's guard, where
the launcher lives), and the owner's answers later that day: the recorded
runs with their login, and, once Kiro had updated itself to 3.8.1, a capture
of a session on its v3 engine, with matching adapted to it.

## What changed, and where it stands

| The requirement | Delivered in |
|---|---|
| FR-23, D12: a managed-model-only launcher; `--model <llm.model>` and nothing else; native passthrough | `adapters/kiro/bin/kiro-code`, `scripts/lib/llm-adapters/kiro.sh`: `kiro-cli chat --model <model>` ahead of the user's arguments, nothing set or removed; `adapters/kiro/setup.sh` and `scripts/setup.sh --kiro` install the launcher (ruling 5) |
| FR-23: a Kiro binding with an endpoint is `unsupported`; every harness list says Kiro takes no endpoint | the rule table's `kiro` row (no protocols, managed); the adapter's refusal; the guide's harness row, Providers list and Kiro section, and the example catalog; a suite check reads the guide and the example (the spec's doc guard) |
| FR-14: the `kiro` row amended from the capture (ruling 3) | `shared/llm/compat-rules.json`: `model_identity` and `streaming` no longer required for `kiro`; the table is version 5 |
| FR-17, D9: a stamp under a launch id, matched later (ruling 1) | `scripts/lib/llm-sessions.sh`: matched by directory, start time and model, one to one, to a v2 session (`~/.kiro/sessions/cli/<uuid>.json`, `verification/kiro-capture.md`) or a v3 one (`~/.kiro/sessions/<hash>/sess_<uuid>/session.json`, `verification/kiro-v3-capture.md`); promoted on a reply |
| FR-18, FR-19: resume rules (ruling 2) | `kiro-code`: `--resume-id <id>` (a UUID or `sess_<uuid>`) restores, passing the target's `--model`, or refuses; `-r`/`--resume` and the picker refused with `--llm`; no fork, so the way out is a new session |
| FR-15, FR-16: the probe by the managed-harness contract (rulings 3 and 4) | `scripts/lib/llm-probe.sh`: `kiro-cli chat --no-interactive --agent-engine v2 --agent cct-probe`, the guard a preToolUse hook in a temporary local agent; an unknown model a `fail`; no login `unavailable` before any prompt; the four-call stop. On the real kiro-cli 3.8.1: `verification/kiro-probe-capture.md` (pass, then the unknown model's fail) |
| FR-28 | `docs/llm-catalog.md` (a Kiro section; it says each test sends real prompts under the user's login), the example catalog, the feature catalogue (a `kiro` column), the CHANGELOG |

## Mismatches

- **FR-15's managed contract names `model_identity` and `streaming`** in the matrix. Headless Kiro prints only its final reply and records only the model it was set to (the capture, sections 2 and 3); ruling 3 drops both from the `kiro` row, and the FR-14 and FR-15 S8 notes say so.
- **FR-15's `unavailable` control is "a missing `KIRO_API_KEY`".** A logged-in `kiro-cli` needs no key, so the control is `kiro-cli whoami` failing with no `KIRO_API_KEY` set; the FR-15 S8 note records it.
- **Kiro updated itself from 2.36.0 to 3.8.1 during the slice.** The rulings were made on the 2.36.0 capture; every record in `verification/` is 3.8.1's, and everything the rulings rest on held. 3.8.1 runs an interactive session on its v3 engine by default, which keeps a session in another form, with a `sess_` id and only its current model (`verification/kiro-v3-capture.md`). The owner chose to capture it, and matching, resume and the session schema take both forms; a v3 session whose model was changed inside Kiro before it was matched stays unmatched, as the FR-17 S8 note says. The probe names `--agent-engine v2`, the headless default its guard was captured on.
- **FR-23's "a Kiro launcher is not a Kiro adapter (rules, hooks, setup)".** Ruling 5 puts the launcher in `adapters/kiro/`, with a `setup.sh` that installs it alone, as Codex's and Pi's install theirs. Nothing goes into Kiro's settings, agents or steering, so the rules and hooks adapter remains the separate decision D12 leaves.
- **Ruling 5's "`unsupported` but the LLM catalog".** The three features that run outside any adapter (the benchmark harness, Studio, the `cct` front door) read `n/a` for Kiro, as for every adapter; the rest are `unsupported`.
- **The "adapter not implemented" refusal** goes with the slice: every harness the catalog accepts now has a launcher, so the catalog's no-launcher check is retired, not narrowed.
- **The version bump.** FR-14 changes `rule_version` with the table, so every target tested under version 4 reads `unverified` until tested again. That is FR-14's rule, and the CHANGELOG says it.
- **Unchanged since the 17:10 record:** managed settings are not read; the native notice for a picked resume prints only where stamps exist.

Verdict: aligned
Confidence: high
