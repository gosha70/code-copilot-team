# Origin alignment check — routing-dirty-packet-and-restart

Checked 2026-12-27 15:16 UTC by the planning agent (not by the owner), after the last
edit to spec.md and plan.md.

Origin:
- specs/routing-dirty-packet-and-restart/origin/2026-12-27-owner-instruction.md
  (the orchestrator's note on opening pull request 657 and the owner's
  answer, verbatim; there is no issue)

Origin claim:
> Fix both bugs: a task handed over while the main worktree has uncommitted
> changes is almost always refused; an ordinary routed run stopped just
> after a session cannot continue at the next start.

Working claim:
> spec.md binds the first as Part A (FR-1 to FR-10): the uncommitted changes
> are captured as bytes, the packet starts from the base commit with them
> applied, and the packet's work is measured, hashed, patched and reverted
> against that state. It binds the second as Part B (FR-11 to FR-17): the
> ordinary result carries the version the recovery asks for, and the
> recorded decision is applied once at the next start without starting the
> stopped attempt's session again.

Mismatches:
  - Part A goes beyond "is refused": once the recorded diff applies, the
    owner's own edits were judged as the packet's work (scope, budget,
    rewrite rule, hashes, patches). That was reproduced, and a fix of the
    refusal alone would have exposed it. It is the same bug seen from its
    other side, not a second feature.
  - Part A adds three checks its own change makes necessary: the recorded
    diff is hashed again inside a run (it now decides what the scope check
    compares with), a worktree is checked against the starting state before
    the first session, and a worktree found without a session is not used
    as found (the reuse without the recorded diff, which pull request 657's
    spec names as left open).
  - Part B goes beyond the missing key in two places that the key alone
    leaves wrong: a recorded success started a second session, and a
    recorded policy termination was called malformed. Both are "cannot
    continue correctly at the next start".
  - A result that an earlier version wrote stays refused (decision 4), and a
    packet that an earlier version built from a worktree with uncommitted
    changes stays refused (FR-9). The origin does not speak of either.
  - Untracked files and submodule changes do not travel with a packet
    (decisions 2 and 3). The origin says "uncommitted changes".

Verdict: aligned
Confidence: high
