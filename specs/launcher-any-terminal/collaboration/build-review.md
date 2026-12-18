---
feature_id: launcher-any-terminal
date: 2026-12-17
status: final
phase: build
mode: review
subject_provider: claude
peer_provider: deepseek
peer_profile: deepseek
runner_fingerprint: ae8dc147cf1264834bab35d116b6ab96b06618f438763cde3a90621d78036dba
verdict: PASS
blocking_findings_open: 0
target_ref: HEAD
rounds_completed: 1
attempt_count: 1
bypass: false
---

# Peer Review: launcher-any-terminal — Build Phase

**Reviewer**: deepseek
**Scope**: both
**Rounds**: 1
**Verdict**: PASS

## Summary

The change makes `cct start` run Claude in the invoking terminal rather than forcing a cmux workspace, adds `direct` as a saveable backend, and makes setup preserve a saved backend on non-interactive runs. The core logic is sound and well-tested, but there are a few correctness and robustness concerns around the `is_interactive_terminal` gating, the `direct` fallback when a backend is unavailable, and the `saved_session_backend` grep fallback.

## Findings

- [warning] f-7be2c437: The new "cmux saved, not inside cmux, interactive" branch runs Claude directly in the terminal, but it does not check whether `cmux` is actually installed/available. If a user has `cmux` saved but is on a machine where cmux is missing, they silently get a direct session with a message implying cmux is available ("--shell cmux opens a new cmux workspace instead"). This is inconsistent with the later "resolved choice unavailable" path which reports unavailability. (adapters/claude-code/claude-code)
- [warning] f-fcabb7d0: When the resolved backend is unavailable and `is_interactive_terminal` is true, the code unconditionally runs `start_direct_session` with reason "$selected_backend is unavailable". This means a user who explicitly saved `tmux` and is in a terminal where tmux is missing gets a silent direct session rather than an error — a behavior change that may surprise users who expect tmux. The CHANGELOG documents this, but there is no opt-out or warning severity distinction between "saved backend missing" and "explicit --shell tmux missing" (the explicit case is handled earlier, good) — still, consider whether a saved-but-missing backend should warn more loudly or respect a `--strict` style flag. (adapters/claude-code/claude-code)
- [warning] f-6767621b: The non-jq fallback uses `grep -o '"sessionBackend"[[:space:]]*:[[:space:]]*"[^"]*"'` and then `sed 's/.*"sessionBackend"[[:space:]]*:[[:space:]]*"//; s/"//'`. The second `s/"//` strips only the first quote, which works because the pattern already consumed the opening quote — but if the value itself contains a quote or the JSON is minified with other keys on the same line, `head -1` may pick the wrong occurrence or the sed may leave trailing content. More importantly, this fallback silently returns empty on malformed JSON, which then causes setup to overwrite a user's config with the platform default. (adapters/claude-code/setup.sh)
- [note] f-e2fae67d: The comment correctly notes that `is_interactive_terminal` cannot be checked inside `resolve_session_backend` because command substitution makes stdout non-tty. However, the cmux-auto branch checks `is_interactive_terminal` but the `direct` branch does not — meaning a saved `direct` with no terminal attached will still call `exec_claude_in_current_shell`, which may fail or hang in a non-interactive context. The test "direct saved: runs here and says why, with no terminal check" explicitly encodes this, so it appears intentional, but it is worth confirming that `exec_claude_in_current_shell` handles a non-tty gracefully (e.g., for `-p` headless runs). (adapters/claude-code/claude-code)
- [note] f-54af3d19: The `where()` helper stubs `is_interactive_terminal`, `command_exists`, `ensure_cmux_available`, `ensure_tmux_available`, and the three session starters, but does not stub `is_inside_cmux` — it relies on `CMUX_WORKSPACE_ID` being set/unset. This couples the test to the implementation detail of how `is_inside_cmux` detects cmux. If that detection changes (e.g., to check a different env var), these tests will silently misbehave. (tests/test-claude-code-launcher.sh)
- [note] f-9e06fb5d: The CHANGELOG entry is very long (a single paragraph covering five distinct behavior changes). It is accurate but hard to scan; splitting into bullet points or a short lead sentence plus sub-bullets would improve readability for users checking what changed. (CHANGELOG.md)
- [note] f-88ad5396: `start_direct_session` takes a `reason` string that is echoed as `[info] $reason`. Several call sites construct this string inline, which is fine, but the function name and signature suggest it is a general "run here" helper while it also prints a message — mixing concerns slightly. Not blocking, but consider whether the `[info]` echo belongs in the caller for consistency with `start_cmux_session`/`start_tmux_session` (which print their own info lines). (adapters/claude-code/claude-code)
