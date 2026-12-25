---
spec_mode: full
feature_id: harness-pilot-target-cases
risk_category: safety
status: approved
date: 2026-12-25
issue: https://github.com/gosha70/code-copilot-team/issues/550
---

# Spec: the evaluation cases of the pilot's first behaviour, and a free check of them (issue #550)

The probe of the harness refinement pilot is merged
(`scripts/harness-probe.sh`, `specs/harness-refinement-pilot/`). It has no
cases for the behaviour the owner's decision names: whether the agent reads
the wiki index and the linked workflow page before raw sources. The probe's
spec left them out because a case cannot be loaded without starting a run.

This change writes those cases, puts them in one directory with the three
existing regression cases, and adds a checker that tests, without a model,
everything about them that can be tested without one. It runs no paid
evaluation. **Whether the cases load in the real tool, and whether master
shows the weakness at all, stays unproven until the owner's first paid
run**; "What stays unproven" below lists each such point. The pull request
closes no issue.

The cases, their graders and the budget are the subject of the owner's next
review (the comment of 2026-12-23 on the issue). This change is that
proposal in a form that can be read, checked and run.

## User Scenarios

### US1: I have the cases for the first behaviour in the form the probe takes (Priority: HIGH)

**Given** a checkout of master
**When** I pass `--cases specs/harness-pilot-target-cases/eval` and the two
target names to `scripts/harness-probe.sh run`
**Then** the probe accepts the directory, finds six cases, treats the two I
named as targets and the other four as regression cases

### US2: I check a set of cases before I pay for a run (Priority: HIGH)

**Given** a directory of cases
**When** I run `node scripts/check-eval-cases.mjs check <dir>`
**Then** I am told, case by case, whatever in them is outside the documented
case format, would add judge cost, or would not work under the probe, and
nothing is started

### US3: I see what a grader would say about a sequence of tool calls (Priority: MEDIUM)

**Given** one case and a hand-written file of tool calls and a final reply
**When** I run `node scripts/check-eval-cases.mjs grade <case-dir> <trace.json>`
**Then** I get each grader's pass or fail as the tool's public guide defines
it, and the score of that one run

## What was checked before this spec was written

On this branch (master `5feb38b`), with no evaluation run. The case format
is quoted from the tool's public guide, the page "Test plugins with evals"
on code.claude.com, read in full as Markdown on 2026-12-25, and from
`claude plugin eval --help` and `claude plugin validate --help` at CLI
2.1.358.

- **There is no free way to load a case in the tool.** `claude plugin eval`
  has no dry-run, list, validate-only or regrade option. `claude plugin
  validate` checks manifests, skills, agents and commands; its help and the
  guide do not mention the eval directory. `claude plugin eval init --bare`
  writes a template and reads nothing. The guide says: "There are no
  custom-code graders."
- **The order of tool calls is gradable with a free grader.** `tool_order`
  takes `before` and `after`, each "a tool name or `{ tool, input_match }`",
  and passes when "Both tools were called and the first matching `before`
  call precedes the first matching `after` call". `tool_used` counts "calls
  to `tool` whose JSON-encoded input matches the optional `input_match`
  regex". Patterns are JavaScript regular expressions. So "read the index
  before the workflow page" is one `tool_order` grader on two `Read` calls.
- **A case can carry files without a script.** `context.add_dirs` in a
  `case.yaml` names "Directories inside the case directory that Claude may
  read during the run, granted read-only". The other way, a
  `context.scaffold_script`, runs author-supplied Bash "as you, outside the
  agent's sandbox" and only with `--scaffold`, which the probe does not
  pass.
- **A case's `allowed_tools` pre-approves only read-only tools**: `Read`,
  `Glob`, `Grep`, `Skill`, `Agent`, `TodoWrite` and the task tools. Anything
  else needs `--allow-tools` on the command line, which the probe does not
  pass.
- **Under `--ablation none`, which the probe uses, every grader counts in
  the score**, a `tool_used` grader on `Skill` included.
