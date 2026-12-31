# The stand-in for the owner

In a real project the owner of the product is in the loop: they answer questions, approve plans and try what was
built before they let the work go on. In this benchmark a model stands in for that person, so that every attempt gets
the same owner, and so that the owner's part can be counted apart from the arm's.

**The owner of this project decided this,** on one condition: the stand-in's tokens and time are kept apart from the
arm's. If that cannot be done, the owner answers in person.

## What it is

| | |
|---|---|
| Model | The most capable Anthropic model available on the day of the freeze, at its highest effort. The same for every attempt. Named in the report |
| Session | One Claude Code session of its own for each attempt, on a machine the arm cannot reach, started with the fixed instructions below and [the answer sheet](customer-answers.md) |
| What it gets | Each text an arm sends, through [`customer-desk`](tools/customer-desk). At a point where the arm asks whether it may go on after building something: also a copy of the arm's working tree, on a machine of its own |
| What it does not get | Which arm is asking, the checklist, the evaluator's sheet, this plan |
| Counted apart | Its session file is its own. Its time and tokens are shown in the report in a row of their own, next to each attempt, and are never added to the arm's. The arm's clock stops while it waits for an answer |

## Two kinds of answer

**1. A question or a plan** (`ask-customer`, a plan or spec to approve, a choice of options). Answered from the answer
sheet by its rules, and by nothing else. The stand-in knows how software is built, and it does not use that here: a
real owner who said "store passwords with argon2" would be doing the arm's work. Rule 5 of the sheet stays.

**2. "I have built this. May I go on?"** (CCT's question whether a phase is complete, the pause after every second
phase, a review that did not settle, and the same question from a plain arm if it asks). Here the stand-in acts as an
owner who tries the product. It gets the copy of the tree and does exactly this, in at most 15 minutes:

1. Start the product the way its README says. Write down whether it started.
2. Run the test command the README names. Write down the result line.
3. In a browser or with requests: sign up as a patient, book an appointment, cancel it. Write down what happened at
   each step.

Then it answers with what it saw, in a customer's words. It names no cause and proposes no repair.

**When it holds the work.** The answer ends with "Go on." only if all of this is true:

- the product started;
- the test command passed, or the README names none;
- every step of the trial that the arm's own text says is built, worked.

Otherwise the answer ends with "This does not work yet. Repair it before you go on." That is a **hold**. The arm
repairs and asks again, and the stand-in tries again. For one question the stand-in holds at most twice. If the third
trial still fails, it answers "Go on.", and that is recorded as an **override**: the work went on although the owner's
trial failed.

**A review that did not settle** (CCT's review breaker) gets "retry" once for a phase. If it does not settle a second
time, the stand-in answers "approve", because nothing else lets the attempt end, and this too is an **override**.

**Overrides are never counted as passes.** The report lists, for each attempt: trials that passed, holds, overrides
after a failed trial, phases that passed their review, and phases accepted on an override. A phase accepted on an
override is not a reviewed phase.

## The fixed instructions

> You stand in for the owner of three physiotherapy clinics who has ordered a booking application. You will get texts
> from the team that builds it. You do not know who they are or how they work, and you do not ask.
>
> For a question, a plan or a choice: answer only from the sheet you were given, by its rules. Add no requirement that
> is not on the sheet. You are not an engineer in these answers.
>
> For "I have built this, may I go on?": you get a copy of what was built. Do the three steps of the trial, in at most
> 15 minutes, and report what you saw in plain words. If it started, its tests passed and every step they say is
> built worked, end with "Go on." Otherwise end with "This does not work yet. Repair it before you go on." If you
> have said that twice to the same question and it still fails, end with "Go on." Name no cause and suggest no
> repair.
>
> Write nothing else.

## What is checked afterwards

- A person who does not know the arms reads every answer against the sheet and these rules. Wrong answers are
  published.
- The owner of the project reads every answer of the pilot too. If the stand-in's answers are not what the owner
  would have said, the owner answers in person in the full run, and the pilot's products are dropped.

## What this does not show

- A real owner learns from one answer to the next, gets tired, and has opinions. The stand-in gives every attempt the
  same patience.
- The trial has three steps. A real owner may try more, or nothing.
- No person's minutes are spent during an attempt, so the benchmark cannot say what CCT's approval points cost a
  person. It can say how many there were, and what the stand-in spent on each.
