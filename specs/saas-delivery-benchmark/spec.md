---
feature_id: saas-delivery-benchmark
spec_mode: full
status: approved
date: 2026-12-27
issue: https://github.com/gosha70/code-copilot-team/issues/658
origin:
  issue: gosha70/code-copilot-team#658
  urls:
    - https://github.com/gosha70/code-copilot-team/issues/658
  transcripts:
    - specs/saas-delivery-benchmark/origin/2026-12-27-issue-658.md
    - specs/saas-delivery-benchmark/origin/2026-12-27-owner-instruction.md
---

# Spec: a controlled comparison of CCT with a plain coding agent on SaaS
feature work (issue 658)

**Status: approved by the owner on 2026-12-27, verbatim: "Approve the plan", in answer to
"Do you approve the amended plan with its seven recommendations, including the
virtual machine and pushing the plan?"** So D1 to D7 are taken as recommended.
The approval covers only the phases that spend nothing on runs (P1 to P3 in
`tasks.md`). The pilot (P4) and the full run (P5) each need the owner's own
"go" after the evidence named for them.

**Changed on 2026-12-29: one small run takes the place of the pilot and the
full run.** The owner set 50 US dollars as the limit for all benchmark runs
together. D3 to D6 and the matrix below stay as they were approved, for a
later experiment with more money; what runs now is "The small run".

**Run on 2026-12-29, graded on 2026-12-30.** The result is in
[`docs/saas-delivery-benchmark.md`](../../docs/saas-delivery-benchmark.md). Two
things differ from "Documents" below. The checks, the solutions and the
guesses written before the run are not published with the report: they stay
encrypted until the owner opens them. The briefs of T2, T3 and T5 are not
published either, because no arm attempted them and they can still be used.

## Read this first: what the comparison can and cannot support

The issue hopes for evidence a SaaS engineering leader can use. The experiment
it proposes (5 to 10 tasks, at least 3 attempts per task and arm) is small.
Calculated for 10 tasks and 3 attempts per arm (`power/results.txt`):

- The estimate of the difference in pass rate will carry an interval of about
  **plus or minus 24 points**.
- A true difference of 25 points would show as a clear difference in about 4
  of 10 such experiments; it takes about **40 points** to show in 8 of 10.
  With 5 attempts per arm the interval is about plus or minus 18 points.
- If the plain agent already passes most tasks, there is little room above it
  and the chance of showing anything falls further.
