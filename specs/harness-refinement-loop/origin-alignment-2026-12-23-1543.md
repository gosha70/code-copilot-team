# Origin alignment check — harness-refinement-loop

Checked 2026-12-23, after the external review of pull request #626 and
the revision of `spec.md`, `plan.md` and `tasks.md` that answers it.
Still at planning, before any build. It replaces the record of 01:38.

Origin: issue #550 (an RFC), its one comment tying it to the epic in issue
#552, and the owner's batch instruction of 2026-12-22. Both issue texts
were read again against the revised files.

Origin claim:
> An RFC: add an optional loop that records a baseline trace of a coding
> task, lets an editor propose limited structured edits to workflow
> instructions, guardrail rules and tool guidance, probes candidates in
> isolation, reports behavioural contrast, applies only accepted edits
> behind a human-review gate by default, and stores lessons. A config
> flag, docs and tests. No model weights.

Working claim:
> A design answer to the RFC and no build: the eight acceptance criteria
> mapped to what the repository has and lacks, three options, a
> recommendation (decide the epic's Phase 0 items first, then a
> plugin-eval proof of concept with a pull request as the apply path of
> the first version), eleven decisions for the owner with defaults, a
> cost formula with sourced inputs, and the invariants any later build
> must keep. The plan is a draft.

What changed since the last record, and how each change sits with the
origin:

1. The patch schema (D4) now defaults to waiting for the epic's Phase 0
   schema. wiki-studio's harness-edit record moved to the lesson step
   (D8): it holds an accepted edit in prose with no diff, and its own
   documentation says it is not the epic's patch schema. This is closer
   to the epic, which lists the shared patch schema as open.
2. Cost is a formula with named inputs, every figure marked as an
   estimate from the single #363 measurement. The claim that only
   `claude plugin eval` can load a candidate harness is withdrawn:
   `claude --plugin-dir` exists and is untested here. The eval cases a
   proof of concept needs are named as work to do. The epic asks for
   cost visibility; nothing in the origin is narrowed.
3. "No code path writes to the default branch, to `adapters/` or to an
   installed harness" is now a limit on the first version (FR-9), and
   the review surface and later opt-in auto-apply are a decision for the
   owner (D11). The epic leaves both open ("What is the default review
   surface", "Auto-apply is opt-in per repo and per component"); the
   earlier text had settled them. The rule that a person reads every
   guardrail diff (FR-1) is unchanged and holds in every version, as the
   issue ("human-review gate by default", "Replacing existing safety
   rails" out of scope) and the epic ("never for safety rails without
   explicit sign-off") require.

What matches: the loop described is the issue's loop, with the same six
steps, the same editable files, the human gate by default and the same
exclusions. Nothing is added to it.

What differs: the issue lists acceptance criteria for a build, and this
change delivers none of them. The reason is in the plan ("Why no build"):
the epic puts its Phase 0 decisions before any loop, and they are the
owner's. The batch instruction asked for issues to be planned and
implemented; this one is planned only, and the spec says so in its first
paragraph. Issues #550 and #552 stay open.

Verdict: aligned
Confidence: medium

Medium, not high: whether the owner wanted a first build from this RFC
before the Phase 0 decisions is not stated anywhere, and this change
assumes not.
