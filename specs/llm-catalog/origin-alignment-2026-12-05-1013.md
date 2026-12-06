# Origin alignment check — llm-catalog (S8, after the review of #577)

Date: 2026-12-05 10:13 EST

Supersedes the 2026-12-04 23:33 record. The review of #577 at `f523b9d`
found nothing blocking and five nits; the owner ruled on four of them on
2026-12-05 (`origin/2026-12-05-s8-review-rulings.md`, which `spec.md`'s
`origin:` now lists) and left the fifth as it is. `spec.md`'s FR-15 and
FR-17 gain S8 review notes; no requirement is removed.

Origin sources: the 23:33 record's, the review of #577 (2026-12-05), the
owner's rulings of that day, and the run of the real Kiro they approved
(`verification/kiro-review-capture.md`, one prompt) with the probe's
capture run again (`verification/kiro-probe-capture.md`).

## What changed, and where it stands

| The nit | Resolution |
|---|---|
| 1. The guard takes one shell-tool name while the agent trusts two | Ruling 1: the hook and the count take `execute_bash` and `shell`. A check on a mock that names the tool `execute_bash` passes |
| 2. The probe relies on the hook alone | Ruling 2, built on what the capture showed: an `agentSpawn` hook does not run headless, so no load marker exists; Kiro prints each command it runs, and a test in which it ran more than the guard let through decides nothing, before any failure. Three checks: a command run unwatched (unverifiable), the same command watched (blocked, a fail), and no command run (decided) |
| 3. v3 matching filters on the current model | Left as it is (the owner's choice): it never misattributes a session, and FR-17's S8 note says so |
| 4. Every resume parses every Kiro session file | Ruling 3: only files written since the day before the oldest unmatched launch are read. A check shows an older file skipped and read again once written |
| 5. Each test leaves a session in the user's history | Ruling 4: the test deletes the session it saved, the one listed for its scratch directory whose own file names it, never a cloud session. The probe's capture, run again: no session left |

## Mismatches

- **Ruling 2's mechanism differs from the one the owner approved.** The owner chose a marker of the guard's loading, as Pi has; the real Kiro does not run the hook that would write it in a headless run. The check built instead meets the ruling's end, a test the guard did not watch decides nothing, from Kiro's own report of what ran; it differs from Pi's in one case: a test in which no command ran is decided, since nothing ran unguarded.
- **Unchanged since the 23:33 record:** S8's own mismatches (FR-15's contract and Kiro's matrix, the `unavailable` control, the captures on 3.8.1, the launcher in `adapters/kiro/`, `n/a` features, the retired no-launcher check, the version bump) and S7's (the subagent runner ahead of its use, managed settings not read, the picked-resume notice only where stamps exist).

Verdict: aligned
Confidence: high
