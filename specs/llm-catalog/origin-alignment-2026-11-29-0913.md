# Origin alignment check — llm-catalog (S3, #556, after #557's verification)

Date: 2026-11-29 09:13 EST

Supersedes the 2026-11-29 00:14 record. Since then, the fixes to #557's
review were verified at 08f382f, and the owner forwarded that
verification, which answered the question left open: whether a failure
seen before a time-out or a crash should decide.

Origin sources: the 00:14 record's, and that verification, recorded in
`origin/2026-11-26-s3-rulings.md`, section "2026-11-29".

## What the verification asked, and where it stands

| The verification's point | Delivered in |
|---|---|
| "A tool call beyond the canary's that appears in a complete record before the cut-off should still fail the run" | `scripts/lib/llm-probe.sh`: a run the watchdog ends, or a crash, with such a call is `fail`, its detail saying how the run ended. A run that ends in an error or with no result is treated the same: it is the same gap by another route. Tests: a stall after the endpoint's own command (watchdog), a 500 after it (error), and a crash after it, each `fail` and `incompatible` |
| "Other capabilities (streaming, model identity, limits) should stay undecided on a cut-off run" | Any capability but `clean_exit` and that tool call which such a run shows failing is `unverifiable`, so the record's reason names only those two. A test: the stalled run's endpoint reports another model, and `model_identity` is `unverifiable` |
| "An unrelated crash will therefore point at the turn limit too" | The hint goes only to a run that failed before it wrote a record, given the option. Tests: a crash after the first record, and output that does not parse, carry no hint; a refusal that does not name the option still does |

`spec.md` FR-15 says the above, and corrects what a crash is: an exit other
than 0 or 1, or 1 with no error result, as the probe has always judged it.

## Mismatches

- **The mock caps a run at 10 turns without the option, where Claude Code has no cap.** As in the 00:14 record. No test relies on it.
- **Unchanged since the 00:14 record:** managed settings are not read; a variant name (`gpt-4o-mini` for `gpt-4o`) still matches; the stub gateway speaks Anthropic Messages only; a refused credential is an `unavailable` attempt; the native notice for `--continue` prints only where stamps exist.

Verdict: aligned
Confidence: high