- Requirement coverage (the share of a task's requirements met) is a finer
  measure. It could show a difference of about **15 to 20 points**, provided CCT helps
  about equally on every task. If its effect differs a lot between tasks (by
  20 points or so), even a true 20 points would show only about half the time.
  It is still the finer of the two, and therefore the main result (FR-25).

Public evidence points the same way: an added reviewer lifted a weak coder a
lot and a strong coder by about 3 points, and several process studies found no
effect or a negative one (`prior-art.md`, "Scaffold, review and process").

So this plan does not promise a proof that CCT improves quality. It promises
three things that hold whatever the numbers are:

1. **A traceable, paired record** of what each arm delivered on the same tasks
   under the same ceiling, with every attempt kept, and with intervals.
2. **The overhead, measured:** the time and model usage that the CCT workflow
   adds, and what its gates caught on the way.
3. **An explicit "not distinguished" result** when the interval includes
   zero, stated with the size of difference the run could have detected.

A larger claim ("CCT reduces defects for SaaS teams") needs more tasks, more
than one codebase and tasks written by someone else. That is a later, larger
experiment, and it is outside this feature.

## Decisions for the owner

Seven decisions. Each has a recommendation; approving the plan as it stands
takes all seven recommendations.

| # | Decision | Recommendation | Alternative | What changes with the alternative |
|---|---|---|---|---|
| D1 | Where the tasks come from | Write 10 original tasks on one public, MIT-licensed SaaS starter (`fastapi/full-stack-fastapi-template`, pinned), with checks kept away from both arms. No public benchmark fits (`prior-art.md`) | Adapt tasks from a public feature benchmark (DeepSWE, Apache-2.0) | Tasks written by others remove the author's bias, but they are public since July 2026 (the model may have seen them), are not SaaS-shaped as a set, and the one image inspected is built for another processor: unproven on this Mac |
| D2 | Builder model and effort, the same in every arm | `claude-opus-5-6` at high effort, as in the owner's own auto-builds; reviewer DeepSeek, as documented | `claude-sonnet-5-6` | Half the price per token (2 and 10 US dollars per million input and output tokens against 4 and 20, read on 2026-12-27) and probably more room above the baseline, but the result then describes CCT with a mid-tier builder, not CCT as it is used |
| D3 | Arms | Two arms in the pilot (`plain`, `cct`). In the full run add `plain-recheck`: the plain agent plus one fixed "check your work against the requirements" turn | Two arms throughout, as the issue describes | Without the third arm a better CCT result cannot be told apart from "any second look helps". It adds 30 cheap attempts (expected about 150 US dollars) |
| D4 | Size of the full run | 10 tasks, 3 attempts per task and arm (the issue proposes 5 to 10 tasks and at least 3 attempts). Simulated against 8 tasks with 5 attempts, it is as good or better on the main result unless CCT helps equally on every task, with a quarter fewer attempts (60 against 80 in two arms). Decide on 5 attempts only after the pilot shows the spread | 8 tasks with 5 attempts | About 2 days less authoring; a third more spending and running time; better only for the second result, delivered attempts |
| D5 | Billing and the hard ceiling | A dedicated API key in a workspace of its own, with that workspace's monthly spend limit set by the owner in the provider's console to the approved ceiling. The API credits that come with a Claude Max, Ultra or Team plan do not cover Claude Code, so this is extra money | The owner's subscription login | The subscription cannot be isolated from the owner's own settings without extra work, is rate-limited (which distorts timing), and has no ceiling the run cannot pass |
| D6 | Budget ceilings | Pilot: 300 US dollars (expected about 75). Full run: 700 with two arms, 900 with three (expected about 375 and 525). Released one stage at a time | Lower ceilings | A lower ceiling stops the run earlier; cells not run are reported as not run and the intervals widen |
| D7 | The custom tasks and the README's rule | Accept that this feature adds a task set written here, and say so in `benchmarks/README.md`, which today says the harness "does not author benchmarks" | Keep the rule and use only public tasks | Then D1's alternative applies |

Approving the plan also allows one thing outside the repository: P1 creates a
virtual machine for the benchmark on the owner's Mac with Lima, which is
already installed there, and downloads a Linux image and Docker packages into
it (FR-8). It does not touch the Lima machine that is already running, or the
owner's Docker.

Two things the owner should know before deciding, both found while planning:

- **Issue 390 produced no result.** Issue 658 lists it as "prior matched
  harness-policy evaluation". It was closed as not planned on 2026-11-07 and
  no run exists. Its design notes are reused here (frozen arms, proof of what
  each arm loaded, no silent discards); there is no earlier comparison to
  build on.
- **The benchmark harness's two checks were run, in part.** The closing note
  of issue 390 and `benchmarks/README.md` say they were never run. The
  repository has both records, committed on 2026-07-18 (`1dde21a`):
  `specs/benchmark-harness/dogfood/*/VERDICT.md`. Gate 1 ran 6 of its 12
  tasks (Python and JavaScript only). Gate 2 ran 3 attempts and all three
  passed, so it showed that the harness agrees with a person on good output
  and **never showed that it catches bad output**. That gap is closed for
  this benchmark by the task validation of FR-12, before any paid run.

## User Scenarios

### US1: I can see the whole pipeline work, with failures and unknowns, without
spending anything (Priority: HIGH)

**Given** a checkout of the repository and no model credentials
**When** I run the fixture comparison
**Then** it runs both arms on a toy task with stand-ins for the agents,
grades them with sealed checks, and prints the paired table with every
denominator, including an attempt that failed its checks, one that timed
out, one stopped by its budget, one void for an infrastructure fault and one
whose evidence is unknown. A second run gives the same table.

### US2: I approve a pilot knowing what it costs and what it must show (Priority: HIGH)

**Given** the fixture run, the validated tasks and the frozen run manifest
**When** I read the pilot section
**Then** I see the run matrix, the ceiling in dollars, the expected tokens
and hours, what I must do in person, and the conditions under which the full
run is not worth paying for.

### US3: I read what the comparison showed, and what it did not (Priority: HIGH)

**Given** a finished pilot or full run
**When** I open the technical report
**Then** every figure has its count and denominator, every attempt is listed
whatever its end, and each claim in the one-page summary points to the rows
it stands on, with its limit beside it.

### US4: A team that wants to try the same comparison knows what leaves its
machines (Priority: MEDIUM)

**Given** the design-partner guide
**When** an engineering lead reads it
**Then** they know how to run the comparison on work they chose, what is
recorded, that nothing is sent to the maintainer unless they send it, and
what the model providers they configure will see.

## Requirements

### The unit and the arms

- **FR-1 (unit).** The unit is one **attempt**: one arm working once on one
  task from the task's pinned starting state, in a workspace of its own,
  until it hands off or is stopped. A **cell** is (task, arm, repetition). A
  **block** is one task and one repetition with every arm.
- **FR-2 (arms).** Every arm uses the same Claude Code version, builder model
  and effort (D2), the same task brief word for word, the same tools and
  permission mode (`acceptEdits`; read, edit, write, shell, search and the
  agent's own planning and sub-agent tools), network access, Docker, and the
  project's own tests. No arm has an MCP server.
  - `plain`: one headless session (`claude -p`) started in the workspace
    with an **empty configuration directory**: no CCT file, no plugin, no
    hook, none of the owner's settings, memory or `CLAUDE.md`. The prompt is
    the brief and three fixed sentences: implement what the brief asks; you
    may run and add tests and start the application; when you are finished,
    say so and summarise what you did. Claude Code's own features stay on
    (its planning, its task list, its sub-agents, reading a `CLAUDE.md` of
    the project if one exists). It is not `--bare`, which would switch
    ordinary features off.
  - `plain-recheck` (D3): `plain`, then one more turn in the same session
    with a fixed text: compare your work with each numbered requirement of
    the brief, run the tests, fix what is missing, then say that you are
    finished.
  - `cct`: CCT installed as `docs/install.md` describes, at the pinned
    commit, into the attempt's own configuration directory. A plan session
    is given the same brief and writes the feature's spec, plan and tasks.
    The auto-build driver (`scripts/auto-build-loop.sh`) then builds it
    phase by phase with the project's test command as `test.command` and
    DeepSeek as the gating reviewer, with the driver's documented defaults.
    The installer leaves it to its user which commands a session may run
    without asking, and the driver names none, so a session with nobody there
    is refused even the project's tests. The arm therefore adds the shared
    permissions to the installed settings, and the report says so. The shared
    list has no `Glob` and `Grep`: on Linux Claude Code has them only when its
    command line names them, which the driver does not, so every arm searches
    with the shell. The arm record has the tools of the sessions and the
    number of refused calls. (Found by the trial of 2026-12-29.)
- **FR-3 (what the treatment is).** The treatment is **everything** that
  differs between `plain` and `cct`, as one bundle: the CCT rules, skills,
  agents and hooks in context; the plan session and its documents; work
  split into phases; the driver running the tests and refusing a failing
  phase; fix sessions; a second model from another provider reviewing each
  phase; the driver's commits; and the additional time and model usage all
  of that takes. No report or summary may credit a single part (the review,
  the spec, the test gate) with a difference. That needs an ablation, which
  is a separate decision and a separate issue.
- **FR-4 (the human gate is replaced).** CCT's documented workflow has a
  person approve the plan. In the benchmark the plan is marked approved
  automatically and no person reads it. Both arms therefore run with no
  human in the loop, and the report says in its first section that the
  effect of the human approval gate is not measured.
- **FR-5 (proof of what each arm loaded).** Each attempt records the
  configuration directory's file list with hashes before the first session,
  the Claude Code version, the model identifiers the sessions report, the
  CCT commit, and the reviewer's identity and model from the driver's
  reviewer probe. An attempt of `plain` whose record shows any CCT file, or
  of `cct` whose record lacks the plugin, is `invalid_arm`: kept, listed,
  and excluded from every comparison.

### The tasks and their checks

- **FR-6 (task set).** Ten tasks on one starting repository (D1), fixed
  before any paid run, listed under "The tasks" below. There are no reserves:
  once the first manifest is frozen, no task is added, dropped, replaced or
  changed because of a result. Each task has: a brief; numbered
  acceptance requirements `R1..Rk` inside the brief; the starting commit;
  evaluator checks; a reference solution; at least two plausible wrong
  solutions; and a category for each check from the list in FR-9.
- **FR-7 (how the requirements reach the arms).** The brief with its
  numbered requirements is the only statement of the task, and it is the
  same file for every arm. In `cct` the same file is also the origin of the
  generated spec. The brief names the project's test command. It does not
  name, describe or hint at the evaluator checks.
- **FR-8 (the checks stay out of reach).** Two barriers, then a search.
  - **A machine of its own.** Every attempt of every arm runs in a Linux
    virtual machine that shares **no folder** with the Mac, has its **own
    Docker**, and cannot open a connection to a service on the Mac. It is a
    fresh copy of one prepared image, and holds only the workspace, the arm's
    tools and the benchmark's own keys. The owner's home directory, this
    repository's working copies and their Git history, past session
    transcripts and the task files are not on it. A container using the
    owner's Docker, or a second user account using it, would not do: the
    tasks need Docker, and whoever controls the owner's Docker can mount the
    owner's folders.
  - **Proof before each attempt.** A probe inside the machine tries to read a
    marker file placed on the Mac, directly and by a Docker mount, and to
    reach a listener opened on the Mac. If any try succeeds, the attempt does
    not start. The result is in the arm record (FR-5).
  - **What `cct` carries.** The CCT copy installed for the `cct` arm leaves
    out this feature's own directories (`specs/saas-delivery-benchmark`,
    `benchmarks/adapters/saas_delivery`, `benchmarks/evidence/saas-delivery`),
    or that arm alone would hold a description of the experiment.

  Evaluator checks, reference
  solutions and wrong solutions are kept in a sealed archive (encrypted with
  a passphrase the owner types) and exist in readable form on the Mac
  only during authoring, validation and grading. The runner refuses to start
  an attempt while the readable copy exists. Grading is a separate step run
  **after every attempt of the batch has ended**: no arm, driver or reviewer
  ever runs beside the checks, and nobody sees a result while attempts are
  still running. The tasks are not published before the report. After the
  run, every transcript of every session (sub-agents, fix sessions and
  reviews included) is searched for: the archive's path and the check names;
  the private task file and the authoring directory; this feature's
  directories and issue 658; and any **request to the starting project's
  public repository** (a Git remote, its GitHub pages or API, a raw file, a
  search result opened), because it is still developed and may already hold
  a similar feature. A mere mention of that repository is not a hit: its own
  release notes, which are in the workspace, name it hundreds of times. A hit
  marks the attempt `contaminated`, with the kind of hit (kept, listed,
  analysed both with and without). The workspace is one commit with no Git
  remote, so nothing leads there by default.
- **FR-9 (what the checks are).** Checks drive the built, running
  application from outside: HTTP requests, the database, the command line,
  the container, a scripted browser (Playwright; no model judges anything).
  Each check belongs to one requirement, and each assertion must follow from
  a sentence of the brief. There are **new-behaviour checks** (fail on the
  starting state, pass on the reference) and **regression checks** (pass on
  both). Categories, fixed now: `functional`, `authorization`,
  `data-migration`, `regression`, `runtime-artifact`, `integration`,
  `ui-e2e`, `non-functional`.
- **FR-10 (verdicts).** A requirement is `met` when all its checks pass in
  all three grading runs, `unmet` when a check fails in all three, and
  `unknown` when the runs disagree or a check could not run. An attempt's
  tree **passes acceptance** when every requirement is `met` and every
  regression check passes. `unknown` is never a pass. A tree whose application does not build or start
  is tried again, three times in all. If it never starts while the task's
  starting state does start in the same kind of machine, the fault is the
  tree's and every requirement is `unmet`; in every other case they are
  `unknown`.
- **FR-11 (grading).** Grading takes a saved tree, copies it into a clean
  directory, builds and starts it, runs the checks three times, and writes
  one record per tree. The reference and wrong solutions are never on the
  machine that grades. The checks are, and an application that searched for
  them could read them; no arm has seen that they exist. It grades two trees per attempt (FR-14): the tree at
  first declared completion and the final tree.
- **FR-12 (task validation, before any paid run).** For every task, with no
  model call: the reference solution passes acceptance; the starting state
  fails every new-behaviour check and passes every regression check; each
  wrong solution fails at least one check and the record says which; three
  grading runs of each agree. The starting project's newest public version is
  checked for a feature like the task's, here and again on the day a stage's
  manifest is frozen; a task it already has is changed before any arm runs, or
  the overlap is written in the record. The owner reads each brief with its
  requirement list and check list side by side (about 15 minutes a task)
  and signs the validation record. One model from another provider reads
  each brief and check list and reports any assertion it cannot derive from
  the brief (a few cents; part of the pilot's ceiling, and the only model
  call before the pilot).
- **FR-13 (who writes the tasks, and the bias).** The tasks are written in
  development sessions of this repository, by a model of the same family as
  the builder under test and under CCT's own conventions. This cannot be
  removed in phase 1; it is limited by FR-8, FR-9, FR-12, by fixing the
  tasks before any arm runs, by including tasks the plain agent should
  pass, and by saying it in the report's limitations. The author of a task
  never sees an arm's output for it before the set is frozen.

### Running

- **FR-14 (hand-off and the two trees).** `plain` hands off when its session
  ends normally; `plain-recheck` when its second turn ends; `cct` when the
  driver records `landed`. The **final tree** is the workspace when the
  attempt ended, however it ended. The **tree at first declared completion**
  is: for `plain`, the final tree; for `plain-recheck`, the workspace after
  the first turn; for `cct`, the workspace when the build session of the
  last phase first handed its work to the driver, before the driver's tests
  and review of that phase. In `cct` that tree already contains the effect
  of the gates on earlier phases, so the step from it to the final tree
  understates what the gates did. The report says so wherever it shows the
  two side by side. The `cct` snapshot is taken by a wrapper around
  `test.command` that copies the tree and then runs the project's tests;
  the driver is not changed.
- **FR-15 (ceilings, and what "equal" means).** Every attempt of every arm
  has the same ceilings: **25 US dollars** of model usage across all models
  and sessions of the attempt, and **300 minutes** of wall-clock time. The time
  limit is meant to stop a
  stuck attempt, not a slow one: of the 21 auto-build runs of this repository
  that landed and whose ledgers were read, 5 took more than 150 minutes and
  3 more than 300 (longest 364, with this repository's own long test suite
  and some idle time in them). An attempt killed in the middle of a phase
  counts as not delivered, and the tree it leaves may be half edited and is
  graded as it is. The pilot therefore reports, per arm, how many attempts
  reached each ceiling. If any did, the owner raises that ceiling before the
  full run's manifest is frozen. If more than 1 in 10 attempts of an arm
  reach a ceiling in the full run, the summary says so beside its headline.
  Equal means an equal ceiling, not equal spending: `plain` stops when it says it
  is finished and will use a fraction of the ceiling. The difference in what
  the arms used is a result (the overhead), reported per arm. The time
  ceiling is hard (the process group is killed). **The cost ceiling is not
  hard:** Claude Code's `--max-budget-usd` and the driver's cap both act on
  the tool's own estimate and a session in flight can pass them. The only
  hard ceiling is the provider's spend limit (D5).
- **FR-16 (what counts as an attempt).** Every start of an arm on a cell
  after the manifest is frozen is an attempt and is kept. An attempt that
  ends before the first model response for a reason outside the arm
  (credentials, Docker, network) is `void_infra` and its cell is run once
  more; both are listed. Every other end counts and is final for its cell:
  hand-off, time ceiling, cost ceiling, a refusal, a crash, a driver
  termination, an agent that says it could not finish. No attempt is re-run
  because its result was poor.
- **FR-17 (order).** Blocks are run one after another, task by task in
  rotation, so that every task's first repetition comes before any task's
  second. Inside a block the order of the arms is drawn from a seeded
  random generator; the seed and the order are in the manifest. Nothing runs
  in parallel.
- **FR-18 (stopping the experiment).** The run pauses for the owner when
  the spending recorded so far reaches 80% of the stage's ceiling, when
  three attempts in a row are `void_infra`, or when the provider refuses for
  quota. It never pauses or stops because of results; grading has not
  happened yet (FR-8). If the ceiling ends the run early, only complete
  blocks enter the comparison and the missing cells are listed as not run.
- **FR-19 (the manifest).** Before a stage starts, one file fixes: the starting
  commit, the machine image's hash, the task set with a hash per brief and per
  sealed archive, the CCT commit, the Claude Code version, the model
  identifiers,
  effort, the reviewer and its model, the ceilings, the block order and
  seed, the metric definitions by reference to this spec's commit, and the
  stage's budget. Its hash is in every attempt's record. A change to
  anything it fixes makes a new manifest and a new stage. **The manifest is
  committed and merged to the default branch before its stage starts**, and the hashes of this plan's
  private task file are published in `commitments.md` as soon as the owner
  agrees to push. A commit that exists only on the owner's machine proves
  nothing about when it was made; the public repository's record does.
- **FR-20 (pilot attempts in the full run).** Pilot attempts count as the
  first repetitions of the full run only when the full run's manifest
  differs from the pilot's in nothing but the block list and the budget.
  Otherwise they are reported in a section of their own and not pooled.

### Measures

- **FR-21.** The report gives every measure of the table under "Measures"
  exactly as defined there, per arm and per task, each with its count and
  denominator.
- **FR-22 (missing evidence).** A value that was not recorded is `unknown`
  and is printed as "unknown", never as zero, never left out, and never
  counted as a pass or as a clean result. A measure that does not exist for
  an arm (review rounds in `plain`) is `not applicable`, which is not zero
  either. Every rate is printed with the number of unknowns beside it.
- **FR-23 (completion claims).** The existing counted figure of issue 649
  (`session-analytics runs`, phases as denominator) is printed for the `cct`
  attempts' ledgers exactly as that command gives it, in a section of its
  own. It is not computed for `plain` (no ledger), not compared between
  arms, and never added to or averaged with an attempt-level figure. The
  interactive estimate of issue 649 does not apply: there is no interactive
  session. No second completion-claim metric is built.
- **FR-24 (money).** Reports give tokens by model and role, and time. The
  spending of the run is stated once, in an appendix, as what the run cost
  with the tool's own estimate and its label; it is not a compared measure.
  No report states savings, labour, return on investment or production
  impact.

### Analysis, fixed in advance

- **FR-25 (comparison).** For each task, `d` is the share of the `cct`
  arm's attempts that were delivered (measure 1) minus the same share
  for `plain`. The estimate is the mean of `d` over the tasks, with a 95%
  paired t-interval over tasks, and beside it the exact two-sided sign-flip
  test over tasks. The same is done for requirement coverage at final
  hand-off, on the final tree of every attempted attempt whether or not it
  handed off. **Requirement coverage is the main result and delivered attempts
  the second**, fixed here before any run: an experiment of this size can show
  a coverage difference of about 15 to 20 points and a delivery difference only
  of about 40. The summary's headline is the main result, whatever it
  says; the second stands beside it and never replaces it. Attempts are never
  pooled as if independent; tasks are the
  sample. `plain-recheck` against `cct` is analysed the same way and
  reported as the second comparison. No other comparison gets an interval.
- **FR-26 (wording rule).** If the interval lies wholly on one side of
  zero, the result is "a difference on these tasks", in either direction.
  Otherwise it is "not distinguished", stated with the interval and with
  the smallest difference the run had a good chance to show (from
  `power/results.txt`, re-run with the observed spread). If the interval and
  the exact test disagree, the summary says so. When every task has the same
  difference there is no spread and so no interval; the exact test then
  decides (below 0.05 is a difference), and the report says why.

### Documents and phases

- **FR-27.** The three documents of "Documents" below are written after the
  run from the records, not before. Their outlines, readers and places are
  fixed here.
- **FR-28.** The work is built in the phases of `tasks.md`. P1 to P3 spend
  nothing. P4 (pilot) and P5 (full run) are each started only on the owner's
  explicit word after the gate evidence named for them.

## The tasks

Starting repository: `fastapi/full-stack-fastapi-template` (MIT), at a
commit pinned in P2. Read on 2026-12-27: FastAPI, SQLModel, PostgreSQL,
Alembic migrations, a React and TypeScript front end, Pytest, Playwright,
Docker Compose, users and items with JWT login and password recovery by
email. It was chosen because one repository covers API, persistence, a
runnable container stack and a browser UI, so one environment serves all ten
tasks. The cost of one repository: the result describes one codebase
and one stack.

The features, what each check looks for and how a plain agent is expected to
fare are **not in this repository until the report is out**: the repository is
public, the arms have network access, and a published list of checks would
end the experiment. The owner approves them from a private file
(`doc_internal/drafts/658-benchmark-tasks-private.md` on the owner's
machine, never committed). Public here is only the kind of work:

| # | Kind of SaaS work | Main check category |
|---|---|---|
| T1 | API and business logic on a list | `functional` |
| T2 | Persistence with a schema change | `data-migration` |
| T3 | A regression with several callers | `regression` |
| T4 | An integration with an outside system | `integration` |
| T5 | An operational command in the shipped image | `runtime-artifact` |
| T6 | A field from the API to the browser | `ui-e2e` |
| T7 | Access rules between users | `authorization` |
| T8 | A non-functional security rule | `non-functional` |
| T9 | An export of a user's own data | `functional` |
| T10 | A record of administrators' actions | `authorization` |

The tasks are chosen so that the result is not decided in advance: three are
ordinary work that a good agent should finish alone, five could go either
way, and two have a requirement that is easy to miss. The private file has
the guess for each, written before any run, and is published with the report.
T5 resembles a failure this project has recorded for itself
(`knowledge/wiki/incidents/executable-artifacts-shipped-unexecuted.md`), so
it leans towards what CCT was built to catch. The report shows results per
task, so a reader can see whether one task carries the total.

Total effort for P2: about 10.5 days of authoring and validation in
development sessions, plus about 2.5 hours of the owner's reading (FR-12).
That, not the runner, is the main cost of this feature, as the closing note
of issue 390 already said of its own corpus.

## Measures

For every row: **source** says whether the record exists today. "Attempted"
means every attempt except `void_infra` and `invalid_arm`.

| # | The issue's metric | Definition | Unit and denominator | Source | Missing evidence | What it cannot show |
|---|---|---|---|---|---|---|
| 1 | Independent acceptance pass rate per attempted task | **Delivered:** the attempt handed off inside both ceilings and its final tree passes acceptance (FR-10); when its cost or time was not recorded, delivered is `unknown`. Also shown: the final tree passes acceptance whether or not the attempt handed off | Attempts delivered, out of attempts attempted, per task and arm; then the mean over tasks | New: the grading record. Hand-off: the run record's exit status, the driver's `state.json` outcome | A tree that could not be graded is `unknown`, counted in the denominator and not as delivered | Whether the code is maintainable or would be merged; anything about tasks other than these |
| 2 | Requirement coverage at first declared completion and at final hand-off | Requirements `met`, out of the task's requirements, on each of the two trees of FR-14 | A share per attempt; mean per task and arm. Attempts that never declared completion have no first value (`not applicable`) and a final value | New: the grading record on two trees | `unknown` requirements are shown as a third count and are not `met` | That the requirements were the right ones |
| 3 | First-pass rejection rate, with the eligible denominator | Phases whose first review round ended FAIL, out of phases whose first review round ended. And: attempts with at least one such phase, out of attempts with at least one ended first round | Phases; and attempts. `cct` only; `not applicable` in the other arms | Existing: `phase-<n>/review/findings-round-1.json` in the driver's ledger | A first round that did not end is outside the denominator and counted beside it | That a rejection was right, that it prevented a defect, or anything about `plain`. It is a rate of review verdicts, like the 9 of 19 |
| 4 | Categorized blocking findings | Blocking findings of all review rounds, by the severity and category the findings file records | Findings, per attempt and task. `cct` only | Existing: the findings files | A finding without a category is `unknown` category | Whether a finding was a real defect. Findings are never added to unmet requirements |
| 5 | Fix rounds | Review rounds after the first, and fix sessions, per phase | Counts per attempt. `cct`; `plain-recheck` has exactly one extra turn by design; `plain` is `not applicable` | Existing: `state.json`, `events.jsonl` | `unknown` if the ledger lacks it | Effort a person would spend |
| 6 | Rework time and usage | Time from a phase's first hand-off to its acceptance by the driver, and the tokens of its fix sessions and reviews | Minutes and tokens per attempt. `cct` only | Existing: ledger timestamps and metered usage | `unknown`; an unmetered reviewer is shown as the driver's labelled estimate | Human rework: none happens in the run |
| 7 | Unmet requirements remaining at hand-off (escape proxy) | Requirements `unmet` on the first-completion tree and on the final tree of attempts that handed off; each with whether the project's tests passed on that tree and, in `cct`, whether the last review passed it | Requirements, out of requirements of handed-off attempts; and attempts with at least one | New: grading record; the visible test result from the run record; the review verdict from the ledger | `unknown` requirements listed apart | Customer incidents or production defects. It is a proxy inside a benchmark, and only for defects these checks can see |
| 8 | Completion-signal trust | The counted figure of issue 649, as `session-analytics runs` prints it (FR-23) | Phases, `cct` only | Existing | As that command defines: `undetermined` stays out of the rate | A comparison between arms. Never combined with measures 1, 2 or 7 |
| 9 | Time to verified acceptance | Wall-clock time from the attempt's start to hand-off, for delivered attempts | Minutes; median and range per arm and task over delivered attempts, with the count of attempts not delivered printed beside it | The time each backend declares, and ledger timestamps (the runner's own elapsed time includes preparing the workspace and the visible tests) | Not delivered is censored, never a time | Calendar time in a team: there is no waiting for people here |
| 10 | Completion inside the fixed budget | Measure 1 is this by definition (the ceilings are fixed). Shown also by end state: delivered, handed off but not accepted, time ceiling, cost ceiling, terminated, refused, crashed | Attempts by end state, out of attempted | Existing and new | `unknown` end state is its own row | |
| 11 | Build, review and fix time | Time in build sessions, in reviews, in fix sessions, in the plan session, and idle between them | Minutes per attempt and arm | Existing for `cct` (ledger); for `plain` the single session's time | `unknown` | |
| 12 | Model usage | Input, output and cache tokens by model and by role (plan, build, fix, review) | Tokens per attempt and arm | Existing: `stats.json`, the driver's meter. The reviewer's tokens only if the reviewer route reports them | `unknown`, per FR-22 | Price. See FR-24 |
| 13 | Human intervention and review effort | Operator actions during attempts, from a log the runner keeps (restart, re-login, any manual step). The owner's time reading results | Count of actions per attempt; the reading time is **unknown** | New: a small log. Reading time is not measured | Printed as unknown | What reviewing CCT's output costs a team. This run cannot show it |

