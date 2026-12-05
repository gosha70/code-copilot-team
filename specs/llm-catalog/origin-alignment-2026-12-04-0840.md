# Origin alignment check — llm-catalog (S6, after the review of ed86e29)

Date: 2026-12-04 08:40 EST

Supersedes the 2026-12-03 23:46 record. The review of `ed86e29` confirmed
the per-launch provider id and found that a second conversation inside one
interactive Codex session was never stamped; it also asked for a fork run
on the real Codex and questioned the refusal's scope. The owner ruled on
both on 2026-12-04, recorded in `origin/2026-12-03-s6-recheck-rulings.md`
(rulings 5 and 6). `spec.md` gains notes on FR-17 and FR-18; no requirement
is removed.

Origin sources: the 23:46 record's, the review of `ed86e29` (2026-12-04)
and the owner's rulings of 2026-12-04.

## What changed, and where it stands

| The finding or ruling | Resolution |
|---|---|
| A second conversation inside one interactive session records the same launch's provider id, and the matcher claimed only a launch's one candidate, then removed the launch's stamp | Ruling 5: `lss_codex_match` stamps every session recorded under a launch's own provider id, its fork link read from the session's own record; an interactive launch's stamp stays, listing what it claimed (`claimed_sessions`), and `cct llm sessions` does not list it as unmatched; an `exec` launch (`codex_launch`) is settled at its claim. Suite checks: two sessions under one exec launch's id, both stamped and the launch settled; an interactive fork launch claiming its first conversation, staying open, then claiming a later one, each with its own fork link. FR-17's note records it |
| A fork on the real Codex was not captured | Run: `verification/codex-provider-id-capture.md` now forks the `exec` session in the TUI behind a third provider id, and the fork's file records the fork launch's own id, not its source's. So the refusal's way on, a fork onto the target, is matched to that fork |
| The refusal covers any `cct-` id, one a user defined included | Ruling 6: kept for every `cct-` id; when no catalog binding matches, the refusal also names plain `codex resume <id>` for a provider of the user's own (`lss_codex_provider_binding`). A suite check covers it. FR-18's note records it |

## Mismatches

- **A launch stamped before keeps the one-candidate rule.** Its sessions record `cct-<binding>`, so only time can match them, and two that fit one such launch are still left ambiguous; a suite check keeps that case and its text.
- **An interactive launch's stamp is kept until #565.** It keeps the day folders since its day read, as an unmatched launch's did (ruling 3).
- **Unchanged since the 23:46 record:** managed settings are not read; a variant name still matches; a refused credential with no call beyond the canary's is an `unavailable` attempt; the native notice for `--continue` prints only where stamps exist.

Verdict: aligned
Confidence: high
