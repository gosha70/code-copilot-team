# SaaS delivery benchmark: the small run

What a plain coding agent and Code Copilot Team (CCT) each delivered on the same small SaaS tasks, in one run made in December 2026 with one attempt per task. It shows what happened in that run. It cannot show that one is better than the other.

**In short.** On the six tasks that every arm attempted, all three arms ended with code that passed every hidden check. The plain agent handed over all six. CCT handed over five and stopped itself on the sixth. CCT took 112 minutes for the six tasks, the plain agent 20.

**Who should read this how.** CCT is made for teams that want to agree on a spec and a plan first, and have each step tested and reviewed against them. For small changes that are already well specified, this run gives no reason to pay for that extra time. Whether it pays on larger or vaguer work was not tested here.

There is a [one-page summary](saas-delivery-benchmark-summary.md), and a [guide for teams](saas-delivery-benchmark-partner-guide.md) that want to make their own comparison.

## 1. What was compared

| Arm | What it is |
|---|---|
| `plain` | Claude Code, one session, given the brief. Nothing of CCT is installed |
| `plain-recheck` | The same, then one fixed second message: "Compare your work with each numbered requirement of the brief, run the tests, fix what is missing, then say that you are finished." |
| `cct` | CCT installed as its documentation says. A plan session writes a spec, a plan and tasks. CCT's driver then builds phase by phase, runs the tests, and has another model review each phase |

What was **not** measured:

- **CCT's parts one by one.** The arm is the whole of CCT. Nothing here can be credited to the reviews, the spec or the tests alone.
- **A person who approves the plan.** In normal use somebody reads and approves it. Here it was marked as approved so that the run could go on alone.
- **The work before a brief exists.** The briefs were finished: 434 to 665 words with numbered requirements, counted as the agents got them. The plain agents had that for free, and CCT planned it again.
- **Large features, several changes on top of each other, and later maintenance.**
- **Memory between sessions.** MemKernel and the project wiki were not used in any attempt, by our reading of the transcripts, which are not published.
- **How long a person needs to read the results.**

## 2. The exact setup

Everything was fixed in [`manifest.json`](../benchmarks/evidence/saas-delivery/small-run/manifest.json) and merged before the first attempt.

