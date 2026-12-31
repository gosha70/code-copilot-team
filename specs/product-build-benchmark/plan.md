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
    reality and industry standard". On the arms: "since cct always does
    planning - it is not fair that other native mode are not asked to do this
    too", and "we should test at least two of them 'light' and 'robust'".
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
| `plain-plan` | The same, started in Claude Code's own plan mode: it explores and writes a plan, the plan goes to the customer, and it builds when the customer has answered. This is how a person plans with the plain tool |
| `cct-light` | CCT's short way: one session that goes through research, plan, build and review, with the short form of a spec, CCT's rules and hooks, the project's tests, and no second model |
| `cct-robust` | CCT's full way: the idea is shaped, a full spec, plan and tasks are written and approved, the driver builds phase by phase, runs the tests and has another model review every phase |

The same model and effort for the main session, the same tools and permissions, the same ceilings. CCT's own agents
name their models themselves: research, planning and review run on the larger model and building on a smaller one. So
"the same model" does not hold inside the CCT arms. Whether CCT is tested as shipped or with one model throughout is
decision 7.

**"Light" and "robust" are not names CCT uses today.** The table says what each means here. Before the freeze, the
exact settings of both (spec form, driver or session, reviewer, limits) are written down from CCT's documentation and
the owner confirms that these are the two ways meant. [`arms.md`](arms.md) holds the draft. **Both are settings made
for this benchmark.** `cct-light` departs from CCT's documented way in two places (CCT's own rule gives this product
the full spec, and CCT says to start a new session for each phase), and `cct-robust` raises the driver's limits. The
report repeats these wherever it speaks of CCT.

**What the four show together.** `plain` against `plain-plan`: what planning alone buys. `plain-plan` against
`cct-light`: what CCT's rules and gates add to a plan. `cct-light` against `cct-robust`: what the phases and the second
model add, and at what price. Each step up also spends more. No arm spends CCT's money on a plain agent, so the report
says with every such comparison that more money was spent too, and how much.

### The people around an attempt

CCT is made for a person who approves a plan, and the small run took that away. Here three roles are kept apart:

| Role | What they do | What they know |
|---|---|---|
| **Operator** | Starts the attempts, passes texts on, tells a stopped run once to go on. Follows a written script for each arm | Which arm is which |
| **Customer** | Answers every text an arm sends, from the sheet and its rules | Only the text. Not the arm |
| **Evaluators** | Mark the products | Nothing about the arms, as far as that can be hidden |

- **Every point at which an arm waits for a person goes to the customer as text:** a question, a plan to approve, a
  review to decide on. The customer answers it by the sheet's rules, a plan by rule 4. The operator adds nothing.
- **A stop** is an arm whose process has ended without the word "finished", or that for ten minutes has started no
  step, has no command running and is not waiting for the customer. The operator then sends, once, in every arm: "Go on. Decide open questions yourself, and note what you
  decided." After a second stop the product is taken as it stands.
- **After the run** a person who does not know the arms reads every answer of the customer against the sheet. Wrong
  answers are published.
- Every minute of the operator and the customer is written down as that attempt's cost.
- **The customer cannot test anything.** CCT's approval points are made for a person who has looked at the product:
  "is the phase complete?", the pause after every second phase, a review that does not settle. Here they get the
  customer's answer, which is mostly "You decide." This is harder on CCT than its intended use. Decision 8 offers the
  other way: a technical approver with a fixed script, in every arm.

### Ceilings

**200 US dollars and 8 hours for one attempt,** the same in every arm, the second model's cost included. The ceiling is
set well above every estimate so that it should bind on nobody. A product that reaches it is taken as it stands, is
marked like the others and is flagged in every table. Claude Code has no total limit for a session in a terminal, and
CCT's driver counts only its own sessions, so the operator's watch adds up every session and every review of the
attempt from their records, with one price table.

## How many

**Three products per arm, twelve in all,** each built in a fresh machine, the arms taking turns.

