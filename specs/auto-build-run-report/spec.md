---
feature_id: auto-build-run-report
spec_mode: lightweight
status: approved
date: 2026-12-19
issue: https://github.com/gosha70/code-copilot-team/issues/570
---

# Spec: one report per auto-build run

## Why now

When a run ends, what it decided, what it cost and what a person still has
to do is spread over about ten ledger files. The PR links
`automation-summary.md`, which holds a line per phase and a closing line.
`docs/auto-build.md` says that file repeats the metered/estimated cost
split; no summary the driver has written does.

## User scenarios

- **US1.** I open the PR of a landed run and read, from the summary it
  links, the outcome, each phase's review and cost, every escalation and
  how it was resolved, and what is left for me to do.
- **US2.** A run stops early. The terminal and the notification name one
  file that says why, whether `--resume` can continue it, and what to do.
- **US3.** I resume that run. The report has not changed the branch or the
  worktree, so `--resume` behaves exactly as it does today.

## Requirements

- **FR-1 One renderer, from the ledger only.** One function renders the
  report from the run's ledger directory. It makes no LLM, network or `gh`
  call, and the same ledger gives the same bytes.
- **FR-2 The ledger copy, at every stop.** Landed, parked, terminated,
  aborted and milestone-paused runs write `<ledger>/run-report.md`,
  replacing the last one. The terminal line and the notification of a stop
  name its path.
- **FR-3 The committed copy, only where a commit is safe.** The report is
  also placed in `automation-summary.md`, between two marker comments and
  replaced in place, when the run lands, and when it terminates for a
  reason `--resume` refuses on a branch the driver owns and may commit to.
  Parks, milestone pauses and resumable terminations do not touch the file:
  they need a clean worktree or an unmoved branch head to resume.
- **FR-4 Nothing that reads the summary breaks.** Existing per-phase,
  checkpoint, sign-off, "Run complete" and "Outcome:" lines stay as they
  are, outside the markers. Ledger text is flattened to one line, so it can
  never be read as an `approved-by:` line or a checkpoint. The PR body's
  link does not change.
- **FR-5 Sections**, in this order, each present even when it is empty:
  1. *Outcome*: the driver's own status and reason, whether the run can be
     resumed, branch, PR, and earlier terminations of the same run.
  2. *Phases*: title, status, review verdict and rounds, fix sessions, the
     escalation id of a bypass, cost, elapsed time.
  3. *Cost*: metered, estimated and total against the cap.
  4. *Verification*: each requirement green, failed or not run.
  5. *Escalations*: reason, phase, open or resolved, by whom, and how.
  6. *For a person to do*: FR-8.
  7. *Evidence*: FR-9.
- **FR-6 Cost and time per phase.** The ledger has only run totals today.
  The driver records the totals and the time when a phase first starts and
  when it is done. A phase's cost is the difference, so the phases plus the
  "outside phases" line (the probe, the landing gates) add up to the total
  the cap enforced. Elapsed time includes time spent parked, and says so.
  Where a ledger has no such record, the report says "not recorded", never
  0.
- **FR-7 Who resolved an escalation.** `resolve_escalation` also stores the
  note it already journals, and whether a person decided it
  (`/review-decide`) or the driver saw the cause gone on `--resume`.
- **FR-8 For a person to do**, from the ledger only: the recorded
  `human_actions` of each open escalation; each requirement that failed or
  did not run; each suggested fix of a passing visual review; "review
  and merge PR #N" when the run opened one it did not arm; the branch to
  review when a landed run opened none; and the next step after a
  termination or a milestone pause. When there is nothing, it says so.
- **FR-9 Evidence.** Review records under `collaboration/` are relative
  links. Ledger files are named as local paths, not links: `.cct/` is
  git-ignored, so a link would be dead for everyone but the author.
- **FR-10 The committed copy publishes no raw error text.** It gives an
  escalation's or termination's reason and phase, and points to the ledger
  copy for the detail, which can hold provider output and home paths. The
  ledger copy has the detail in full.
- **FR-11 A report never changes a run.** A ledger with missing files still
  renders, naming what is missing. If rendering or writing fails, the
  driver journals `artifact_error` and goes on: exit code, status and
  commits are what they would have been.

## Constraints

- No gate, cap, park reason or resume rule changes. The new ledger fields
  are additive, and readers of older ledgers keep working.
- Bash 3.2 and `jq`, as the driver uses; no new dependency.

## Not included

- `run-report.html`, which the issue calls optional.
- Manual steps other than FR-8: the ledger does not record any.
- An LLM-written narrative, and any change to the Studio Runs tab.

## Done when

- Tests cover a landed run, a bypass, a park, a resumable and a
  non-resumable termination, a milestone pause, an older ledger without the
  new fields, and a failing renderer.
- A test resumes a parked run and a resumable termination after the report
  is written, and both continue.
- Phase costs plus "outside phases" equal the ledger totals in a test.
- A test puts a home path and an `approved-by:` line in an error detail:
  neither reaches the committed copy.
- `docs/auto-build.md` and the `auto-build-loop` skill describe the report,
  and the incorrect sentence about the cost split is corrected.
