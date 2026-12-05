# Origin alignment check — llm-catalog (S8, Kiro, on master after S6 and S7)

Date: 2026-12-04 23:33 EST

Supersedes the 2026-12-04 18:25 record (S7, after the review of #569, now on
master) and S8's own of 2026-12-02 23:56. S8 (#566) was built on S7's branch
before the reviews of S6 and S7; master now holds both (#560, #569), and
merging it into S8 brings their rulings, `origin/2026-12-03-s6-recheck-rulings.md`
and `origin/2026-12-04-s7-review-rulings.md`, which `spec.md`'s `origin:`
lists beside S8's `origin/2026-12-02-s8-rulings.md`. No requirement changes:
the S8 notes stand as recorded on 2026-12-02, with the two Kiro fixes made
since (a launch's window ends before the next launch's second; the guide
states the limit of a match by time).

Origin sources: the 18:25 record's, the 2026-12-02 23:56 record's, and the
owner's rulings of 2026-12-03 on S6's re-check, which keep Kiro's match by
time and have the guide state its limit.

## What the merge brought, and where S8 stands

| What master brought | Where S8 stands |
|---|---|
| S6's re-check rulings: a per-launch provider id for Codex, every session under a launch's id stamped, a plain resume of an unstamped `cct-` session refused | Codex only. Kiro keeps its match by directory, start time and model (S8 ruling 1), as the 2026-12-03 rulings say; its window ends before the next launch's second, and the guide states the limit |
| S7's review rulings: Pi subagents on the session's target, the guard's marker, `--session-dir`, `--session` prefixes, `set -u` | Pi only. `lss_promote` passes Pi's session directory and dispatches Kiro after it; `lss_rules` keeps Kiro's no-fork remedy beside Codex's `cct-` refusal; `cct llm sessions` lists Kiro's unmatched launches as Codex's |
| The rule table | Version 5, S8's `kiro` row on S7's version 4 |

## Mismatches

- **S8's, unchanged since its 2026-12-02 record:** FR-15's managed contract names `model_identity` and `streaming`, which ruling 3 drops from the `kiro` row; the `unavailable` control is `kiro-cli whoami` failing with no `KIRO_API_KEY`; the captures are kiro-cli 3.8.1's, with v2 and v3 sessions both matched, and a v3 session whose model changed inside Kiro before it was matched stays unmatched; the launcher lives in `adapters/kiro/` (ruling 5) with no rules or hooks adapter; three features read `n/a` for Kiro; the no-launcher check is retired; the version bump makes every target tested under version 4 read `unverified`, as FR-14 says.
- **S7's, unchanged since the 18:25 record:** the subagent runner is ready ahead of its use (`agents.subagents` is disabled); managed settings are not read; the native notice for a picked resume prints only where stamps exist.

Verdict: aligned
Confidence: high
