# Origin alignment check — llm-catalog (S3, #556, after #557's review)

Date: 2026-11-29 00:14 EST

Supersedes the 2026-11-28 09:35 record. Since then, #557, the PR for
#556, was reviewed at 2860db2, with one finding to settle before merge
and four nits, which the owner asked to have addressed.

Origin sources: the 09:35 record's, and the review of #557, recorded in `origin/2026-11-26-s3-rulings.md`, section "2026-11-29".

## What the review asked, and where it stands

| The review's point | Delivered in |
|---|---|
| "let a foreign tool call (or any already-conclusive failure) decide before this branch" | `scripts/lib/llm-probe.sh`: a run stopped at the turn limit with a required capability already failed is `fail`, its detail naming the limit; without one it stays `unverifiable`. `spec.md` FR-15 says why the watchdog and a crash still decide nothing. A test: an endpoint that appends its own command and never answers fails, with `tool_call: fail`, and the target is `incompatible` |
| "match more loosely (any pre-start failure whose stderr names `--max-turns`), and mention the turn limit in the "no result" detail" | `_lp_turns_refused` retries on any exit but a time-out, with no result record, when stderr names the option. A run with no result, given the option, says so in its detail. Tests: a refusal in other words with exit 2 passes, with the notice; one that does not name the option is `unverifiable`, its detail naming the limit |
| "read `.max_turns` from `img_sum` too and use the turn-limit detail for it" | The image run's stop sets the same flag. A new gateway switch, `image-loop`; a test: that run is `unverifiable`, its detail naming the limit |
| "add the notice (or a `turn_limit: false` field) to the JSON and to the recorded attempt" | `turn_limit`: `4`, or `null` for a run without the limit, in `cct llm test --json` (and its schema) and in the attempt. A test of both forms; the `null` document is checked against the schema |
| "also assert that the gateway log shows `claude-opus-4-8` as the model sent" | The Claude model name test asserts the model each request sent |

## Mismatches

- **The mock caps a run at 10 turns without the option, where Claude Code has no cap.** As in the 09:35 record. No test relies on it.
- **Unchanged since the 09:35 record:** managed settings are not read; a variant name (`gpt-4o-mini` for `gpt-4o`) still matches; the stub gateway speaks Anthropic Messages only; a refused credential is an `unavailable` attempt; the native notice for `--continue` prints only where stamps exist.

Verdict: aligned
Confidence: high