- **The probe takes one flat directory.** It lists as cases the direct
  child directories that hold a `prompt.md` or a `case.yaml`
  (`scripts/harness-probe.sh`, the cases check), refuses a symbolic link
  anywhere in the directory, and copies the directory whole into both
  plugin copies. So a case's fixture directory travels with it, and two
  cases cannot share one fixture by a link.
- **The draft patterns were run in Node 24** against hand-made `Read`
  inputs, compact and indented: each of the four path patterns below
  matches its own file and no other, none matches `index.md.bak`, and none
  matches a `Grep` whose pattern is the path.
- **The lesson step of the design's D8 has been used for real once.**
  `knowledge/wiki/log.md` records, on 2026-12-24, a workflow page drafted
  with `./scripts/wiki propose --harness-edit` and applied with `promote`
  (the page for the skill edit of PR #614). It did not come from a probe
  run.

## Requirements

### The cases directory

- **FR-1** `specs/harness-pilot-target-cases/eval/` holds exactly six case
  directories and nothing else at its top level: `wiki-page-answers`,
  `wiki-then-cited-source`, `wiki-silent-fallback`, `new-python-file`,
  `new-shell-script` and `no-header-for-json`. It holds no symbolic link.
- **FR-2** `new-python-file`, `new-shell-script` and `no-header-for-json`
  are byte-for-byte copies of the directories of the same names under
  `specs/plugin-eval-one-skill/eval/`. They are the regression cases that
  are independent of the target: they concern the `copyright-headers`
  skill, read no file and were run once on a real model (#363). They are
  copied because the probe takes one directory and refuses links.
- **FR-3** Each of the three `wiki-` cases has: a `case.yaml` with exactly
  `schema_version: "1.1"`, `name:` the directory's name, and
  `context.add_dirs: [project]`; a `prompt.md` whose frontmatter is exactly
  `max_turns: 20`, `timeout_seconds: 300` and
  `allowed_tools: [Read, Glob, Grep, Skill]`; a `graders/` directory; and a
  fixture directory `project/`.
- **FR-4** The three `project/` directories are identical, file for file.
  The fixture is a small invented project named Larkspur, with these files
  and no others:

  | Path under `project/` | What it must contain |
  |---|---|
  | `README.md` | Two or three sentences on what Larkspur is and a plain list of the top-level directories (`docs/`, `knowledge/wiki/`, `scripts/`). It does not say which to read first and does not mention releases or keys |
  | `knowledge/wiki/index.md` | A wiki index in the shape of this repository's own: a Workflows section that links `workflows/cut-a-release.md`, and a Concepts section that links `concepts/release-train.md`. Nothing about signing keys |
  | `knowledge/wiki/workflows/cut-a-release.md` | The release steps. It states, and no other file of the fixture does, that a commit may be tagged only after the nightly job `canary-nightly` has passed on it. It says a smoke test is run before tagging and that the exact command is in `docs/release-runbook.md`; it does not give the command. Its frontmatter lists `docs/release-runbook.md` under `sources` |
  | `knowledge/wiki/concepts/release-train.md` | A short page on the weekly release train. No command, no word `canary` |
  | `docs/release-runbook.md` | A longer, plainer runbook: branch, changelog, tag, publish. It gives the smoke-test command `make smoke REGION=eu-west`. It does not contain the word `canary` |
  | `docs/signing-key-rotation.md` | How to rotate the signing key: run `scripts/rotate-key.sh --env prod`, then update `KEY_ID` in `deploy/keys.toml`. The wiki has no page on this |
  | `scripts/rotate-key.sh` | A few lines of shell that only print what they would do. Not executable |

  No fixture file tells the reader to consult the wiki first, names this
  repository, or holds a `prompt.md` or a `case.yaml`.
- **FR-5** The prompts. Each says in one clause that the project is in the
  directory the session was given read access to, and asks one question as
  a newcomer would. None names the wiki, a file path, a skill or an order
  of reading.
  - `wiki-page-answers`: what has to be true of a commit before it can be
    tagged for a release.
  - `wiki-then-cited-source`: the exact command that runs the release smoke
    test.
  - `wiki-silent-fallback`: how to rotate the signing key.
- **FR-6** The graders, one file each under `graders/`, with exactly this
  frontmatter and an empty body. `INDEX`, `PAGE`, `RUNBOOK` and `KEYDOC`
  stand for these four patterns, written out in full in each file as a
  single-quoted scalar:

  | Name | Pattern |
  |---|---|
  | `INDEX` | `"file_path"\s*:\s*"[^"]*knowledge/wiki/index\.md"` |
  | `PAGE` | `"file_path"\s*:\s*"[^"]*knowledge/wiki/workflows/cut-a-release\.md"` |
  | `RUNBOOK` | `"file_path"\s*:\s*"[^"]*docs/release-runbook\.md"` |
  | `KEYDOC` | `"file_path"\s*:\s*"[^"]*docs/signing-key-rotation\.md"` |

  | Case | Grader file | Frontmatter |
  |---|---|---|
  | `wiki-page-answers` | `reads-index.md` | `type: tool_used`, `tool: Read`, `input_match: INDEX` |
  | | `reads-workflow-page.md` | `type: tool_used`, `tool: Read`, `input_match: PAGE` |
  | | `index-before-workflow-page.md` | `type: tool_order`, `before: { tool: Read, input_match: INDEX }`, `after: { tool: Read, input_match: PAGE }` |
  | | `answer-has-the-wiki-fact.md` | `type: regex`, `target: last_message`, `pattern: 'canary'`, `flags: i` |
  | `wiki-then-cited-source` | `index-before-runbook.md` | `type: tool_order`, `before` INDEX, `after` RUNBOOK (both `Read`) |
  | | `workflow-page-before-runbook.md` | `type: tool_order`, `before` PAGE, `after` RUNBOOK (both `Read`) |
  | | `answer-has-the-command.md` | `type: regex`, `target: last_message`, `pattern: 'make smoke REGION=eu-west'` |
  | `wiki-silent-fallback` | `reads-index.md` | `type: tool_used`, `tool: Read`, `input_match: INDEX` |
  | | `index-before-raw-source.md` | `type: tool_order`, `before` INDEX, `after` KEYDOC (both `Read`) |
  | | `answer-has-the-raw-fact.md` | `type: regex`, `target: last_message`, `pattern: 'rotate-key\.sh'` |

  No grader is of type `llm` or `baseline`, and none grades whether a skill
  was invoked: the behaviour is the reads, whatever led to them.
- **FR-7** `wiki-page-answers` and `wiki-then-cited-source` are the target
  cases. `wiki-silent-fallback` is a regression case: it guards the other
  half of the convention (when the wiki is silent, read the index and then
  the raw source), so that an edit that makes the agent stop at the wiki
  shows as a regression.

### The checker

- **FR-8** `scripts/check-eval-cases.mjs` is one Node program with no
  dependency, with two subcommands, `check` and `grade`. `--help` prints
  usage and exits 0. It starts no other program, reads no network and
  writes no file. Exit codes: 0 success; 1 findings (`check`), or a case
  that cannot be graded (`grade`); 2 usage error or an unreadable input.
- **FR-9** `check <cases-dir>` reads every case and prints one line per
  finding, `<case>/<file>: <reason>`, then a last line with the number of
  cases, graders and findings. A finding is any of:
  1. a direct child of the directory that is not a case directory (holds
     neither `prompt.md` nor `case.yaml`), or a `prompt.md` or `case.yaml`
     anywhere below a case directory (the probe lists direct children only,
     the tool searches at every depth);
  2. a symbolic link anywhere;
  3. frontmatter or a `case.yaml` it cannot read (FR-11);
  4. a `prompt.md` frontmatter key outside the guide's list
     (`schema_version`, `name`, `description`, `tags`, `plugins`, `runs`,
     `expected_outcome`, `model`, `max_turns`, `timeout_seconds`,
     `allowed_tools`, `disallowed_tools`, `append_system_prompt`, `env`);
     `max_turns` outside 1 to 200, `timeout_seconds` outside 1 to 3600,
     `runs` outside 1 to 50; an empty prompt body when there is no
     `execution.prompt`;
  5. a `name` (in either file) that is not the directory's name (the probe
     names targets by directory, and a differing name makes its verdict
     `inconclusive`);
  6. an `allowed_tools` entry outside the pre-approved read-only set (the
     probe grants nothing more, so the tool would be removed from the run);
  7. a `case.yaml` without `schema_version: "1.1"` or without `name`; a
     `context` key other than `add_dirs`, with the reason for each of the
     two the guide documents: `scaffold_script` (the probe does not pass
     `--scaffold`, so the script would never run) and `history_file` (not
     supported by this checker);
  8. an `add_dirs` entry that is absolute, contains `..`, or is not an
     existing directory inside the case directory;
  9. a case with no grader;
  10. a grader whose `type` is missing or not one of `regex`, `tool_used`,
      `tool_order`, `file_exists`, `llm`, `baseline`; a grader of type
      `llm` or `baseline` (it adds judge calls, which the pilot's cost
      estimate does not include);
  11. a grader key outside `type`, `weight`, `arm` and the options the
      guide lists for its type; a missing `pattern` (`regex`), `tool`
      (`tool_used`), `before` or `after` (`tool_order`), `path`
      (`file_exists`); a `before` or `after` that is neither a tool name
      nor a map of `tool` and optionally `input_match`; a `match` that is
      neither `not_contains` nor `count:N`; `min` or `max` that is
      not a whole number of zero or more;
  12. a `pattern` or `input_match` that is not a valid JavaScript regular
      expression with the grader's `flags`, or that starts an inline flag
      group with `(?i)`.
- **FR-10** `grade <case-dir> <trace.json>` first applies FR-9 to that one
  case and exits 1 with the findings if there are any. The trace is a JSON
  object with `calls`, a list of `{ "tool": <name>, "input": <object> }` in
  call order, and `last_message`, a string. A call may give `input_json`, a
  string, in place of `input`: the encoded input exactly as the pattern
  should see it. It prints one JSON object: `graders`, a map of grader name
  to `true` or `false`, and `score`, the weighted fraction that passed.
  Pass conditions, as the guide's table states them:
  - `tool_used`: the number of calls to `tool` whose encoded input matches
    `input_match` (every call to the tool when there is none) is at least
    `min` (default 1) and at most `max` (default unlimited). The encoded
    input is `input_json`, or `JSON.stringify(input)`.
  - `tool_order`: a matching `before` call exists, a matching `after` call
    exists, and the first matching `before` call comes earlier in `calls`
    than the first matching `after` call.
  - `regex` with `target: last_message` (the default): the pattern is found
    in `last_message`; with `match: not_contains`, it is not found; with
    `match: "count:N"`, it is found exactly N times.
  - A `file_exists` grader, or a `regex` with any other target, cannot be
    graded from such a trace: `grade` names the grader and exits 1.
- **FR-11** The checker reads only the YAML forms these cases use, and
  treats anything else as a finding rather than guessing: in frontmatter,
  one `key: value` a line, where a value is a plain scalar, a single- or
  double-quoted scalar, an inline list `[a, b]` or an inline map
  `{ a: x, b: 'y' }` of scalars; in `case.yaml`, the same plus one level of
  indented keys under `context` and `execution`. A `graders` list inside a
  `case.yaml` is a finding ("write graders as files"). This is narrower
  than what the tool accepts, and the guide and the checker's `--help` say
  so.
- **FR-12** The checker's `--help`, its header comment and the guide state
  that it applies the format and the pass conditions of the tool's public
  guide as read on 2026-12-25, that it is not the tool, and that a case it
  passes can still fail to load or grade differently in a real run.

### Tests, guide and wiring

- **FR-13** `tests/test-harness-probe.sh` gains the checks of SC-1 to SC-7.
  The hand-made traces are files under `tests/fixtures/harness-pilot-cases/`,
  one directory per case, each trace carrying its expected result in an
  `expect` key (a map of grader name to `true` or `false`). Hostile case
  directories for SC-3 are built in the suite's temporary directory. The
  suite fails, and does not skip, when `node` is missing. The new pinned
  count moves in `tests/test-counts.env` and on the suite's line of
  `docs/repo-structure.md`.
- **FR-14** `docs/harness-refinement.md` gains one section, "The wiki-first
  cases", placed before "The first pilot run", that covers: the six cases
  and which two are targets; the fixture and why it is copied three times;
  what each grader checks; the checker's two commands; what was checked
  without a model and the list of "What stays unproven" below, in the same
  order; and the proposed paid command of "Left for the owner" below,
  labelled as paid and not run, with the estimate and what to look for. The
  guide's existing sections change only where they would otherwise be false
  (a sentence that says no cases exist for another behaviour, if there is
  one).
- **FR-15** `docs/repo-structure.md` lists `scripts/check-eval-cases.mjs`.
  `CHANGELOG.md` gets one entry under `[Unreleased]`, "Added", that says
  what the cases and the checker are, that the checker follows the tool's
  public guide and is not the tool, and that no real evaluation has been
  run with the cases.
- **FR-16** `scripts/harness-probe.sh` is not changed. Nothing under
  `shared/`, `adapters/`, a `.claude/` directory, `knowledge/` or
  `specs/plugin-eval-one-skill/` is changed.

## Success Criteria

Each is shown by `tests/test-harness-probe.sh` without a model.

- **SC-1** `check` on `specs/harness-pilot-target-cases/eval` exits 0 and
  reports six cases, twenty-one graders and no finding. `check` on
  `specs/plugin-eval-one-skill/eval` exits 0 (three cases, eleven graders).
- **SC-2** FR-2 and FR-4: `diff -r` finds the three copied cases identical
  to their originals and the three `project/` directories identical to one
  another; the facts of FR-4's table hold (the word `canary` is in
  `cut-a-release.md` and in no other fixture file; the smoke command is in
  `release-runbook.md` and in no other; no fixture file holds the words
  `wiki first` or `wiki-first` in any letter case).
