---
feature_id: saas-delivery-benchmark
spec_mode: full
risk_category: evaluation
justification: |
  The issue suggests full: an evaluation design, benchmark fixtures and
  configuration, reuse of analytics records and three documents. The risk is
  in the design and in what gets claimed from it, not in the code, which is
  small. A wrong definition or an unfair baseline would produce a published
  figure that cannot be defended.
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
  origin_claim: |
    "Design a reproducible, SaaS-oriented benchmark and a concise evidence
    report suitable for prospective design partners. Use the existing
    benchmark harness (benchmarks/README.md) and Session Analytics / Harness
    Studio (docs/session-analytics-cookbook.md) rather than creating a
    separate evaluation platform." Compare "the same coding agent/model in
    fresh, isolated workspaces": a baseline with "no CCT-specific policy or
    verification/review enforcement" against "the documented CCT SDD,
    verification, and independent cross-model review workflow", on "5-10
    realistic, bounded features", with "evaluator-only checks inaccessible to
    both arms", and "retain every attempted run". "9/19 (47.4%) measures
    first-pass review rejection in that cohort, not the false-completion
    rate, defect escape rate, customer incidents prevented, or the causal
    benefit of CCT." "Plan a no-spend fixture/smoke run first; preregister
    the measurement definitions, run matrix, and explicit paid-run budget for
    maintainer approval before executing a live-model pilot." "The issue
    authorizes planning only; no implementation or paid run is authorized by
    filing it." The owner, 2026-12-27: "Plan #658".
---

# Plan: a controlled comparison of CCT with a plain coding agent (issue 658)

Approved under the owner's answer of 2026-12-27, verbatim: "Approve the plan"; it covers P1
to P3 only. `spec.md` holds the design and the seven decisions, all taken as
recommended. This file says how it would be built once approved, what
already exists, what is missing, and what could go wrong. `prior-art.md`
holds the survey of public benchmarks; `power/` holds the calculation of
what the run can detect.

## What exists and what is missing

Read at master `56900b7`.

| Need | Exists | Missing |
|---|---|---|
| Run an agent on a task in a workspace of its own, keep the tree and the records | Yes. `scripts/benchmark_runner/run.py` provisions a workspace per attempt, keeps `worktree/` and `prepared/`, and writes `run-record.json`, `score.json`, `stats.json`, `prompt.md`, `diff.patch`. Checked with a free stub run on 2026-12-27 | Nothing |
| A task = prepare, prompt, verify | Yes: the adapter contract. `cct_dogfood_memkernel` already runs an agent on a real repository | An adapter for these tasks |
| The `plain` arm | Mostly. The `claude-code` backend runs `claude -p` with `acceptEdits`, records tokens, kills the process group on a timeout | **In its default mode the operator's own hooks, skills and `CLAUDE.md` take part** (`claude_code.py`, header; confirmed by `specs/plugin-eval-one-skill/findings.md`). On the owner's machine that means CCT itself is loaded in the "plain" arm. The arm needs an empty configuration directory and an API key, passed through the compare configuration's `env` block, proven per attempt (FR-5). **It also needs a wrapper (found while building P1):** the backend passes no cost ceiling, does not say how the session ended, what it cost or when it handed off, and keeps only the final result, so requests could not be searched for |
| The `cct` arm | The parts: `docs/install.md`, the plan workflow, `scripts/auto-build-loop.sh` with `CCT_PROJECT_DIR` for another project and `CCT_CLAUDE_BIN` for the program to run, cost and time caps, the ledger | A backend that strings them together for one attempt: install into the attempt's configuration directory, run the plan session, mark the plan approved, write `automation.json`, run the driver, map the driver's outcome to a result. **Not yet shown to work on a repository other than this one without a person**; P3 shows it with a stand-in |
| The tree at first declared completion | No | A wrapper around `test.command` that copies the tree before the tests run (FR-14). No driver change |
| Arms as a first-class thing | The compare configuration has candidates with a name, a backend, a model and an `env` block. An arm fits as a candidate | Nothing in the schema. (The `arms` field that exists there belongs to the routing evaluation and means something else; it is not reused) |
| Checks the agent cannot see | **No.** Every adapter verifies inside the attempt, and the dogfood adapter copies its check script into the workspace, where the agent can read it. The agent has a shell and runs as the owner's user, so a file on the machine is within its reach: the sealed archive's readable twin, the private task file, the authoring directory, the first draft of this plan in the Git object store (`df5d803`, never pushed), and this planning session's own transcripts all hold task details | A virtual machine per attempt that shares nothing with the Mac, the sealed archive, and a grading step that runs after all attempts (FR-8, FR-11). This is the main addition |
| Requirement-level verdicts | No. `score.json` has one `tests_passed` | `acceptance.json`, a file of this adapter with its own schema, beside `score.json`. `score.json` is not changed |
| Review rejection, findings, fix rounds, rework time, cost | Yes, in the driver's ledger (`state.json`, `events.jsonl`, `phase-<n>/review/findings-round-<k>.json`) and through `session-analytics runs` | A reader that copies these figures into the report. Whether the findings files carry a category for every finding was not checked; where they do not, the category is unknown |
| The counted completion-claim figure of issue 649 | Yes: `session-analytics runs`, with the ledger root set by `CCT_SA_AUTO_BUILD_ROOT` | Nothing. It is called, not rebuilt |
| Paired comparison with an interval | No. The report's winner rule compares candidates' pass rates and is not paired by task | A small analysis script (mean of per-task differences, t-interval, sign-flip test), standard library only |
| Dollar reporting | Deliberately absent from the benchmark harness; the driver meters cost | Nothing: the report follows FR-24 |
| A check that the verdicts mean something | The harness's Gate 2 showed agreement on three passing outputs only | FR-12: reference passes, start fails, wrong solutions fail. Required before the pilot |

