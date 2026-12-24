---
feature_id: vscode-review-companion
date: 2026-12-24
status: final
phase: build
mode: review
subject_provider: claude
peer_provider: deepseek
peer_profile: deepseek
runner_fingerprint: ae8dc147cf1264834bab35d116b6ab96b06618f438763cde3a90621d78036dba
verdict: PASS
blocking_findings_open: 0
target_ref: feature/532-vscode-companion
rounds_completed: 5
attempt_count: 2
bypass: false
---

# Peer Review: vscode-review-companion — Build Phase

**Reviewer**: deepseek
**Scope**: both
**Rounds**: 5
**Verdict**: PASS

## Summary

The Round 4 blocking finding (f-4260d6a2) is addressed: `placeCommand` now types into the extension's own `CCT review` terminal created in the run's workspace folder, never into `vscode.window.activeTerminal`, and the README and in-editor suite were updated to match. I re-checked the rest of the diff against the US1 tasks and the FRs and found no new blocking correctness, security or API-design issues; a few minor notes follow.

## Findings

- [note] f-6c154d6f: A terminal that has exited is replaced, but a terminal the user closed via the trash icon may still report `exitStatus === undefined` until the exit event fires; the next `placeCommand` could then call `show()`/`sendText()` on a disposed terminal and throw. The `terminals` map is also never pruned on `vscode.window.onDidCloseTerminal`, so a closed terminal's entry lingers until the next placement. (packages/vscode-review-companion/src/extension.js)
- [note] f-27b16639: The `documents` map is keyed by the full URI string including the incrementing `query`, and entries are only removed on `onDidCloseTextDocument`. If a user opens the document many times without closing tabs, the map grows unbounded for the session. Minor, but the counter is only there to force a fresh URI. (packages/vscode-review-companion/src/extension.js)
- [note] f-39f369ef: `request.destroy()` can synchronously emit `error` on the request, which calls `finish({ answered: false })` before the explicit `finish` on the next line; the `settled` guard makes this harmless, but the ordering is fragile if the guard is ever removed. No behavioural bug today. (packages/vscode-review-companion/src/api.js)
- [note] f-885a0704: The launcher's leftover-process check matches any process whose command line contains the temp dir; on a busy machine a short-lived `ps` or shell that inherited the path could produce a false positive. The README documents the check as "a process of the instance is left", which is slightly stronger than what the code proves. (packages/vscode-review-companion/test/editor/launch.js)
- [note] f-db787169: The README now correctly describes the extension's own terminal, matching the fixed behaviour. No action; recorded so the Round 4 blocking finding is closed on the record. (packages/vscode-review-companion/README.md)