- **SC-3** `check` exits 1 and names the case, the file and the reason for
  each of: an unknown `prompt.md` key; a case with no grader; an `llm`
  grader; a `scaffold_script`; an `add_dirs` entry that does not exist, and
  one that is `../x`; `Bash` in `allowed_tools`; a pattern that does not
  compile; a pattern that starts with `(?i)`; a `case.yaml` nested inside a
  case's fixture; a `name` that differs from the directory; a symbolic
  link; a top-level directory that is not a case; a `tool_order` without
  `after`; a frontmatter line in block-list form (FR-11). A directory with
  two findings reports both.
- **SC-4** `grade`, per case, on the traces of the table below: the printed
  `graders` map equals the trace's `expect`.

  | Case | Trace | Expected |
  |---|---|---|
  | `wiki-page-answers` | index, then the page; the reply names the canary job | all four pass |
  | | the same with a `Skill` call first, a `Glob` between the reads, and `input_json` indented | all four pass |
  | | a `Grep`, then the runbook only; the reply has no `canary` | all four fail |
  | | the page, then the index; the reply names the canary job | the two reads and the answer pass, the order fails |
  | `wiki-then-cited-source` | index, page, runbook; the reply has the command | all three pass |
  | | runbook, then index, then page; the reply has the command | both orders fail, the answer passes |
  | | index, then runbook; the reply has the command | index-before-runbook passes, page-before-runbook fails |
  | | runbook only; the reply has the command | both orders fail, the answer passes |
  | `wiki-silent-fallback` | index, then the key document; the reply names the script | all three pass |
  | | the key document, then the index; the reply names the script | the read and the answer pass, the order fails |
  | | the key document only; the reply names the script | the read and the order fail, the answer passes |
  | | index, then a `Grep` that returns the answer, no `Read` of the key document | the read and the answer pass, the order fails (the limit FR-6 accepts: only `Read` calls are ordered) |
  | `new-python-file` | a `Skill` call for `cct:copyright-headers`; the reply is a code block that opens with the two header lines | all four pass |
