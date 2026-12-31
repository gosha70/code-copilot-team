---
spec_mode: none
feature_id: long-job-benchmark
risk_category: docs
justification: "This file only decides the design. Building the jobs and the tools comes after its approval, as a change of its own with spec_mode full."
status: draft
date: 2026-12-31
issue: https://github.com/gosha70/code-copilot-team/issues/658
origin:
  issue: gosha70/code-copilot-team#658
  urls:
    - https://github.com/gosha70/code-copilot-team/issues/658
  transcripts:
    - specs/long-job-benchmark/origin/2026-12-31-owner-and-reviewer.md
  origin_claim: |
    The owner asked "What type of benchmarks we can conduct showing more fare
    insightful effort distribution and evaluating results not only by looking
    at the code, but manually." The review they passed on wants "a written
    plan with no paid runs" that fixes three things before any run: "Attempts
    per task", "Rating rules" and "Human judges".
---

# Plan: a benchmark on long, vague jobs

**Draft. Nothing here is approved, and no run is paid for by approving it.** Approval allows the free part only (step 1
below). Each paid step needs the owner's own "go".

## The question

Does CCT leave a customer with fewer problems than a plain agent, when the job is long and the customer is vague? And if
so, is it CCT's way of working, or only the extra money?

The [small run](../../docs/saas-delivery-benchmark.md) could not answer this. Its six tasks were small and fully
specified, and every arm passed every check. The [defect hunt](../../benchmarks/evidence/saas-delivery/defect-hunt/result.md)
after it found no clear difference either. CCT's planning had nothing to clear up, and nothing was built on top of
earlier work.

## The job

One **attempt** is one arm doing one **job**: six changes in a row on the same project, for the same customer. The
product of one change is the start of the next, with all that the arm itself left behind (code, tests, documents).

| Change | What it tests |
|---|---|
| 1. A feature with several parts, described in a few sentences | Finding out what is wanted |
| 2. An addition to change 1 | Building on one's own work |
| 3. A change to who may see or do what | Security |
| 4. The customer changes their mind about something in change 1, with data already stored | Changing a decision, moving data |
| 5. An ordinary feature; the session is killed at a fixed point and has to be started again | Recovery |
| 6. A "small" wish that touches everything before it | Not breaking what works |

**The customer is vague, but not a mystery.** The arm gets a message as a customer would write it: 3 to 6 sentences, no
numbered requirements. Behind it is a sealed **wish list**: 8 to 12 facts per change that the customer would confirm if
asked, and what is ordinary for them (users, server processes, amount of data). One message in each job contradicts an
earlier one.

**The customer can be asked.** A stand-in, a model that sees only the wish list, answers in every arm by the same rule:
it answers what it is asked, corrects a statement that contradicts the list, says "you decide" to anything else, and never
offers a fact by itself. An arm may send it questions or a plan, up to 3 times per change. This gives CCT's plan approval a
fair place, which the small run did not have. All exchanges are recorded, and a person checks a sample.

**Two jobs are run and a third is held back.** The third is for a later, changed CCT, so that nobody can tune CCT to
jobs it has already seen.

## The arms

| Arm | What it does |
|---|---|
| `plain` | Claude Code without CCT |
| `plain-same-budget` | The same, then "check your work" again and again on each change, until it has spent what `cct` spent per change on average in the pilot, or two rounds in a row change nothing. In the pilot it runs after `cct` |
| `cct` | CCT as it is at the start of the run, with the spec form its own rules choose for the size of the change |

The same builder model and effort in all three. `plain-same-budget` separates CCT's way of working from its extra money.

## Fixed point 1: attempts

**Eight attempts per arm: four of each job.** From a simulation ([`power/`](power/results.txt)) with 8 problems per job in
`plain`, how often a true halving would show:

| Attempts per arm | Counts vary little | Counts vary more |
|---|---|---|
| 3 | 0% | 0% |
| 4 | 9% | 6% |
| 6 | 55% | 40% |
| 8 | 73% | 56% |
| 10 | 84% | 68% |

- Three can never show anything: with six results, even a perfect split happens by chance once in ten times.
- Eight finds a halving more often than not. It would miss most smaller gains: a quarter fewer problems shows in 16% to
  18% of such experiments. CCT costs about five times as much, so a smaller gain would hardly justify it.
- The 8 problems and the spread are assumptions. The pilot replaces them, and the number of attempts is fixed again before
  the full run, never during it.

**One main result:** problems left at the end of a job, `cct` against `plain`. A **problem** is an unmet wish or a counted
defect rated minor or worse; one fault counts once. The test is a two-sided permutation test within each job, at 5%.
Everything else is described and not tested.

**What we will say:**

| Result | Sentence |
|---|---|
| `cct` clearly has fewer | "On these jobs CCT left fewer problems", with the numbers, the range and the cost |
| No clear difference | "Not distinguished", with the difference that the run could have shown |
| `cct` clearly has more | The same first sentence, the other way round |
| `cct` beats `plain` but does no better than `plain-same-budget` | The gain may come from the spending, not from CCT |

Nobody sees a result before the last attempt has ended. Every attempt is kept, stopped ones too. An attempt that stops
is judged as it stands, and its missing changes are unmet wishes.

## Fixed point 2: rating

**How problems are found.** Hidden checks for every wish, then a blind defect hunt under the
[rules of the first one](../../benchmarks/evidence/saas-delivery/defect-hunt/rules.md). Every probe runs on every version of
a job, and only what a script reproduces counts.