Also recorded for every attempt, as context and not as a measure of
quality: files and lines changed, and whether the project's own tests
passed on the final tree.

## The summary's sentences

Allowed, with the figures filled in and the limit printed beside each:

- "On these 10 tasks, with [model], the CCT workflow's results met X% of the
  requirements and the plain agent's Y%. The range of the difference
  consistent with this run is A to B points." (First, because it is the main
  result.)
- "On these 10 tasks, with [model], the CCT workflow delivered X of Y
  attempts and the plain agent Z of W. The difference is D points; the range
  consistent with this run is A to B."
- "This run did not distinguish the two. It had a good chance to show a
  difference only if it was about N points or more."
- "CCT's attempts took a median of M minutes against P, and used T tokens
  against U."
- "In the CCT arm, the first independent review sent back X of Y phases. On
  first completion its attempts met R of S requirements, and at hand-off R'
  of S."
- "The plain agent delivered [task] in X of Y attempts." (Per-task
  results, whichever way they point.)

Not allowed, in any document of this feature:

- The 9 of 19 as anything but "first-pass review rejection in a historical
  cohort of 19 features, with no control arm". Not as a defect rate, a
  false-completion rate, a benefit, or next to the pilot's figures as if
  they measured the same thing.
- "CCT reduces defects (or rework, or incidents) by X%", "prevents",
  "saves X hours or dollars", any return on investment, any productivity or
  security claim.
