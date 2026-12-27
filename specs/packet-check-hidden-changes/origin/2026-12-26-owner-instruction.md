# Owner's instruction, 2026-12-26 (second)

Orchestrator's message to the owner:

> **What I could do next:** the reviews of #655 found ways a delegated task could still get a change past the changed-files check:
> - hiding a file or an edit through Git's own settings
> - adding a nested repository
> - writing a protected test file's name in capitals, on a disk that ignores case
>
> These aren't new, and they matter only if you hand tasks to less trusted models with `--delegate`. I'd fix them in one PR, together with the unchecked move in the review before landing.
>
> Should I start on that PR?

The owner's answer, verbatim:

> Start that PR

No issue is filed. The gaps are listed in pull request #655 under "Known and left open".
