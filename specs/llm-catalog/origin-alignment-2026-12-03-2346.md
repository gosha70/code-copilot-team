# Origin alignment check — llm-catalog (S6, after the review of 62a29c4)

Date: 2026-12-03 23:46 EST

Supersedes the 2026-12-03 20:41 record. The review of `62a29c4` found that
a session whose first message comes after a later launch falls outside its
own launch's window, and the owner ruled on it and on the three items
Nosherwan's re-check left open (`origin/2026-12-03-s6-recheck-rulings.md`,
which `spec.md`'s `origin:` now lists). `spec.md` gains notes on FR-17,
FR-18 and FR-21; no requirement is removed.

Origin sources: the 20:41 record's, the review of `62a29c4` (2026-12-03)
and the owner's rulings of 2026-12-03.

## What changed, and where it stands

| The finding or ruling | Resolution |
|---|---|
| Late starts: an interactive session's file is written at its first message, so two idle launches of one target in one project left both sessions unclaimed (reproduced at `62a29c4`: launches at :10 and :20, sessions at :25 and :30) | Ruling 1: a launch that starts a session names its provider `cct-<binding>-<launch id>` (`scripts/lib/llm-adapters/codex.sh`, `adapters/codex/bin/codex-code`), its stamp records it (`codex_provider`), and `lss_codex_match` claims the session recorded under it, whenever it started. Checked on codex-cli 0.147.0 for `exec` and the TUI (`verification/codex-provider-id-capture.md`). A suite check runs the review's case with the sessions in reverse order: each launch claims its own. FR-17's note records it |
| The nit: a session that starts in the second of the next launch's stamp goes to that launch | Gone for a launch that names its own provider, which compares no times. A launch stamped before keeps the window of the 20:41 record, and the nit with it |
| Nosherwan's item 3: a plain resume of a session with no stamp runs on Codex's own default provider | Ruling 2: refused before Codex runs, without `--llm` and with it, when the session's file names a `cct-` provider, naming that provider and `codex-code --llm <target> fork <id>`; a session Codex started on its own provider resumes natively. FR-18's note records it; suite checks cover both refusals and the native resume |
| Nosherwan's item 2: a launch that never gets a session keeps its stamp | Ruling 3: left; #565 tracks it. A launch that names its own provider keeps the day folders since its day read until it is matched, where a later launch used to close an older launch's range |
| Nosherwan's item 5: a managed `requirements.toml` may keep the guard off | Ruling 4: `docs/llm-catalog.md` and FR-21's note say so; such a test is `unverifiable`, never a pass |

## Mismatches

- **The same-second nit stays for older launches.** Their stamps carry no provider id of their own, so only the window can match them.
- **Kiro keeps its windows.** Kiro records nothing a launch can choose; S8's guide states the limit (ruling 1).
- **Unchanged since the 20:41 record:** managed settings are not read; a variant name still matches; a refused credential with no call beyond the canary's is an `unavailable` attempt; the native notice for `--continue` prints only where stamps exist.

Verdict: aligned
Confidence: high