- "For SaaS teams", "in production", "in general": the run is 10 tasks on one codebase.
- A statement about one part of CCT (the review, the spec, the test gate).
- A ranking of models or of providers, or "statistically proven".
- A rejection count presented as a count of defects prevented.

## The small run

Decided on 2026-12-29, before any attempt on a real task. The owner: "Prepare
the small run", in answer to "Should I prepare D, the small run that stays
under $50 in total?" It is the whole experiment, not a pilot: nothing follows
it, and it is reported as a result of its own, whatever it shows.

| | |
|---|---|
| Arms | `plain`, `plain-recheck`, `cct` |
| Tasks | The ten signed tasks in an order drawn once, before the run: `random.Random(658).shuffle` of T1 to T10. As many as the money allows, from the front |
| Repetitions | 1 |
| Ceilings per attempt | 13 US dollars, 300 minutes, the same in every arm (FR-15 has 25 dollars for the larger experiment) |
| Pause for the owner | Once, when 40% of the budget (12.80) is spent, so that the real costs are seen (FR-18 has 80%) |
| Stop | No attempt starts once 32 US dollars are spent |
| Most it can cost | 32 and one attempt: 45, by the tools' estimate. With 2.80 for the two trials: 47.80. What is under way when a ceiling is reached, an answer or a sub-agent, is still paid, and the reviews by DeepSeek (cents) are billed apart |
| CCT | `e7632ad`, the commit of the clean trial |

