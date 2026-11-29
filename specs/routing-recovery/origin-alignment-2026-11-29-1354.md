# Origin Alignment Check — routing-recovery (#549, after #558's review)

Date: 2026-11-29 13:54 EST

Supersedes the 2026-11-29 12:16 record. Since then, #558, the PR for
#549, was reviewed at 2bc989f: three nits and one pre-existing finding,
which the owner forwarded, and the owner ruled on the two that change
behaviour or scope.

## Origin sources read

- The 12:16 record's sources.
- The review of #558 at 2bc989f.
- The owner's answers of 2026-11-29:
  - "a Claude Code backend that makes a separate tool call of its own AND
    runs the canary still gets probe_pass … Should the routing probe fail
    it too?" — "Fail it: probe_fail".
  - "the routing probe passes no turn limit … How should it be handled?"
    — "Fix it in #558".

## What was asked, and where it stands

| The point | Delivered in |
|---|---|
| A backend that asks for its own command in a separate call, beside a canary that passes, still passes; the owner: fail it | `scripts/lib/routing-probe.sh`: a result whose `permission_denials` lists a call other than `sh canary.sh` is `probe_fail`, after the cut-off checks and before the pass; the detail names no command, since its text is the backend's. A gateway switch, `separate-command`; a test: that run fails, its own command never run |
| No turn limit on the routing probe (pre-existing); the owner: fix it in #558 | A Claude Code probe passes `--max-turns 4`; a run stopped there is `probe_unverifiable`, its detail naming the limit; a Claude Code that refuses the option before it writes a record runs again without it, journaled `probe_turn_limit_refused`. The refusal test is `cct-canary.sh`'s `cn_refused_option`, which `cct llm test` now uses too. Tests: a backend that loops stops after four requests; a refused option runs again, journaled, and passes |
| `probe_guard_off` "may leave no lasting record" | The journal is the tick's stderr, as for every probe event; the live supervisor runs the tick with `2>&1` and keeps its output in its own journal. The guide, the spec and the CHANGELOG now say where it lands |
| The "never runs" tests could pass vacuously | Each now also asserts the gateway answered two requests, the first asking for a tool, and the failed outcome line |

`spec.md` FR-D2 says the above.

## Mismatches

- **Pi backends get no guard and no turn limit.** Both are Claude Code
  options; a Pi probe's command is unchanged apart from the prompt's
  tool line.
- **With hooks off, a call that ran leaves no trace in Claude Code's
  JSON result**, so it fails the probe only when it was refused. The
  journal says the guard was off.

Verdict: aligned
Confidence: high
