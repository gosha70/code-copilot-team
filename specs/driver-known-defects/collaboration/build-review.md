---
feature_id: driver-known-defects
date: 2026-12-26
status: final
phase: build
mode: review
subject_provider: claude
peer_provider: deepseek
peer_profile: deepseek
runner_fingerprint: ae8dc147cf1264834bab35d116b6ab96b06618f438763cde3a90621d78036dba
verdict: PASS
blocking_findings_open: 0
target_ref: fix/driver-known-defects
rounds_completed: 1
attempt_count: 1
bypass: false
---

# Peer Review: driver-known-defects — Build Phase

**Reviewer**: deepseek
**Scope**: both
**Rounds**: 1
**Verdict**: PASS

## Summary

The diff implements all five repairs (Parts A–E) with tests, docs, and changelog updates, and the pinned counts are moved consistently in both `tests/test-counts.env` and `docs/repo-structure.md`. The core logic changes look correct on inspection: the driver-stop record selection is unified, the packet listing is NUL-safe and rename-free, the recovery record is composed from archived state, and the probe export is two-step with named failures. I found no blocking correctness defects; a few warnings and notes are listed below.

## Findings

- [warning] f-f9c528a6: The `x` sentinel protects a trailing newline in `$raw`, but `rt_normalize_path` may itself emit a trailing newline (e.g. via `echo`), so the sentinel is appended after that newline and the strip removes `\nx` correctly only if `rt_normalize_path` emits exactly one trailing newline. If `rt_normalize_path` ever emits no trailing newline (e.g. `printf`), the strip removes the last character of the path plus `x`. Verify `rt_normalize_path` always ends with a newline, or use `printf '%s'` inside the substitution and strip only `x`. (scripts/cooldown-supervisor.sh)
- [warning] f-43b2aeaf: `classify` sets `DRIVER_STOP_REASON` only in the exit-4 path (`classify_driver_park`); for other exit codes `DRIVER_STOP_REASON` is reset to empty at the top of `classify`, so the `case` falls to `*` and `STOP_NOTE` is used. That matches the intent, but the `build_session_error (scripts/cooldown-supervisor.sh)
- [warning] f-1146e3e5: If `unique_sibling` returns a path that already exists (or fails), `mv` could clobber or fail silently; the `[[ ! -d ... ]]  (scripts/auto-build-loop.sh)
- [note] f-e896d1a8: Counting lines with `grep -c ''` counts a trailing empty line if the file ends with a newline; if `.launches` is written with a trailing newline this overcounts by one. The assertion expects `1`, so it passes only if the file has no trailing newline. This is fragile against a writer change. (tests/test-cooldown-supervisor.sh)
- [note] f-d4fedbb1: The entry is correctly first and describes all five parts; the FR-21 sentence edit to the existing supervisor entry is present. No closing verb precedes an issue number. Looks compliant. (CHANGELOG.md)
- [note] f-5f41f95d: `rc` is initialized to 0 once and reused; after the first ` (scripts/harness-probe.sh)