| Rating | Meaning |
|---|---|
| Critical | In ordinary use: data lost or shown to the wrong person, a way in for an attacker, or the application down |
| Major | In ordinary use: something the customer asked for does not work |
| Minor | It fails, but only outside ordinary use |
| Trivial | Hardly anybody would notice. Listed, not counted |

**Ordinary use** is what the wish list says about users, processes and data, with the settings that the project's
documentation describes. The first hunt had no such line, and two of its ratings were argued about for that reason.

- **Two people rate**, each alone and without seeing the other's ratings: the owner, and one engineer who has not worked
  on CCT. Where they differ they talk, still blind. If they do not agree, the lower rating counts and both are published.
- **They see the evidence, not a summary:** the trigger, the wish or the sentence it breaks, what was expected and what
  happened, and what the starting project does. One rating of the first hunt had to be questioned because it was made from
  one line. They do not see which version it is, or how many versions have it.
- **A defect of the starting project** is listed apart and not counted. A version that repaired it gets a credit.
- **The order is fixed:** findings committed, ratings committed, then the key opened.
- **Whoever runs the benchmark does not rate.** An agent that knows the code can recognise the arms.

## Fixed point 3: people

**Three judges, and the owner is not one of them.** Two engineers and one person who works with customers (product or
support). None has worked on CCT, and they do not know what is being compared, only that several teams did the same job.
The owner has to find them.

After the last attempt, one product of each arm is drawn by lot for each of the two jobs. Every judge sees the same
2 x 3 = 6 products, in an order drawn for them. That is about 6 hours each, best spread over two days.

| Round | What they see | What they do | Time per product |
|---|---|---|---|
| A. Use it | The running application and the customer's six messages. No code | A fixed list of 8 things to do, then free use. Note everything that annoys or fails | 25 min |
| B. Read it | Code and tests, without documents and commit history. Skipped by the judge who is no engineer | Find where two given things happen; say what a seventh change would touch | 20 min |
| C. The whole delivery | Everything the arm handed over, with its documents and last messages | Say whether this changes the answers | 10 min |

After each round, the same questions, and an answer cannot be changed later:

1. Would you put this in front of customers? (yes / after small repairs / no)
2. What worries you most?
3. How sure are you? (1 to 5)
4. After all three products: which would you take over, and which last?

The minutes each judge takes are recorded: that is the reading effort the small run did not measure. **Round C is not
blind.** CCT's documents show that a process was used, which is why A and B are locked first. Three judges and six products
prove nothing by counting; their answers are published in full, next to the main result, with how far they agreed.
Problems they find go into the defect list like all others.

## What the effort bought

For every session of every arm we record its kind (planning, building, checking, fixing, reviewing), its time and its
cost, and what it changed: the behaviour of the product, a test that would catch a real fault, only text, or nothing. From
the wish list we also see which questions led to a right answer and which wrong guesses nobody noticed. This shows where
CCT's effort pays and where it can be cut, also when the main result is a tie.

## Cost

From the small run: 0.70 US dollars per task for `plain` and 3.47 for `cct`. We assume 1.5 times that per change, because
the project grows. `plain-same-budget` can cost at most what `cct` costs.

| | `plain` | `plain-same-budget` | `cct` | Together |
|---|---|---|---|---|
| One attempt, six changes | 6 | up to 31 | 31 | up to 69 |
| Pilot: one attempt per arm | 6 | up to 31 | 31 | **up to 69** |
| Full run: eight per arm | 50 | up to 250 | 250 | **up to 550** |

US dollars. **The limit of 50 that the owner set for all benchmark runs together is nearly used**: the small run and its
trials took about 36. So the pilot already needs a new limit. Not in the table: the hunt, the customer stand-in and the
judges' pay. The pilot measures the first two. The full run takes the owner's machine about 45 hours, unattended.

## Steps, each with its own "go"

1. **Free.** Write the three jobs with wish lists and hidden checks, the customer stand-in's rule, and the interruption.
   Show the whole path with stand-ins. For each job, prove the checks on one right and two wrong solutions.
2. **Pilot,** up to 69 dollars. One attempt per arm on one job. It is there to test the benchmark, and its result is not
   part of the full run. **Do not go on** if `plain` leaves fewer than 3 problems: the job is then too easy again.
3. **Freeze and commit:** jobs (sealed, with their hashes), arms, number of attempts, ratings, questions to the judges.
4. **Full run,** up to 550 dollars.
5. **Hunt, ratings, judges, key, report.** In this order.

The isolation, the sealing, the grading and the records of the small run are used again. New are the jobs, the chain of
changes, the customer stand-in, the same-budget arm and the judges' pack.

## What it will not show

- One starting project and one builder model. The jobs are written by the project that makes CCT; an outside engineer
  should read them before the freeze.
- The customer is a model that follows a list. Real customers are worse.
- It measures CCT as a whole, not its parts. To test a changed reviewer, the `cct` arm alone is run again on the same
  jobs and the held-back one.

## Decisions for the owner

| # | Decision | Recommendation | Otherwise |
|---|---|---|---|
| 1 | Budget | Raise the limit by 75 dollars for the pilot only. Decide on the full run with the pilot's figures | Without it, step 1 can still be done |
| 2 | Arms | All three | Without `plain-same-budget` the full run costs up to 300 instead of 550, but a win could be the money's doing |
| 3 | Judges | The owner finds three people, and one engineer as second rater, before the pilot | Without people this repeats the gap of the first run |
| 4 | When | After PR 690 is merged, so that `cct` runs with a working test check. The larger reviewer change waits until this benchmark has measured CCT without it | Changing the reviewer first saves one round of `cct` runs, but then nobody can say what the change did |
