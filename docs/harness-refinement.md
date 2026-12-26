# Harness refinement pilot

The probe of the one-candidate harness refinement pilot: `scripts/harness-probe.sh` builds the Claude Code plugin from master and from one candidate edit to a skill, runs the same evaluation cases on both with `claude plugin eval`, and reports what changed, what got worse and what it cost, under a launch budget you pass.

## What the pilot is, and what it is not

The pilot asks one question about one edit: does this change to a workflow
or tool-guidance skill fix the weakness it targets without making anything
else worse? A person writes the edit as a commit. The probe builds two
plugin copies, one from the base commit and one from the candidate, in a
temporary directory, evaluates both on the same cases, and writes a record
and a report. A person reads the report and decides. An accepted edit lands
only as a pull request a person opens.

It is not an editor that proposes edits, a judge model, a schedule or an
automatic apply step. Nothing starts the probe but a person: no hook,
schedule or workflow calls it, and it has no on/off setting. It runs one
candidate at a time, and it never writes to a branch, to `adapters/`, to
`shared/` or to an installed harness.

The design is in `specs/harness-refinement-loop/` (Option 1, adopted with
the defaults D1 to D11), and this build's requirements are in
`specs/harness-refinement-pilot/spec.md`. Issue #550 stays open.

**No real evaluation has been run with the probe.** Its tests use a
stand-in for the `claude` program. The first real run is the owner's, and
it is written down below under "The first pilot run".

## What a candidate may edit

A candidate is a commit. Every path that differs between the base and the
candidate must pass all of these, or the candidate is refused:

1. It is modified: not added, not deleted. A rename is a delete and an
   add, so it is refused too.
2. It is an ordinary file, mode `100644`, in both commits. A symbolic link,
   a submodule and an executable bit are refused.
3. Its whole path is `shared/skills/<name>/SKILL.md`. Other files in a
   skill's directory are refused.
4. `<name>` is not a guardrail skill: `safety`, `origin-confirmation`,
   `copilot-conventions` and `coding-standards` are never editable.
5. It is not a whole-file rewrite: the edit removes at most half of the
   base file's lines.

The base must be an ancestor of the candidate; otherwise rebase the
candidate.

**Run the probe from a checkout of master, not of the candidate's branch.**
The rules are those of the script you start, wherever it comes from. The
script is outside the allowed files, so with master's copy a candidate that
changes it is refused. With the candidate's branch checked out, you would
start the candidate's own copy. The probe refuses when the copy you started
is the candidate's and differs from the base's, which catches a branch that
loosens a rule, but not one that also takes this test out of the script.

The skills that describe gates, such as `review-loop`, `phase-workflow`,
`auto-build-loop` and `provider-collaboration-protocol`, are editable by a
candidate. Every guardrail diff is still read by a person, in the pull
request.

## The three subcommands

Every subcommand prints its options with `--help`. Exit codes: 0 success,
2 usage error, 3 refused, 4 the run did not complete, or `decide` could not
write the record. The answer is the same from any directory of the
repository.

### `check`

```bash
bash scripts/harness-probe.sh check --candidate my-skill-edit
```

Says whether the candidate edits only allowed files, naming every offending
path with its reason. It writes no file and starts nothing. `--base <ref>`
defaults to `master`. A candidate identical to the base passes: a run of it
compares the base with itself.

### `run`

```bash
bash scripts/harness-probe.sh run \
  --candidate my-skill-edit \
  --cases path/to/eval-cases \
  --target the-case-that-shows-the-weakness \
  --model sonnet --max-cost-usd 5 \
  --weakness "what the edit is meant to fix" \
  --signal "what would show it worked"
```

This command starts the real `claude plugin eval` and spends money. The
probe's tests run it only with a stand-in program.

What it does:

1. Checks the candidate as `check` does, and checks the cases directory:
   it must exist, hold at least one case (a directory with a `prompt.md` or
   a `case.yaml`) and contain no symbolic link. Each `--target` must name
   one of its cases; every other case is a regression case. A refused
   candidate or input stops here, with a record, before anything is built.
