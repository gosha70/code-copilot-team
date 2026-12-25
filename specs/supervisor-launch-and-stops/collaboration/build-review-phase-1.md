---
feature_id: supervisor-launch-and-stops
date: 2026-12-25
status: final
phase: build
mode: review
subject_provider: claude
peer_provider: deepseek
peer_profile: deepseek
runner_fingerprint: ae8dc147cf1264834bab35d116b6ab96b06618f438763cde3a90621d78036dba
verdict: PASS
blocking_findings_open: 0
target_ref: fix/629-supervisor-launch-and-stops
rounds_completed: 1
attempt_count: 1
bypass: false
---

# Peer Review: supervisor-launch-and-stops — Build Phase

**Reviewer**: deepseek
**Scope**: both
**Rounds**: 1
**Verdict**: PASS

## Summary

The diff implements US1 of `supervisor-launch-and-stops` cleanly: `decide_launch` gates `--resume` on the driver's ledger, a vanished ledger parks without relaunch, and `classify` reads the driver's escalation record before searching output. The stand-in driver and SC-1 to SC-18 scenarios cover the spec's cases, and the routing path is wired through `LAUNCH_RESUME` with `remember_driver_ledger` after each launch. I found one correctness concern worth flagging and a few notes.

## Findings

- [warning] f-93dbe699: The loop sets `KIND="usage"` on a match but never breaks; if a future opening were a prefix of another, or if the detail matched both, the last iteration wins — harmless today with two non-overlapping openings, but the loop also does not stop on first match, so a detail that starts with the first opening and also contains the second as a prefix would still end `usage` (correct) yet the intent is unclear. More importantly, the loop does not `break`, so a detail matching the first opening still runs the second comparison; if the second opening were ever reordered to be a prefix of the first, a match on the first would be overwritten by a non-match on the second only if the code assigned `KIND=""` — it does not, so this is safe today. Still, add `break` for clarity and to make the "first match wins" contract explicit. (scripts/cooldown-supervisor.sh)
- [note] f-1ddf00e7: When `CCT_SUPERVISOR_HARNESS_CMD` is set, `decide_launch` returns before checking `driver_ledger_found`, so a test harness override bypasses the "ledger is gone" park. The test at FR-5 relies on this ("CCT_SUPERVISOR_HARNESS_CMD runs as given over a ledger that is gone"), and the docs say the override is wholesale, so this is intentional — but the doc table's "A ledger that is gone is not started over" does not mention the override exception. Consider a one-line note in `docs/auto-build.md` that `CCT_SUPERVISOR_HARNESS_CMD` bypasses the ledger check. (scripts/cooldown-supervisor.sh)
- [note] f-26578833: `driver_status` runs `jq` on every non-3/4/6 exit, including the common clean-exit path. On a large ledger this is a per-iteration cost, and on a corrupt ledger it silently returns empty (fine). No correctness issue, but the `jq -rs 'select(length == 1) ...'` idiom will also fail silently if the file has trailing content; that is the intended "does not parse → empty" behavior, so this is only a performance note. (scripts/cooldown-supervisor.sh)
- [note] f-293d21e7: The SC-18 check extracts the array from the supervisor source with `sed` and `eval`s it. If the array literal ever spans a line with a `)` inside a string, the `sed` range would truncate early and the test would silently pass with fewer openings. The current two-entry array is safe, but the extraction is brittle. Consider asserting the extracted count is exactly 2 before the loop (the test already does `assert_same ... "2" "${#DRIVER_LIMIT_OPENINGS[@]}"`, which catches truncation — good). (tests/test-cooldown-supervisor.sh)
- [note] f-fa2df728: The table says "exits 4 for any other reason ... parks", but `classify_driver_park` also treats a `build_session_error` whose detail opens with a limit opening as `usage` even when the escalation is `resolved: false` and newer than `DRIVER_ESC_BEFORE` — that is the intended SC-6/SC-10 path, and the table's "exits 4, a session ended on the usage limit" row covers it. The wording is consistent; no change needed. (docs/auto-build.md)
- [note] f-580bfcb7: `remember_driver_ledger` is called after the routed child exits, matching the non-routed path. However, `decide_launch` is called before `routing_iteration` in the main loop, and `routing_iteration` itself does not re-check `driver_ledger_found` — the FR-3 routed test confirms the park happens in `decide_launch` on the next iteration, which is correct. No issue. (scripts/cooldown-supervisor.sh)
