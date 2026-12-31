# Origin alignment check: product-build-benchmark

Date: 2026-12-31 17:00 UTC

## Origin sources read

- Issue 658 of this repository, its whole body.
- `origin/2026-12-31-owner.md`: the owner's words on what the benchmark must be, on the arms, on money, and on who
  answers when an arm waits for a person.

## Origin claim

From the owner: a benchmark "showing more fare insightful effort distribution and evaluating results not only by
looking at the code, but manually", because "I saw none of the facts of what it did better", with the comparison of a
car that drives but is "not safe and with a lot of missing critical functionalities". From issue 658: a reproducible
comparison of a native workflow and CCT that retains every attempted run, reports requirement coverage "at first
declared completion and at final handoff", separates review findings from confirmed defects, reports tokens and time
and no invented savings, and starts with a no-spend step before any live run.

## Working claim

One whole product is built from a customer's few sentences by four workflows (two native, two of CCT). A person marks
each product by hand against a checklist of what was asked, what is unsafe and what is missing, with evidence. Every
step of every attempt is sorted into a kind of work. The report shows the products side by side, the effort by kind
and what the effort bought, with no winner. Nothing billed is spent, and no attempt runs before the owner's "go".

## Mismatches

- **One product, not five to ten bounded features.** Issue 658 proposes a suite of small features. The owner later
  rejected that scale ("nothing close to the reality and industry standard") and asked for a whole product. The plan
  follows the owner's later words.
- **Judged by hand, not by executable checks.** Issue 658 prefers "executable acceptance evidence and deterministic
  scoring". The owner asked for evaluation "manually". The plan keeps scripts only where a check needs many requests.
- **Repetitions.** Issue 658 proposes at least three per task and arm. The plan decides between two and three after
  the pilot, from the evaluators' hours.
- **The existing benchmark harness is not reused.** Issue 658 asks to use `benchmarks/` and Session Analytics. This
  directory brings small tools of its own. Whether they move into the harness is open.
- **Tokens are also shown as dollars.** Issue 658 says to "report tokens and time rather than inventing dollar
  savings". The plan prices tokens with one table as a common measure and claims no saving. Tokens are shown too.
- **Not in this plan:** the one-page summary for SaaS readers and the guide for design partners of issue 658.
- **In line with issue 658 after the review of PR 692:** every attempt is kept; first and final hand-over are both
  recorded; overrides are counted apart from reviews that passed; the run's settings are pinned in one manifest.

The first two are deliberate and follow the owner's own later instruction. The others are narrowings that the owner
has not ruled on one by one.

Verdict: aligned
Confidence: medium
