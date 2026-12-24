# Origin alignment check — harness-refinement-loop

Checked 2026-12-23, at planning, before any build.

Origin: issue #550 (an RFC), its one comment tying it to the epic in issue
#552, and the owner's batch instruction of 2026-12-22.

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
> plugin-eval proof of concept with a pull request as the only apply
> path), ten decisions for the owner with defaults, and the invariants any
> later build must keep. The plan is a draft.

What matches: the loop described is the issue's loop, with the same six
steps, the same editable files, the human gate by default and the same
exclusions. Nothing is added to it.

What differs: the issue lists acceptance criteria for a build, and this
change delivers none of them. The reason is in the plan ("Why no build"):
the epic puts its Phase 0 decisions before any loop, and they are the
owner's. The batch instruction asked for issues to be planned and
implemented; this one is planned only, and the spec says so in its first
paragraph.

Verdict: aligned
Confidence: medium

Medium, not high: whether the owner wanted a first build from this RFC
before the Phase 0 decisions is not stated anywhere, and this change
assumes not.
