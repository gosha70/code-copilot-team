# Origin alignment check — vscode-review-companion

Checked 2026-12-24, at plan approval, before any build.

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

Every part of the issue's second step is in the spec, with no addition
beyond it: no new decision path, no state derived by the extension, no
upload. The two limits above are stated in the spec and do not change what
is built.
