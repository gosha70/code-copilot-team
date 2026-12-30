# Compare CCT with a plain agent on your own work

A guide for an engineering lead who wants to see, on a few pieces of the team's own work, what Code Copilot Team (CCT) adds and what it costs. Everything runs on your machines, and nothing is sent to this project.

Our own [small run](saas-delivery-benchmark.md) used small, finished tasks and could not separate the two. Your comparison is more useful if you do not repeat that: choose work that is hard enough for the plain agent to miss something.

## 1. What it is, and how long it takes

You give the same task to two agents, each starting from the same commit:

- **a plain agent**, one session with the brief;
- **the same agent with CCT**: a plan session, the build by phases, tests, and a review by a second model.

Then you grade both results with checks that neither agent has seen.

In our run an attempt of the plain agent took 2 to 4 minutes and one with CCT 6 to 33 minutes, on small tasks. Larger work takes longer. **Most of the effort is yours:** writing the briefs and the checks. We have not measured how long that takes a team.

Is CCT meant for you at all? It fits teams that want to work from an approved spec and plan. If you do not, the comparison will mostly show you the extra time.

## 2. Choose three to five pieces of work

- **Use real work that you are allowed to use.** The code goes to the model providers you configure, see section 5.
- **Take work of the usual size, and at least one large or risky piece.** If the plain agent solves everything, you learn only what CCT costs.
- **Write one brief for each**, with numbered requirements, the same for both agents.
- **Write the checks before any agent starts.** Every check belongs to one requirement and follows from a sentence of the brief. It should drive the running application from outside.
- **Try the checks first** on a solution you know is right and on two that are wrong. A check that passes a wrong solution tells you nothing.
- **Decide before the run** how many attempts you make and what would convince you. Make at least three attempts for each task and agent. One attempt cannot be told from chance.

Our [seven published briefs](../benchmarks/adapters/saas_delivery/tasks) show the form.

## 3. Run it on your machines

**By hand, for a first look.**

1. Make two clean copies of the project at the same commit, without a remote and without the checks. Agents can read any file that your user can read, so keep the checks on another computer or encrypted until both are finished.
2. Start the plain agent in a separate user account or machine where CCT is not installed. Otherwise CCT's rules are loaded there too.
3. In the other, install CCT as in [Install Options](install.md) and set up the reviewer as in [Auto code review](auto-code-review-setup.md).
4. Give the plain agent the brief. In the CCT copy, first let a plan session write the spec and the plan from the same brief, read and approve them, and then start the build as in [Unattended auto-build](auto-build.md). Write down how long the approval took you.
5. Use the same model, the same permissions, and the same limits on time and money for both.
6. Write down the start, the end and the tokens. Keep every attempt, also the failed ones.
7. Grade all results only after the last attempt has ended.

**With our tooling.** `benchmarks/adapters/saas_delivery` does all of this in virtual machines, with encrypted checks and a printed report. Two commands show how it works without a model and without cost:

```bash
PYTHONPATH=scripts:. python3 -m benchmarks.adapters.saas_delivery fixture --out /tmp/saas-fixture
PYTHONPATH=scripts:. python3 -m benchmarks.adapters.saas_delivery report /tmp/saas-fixture/stage
```

**It is not ready for another project as it is.** It is tied to one starting project. You would work in a private fork and change at least:

- the project's address in `fetch.py` and its commit in `REVISION`;
- what the virtual machine prepares, in `machine.yaml`;
- the test command of each task, in its `task.json`.

It needs a Mac with an Apple chip and [Lima](https://lima-vm.io), and it starts a paid run only when its manifest is on the default branch of your repository. The steps are in the [harness's own page](../benchmarks/README.md#saas-delivery-benchmark).

## 4. What is recorded, and where

With our tooling, everything goes into the directory you name: the brief, how each attempt ended, time and tokens, the full transcripts, the saved code, the reviews, and the result of each check. By hand, it is what you keep. CCT's driver writes its own records to `.cct/auto-build/` in the project. `cct build` works in a copy of the project under `~/.cct/auto-build-isolated/`, which holds your code until you delete it. And Claude Code keeps its transcripts under `~/.claude/projects/`.

## 5. What leaves your machines

- **To this project: nothing.** The tooling sends nothing to the maintainer or to any service of this project. There is no telemetry.
- **To the model providers you configured: your code.** The agents send code to them, in both arms.
- **With CCT, a second provider gets the changes.** The reviewer is another model, and it receives the diffs. You choose both. You can take a reviewer that you already trust, or one that you host yourself.
- Code, briefs, checks, transcripts and records otherwise stay on your machines, in the places named in section 4.
- The agents can use the network, for example to install packages or to search the web.

## 6. Read the result

Ask these questions in this order:

1. **How many requirements did each result meet?** This is the main question.
2. **How many pieces of work were handed over and passed everything?**
3. **How much longer did CCT take**, and how many more tokens did it use? Look at the planning time by itself: normally you would do part of that work anyway.
4. **How long did your people need** to read each result? Our run could not measure this, and yours can.

Be careful with three things:

- **A few tasks are a look, not a proof.** Write "on these four tasks", not "in general".
- **A review that sends work back is not a defect found.** It can be wrong. In our run the builder disputed four of seven blocking findings.
- **You compare the whole of CCT.** The result does not tell you which part made a difference.

## 7. What you may share, if you want to

Nothing is expected. If you want to tell us something, a table with counts is enough: tasks, attempts, requirements met, minutes and tokens. Leave out briefs, code and transcripts.

The printed report has task names and may quote what a session said. Read it before you send it, and search it for names, addresses and code:

```bash
grep -nEi 'yourcompany|yourproduct|@|https?://|/Users/|/home/' report.md
```

This prints a copy in which every fenced code block is replaced by a marker. It does not remove names or code inside a sentence, so read the text yourself as well:

```bash
PYTHONPATH=scripts python3 -c "import sys; from session_analytics.ingest.redaction import redact_text; print(redact_text(sys.stdin.read(), 'code'))" < report.md
```
