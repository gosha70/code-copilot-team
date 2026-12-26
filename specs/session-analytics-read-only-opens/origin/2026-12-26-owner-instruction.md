# Owner's instruction, 2026-12-26

Orchestrator's message to the owner (the part this feature comes from):

> **Small known defects, with no issue filed**
> - **Auto-build driver and supervisor:**
>   - With routing on, the words "rate limit" in a session's text are taken for a real usage limit.
>   - The supervisor's check of which files changed misses some renames and file names that Git puts in quotes.
>   - When you accept the review of a hand-made fix, the saved record is a copy of an earlier pass.
> - **Session Analytics:** some pages that only read still open a store in a mode that can create or change it. #650 fixed the graph store in the status check, but not the others.
> - **Smaller:** a fragile copy step in the harness probe, and one outdated line in the review instructions.
>
> Should I fix these small defects as the next batch, with the same process and one PR for the driver and one for Session Analytics?

The owner's answer, verbatim:

> Yes fix them

"The same process" is the owner's instruction of 2026-12-25, verbatim: "It is merge continue working on the next issues. You are allowed to init a group of agents - each group works on each issue: you can use Fable for plan and final CR; otherwise - use Opus 5.6 with appropriate effort".

No issue is filed for these defects. They were disclosed as left open in pull requests #647, #648, #650 and #651.
