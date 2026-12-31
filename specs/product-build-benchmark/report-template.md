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
- **Where the arms differ,** for each of the three pairs the plan names (`plain` and `plain-plan`; `plain-plan` and
  `cct-light`; `cct-light` and `cct-robust`): the items that hold in every product of one arm and in none of the
  other. Then those that differ in two of three. Items on which all twelve agree are listed last, in one line each.

## 2. Where the effort went

For each attempt, from the records of its sessions and from the operator's notes. Time and money both, because a
person's hour and a model's dollar are not the same thing.

| Kind of work | What counts as it |
|---|---|
| Understanding | Questions to the customer, reading the answers, writing down what is wanted |
| Deciding | Design, plan, the choice of stack and structure |
| Building | Writing the product's code |
| Testing | Writing and running tests, trying the product |
| Checking | Review by another model or session, and reading its findings |
| Repairing | Changes after a failed test or a review finding |
| Hand-over | README, deployment notes, the last message |
| A person | Answering questions, approving a plan, restarting a stopped run. Minutes of a person, listed apart |

One column per product, as in section 1.

| | `plain` 1 | … | `cct-robust` 3 |
|---|---|---|---|
| Understanding: minutes / dollars | | | |
| … | | | |
| All: minutes / dollars / a person's minutes | | | |
| Evaluator's minutes to judge it | | | |

## 3. What the effort bought

For every item on which the arms differ (section 1), and for every S item: **when did it become true, and in which
kind of work?** The evaluator finds the first commit, or the first saved state, in which the item holds, and the
session that made it.

| Item | Product | Became true in | Why then |
|---|---|---|---|
| S18 | `cct-robust` 2 | Checking, round 2 of phase 3 | The reviewer wrote that two requests could pass the check together; the builder added a constraint |
| S18 | `plain` 1 | never | The arm tested one booking after another |

(Again the form, not a result.)

Then two lists that answer the owner's question directly:

- **Effort that bought something:** kinds of work that made a checklist item true, with the items.
- **Effort that bought nothing we can see:** sessions after which no item changed and no test was added that catches
  one of the planted faults. This is where a process can be cut.

## 4. What the evaluators said

Their three answers at the end of each pass, in full, per product, and the minutes and outcome of the fixed change.

## 5. What this shows and what it does not

Fixed sentences, of which the ones that apply are used:

- For an item: "It held in all three products of X and in none of Y." With three products per arm, chance alone gives
  such a split between two arms for a given item once in ten times, and there are 62 items and three pairs of arms;
  so single items are facts about these twelve products, and only a pattern across a whole kind (safety, critical
  function) says something about the arms.
- For a kind: the number of "no" and "partly" marks per product, all twelve numbers, never an average alone.
- "The arms did not differ in …" is said only with the twelve numbers next to it.
- Never: "better", "worse" or "wins" for a whole arm. The reader has the table, the cost and the evaluators' words.
- Always: one starting request, one builder model, twelve products, evaluators who are named with their relation to the
  project.