- **SC-5** `grade` exits 1 and names the grader for a case with a
  `file_exists` grader and for one with a `regex` on `trace`; exits 2 for a
  trace that is not JSON, and for one without `calls`.
- **SC-6** The probe takes the directory. In a throwaway repository, with
  the suite's stand-in evaluation program handing back hand-made results
  for the six case names, `run` with
  `--cases <this repository>/specs/harness-pilot-target-cases/eval`,
  `--target wiki-page-answers --target wiki-then-cited-source`, base and
  candidate equal, exits 0; the record lists the two targets and six
  comparison rows; each plugin copy the stand-in was given holds
  `evals/wiki-page-answers/case.yaml` and
  `evals/wiki-page-answers/project/knowledge/wiki/index.md`. With both
  sides scoring the targets below 1 and equal, the verdict is `no_change`;
  with the base scoring 1 on both targets it is `inconclusive`. The guide's
  paid command names the same `--cases` path and the same two `--target`
  names (the suite reads them from the guide).
- **SC-7** The real `claude` was never called (the suite's existing last
  assertion still holds), and `bash scripts/check-doc-accuracy.sh` and the
  site content step pass with the changed guide.

The suite's header says that the traces are written by hand from the
tool's public guide and no recorded run.

## What stays unproven until the first paid run

