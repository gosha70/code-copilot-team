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

**Status: draft. Not approved, and nothing is to be built from it.** The
standing instruction of 2026-12-22 covers planning and building issues
that can be built without the owner. This one cannot: see "Why no build".

## What this change contains

Only files under `specs/harness-refinement-loop/`:

| File | What it is |
|---|---|
| `spec.md` | The answer to the RFC: what exists, what is missing, three options, a recommendation, eleven decisions (D1 to D11) with defaults, and the invariants any build must keep |
| `plan.md` | This file |
| `tasks.md` | States that there are no build tasks, and lists the owner's steps |
| `origin-alignment-*.md` | The alignment record |

There is no `automation.json`: there is nothing for the driver to run, and
a config with a `test.command` would present this as buildable.

## Why no build

1. The epic (#552) puts Phase 0 "before any automated loop". Its items
   (patch schema, trace schema, first target task, review gate) are open,
   and its "Open questions" section asks which component is edited first
   and where the patch schema lives. A build tonight would answer those
   for the owner, in code.
2. The epic assigns the editor, the probe sandbox and the lesson store to
   other repositories. This repository's share is the editable files, the
   trigger and the apply gate, and the apply gate already exists as the
   pull request.
3. A loop with a mock editor and a mock probe would pass its tests and
   prove nothing about the claim the feature rests on (that contrast
   against a baseline picks good edits). A real probe costs money per
   candidate, with no cap agreed.
4. The feature edits guardrails. A wrong first version costs more than a
   day's delay.

## If the owner takes the defaults

The follow-up plan would be Option 1 of the spec, about this size:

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

Still to check before that plan is written, each needing a real run the
owner authorises: that two `--ablation none` results from two copies
compare cleanly; what a run costs with today's plugin; and, for
Option 2 only, that `--plugin-dir` with `--bare` loads a candidate
without the installed harness taking part.

## Test strategy

None in this change: it adds no code. The validators run on the bundle
are recorded in the pull request.

## Risks

| Risk | Handling |
|---|---|
| The spec is read as approval to build | `status: draft` in both files, no `automation.json`, and `tasks.md` has no phases |
| The defaults are taken as decisions | They are marked as defaults; each needs the owner's word |
| The design duplicates `haa` or `rlm-studio` work | Option 1 adds no sandbox and no editor; D10 asks the question |
| Facts go stale (the wiki-studio pin, plugin-eval behaviour) | Each is cited with where it was read: master 77bbb4c, CLI 2.1.355, wiki-studio 0.11.0 |
| A cost estimate is quoted as a measurement | Every figure is marked as an estimate and derived from a formula whose inputs are named and sourced |
