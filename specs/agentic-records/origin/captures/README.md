# Recorded captures

Ground truth for the `kiro-stream-json` source. Parsers and test fixtures
are derived from these bytes, never from a description of the format.

## `kiro-cli-3.8.1-stream-json.jsonl`

- **Recorded:** 2026-12-07 (events are stamped 2026-12-08 UTC), on the
  owner's Mac, by the orchestrating session.
- **Producer:** `kiro-cli 3.8.1`, engine `v3`, `payloadSchema: acp`,
  `acpProtocolVersion: 1`.
- **Command** (run in an empty scratch directory holding one three-line
  `notes.txt`):

  ```bash
  kiro-cli chat --no-interactive --output-format stream-json --trust-all-tools "<prompt>" > events.jsonl
  ```

  The prompt asked for six steps, one tool call each: read `notes.txt`,
  search it for `needle`, list `*.txt`, write `out.txt`, run `echo hello`,
  run `ls no-such-file`.
- **Result:** exit 0, 101 JSON Lines, `runFinished.status: success`,
  0.164 credits.
- **One edit:** the scratch directory's absolute path was replaced with
  `/workspace` on every line (`sed`, 54 occurrences). Nothing else was
  changed, added or removed. The file was scanned for a user name, an
  email address, an account id and a token before it was committed; none
  was present.

### What it shows

| Fact | Where |
|---|---|
| One event per line: `{"type": ..., "data": {...}}` | every line |
| Event types: `runStarted`, `sandboxStatus`, `sessionUpdate`, `metadata`, `runFinished` | `type` |
| `sessionUpdate` kinds: `session_info_update`, `agent_message_chunk`, `tool_call`, `tool_call_update`, `config_option_update`, `available_commands_update` | `data.update.sessionUpdate` |
| Six tool calls, paired by `toolCallId`; ACP `kind` is `read`, `execute` or `edit`; the human title is in `title` | `tool_call` |
| A tool call moves `pending`/`in_progress` to `completed` or `failed` | `tool_call_update.status` |
| The four shell results carry `rawOutput.exitCode`: 0, 0, 0 and 1 | `execute` calls |
| The read and the write complete with **no exit status**, only a message | `read`, `edit` calls |
| Only two records carry a timestamp (`turn_start`, `turn_end` in `_meta.kiro`); tool events carry none | `session_info_update` |
| Cost is reported in credits, not USD | `metadata.meteringUsage` |
| A `turnId`, an `executionId` and message ids appear in `_meta.kiro`; one run cannot show whether any of them survives a resume, so turn identity is **unknown** for this source, not false | `turn_start`, `turn_end`, `user_message_id_assigned` |

In this version the search and the listing were done through the shell
(`grep`, `ls`), so the capture has no dedicated search or glob tool call.
The issue's prototype, written against event files from CI jobs, reported
tool names `shell`, `write`, `read`, `grep` and `glob`; this capture is
what `kiro-cli 3.8.1` writes on this host, and it is the only recorded
input available to this feature.
