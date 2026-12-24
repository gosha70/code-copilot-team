# The instruction this plan was written under

Recorded 2026-12-24 by the planner. The planner did not hear the owner
directly: this is the instruction as the batch's planner brief and the
planner's task state it.

The batch (planner brief of 2026-12-24):

> The owner's instruction for this batch (2026-12-24): auto-build every open
> issue that has no assignee, three issues at a time. [...] The owner reviews
> the pull requests by hand in the morning. Nobody answers questions tonight,
> and nobody merges.

The task given to this planner for issue #532:

> What remains of the issue's acceptance items is everything that says "from
> the editor": the thin VS Code companion extension. The owner has told the
> orchestrator to stop holding this issue and build it. Plan the extension so
> that the pull request can close #532 if every remaining acceptance item is
> honestly met; otherwise `pr.closes` is `"none"` and the spec says what is
> left.

> The earlier plan left the extension out because an extension that never
> ran in an editor is an unverified claim. That reason must be answered, not
> repeated: the extension must be run in a real VS Code during the build, by
> an automated extension test. [...] Launch only a separate test instance
> with its own throwaway `--user-data-dir` and `--extensions-dir` under a
> temporary directory [...] Never touch the owner's VS Code profile,
> settings, installed extensions or open windows; never use `osascript` or
> anything that drives the desktop. [...] a timeout that kills the instance
> by its own process id, never by name.

> Keep it thin, as the issue says. The extension is a companion to what
> exists: find the feature and run for the open workspace, open the review
> page and the evidence files in the editor, show the existing CCT commands
> (`/review-decide`, the sign-off line, the resume command) as text or as
> commands that put text in a terminal for the person to run. It must add no
> decision path of its own and imply no enforcement: it never writes the
> ledger, never runs `review-decide` or `--resume` by itself. It talks only
> to the local Session Analytics API that the review view already uses, or
> reads the ledger files read-only.

> `test.command` must build the extension, run its unit tests and run the
> in-editor test above, and must still pass on a machine where VS Code is not
> installed only if that is honest (CI has no VS Code: decide whether CI
> skips the in-editor test visibly or installs what it needs, and say which;
> a silent skip is not a pass).

Also from the brief: no agent of this batch can edit a file under a
`.claude/` directory, and a build session must not edit `spec.md` or
`plan.md`.
