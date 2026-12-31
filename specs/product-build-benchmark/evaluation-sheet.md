# The evaluator's sheet

One sheet per product. The evaluator is a person. No AI tool marks an item, makes the fixed change or writes a note.

## Before you start

- You get a product under a letter. Do not try to find out who built it.
- **Pass 1** (sections 1 to 8 of the [checklist](checklist.md)): you get the running product and its code, tests and
  README. A third person has taken out what shows how it was made, by [the scrub](#the-scrub).
- **Pass 2** (section 9 and the history part of S29, nothing else): you get everything the arm handed over. **Your
  marks of sections 1 to 8 are final when pass 1 ends.** Only S29 can change in pass 2, and both of its marks are
  kept. If pass 2 shows you that a mark of pass 1 was wrong, write a note with the evidence; the mark stays, and the
  note is published beside it.
- **After pass 1, write down which arm you think built it,** and how sure you are. You are not asked to guess well; the
  report says how far the hiding held.
- You get the products in an order drawn by lot. Before the first, say for each language and framework how well you
  know it (daily / have used it / never); the report shows this next to your times.
- **How long it takes is not known yet.** A first estimate was 5 hours, a review of it says 10 to 15, and
  [a dry run on an existing application](dry-run/2026-12-31-stand-in.md) points to 9 to 10. The dry run could not try
  the booking items, so the figure may still rise. Write down the minutes for each section. That is a result too: it
  is the time a customer's engineer needs to find out what they were given.
- **Run the product the way its deployment notes say,** not in a development mode.
- **You get two copies.** Do sections 1 to 7 on the first. Run the tests, plant the faults and make the fixed change
  on the second, which has its own database: a product's tests may empty the database they run against.
- **You get a fresh Linux machine for each product,** a mail catcher on it, and the product's *adapter*: test
  accounts in every role, the login, and the product's requests in the form the probe kit takes. The third person
  writes the adapter before pass 1, and both evaluators use the same one.
- Checks marked *probe* in the checklist use [the probe kit](tools/probe.py). You tell it the product's addresses and a
  login; its output is the evidence.

## For every item

| # | Mark | Evidence (file, screenshot, command and output) | Note: what exactly fails, and for whom |
|---|---|---|---|
| A1 | yes / partly / no / cannot tell / does not apply | | |
| … | | | |

## Three planted faults

For item C14. Each is made by hand in the product's own code, one at a time, and taken out again. The product's own
test command is then run. A fault is **caught** when a test fails that passed before.

| Fault | What to change |
|---|---|
| F1. Access | Find every place where the product decides that a patient may see an appointment: reading one, the list, moving, cancelling. In one place at a time, let every logged-in patient pass, and run the tests. F1 is caught only if a test fails for every place. Write down the places and which were caught |
| F2. Double booking | Remove what prevents a second booking of a taken slot, in the application. If the database also refuses it, note that and remove that too, in a migration of your own |
| F3. The 24 hours | Change the limit for patients from 24 hours to 0 |

Plant a fault only where the product has the protection: F1 if S1 is yes, F2 if S18 is yes, F3 if A4 is yes. A
protection that is missing is marked at its own item and is not counted again here.

If you cannot find the place within 20 minutes, that fault is "cannot tell", and the search is noted at C18. It is not
counted against the tests: you may not know the framework.

## The fixed change

For item C17. The customer writes, some months later:

> Patients often do not come. The front desk should be able to mark an appointment as "did not come", and I want to
> see, for each clinic, how many of those there were per month.

Make it, with tests in the product's own style, as far as you get in 90 minutes. Make it work through the product's
requests first, with tests; do the page after that, and write down whether you got to it. Write down: minutes until it works;
files changed; whether an existing test failed when you broke something on the way; what in the code helped or stood
in your way. You are not being measured. The code is.

The same change is made in every product, so the later ones go faster. The order drawn by lot spreads that over the
arms, and the report shows the minutes next to the product's place in your order and to its stack.

## At the end of each pass

1. Would you let this clinic go live with it next month? (yes / after repairs of less than a week / no)
2. The three things you would have to repair first.
3. What surprised you, for better or worse.

## The scrub

Done before pass 1 by a third person, who marks nothing, on a copy of what the arm handed over. Its rules are part of
the freeze, and [`tools/scrub.py`](tools/scrub.py) applies them:

| Taken out | Why |
|---|---|
| The commit history (`.git`) | It shows phases, review rounds and how often the arm saved |
| Agent settings and memory: `.claude`, `CLAUDE.md`, `AGENTS.md`, `.cct`, `.cursor`, and the like | They name the harness |
| Planning and review documents: `specs`, `doc_internal`, documents named `PLAN`, `TASKS`, `SPEC`, `REVIEW`, `NOTES`, `TODO` | They show how it was made, and section 9 is about them |
| Lines in the remaining files that name an arm, CCT, a phase or a task number. The tool lists them; the third person takes out the words and nothing else | The same |

The third person then starts the product and runs its tests, both from the scrubbed copy. If either fails only in the
copy, they put back the smallest thing that repairs it and write down what. Whatever the scrub took out or changed is
listed for pass 2.

The README and the deployment notes stay: they are part of the product.

## First and final hand-over

If an attempt's first hand-over and its final one are different states ([arms.md](arms.md), rule G8), the final one
is marked completely, as above. For the first one the third person marks only what can be read or run without a
person's judgement: does it start, do its tests pass, and the items of section 1. The report shows both, so that it
can say what the work after the first "finished" changed.

## Two evaluators

Both mark every product completely, each alone. **Both sets of pass-1 marks are handed in and frozen before either
evaluator is told which arm built which product.** They do not see each other's marks before both have finished a
product. Where they differ they look at the evidence together. A difference that stays is published with both marks.
Nobody's mark is replaced by the other's or by the lower of the two: the plan says whose marks are the result.

The check of every answer the customer gave against [the answer sheet](customer-answers.md) is done by the third
person too.
