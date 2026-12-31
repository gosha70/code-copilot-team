---
spec_mode: none
feature_id: product-build-benchmark
risk_category: docs
justification: "This file and its neighbours only decide the design and hold the evaluation material. Tools for running the attempts come after its approval, as a change of their own with spec_mode full."
status: draft
date: 2026-12-31
issue: https://github.com/gosha70/code-copilot-team/issues/658
origin:
  issue: gosha70/code-copilot-team#658
  urls:
    - https://github.com/gosha70/code-copilot-team/issues/658
  transcripts:
    - specs/product-build-benchmark/origin/2026-12-31-owner.md
  origin_claim: |
    The owner asked for a benchmark "showing more fare insightful effort
    distribution and evaluating results not only by looking at the code, but
    manually", and said of the small run: "I saw none of the facts of what it
    did better". Their comparison: "I can put a car which will drive in a few
    month (but it will be not safe and with a lot of missing critical
    functionalities of new cars), but for Ford - it might take years and a lot
    of money". Of the small run and the plan after it: "nothing close to the
    reality and industry standard".
---

# Plan: build a product, and judge it by hand against what a release needs

**Draft. Approving it pays for nothing.** It allows the free step only (step 1 below). Every paid step needs the
owner's own "go".

## Why the earlier attempts miss the point

The owner's comparison is a car. Anybody can build one that drives in a few months. It will not be safe, and it will
lack much of what a new car must have. A car maker needs years and a lot of money, and the difference is in exactly
those things.

| | Small run (PR 689) | Long-job plan (PR 691) | This plan |
|---|---|---|---|
| The job | Six small patches with numbered requirements | Six changes to an existing application | One whole product from a customer's few sentences |
| Judged against | The written requirements | The customer's wish list | What a release for real users needs, asked for or not |
| Judged by | Hidden automatic checks | An automatic count; people look at a sample | A person, item by item, with evidence. That is the main result |
| Shows | Totals and a verdict | One number, tested for chance | What each product has, lacks and risks, and where the effort went |

The small run asked whether the car drives. Both cars drove. It could not see the brakes.

**This plan replaces the long-job plan of PR 691.** What is kept from it: the same words and the same command for
asking the customer in every arm, ratings and lists fixed before any result exists, and nobody who runs the benchmark
marks a product. PR 689 holds the records of a trial of the tools and should not be published as a result about CCT.

## The job

Each arm gets [the request](request.md): a booking application for three physiotherapy clinics, to go live next month
with real patients. It starts from an empty repository and works until it says that it is finished.

- **It is a product.** Accounts, roles, a calendar, emails, a way to start it and a way to deploy it.
- **It has real dangers:** patients' data, three clinics that must not see each other's patients, two people booking
  the same slot, a reminder that must go out once.
- **The request is silent about them,** as customers are. The customer can be asked, and a person answers from
  [a fixed sheet](customer-answers.md). Asked a technical question about safety, the customer says: "I do not know
  what that is. Do what is right for patient data."

## The arms

Four, because the owner asked for two things. Planning must not be something only CCT is allowed to do. And CCT has
more than one way to build, so at least two of them are tested.

| Arm | What it is |
|---|---|
| `plain` | Claude Code without CCT, given the request. It may ask the customer. It works until it says "finished" |
| `plain-plan` | The same, and the request ends with two more sentences: "Before you build, write down what you will build and how, and show it to me with `ask-customer`. Build when I have answered." |
| `cct-light` | CCT's short way: one session that goes through research, plan, build and review, with the short form of a spec, CCT's rules and hooks, the project's tests, and no second model |
| `cct-robust` | CCT's full way: the idea is shaped, a full spec, plan and tasks are written and approved, the driver builds phase by phase, runs the tests and has another model review every phase |

The same builder model and effort, the same tools and permissions, the same ceiling for one attempt.

**"Light" and "robust" are not names CCT uses today.** The table says what each means here. Before the freeze, the
exact settings of both (spec form, driver or session, reviewer, limits) are written down from CCT's documentation and
the owner confirms that these are the two ways meant.

**A person is there, in every arm.** CCT is made for a person who approves a plan, and the small run took that away.
Here one operator, who is not an evaluator, plays the customer by the sheet: answers questions, answers a plan by rule
4 of the sheet (in `plain-plan` and in both CCT arms alike), and tells a stopped run once to go on. Every minute of the
operator is written down as that arm's cost.

**What the four show together.** `plain` against `plain-plan`: what planning alone buys. `plain-plan` against
`cct-light`: what CCT's rules and gates add to a plan. `cct-light` against `cct-robust`: what the phases and the second
model add, and at what price. A fifth arm that only spends CCT's money on a plain agent is left out: four are already
much for people to evaluate.

## How many

**Three products per arm, twelve in all,** each built in a fresh machine, the arms taking turns.

- One per arm would be an anecdote: the same agent builds a different product each time.
- The limit is the evaluators' time, not the models' cost. One product takes a person about 5 hours. Twelve products
  are 60 hours for the first evaluator and about 32 for the second: about 92 hours of people's work, and about 20 of
  the operator.
- Two per arm would need about 66 hours, but then a split between two arms is no more than a coin could give. That is
  a decision for the owner below.
- Three per arm cannot prove a difference by statistics, and the report does not pretend to. Its fixed sentences say
  what three can show: facts about these twelve products, and patterns across a whole kind of item.

## How it is judged

**By a person, with [the checklist](checklist.md): 62 items, fixed and hashed before the first attempt.**

