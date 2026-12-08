# Origin alignment check — agentic-records (amended: `waived` kept as a state)

Date: 2026-12-08 02:40 EST. Supersedes
`origin-alignment-2026-12-07-2212.md`, whose coverage table and
mismatch list still stand. Checked by the orchestrating session against
issue #583 (`origin/2026-12-07-issue-583.md`), read in full on
2026-12-07; the issue has not changed since (no comments, same body).

Origin: gosha70/code-copilot-team#583

Origin claim:
> "`run.expectations`: state per expectation from the observations."
> The issue's `ExpectationState` has five values: `met`, `not_met`,
> `unknown`, `waived`, `unevaluated`.

Working claim:
> FR-23 now reports a waived expectation as `waived` (precedence
> `not_met`, `unknown`, `waived`, `met`; `rate` stays met / (met +
> not_met)), and the auto-build source carries a waived verifier as
> `ExpectationState.WAIVED` (plan D19, D37). Session Analytics' own Runs
> output is unchanged: a waived result still reads `unknown` with
> `waived: true`, as FR-18 requires.

## What changed, and why now

| Where | Before | Now |
|---|---|---|
| `spec.md` FR-23 | a waived observation rolled up as `unknown` | `waived` is its own outcome |
| `plan.md` D19, D37 | the source mapped waived to `unknown` | the source emits `WAIVED`; `list_runs` maps it back for display |
| `tasks.md` US6, US8 | tests pinned `met/waived → unknown` | tests pin `waived`, and the unchanged `list_runs` output |
| `verification.yaml` FR-23 | the old statement and hash | regenerated; the other 28 entries are byte-identical |

An outside review of the pushed bundle (2026-12-07) pointed out that the
first wording lost a state the contract defines. Phases 6 and 8, which
implement it, had not been built: the unattended run stopped in phase 5,
so no admitted contract is in force and no built code is contradicted.

Mismatches:
  - none new. The six listed in the 2212 record are unchanged.

Verdict: aligned
Confidence: high
