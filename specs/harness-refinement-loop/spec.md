---
feature_id: harness-refinement-loop
spec_mode: full
status: draft
date: 2026-12-23
issue: https://github.com/gosha70/code-copilot-team/issues/550
---

# Spec: answer to the RFC on a propose–probe–compose loop for the harness (#550)

**Owner decision, 2026-12-23.** Proceed with planning Option 1, a manually
triggered pilot with one candidate. The owner adopted the D1–D11 defaults
for the pilot and confirmed FR-1 for every version. Implementation and
paid runs require a separate decision. The pilot tests one behaviour.
The full spec-driven task, shared patch and trace contracts, and
cross-repository integration remain with #550 and epic #552.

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

Repository survey on master at 77bbb4c. The Wiki Studio reviewer checked the pin and lesson workflow on a scratch copy of master at 1ceadfa. Command-line facts are from `claude --help`
and `claude plugin eval --help` at CLI 2.1.355 (help text only; no eval
was run for this design). wiki-studio facts are from the 0.11.0 package
(`wiki_studio/harness_guidance.py`) and its `docs/harness-guidance.md`.

| # | Acceptance criterion of #550 | Already here | Missing |
|---|---|---|---|
| 1 | Config flag to enable or disable the loop | Opt-ins here are per run, never ambient: `automation.json` `profile`, `--routing` before `--delegate` in `scripts/cooldown-supervisor.sh` | A flag. A loop that only runs when a person invokes it is off by default without one (D9) |
| 2 | Baseline trace for one spec-driven workflow | The auto-build ledger and `run-report.md` under `.cct/auto-build/<feature-id>/` (git-ignored); Session Analytics sessions with a harness stamp (`harness-stamp.sh`: `instructions_digest`, CCT commit, CLI version); the `agentic-records` contract (records, runs, observations, evaluations) | Nothing names a trace as "the baseline of task T under harness H". An auto-build run is not a repeatable task: it costs up to its cap, takes hours, and two runs of the same spec differ without any edit (D2, D3) |
| 3 | Editor emits structured candidate patches | Nothing in this repository, and no patch schema anywhere yet: the epic lists it as an open Phase 0 item | A patch schema. The epic says it is shared by three repositories and leaves its home open (D4). An editor (D5) |
| 4 | Candidate runs isolated from the main workspace | Benchmark isolation tiers (`scripts/benchmark_runner/isolation.py`: directory, venv, docker); the supervisor's detached packet worktree (`--delegate`); the admission check's throwaway worktree in `scripts/auto-build-loop.sh`; `claude plugin eval`, which runs against a scratch copy of the plugin | Isolation of the *harness*, not of the code. The harness a session runs under is what is installed in `~/.claude`; the benchmark's Claude Code backend runs in launcher mode with the operator's own hooks, skills and `CLAUDE.md`. A worktree with an edited `shared/skills/` changes nothing a session reads. Two ways to load a candidate copy exist. `claude plugin eval <path>` takes a plugin directory as its target and is the only one run here (#363 P3). `claude --plugin-dir <path>` loads a plugin "for this session only", and `--bare` skips hooks, plugin sync and `CLAUDE.md` discovery; neither has been tried here for this, and the help text does not say `--plugin-dir` replaces what is installed. `claude plugin eval` has no `--plugin-dir` |
| 5 | Contrast report with pass/fail and regression signals | Plugin eval's with/without delta per case (`specs/plugin-eval-one-skill/findings.md`); the benchmark's `compare.py` and reports; Session Analytics "Sessions by harness version" (#371 A4b); `agentic-records` evaluators | A report of candidate against baseline on the target behaviour plus a regression set. Known limits: a plugin-eval delta is whole-plugin, not one skill's; three runs per arm is a signal, not a measurement (D7) |
| 6 | Accepted edits applied after validation and optional human review | Pull requests, `scripts/generate.sh` plus the `sync-check` workflow (adapter copies must match `shared/`), branch protection, the commit and push rules | Nothing. "Apply" is a pull request that edits `shared/skills/` and regenerates the adapters. No new apply path is needed for a first version (FR-9). Whether a later version gets another review surface or opt-in auto-apply is the owner's (D11). A guardrail edit is read by a person in every version (FR-1) |
| 7 | No model-weight changes | True of everything here | Nothing |
| 8 | Documentation and tests | None for a loop | All of it |

The proposal's sixth step, "store lessons in memkernel or a local
experience file", has `./scripts/wiki` (ingest, promote) and the
`memkernel-memory` skill as existing surfaces; which one is D8.

wiki-studio 0.11.0 adds one more surface for that step, built for this
epic: `wiki-studio propose --harness-edit <record.json>` turns one
**already accepted** edit into a proposed `workflow` guidance page.
PR #622 merged. Master pins 0.11.0 in `scripts/wiki-requirements.txt`,
and `./scripts/wiki` passes its arguments through. The record is
not a patch: it takes only `decision: accepted`, describes the edit in
prose (`change_summary`, `when_to_use`, `steps`, `verification`), names
the edited file by path and commit (`harness_file`), and carries no
diff. Its own documentation says it "is not a proposal for the shared
patch schema of the harness epic", and the module calls it wiki-studio's
input "until the harness epic's patch schema exists". It belongs to the
lesson step (D8), not to the patch schema (D4).

Two findings matter more than the table:

1. **The loop's three hard parts are assigned elsewhere.** The epic gives
   the editor, the probe sandbox and the lesson store to other
   repositories. What it leaves here is the editable files, the trigger
   and the apply gate. The apply gate already exists (row 6). Building a
   local editor and a local sandbox now means building them twice.
2. **One existing tool has been run here against a baseline:
   `claude plugin eval`.** It was measured once (#363 P3,
   `specs/plugin-eval-one-skill/findings.md`): 3 cases × 3 runs × 2 arms
   = 18 runs, $0.9149, 104 seconds, a clear delta on one behaviour. What
   that run does and does not show for this design:
   - It compared **one plugin copy against no plugin**. The tool's only
     built-in comparison is that one (`--ablation with-without`, the
     default; `--ablation none` runs the plugin arm alone). Candidate
     against master is two invocations, one per plugin copy, with the
     two results compared by new code. That has not been tried.
   - It is not the only way to load a candidate: `claude --plugin-dir`
     exists (row 4), untested here. So a benchmark-based probe
     (Option 2) does not have to start from a config-home build.
   - It covers Claude Code and the generated plugin only, and tests a
     single behaviour, not a whole spec-driven workflow.
   - The three cases of that run are the only eval cases in the
     repository, and all three are about `copyright-headers`. The
     target cases for another behaviour and the regression set D7 asks
     for do not exist; they have to be written.

### What a probe costs

Nothing was measured for this design. The only measurement is the #363
run: about $0.066 per run with the plugin loaded and about $0.041
without, on Sonnet, CLI 2.1.278, plugin 1.1.0 (24 skills), free graders
only, list-price as the tool reports it. Every figure below is an
**estimate** from those two numbers.

```
cost ≈ cases × runs × (copies × c_with + baseline_arms × c_without)
```

| Input | Value | Source |
|---|---|---|
| `cases` | 3 today; more once a regression set is written | `specs/plugin-eval-one-skill/eval/` |
| `runs` | 3 per case per arm, the tool's default (`--runs`) | `claude plugin eval --help` |
| `copies` | 2: the plugin from master and from the candidate | this design |
| `c_with` | about $0.066 a run | measured once, `findings.md` |
| `c_without` | about $0.041 a run | measured once, `findings.md` |
| `baseline_arms` | 0 with `--ablation none`; equal to `copies` with the default | `claude plugin eval --help` |

| Case | Estimate |
|---|---|
| The three existing cases, `--ablation none` | 3 × 3 × 2 × $0.066 = **$1.19** |
| The same with the default no-plugin arm on both invocations | **$1.83** (2 × the $0.9149 total reported in #363, rounded to cents) |
| Each case added to the set, `--ablation none` | 3 × 2 × $0.066 = about **$0.40** |
| A 20-case set, `--ablation none` | 20 × 3 × 2 × $0.066 = about **$7.92** |

What moves these: the model, the size of the plugin (the with-plugin arm
loads all of it), the turns a case takes, and graders (an `llm` grader
adds judge calls; #363 used free graders). `--max-cost-usd` is checked
before each run launches, so a run in flight can overrun it. Wall time
was 104 seconds for 18 runs at concurrency 1; no time estimate is made
for a larger set.

## Requirements

These bind whatever is built later. FR-1 to FR-4 are the invariants no
version may break. FR-8 and FR-9 bind the first version only, and say
so.

- **FR-1 A human reads every guardrail diff.** No edit to a safety rule
  (`shared/skills/safety`, `origin-confirmation`, `copilot-conventions`,
  `coding-standards`), a hook, a permission profile, a gate script or a
  CI workflow lands without a person reading the diff. This holds in
  every version, on any review surface, and no opt-in turns it off.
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
- **FR-9 In the first version, a pull request is the only apply path.**
  The first version of the loop has no code path that writes to the
  default branch, to `adapters/`, or to an installed harness; every
  edit, guardrail or not, reaches the repository as a pull request a
  person opens. This is a limit on the first version, not a permanent
  one: the epic leaves open what the default review surface is and
  allows auto-apply as an opt-in "per repo and per component". Both are
  the owner's to decide (D11). FR-1 is not part of that decision.

## Design options

| | Option 1: plugin-eval loop | Option 2: benchmark loop | Option 3: auto-build replay |
|---|---|---|---|
| The task that is re-run | A small set of eval cases for one behaviour | A benchmark task whose tests decide pass or fail | A whole spec built by the auto-build driver |
| Baseline | Eval result of the plugin built from master | Run results of the task under the installed harness | The ledger and run report of an earlier run |
| How a candidate harness is loaded | A scratch copy of the generated plugin per side (one copy was run in #363; two copies compared is untried) | `claude --plugin-dir` on a candidate plugin copy, with the backend's existing `--bare` opt-in (`CCT_CLAUDE_BARE=1`) to keep the installed harness out; both flags exist, the combination is untested here. A separate config home only if that fails | An installed harness per worktree (to build) |
| Contrast | Grader pass rate per case, candidate against baseline, plus every other case as the regression set | Test pass rate and cost per task | Review rounds, fix sessions, cost, test outcome |
| New code here | A thin command that runs the tool once per copy and compares the two results, a record file, a report. Also eval cases to author: the target behaviour's and a regression set | A harness dimension in the benchmark's candidate schema, a way to hand the backend a candidate plugin, a report. Smaller than first written if `--plugin-dir` works as its help says | Replay, isolation and a trace comparison |
| Cost per candidate | Estimate: cases × runs × 2 copies × about $0.066. $1.19 for the three existing cases, about $0.40 more per case added ("What a probe costs") | Estimate, nothing measured: dollars to tens of dollars, tens of minutes | Up to the run's cap ($120 in this batch; a cap, not a measurement), hours |
| Main risk | Narrow: one harness, one behaviour, small samples | Larger build; the operator's own setup leaks into runs unless isolation is built first | One run against one run is noise; expensive wrong answers |
| Fits "spec-driven workflow" (criterion 2) | Weakly | Partly | Fully |

A fourth path, a mock editor and a mock probe wired into a loop with
tests, was considered and rejected: it would pass its tests and show
nothing about whether an edit helps, and it would fix a patch schema the
epic has not agreed.

## Recommendation

1. The owner adopted the CCT pilot defaults below. Track shared Phase 0 contracts under #552.
2. Plan **Option 1** as a CCT experiment toward the epic's Phase 1 demo: manual trigger, one candidate, a person or an interactive
   session as the editor, plugin eval as the probe, a pull request as the
   only way to apply (FR-9, D11). It reuses what exists and gives a real
   answer to "does behavioural contrast tell us anything here" before
   more is built. Its estimated cost is $1.19 a try on the three
   existing cases and about $0.40 more for each case added; the cases
   for the chosen behaviour and the regression set are work to do first.
3. Leave safety rules, hooks, permission profiles and gates out of the
   editable set in that first version. They stay editable by people, as
   today.
4. Go to Option 2 only if Option 1 shows an effect and a test-verified
   signal is wanted. Do not build Option 3 until per-run noise has been
   measured.

## Decisions for the owner

The owner adopted the defaults below for planning on 2026-12-23. D11's
later auto-apply choice remains deferred. See `plan.md` for the proposed
target and budget. A build or paid run needs separate approval.

| # | Decision | Options | Adopted planning default |
|---|---|---|---|
| D1 | Which files may the loop propose edits to first | (a) workflow and tool-guidance skills only; (b) also safety rules; (c) everything under `shared/` | (a). Safety rules, hooks, profiles and gates excluded |
| D2 | The first target task | (a) one behaviour as eval cases; (b) one test-verified benchmark task; (c) one spec through auto-build | (a), with the behaviour named by the owner |
| D3 | What the baseline trace is and where it lives | (a) the probe's result file for master, under `.cct/` (git-ignored), with the report committed in the pull request; (b) Session Analytics; (c) the `haa` trace schema when it exists | (a) |
| D4 | The patch schema and its home | (a) wait for the epic's Phase 0 schema; until then a candidate in the proof of concept is an ordinary git diff on a branch, held to the path allowlist, with its weakness and signal written in the report (FR-5), and no schema is declared; (b) a schema local to this repository | (a). Not (b): a second schema is churn the epic names as a risk. wiki-studio's harness-edit record is not an option here: it describes an accepted edit and carries no diff (see D8) |
| D5 | Who the editor is | (a) a person or an interactive session; (b) a headless model call in the loop; (c) `rlm-studio` | (a) for the proof of concept |
| D6 | Probe budget | Candidates per run, runs per arm, money cap, and who sets them | One candidate, three runs per arm, a cap the starter passes on the command line (#363 used $5), never read from a file the loop can edit |
| D7 | What contrast measures without ground truth | (a) grader pass-rate difference on target cases plus all other cases as regression; (b) a judge model's reading of two traces; (c) session metrics (turns, errors, cost) | (a). Below a minimum number of runs the report says "inconclusive". The regression set has to be written first: three cases exist, all on one skill, and each case added costs an estimated $0.40 a try |
| D8 | Where lessons go | (a) a wiki proposal for an accepted, merged skill or tool-guidance edit using the pinned 0.11.0 CLI (details below); (b) `memkernel`; (c) a local experience file | (a). Keep every decision, including rejection, in the run record (FR-4). The wiki page is a reusable lesson. |
| D9 | The enable flag | (a) no stored flag, the loop runs only when invoked; (b) a project setting, off by default | (a), and (b) only if criterion 1 is read as requiring a stored flag |
| D10 | Does this repository build stand-ins for the editor and the probe before `rlm-studio` and `haa` have theirs | (a) yes, from existing tools only; (b) wait | (a), with no new sandbox code |
| D11 | The review surface, and whether anything may later be applied without a person. Both are open questions or opt-ins in the epic | Surface: (a) a pull request; (b) an approval step in a command; (c) a dashboard. Auto-apply for edits outside the guardrail set: (x) never; (y) opt-in per component in a later version, as the epic allows | (a) and no auto-apply in the first version (FR-9); (x) or (y) is left open until the proof of concept has run. A guardrail edit is read by a person under every answer (FR-1) |

### D8 workflow for an accepted edit

1. After the harness PR merges, write the accepted-edit JSON inside the
   repository, for example under `.cct/`. An outside path exits 7.
   Set `component` to `skill` or `tool_guidance`. The CLI rejects a
   `diff` key or `decision: rejected` with exit 4.
2. Set `harness_file.sha` to the commit that landed the edit on master.
   For a squash merge, use the squash commit. The page cites that SHA and
   `findings` checks it. A branch-only commit can disappear after squash.
3. Use `./scripts/wiki propose --harness-edit <record.json>` to draft
   `workflows/<slug>.md`, then lint against `knowledge/wiki/schema`.
   The reviewer inspects the page, dry-runs promotion, then runs
   `promote`. This wiki has no manifest and generates no separate approval
   record. The person running promotion is the reviewer.

The reviewer exercised this path on a scratch copy of the CCT wiki at
1ceadfa with Wiki Studio 0.11.0. Draft, lint, dry-run and real promotion
succeeded. Repeating the operation reported `up_to_date`.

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

1. Review the Option 1 pilot plan and proposed test cases before authorizing implementation or spend.
2. Use the verified D8 workflow after the first real pilot edit is accepted
   and merged. Its scratch verification is complete.
3. Epic Phase 0 items owned by other repositories: the trace schema
   (`haa`) and the experience record (`memkernel`).
