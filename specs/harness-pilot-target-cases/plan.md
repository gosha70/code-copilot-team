---
spec_mode: full
feature_id: harness-pilot-target-cases
risk_category: safety
justification: |
  The cases decide what the pilot's first paid run measures and what an
  "improved" verdict would mean, and the checker's answer is read before
  money is spent. The change touches more than two files.
status: approved
date: 2026-12-25
issue: https://github.com/gosha70/code-copilot-team/issues/550
origin:
  issue: https://github.com/gosha70/code-copilot-team/issues/550
  user_messages:
    - "2026-12-23 (comment on the issue): adopt the D1 to D11 planning defaults for a manual pilot with one candidate; the draft plan proposes testing whether the agent reads the wiki index and linked workflow before raw sources, with independent regression cases and a proposed $5 launch budget shared across both plugin copies; the next review covers the target, observable grader and budget; implementation and paid model runs require separate approval"
    - "2026-12-25: continue working on the next issues. You are allowed to init a group of agents - each group works on each issue: you can use Fable for plan and final CR; otherwise - use Opus 5.6 with appropriate effort"
  origin_claim: |
    An RFC: an optional loop that records a baseline trace of a coding task,
    lets an editor propose limited structured edits to harness files, runs
    candidates in isolation, reports behavioural contrast with pass/fail and
    regression signals, applies only accepted edits behind human review, and
    stores lessons; with a flag, docs and tests; no model weights. The owner
    adopted the merged design (`specs/harness-refinement-loop/`): Option 1,
    a manually triggered pilot with one candidate on the plugin-evaluation
    loop, whose first target is whether the agent reads the wiki index and
    the linked workflow page before raw sources, scored on observable file
    reads in order, with a missing-page case, the existing copyright cases
    as independent regression checks, and a proposed $5 launch budget shared
    by both copies. The target, its grader and the budget go to the owner's
    next review. Paid runs need separate approval. Guardrail files are never
    candidates, and nothing is applied automatically.
---

# Plan: the evaluation cases of the pilot's first behaviour, and a free check of them (issue #550)

Approved under the owner's instruction of 2026-12-25 for this batch, quoted
in full: "continue working on the next issues. You are allowed to init a
group of agents - each group works on each issue: you can use Fable for plan
and final CR; otherwise - use Opus 5.6 with appropriate effort". Nobody
merges but the owner. That instruction is taken as the approval to build
this; it is not the approval of a paid run, and the cases, graders and
budget written here are still the owner's to review, as the comment of
2026-12-23 says.

## Where this stands against the design's pilot plan

The design's plan (`specs/harness-refinement-loop/plan.md`, "Option 1 pilot
plan") asks for: a scratch fixture with an index, one linked workflow and a
raw source; a score on observable file reads in order; a missing-page case;
the copyright cases as regression checks; and "Verify that the eval output
exposes read order or an equivalent deterministic signal before spending."

- The fixture, the three cases and the copyright cases are built as asked.
- The read order is scored with the tool's free `tool_order` grader. That
  the grader exists and what it passes on is read from the tool's public
  guide; that it behaves so on a real run cannot be verified before
  spending, because the tool has no free mode. The checker verifies the
  part that can be: the cases are in the documented form, and each grader,
  applied as the guide defines it, passes the call sequences it should and
  fails the ones it should.
- The estimate for six cases is $2.38 where the design's was $1.98 for
  five.

## Files

| File | What changes |
|---|---|
| `specs/harness-pilot-target-cases/eval/` | New: the six cases of FR-1 to FR-7 |
| `scripts/check-eval-cases.mjs` | New: `check` and `grade` (FR-8 to FR-12) |
| `tests/fixtures/harness-pilot-cases/` | New: the hand-made traces of SC-4 |
| `tests/test-harness-probe.sh` | New sections for SC-1 to SC-6, before the last section ("the real claude") |
| `tests/test-counts.env` | `TEST_HARNESS_PROBE_EXPECTED_PASS` |
| `docs/repo-structure.md` | The suite's count; a line for the new script |
| `docs/harness-refinement.md` | The section "The wiki-first cases" (FR-14) |
| `CHANGELOG.md` | One entry under `[Unreleased]`, "Added" (FR-15) |

