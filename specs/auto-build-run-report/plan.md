---
spec_mode: lightweight
feature_id: auto-build-run-report
risk_category: feature
justification: |
  A renderer over existing ledger files plus five additive ledger fields.
  It changes no gate, cap, park reason or resume rule. Issue #570 asks for
  spec_mode lightweight.
status: approved
date: 2026-12-19
issue: https://github.com/gosha70/code-copilot-team/issues/570
origin:
  issue: https://github.com/gosha70/code-copilot-team/issues/570
  user_messages:
    - "2026-12-19: 'Proceed to the next task or opened issues', then the choice of #570"
    - "2026-12-19: spec approved with its differences from the issue; no HTML page; the committed copy gives the reason only, not the error text"
  origin_claim: |
    At termination, on every outcome (PR opened, parked, failed, cap hit),
    render a run report from the ledger: outcome and resumability; per
    phase the review verdict, rounds, bypasses, verification, cost against
    the cap and wall time; decisions and escalations with who resolved
    them; action items for a human; evidence links. Write it as
    automation-summary.md, extending the current file and keeping its
    per-phase lines. Read only the ledger, deterministic, no LLM calls,
    renders on partial ledgers, and says so where no cost is recorded.
    Optionally also a self-contained run-report.html.
---

# Plan: one report per auto-build run (#570)

## Where this differs from the issue

| The issue says | This plan | Why |
|---|---|---|
| Write `automation-summary.md` on every outcome | Parks, pauses and resumable terminations write only the ledger copy | `terminated_resumable` refuses unless the branch head is the phase's last commit, and the park arms refuse a dirty worktree or a moved `parked_head`. Writing or committing the summary there would break `--resume` |
| Relative links to the ledger files | Local paths; links only to `collaboration/` | `.cct/` is git-ignored |
| A renderer over existing ledger files | Also five additive ledger fields | Cost and time per phase, who resolved an escalation and how, and whether a termination can be resumed are not recorded today |
| (not mentioned) | The committed copy leaves out raw error text | Real termination details hold provider output and home paths |
| Optional `run-report.html` | Left out | Optional, and Markdown renders on GitHub |

## Changes

1. `scripts/lib/run-report.sh` (new): `rr_render` prints the full or the
   committed report; `rr_write` writes the ledger copy; `rr_embed` replaces
   the block between the markers, or appends it, by writing a sibling and
   renaming.
2. `scripts/auto-build-loop.sh`:
   - `run_phase` stores `.phases[n].started` once (epoch, metered and
     estimated totals), and `.phases[n].finished` with the `done` status.
   - `resolve_escalation` takes who decided, and stores `resolution` and
     `resolved_by`; the three `/review-decide` arms pass `person`.
   - `terminate_policy` stores `resumable` in `termination.json`, from
     `terminated_resumable` itself: the branch state it reads is not in the
     ledger. (Added while building.)
   - `write_run_report` and `embed_run_report` wrap the library calls so
     that no failure escapes (FR-11). Called from `park`, `milestone_pause`, the abort arm,
     `terminate_policy` and the landing path.
   - `terminate_policy` embeds the committed copy only inside the existing
     "driver owns the branch" arm, after its artifact commit, and only when
     `terminated_resumable` then refuses.
   - Landing embeds it before the summary commit and again with the
     Outcome line, so the PR number is in it.
3. `tests/test-auto-build-loop.sh`: the cases under "Done when", using the
   suite's helpers, above the count summary. Two existing checks (run 6 and
   #586) that no commit follows such a termination now require that the only
   file committed is the summary. The pin moves in
   `tests/test-counts.env` and `docs/repo-structure.md`.
4. `docs/auto-build.md`, `shared/skills/auto-build-loop/SKILL.md` (then
   `scripts/generate.sh` for the adapters), `CHANGELOG.md`.

## Order

1. Ledger fields, with tests. 2. Renderer and ledger copy, with tests.
3. Committed copy and its resume tests. 4. Docs. One PR, two commits: this
bundle, then the feature, whose parts share the same functions.

## Risks

- **`--resume` broken by a write.** The two resume tests are the guard, and
  they are written before the committed copy is wired in.
- **Cost that disagrees with the cap.** Per-phase figures are differences of
  the same totals the cap reads; nothing is summed from session files.
- **A renderer failure inside `terminate_policy`**, which must always reach
  its exit code. The wrappers always return 0, and a test makes one fail.
