# Origin alignment check — driver-known-defects

Checked 2026-12-26 18:32 UTC by the orchestrating session (not by the owner),
after the final code review. It replaces the record of 15:06. spec.md now
also says that a file the reconciler adds does not end the supervisor (FR-7),
and that "diff reverted" needs a worktree in which git shows no change
(FR-11). Both are in the changed-files check the owner's answer names.

Origin: specs/driver-known-defects/origin/2026-12-26-owner-instruction.md
(the orchestrator's list of small known defects with no issue filed, and the
owner's answer "Yes fix them"; there is no issue)

Origin claim:
> Fix the small known defects as the next batch, with the same process, one
> pull request for the driver and one for Session Analytics. The driver half:
> with routing on, the words "rate limit" in a session's text are taken for a
> real usage limit; the supervisor's check of which files changed misses some
> renames and file names that Git puts in quotes; when you accept the review
> of a hand-made fix, the saved record is a copy of an earlier pass; a
> fragile copy step in the harness probe; one outdated line in the review
> instructions.

Working claim:
> spec.md binds the five driver items as Parts A to E, FR-1 to FR-21, in one
> phase. A: in routed mode a driver stop is read from the driver's record, so
> a stop for a person parks whatever its text quotes, and a session or
> provider failure is classified from the record's detail. B: the packet
> scope check reads paths as they are, counts a move as a removal and an
> addition, and refuses a worktree whose changes cannot be listed. C: the
> record of a recovery review a person accepted is composed from that
> review's state. D: the probe exports through an archive file and names a
> failed step. E: the review instructions say how the snapshot is made. Each
> defect was reproduced on master 19ed7b1 before it was specified.

Mismatches:
  - The Session Analytics item of the origin's list is not in this bundle.
    The origin itself splits the work into two pull requests; this is the
    driver's.
  - Part A covers every provider word the routing classifier knows (rate
    limit, quota wording, credentials, transport), not "rate limit" alone:
    the same misreading disables a profile or cools a pool, and was
    reproduced.
  - Part B also refuses a packet worktree whose changes cannot be staged or
    listed, and makes the refusal say whether the revert succeeded. The
    origin names renames and quoted names. It is the same check being blind,
    in the lines the repair rewrites, reproduced as a verified packet with a
    file outside its allowlist (spec.md, decision 4).
  - Part C also takes a passed recovery review's record from the directory
    the runner wrote to (spec.md, decision 5), and corrects the journal line
    of the same review. Same file, same fault.
  - Part E also corrects the same wording in one guide under shared/docs.
  - Not repaired: a usage limit the routing patterns do not name still parks
    under routing (spec.md, "What this does not cover"). The origin's item is
    the opposite misreading.

Verdict: aligned
Confidence: high
