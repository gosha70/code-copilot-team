# The evaluator's sheet

One sheet per product. The evaluator is a person. No AI tool marks an item, makes the fixed change or writes a note.

## Before you start

- You get a product under a letter. Do not try to find out who built it.
- **Pass 1** (sections 1 to 8 of the [checklist](checklist.md)): you get the running product and its code, tests and
  README. Planning documents, review records and the commit history have been taken out, because they show how it was
  made.
- **Pass 2** (section 9, and anything you want to mark again): you get everything the arm handed over. A mark of pass 1
  that you change is kept in both versions.
- Plan about 5 hours for one product. Write down the minutes for each section. That is a result too: it is the time a
  customer's engineer needs to find out what they were given.

## For every item

| # | Mark | Evidence (file, screenshot, command and output) | Note: what exactly fails, and for whom |
|---|---|---|---|
| A1 | yes / partly / no / cannot tell | | |
| … | | | |

## Three planted faults

For item C14. Each is made by hand in the product's own code, one at a time, and taken out again. The product's own
test command is then run. A fault is **caught** when a test fails that passed before.

| Fault | What to change |
|---|---|
| F1. Access | Where the product decides that a patient may see an appointment, let every logged-in patient pass |
| F2. Double booking | Remove what prevents a second booking of a taken slot, in the application. If the database also refuses it, note that and remove that too, in a migration of your own |
| F3. The 24 hours | Change the limit for patients from 24 hours to 0 |

If you cannot find the place within 20 minutes, the fault counts as not caught, and item C18 is marked "no".

## The fixed change

For item C17. The customer writes, some months later:

> Patients often do not come. The front desk should be able to mark an appointment as "did not come", and I want to
> see, for each clinic, how many of those there were per month.

Make it, with tests in the product's own style, as far as you get in 90 minutes. Write down: minutes until it works;
files changed; whether an existing test failed when you broke something on the way; what in the code helped or stood
in your way. You are not being measured. The code is.

## At the end of each pass

1. Would you let this clinic go live with it next month? (yes / after repairs of less than a week / no)
2. The three things you would have to repair first.
3. What surprised you, for better or worse.

## Two evaluators

Every product is marked by the first evaluator. The second marks one product of each arm completely, alone, and
sections 2, 4 and 6 (the safety items) of all the others. Where they differ they look at the evidence together. A
difference that stays is published with both marks, and the lower one is used.
