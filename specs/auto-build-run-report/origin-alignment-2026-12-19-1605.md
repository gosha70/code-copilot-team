# Origin alignment check — auto-build-run-report

Checked 2026-12-19, after the build, and again after its first review: the
report of a termination is now decided after the artifact commit, which can
move the branch head. Checked once more after the full suite: two existing
checks on commits after a termination were made precise. The scope did not
change.

Origin: issue #570, and the owner's approval of the spec on 2026-12-19.

Origin claim:
> At termination, on every outcome, render a run report from the ledger:
> outcome and resumability, per-phase results with cost and time,
> escalations and who resolved them, action items for a human, evidence
> links. Extend automation-summary.md and keep its lines. Ledger only,
> deterministic, renders on partial ledgers, says where cost is missing.

Working claim:
> The build matches FR-1..FR-11. Two things were added while building and
> are in the plan and the spec: a fifth ledger field (`resumable` in
> termination.json, because the branch state that decides it is not in the
> ledger), and two kinds of entry under "For a person to do" (the branch to
> review when no PR was opened, and the next step after a stop). No gate,
> cap, park reason or resume rule changed.

Verdict: aligned
Confidence: high

Checked by re-reading issue #570 and the approved spec against the diff.