Not changed: `scripts/harness-probe.sh`, `.github/workflows/sync-check.yml`
(it already runs the suite, after a step that installs Node),
`tests/test-shared-structure.sh` (no new count variable), anything under
`shared/`, `adapters/`, `knowledge/` or a `.claude/` directory.

## The checker

One file, plain ECMAScript modules, Node's built-in `fs` and `path` only.

```
node scripts/check-eval-cases.mjs check <cases-dir>
node scripts/check-eval-cases.mjs grade <case-dir> <trace.json>
node scripts/check-eval-cases.mjs --help
```

Parts, in the order they are written in the file:

1. The lists taken from the guide, as named constants: the `prompt.md`
   keys, the pre-approved read-only tools, the grader types and the options
   of each, the paid types.
2. A reader for the YAML forms of FR-11. It returns a value or a reason; it
   never guesses. A single-quoted scalar keeps its backslashes as written
   (`'\.'` is a backslash and a dot), and `''` inside one is a quote.
3. `loadCase(dir)`: reads `case.yaml`, `prompt.md` and `graders/*.md` and
   returns the case with its findings (FR-9). Graders are taken in file
   name order.
4. `gradeCase(case, trace)`: the pass conditions of FR-10.
5. The two subcommands and usage.

Symbolic links are found with `lstat`, never followed. The directory walk
reads names only; no file outside the directory given is opened.

## Test strategy

All in `tests/test-harness-probe.sh`, which already has the stand-in
evaluation program, the failing `claude` first on `PATH` and the throwaway
repository builder.

- SC-1, SC-2: the committed cases, read in place.
- SC-3: each hostile case directory is a copy of one good case, changed in
  one way, under the suite's temporary directory.
- SC-4, SC-5: one `grade` call a trace file; one assertion a trace,
  comparing the printed `graders` map with the trace's `expect`
  (both through `jq -S -c`).
- SC-6: the existing `make_repo` fixture repository and stand-in, with
  results for the six case names made by the existing `mk_result`.
- No test reads the network, starts `claude`, or writes outside the
  suite's temporary directory.

What the tests cannot show is in the spec, "What stays unproven until the
first paid run". The traces are the planner's and the builder's reading of
what a run would produce, not a recording.

## `test.command`

As the probe's own bundle: a throwaway `HOME`, a failing `claude` first on
`PATH`, Node 24 first when that directory exists, then a syntax check of
the probe and, when it exists, of the checker; the probe suite; the check
that the count on the suite's line of `docs/repo-structure.md` equals the
pinned one; `tests/test-readme-inserts.sh`; `scripts/check-doc-accuracy.sh`;
and the site content step. It passes on the branch before any build.

## Risks

| Risk | Handling |
|---|---|
| The checker is read as proof that the cases work | FR-12: its help, its header and the guide say it follows the public guide and is not the tool; the guide lists what stays unproven |
| The checker's YAML reader accepts something the tool reads differently | FR-11: it reads a narrow set of forms and reports anything else; the cases are written in those forms only |
| The copied regression cases drift from their originals | SC-2 compares them |
| The fixture leaks the answer (a file that says to read the wiki first) | FR-4 forbids it and SC-2 checks for the phrase |
| A session starts a paid run to "try the cases" | The rules at the top of `tasks.md`; `test.command` and the suite put a failing `claude` first on `PATH` |
| The guide's paid command drifts from the cases | SC-6 reads the `--cases` path and the target names from the guide |
| The cases show no weakness, or do not load | Not preventable here; stated in the spec and the guide, with how the first run would show each |