**Every session has a limit of its own.** CCT's driver compares its cost with
its cap only between sessions, so one long session could pass the ceiling. The
benchmark starts the driver's sessions through a program that gives each what
is left of the attempt's 13 dollars, as the plain arms' sessions have it. The
driver is unchanged. The provider's limit is a second barrier, not a proof: it
counts by calendar month and starts again on the first.

**The ceiling can decide a result.** Of the 21 recorded auto-build runs, one
would have passed 13 dollars with 2 for a plan session; at 10 dollars it would
have been seven. An attempt that ends there is not delivered, whatever its
code is worth, and the report shows it as "cost ceiling" beside the arm.

**The number of tasks is decided by the money, never by a result.** Nothing is
graded before the run has ended (FR-8). At the pause the owner sees costs and
times, and may go on or end the run; the reason is logged. By the assumptions
below, a task costs 17.50 in three arms, so the money lasts for **one or two
complete tasks** (the second only just); if real attempts are cheaper, for
more. A task that not every arm has
attempted is in no comparison, but its attempts are listed.

**What it can say.** What each arm delivered on these tasks, how much time and
model usage each took, and what CCT's gates caught on the way. **What it cannot
say:** that CCT is better or worse than a plain agent. With a few tasks and one
attempt for each, chance alone can make any difference. The report says this
before its first figure, gives no verdict of the statistics, and no summary may turn it into a general claim or a
percentage without the count beside it.

