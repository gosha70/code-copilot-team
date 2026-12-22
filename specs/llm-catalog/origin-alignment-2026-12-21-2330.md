# Origin alignment check — llm-catalog (#565 settlement note, after #613)

Date: 2026-12-21 23:30 EST

This supersedes the 2026-12-07 17:59 record. It re-checks the amended
`spec.md` note added for #565 (2026-12-20) against the origin; the rest of
the spec is unchanged from the 17:59 record.

Origin sources: those of the 17:59 record (issue #400 and its rulings), and
issue #565, "settle a Codex launch stamp once its codex process has exited
(follow-up to #560's review)", which is part of #400. The owner's ruling of
2026-12-03 (recorded in `origin/2026-12-03-2346.md`, ruling 3) already left
a launch that never gets a session open and named #565 as its tracker.

## What changed, and where it stands

| Origin | Delivered in |
|---|---|
| #565: a launch whose Codex process has exited and that finds no session stays open forever, and every match reads its folders again | The stamp records the process Codex runs in (`codex_process`: id, host with process namespace, `CODEX_HOME`). A launch is settled (`settled_at`) once one `ps` answer shows that process gone (or its id reused by a process started more than a minute after the stamp), it is on this host and `CODEX_HOME`, the session scan is complete, and the match finds nothing new. Its folders are not read again; a launch that started no session is listed as ended (`ended` in `unmatched_launches`). `scripts/lib/llm-sessions.sh`, `tests/test-llm-codex.sh` |
| No session is lost because settlement ran early | A scan that cannot read a relevant folder, session file, or a link at the sessions/year/month/day/session-file level whose target is unavailable is incomplete and leaves the launch open. A fresh home with no `sessions` folder yet is an empty scan, and an ended launch settles there only when the proof holds. `scripts/lib/llm-sessions.sh`, `tests/test-llm-codex.sh` |

`spec.md`'s FR-17 note records the rule (with `codex_process`,
`settled_at`, and the `ps` proof); no requirement is removed or narrowed.
The settlement is a note within #400's Codex launch support, and no owner
decision beyond the issue's proposal and the 2026-12-03 ruling is needed.

## Mismatches

- No mismatch. The amendment stays within #400/#565: it changes when a
  launch's session folders are read, not what the launch is or which session
  it claims.

Verdict: aligned
Confidence: high
