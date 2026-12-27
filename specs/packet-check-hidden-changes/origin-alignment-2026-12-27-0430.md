# Origin alignment check — packet-check-hidden-changes

Checked 2026-12-27 04:30 UTC by the building agent of the addition (not by the owner),
after the last edit to spec.md. It follows the record of 2026-12-27 00:01,
which covers the feature as first planned and still holds for it.

Origin:
- specs/packet-check-hidden-changes/origin/2026-12-26-owner-instruction.md
- specs/packet-check-hidden-changes/origin/2026-12-27-planted-settings.md
  (the external reviewer's text, pasted by the owner as the answer to the
  orchestrator's question whether to add the check of planted settings to
  this pull request)

Origin claim:
> Fix, in one pull request, the ways a delegated task could still get a
> change past the changed-files check, together with the unchecked move in
> the review before landing. And, added after the build: record the
> repository's git settings and hooks before a delegated or reconciling
> session, compare them after it, refuse and report a difference, covering
> every place a setting can hide; and refuse a git older than 2.29 clearly
> at the start.

Working claim:
> spec.md binds the first part as before (FR-1 to FR-15). The addition is
> FR-16 to FR-20 and SC-25 to SC-30: the settings are recorded before each
> packet session and compared after it and after the verifiers, before the
> supervisor's next git command on the repository; a difference refuses the
> packet, names the files, says that nothing was undone and which files to
> inspect first. FR-21 and SC-31 are the refusal of an old git. "What stays
> possible" says that this detects and does not prevent.

Mismatches:
  - The settings covered go beyond the origin's list by what sends git to
    another git directory (a `commondir` file, the `.git` file of a linked
    worktree or a submodule) and by the submodules' git directories. Each
    was seen to run a planted program from a plain `git diff` in the main
    worktree. The origin asks for "every place".
  - A packet refused for its settings is judged again by the next
    `--delegate`, without a new session (decision 10). The origin accepts
    "one rerun" as the cost and does not say what the rerun does. It needed
    the packet attempt's result to carry the `schema_version` that the
    recovery asks for.
  - A routed run without `--delegate` or `--reconcile` also compares when it
    finds the record of a killed supervisor (decision 11).
  - The scenarios that hide a change through a git setting now take two
    runs: the first is refused for the setting, the second, with the setting
    left in place, for the hidden change.
  - The redesign that would end the class (a packet in a clone of its own) is
    not here: the external reviewer asked for an issue instead.

Verdict: aligned
Confidence: high
