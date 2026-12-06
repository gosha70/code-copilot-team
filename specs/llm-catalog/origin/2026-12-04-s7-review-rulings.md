# S7 rulings — the review of #569 at c6ff63d

The owner's rulings of 2026-12-04 on the review of #569 (S7, Pi) at
`c6ff63d`, which found one issue to settle before merging and five nits.

What the choices rested on, read from the code:

- **Subagents.** CCT's Pi child sessions
  (`adapters/pi/runtime/agents/child-session.ts`) start as
  `pi --mode json -p … --no-session`, with no provider extension and no
  `--provider`, and `provider.js` removes `CCT_PI_PROVIDER` once it has
  read it. So a subagent of a `pi-code --llm <target>` session ran on Pi's
  default provider and model, with no notice. The child's environment
  scrub removes `*_KEY` variables unless kept, so a catalog target's
  credential variable would not reach a child either.
- **The probe's guard.** A run is called unguarded only when the canary's
  command ran with no call in the guard's log; a guard that did not load,
  with an endpoint that asked only for its own commands, went unnoticed.

## The rulings

1. **Subagents run on the same target.** A child session of a
   `pi-code --llm` session loads the provider extension and runs on the
   same catalog target, provider and model; the target's credential
   variable is kept through the child's environment scrub. A subagent
   manifest's own model is not applied there, and is reported as not
   enforced, as its permissions are.
2. **The nits are fixed in #569:** the guard writes a marker when it loads,
   and a probe run without it is unverifiable, never a pass; `pi-code`
   restores `set -u` after loading the libraries; the guide says a Bearer
   endpoint on Anthropic Messages gets the key in both `Authorization` and
   `x-api-key`; the stamp records a `--session-dir`, so a session saved
   there can be established; and a `--session` prefix without `--llm` that
   names exactly one session, a stamped one, resumes it on its target.
3. **#561 records the third occurrence** of the launch-ack race, on #569's
   first CI run.