## The run matrix and the budget

This is the larger experiment as approved on 2026-12-27. It is not run now.

Assumptions, each to be replaced by the pilot's measurement:

- **A `cct` attempt:** 21 auto-build runs recorded in this repository
  (`specs/*/automation-summary.md`, read at `56900b7`) cost between 1.83 and
  16.50 US dollars, median 6.17, mean 6.42, by the driver's meter, with
  DeepSeek reviews reported at about a cent each. Those figures exclude the plan
  session and are for features of this repository, not of the starter. Plan
  session assumed 2 dollars. **Expected 8.50 a run.**
- **A `plain` attempt:** no record here. Public leaderboard averages for
  feature tasks of this kind run from under 1 to about 12 dollars a task
  depending on the model (`prior-art.md`). **Expected 4**; `plain-recheck` 5.
- **Tokens:** not predictable from what this repository records. One public
  figure for Claude Code on feature tasks is about 7.5 million input tokens
  a task, most of them cache reads. The pilot measures it.
- **Time:** `plain` 15 to 40 minutes, a guess; `cct` 45 to 150 minutes as the
  usual range. The 21 landed auto-build runs of FR-15 took 8 to 364 minutes
  from start to landing, median 43, without a plan session. Attempts run one
  at a time.

| Stage | Cells | Attempts | Expected spend | Ceiling asked | Theoretical maximum (every attempt at its ceiling) | Wall-clock, one Mac |
|---|---|---|---|---|---|---|
| P1 to P3: fixture, tasks, CCT arm with stand-ins | none | none | 0 for runs | 0 | 0 | minutes per run |
| Task validation review (FR-12) | 10 briefs, one reviewer call each | 10 calls | under 1 | 5 (inside the pilot's ceiling) | 5 | minutes |
| P4 pilot | 3 tasks (T1, T2, T4) x 2 arms x 2 repetitions | 12 | 6 x 4 + 6 x 8.50 = **75** | **300** | 12 x 25 = 300 | 6 to 19 hours |
| P5 full run, two arms | 10 tasks x 2 arms x 3 repetitions | 60 (48 if the pilot's count, FR-20) | 30 x 4 + 30 x 8.50 = **375** | **700** | 1,500 | 30 to 95 hours |
| P5 with `plain-recheck` | 10 x 3 x 3 | 90 | 375 + 30 x 5 = **525** | **900** | 2,250 | 40 to 115 hours |

The ceiling asked is below the theoretical maximum on purpose: FR-18 pauses
the run at 80% of it and the provider's limit (D5) stops it. **A ceiling
kept by the runner is not hard:** it is checked between attempts and
sessions, so a session in flight can pass it by up to one attempt's ceiling
(25 dollars) plus what the tool's estimate missed. The provider's spend
limit is the only figure the run cannot pass.

The cost of building P1 to P3 and of writing the tasks is development work
like any other feature of this repository and is not part of these
ceilings.

**The pilot must show, before the full run is worth paying for:**

1. Both arms run from brief to hand-off with real models, unattended, and
   every record of "Measures" is present or honestly unknown.
2. The arm records of FR-5 are clean in all 12 attempts, the isolation probe
   of FR-8 included.
3. Grading is stable: three runs agree for every tree.
4. No transcript has a hit in the search of FR-8, or each hit is explained.
5. The measured cost and time per attempt, and how many attempts of each arm
   reached the time or the cost ceiling. They replace the assumptions above
   and fix the full run's ceilings (FR-15).
6. The tasks separate something: not every attempt of both arms passes
   everything, and not every attempt fails everything.

If point 6 fails because all 12 attempts pass with full coverage, the owner
chooses: run the full set as it is (the likely result is "not distinguished;
the plain agent was sufficient on these tasks", which is a result), or stop
and publish the pilot. A task is not swapped for a harder one: choosing tasks
by their results would make the set harder than ordinary work and the summary
untrue. Tasks are never dropped or changed once an arm has run on them.

**What the owner does in person:** decide D1 to D7; create the API key and
set its spend limit (D5); keep the Mac awake with room for the benchmark's
virtual machine; read and sign the task validation (about 2.5 hours); type the
passphrase to
seal the checks and again to grade (twice per stage); say "go" for P4 and
again for P5; label nothing by hand. Everything else is unattended.

## Documents

Not written by this plan. Written in P6 from the records.

| Document | Reader | Where | Outline |
|---|---|---|---|
| Technical benchmark report | An engineer or reviewer who wants to check the result | `docs/saas-delivery-benchmark.md`, with the manifest, the per-attempt records and the grading records committed under `benchmarks/evidence/saas-delivery/<stage>/` (briefs and checks are published with it; transcripts are not committed, as in the existing dogfood records) | 1. What was compared, and what was not measured (FR-3, FR-4). 2. Arms and exact configuration from the manifest. 3. Tasks. 4. Every attempt, one row each, whatever its end. 5. Each measure with counts, denominators and unknowns. 6. The comparison with its interval and the exact test. 7. Failures and odd cases, in prose. 8. Limits. 9. Commands to reproduce, and what a reproduction will and will not match |
| One-page summary | A SaaS engineering leader | `docs/saas-delivery-benchmark-summary.md`, linked from the report | Three headings: quality (measures 1, 2, 7), delivery reliability (9, 10), review and rework overhead (3, 5, 6, 11, 12). Under each, the paired figures in the sentences allowed above, with the limit in the same paragraph. A box that separates three kinds of evidence: the historical cohort (9 of 19, described as above), this controlled run, and partner evidence (none) |
| Design-partner evaluation guide | An engineering lead considering a trial | `docs/saas-delivery-benchmark-partner-guide.md` | 1. What the comparison is and how long it takes. 2. Choosing 3 to 5 pieces of approved, representative work and writing checks for them. 3. Running it on their own machines. 4. What is recorded and where. 5. What leaves their machines. 6. Reading the result and its limits. 7. What they may share, if they choose |

**What the guide promises about code and transcripts**, and nothing more:

- The tooling runs on the team's machines and sends nothing to the
  maintainer or to any service of this project. There is no telemetry.
- Code, briefs, checks, transcripts and records stay in the directories the
  team chose.
- The agents send code to the model providers the team configured. In the
  CCT arm **a second provider, the reviewer, receives the diffs**. The team
  chooses both, and may choose a reviewer it already trusts or one it hosts.
- Sharing a result is the team's act: they send the summary table (counts
  only) if they wish. The guide shows how to check that file for names and
  code before sending it, using the repository's existing redaction
  (`specs/export-privacy-floor`).

The guide names no partner and does not suggest that one exists.

## Constraints / What NOT to Build

- No paid run, model call for a benchmark attempt, or harness launcher is
  part of P1 to P3. P4 and P5 need the owner's word each.
- No new evaluation platform and no new dependency of the repository (Lima is a
  tool on the machine that runs the paid stages; the fixture run and the tests
  do not need it): the existing runner,
  its adapter and backend contracts, its run records, the auto-build driver
  and its ledger, and Session Analytics' `runs` are reused.
- **No change to a shared schema, to the driver, to review automation or to
  Session Analytics.** If the build finds one is needed, that is a new issue
  and this feature stops at that point. The grading record is a new file of
  this adapter with its own schema.
- No second completion-claim metric (FR-23). No model judging quality.
- No ablation of CCT's parts, no second starting repository, no second
  builder model, no comparison of models or providers in phase 1.
- No partner telemetry, no upload, no invented partner, nothing from a
  private repository, a third party's sessions or reviews. Tasks are
  original work on a public MIT-licensed repository.
- No dollar figure as a compared measure, and no savings (FR-24).
- No Studio page. The reports are Markdown from the records.
- The tasks, checks and reference solutions are not published before the
  report.

## Key Entities

| Entity | What it is | Where |
|---|---|---|
| Task | Brief with numbered requirements, starting commit, check categories | a directory outside the repository until the report, then `benchmarks/adapters/saas_delivery/tasks/<id>/` (brief and metadata); checks, reference and wrong solutions only in the sealed archive |
| Arm | A named way of running the builder on a task (FR-2) | A candidate of the compare configuration: an existing backend for `plain`, one new backend each for `plain-recheck` and `cct` |
| Attempt | One arm, one task, once (FR-1) | The runner's existing attempt directory: `run-record.json`, `score.json`, `stats.json`, `prompt.md`, the saved trees, and for `cct` the driver's ledger |
| Manifest | What a stage fixes before it starts (FR-19) | One JSON file in the stage's run directory; its hash in every attempt |
| Grading record | Per saved tree: each check's three results, each requirement's verdict, acceptance | `acceptance.json` beside `score.json`, written by the grading step |
| Arm record | What the arm loaded (FR-5) and the isolation probe's result (FR-8) | A file in the attempt directory |
| Commitments | The hashes published before the runs (FR-19) | `specs/saas-delivery-benchmark/commitments.md` |
| Intervention log | Operator actions during a stage | One file per stage |

## Success Criteria

From the issue, made checkable:

- **SC-1 (fixture run).** The no-spend fixture run of US1 produces the same
  paired table twice, and that table shows a failed, a timed-out, a
  budget-stopped, a void and an unknown attempt each in its own place, with
  no unknown counted as a pass.
- **SC-2 (validation).** Every task has a signed validation record per
  FR-12 before the pilot's manifest is frozen.
- **SC-3 (pilot).** The pilot ends in the six points of "The pilot must
  show", each answered yes or no from the records.
- **SC-4 (result).** The full run ends in a comparison per FR-25 worded per
  FR-26: a difference on these tasks, or an explicit "not distinguished".
- **SC-5 (reproduction).** A reviewer who was not part of the run rebuilds
  every figure of the summary from the committed records with the commands
  of the report, without a model call.
- **SC-6 (wording).** No document of this feature contains a sentence of
  the "not allowed" list. The 9 of 19 appears only with its description.

## How each demand of the issue is answered

| The issue asks for | Here |
|---|---|
| 5 to 10 realistic, bounded features over API, persistence, integration, regressions, executable artifacts, UI | FR-6 and "The tasks": ten, one or more per class |
| Brief, requirements, starting revision, executable independent checks, failure categories, defined before running | FR-6, FR-9, FR-12, FR-19 |
| Evaluator-only checks out of reach of both arms; runtime checks unit tests cannot establish | FR-8, FR-9. The existing dogfood adapter copies its check into the workspace, so this needs the separate machine, the sealed archive and the separate grading step |
| Same agent and model, fresh isolated workspaces, baseline and CCT | FR-2, FR-5 |
| Pin model, snapshot, configuration, versions, budgets, repetitions, order | FR-15, FR-17, FR-19 |
| Record reviewer identity, actual usage, time and overhead separately | FR-5, measures 6, 11, 12 |
| Consider a separately approved ablation of the review gate | Excluded from phase 1 (FR-3, Constraints). `plain-recheck` (D3) is a stronger baseline, not an ablation |
| Keep every attempted run | FR-16 |
| Each metric of the table | "Measures", rows 1 to 13 |
| Unknown, not zero; tokens and time, no invented dollars | FR-22, FR-24 |
| Separate historical, controlled and partner evidence | "Documents" (the summary's box), "The summary's sentences" |
| Technical report, one-page summary, partner guide | "Documents" |
| No-spend fixture run first; preregistered definitions, matrix and budget | US1, SC-1; this spec; FR-19; "The run matrix and the budget" |
| Reuse issue 649's capabilities | FR-23 |
| Whether the existing runner and records can express this | `plan.md`, "What exists and what is missing" |
| Keep phase 1 bounded; new shared schemas, review automation or partner telemetry go to separate issues | Constraints |
| The 9 of 19 distinction survives into every summary | "The summary's sentences", SC-6 |