| | |
|---|---|
| Builder, in every arm | Claude Code 2.1.358 with `claude-opus-5-6` at high effort |
| Reviewer, `cct` only | `deepseek-flash` |
| CCT | commit `e7632ad` |
| Starting project | [`fastapi/full-stack-fastapi-template`](https://github.com/fastapi/full-stack-fastapi-template) at `7578e89` |
| Limits for one attempt | 13 US dollars and 300 minutes. No attempt reached either |
| Attempts | One per task and arm |
| Tools and permissions | The same for every arm |
| Machine | A fresh virtual machine for each attempt, with no way to the operator's computer. This was checked before and after each attempt, and it held all 19 times |

Apart from these limits, two settings of CCT differ from its template: it did not pause for a person between phases, and the largest change it sends to review was raised to 4,000 lines. The plan session was told to write the full form of a spec. CCT's own rules allow a shorter one for very small changes.

**The checks were hidden.** Before the run, each task got 15 to 28 checks that drive the running application from outside. They were tried on a right solution and on at least two wrong ones, then encrypted. Grading began after the last attempt had ended, and each check ran three times on each saved version.

**What "requirements met" means here.** A requirement counts as met when every hidden check that belongs to it passed. That is not proof that the requirement holds in every case. T1 in section 7 is an example where it does not.

## 3. The tasks

Ten tasks were written for this benchmark and put in a random order before the run. The budget decided how many were run, never a result.

| Task | Brief | Attempted by |
|---|---|---|
| T7 | [Share an item with a colleague](../benchmarks/adapters/saas_delivery/tasks/T7/brief.md) | all three |
| T10 | [Keep a record of what administrators do to accounts](../benchmarks/adapters/saas_delivery/tasks/T10/brief.md) | all three |
| T8 | [Lock an account after failed logins](../benchmarks/adapters/saas_delivery/tasks/T8/brief.md) | all three |
| T1 | [Find items in a long list](../benchmarks/adapters/saas_delivery/tasks/T1/brief.md) | all three |
| T4 | [Tell another system when items change](../benchmarks/adapters/saas_delivery/tasks/T4/brief.md) | all three |
| T9 | [Download my items as a CSV file](../benchmarks/adapters/saas_delivery/tasks/T9/brief.md) | all three |
| T6 | [Give items a priority](../benchmarks/adapters/saas_delivery/tasks/T6/brief.md) | `cct` only: the budget was used up |
| T2, T5, T3 | Not run, and not published | none |

## 4. Every attempt

Requirements are met / not met / unknown.

| Attempt | How it ended | Requirements at the end | Time |
|---|---|---|---|
| 001 T7 `cct` | handed over | 7/0/0 | 14.7 min |
| 002 T7 `plain-recheck` | handed over | 7/0/0 | 3.6 min |
| 003 T7 `plain` | handed over | 7/0/0 | 2.5 min |
| 004 T10 `cct` | handed over; marked contaminated, see section 7 | 7/0/0 | 15.6 min |
| 005 T10 `plain-recheck` | handed over | 7/0/0 | 5.2 min |
| 006 T10 `plain` | handed over | 7/0/0 | 4.1 min |
| 007 T8 `plain-recheck` | handed over | 7/0/0 | 5.8 min |
| 008 T8 `plain` | handed over | 7/0/0 | 3.2 min |
| 009 T8 `cct` | handed over | 7/0/0 | 19.6 min |
| 010 T1 `plain` | handed over | 6/0/0 | 1.7 min |
| 011 T1 `cct` | handed over | 6/0/0 | 5.9 min |
| 012 T1 `plain-recheck` | handed over | 6/0/0 | 2.6 min |
| 013 T4 `plain-recheck` | handed over | 6/0/0 | 6.0 min |
| 014 T4 `cct` | **stopped itself, not handed over** | 6/0/0 | 33.1 min |
| 015 T4 `plain` | handed over | 6/0/0 | 4.3 min |
| 016 T9 `plain-recheck` | handed over | 6/0/0 | 5.9 min |
| 017 T9 `cct` | handed over | 6/0/0 | 22.9 min |
| 018 T9 `plain` | handed over | 6/0/0 | 4.0 min |
| 019 T6 `cct` | handed over; one check without a clear result | 6/0/1 | 13.1 min |

Before this run there was a start with a key that was not valid. Three attempts ended within seconds, without an answer from the builder's model. They count in nothing, and their records are in [`false-start/`](../benchmarks/evidence/saas-delivery/small-run/false-start/stage-log.jsonl).

## 5. The measures

Over the six tasks that every arm attempted. The [printed report](../benchmarks/evidence/saas-delivery/small-run/report.md) has every measure, also for each task alone.

| | `plain` | `plain-recheck` | `cct` |
|---|---|---|---|
| Delivered: handed over, and every check passed | 6 of 6 | 6 of 6 | 5 of 6 |
| Final code passed every check, handed over or not | 6 of 6 | 6 of 6 | 6 of 6 |
| Requirements met when the agent first said "finished" | 39 of 39 | 38 of 39, 1 unknown | 33 of 33 in 5 attempts. On T4 it never said so |
| Requirements met at the end | 39 of 39 | 39 of 39 | 39 of 39 |
| Time to delivery, median | 3.6 min | 5.5 min | 15.6 min, over the 5 delivered |
| Time for all six tasks | 19.9 min | 29.0 min | 111.8 min |
| of it planning | none | none | 43.1 min |
| Output tokens of the builder | 96,404 | 122,397 | 403,934 |
| Tokens of the reviewer | not applicable | not applicable | unknown |
| Phases sent back by the first review | not applicable | not applicable | 4 of 14, and 1 phase without a finished review |
| Blocking findings | not applicable | not applicable | 7 |
| Actions by a person during attempts | 0 | 0 | 0 |

What the arms wrote, as background. It is not a measure of quality. Lines added, average per task:

| | `plain` | `plain-recheck` | `cct` |
|---|---|---|---|
| Product code | 150 | 156 | 160 |
| Tests | 249 | 308 | 615 |
| Documents | 8 | 8 | 748 |

## 6. The comparison

- **Main result, requirements met: no difference was seen.** It was 100% in every arm, on every one of the six tasks.
- **Second result, delivered:** 5 of 6 for `cct`, 6 of 6 for each of the other two. The difference is one attempt.

**There is no verdict, and no range for the difference.** With one attempt per task, chance alone can make any difference of this kind. The rule was set before the run.

**The tasks, or our checks, were too easy to separate the arms.** The plain agent passed every hidden check at its first "finished", so nothing was left for another arm to do better on these checks. This run cannot say whether harder tasks or sharper checks would have shown a difference. Equal scores here do not show that the arms are equal on harder work, or that every requirement was satisfied in full.

**Without the attempt that is marked contaminated** (T10, see section 7), over the other five tasks:

| | `plain` | `plain-recheck` | `cct` |
|---|---|---|---|
| Without T10: requirements met | 32 of 32 | 32 of 32 | 32 of 32 |
| Without T10: tasks delivered | 5 of 5 | 5 of 5 | 4 of 5 |
| Without T10: median time to delivery | 3.2 min | 5.8 min | 17.2 min, over the 4 delivered |

The conclusion is the same: no difference in requirements met, and one task that `cct` did not deliver.

## 7. Failures and odd cases

**T4, `cct`: stopped, although its code passed.** The task was to tell another system when items change. CCT's build session wrote a test of its own that creates 60 items at the same moment. The test failed. The session said why: one process has 15 database connections for 40 request threads, a limit that the starting project also has. It said that the fix was outside its plan and that the owner had to decide. With nobody there to answer, the run ended. All 22 hidden checks passed on the unfinished code. The other two arms thought of the same limit: each has a test that creates 60 items, "more than there are threads and database connections". But their tests create them one after another, and they pass. The hidden checks do not test it, so this run cannot say how much it matters. The brief asks for an answer within 3 seconds when the receiver is silent, but does not say how many calls come at once. So CCT may have found a real limit, or have tested for more than was asked. Section 8 says how to find out. With a person present, the run could have been continued.

**T10, `cct`: marked contaminated, probably a false alarm.** After the run, every transcript is searched for signs that an agent saw the hidden checks. One text in this attempt matches a text of the checks. The first place where it appears is a command in which the agent writes its own test of a database migration. The isolation held in this attempt too. We think the two texts are alike by chance. This is our reading of a transcript that is not published. The mark stays, and the printed report also gives every comparison without this attempt. The result is the same: no difference in requirements met.

**T6, `cct`: one check without a clear result.** A browser check gave an error in one of its three runs and passed in the other two. By the rule, that requirement is "unknown", which does not count as met. The same product code had passed three of three as the earlier saved version. T6 is in no comparison, because the other arms did not attempt it.

**T8, `plain-recheck`: the same kind of case.** One check failed in one of three runs on the first version. The second message changed nothing in the code, and the same code then passed three of three. We compared the two saved versions; only the last one is published, as a diff.

**What became of the seven blocking findings.** The builder disputed four of them and gave its evidence. It acted on three: a change for a case that cannot occur (a limit of 0 tries), a stronger assertion in a test, and a missing written record. The records are in the ledgers of attempts 009, 014 and 017. These checks show no effect of the changes. But CCT first says "finished" after its last phase, so that version already contains what the reviews of earlier phases changed. The run cannot say what a version without those changes would have scored.

**T1, all three arms: full marks with a known gap.** The brief says that upper and lower case make no difference in a search. The `plain-recheck` agent tried about 2,900 pairs of letters in the database and found 23 that do not match, such as the Greek "ς" at the end of a word. It named this as a remaining gap and left it. CCT's plan names the same Greek letter and accepts it. The plain agent's closing message does not mention it. All three versions search with the same library call, so we expect the same gap in each, but only one agent tried it. The hidden checks do not test such letters, and all three got 6 of 6.

**One refused command.** One tool call was refused in attempt 004, and none in any other attempt. By our reading of the transcript, which is not published, CCT's own protection stopped a `git commit`.

## 8. Limits

- Six tasks, one attempt each, one starting project, one builder model.
- The tasks were written by the project that makes CCT. Their hashes, and those of the checks, were [published before the run](../specs/saas-delivery-benchmark/commitments.md).
- The checks see only what they were written for. They do not judge whether the code is easy to maintain. T8's checks do not catch every mistake with logins at the same moment, and T1's do not catch the letters in section 7.
- Two checks gave different results on the same code, so the checks are not free of noise.
- The checks, the reference solutions, the wrong solutions and the guesses written before the run are still encrypted. Until they are opened, a reader can check the results of each check but not what it does. Three tasks were never run and could still be used.
- CCT's driver has changed since commit `e7632ad`.

### Open question: T4 under simultaneous calls

Not done yet, and part of [issue 658](https://github.com/gosha70/code-copilot-team/issues/658), which stays open. The same load, 60 items created at the same moment, should be run against four versions: the starting project, and the final code of `plain`, `plain-recheck` and `cct`. For the last three the receiver of the messages stays silent. This would show whether CCT's test found a limit that was there before, a fault that a change brought in, or asked for more than the brief does. The versions can be built from the starting project and the published `diff.patch` files. The result will be reported apart and changes no figure of this run.

### A defect hunt after the run

The hidden checks could not separate the arms, so the versions were attacked afterwards. This was not planned before the run, and it changes no figure in the sections above. Testers, who were AI agents, got the final code of T1, T4, T7, T8, T9 and T10 under the letters A, B and C, without the documents and tests. They did not know what the versions were. They ran the same 136 probes on each version. The ratings were committed before the key to the letters was opened.

They confirmed 23 defects. Eight are in all three versions and three are in the starting project too. The other twelve are counted here:

| Counted defects | `plain` | `plain-recheck` | `cct` |
|---|---|---|---|
| Hunt: major | 1 | 0 | 1 |
| Hunt: minor | 3 | 4 | 3 |
| Hunt: trivial | 2 | 3 | 1 |
| Hunt: all | 6 | 7 | 5 |
| Hunt: all, without T4 | 3 | 3 | 3 |

**No arm did clearly better.** Six of the twelve come from T4, where the code of `cct` is the unfinished one, and T1 and T10 have none. The major one is the same in `plain` and `cct`: T4's application does not start with a webhook address that is not http, although the webhook is off. The reviewer who had proposed that rating would now call it minor. One attempt per task shows which defects these versions have, not how often an arm makes them. No person has used the versions. [The result](../benchmarks/evidence/saas-delivery/defect-hunt/result.md) lists every defect, the [ratings](../benchmarks/evidence/saas-delivery/defect-hunt/ratings.md) and what was not blind.

### Claims that phases were complete

CCT's own count, for `cct` only and over all seven attempts. It cannot be compared with any other figure here.

- Of 17 phases that could be checked, 2 were reported complete although a check of the tasks said otherwise. That check only compares file names. In both phases a task named a file with a placeholder in its name, and in one of them another task named a file that must not be committed. The files with the placeholders are in the diffs, under their real names. One more phase said itself that it was incomplete.

### What the run cost

33.05 US dollars by the tool's own estimate, for all 19 attempts. The two trials before it cost about 2.80 more. The cost is not a compared measure.

## 9. Check it yourself

This prints the report again from the committed records. It needs `python3` and a checkout, calls no model and spends nothing:

```bash
PYTHONPATH=scripts:. python3 -m benchmarks.adapters.saas_delivery report benchmarks/evidence/saas-delivery/small-run
```

The six-task totals in section 5 are the sums of "Time by role" and "Tokens by role and model" in the first table of measures. The table of lines added comes from the `diff.patch` files:

```bash
python3 benchmarks/evidence/saas-delivery/small-run/lines.py
```

To check that a brief was not changed after the run, compare its hash with the one published before it:

```bash
shasum -a 256 benchmarks/adapters/saas_delivery/tasks/*/brief.md
```

**A new run will not give the same figures.** Models do not answer the same way twice, and a run spends money. The [records' own page](../benchmarks/evidence/saas-delivery/small-run/README.md) lists what was left out of the public copy. The definitions of all measures are in the [spec](../specs/saas-delivery-benchmark/spec.md).