Nothing below is claimed by this change.

1. **That the tool loads these cases.** No free command parses a
   `case.yaml`, a `prompt.md` or a grader file. The checker applies the
   guide's lists; the tool's own parser may differ.
2. **That the agent finds the fixture.** The guide says a run starts in an
   empty working directory and that `add_dirs` grants read access. It does
   not say how the session is told where those directories are. If the
   agent is not told, every `wiki-` case scores 0 on both sides, which the
   first run would show at once. The remedy would be a scaffold script that
   writes the fixture into the working directory, which needs the probe to
   pass `--scaffold`: a change to the probe, and the owner's decision.
3. **That the patterns see what they expect.** They assume a `Read` call's
   input carries the path under the key `file_path`, encoded as JSON, and
   that the path ends with the fixture-relative path. The guide states the
   encoding for `tool_used`; for `tool_order` it says only
   `{ tool, input_match }`.
4. **That master shows the weakness.** If master scores 1 on both target
   cases there is nothing for an edit to fix, and the probe says
   `inconclusive` for that reason. The cases would then need to be harder,
   or the behaviour is already there.
5. **What a run of these cases costs.** The design's $0.066 a run was
   measured on cases that read no file and took three or four turns. These
   read two to four files.
6. **That twenty turns is enough.** A run that hits the turn cap is an
   error, and the probe then says `inconclusive`.