**Answer to the issue's question:** the existing runner and records can
carry the experiment, but not without additions. The additions are one adapter,
two backends, a virtual machine per attempt, a sealed grading step with one new
record, a
snapshot wrapper, a reader for the ledger and an analysis script. No shared
schema, no driver change, no Session Analytics change, no new dependency.

**A smaller phase 1, and what it would lose.** Drop the `cct` backend and
grade only the `plain` arm: that measures how often a plain agent's "done"
fails hidden checks on these tasks. It is cheap (about 100 US dollars) and
honest, but it compares nothing, so it answers none of the issue's three
questions. Not recommended; it is P2 plus half of P4 and falls out of the
plan anyway if the owner stops after the pilot's `plain` attempts.

## Files and interfaces (for the later build)

| Path | What | Requirement |
|---|---|---|
| `benchmarks/adapters/saas_delivery/adapter.py` | Adapter `saas-delivery`: lists tasks from a directory outside the repository that a setting names (from `tasks/` after the report), prepares the workspace from the pinned starting commit, gives the brief as the prompt, runs the project's own tests as `verify` (the visible result only) | FR-6, FR-7 |
| `<task directory>/<id>/brief.md`, `task.json`; under `benchmarks/adapters/saas_delivery/tasks/` only after the report | The brief with numbered requirements; starting commit, test command, check categories. No check, reference or wrong solution here | FR-6, FR-7 |
| `benchmarks/adapters/saas_delivery/fixture/` | A toy application and task whose checks are **not** sealed, for the no-spend run and the tests | US1, SC-1 |
| `benchmarks/adapters/saas_delivery/machine.py`, `machine.yaml` | The attempt's machine: a Lima template with no mounts, its own Docker and no route to the Mac's services; a fresh copy per attempt; workspace and arm files copied in, the run directory copied out; the isolation probe. Behind one small interface, so the fixture run and the tests use a stand-in that needs no virtual machine | FR-8 |
| `benchmarks/adapters/saas_delivery/seal.py` | Seal and unseal the evaluator archive (`openssl enc` with a typed passphrase; a native tool, no dependency); refuse to start a stage while a readable copy exists | FR-8 |
| `benchmarks/adapters/saas_delivery/grade.py` | For each saved tree of a run directory: clean copy, build, start, run the checks three times, write `acceptance.json`, in a fresh machine of the same image; the transcript search of FR-8 | FR-8 to FR-11 |
| `benchmarks/adapters/saas_delivery/validate.py` | The validation of FR-12 and its record | FR-12, SC-2 |
| `benchmarks/adapters/saas_delivery/schema/acceptance.schema.json`, `manifest.schema.json` | The two new records | FR-10, FR-19 |
| `scripts/benchmark_runner/backends/claude_code_recheck.py` | `plain-recheck`: the existing backend, a snapshot, one resumed turn (only if D3 is taken) | FR-2, FR-14 |
| `scripts/benchmark_runner/backends/cct_auto_build.py` | `cct`: install, plan session, automatic approval, driver, outcome; the snapshot wrapper as `test.command` | FR-2, FR-4, FR-14 |
| `benchmarks/adapters/saas_delivery/stage.py` | Run a stage from a manifest: block order, ceilings, pause rules, arm record, intervention log | FR-5, FR-15 to FR-20 |
| `benchmarks/adapters/saas_delivery/report.py` | Read run records, `acceptance.json`, the ledgers and `session-analytics runs`; print every measure with counts and unknowns; the paired comparison | FR-21 to FR-26 |
| `scripts/benchmark_runner/_register.py` | Register the adapter and the backends | |
| `scripts/benchmark_runner/tests/test_saas_delivery_*.py` | Tests, no model, no network | below |
| `benchmarks/README.md` | The new adapter, and the changed statement about authoring tasks (D7) | D7 |
| `docs/saas-delivery-benchmark*.md`, `benchmarks/evidence/saas-delivery/` | The three documents and the committed records, in P6 | FR-27 |
| `docs/repo-structure.md`, `CHANGELOG.md`, `tests/test-counts.env` | As every feature | |

