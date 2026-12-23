---
feature_id: harness-refinement-loop
spec_mode: full
status: draft
date: 2026-12-23
issue: https://github.com/gosha70/code-copilot-team/issues/550
---

# Spec: answer to the RFC on a propose–probe–compose loop for the harness (#550)

**This is a design for the owner to decide on. It plans no build.** Issue
#550 is an RFC under the epic #552. The epic puts a "Phase 0 — Foundations
(before any automated loop)" first, and none of its items is settled: the
patch schema, the trace schema, the first target task, the review gate.
Those choices shape the design and they are the owner's. This document
maps what the repository already has to what the RFC asks, gives three
ways to build it, recommends one, and lists the decisions to take. Once
they are taken, the build is a separate, small plan.

Only this repository is in scope. The epic assigns the editor to
`rlm-studio`, the probe sandbox to `haa`, the experience library to
`memkernel` and guidance pages to `wiki-studio`; nothing here plans or
changes them.

## User Scenarios

- **US1 (the owner, now).** I read one document and can decide whether
  this repository builds the loop, in what first form, and at what cost,
  without reading the code first.
- **US2 (a maintainer, after the decisions).** I notice the harness has a
  weakness (an agent skips a step a skill asks for). I write one candidate
  edit to a skill, run one command, and get a report that says whether the
  behaviour changed for the better and whether anything else got worse,
  with what it cost. I open a pull request with the edit and the report.
- **US3 (a reviewer).** Every harness edit that came from the loop reaches
  me as an ordinary pull request with its evidence attached. Nothing was
  applied before I read it.

## What exists and what is missing

Read on master at 77bbb4c.

