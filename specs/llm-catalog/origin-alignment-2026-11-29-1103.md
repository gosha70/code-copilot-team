# Origin alignment check — llm-catalog (S3, #556, after the review of 052c0f3)

Date: 2026-11-29 11:03 EST

Supersedes the 2026-11-29 09:13 record. Since then, 052c0f3 was
reviewed: one finding to settle and one nit, which the owner forwarded.

Origin sources: the 09:13 record's, and that review, recorded in
`origin/2026-11-26-s3-rulings.md`, section "2026-11-29".

## What the review asked, and where it stands

| The review's point | Delivered in |
|---|---|
| An endpoint that asks for its own command and then answers 401 still comes out `unavailable`, "because the refused-credential branch sits above the new rule" | `scripts/lib/llm-probe.sh`: a tool call beyond the canary's in a whole record now outranks a refused credential, and `auth` then decides nothing, so the state's reason names `tool_call` alone. A new gateway switch, `auth-after-tool`; a test: with `extra-command` the run is `fail` and `incompatible` |
| The retry without `--max-turns` and the hint "should use the same test" | Both now ask whether the run wrote a record. A test: a harness that crashes after its first record, its stderr naming `--max-turns`, is neither run again without it nor pointed at it |

`spec.md` FR-15 says the above.

## Mismatches

- **The mock caps a run at 10 turns without the option, where Claude Code has no cap.** As in the 09:13 record. No test relies on it.
- **Unchanged since the 09:13 record:** managed settings are not read; a variant name (`gpt-4o-mini` for `gpt-4o`) still matches; the stub gateway speaks Anthropic Messages only; a refused credential with no such call is an `unavailable` attempt; the native notice for `--continue` prints only where stamps exist.

Verdict: aligned
Confidence: high
