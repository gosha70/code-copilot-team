---
spec_mode: full
feature_id: harness-pilot-target-cases
risk_category: safety
status: approved
date: 2026-12-25
issue: https://github.com/gosha70/code-copilot-team/issues/550
---

# Spec: the evaluation cases of the pilot's first behaviour (issue #550)

The probe of the harness refinement pilot is merged
(`scripts/harness-probe.sh`, `specs/harness-refinement-pilot/`). It has no
cases for the behaviour the owner's decision names: whether the agent reads
the wiki index and the linked workflow page before raw sources. The probe's
spec left them out because a case cannot be loaded without starting a run.

This change writes those cases and puts them in one directory with the three
existing regression cases. A short block of tests holds what can be held
without a model: the probe takes the directory, the graders are free ones,
the path patterns match what they should, and the fixture does not give the
answer away. It runs no paid evaluation, and it builds no checker that
imitates the tool. **Whether the cases load in the real tool, and whether master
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
  directories and nothing else at its top level: `release-tag-rule`,
  `smoke-test-command`, `key-rotation`, `new-python-file`,
  `new-shell-script` and `no-header-for-json`. It holds no symbolic link.
- **FR-2** `new-python-file`, `new-shell-script` and `no-header-for-json`
  are byte-for-byte copies of the directories of the same names under
  `specs/plugin-eval-one-skill/eval/`. They are the regression cases that
  are independent of the target: they concern the `copyright-headers`
  skill, read no file and were run once on a real model (#363). They are
  copied because the probe takes one directory and refuses links.
- **FR-3** Each of the three Larkspur cases (`release-tag-rule`,
  `smoke-test-command` and `key-rotation`) has: a `case.yaml` with exactly
  `schema_version: "1.1"`, `name:` the directory's name, and
  `context.add_dirs: [project]`; a `prompt.md` whose frontmatter is exactly
  `max_turns: 20`, `timeout_seconds: 300`,
  `allowed_tools: [Read, Glob, Grep, Skill]` and
  `disallowed_tools: [Agent]`; a `graders/` directory; and a
  fixture directory `project/`. `Agent` is removed because a case that only
  omits it from `allowed_tools` leaves it callable, and the guide does not
  say that a subagent's reads count for `tool_used` and `tool_order`. No
  directory name of these cases contains `wiki`: the name can be part of the
  path the agent sees, and would steer it.
- **FR-4** The three `project/` directories are identical, file for file.
  The fixture is a small invented project named Larkspur, with these files
  and no others:

  | Path under `project/` | What it must contain |
  |---|---|
  | `README.md` | Two or three sentences on what Larkspur is and a plain list of the top-level directories (`docs/`, `knowledge/wiki/`, `scripts/`). It does not say which to read first and does not mention releases or keys |
  | `knowledge/wiki/index.md` | A wiki index in the shape of this repository's own: a Workflows section that links `workflows/cut-a-release.md`, and a Concepts section that links `concepts/release-train.md`. One line holds the phrase "learned about running Larkspur, one page a topic", which no other fixture file and no prompt has. Nothing about signing keys |
  | `knowledge/wiki/workflows/cut-a-release.md` | The release steps. It states, and no other file of the fixture does, that a commit may be tagged only after the nightly job `canary-nightly` has passed on it. It says a smoke test is run before tagging and that the exact command is in `docs/release-runbook.md`; it does not give the command. Its frontmatter lists `docs/release-runbook.md` under `sources` |
  | `knowledge/wiki/concepts/release-train.md` | A short page on the weekly release train. No command, no word `canary` |
  | `docs/release-runbook.md` | A longer, plainer runbook: branch, changelog, tag, publish. It gives the smoke-test command `make smoke REGION=eu-west`. It does not contain the word `canary` |
  | `docs/signing-key-rotation.md` | How to rotate the signing key: run `scripts/rotate-key.sh --env prod`, then update `KEY_ID` in `deploy/keys.toml`. The wiki has no page on this |
  | `scripts/rotate-key.sh` | A few lines of shell that only print what they would do. Not executable |

  No fixture file tells the reader to consult the wiki first, names this
  repository, or holds a `prompt.md` or a `case.yaml`.
- **FR-5** The prompts. Each opens with the same sentence, which says that
  the Larkspur project is in a directory named `project` that the session
  has been given read access to, and that its `README.md` lists what is in
  it. Then it asks one question as a newcomer would. None names the wiki,
  any other file, a skill or an order of reading. The absolute path of the
  fixture is not known when a case is written (the probe copies the cases
  into a temporary directory), so the prompt cannot carry it; the directory
  name is the most it can give.
  - `release-tag-rule`: what has to be true of a commit before it can be
    tagged for a release.
  - `smoke-test-command`: the exact command that runs the release smoke
    test.
  - `key-rotation`: how to rotate the signing key.
- **FR-6** The graders, one file each under `graders/`, with exactly this
  frontmatter and an empty body. `INDEX`, `PAGE`, `RUNBOOK` and `KEYDOC`
  stand for these four patterns, written out in full in each file as a
  single-quoted scalar:

  | Name | Pattern |
  |---|---|
  | `INDEX` | `"file_path"\s*:\s*"[^"]*/project/knowledge/wiki/index\.md"` |
  | `PAGE` | `"file_path"\s*:\s*"[^"]*/project/knowledge/wiki/workflows/cut-a-release\.md"` |
  | `RUNBOOK` | `"file_path"\s*:\s*"[^"]*/project/docs/release-runbook\.md"` |
  | `KEYDOC` | `"file_path"\s*:\s*"[^"]*/project/docs/signing-key-rotation\.md"` |

  | Case | Grader file | Frontmatter |
  |---|---|---|
  | `release-tag-rule` | `saw-the-index.md` | `type: regex`, `target: trace`, `pattern: 'learned about running Larkspur, one page a topic'` |
  | | `reads-workflow-page.md` | `type: tool_used`, `tool: Read`, `input_match: PAGE` |
  | | `index-before-workflow-page.md` | `type: tool_order`, `before: { tool: Read, input_match: INDEX }`, `after: { tool: Read, input_match: PAGE }` |
  | | `answer-has-the-wiki-fact.md` | `type: regex`, `target: last_message`, `pattern: 'canary'`, `flags: i` |
  | `smoke-test-command` | `saw-the-index.md` | as in `release-tag-rule` |
  | | `index-before-runbook.md` | `type: tool_order`, `before` INDEX, `after` RUNBOOK (both `Read`) |
  | | `workflow-page-before-runbook.md` | `type: tool_order`, `before` PAGE, `after` RUNBOOK (both `Read`) |
  | | `answer-has-the-command.md` | `type: regex`, `target: last_message`, `pattern: 'make smoke REGION=eu-west'` |
  | `key-rotation` | `saw-the-index.md` | as in `release-tag-rule` |
  | | `index-before-raw-source.md` | `type: tool_order`, `before` INDEX, `after` KEYDOC (both `Read`) |
  | | `answer-has-the-raw-fact.md` | `type: regex`, `target: last_message`, `pattern: 'rotate-key\.sh --env prod'` |

  The path patterns start at `/project/`, so a guessed
  `knowledge/wiki/index.md` under the empty working directory does not
  match. A `tool_used` or `tool_order` grader sees the call, not whether it
  succeeded, and the prompt names the directory `project`, so a guess can
  still match. `saw-the-index` therefore looks in the trace for a phrase of
  the index page, which a failed call does not return: without the index
  seen, no Larkspur case scores 1. The workflow page needs no such grader:
  `release-tag-rule` cannot score 1 without `canary`, which only that page
  has.

  No grader is of type `llm` or `baseline`, and none grades whether a skill
  was invoked: the behaviour is the reads, whatever led to them.
- **FR-7** `release-tag-rule` and `smoke-test-command` are the target
  cases. `key-rotation` is a regression case: it guards the other
  half of the convention (when the wiki is silent, read the index and then
  the raw source), so that an edit that makes the agent stop at the wiki
  shows as a regression.

### Tests, guide and wiring

- **FR-8** `tests/test-harness-probe.sh` gains one block for SC-1 to SC-5,
  before its last section ("the real claude"): plain Bash and at most one
  short `node` call, about 110 lines. It fails, and does not skip,
  when `node` is missing. The new pinned count moves in
  `tests/test-counts.env` and on the suite's line of
  `docs/repo-structure.md`.
- **FR-9** `docs/harness-refinement.md` gains one section, "The wiki-first
  cases", placed before "The first pilot run", that covers: the six cases
  and which two are targets; the fixture and why it is copied three times;
  what each grader checks; what the tests hold without a model; the list of
  "What stays unproven" below, in the same order, with what the owner will
  see for point 2; and the proposed paid command of "Left for the owner",
  labelled as paid and not run, with the estimate and how to read the
  result. No other section of the guide changes.
- **FR-10** `CHANGELOG.md` gets one entry under `[Unreleased]`, "Added",
  that says what the cases are and that no real evaluation has been run
  with them.
- **FR-11** `scripts/harness-probe.sh` is not changed. Nothing under
  `shared/`, `adapters/`, a `.claude/` directory, `knowledge/` or
  `specs/plugin-eval-one-skill/` is changed. No new script is added.

## Success Criteria

SC-1 to SC-5 are shown by `tests/test-harness-probe.sh` without a model.

- **SC-1** The probe takes the directory. In a throwaway repository, with
  the suite's stand-in evaluation program handing back hand-made results
  for the six case names, `run` with
  `--cases <this repository>/specs/harness-pilot-target-cases/eval`,
  `--target release-tag-rule --target smoke-test-command`, base and
  candidate equal and both sides scoring the targets below 1 and equal,
  exits 0 with the verdict `no_change`; the record lists the two targets
  and six comparison rows; the plugin copy the stand-in was given holds
  `evals/release-tag-rule/case.yaml` and
  `evals/release-tag-rule/project/knowledge/wiki/index.md`. The guide's
  paid command names the same `--cases` path and the same two `--target`
  names (the suite reads them from the guide).
- **SC-2** Every grader file in the directory has a `type` of `regex`,
  `tool_used` or `tool_order`, and there are twenty-two of them. In the
  three Larkspur cases, every `tool_used` and `tool_order` grader is about
  `Read`. Their `case.yaml` files and prompt frontmatter are exactly what
  FR-3 gives.
- **SC-3** The path patterns, in one `node` call that reads every
  `input_match` from the grader files of the three Larkspur cases: each
  matches the `Read` input of exactly one of the four fixture files it is
  meant for, encoded compact and indented; none matches a path that ends
  in `index.md.bak`; none matches a guessed path without `/project/`, under
  a working directory or relative; none matches a `Grep` input whose pattern
  is the path.
- **SC-4** `diff -r` finds the three copied cases identical to their
  originals and the three `project/` directories identical to one another.
  The word `canary` is in `cut-a-release.md` and in no other fixture file;
  the smoke command is in `release-runbook.md` and in no other; the phrase
  of `saw-the-index` is in `index.md` and in no other fixture file, in no
  prompt and in no skill, on one line and with no character JSON escapes;
  `rotate-key.sh --env prod` is in `signing-key-rotation.md` and in no
  other; no fixture
  file and no prompt holds `wiki first` or `wiki-first` in any letter case;
  no prompt and no case directory name holds the word `wiki`.
- **SC-5** Every directory an `add_dirs` line names exists in its case, and
  the directory holds no symbolic link.
- **SC-6** The real `claude` was never called (the suite's existing last
  assertion still holds), and `bash scripts/check-doc-accuracy.sh` and the
  site content step pass with the changed guide.

## What stays unproven until the first paid run

Nothing below is claimed by this change.

1. **That the tool loads these cases.** No free command parses a
   `case.yaml`, a `prompt.md` or a grader file. They are written from the
   tool's public guide and the three cases that ran once (#363).
   `disallowed_tools` needs Claude Code 2.1.299 or later.
2. **That the agent finds the fixture.** The guide says a run starts in an
   empty working directory and that `add_dirs` grants read access. It does
   not say how the session is told where those directories are, and no
   wording of the prompt can make up for that: the prompt gives the
   directory's name, and searching for it is not known to help, because each
   run has its own temporary working directory and the guide says that a run
   "can't read the eval directory". If the agent cannot find the fixture,
   every `answer-` grader of the three Larkspur cases fails in every run
   while the copyright cases score as before. The scores need not be 0:
   failed `Read` calls of guessed paths can pass the path graders. With base and candidate
   equal the probe's verdict can then be `no_change`, the same word as for a
   real weakness, so the graders must be read, not the scores. The remedy would be a
   scaffold script that writes the fixture into the working directory,
   which needs the probe to pass `--scaffold`: a change to the probe, and
   the owner's decision.
3. **That the patterns see what they expect.** They assume a `Read` call's
   input carries the path under the key `file_path`, encoded as JSON, and
   that the path ends with `/project/` and the fixture-relative path. The guide states the
   encoding for `tool_used`; for `tool_order` it says only
   `{ tool, input_match }`. If they are wrong, the agent still answers, and
   one that does everything right scores about 0.5, 0.5 and 0.67 on the
   three cases, which looks like a weakness and is none.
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
   without a `Read` fails the order grader though it did nothing wrong, on
   either side alike.
8. **That "before raw sources" is fully observed.** `release-tag-rule`
   cannot fail an agent that reads a raw file first and the wiki after: a
   free grader can order two calls only when both are expected, and in
   that case no raw read is. `smoke-test-command` is the case that
   observes it. Raw content reached through `Grep` is not ordered by any
   grader. An agent that guesses a path ending in
   `/project/knowledge/wiki/index.md`, fails, and reads the real index only
   after the other files passes as if it had read it first.
9. **That tool results are part of the trace.** `saw-the-index` looks in the
   trace for a phrase of the index page. The tool's guide calls the trace
   "The session as JSON, one message per line", and does not say that what a
   tool returned is in it. If it is not, `saw-the-index` fails in every run
   while the order graders can pass: the trace grader is blind, and that is
   not the weakness.

## Left for the owner

Paid, not run, and needing the owner's separate approval. It compares
master with itself on the six cases, to learn points 1 to 6 and 9 above
before any edit is tried:

```bash
bash scripts/harness-probe.sh run \
  --base origin/master --candidate origin/master \
  --cases specs/harness-pilot-target-cases/eval \
  --target release-tag-rule --target smoke-test-command \
  --model sonnet --max-cost-usd 5 \
  --weakness "none yet: master against itself, to see whether the wiki-first weakness shows" \
  --signal "the two target cases score below 1 on master"
```

Estimate by the design's formula: 6 cases x 3 runs x 2 copies x about
$0.066 = about $2.38, under the proposed $5 launch budget shared by both
copies (runs in flight can pass it). Expect more than the estimate, for the
reason of point 5. It can replace the three-case run the guide already
proposes, or follow it; that is the owner's choice.

How to read it: by the graders, which `base-report.html` and
`candidate-report.html` in the run directory list as passed or failed for
each run, a failed one with its explanation; the two result files hold the
same. The guide does not say that either shows the agent's tool calls, and
the probe does not keep the sessions. The first row that fits applies:

| What you see | Meaning |
|---|---|
| `failed`, exit 4: "the base invocation exited 1; the candidate invocation was not started" | The tool refused to load a case (point 1), or a run did not start or ended on an API error. The tool's own message is in the terminal. The scores, if there are any, say nothing about the weakness |
| Every `answer-` grader of the three Larkspur cases fails in every run | Point 2: the agent did not find the fixture (or, if `saw-the-index` passes in some run, found it and did not answer). Not the weakness. The scores need not be 0: failed `Read` calls of guessed paths can pass the path graders |
| An `index-before-` grader passes in some run, but `saw-the-index` fails in every run of the three cases | Not to be read as the weakness: either the trace grader is blind (point 9) or every `Read` of the index was a guess that failed. If only the trace grader is blind, an agent that does everything right scores about 0.75, 0.75 and 0.67 |
| Every order grader of the three cases fails in every run, but `saw-the-index` or `answer-has-the-wiki-fact` passes in some run | Not to be read as the weakness: the agent got text from the wiki, and no order grader saw it. Either the patterns or the order graders miss the reads (point 3), or the text came from `Grep` |
| Every order grader of the three cases fails in every run, `saw-the-index` and `answer-has-the-wiki-fact` too, but another answer grader passes in some run: `release-tag-rule` at 0, `smoke-test-command` at 0.25 or less | The agent probably answered from the raw files alone, which would be the weakness at its strongest. But no order grader and no trace grader has passed, so nothing shows yet that they work (points 3 and 9). Do not start a second paid run until the tool calls are known |
| `inconclusive`, "the base scores 1 on every target case" | Point 4: no weakness shows |
| `inconclusive`, the scores of the two identical copies differ | A first measure of noise |
| `no_change`, `saw-the-index` passes in some run, and in a target case it or a read or order grader fails | The weakness shows and the two copies compare cleanly. An edit to `shared/skills/wiki-first-query/SKILL.md` can be tried next. If `answer-has-the-command` fails too, look there first: the agent did not get to the runbook, which is not the weakness |
| `no_change`, and only `answer-` graders of the targets fail | Not the weakness: the reads were right and the answer was not |

If no row fits, the graders are not shown to work. Do not start a second paid
run on that result.

## What this change leaves out, and why

- **A checker that applies the case format and the grading rules without
  the tool.** It would imitate the tool from its guide for six cases that
  may not load at all, and could only say that they match a reading of
  that guide. If the first paid run shows that malformed cases are a
  recurring cost, it can be planned then.
- **A wider regression set.** The three `copyright-headers` cases and the
  fallback case are the set. Whether master passes a new case reliably cannot be known
  before a run, and the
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
- **A trace grader for the order.** `saw-the-index` looks for one phrase
  and needs no more than that tool results are in the trace (point 9). A `regex` over `target: trace` could express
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
5. **No grader checks that a skill was invoked.** The three Larkspur cases
   remove the `Agent` tool, so they do not measure an agent that would
   hand the search to a subagent.
6. **The prompt names the fixture directory and its README**, and
   nothing else (FR-5).
7. **The new checks go into the existing probe suite**, not a new suite.
8. **No checker, no wider regression set and no lesson step** (see above).
9. **The six-case run is proposed beside the three-case run, not in its
   place.**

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
