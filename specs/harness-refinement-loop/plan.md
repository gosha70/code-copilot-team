---
spec_mode: full
feature_id: harness-refinement-loop
risk_category: safety
justification: |
  The feature would propose edits to the harness's own instructions and
  guardrails. No spec mode is named in the issue; anything touching safety
  rules and gates is planned in full mode.
status: draft
date: 2026-12-23
issue: https://github.com/gosha70/code-copilot-team/issues/550
origin:
  issue: https://github.com/gosha70/code-copilot-team/issues/550
  user_messages:
    - "2026-11-27 (comment on the issue): this supports the epic, issue 552"
    - "2026-12-22: plan and implement every open, unassigned issue; agents may commit, push and open pull requests, never merge; manual review tomorrow"
    - "2026-12-23: adopt the pilot defaults and authorize planning only"
  origin_claim: |
    An RFC: add an optional loop that records a baseline trace of a coding
    task, lets an editor propose limited structured edits to spec-workflow
    instructions, guardrail rules and tool guidance, runs candidates in
    isolation, reports behavioural contrast with pass/fail and regression
    signals, applies only accepted edits behind a human-review gate by
    default, and stores lessons. A config flag, docs and tests. No model
    weights; no autonomous editing of arbitrary code; no replacing of
    safety rails.
---

# Plan: answer the RFC with a design and a decision list (#550)

**Planning authorized on 2026-12-23.** The owner adopted the D1–D11
defaults for a manual, one-candidate pilot and confirmed that a person
must read every guardrail diff in every version. This draft records
the pilot plan for review. It carries no build or paid-run approval.

## What this change contains

Only files under `specs/harness-refinement-loop/`:

| File | What it is |
|---|---|
| `spec.md` | The answer to the RFC: what exists, what is missing, three options, a recommendation, the adopted pilot defaults (D1 to D11), and the invariants any build must keep |
| `plan.md` | This file |
| `tasks.md` | States that there are no build tasks, and lists the remaining approval and verification steps |
| `origin-alignment-*.md` | The alignment record |

There is no `automation.json`: there is nothing for the driver to run, and
a config with a `test.command` would present this as buildable.

## Why no build

1. The owner authorized planning only. Epic #552 still owns the shared
   patch and trace contracts and the choice of a full spec-driven task.
   The CCT pilot can be planned with a branch diff and a local result
   file while those decisions are pending.
2. The epic assigns the editor, the probe sandbox and the lesson store to
   other repositories. This repository's share is the editable files, the
   trigger and the apply gate, and the apply gate already exists as the
   pull request.
3. A loop with a mock editor and a mock probe would pass its tests and
   prove nothing about the claim the feature rests on (that contrast
   against a baseline picks good edits). A real probe costs money per
   candidate, with no cap agreed.
4. The pilot allows edits to workflow skills and tool guidance. Guardrail
   files are outside its allowlist, and FR-1 requires human review of
   their diffs in every version.

## Option 1 pilot plan

Proposed first behaviour (D2): when asked about a project workflow, the
agent reads the wiki index and the linked workflow page before resorting
to raw sources, as `shared/skills/wiki-first-query/SKILL.md` specifies.
Use a scratch fixture with an index, one linked workflow and a raw source.
Score observable file reads in order. Include a missing-page case where
falling back to a raw source is correct. Keep the existing copyright
cases as independent regression checks. Verify that the eval output
exposes read order or an equivalent deterministic signal before spending.
If it cannot, revise the case during planning.

Proposed budget (D6): one candidate, three runs per case per copy, one
$5 launch budget shared across both copies. With five cases, the formula
below estimates $1.98. This is a proposal for later approval. Subtract
the baseline spend before launching the candidate. An in-flight run can
overrun the tool's launch budget. Report an incomplete comparison as
inconclusive. A baseline that already passes every target trial leaves
no observed weakness to fix.

Planned work after implementation approval:

- Eval cases, written and reviewed before any run: the cases for the
  chosen behaviour and a regression set. Three cases exist
  (`specs/plugin-eval-one-skill/eval/`), all about `copyright-headers`.
- One command (working name `scripts/harness-probe.sh`) that takes a
  candidate branch or diff, refuses paths outside the allowlist, gets
  the plugin from master and from the candidate, runs
  `claude plugin eval` once on each copy with the cap the caller passed,
  compares the two results, and writes a record and a Markdown report
  under `.cct/harness-refinement/<run-id>/`.
- Getting the two plugin copies is more than one command.
  `scripts/generate.sh` takes no arguments and writes into the
  `adapters/` of the checkout it sits in; it has no output directory.
  So each side is a checkout: master's `adapters/claude-code/plugin` is
  committed and kept in step by `sync-check`, and the candidate's is
  produced by running the generator inside a detached worktree of the
  candidate. Each plugin directory is then copied to a scratch directory
  with the eval cases placed inside it as `evals/`, as #363 did by hand
  for one copy.
- Tests with a stub `claude` on `PATH`, as the driver's suite does: path
  allowlist, cap passed through and never raised, partial result reported
  as inconclusive, nothing written outside the scratch and `.cct/`.
- One owner-authorised real run on one behaviour, written up as
  `findings.md`, as #363 P3 was.
- Docs: a section in `docs/` and the CHANGELOG entry.

Estimated cost of a try, from the one measurement there is (#363, about
$0.066 a run with the plugin): cases × runs × 2 copies × $0.066, which
is $1.19 for the three existing cases at three runs with
`--ablation none`, and about $0.40 more for each case added. The spec
gives the formula and its inputs ("What a probe costs"). None of it was
measured for this design.

Checked for this revision, from help text and package sources, with no
eval run:

- `claude plugin eval` compares a plugin against no plugin only
  (`--ablation none | with-without`). It cannot compare two plugin
  copies; that is two invocations and a comparison written here.
- `claude` has `--plugin-dir`; `claude plugin eval` does not.
- wiki-studio 0.11.0's harness-edit record is not a patch schema: it
  holds an accepted edit in prose and no diff. It is an input for the
  lesson step (D8).

The Wiki Studio reviewer also verified the D4 rejection cases and the D8
proposal, lint and promotion workflow in a scratch copy at master 1ceadfa.
See the D8 workflow in `spec.md` for inputs, provenance and review.

A separately authorized Option 1 run must show whether results from two
copies using `--ablation none` compare cleanly and what the comparison
costs with today's plugin. Only if Option 2 is pursued,
check whether `--plugin-dir` with `--bare` isolates the candidate from
the installed harness. That check is outside the Option 1 pilot.

## Test strategy

None in this change: it adds no code. The validators run on the bundle
are recorded in the pull request.

## Risks

| Risk | Handling |
|---|---|
| The spec is read as approval to build | `status: draft` in both files, no `automation.json`, and `tasks.md` has no phases |
| Planning approval is mistaken for permission to spend | The proposed target, graders and budget go to the owner before the first paid run |
| The design duplicates `haa` or `rlm-studio` work | Option 1 adds no sandbox and no editor; D10 asks the question |
| Facts go stale (the wiki-studio pin, plugin-eval behaviour) | Each is cited with where it was read: repository survey at 77bbb4c, wiki review at 1ceadfa, CLI 2.1.355, wiki-studio 0.11.0 |
| A cost estimate is quoted as a measurement | Every figure is marked as an estimate and derived from a formula whose inputs are named and sourced |
