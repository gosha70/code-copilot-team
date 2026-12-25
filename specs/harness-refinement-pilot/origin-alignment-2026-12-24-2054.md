# Origin alignment check — harness-refinement-pilot

Checked 2026-12-24 (UTC time in the file name) by the orchestrating session
of the batch (not by the owner), after the code review of the built branch.
It replaces the earlier record of the day, which went stale when the review
fixes (commit 5d62e3b) changed spec.md and one word of plan.md.

Origin: https://github.com/gosha70/code-copilot-team/issues/550 with its two
comments; the merged design `specs/harness-refinement-loop/` (spec.md,
plan.md, tasks.md), which the owner adopted in the comment of 2026-12-23;
the owner's standing instruction of 2026-12-24 for this batch; and the
owner's instruction to build this issue, which reached the planner through
the orchestrating session and not first-hand.

Origin claim:
> An optional loop that records a baseline, lets an editor propose limited
> structured edits to harness files, runs candidates isolated from the main
> workspace, reports behavioural contrast with pass/fail and regression
> signals, and applies only accepted edits after validation behind human
> review; with a flag, docs and tests; no model weights, no editing of
> arbitrary code, no replacing of safety rails. As adopted by the owner:
> Option 1 of the merged design, a manually triggered pilot with one
> candidate on the plugin-evaluation loop; edits limited to workflow and
> tool-guidance skills; a person reads every guardrail diff in every
> version; the starter passes the budget and the loop never raises it;
> every proposed, accepted and rejected edit is recorded with its evidence;
> a pull request is the only apply path. Implementation approved; paid runs
> need separate approval.

Working claim:
> specs/harness-refinement-pilot/{spec.md,plan.md,tasks.md} bind one script,
> `scripts/harness-probe.sh`, with `check` (an allowlist of edits to
> existing `shared/skills/<name>/SKILL.md` files, the four guardrail skills
> of the design's FR-1 excluded), `run` (two plugin copies exported and
> generated in a temporary directory, one `claude plugin eval` invocation a
> side under a budget passed on the command line and shared by both, a
> comparison of target and regression cases, a record under
> `.cct/harness-refinement/<run-id>/`) and `decide` (the decision and who
> made it; `accepted` only for an `improved` complete run). A suite that
> uses a stand-in for `claude`, a guide and a changelog entry. No paid run
> in the build, the tests or `test.command`; the first real run, its
> command and its estimated cost are written down for the owner.

Mismatches:
  - The design's pilot plan builds the candidate's plugin from a detached
    worktree; the spec exports both trees with `git archive` instead.
  - The design's pilot plan lists the eval cases for the first behaviour and
    a regression set as work to do before any run; the spec leaves them
    out and says why (they cannot be loaded or checked without a paid run,
    and the owner's comment puts the target and grader in the next review).
  - The design proposes a wiki-first target for the first run; the spec
    proposes master against itself on the three existing cases as the first
    paid run.
  - The issue's acceptance criteria are not all met: the flag is not built
    (the adopted D9(a)), the baseline and the contrast report exist only for
    hand-made results until a paid run, and the lesson step stays manual.
    The pull request closes no issue (`pr.closes` is `"none"`), and spec.md
    lists what stays open.
  - The build approval was relayed, not read first-hand by the planner.

None of these reverses anything the issue or the design asks for. The
first is a stricter way to meet the design's isolation requirement; the
second and third leave work for the owner's review that the owner's own
comment places there; the fourth is stated in the spec. The design's
requirements FR-1 to FR-9 are carried over unchanged: the editable set, the
isolation, the budget rule, the record and the pull-request-only apply path.

Verdict: aligned
Confidence: high

What changed since the last record, all stricter or more accurate:

- The comparison reads one more field of the result document,
  `skippedPaidGraders`, and a run that has it gives no verdict (FR-21).
- FR-3 says `decide` exits 4 when it cannot write the record.
- FR-8 no longer claims that no candidate can widen the allowed set: that
  holds when the probe is run from a checkout of the base, which the guide
  now says to do, and the script refuses when it is the candidate's own
  changed copy.
- The constraint on test signals names what the suite sends to a probe it
  started itself.

The design's invariants are unchanged: a person reads every edit, nothing
lands except through a pull request, the probe never raises its budget. The
review found one input that broke the last one (an overflow on an absurd
cost) and it is fixed. No paid evaluation has been run.

The verdict stands.
