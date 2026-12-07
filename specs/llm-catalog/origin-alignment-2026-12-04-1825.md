# Origin alignment check — llm-catalog (S7, after the review of #569)

Date: 2026-12-04 18:25 EST

Supersedes the 2026-12-04 16:06 record. The review of #569 at `c6ff63d`
found one issue to settle before merging and five nits; the owner ruled
on all of them on 2026-12-04 (`origin/2026-12-04-s7-review-rulings.md`,
which `spec.md`'s `origin:` now lists). `spec.md`'s FR-22 gains the S7
notes of that day; no requirement is removed.

Origin sources: the 16:06 record's, the review of #569 (2026-12-04) and
the owner's rulings of 2026-12-04.

## What changed, and where it stands

| The finding | Resolution |
|---|---|
| Subagents leave the selected target: CCT's child sessions start without the provider extension, and `provider.js` removes `CCT_PI_PROVIDER` | Ruling 1: `provider.js` records the target for its process, and `agents/child-session.ts` starts a child of a `--llm` session with the extension, `--provider`, `--model` and the provider's JSON, keeping the credential's variable through the scrub; a manifest's own model is reported as not enforced. Three `child-session.test.mjs` checks, each failing without its part. The gap was latent: nothing starts child sessions yet (`agents.subagents` is disabled) |
| 1. A guard that did not load goes unnoticed unless the canary ran | `guard.js` writes `guard-loaded`; a run without it is `unverifiable`, before any failure is decided, a failure the other run saw included. Four checks: an endpoint that asks for no tool, on a model with image input and on one without, so no second run hides a missing first check, and two where one run left the marker and the other none |
| 2. A `--session` prefix without `--llm` runs on Pi's default | One that names a stamped session alone, in the `--session-dir` or Pi's own directory, is resumed by its full id, on its target; any other is left to Pi, with the note |
| 3. A session saved with `--session-dir` is never established | The stamp records the directory (`pi_session_dir`), where the session's file is looked for first |
| 4. `set -u` is never restored | `pi-code` restores it once the libraries are loaded; the Pi suites run the `--llm` paths under it |
| 5. A Bearer endpoint on Anthropic Messages gets the key in two headers | `docs/llm-catalog.md` says so |

## Mismatches

- **Ruling 1 builds ahead of its use.** Child sessions are not started by any production code yet; the runner is ready for when `agents.subagents` is enabled.
- **Unchanged since the 16:06 record:** the rulings, FR-14's single version for the table (4 with S7), managed settings not read, and the native notice for `--continue` printing only where stamps exist.

Verdict: aligned
Confidence: high