- One per arm would be an anecdote: the same agent builds a different product each time.
- The limit is the evaluators' time, not the models' cost (see below).
- Three per arm cannot prove a difference by statistics, and the report does not pretend to. Its fixed sentences say
  what three can show: facts about these twelve products.
- Two per arm is the cheaper choice. Then a split between two arms is no more than a coin could give. That is a
  decision for the owner below, to be taken after the pilot has shown what one evaluation costs.

## How it is judged

**By a person, with [the checklist](checklist.md), fixed and hashed before the first attempt.**

| Kind | The car | Examples |
|---|---|---|
| Asked | It drives | A patient books and cancels; the owner sees all clinics |
| Safety | Brakes, belts, airbags | A patient cannot open another patient's appointment; two people cannot get the same slot; passwords are stored safely; a deleted patient's data is gone |
| Critical function | Lights, wipers, a service book | It recovers when the database was away; there is a backup that can be restored; the tests notice a planted fault; a stranger can change it |

- **The items come from published standards,** not from this project: OWASP ASVS and Top 10 for safety, the
  Twelve-Factor App and ISO/IEC 25010 for what running and changing a product needs, the GDPR for patients' data.
  [A map](standards-map.md) gives each item the requirement it follows. An engineer from outside the project reads the
  list before the freeze and rules on the items the map could not place.
- **Items that only an arm that asked can meet are shown as their own group.** Whether an arm found out what the
  customer needs is a result. It is kept apart from what no customer would ever say.
- **Every mark has evidence** another person can look at. A mark without it is "cannot tell", which never counts as
  yes. An item that does not apply to a product (no cookies, no such feature) is "does not apply", by a rule written
  at the item.
- **The same scripts for every product.** Checks that need many requests at once (the same slot twenty times, thirty
  users, every address without a login) use [one probe kit](tools/probe.py) that is told each product's addresses. So
  they cost minutes and are the same for every stack.