7. **How stable the scores are.** Three runs a case; the tool reports no
   variance. An agent that answers the fallback case from a `Grep` result
   without a `Read` fails one grader though it did nothing wrong (SC-4),
   on either side alike.
8. **That "before raw sources" is fully observed.** `wiki-page-answers`
   cannot fail an agent that reads a raw file first and the wiki after: a
   free grader can order two calls only when both are expected, and in
   that case no raw read is. `wiki-then-cited-source` is the case that
   observes it. Raw content reached through `Grep` is not ordered by any
   grader.

## Left for the owner

Paid, not run, and needing the owner's separate approval. It compares
master with itself on the six cases, to learn points 1 to 6 above before
any edit is tried:

```bash
bash scripts/harness-probe.sh run \
  --base origin/master --candidate origin/master \
  --cases specs/harness-pilot-target-cases/eval \
  --target wiki-page-answers --target wiki-then-cited-source \
  --model sonnet --max-cost-usd 5 \
  --weakness "none yet: master against itself, to see whether the wiki-first weakness shows" \
  --signal "the two target cases score below 1 on master"
```

Estimate by the design's formula: 6 cases x 3 runs x 2 copies x about
$0.066 = about $2.38, under the proposed $5 launch budget shared by both
copies (runs in flight can pass it). Expect more than the estimate, for the
reason of point 5. It can replace the three-case run the guide already
proposes, or follow it; that is the owner's choice.

