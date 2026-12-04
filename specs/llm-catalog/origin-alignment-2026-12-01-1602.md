# Origin alignment check — llm-catalog (S6, after #560's review)

Date: 2026-12-01 16:02 EST

Supersedes the 2026-11-30 18:26 record. #560's review (S6, Codex) found
five points and two nits; this record covers the changes they led to.
`spec.md` gains a note on FR-17 and one on FR-21; no requirement is
removed and no ruling changes.

Origin sources: the 18:26 record's, and the review of #560 (2026-12-01).

## What changed, and where it stands

| The review's point | Resolution |
|---|---|
| 1. On Linux a launch is never matched: GNU `date -d "<time> -1 day"` reads `-1` as a zone on some systems | `scripts/lib/llm-sessions.sh`: the match computes its day folders with `jq`, which every system reads the same; no `date` dialect is read. A suite check runs the match with a `date` whose `-d` lands a day late |
| 2. The global `rule_version` makes every Claude Code target need a new test | FR-14 keeps one version for the table, as the spec rules; the CHANGELOG now says that every target needs a new test, Claude Code's included |
| 3. A launch stamp that never finds a session is read for ever, every session file to its end | Only each file's first record is read; only the day folders of each unmatched launch's window are scanned; `exec --ephemeral` gets no stamp. The FR-17 note records it |
| 4. A fork may be established by its source's reply | Confirmed on the real Codex (`verification/codex-capture.md`, section 17): a fork's file copies its source's history with its turn ids. A turn whose id the source's file holds no longer promotes the fork. The FR-17 note records it; a suite check covers it |
| 5. The guard may see only shell calls | Checked on the real Codex (section 16): the hook sees its shell as `Bash`, also called from the code-mode `exec`, `view_image`, `update_plan` and an MCP server's tools; no `apply_patch` is offered; `write_stdin` reaches only a process an allowed command left running. No change; the FR-21 note records it |
| Nit: the turn limit counted across the probe's two runs | Each run has its own count; a suite check covers it |
| Nit: `cct doctor` calls `codex-code` broken when Codex is not installed | It now says that `codex` is not on PATH, as a warning; a suite check covers it |

## Mismatches

- **Point 2 is answered by the CHANGELOG, not by a per-harness version.** FR-14 says a change to the table changes `rule_version`; versioning the rows apart is a spec change for the owner to rule on, and S7 raises the version again. Both changes reach users together if both land before a release.
- **Unchanged since the 18:26 record:** managed settings are not read; a variant name still matches; a refused credential with no call beyond the canary's is an `unavailable` attempt; the native notice for `--continue` prints only where stamps exist.

Verdict: aligned
Confidence: high