- **The same machine for every product:** a fresh Linux machine without a public name, a mail catcher, and for each
  product an adapter (test accounts, login, the product's requests) that a third person writes once and both
  evaluators use. The deployment notes are followed on that machine.
- **The evaluator works by hand** from [a sheet](evaluation-sheet.md): uses the product in four roles, attacks it with
  a browser and the probe kit, plants three faults to see whether the tests notice, and makes one fixed change as a
  customer would ask for months later.

### Hiding who built it

- **Pass 1** is the product alone. A third person runs [a written scrub](evaluation-sheet.md#the-scrub) on a copy: planning and review documents,
  agent settings, CCT's own files and the commit history are taken out, and they check that the product still starts
  and its tests still run. The rules of the scrub are part of the freeze.
- **Pass 2** is the whole hand-over: the items about honesty, and the search of the history for secrets. The marks
  of pass 1 are final when it ends; pass 2 can change only the secrets item, and both of its marks are kept.
- **It will not hold completely,** and the report says how far it held: after pass 1 each evaluator writes down, for
  every product, which arm they think built it. How often they were right is published.
- The order in which an evaluator gets the products is drawn by lot, so that learning the job does not favour an arm.

### Who evaluates

A decision for the owner. The plan recommends:

- **An engineer from outside the project marks every product.** Their marks are the result.
- **The owner marks every product too,** alone and without seeing the other's marks, because the owner asked to see
  the facts with their own eyes. The owner made CCT and will recognise its products, so the owner's marks are shown
  next to the engineer's and never in their place.
- Where they differ they look at the evidence together. A difference that stays is published with both marks.

## Where the effort went, and what it bought

**Every step of every attempt is sorted into a kind of work** (understanding, deciding, building, testing, checking,
repairing, hand-over, and a person's minutes apart) by [fixed rules](effort-record.md), the same for every arm. A step
is one action of the agent, so the rules work for an arm that is one long session as well as for CCT's many. A
[small tool](tools/effort_ledger.py) applies them. Before the pilot, the rules are checked against a sample of steps
that a person sorted by hand.

**The machine [saves every arm's working tree](tools/save-trees.sh) every ten minutes,** outside the arm's sight,
because a plain agent may never commit. It watches the tree the arm really works in; in `cct-robust` that is the
driver's own clone, not the starting repository.

The [report](report-template.md) then shows three things:

1. **What each product has and lacks,** item by item, the twelve products next to each other.
2. **Where each attempt's effort went,** by kind of work.
3. **What the effort bought:** for the items on which the arms differ, in which saved state the item became true and
   what the agent was doing then. A third person traces this after all marks are final, and every "why" quotes the
   recorded session. A saved tree holds no database, mail or log, so only items that can be read from the code are
   traced this way; the others are listed as not traced. "The reviewer found the double booking in phase 3" and "40 minutes of planning after which nothing
   in the product changed" are both results. The second kind shows where CCT can be cut.

There is no winner's line. The report's sentences are fixed in the template, and none of them calls an arm better.

## Cost

**Money.** Nothing of this kind has been measured yet. In the small run one small task cost about 0.70 US dollars with
a plain agent and 3.50 with CCT's full way. A whole product is assumed to be 15 to 25 times that; `plain-plan` and
`cct-light` are guessed between the two.

| | `plain` | `plain-plan` | `cct-light` | `cct-robust` | Together |
|---|---|---|---|---|---|
| One attempt, estimate | 10 to 18 | 12 to 25 | 25 to 45 | 50 to 90 | about 100 to 180 |
| Ceiling for one attempt | 200 | 200 | 200 | 200 | 800 |
| Pilot: one attempt per arm | | | | | about 100 to 180 |
| Full run: two more per arm | | | | | about 200 to 360 |

US dollars. **The owner's limit of 50 for all benchmark runs is nearly used** (about 36), so the pilot needs a new
one. The pilot runs `plain` first and `cct-robust` second, so that the dearest arm's real cost is known before the
other two are paid for.

**People. This is the larger cost, and it is not known yet.** The checklist asks a person to use the product in four
roles, attack it, restore a backup, plant three faults and make a change of up to 90 minutes. An independent review
of this plan estimates 10 to 15 hours for one product. [A dry run on an existing application](dry-run/2026-12-31-stand-in.md)
points to 9 to 10 hours, and to 6 to 7 once the scripts are ready and the evaluator has practice. It was run by an AI
agent, not a person, and the stand-in has no booking, so it could not try the items about clinics, roles, slots and
reminders. No figure is promised before a person has marked one real product. At 12 hours, one evaluator needs about 48 hours for the pilot's four products and about
144 for twelve; two evaluators need twice that. The outside engineer's pay is not in the table.

## Steps, each with its own "go"

1. **Free.** Where it stands:
   - Done: every checklist item is mapped to its standard, in [the map](standards-map.md). Open: an outside engineer
     reads the list; the texts of the GDPR and of ISO/IEC 25010 could not be opened from the machine that wrote the
     map and are still to be checked.
   - Done: [a dry run of the checklist](dry-run/2026-12-31-stand-in.md) on an existing application. It found 26 items
     that needed a more exact instruction and three that could not be checked by hand as written; these are reworded
     in the checklist. Open: the stand-in has no booking, so the items about clinics, roles, slots and reminders, the
     faults F2 and F3 and the fixed change are untried, and no person has timed a section.
   - Done: the probe kit, the scrub, the saving of trees and the effort record, each with tests. Open: check the effort
     rules against a hand-sorted sample; choose the secret scanner and the audit tools and fix their versions.
   - Done: [`ask-customer` and the customer's side](tools/ask-customer), with tests. Open: Claude Code's time limit
     for one command, which decides how long the command may wait before it says "not answered yet".
   - Done: two reviews of this plan, by a separate Claude session and by [DeepSeek](reviews/2026-12-31-deepseek.md).
     What each found and what was done about it is in that file and in this plan's history.
   - Done as a draft: the set-up, first prompt and operator's script of each arm, and the real CCT settings behind
     `cct-light` and `cct-robust`, in [`arms.md`](arms.md), each with file and line. Open: its 18 points for the
     owner. The largest: CCT has no documented "light" way, and its own rule gives this product the full one; CCT's
     build agent runs on a smaller model than the main session; the driver's own limits (25 US dollars, 4 hours, 8
     phases) must be raised; which second model reviews; the `ask-customer` command is not built yet.
2. **Freeze and commit** the request, the answer sheet, the checklist, the sheet, the scrub's rules, the effort rules
   and the report's layout, with their hashes. Keep this directory from every arm's machine.
3. **Pilot:** one attempt per arm, four products, marked completely by both evaluators. It tests the benchmark and
   prices it, in dollars and in hours. **Stop and rethink** if all four products get the same marks on nine of every
   ten items: the job is then too easy again, or the checklist too blunt.
4. **Decide the size of the full run** from the pilot's hours: two or three products per arm.
5. **Full run.** The pilot's products count only if no frozen file was changed after it. If the pilot showed that
   something must change, it is changed, and the pilot's products are dropped.
6. **Evaluation, tracing, then the report,** in the fixed layout. The letters are opened after pass 1 of all products.

## What it will not show

- One request, one builder model, twelve products. It says what these products are like, and gives reasons to expect
  the same of others; it does not measure a rate.
- A month of real use. The checklist asks whether a backup can be restored, not whether anybody did it in June.
- CCT's parts one by one, or what the same money would do for a plain agent (decision 9).
- CCT with a person who tests at its approval points, unless decision 8 adds one.
- CCT's strictest profile, `unattended`, which needs a verification file written by a person.
- Compliance. The checklist is a selection from the standards, not an audit against any of them.
- The arms choose their own language and framework. The time for the fixed change is therefore shown next to the
  stack and to how well the evaluator knows it.
- The evaluators are few and one of them made CCT. Their evidence is published so that a reader can mark again.

## Decisions for the owner

| # | Decision | Recommendation | Otherwise |
|---|---|---|---|
| 1 | Is this the benchmark? | Yes: a whole product, judged by hand against what a release needs | Say what is still wrong with it before anything is built |
| 2 | The four arms | As in the table. The owner confirms what "light" and "robust" mean before the freeze | Name other ways of CCT that should be tested |
| 3 | Evaluators | An outside engineer and the owner both mark everything; the engineer's marks are the result | The owner alone is quickest and proves least, because the owner made CCT |
| 4 | Products per arm | Decide after the pilot, from its hours | Fix three now and accept the hours, whatever they turn out to be |
| 5 | Budget | A limit of 400 dollars for the pilot: twice its upper estimate. The four ceilings add up to 800, so an arm is not started if its ceiling no longer fits under what is left; that is a pause, not a failed attempt | 800, so that no pause can happen. Without any limit, step 1 can still be done |
| 6 | PR 689 and PR 691 | Do not publish 689 as a result; keep its records as a trial of the tools. Close 691 in favour of this plan | |
| 7 | Models inside CCT | Test CCT as shipped: its agents keep their own models, and the report shows tokens and cost by model | One model in every session of every arm, which changes CCT's agent files and tests something CCT does not ship |
| 8 | Who answers CCT's approval points | The customer, as now, and the report says that nobody tested at those points | A technical approver who runs a fixed short script at every such point, in every arm, with their minutes counted |
| 9 | A plain arm with CCT's money | Not in the pilot. Decide after it, when the real spend of each arm is known | A fifth arm: `plain`, told after "finished" to go on improving until it has spent what `cct-robust` spent |
| 10 | The 18 open points of [`arms.md`](arms.md) | Take its recommendations, after reading points 1, 4, 7, 13 and 14 | Answer them one by one |