| # | Acceptance criterion of #550 | Already here | Missing |
|---|---|---|---|
| 1 | Config flag to enable or disable the loop | Opt-ins here are per run, never ambient: `automation.json` `profile`, `--routing` before `--delegate` in `scripts/cooldown-supervisor.sh` | A flag. A loop that only runs when a person invokes it is off by default without one (D9) |
| 2 | Baseline trace for one spec-driven workflow | The auto-build ledger and `run-report.md` under `.cct/auto-build/<feature-id>/` (git-ignored); Session Analytics sessions with a harness stamp (`harness-stamp.sh`: `instructions_digest`, CCT commit, CLI version); the `agentic-records` contract (records, runs, observations, evaluations) | Nothing names a trace as "the baseline of task T under harness H". An auto-build run is not a repeatable task: it costs up to its cap, takes hours, and two runs of the same spec differ without any edit (D2, D3) |
| 3 | Editor emits structured candidate patches | Nothing in this repository. `wiki-studio propose --harness-edit <record.json>` exists from wiki-studio 0.11.0, built for this epic; master pins 0.9.0 (`scripts/wiki-requirements.txt`), PR #622 moves the pin | A patch schema. The epic says it is shared by three repositories and leaves its home open (D4). An editor (D5) |
| 4 | Candidate runs isolated from the main workspace | Benchmark isolation tiers (`scripts/benchmark_runner/isolation.py`: directory, venv, docker); the supervisor's detached packet worktree (`--delegate`); the admission check's throwaway worktree in `scripts/auto-build-loop.sh`; `claude plugin eval`, which runs against a scratch copy of the plugin | Isolation of the *harness*, not of the code. The harness a session runs under is what is installed in `~/.claude`; the benchmark's Claude Code backend runs in launcher mode with the operator's own hooks, skills and `CLAUDE.md`. A worktree with an edited `shared/skills/` changes nothing a session reads. Only plugin eval loads a candidate copy today |
| 5 | Contrast report with pass/fail and regression signals | Plugin eval's with/without delta per case (`specs/plugin-eval-one-skill/findings.md`); the benchmark's `compare.py` and reports; Session Analytics "Sessions by harness version" (#371 A4b); `agentic-records` evaluators | A report of candidate against baseline on the target behaviour plus a regression set. Known limits: a plugin-eval delta is whole-plugin, not one skill's; three runs per arm is a signal, not a measurement (D7) |
| 6 | Accepted edits applied after validation and optional human review | Pull requests, `scripts/generate.sh` plus the `sync-check` workflow (adapter copies must match `shared/`), branch protection, the commit and push rules | Nothing. "Apply" is a pull request that edits `shared/skills/` and regenerates the adapters. No new apply path is needed, and none should exist (INV-1) |
| 7 | No model-weight changes | True of everything here | Nothing |
| 8 | Documentation and tests | None for a loop | All of it |

The proposal's sixth step, "store lessons in memkernel or a local
experience file", has `./scripts/wiki` (ingest, promote) and the
`memkernel-memory` skill as existing surfaces; which one is D8.

Two findings matter more than the table:

1. **The loop's three hard parts are assigned elsewhere.** The epic gives
   the editor, the probe sandbox and the lesson store to other
   repositories. What it leaves here is the editable files, the trigger
   and the apply gate. The apply gate already exists (row 6). Building a
   local editor and a local sandbox now means building them twice.
2. **Only one existing tool can run a candidate harness against a
   baseline today: `claude plugin eval`.** It was measured once (#363 P3):
   18 runs, $0.91, under two minutes, a clear delta on one behaviour. It
   covers Claude Code and the generated plugin only, and tests a single
   behaviour, not a whole spec-driven workflow.

## Requirements

These bind whatever is built later. FR-1 to FR-4 are the invariants no
version may break.

- **FR-1 A human reads every guardrail diff.** No edit to a safety rule
  (`shared/skills/safety`, `origin-confirmation`, `copilot-conventions`,
  `coding-standards`), a hook, a permission profile, a gate script or a
  CI workflow lands without a person reading the diff in a pull request.
  The loop has no code path that writes to the default branch, to
  `adapters/`, or to an installed harness.
- **FR-2 Candidate runs touch nothing live.** A probe never writes to the
  main workspace, the user's home (`~/.claude`, `~/.cct`, `~/.codex`), a
  live Session Analytics store, a memory store, or a remote. It never
  starts a launcher that drives the desktop.
- **FR-3 The loop never raises its own budget.** The number of
  candidates, runs and the money cap are given by the person who starts
  it. No edit the loop proposes may change them, and a run that reaches
  the cap stops and reports partial results as partial, never as a
  verdict.
- **FR-4 Every edit is recorded with its evidence.** Each proposed,
  accepted and rejected edit is written down with the baseline it was
  compared to, the report, the cost and the decision, including who
  decided.
- **FR-5 Edits are structured.** A candidate is a diff limited to an
  allowlist of paths, with the weakness it targets and the signal that
  would show it worked. A whole-file rewrite is refused.
- **FR-6 Edits go to the sources.** A candidate edits `shared/`; adapter
  copies are regenerated by `scripts/generate.sh`, never edited.
- **FR-7 No model weights.** All change is to files.
- **FR-8 Off unless asked for.** Nothing runs the loop on a schedule, a
  hook or a session event in its first version.

## Design options

| | Option 1: plugin-eval loop | Option 2: benchmark loop | Option 3: auto-build replay |
|---|---|---|---|
| The task that is re-run | A small set of eval cases for one behaviour | A benchmark task whose tests decide pass or fail | A whole spec built by the auto-build driver |
| Baseline | Eval result of the plugin built from master | Run results of the task under the installed harness | The ledger and run report of an earlier run |
| How a candidate harness is loaded | A scratch copy of the generated plugin (exists) | A separate config home per candidate (to build) | An installed harness per worktree (to build) |
| Contrast | Grader pass rate per case, candidate against baseline, plus every other case as the regression set | Test pass rate and cost per task | Review rounds, fix sessions, cost, test outcome |
| New code here | A thin command, a record file, a report | A harness dimension in the benchmark's candidate schema, config-home isolation, a report | Replay, isolation and a trace comparison |
| Cost per candidate | About $1 at the measured rate, minutes | Dollars to tens of dollars, tens of minutes | Up to the run's cap ($120 in this batch), hours |
| Main risk | Narrow: one harness, one behaviour, small samples | Larger build; the operator's own setup leaks into runs unless isolation is built first | One run against one run is noise; expensive wrong answers |
| Fits "spec-driven workflow" (criterion 2) | Weakly | Partly | Fully |

A fourth path, a mock editor and a mock probe wired into a loop with
tests, was considered and rejected: it would pass its tests and show
nothing about whether an edit helps, and it would fix a patch schema the
epic has not agreed.

## Recommendation

1. Take the Phase 0 decisions below first. Build nothing before that.
2. Then build **Option 1** as the epic's Phase 1 proof of concept in this
   repository: manual trigger, one candidate, a person or an interactive
   session as the editor, plugin eval as the probe, a pull request as the
   only way to apply. It reuses what exists, costs about a dollar a try,
   and gives a real answer to "does behavioural contrast tell us
   anything here" before more is built.
3. Leave safety rules, hooks, permission profiles and gates out of the
   editable set in that first version. They stay editable by people, as
   today.
4. Go to Option 2 only if Option 1 shows an effect and a test-verified
   signal is wanted. Do not build Option 3 until per-run noise has been
   measured.

## Decisions for the owner

| # | Decision | Options | Default if none is given |
|---|---|---|---|
| D1 | Which files may the loop propose edits to first | (a) workflow and tool-guidance skills only; (b) also safety rules; (c) everything under `shared/` | (a). Safety rules, hooks, profiles and gates excluded |
| D2 | The first target task | (a) one behaviour as eval cases; (b) one test-verified benchmark task; (c) one spec through auto-build | (a), with the behaviour named by the owner |
| D3 | What the baseline trace is and where it lives | (a) the probe's result file for master, under `.cct/` (git-ignored), with the report committed in the pull request; (b) Session Analytics; (c) the `haa` trace schema when it exists | (a) |
| D4 | The patch schema and its home | (a) wait for the epic's Phase 0 schema; (b) adopt wiki-studio's harness-edit record once #622 lands, if it fits; (c) a schema local to this repository | (b) if it fits, else (a). Not (c): a second schema is churn the epic names as a risk |
| D5 | Who the editor is | (a) a person or an interactive session; (b) a headless model call in the loop; (c) `rlm-studio` | (a) for the proof of concept |
| D6 | Probe budget | Candidates per run, runs per arm, money cap, and who sets them | One candidate, three runs per arm, a cap the starter passes on the command line (#363 used $5), never read from a file the loop can edit |
| D7 | What contrast measures without ground truth | (a) grader pass-rate difference on target cases plus all other cases as regression; (b) a judge model's reading of two traces; (c) session metrics (turns, errors, cost) | (a). Below a minimum number of runs the report says "inconclusive" |
| D8 | Where lessons go | (a) a wiki proposal through `./scripts/wiki`; (b) `memkernel`; (c) a local file | (a). (b) is another repository's work |
| D9 | The enable flag | (a) no stored flag, the loop runs only when invoked; (b) a project setting, off by default | (a), and (b) only if criterion 1 is read as requiring a stored flag |
| D10 | Does this repository build stand-ins for the editor and the probe before `rlm-studio` and `haa` have theirs | (a) yes, from existing tools only; (b) wait | (a), with no new sandbox code |

## Constraints

- One repository. No file outside this one is planned or changed.
- No tests that call a paid model. A later build tests with a mock probe
  and proves the real one in a single owner-authorised run, as #363 did.
- No launcher, no `cmux`, no write to the user's home in any test.
- The build that follows the decisions must fit the simplest of the
  options chosen; a general "edit engine" is out.

## Out of scope

- Any build in this change. Any change to another repository.
- Auto-apply, scheduled or CI-triggered runs, cross-task learning
  (the epic's Phases 2 and 3).
- Edits to repository code other than harness sources.

## Which criteria of #550 this change delivers

None of the eight. It delivers the design and the decision list. The
pull request that carries it leaves #550 and #552 open.

## Follow-ups, after the decisions

1. A plan for Option 1 (or the option chosen) with tasks and tests.
2. Decide in #620's change or after it whether the harness-edit record of
   wiki-studio 0.11.0 is the patch schema here (D4).
3. Epic Phase 0 items owned by other repositories: the trace schema
   (`haa`) and the experience record (`memkernel`).
