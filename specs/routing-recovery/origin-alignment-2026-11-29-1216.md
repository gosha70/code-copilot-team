# Origin Alignment Check — routing-recovery (#549, the tool canary's command alone)

Date: 2026-11-29 12:16 EST

Supersedes the 2026-08-24 09:00 record (last revised 2026-08-25). Since
then, #549 found that the probe's tool canary pre-approved every shell
command for a Claude Code backend (`--allowedTools Bash --permission-mode
acceptEdits`), so a backend could run a command of its own in the same
tool call as the canary's. FR-D2 gains one requirement; increment D's
scope is otherwise unchanged.

## Origin sources read

- The 2026-08-24 record's sources.
- #549, the bug as filed, and its proposed solution: put the canary's
  command in a script in the probe's private directory, allow only
  `Bash(sh <script>)`, drop `--permission-mode acceptEdits`, and test a
  mock backend that appends a command of its own, which must not run.
- The owner's answers of 2026-11-29, asked because #549 was filed before
  #547 found that a user rule allowing all of Bash still lets such a
  command run under those flags:
  - "Should the routing probe get the same guard hook?" — "Add the guard
    hook".
  - "When hooks are off for a routing probe … What should a tool-profiled
    probe do then?" — "Run it, journal a warning".

## What was asked, and where it stands

| The origin's point | Delivered in |
|---|---|
| The canary's command in a script in the probe's private directory | `scripts/lib/routing-probe.sh`: `canary.sh` (`RB_CANARY_COMMAND`, `sh canary.sh`), written beside the marker file, which it names by a relative path; `rb_prompt` asks for that command |
| Allow only `Bash(sh <script>)`; drop `--permission-mode acceptEdits` | The Claude Code backend command: `--allowedTools 'Bash(sh canary.sh)'` for a tool-profiled probe, and no permission mode for any |
| The guard hook | `cct llm test`'s guard and its hooks-off check moved to `scripts/lib/cct-canary.sh` (`cn_guard_settings`, `cn_hooks_off`); every Claude Code probe passes the guard with `--settings` |
| Hooks off: run it, journal a warning | The probe still runs, and journals `probe_guard_off`, naming what turned hooks off |
| A mock backend that appends a command of its own, which must not run | `tests/test-routing-recovery.sh`, through the real command line with the LLM catalog's mock harness and stub gateway: an honest backend passes; an appended command never runs, under no user rule and under one that allows all of Bash; with hooks off the probe runs and journals the warning |
| `injection.py` reads the canary's tool line | The probe replay accepts `sh canary.sh` alone and writes the marker itself; its tests drive the real `rb_prompt` through it |

## Mismatches

- **Pi backends get no guard.** The guard is a Claude Code hook; a Pi
  probe's command is unchanged apart from the prompt's tool line. #549
  concerns the Claude Code backend only.
- **A refused tool call does not fail the probe by itself.** `cct llm
  test` fails `tool_call` on any call beyond the canary's (#547); this
  probe only refuses it, and judges the canary as before. Not asked for.

Verdict: aligned
Confidence: high