The starting repository is not vendored. A clone at the pinned commit is
fetched once into a cache outside the checkout, as the Polyglot adapter
does with its dataset.

## Test strategy

All without a model, a network or a launcher, in the existing
`scripts/benchmark_runner/tests` suite.

1. **Fixture pipeline (SC-1).** Stand-in backends replay scripted ends on
   the toy task: delivered; handed off and failing a hidden check; time
   ceiling; cost ceiling; `void_infra` followed by a re-run; a tree whose
   grading runs disagree. The test asserts the printed table: each in its
   own row, the unknown not a pass, the denominators as counted by hand in
   the test, and the same output on a second run.
2. **Sealing.** A stage refuses to start while a readable evaluator copy
   exists. A transcript that names the archive, the
   private task file or the authoring directory marks its attempt contaminated;
   so does a clone of the starting project's public repository, and a mere
   mention of it does not. A probe that reaches the marker file or the
   listener stops the attempt from starting.
3. **Arm record.** A `plain` attempt whose configuration directory holds a
   CCT file is `invalid_arm` and leaves every comparison.
4. **Validation.** On the toy task: the reference passes, the start fails
   the new-behaviour checks and passes the regression checks, a wrong
   solution fails, and a check that passes on the start is reported as a
   defect of the task.
5. **The `cct` backend with a stand-in `claude`** (as
   `specs/harness-refinement-pilot` did for its tool): the plan documents
   appear, the plan is marked approved, the driver runs its phases, the
   snapshot wrapper leaves the first-completion tree, a driver termination
   becomes an attempt that did not hand off.
6. **Analysis.** The interval and the sign-flip test against hand-computed
   cases, including all differences zero and one task missing.
7. **Wording.** A grep over the three documents for the phrases SC-6
   forbids, in the style of
   `knowledge/wiki/playbooks/grep-based-acceptance-criteria.md`.

The real tasks' validation (P2) runs on the planning machine with Docker
and is recorded, not put in CI: it builds containers.

## What must come before a paid pilot

In this order, each with its evidence:

1. The fixture run passes twice with the same table, and the isolation probe
   passes on a real machine and fails on one with a folder shared on purpose
   (P1).
2. Every task is validated and signed (P2, FR-12). This is the check the
   harness's Gate 2 never made: that a wrong result is caught.
3. The `cct` backend runs end to end with a stand-in, and both arms' arm
   records are shown clean on the real starting repository with a stand-in
   (P3).
4. The hashes of the private task file, the briefs and the sealed archives,
   and the pilot's manifest, are pushed to the public repository (FR-19).
5. The owner has decided D1 to D7, created the key and its limit, and said
   "go" for the pilot.

`benchmarks/README.md` still lists the harness's own gates as pending,
though they were run on 2026-07-18. Correcting that line belongs to P1,
where the README is edited anyway.

## Risks

