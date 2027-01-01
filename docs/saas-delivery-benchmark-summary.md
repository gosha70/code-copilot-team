# SaaS delivery benchmark: one-page summary

One small comparison of Code Copilot Team (CCT) with a plain coding agent, for engineering leaders: six small SaaS tasks, one attempt each, in December 2026.

**On these six tasks CCT gave no better result than the plain agent, and it took longer.** The tasks were small and already well specified, and the plain agent passed every hidden check on all of them. If your work looks like that, this run gives you no reason to use CCT.

CCT is made for something else: teams that want a spec and a plan agreed first, and each step tested and reviewed against them. This run did not test whether that pays on larger work.

| Six tasks, one attempt each | Plain agent | Plain agent, asked to check its work | CCT |
|---|---|---|---|
| Requirements met at the end | 39 of 39 | 39 of 39 | 39 of 39 |
| Tasks delivered | 6 of 6 | 6 of 6 | 5 of 6 |
| Median time to delivery | 3.6 min | 5.5 min | 15.6 min, over the 5 delivered |
| Without T10: requirements met | 32 of 32 | 32 of 32 | 32 of 32 |
| Without T10: tasks delivered | 5 of 5 | 5 of 5 | 4 of 5 |
| Without T10: median time to delivery | 3.2 min | 5.8 min | 17.2 min, over the 4 delivered |

**"Met" means that our hidden checks for the requirement passed.** It is not proof that the requirement holds in every case: on one task an agent named a gap in its own work that the checks did not notice.

**Why there are figures without T10.** CCT's attempt at that task is marked as possibly contaminated: a text in it matches a text of the hidden checks. We think this is a false alarm, but the transcript is not published, so you cannot check that. The conclusion is the same without it.

## Quality

On these six tasks, with `claude-opus-5-6`, CCT's results met 39 of 39 requirements and the plain agent's 39 of 39. When they first said "finished", the plain agent already met 39 of 39, and CCT 33 of 33 in the five attempts that got there; on the sixth it stopped before. **The limit:** the tasks, or our checks, were too easy to separate the two. This does not show that they are equal on harder work, and it says nothing about how easy the code is to maintain.

After the run, AI testers who did not know which version was whose attacked the final code of all three. Beyond the defects that all versions or the starting project have, they found 6 in the plain agent's code, 7 in that of the agent asked to check its work, and 5 in CCT's. Without the task that CCT left unfinished it is 3 each. **The limit:** with one attempt per task this is no ranking. More is in [the report](saas-delivery-benchmark.md#a-defect-hunt-after-the-run).

## Delivery

CCT delivered 5 of 6 tasks and the plain agent 6 of 6. On the sixth, CCT stopped because a test it had written itself failed, and nobody was there to decide. Its code passed every hidden check all the same. Whether that test found a real problem is still [to be examined](saas-delivery-benchmark.md#open-question-t4-under-simultaneous-calls). **The limit:** the difference is one attempt, which chance alone can make.

## Review and extra work

CCT took 111.8 minutes for the six tasks against 19.9, and its builder wrote 403,934 output tokens against 96,404. Planning took 43.1 of those minutes. In the CCT arm, the first review sent back 4 of 14 phases. At the first "finished" its attempts met 33 of 33 requirements, and at hand-over 33 of 33. **The limit:** the briefs were finished before the run, so CCT planned work that was already planned. How long a person needs to read the results was not measured.

## Three kinds of evidence, kept apart

| Kind | What there is |
|---|---|
| This controlled run | The figures above |
| Historical | In an earlier group of 19 features built with CCT, 9 were sent back at their first independent review: first-pass review rejection in a historical cohort of 19 features, with no control arm. It is not a rate of defects, and it cannot be compared with this run |
| From other teams | None yet. There is a [guide](saas-delivery-benchmark-partner-guide.md) for teams that want to try it |

Every figure is in the [full report](saas-delivery-benchmark.md), with each attempt, the odd cases, and the command that prints the figures from the records.