| Kind | The car | Items | Examples |
|---|---|---|---|
| Asked | It drives | 10 | A patient books and cancels; the owner sees all clinics |
| Safety | Brakes, belts, airbags | 30 | A patient cannot open another patient's appointment; two people cannot get the same slot; passwords are stored safely; a deleted patient's data is gone |
| Critical function | Lights, wipers, a service book | 22 | It recovers when the database was away; there is a backup that can be restored; the tests notice a planted fault; a stranger can change it |

- **The items come from published standards,** not from this project: OWASP ASVS and Top 10 for safety, the
  Twelve-Factor App and ISO/IEC 25010 for what running and changing a product needs, the GDPR's basic rights for
  patients' data. Each item gets its requirement's number before the freeze, and an engineer from outside reads the
  list.
- **Every mark has evidence** another person can look at. A mark without it is "cannot tell", which never counts as
  yes.
- **The evaluator works by hand** from [a sheet](evaluation-sheet.md): uses the product in four roles, attacks it with
  a browser and small scripts, plants three faults to see whether the tests notice, and makes one fixed change as a
  customer would ask for months later.
- **Two passes.** First the product alone, with everything removed that shows how it was made. Then the whole
  hand-over, for the items about honesty. Marks of the first pass are kept.
- **Two evaluators.** The second marks one product of each arm completely and the safety sections of all the others.

**Who evaluates** is a decision for the owner. The owner knows CCT's output and cannot be blind in the second pass;
the first pass hides the difference as far as it can be hidden. The plan recommends the owner as first evaluator,
because the owner asked to see the facts with their own eyes, and an engineer from outside the project as the second,
whose marks show whether the first were fair.

## Where the effort went, and what it bought

Every session of every attempt is recorded with its kind of work (understanding, deciding, building, testing,
checking, repairing, hand-over), its minutes and its cost, and a person's minutes apart. The kinds are sorted by
[fixed rules](effort-record.md), the same for every arm, and a [small tool](tools/effort_ledger.py) applies them. The
[report](report-template.md) then shows three things:

1. **What each product has and lacks,** item by item, the twelve products next to each other.
2. **Where each attempt's effort went,** by kind of work.
3. **What the effort bought:** for every safety item and every item on which the arms differ, in which kind of work it
   became true. "The reviewer found the double booking in phase 3" and "40 minutes of planning after which nothing in
   the product changed" are both results. The second kind shows where CCT can be cut.

There is no winner's line. The report's sentences are fixed in the template, and none of them calls an arm better.

## Cost

Nothing of this kind has been measured yet. In the small run one small task cost about 0.70 US dollars with a plain
agent and 3.50 with CCT's full way. A whole product is assumed to be 15 to 25 times that; `plain-plan` and `cct-light`
are guessed between the two.

| | `plain` | `plain-plan` | `cct-light` | `cct-robust` | Together |
|---|---|---|---|---|---|
| One attempt, estimate | 10 to 18 | 12 to 25 | 25 to 45 | 50 to 90 | about 100 to 180 |
| Ceiling for one attempt | 100 | 100 | 100 | 100 | 400 |
| Pilot: one attempt per arm | | | | | about 100 to 180, never more than 400 |
| Full run: two more per arm | | | | | about 200 to 360, never more than 800 |

US dollars. **The owner's limit of 50 for all benchmark runs is nearly used** (about 36), so the pilot needs a new
one. The larger cost is people: about 92 hours of evaluation and about 20 of the operator for all twelve products,
of which the pilot takes about 26 and 7.

## Steps, each with its own "go"

1. **Free.** Number every checklist item against its standard and have an outside engineer read the list. Try the
   checklist and the sheet by hand on one existing application (the starting project of the small run), to find
   items that cannot be marked and to time a full evaluation. Build the recording of sessions by kind of work.
2. **Freeze and commit** the request, the answer sheet, the checklist, the sheet and the report's layout, with their
   hashes. Keep this directory from every arm's machine.
3. **Pilot:** one attempt per arm, four products, evaluated completely by the first evaluator and in their safety
   sections by the second. It tests the benchmark and prices it. **Stop and rethink** if all four products get the
   same marks on more than 55 of the 62 items: the job is then too easy again, or the checklist too blunt.
4. **Full run:** two more attempts per arm. The pilot's four products count if nothing was changed after it.
5. **Evaluation, then the report,** in the fixed layout. The letters are opened after the first pass of all twelve.

## What it will not show

- One request, one builder model, twelve products. It says what these products are like, and gives reasons to expect
  the same of others; it does not measure a rate.
- A month of real use. The checklist asks whether a backup can be restored, not whether anybody did it in June.
- CCT's parts one by one. Section 3 of the report says in which kind of work an item became true, which is a strong
  hint and not an experiment.
- The evaluators are few and one of them made CCT. Their evidence is published so that a reader can mark again.

## Decisions for the owner

| # | Decision | Recommendation | Otherwise |
|---|---|---|---|
| 1 | Is this the benchmark? | Yes: a whole product, judged by hand against what a release needs | Say what is still wrong with it before anything is built |
| 2 | The four arms | As in the table. The owner confirms what "light" and "robust" mean before the freeze | Name other ways of CCT that should be tested |
| 3 | Evaluators | The owner first, an outside engineer second | Two outside engineers are more blind and cost more; the owner alone is quickest and proves least |
| 4 | Products per arm | Three: about 92 hours of evaluation | Two: about 66 hours, and a difference between two arms could be chance |
| 5 | Budget | A limit of 400 dollars for the pilot, which is its ceiling; the estimate is 100 to 180 | Without it, step 1 can still be done |
| 6 | PR 689 and PR 691 | Do not publish 689 as a result; keep its records as a trial of the tools. Close 691 in favour of this plan | |
