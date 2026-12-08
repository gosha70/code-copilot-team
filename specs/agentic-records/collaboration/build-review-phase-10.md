---
feature_id: agentic-records
date: 2026-12-08
status: final
phase: build
mode: review
subject_provider: claude
peer_provider: deepseek
peer_profile: deepseek
runner_fingerprint: ae8dc147cf1264834bab35d116b6ab96b06618f438763cde3a90621d78036dba
verdict: PASS
blocking_findings_open: 0
target_ref: feature/583-agentic-records
rounds_completed: 1
attempt_count: 1
bypass: false
---

# Peer Review: agentic-records — Build Phase

**Reviewer**: deepseek
**Scope**: both
**Rounds**: 1
**Verdict**: PASS

## Summary

The change adds a new `kiro-stream-json` source adapter, a documentation test suite, and a small redaction fix in the ingest pipeline. The adapter is well-tested against a pinned capture and handles malformed input defensively. A few correctness and design concerns remain around the redaction of metadata, the `_attributed` session-assignment logic, and the `_usage` unit handling.

## Findings

- [warning] f-e3c4a47d: The function decides whether to redact metadata by checking for a legacy-adapter marker in `record.attributes`, but the docstring says "a native source's record attributes are not [redacted]". This couples the redaction decision to an unrelated attribute key and will silently skip redaction for any native source that happens to set `ATTR_METADATA_JSON`, and will redact twice for a legacy adapter that does not. The condition should be based on the source's declared nature (e.g. a `legacy` flag on the source or a capability), not on the presence of a magic attribute. (scripts/session_analytics/ingest/pipeline.py)
- [warning] f-fe2b8122: The attribution logic is subtle and the docstring's claim ("a `runStarted` line ... and the unnamed lines directly after it belong to the NEXT session named") is not what the code does in all cases. A `runStarted` line that is followed by another `runStarted` before any named line will push both into `holding`, and both will be attributed to the next named session — but a `runStarted` that is the *last* line of a file with no following named session is attributed to `current` (the previous session), which contradicts "belong to the NEXT session named". The two-session test passes only because the second `runStarted` is followed by a named line. This is fragile for multi-session files where a run is truncated. (scripts/session_analytics/adapters/kiro_stream_json.py)
- [warning] f-5767ad34: When `unitPlural` is missing on some entries, `unit` is `None`, so `units` becomes `{None, "credits"}` and the function returns an empty `Usage()` — silently dropping a real cost because one entry lacked a unit label. The capture always sets `unitPlural`, but the robustness tests feed entries without it. A missing unit on one entry should not discard the others; either treat `None` as "unknown unit" and only sum entries with a known common unit, or fall back to the unit of the entries that have one. (scripts/session_analytics/adapters/kiro_stream_json.py)
- [warning] f-7b1b7f4a: When a tool result reports `status: "failed"` but no `exitCode`, `is_error` is set to `True`. That is a reasonable inference, but it conflicts with rule 1/rule 4 ("native outcomes ... stored verbatim") and with the CHANGELOG's own claim that "a tool result that completed with no reported outcome is stored with `is_error` NULL instead of 'not an error'". The `failed` status is a native outcome, so `is_error=True` is defensible, but the asymmetry (completed→NULL, failed→True) is not documented and the test `test_a_result_with_an_odd_exit_code_does_not_invent_one` asserts `[True, None, None, None]` for `[failed-no-code, completed-string-code, completed-bool-code, completed-non-dict]`, which encodes the asymmetry without explaining it. (scripts/session_analytics/adapters/kiro_stream_json.py)
- [warning] f-85ba25f1: The title is stored as the tool call's `text` specifically so that `code` redaction removes it (the comment explains this). But `text` on a `TOOL_CALL` step is otherwise unused by the Studio rule (only `prompt`/`human_input`/`message` steps become turns), so this is a side-channel: the title is neither a tool input nor a message, yet it is stored in a field whose redaction semantics happen to match. If a future change makes `TOOL_CALL.text` visible or counted, the title leaks. A dedicated redacted field (or storing the title inside `input` under a known key) would be clearer. (scripts/session_analytics/adapters/kiro_stream_json.py)
- [note] f-63eefc22: The `_message` tuple is reset to `None` by `_add`, so a `message` step is only merged with the immediately preceding chunk when no other step intervened. That is correct for the capture, but a `focus_update` or `context_usage` between two chunks of the same `replayId` would split the message into two steps. The capture interleaves `context_usage` between chunks in other turns (not this one), so this is a latent split. Consider keying the merge on `replayId` alone (a dict of `replayId -> seq`) rather than on "the last step". (scripts/session_analytics/adapters/kiro_stream_json.py)
- [note] f-a998a014: The test `chmod(0)`s a file and skips if `os.access` still reports it readable. On CI running as root (common in containers) the test silently skips, so the "unreadable file is skipped" path is never exercised in the environment most likely to run it. The `test_a_file_unreadable_at_load_is_counted` test covers the load path by unlinking, which is good, but the discover path is untested under root. (scripts/session_analytics/tests/test_adapter_kiro_stream_json.py)
- [note] f-42417f16: The README says cost is stored in credits, but `_usage` returns `Usage()` (no cost) when units disagree or are missing, and the `metadata` event's `meteringUsage` and the `turn_completion`'s `promptTurnSummaries` both carry the same credit value — the adapter sums `meteringUsage` entries only, so a stream that reports cost only in `promptTurnSummaries` (no `metadata` event) would store no cost. The README should state that cost comes from `metadata.meteringUsage` specifically, and that a stream without that event has no stored cost. (scripts/session_analytics/README.md)
- [note] f-ddad2ef3: The nested comprehension `for s in summaries for tool in (_dict(s).get(KEY_USED_TOOLS) if isinstance(...) else [])` calls `_dict(s).get(KEY_USED_TOOLS)` twice and is hard to read. A small helper or a `for` loop would be clearer and avoid the double lookup. (scripts/session_analytics/adapters/kiro_stream_json.py)
- [note] f-27d8c992: The project is taken from the first `pending_interaction`'s `consent.workspaceRoot`. A stream with no permission prompts (e.g. autopilot with no approvals) will have `project=None` even though the workspace is knowable from tool call `locations[].path`. This is a minor loss of information, not a bug, but worth noting since `project` drives grouping. (scripts/session_analytics/adapters/kiro_stream_json.py)
- [note] f-960bcfb2: The test asserts no closing verb precedes any issue number in the SA README, package README, and repo-structure, and in CHANGELOG paragraphs naming #583. This is a useful guard, but it will also fail on legitimate prose like "this fixes #583's regression" if such phrasing is ever added. The pattern is broad (`fix(?:e[sd])?` matches "fixes"). Consider narrowing to line-start or sentence-start closers, or documenting the constraint in a comment so future authors know to phrase around it. (scripts/session_analytics/tests/test_contract_docs.py)
- [note] f-85bec298: `discover` reads every `*.jsonl` file fully into memory to check its first object, then `load` reads the same files again. For a large root this doubles I/O and memory. The first-object check only needs the first non-blank line. (scripts/session_analytics/adapters/kiro_stream_json.py)