2. Makes one work directory with `mktemp -d` and, for the base and then the
   candidate, exports the commit's tree with `git archive`, runs that
   tree's own `scripts/generate.sh`, and copies the generated plugin out
   with the cases inside it as `evals/`. No worktree is made and nothing in
   the repository's `.git` is written. An export that fails stops the run
   before anything is generated or evaluated, with a record that names the
   side, the step and its exit status.
3. Compares the two plugin copies. They must differ in exactly the
   `skills/<name>/SKILL.md` files of the edited skills; otherwise the run
   stops before anything is evaluated.
4. Runs `claude plugin eval` once on the base copy, then once on the
   candidate copy, with `--ablation none`, `--concurrency 1`,
   `--no-publish`, `--trust-plugin` and `--threshold 0`, and `--runs`
   (default 3).
5. Writes the record and the report, and removes the work directory, also
   when the run fails, when the reader of its output goes away, and on
   Ctrl-C, a hangup or a termination signal. An interrupted run is `failed`,
   and its record keeps the cost the cut-off invocation reported, if it
   wrote a result. A signal sent to the probe alone takes effect when the
   invocation in flight ends; the next one is not started.

`--run-id <id>` names the run directory; the default is the UTC time and
the short candidate id. An existing run directory is refused: a record is
never overwritten.

### `decide`

```bash
bash scripts/harness-probe.sh decide <run-id> \
  --decision accepted --by "your name" --reason "why" \
  --pr <pull-request-url>
```

Writes the decision, who made it, the reason, the pull request if given and
the time into the run's `record.json`, and adds them to its `report.md`.
`rejected` is accepted for any run. `accepted` is refused unless the run is
complete with the verdict `improved`. A run that already has a decision is
refused, so a decision is never replaced. `decide` changes no file but
those two.

## The launch budget

`--max-cost-usd` is required and is read from the command line only, never
from the environment, a file, the cases or either commit. It is shared by
both sides: the base invocation is given the whole budget, and the
candidate invocation is given the budget minus what the base reported
spending, rounded down to the micro-dollar so the two never add up to more
than the budget. No invocation is given more than the budget you passed, none is
repeated, and a run starts at most two.

It is a launch budget, not a limit on spend. `claude plugin eval` checks it
before each run starts, so runs already in flight can pass it. When the two
invocations together spend more than the budget, the record and the report
say so and by how much. When an invocation's cost is not known (it was
interrupted before it wrote a result, for example), the report gives the total as "at least"
the part that is known.

The candidate invocation is not started when the base invocation exited
non-zero, wrote no readable result, reported a partial result, reported no
cost, or spent the whole budget. The run is then `partial` (the tool exited
2 or reported a partial result, or the budget is used up) or `failed`
(anything else), and its verdict is `inconclusive`.

## Reading the report

The report is `report.md` in the run directory. It starts with the verdict
and the status, then lists the commits, the changed files, the weakness and
signal, the cases, what each invocation was given and spent, and a table
with each case's score under the base and the candidate, their difference
and the number of runs without an error on each side (the counted runs:
those whose `error` is null). A score is the tool's mean over all of the
case's runs, not over the counted ones only. When every case in the table
is a target, the report says that no regression case was run: `improved`
then says nothing about other behaviour.

The verdict is one of:

| Verdict | Meaning |
|---|---|
| `improved` | At least one target case scores higher under the candidate, and no case scores lower |
| `regression` | Some case, target or regression, scores lower under the candidate |
| `no_change` | No case scores lower and no target case scores higher |
| `inconclusive` | The comparison cannot be read; the report lists every reason |

