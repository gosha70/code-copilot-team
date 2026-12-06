# Origin alignment check — llm-catalog (S6, after Nosherwan's re-check of #560)

Date: 2026-12-03 20:41 EST

Supersedes the 2026-12-01 16:02 record. Nosherwan re-checked #560 at
`ee52d51` (2026-12-02): the review's earlier points held, and five items
were left, the first of them to fix before merging. `spec.md`'s FR-17 S6
note changes where a launch's window ends; no requirement is removed and
no ruling changes.

Origin sources: the 16:02 record's, and Nosherwan's re-check of #560
(2026-12-02).

## What changed, and where it stands

| The re-check's item | Resolution |
|---|---|
| 1. Launches in sequence: a window that ends on the next stamp's second, inclusive, gives a session that starts in that second two launches, and neither claims it | `scripts/lib/llm-sessions.sh`: a window runs from its stamp's second up to the next stamp's, which is the next launch's. A suite check runs the re-check's six launches, a few seconds apart, each session starting in its launch's second: all six are claimed, by their own launches; with the inclusive end none is. The FR-17 note records it |
| 2. A stamp that never finds a session keeps its window open, and is never removed | No change: the owner's call, between an age limit on unmatched stamps and #565 (settling a launch by its process) |
| 3. What Codex does with `resume <id>` when the session records `cct-<binding>` and no overlay sets it up | Answered by the capture (`verification/codex-capture.md`, section 5, without the overlay): Codex resumes the session on its own default provider and model (`api.openai.com`, `gpt-5.6-sol`), warning only that the model changed. So `codex-code resume <id>` of a session with no stamp, an ambiguous one included, runs it there. No change: whether `codex-code` refuses or warns there is the owner's call |
| 4. `base_url` goes through `-c`, so it shows in `ps` | `docs/llm-catalog.md` says so, and that the catalog refuses a URL that carries userinfo, a query or a fragment, so no credential travels in it |
| 5. The guard, when a managed `requirements.toml` keeps hooks off | codex-cli 0.147.0 reads `/etc/codex/requirements.toml`, whose keys include `allow_managed_hooks_only` and `feature_requirements`; not exercised, since it is a system file. If the guard does not run, its log has no call while the canary ran, and the test is unverifiable, never a pass (the existing rule); the endpoint's other commands run in the probe's `workspace-write` sandbox, in its scratch directory. No change |

## Mismatches

- **Items 2, 3 and 5 change nothing here.** Each is a choice for the owner, recorded on #560.
- **Unchanged since the 16:02 record:** managed settings are not read; a variant name still matches; a refused credential with no call beyond the canary's is an `unavailable` attempt; the native notice for `--continue` prints only where stamps exist.

Verdict: aligned
Confidence: high
