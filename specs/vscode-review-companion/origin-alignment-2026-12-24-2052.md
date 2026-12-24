# Origin alignment check — vscode-review-companion

Checked 2026-12-24 (UTC time in the file name) by the orchestrating session
of the batch (not by the owner), after the code review of the built branch.
It replaces the record of 15:23 local time, which went stale when the review
fixes (commit 8591cdf) changed spec.md and plan.md.

Origin alignment check — vscode-review-companion

Checked 2026-12-24 by the orchestrating session of the batch (not by the
owner), after the build's review of phase 1 stopped at its limit. It
replaces the earlier record of the same day, which went stale when the fix
(commit 503751c) corrected FR-9 in spec.md and two sentences of plan.md.

Origin: issue #532 (`origin/2026-12-24-issue-532.md`, read in full; open, no
assignee, no comments), and the task this plan was written under
(`origin/2026-12-24-task-instruction.md`). The issue's first step is merged
(`specs/ide-review-view/`); this feature is its second.

Origin claim:
> "Then add a thin VS Code companion extension that identifies the
> workspace/feature and opens that view, the relevant source locations, and
> existing CCT commands. The extension displays the authoritative state;
> CCT's runtime continues to own execution, policy, gates, and review
> decisions." "No new approval path can skip CCT's existing audit record or
> safety checks." "The IDE extension does not imply runtime enforcement
> where CCT has none." "Keep local data local."

Working claim:
> A VS Code extension with no runtime dependency, in
> `packages/vscode-review-companion/`. It finds the workspace's runs in the
> auto-build ledger (read-only), opens the Studio's review page of a run in
> an editor tab, opens the spec, the run's evidence files and the files the
> run changed as editor tabs,
> shows what the run waits for as read-only text, and can type one of two
> existing command shapes into a terminal without running it. It talks only
> to the loopback API and Studio with `GET`, writes nothing, starts nothing
> and decides nothing. It is run inside a real VS Code by the gate.

Mismatches:
  - None against the extension the issue describes.
  - Changed files open as they are now, not as a diff, and only when the
    API can list them (the project is a git work tree that holds the phases'
    commits). The issue asks for links to them.
  - MVP acceptance item 5 (a sample feature demonstrating a cycle) stands on
    the committed sample run of the first step, driven from the editor by a
    test, not on a live cycle. The first step's spec already said so; this
    spec repeats it beside the item and names it as a reason the owner may
    prefer to leave the issue open.
  - The extension is verified on one VS Code version on macOS; CI does not
    run it in an editor. The issue asks for no particular platform coverage;
    the spec states the limit.
  - "Support for other editors can follow": not built, as the issue defers
    it.

Verdict: aligned
Confidence: high

What changed since the last record: the code reviewer showed that the
earlier record was wrong to say there was no mismatch. The issue's
acceptance item 1 asks for links to the changed files, and the extension
could not open them. It now can: FR-18, a sixth command that lists the
record's changed files by phase and opens one, refusing any path that leaves
the workspace. The item 1 row of spec.md and plan.md say so. FR-4 gives the
page request a longer limit, FR-9 refuses a feature id that starts with `-`,
and FR-10 says that opening a terminal starts the person's shell.

The verdict stands, now with item 1 met.
