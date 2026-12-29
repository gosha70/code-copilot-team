# Origin alignment check — saas-delivery-benchmark

Checked 2026-12-29 20:12 UTC by the orchestrating session (not by the owner),
before the small run. Changed since the approved plan: what a tree that does not
start counts as (FR-10), an unrecorded cost or time, equal differences on
every task (FR-26), what is on the grading machine (FR-11), where the time to hand-off comes from, and a wrapper
for the `plain` arm in P3; how the `cct` arm gets the tools that
FR-2 gives every arm; and, new, on the owner's limit of 50 US dollars, one small
run in the place of the pilot and the full run. No measure changed.

Origin: issue 658, copied to
specs/saas-delivery-benchmark/origin/2026-12-27-issue-658.md, and the
owner's instruction as the orchestrating session reported it, in
specs/saas-delivery-benchmark/origin/2026-12-27-owner-instruction.md

Origin claim:
> Design a reproducible, SaaS-oriented benchmark and a concise evidence
> report for prospective design partners, using the existing benchmark
> harness and Session Analytics instead of a new platform. Compare the same
> agent and model in fresh workspaces: a baseline with no CCT policy or
> enforcement against the documented CCT workflow (SDD, verification,
> independent cross-model review), on 5 to 10 bounded SaaS features with
> evaluator-only checks out of reach of both arms, at least 3 repetitions,
> every attempt kept. Report the five groups of business measures with
> denominators, unknown never as zero, tokens and time and no invented
> dollars. The 9 of 19 is first-pass review rejection in a cohort without a
> control arm and must stay that in every summary. Reuse issue 649's
> completion-claim measurement. Three documents: technical report, one-page
> summary, design-partner guide. A no-spend fixture run first; preregistered
> definitions, run matrix and budget for approval before any paid pilot.
> Planning only is authorized. The owner: "Plan #658", then "Approve the
> plan" for the phases without paid runs.

Working claim:
> spec.md defines the attempt as the unit, two arms as the issue describes
> them (plus an optional stronger baseline put to the owner), ten original
> tasks on one public MIT-licensed starter with checks sealed away from both
> arms and graded only after all attempts end, equal ceilings per attempt,
> order, stopping rules and what counts as an attempt, every metric of the
> issue's table with definition, denominator, source and missing-evidence
> rule, a paired analysis with its interval and a calculated detectable
> size, the sentences a summary may and may not contain, a run matrix with a
> budget (pilot, then full run) and the outlines of the three documents.
> plan.md says what the existing runner and records already do and names the
> additions. tasks.md has six phases; the first three spend nothing. Status
> is approved for the first three phases; no paid run is authorized.

Mismatches:
  - The issue asks for 5 to 10 tasks and at least 3 attempts for each. The
    small run has one attempt per task and arm and as many tasks as 50 US
    dollars in total allow, one or two by the assumptions. The owner chose
    this after being told that it cannot show whether CCT is better. The
    spec says so, and the larger experiment stays described for later.
  - The issue expects the comparison to show CCT's impact. The spec says
    first that an experiment of the size the issue proposes can show only a
    very large difference (about 40 points in pass rate for 10 tasks and 3
    attempts) and promises a paired record, the overhead and an explicit
    "not distinguished" result instead of a proof. This narrows what the
    issue hopes for; it does not change what the issue asks to be built.
  - The issue has two arms. The spec recommends a third in the full run
    (the plain agent with one fixed self-check turn), as decision D3. The
    owner can decline it and the design is then the issue's.
  - The issue names issue 390 as a "prior matched harness-policy
    evaluation". Issue 390 was closed as not planned and never ran; the spec
    says so and reuses only its design notes.
  - The CCT arm marks its plan approved automatically, where the documented
    workflow has a person approve it (FR-4). The issue asks for "the
    documented CCT ... workflow enabled"; an unattended benchmark cannot
    include a person, and the report must say the human gate is unmeasured.
  - The CCT arm's sessions are allowed the tools of the other arms, the shell
    included. CCT's installer leaves that to its user and its auto-build
    driver names no tools, so without it an unattended session cannot run the
    project's tests (the trial of 2026-12-29). FR-2 asks for the same tools
    in every arm, and the report says that the benchmark gave them.
    No session is given `Glob` and `Grep`, which the driver's cannot be given;
    a sub-agent that CCT ships may name them, as part of the treatment.
  - "Requirement coverage at first declared completion" is defined for the
    CCT arm as the tree at the last phase's first hand-off, which already
    contains the gates' effect on earlier phases (FR-14). The issue did not
    define it.
  - The interactive estimate of issue 649 is declared not applicable (no
    interactive session exists in the experiment); only the counted figure
    is reused, for the CCT arm.
  - Harness Studio is not used: the reports are Markdown. The issue allows
    Studio reporting "only if justified".
  - The issue says to use the existing harness; benchmarks/README.md says
    that harness does not author benchmarks. The spec puts the conflict to
    the owner as decision D7.
  - Dollar figures appear in the budget for approval and once in a report
    appendix as what the run cost. The issue forbids invented savings and
    asks for tokens and time in the results, which the spec keeps (FR-24).
  - The issue wants the task brief and checks defined before running. They
    are, but in a private file that the owner reads; the repository holds
    their hashes until the report.
  - The attempts need a Lima virtual machine on the owner's Mac. The issue
    asks for "fresh, isolated workspaces" and checks "inaccessible to both
    arms"; a workspace directory alone does not give the second.

Verdict: aligned
Confidence: medium

Medium, not high: the instruction file is a second-hand record of the owner's
words. Checked by
reading the issue against spec.md's table "How each demand of the issue is
answered", the runner, the dogfood adapter, the claude-code backend, the
auto-build documentation and issue 390 on master at 56900b7.
