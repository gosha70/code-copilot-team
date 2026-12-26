# The owner's instruction for this batch (2026-12-25)

Given to the orchestrating session, verbatim:

> continue working on the next issues. You are allowed to init a group of
> agents - each group works on each issue: you can use Fable for plan and
> final CR; otherwise - use Opus 5.6 with appropriate effort

What the orchestrating session asked of the planner for the second part of
issue 649 (its words, not the owner's), in short: plan it as feature
`completion-claim-label` on branch `feature/649-completion-claim-label`,
stacked on `feature/649-false-completion-rate`. Keep it to the smallest thing
that makes the estimate possible and honest: the labels (argue two against
one), the human side, the agreement figure computed the way the existing
labels compute it, and a report line that never shows the estimate without
the agreement and the counts, or that says there is not enough data.
Everything that needs a judge run or labels typed by a person is the owner's:
write it as a short, exact procedure with the cost to expect as far as the
repository's own records allow, and do not run it. Reuse the existing label
list, rubric file, prompts and pages; no new page. Say what happens to
existing judge results and human labels in a store when the label list grows;
labels a person typed must not be lost silently. Nobody merges but the owner.
