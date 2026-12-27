# Origin alignment check — packet-check-hidden-changes

Checked 2026-12-27 00:01 UTC by the planning agent (not by the owner), after
the last edits to spec.md and plan.md. It is the only record: two earlier
ones of the same evening were replaced by it.

Origin: specs/packet-check-hidden-changes/origin/2026-12-26-owner-instruction.md
(the orchestrator's summary of what the reviews of pull request 655 found,
its question "Should I start on that PR?", and the owner's answer "Start that
PR"; there is no issue)

Origin claim:
> Fix, in one pull request, the ways a delegated task could still get a
> change past the changed-files check: hiding a file or an edit through Git's
> own settings; adding a nested repository; writing a protected test file's
> name in capitals, on a disk that ignores case. Together with the unchecked
> move in the review before landing.

Working claim:
> spec.md binds this as Part A (FR-1 to FR-11) and Part B (FR-12), in one
> phase. A: every git command the supervisor runs on a packet worktree uses
> a git directory the supervisor makes itself, so the worktree's index, its
> ignore and attribute files, the repository's configuration, hooks and
> replaced objects no longer decide what is listed, hashed, patched or
> reverted; a `.git` entry below the top, content in a submodule directory
> and a changed git rule file are refused; protected names are compared
> without letter case. B: the review before landing stops when its earlier
> review cannot be moved aside. Each defect was reproduced on master
> bd5cf62 before it was specified.

Mismatches:
  - Part A covers the class, not only the three examples the origin names:
    every piece of git state in the worktree, its git directory and the
    repository's shared git directory that the same two listing commands
    read (configuration, included and per-worktree configuration, sparse
    checkout, replaced objects, a replaced `.git` file, filters and monitor
    programs). They are the same defect, in the same lines, and each was
    reproduced.
  - Part A also moves the revert of a refused packet to the same git
    directory and makes "diff reverted" depend on a new listing. Reproduced:
    with a replaced `.git` file the revert moved the main branch, and with a
    hidden file the refusal claimed a revert that left the file.
  - Part A refuses, before any session, a repository whose fresh checkout
    does not read back as its commit without the repository's own git
    settings (FR-9). That is a consequence of no longer reading those
    settings, turned into a clear refusal; it narrows where delegation works
    (spec.md, "What this changes for a repository", and decision 1).
  - A packet can no longer change `.gitignore` or `.gitattributes`, nor add
    one to a directory the base commit has, and files only
    `.git/info/exclude` ignores count as changes (decisions 2 and 3). The
    origin does not name these; they follow from "hiding a file through
    Git's own settings".
  - One way of hiding is reported instead of refused: a new directory that
    ignores its own content, because tool caches (pytest's) are made that
    way (decision 3). spec.md says so under "What stays possible".
  - Not repaired, and said so in spec.md ("What stays possible"): ignored
    files stay in the worktree during the delegate round's verifiers; a
    planted configuration or hook is still read by every other git command
    in the repository; nothing outside the packet worktree is checked.

Verdict: aligned
Confidence: high