`inconclusive` is given, with each reason, when the run is not complete;
when a result is not in the documented shape (`schemaVersion` is not 1, or
one of the fields the comparison reads is missing or of the wrong type);
when the two results do not have the same case names; when a target is not
among the results' case names (a case file can set another name); when a
case has fewer than three counted runs on either side; when any run of a
case ended with an error on either side, because the score is a mean over
that run too; when the cost
ceiling skipped the judge graders of any run of a case on either side, so
that the case's score is not comparable; when the base scores 1 on every
target case, so there is no observed weakness to fix; and when the candidate
is identical to the base and some case's scores differ, which is noise
between two identical copies. A partial or failed run is never anything but
`inconclusive`.

The comparison reads only these fields of the tool's result:
`schemaVersion`, `partial`, `partialReason`, `costUsd`, `claudeVersion`,
and per case `name`, `aggregates.score` and the entries of `arms.with` with
their `error` and `skippedPaidGraders` (which may be absent). They follow
the tool's public guide ("Test plugins with evals" on code.claude.com); no
recorded result of a real run exists in this repository, so the first real
run is where the reading is checked.

## The record

Every run that gets past argument parsing writes
`.cct/harness-refinement/<run-id>/` under the repository root, a refused
candidate and a partial or failed run included. `.cct/` is git-ignored. The
directory holds:

- `record.json`: the run id and time; the base and candidate refs and
  commit ids; the changed files; the weakness and signal; the target cases;
  the cases directory and a digest of its content; the model, runs and
  budget; each invocation's side, budget, exit code, cost and partial
  status; the total spent and whether it passed the budget; the status
  (`complete`, `partial`, `failed` or `refused`) and the refusal reasons;
  the comparison; the CLI version the results report; and the decision,
  null until `decide` runs.
- `report.md`: the same in words and one table.
- `candidate.diff`: the diff of the two commits.
- `base-result.json`, `candidate-result.json`, `base-report.html` and
  `candidate-report.html`, when the tool wrote them.

`record.json` is this script's own file. It is not the patch schema of
epic #552 and is not offered as one.

The record of a rejected edit stays on the machine that ran it. For an
accepted edit, attach `report.md` to its pull request.

## How an accepted edit lands

1. Run `decide` with `--decision accepted` on a complete run whose verdict
   is `improved`.
2. Open a pull request with the edit to `shared/skills/<name>/SKILL.md` and
   the output of `scripts/generate.sh` (the regenerated adapters), with
   `report.md` attached and the run id in the description. A person reviews
   it as any other change; a guardrail diff is always read by a person.
3. After it merges, write the lesson as the design's D8 workflow says (in
   `specs/harness-refinement-loop/spec.md`): an accepted-edit record whose
   `harness_file.sha` is the commit that landed the edit on master, drafted
   into a wiki page with
   `./scripts/wiki propose --harness-edit <record.json>`, linted, and
   promoted by its reviewer.

## Limits

- The two sides are whole plugin copies. Everything but the edited skill is
  the same on both, but a score belongs to the whole copy.
- Three runs a case is a signal, not a measurement.
- The tool reports no variance, so a small difference can be noise.
- The replies are not kept: only the scores, the costs and the tool's own
  report files.
- The probe proves only that it writes nowhere but the work directory and
  the run directory. The isolation of the evaluation itself is the tool's.

## The wiki-first cases

`specs/harness-pilot-target-cases/eval/` holds the cases for the first
behaviour the pilot targets: whether the agent reads the wiki index and the
linked workflow page before raw sources. **No real evaluation has been run
with them**, and nothing here says that they load in the tool or that master
shows the weakness.

| Case | Role | What it asks |
|---|---|---|
| `release-tag-rule` | target | What has to be true of a commit before it can be tagged. Only the workflow page says |
| `smoke-test-command` | target | The exact smoke-test command. The workflow page names the runbook that holds it |
| `key-rotation` | regression | How to rotate the signing key. The wiki has no page on it, so the index and then the raw document is right |
| `new-python-file`, `new-shell-script`, `no-header-for-json` | regression | The `copyright-headers` cases of `specs/plugin-eval-one-skill/eval/`, copied unchanged. They read no file |

### The fixture