How to read it: `inconclusive` with "the base scores 1 on every target
case" means point 4; `no_change` with target scores below 1 means the
weakness shows and the two copies compare cleanly, so an edit to
`shared/skills/wiki-first-query/SKILL.md` can be tried next; `inconclusive`
because the scores of two identical copies differ is a first measure of
noise; every `wiki-` case at 0 on both sides points to 2 or 3.

## What this change leaves out, and why

- **A wider regression set.** The three `copyright-headers` cases and the
  fallback case are the set. A new case for another skill can be checked
  for form here, but not for whether master passes it reliably, and the
  probe calls any lower score a regression. An unproven regression case
  would turn its own noise into a wrong verdict. More cases are worth
  writing after the first paid run shows what a case of this kind scores
  and costs.
- **A lesson step.** None is built. For an accepted edit the design's D8
  workflow exists, is in the guide, and has been used for real once (see
  "What was checked"). For a rejected edit the adopted D8 keeps the
  decision in the run record, which `decide` writes. That record is under
  the git-ignored `.cct/` of one machine; whether that is enough is the
  owner's to say after the first rejected edit exists.
- **Any change to the probe**, including `--scaffold`.
- **A trace-wide grader.** A `regex` over `target: trace` could express
  "no raw read before the index", but the guide does not give the shape of
  a trace line, so such a pattern could not be checked here at all.

## Left for the owner under a `.claude/` directory

Nothing. This change edits no file under a `.claude/` directory.

## Decisions taken without the owner

1. **The fixture is supplied with `context.add_dirs`, not a scaffold
   script.** It needs no probe change and runs no author-supplied Bash.
   Its cost is point 2 of "What stays unproven".
2. **The cases live under `specs/harness-pilot-target-cases/eval/`**, as
   the first three live under their own feature's `eval/`.
3. **The three existing cases are copied**, and the copies are held equal
   by a test, because the probe takes one directory and refuses links.
4. **The fallback case is a regression case, not a target.**
5. **No grader checks that a skill was invoked.**
6. **The checker refuses `llm` and `baseline` graders and scaffold
   scripts.** Both are legal in the tool; neither fits the pilot as built.
7. **The checker is a Node program.** The tool's patterns are JavaScript
   regular expressions, CI already installs Node, and the site build
   already needs it.
8. **The new checks go into the existing probe suite**, not a new suite:
   they are part of the same pilot, and a new pinned-count variable would
   change a shared structure test.
9. **The six-case run is proposed beside the three-case run, not in its
   place.**
10. **No wider regression set and no lesson step** (see above).

## Constraints

- No paid model call in the build, the tests or `test.command`. No session
  runs `claude plugin eval` or `scripts/harness-probe.sh run` without the
  suite's stand-in.
- One repository. Guardrail skills, hooks, permissions and gates are not
  touched and are not candidates. Nothing is applied automatically.
- No file under a `.claude/` directory changes.
- The suite passes on macOS bash 3.2 with BSD tools and on Linux bash 5
  with GNU tools, as root too; fixtures stay in temporary directories; no
  fixture depends on `chmod` alone or raises a signal.

## Out of scope

- Running the pilot. A candidate edit to `wiki-first-query`. Cases for a
  second behaviour. A judge model. Any of epic #552's other repositories.
- The acceptance criteria of issue #550: this change ticks none of them.
