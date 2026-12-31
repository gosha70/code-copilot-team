# What was asked for

The owner, 2026-12-30, on the small run of issue 658:

> What type of benchmarks we can conduct showing more fare insightful effort distribution and evaluating results not only
> by looking at the code, but manually. My concern is that we concluded the plane agent is better; but I saw none of the
> facts of what it did better: if you ask me and Ford company to build a new car; I can put a car which will drive in a
> few month (but it will be not safe and with a lot of missing critical functionalities of new cars), but for Ford - it
> might take years and a lot of money

The review that the owner passed on, 2026-12-31:

> On designing the harder benchmark next: yes, that is the step I argued for. A written plan with no paid runs is the
> right size. Three things I would want it to fix before any run:
>
> * Attempts per task: more than one per arm, so a difference can be told from chance.
> * Rating rules: the severity definitions and who rates, written down before any results exist.
> * Human judges: who they are and what they are shown, since "people using the results" is the part the first run
>   lacked.

The review of the first draft, passed on by the owner on 2026-12-31:

> * Fix before any paid run: a rule for stopped attempts. A CCT attempt that stops midway has all its remaining wishes
>   counted as problems, and that alone could decide the main result.
> * Four smaller fixes: a rule for "no better than the same-budget arm"; identical wording and mechanism for asking the
>   customer, in every arm; an answer rule for broad questions such as "anything else?"; the four-per-arm row of the
>   power table, which should read 0%.
> * Two suggestions: run more plain attempts, since they are cheap, and price the defect hunt in the pilot.
> * Housekeeping: move the plan to its own PR so PR 689 can merge.