The first three cases, the Larkspur cases, ask about Larkspur, an invented
project in the case's `project/` directory: a README, a wiki index with one
workflow page and one concept page, a release runbook, a key-rotation
document and a small script. No file in it says to consult the wiki first, and no prompt mentions
the wiki, nor does a case's directory name, which can be part of the path the
agent sees. Each case grants the session read access to its `project/` with
`context.add_dirs` in `case.yaml`, and removes the `Agent` tool with
`disallowed_tools` in `prompt.md`: the tool's guide does not say that a
subagent's reads count for the graders.

The fixture is there three times, file for file the same, because the probe
takes one flat directory of cases and refuses symbolic links, so cases
cannot share one copy. The copyright cases are copied for the same reason.
A change to one copy has to be made in all of them.

### What the graders check

Every grader is a free one; none asks a model.

- `release-tag-rule`: the agent saw the index, read the workflow page,
  called for the index before that page, and its answer names the nightly
  job that only the workflow page mentions.
- `smoke-test-command`: the agent saw the index, called for the index and
  for the workflow page before the runbook, and its answer has the exact
  command.
- `key-rotation`: the agent saw the index, called for it before the
  key-rotation document, and its answer has the command to run.

The reads are `Read` calls, matched by the end of their path from `/project/`
on. Such a grader sees the call and not whether it succeeded, so a guessed
path that does not exist can pass it. `saw-the-index` closes that gap: it
looks in the session's trace for a phrase that only the index page has. The
workflow page needs no such grader, because the answer to `release-tag-rule`
is in that page alone. No grader of
these three cases looks at whether a skill was invoked: the behaviour is the
reads, whatever led to them.

### What the tests hold without a model

`tests/test-harness-probe.sh` checks that the probe takes the directory and
the options of the command below, with a stand-in for `claude`; that the
Larkspur cases have the settings above; that every grader is of a free type,
and every read and order grader is about `Read`; that each path pattern
matches a `Read` of its own file, and neither one of another fixture file
nor of a guessed path outside `project/`; that the copies are identical to
their originals and to one another; that the phrase of `saw-the-index` and
the answer to each target case are in one fixture file only; and that every
directory a case grants exists. They do not load a case in the tool, because
the tool has no free way to do that.

### What stays unproven until the first paid run