| Risk | What is done about it |
|---|---|
| The result is "not distinguished" | Expected and planned for (`spec.md`, "Read this first"). The report is still a result: the overhead, the per-task table and the detectable size |
| The plain arm is unfair, either way | It keeps the agent's ordinary features and tests (not `--bare`); `plain-recheck` (D3) is a stronger baseline; the brief is identical. The other way: an arm record per attempt proves no CCT file was loaded |
| The author's bias in tasks, checks and report | FR-13; tasks fixed before any arm runs; grading only after all attempts; the wording rule fixed now; per-task results shown; the reproduction by an outside reader (SC-5). Not removed: said in the limits |
| A check is wrong or stricter than the brief | FR-9, FR-12, the second reader. A check found wrong after the run is not dropped quietly: the report shows results with and without it and says why |
| The agent reaches the checks | Prevented by the machine of FR-8 and proved by the probe before each attempt; the transcript search is the second line. What remains: the briefs reach the model provider, as any prompt does |
| The separate machine does not work well enough (Docker inside it, memory, speed) | Unknown until tried. It is therefore the first task of P1, before ten tasks are written: if it cannot be made to work, the feature stops there and the owner decides. The Mac has 36 GB; the owner's Docker and another Lima machine already take up to 8 GB each |
| An agent copies a similar feature from the starting project's newer public code | Not prevented (both arms keep network access): the workspace has no remote, the transcript search looks for it, and the newest public version is checked when the tasks are written and when a manifest is frozen (FR-8, FR-12) |
| The time ceiling cuts off `cct` attempts | FR-15: 300 minutes, reported per arm in the pilot, raised if any attempt reached it |
| The reviewer varies or is unavailable | The reviewer and its model are in the manifest and the arm record; a reviewer fallback during a run is recorded by the driver and listed; a `cct` attempt that ended because no reviewer answered counts as not delivered and is listed with its cause, since that is what a team would experience |
| The model changes during the run | The model identifier the sessions report is recorded per attempt; a change makes the affected blocks a separate group in the report |
| Spending passes the ceiling | FR-15, FR-18, D5. The runner's ceiling is soft; the provider's limit is the hard one |
| The `cct` arm cannot run unattended on a foreign repository | Unknown until P3. If it cannot without changing the driver, this feature stops there and the change becomes its own issue (Constraints) |
| Docker, ports and leftovers | One attempt at a time, each in a fresh machine that is deleted after its run directory is copied out; `void_infra` for faults before the first model response |
| Sensitive data | None is used: a public MIT repository, tasks written here, no private session or review. The reviewer provider sees only diffs of that public code |
| Scope growth | The Constraints list. Ablations, a second repository or model, a Studio page and anything for partners beyond the guide are separate issues |

## Decisions taken in this plan without the owner

These are in the design because something had to be written; each is the
owner's to change.

1. Ceilings of 25 US dollars and 300 minutes per attempt, from the recorded
   range of auto-build runs here plus a plan session.
2. A hand-off that fails acceptance, a timeout and a termination all count
   against the arm (intention to treat), and "delivered" needs both the
   hand-off and acceptance.
3. Three grading runs, and a disagreement is `unknown`.
4. No task is dropped, replaced or changed for its results, and there are no
   reserves.
5. The interval decides the wording; the exact test is shown beside it.
6. The spending of the run appears once, in an appendix, and never as a
   compared measure.
7. The reports are Markdown under `docs/`; no Studio page.
8. Requirement coverage is the main result and delivered attempts the
   second (FR-25), because only the first can show a moderate difference.
9. The task details are kept out of this public repository until the report,
   the briefs included.
10. The attempts run in a Lima virtual machine, not in a container or a second
    account that uses the owner's Docker (FR-8).

## Corrections from building P1 (2026-12-27)

- The `plain` arm needs a wrapper of its own (table above); it is in P3.
- FR-10 said nothing about an application that does not start. By its letter
  that was `unknown`, which would hide an agent that breaks the application.
- The time to hand-off comes from the backends, not from the runner.
- The code review of P1 found three gaps in the definitions: a missing cost or
  time must not pass as inside the ceilings; equal differences on every task
  have no interval; the reference solution does not belong on the machine that
  grades (FR-11, FR-26, measure 1).
- The starting project's `scripts/test.sh` runs no tests at the commit tried;
  the briefs name the command of its own CI instead.
- The machine of FR-8 works; the record is in
  `benchmarks/evidence/saas-delivery/isolation/`.

## Changes after the first review of the draft (2026-12-27)

A reviewer read the draft and asked for one change before any paid run and
four before the pilot. Each was checked before it was taken.

| Point | What was found | Change |
|---|---|---|
| The arms can read the answers on the owner's Mac | True, and more copies exist than the two named: an earlier commit object and session transcripts. A container or second account with the owner's Docker would not close it, because the tasks need Docker | FR-8: a machine of its own, proved by a probe before each attempt; P1 starts with it |
| 150 minutes will cut off `cct` | Supported by the ledgers: 5 of 21 landed runs took longer | FR-15: 300 minutes, hits reported per arm, raised if reached |
| Commit hashes now | True, with one addition: only a pushed commit shows a date others can trust | FR-19, `commitments.md`; pushing waits for the owner's word |
| The task-replacement rule selects by result | True | Removed, with the reserves |
| Upstream fetches | True. The project's own release notes name its repository hundreds of times, so searching for the name would mark everything | FR-8: the search looks for requests, not mentions; FR-12: a check for overlap |
| 10 tasks with 3 attempts, or 8 with 5 | Simulated. On the main result: 8 with 5 is better if CCT helps every task equally (0.91 against 0.85 at 15 points), the same if its effect varies by 10 points (0.65 each), slightly worse if by 20 (0.30 against 0.33); 10 with 3 needs 60 attempts instead of 80 | D4: 10 with 3. The earlier effort figure had left out the two reserves: 10.5 days, not 8.5 |
