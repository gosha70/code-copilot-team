# Origin alignment check — llm-catalog (S3, #556)

Date: 2026-11-28 09:35 EST

Supersedes the 2026-11-27 23:12 record. Since then, the owner had #556
filed and ruled on its fix.

Origin sources: the 23:12 record's, and the owner's ruling of 2026-11-28,
recorded in `origin/2026-11-26-s3-rulings.md`, section "2026-11-28".

## What the owner asked, and where it stands

| The owner's point | Delivered in |
|---|---|
| "Do the fix as proposed" | `tests/fixtures/llm-stub-gateway.py`: a tool result is read from the turn since the model's last message, past a trailing system-role message. `tests/fixtures/llm-mock-claude.py` sends Claude Code's token budget after each tool result for a Claude model name. The CLI suite and the capture each add a run with `claude-opus-4-8`, which passes, on the real binary too |
| "pass --max-turns 4 to both probe runs" | `scripts/lib/llm-probe.sh`: `LP_MAX_TURNS=4`, in the canary's run and the image run |
| "If Claude Code rejects the flag as unknown, re-run once without it and print a notice" | `_lp_turns_refused` drops the option after an "unknown option '--max-turns'" error and the run goes once more; `cct llm test` prints the notice. A test, through a mock that refuses the option |
| "add a check on the capture's option list that fails when --max-turns disappears" | `tests/test-llm-cli.sh`: the S4 capture's options that take a value (section 12) must include `--max-turns` |
| "Test the loop case ... and assert it stops after a few requests, not at the timeout" | A new gateway switch, `loop-tool-calls`; the suite asserts four requests and well under the 60 s bound; the capture shows the real binary stopping after four requests |

A run stopped at the limit is `unverifiable`, with the limit named in its
detail, as the owner then ruled: "a cut-off run decides nothing, as with a
time-out". `spec.md`'s FR-15 S3 notes say the above.

## Mismatches

- **The mock caps a run at 10 turns without the option, where Claude Code has no cap.** Its docstring says so. No test relies on it: with the cap raised to 1,000 the CLI suite still passes, 215 of 215. Only a mutation of the probe that drops the option reaches it.
- **Unchanged since the 23:12 record:** managed settings are not read; a variant name (`gpt-4o-mini` for `gpt-4o`) still matches; the stub gateway speaks Anthropic Messages only; a refused credential is an `unavailable` attempt; the native notice for `--continue` prints only where stamps exist.

Verdict: aligned
Confidence: high