1. **That the tool loads these cases.** They are written from the tool's
   public guide and the three cases that ran once (#363).
   `disallowed_tools` needs Claude Code 2.1.299 or later.
2. **That the agent finds the fixture.** The tool's guide says a run starts
   in an empty working directory and that `add_dirs` grants read access, but
   not how the session is told where those directories are. The prompt can
   give only the directory's name, and searching for that name is not known
   to help: each run has its own temporary working directory, and the guide
   says that a run cannot read the eval directory. If the agent cannot find
   the fixture, you will see every `answer-` grader of the three Larkspur
   cases failing in every run while the copyright cases score as before. The
   probe's verdict can then be `no_change`, the same word as for a real
   weakness, and the scores need not be 0, so go by the graders (see "How to
   read the result"). The remedy would be a scaffold
   script, which needs a change to the probe and is the owner's decision.
3. **That the patterns see what they expect.** They assume that a `Read`
   call's input carries the path under `file_path`, encoded as JSON, and
   that the path ends with `/project/` and the path inside the fixture. If
   they are wrong, the agent still answers, and an agent that does everything
   right scores about 0.5, 0.5 and 0.67: it looks like a weakness and is
   none.
4. **That master shows the weakness.** If master scores 1 on both targets,
   there is nothing for an edit to fix and the verdict is `inconclusive` for
   that reason.
5. **What a run of these cases costs.** The $0.066 a run below was measured
   on cases that read no file; these read two to four.
6. **That twenty turns is enough.** A run that hits the turn cap is an
   error, and the verdict is then `inconclusive`.
7. **How stable the scores are.** There are three runs a case, and the tool
   reports no variance. An agent that answers the fallback case from a
   `Grep` result without a `Read` fails the order grader though it did nothing
   wrong, on either side alike.
8. **That "before raw sources" is fully observed.** `release-tag-rule`
   cannot fail an agent that reads a raw file first and the wiki after;
   `smoke-test-command` is the case that observes the order. Raw content
   reached through `Grep` is not ordered by any grader. An agent that guesses
   a path ending in `/project/knowledge/wiki/index.md`, fails, and reads the
   real index only after the other files passes as if it had read it first.
9. **That tool results are part of the trace.** `saw-the-index` looks in the
   trace for a phrase of the index page. The tool's guide calls the trace
   "The session as JSON, one message per line", and does not say that what a
   tool returned is in it. If it is not, `saw-the-index` fails in every run
   while the order graders can pass: the trace grader is blind, and that is
   not the weakness.

### The proposed run

**This command is paid and has not been run.** It is the owner's step and
needs the owner's separate approval. It compares master with itself on the
six cases, to learn points 1 to 6 and 9 before any edit is tried:

```bash
bash scripts/harness-probe.sh run \
  --base origin/master --candidate origin/master \
  --cases specs/harness-pilot-target-cases/eval \
  --target release-tag-rule --target smoke-test-command \
  --model sonnet --max-cost-usd 5 \
  --weakness "none yet: master against itself, to see whether the wiki-first weakness shows" \
  --signal "the two target cases score below 1 on master"
```

Estimated cost: 6 cases x 3 runs x 2 copies x about $0.066, about $2.38.
Expect more than that, for the reason of point 5. The $5 is a launch budget
shared by both copies; runs in flight can pass it. This run can replace the
three-case run under "The first pilot run" or follow it; that is the owner's
choice.

#### How to read the result

Go by the graders, not by the scores or the verdict alone. Open
`base-report.html` and `candidate-report.html` in the run directory
(`.cct/harness-refinement/<run-id>/`): for each run of a case they list
every grader as passed or failed, a failed one with its explanation. The
two result files there, `base-result.json` and `candidate-result.json`,
hold the same per run. The tool's guide does not say that either shows the
agent's tool calls, and the probe does not keep the sessions; if the
explanations do not settle what was called, this run cannot settle it.

Read the table from the top; the first row that fits applies.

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

## The first pilot run

**This command is paid and has not been run.** It is the owner's step and
needs the owner's separate approval. It compares master with itself on the
three existing cases, to find out whether two copies compare cleanly and
what a comparison costs:

```bash
bash scripts/harness-probe.sh run \
  --base origin/master --candidate origin/master \
  --cases specs/plugin-eval-one-skill/eval \
  --target new-python-file --target new-shell-script \
  --model sonnet --max-cost-usd 5 \
  --weakness "none: master against itself" \
  --signal "both copies score the same on every case"
```

Estimated cost: 3 cases x 3 runs x 2 copies x about $0.066, about $1.19.
That is the design's estimate from the one measured run of #363 (plugin
1.1.0, CLI 2.1.278); the plugin is 2.2.0 now, so expect it to differ. The
launch budget of $5 is the one #363 used; runs in flight can pass it.

What to look for:

1. The tool accepts the flags of step 4 above together and exits 0.
   `--ablation none` with `--json`, `--report` and `--output-dir` in one
   invocation has not been run here.
2. The results have the fields the comparison reads. If they do not, the
   report says `inconclusive` with "not in the documented shape", and the
   reader has to be corrected against the real file. Keep both result
   files: they would be the first recorded ones.
3. The scores of the two copies. Equal on every case gives `no_change`; any
   difference is a first measure of the noise between two identical copies
   and gives `inconclusive`.
4. How a `tool_used: Skill` grader counts under `--ablation none`. Under the
   tool's default mode it is an indicator outside the score; the help text
   does not say what it is with one arm.
5. The actual cost against the estimate, and that the candidate invocation
   was given the budget minus the base's spend.
6. That the evaluation left nothing behind: `git status` shows only
   `.cct/`, and nothing under `~/.claude` changed.
