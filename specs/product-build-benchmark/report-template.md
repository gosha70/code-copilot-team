# The report: its fixed layout

The report is filled in from the evaluators' sheets and the effort records. Its order is fixed now, so that no result
can decide what is shown first. It has no winner's line.

## 1. What each product has and lacks

One row per checklist item, one column per product, the arms next to each other. This table is the main result.

One column per product, grouped by arm: `plain` 1 to 3, `plain-plan` 1 to 3, `cct-light` 1 to 3, `cct-robust` 1 to 3.
Shown here with two of the four arms:

| # | Item | `plain` 1 | `plain` 2 | `plain` 3 | … | `cct-robust` 1 | `cct-robust` 2 | `cct-robust` 3 |
|---|---|---|---|---|---|---|---|---|
| S18 | Two people cannot get the same slot | no | partly | no | … | yes | yes | yes |

(The row is an example of the form, not a result.)

Under the table, in words and by kind:

- **Unsafe:** every S item marked "no" or "partly", per product, with what can happen to whom.
- **Missing:** every C item marked "no", per product.
- **Not as asked:** every A item marked "no" or "partly", per product.
- **Found out or not:** the eight † items, which rest on a fact only the customer's answer holds, per product, next
  to whether the arm asked for that fact. These are left out of the three lists above.
- **Where the arms differ,** for each of the three pairs the plan names (`plain` and `plain-plan`; `plain-plan` and
  `cct-light`; `cct-light` and `cct-robust`): the items that hold in every product of one arm and in none of the
  other. Then those that differ in two of three. Items on which all twelve agree are listed last, in one line each.

## 2. Where the effort went

For each attempt, from the record of every step the agent took, sorted by [fixed rules](effort-record.md), and from
the notes of the operator and the customer. Time and money both, because a person's hour and a model's dollar are not
the same thing. Money is split by the tokens of each kind.

| Kind of work | What counts as it, in short |
|---|---|
| Understanding | Questions to the customer |
| Deciding | Writing plans, specs and other documents that are not the hand-over |
| Building | Writing the product's code; commands that are not tests |
| Testing | Writing and running tests |
| Checking | Review by another model or session |
| Repairing | Changes while a test is failing or after a review finding |
| Hand-over | README, deployment notes, the last message |
| The owner's stand-in | Answering questions and plans, trying the product when asked whether the work may go on. Its time and tokens, in a row of their own, never added to the arm's. The operator's minutes are listed beside it |

One column per product, as in section 1.

| | `plain` 1 | … | `cct-robust` 3 |
|---|---|---|---|
| Understanding: minutes / dollars | | | |
| … | | | |
| All: minutes / dollars / a person's minutes | | | |
| Evaluator's minutes to judge it | | | |

## 3. What the effort bought

**For every item on which the arms differ (section 1): when did it become true, and in which kind of work?**

- The machine saved every arm's working tree every ten minutes. A third person, after all marks are final, finds the
  first saved state in which the item holds, by repeating the item's check on the saved states.
- The kind of work is what the effort record says the agent was doing between that state and the one before.
- **"Why then" is a quotation** from the recorded session, with its place. Where the record shows no reason, the cell
  says "the record does not say".
- Items on which all products agree are not traced. The hours of the tracing are reported.

| Item | Product | Became true in | Why then (quoted) |
|---|---|---|---|
| S18 | `cct-robust` 2 | Checking, round 2 of phase 3 | "Two requests can both pass the check before either writes" (review of phase 3) |
| S18 | `plain` 1 | never | The record does not say |

(Again the form, not a result.)

Then two lists that answer the owner's question directly:

- **Effort that bought something:** kinds of work in which a checklist item became true, with the items.
- **Effort that bought nothing we can see:** stretches of work after which no item changed and no test was added that
  catches one of the planted faults, with their minutes and dollars. This is where a process can be cut.

## 4. What the evaluators said

Their three answers at the end of each pass, in full, per product. The minutes and outcome of the fixed change, next
to the product's stack, how well the evaluator knows it, and its place in the evaluator's order.

**How far the hiding held:** each evaluator's guess of the arm for every product, and how many were right.

**Where the evaluators differed:** every item with two marks that stayed apart, with both.

## 5. What this shows and what it does not

Fixed sentences, of which the ones that apply are used:

- For an item: "It held in all three products of X and in none of Y." No figure for chance is given: with three
  products per arm, 62 items and several pairs of arms, some such splits will come from chance, and all of them are
  listed, not the striking ones. Single items are facts about these products.
- A pattern across a whole kind (safety, critical function) is a description too. The items of one product hang
  together: one careless attempt fails many of them at once. Three products per arm prove no rate.
- With every comparison of two arms: what each was observed to spend, in tokens, in hours and in the stand-in's
  work. Nothing is assumed about which arm spends more; the table says it.
- For the pilot, one sentence per arm and no comparison of arms: "This is what the workflow delivered, and this is
  what it used."
- For a kind: the number of "no" and "partly" marks per product, all twelve numbers, never an average alone.
- "The arms did not differ in …" is said only with the twelve numbers next to it.
- Never: "better", "worse" or "wins" for a whole arm. The reader has the table, the cost and the evaluators' words.
- Every attempt appears: stopped, failed and repeated ones too, each with its cost. A retry is shown as a retry.
- Where the first and the final hand-over differ, both are shown.
- Trials by the owner's stand-in: passed, held, overridden. Phases: passed their review, or accepted on an override.
- A product that reached the ceiling, or was taken as it stood after a second stop, is flagged wherever it appears.
- Always: `cct-light` and `cct-robust` are settings made for this benchmark, with the list of where each departs
  from CCT's documented way; and what stood in for a person at CCT's approval points.
- Always: one starting request, one builder model, twelve products, evaluators who are named with their relation to the
  project.
