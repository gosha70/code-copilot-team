# Origin alignment check — vscode-review-companion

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
> an editor tab, opens the spec and the run's evidence files as editor tabs,
> shows what the run waits for as read-only text, and can type one of two
> existing command shapes into a terminal without running it. It talks only
> to the loopback API and Studio with `GET`, writes nothing, starts nothing
> and decides nothing. It is run inside a real VS Code by the gate.

Mismatches:
  - None against the extension the issue describes.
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

What changed since the last record: where the extension places a command.
FR-9 said the chosen text is typed into the active terminal, or into a new
one named `CCT review` when none is active. The phase's reviewer raised,
four rounds running, that this types the relative resume command into
whatever terminal the person has in front, whatever its directory. That is
right, and the build's sessions could not change the spec sentence that
asked for it. FR-9 now says the text is typed into a terminal the extension
owns, opened in the run's workspace folder (created when there is none or it
was closed, reused otherwise), never into a terminal of the person's. It is
still typed without a line end, so the extension still runs nothing, which
is what the issue asks: the companion offers the existing commands and adds
no decision path of its own. plan.md's design sentence and in-editor check 7
follow.

The verdict stands.
