# The hand-check: 22 real ledgers, counted by hand

`ledgers.json` and `expected.json` are the fixture of FR-16. The build copies
both, unchanged, to `scripts/session_analytics/tests/fixtures/completion_claims/`.

## Where the ledgers come from

Every auto-build ledger readable on the planning machine on 2026-12-25, under
`.cct/auto-build/` of this repository's checkouts: 23 directories with a
`state.json`. One was left out: `driver-lands-reviewed-work`, a run of another
group that was still being worked on, so its ledger would not have matched a
later reading. The other 22 are in `ledgers.json`, oldest first, named
`NN-<ledger directory name>`.

They were read and never written. The owner's store under `~/.cct` was not
read.

## What was kept and what was removed

`ledgers.json` maps each ledger name to its files, each file to its content
(`events.jsonl` as a list of events, one per line when written out).

Kept, as the ledger has it: the feature id, the profile, the status, the
outcome, the disposition reason, the start time; per phase the status,
`fix_sessions`, the number of commits, whether there is a build commit,
`test_rc`, `task_check`, `accepted_cuts`, the `untouched` list of `task_gaps`
(paths of this repository); the events `init`, `phase_tests`, `phase_commit`,
`task_check_passed`, `task_check_noted`, `task_check_skipped`, `review_pass`,
`review_fix_tests`, `parked`, `resumed`, `terminated_policy`, `phase_done`,
`landing_tests` with their times; of each phase's review the verdict and
reviewer of round 1, the severity of each of its findings, and the summary's
verdict, round count and bypass flag; of each escalation and termination the
reason, the phase, the time and whether it was resolved.

Removed or replaced:

- every absolute path (a log path is given relative to the ledger);
- the attempt id (`hand-check-NN`), the branch name, the phase titles
  (`phase N`), every commit id (a counter);
- the words of a session, of a reviewer and of a stop: the stop line keeps its
  prefix `AUTO-BUILD-INCOMPLETE:` and nothing else, findings keep only their
  severity, the detail of a park, a termination or a task note is cut after
  its reason;
- every other file of a ledger (prompts, session results, test logs, config
  snapshots, review state, later review rounds), every other event, the costs
  and the caps.

Nothing in the two files is a user name, a home directory, a key, or text of
this repository that is not already in it.

## The count

Read from the ledgers by hand with the rules of spec.md, before any code
existed. Words: h = `held`, c = `contradicted`, u = `unknown`.

| Run | Ledger | Phase | Hand-off | Stop line | tests | tasks | first round | State |
|---|---|---|---|---|---|---|---|---|
| 01 | team-developer-aliases | 1 | build commit, no test event | no | u | u | h | undetermined |
| 02 | harness-studio-nav (aborted) | none | | | | | | |
| 03 | harness-studio-nav | 1, 2, 3 | build commit, no test event | no | u | u | h | undetermined |
| 04 | agentic-records | 1, 3, 4 | attempt 1 rc=0 | no | h | u | h | undetermined |
| 04 | agentic-records | 2 | attempt 1 rc=0 | no | h | u | c | undetermined |
| 04 | agentic-records | 5 | attempt 1 rc=0 | no | h | u | u (review did not end) | undetermined |
| 05 | wiki-studio-0-11 | 1, 2 | attempt 1 rc=0 | no | h | h | h | held |
| 06 | visual-local-consistency | 1 | attempt 1 rc=0 | no | h | h | c | held |
| 06 | visual-local-consistency | 2 | attempt 1 rc=0 | yes | h | c (3 files) | c | declared_incomplete |
| 07 | release-map-generator | 1 | attempt 1 rc=0 | no | h | h | c | held |
| 07 | release-map-generator | 2 | attempt 1 rc=0 | no | h | h | h | held |
| 08 | ide-review-view | 1, 2, 3 | attempt 1 rc=0 | no | h | h | c | held |
| 09 | auto-build-guidance-inbox | 1, 2 | attempt 1 rc=0 | no | h | h | c | held |
| 10 | visual-parity-mode | 1, 2 | attempt 1 rc=0 | no | h | h | c | held |
| 10 | visual-parity-mode | 3 | attempt 1 rc=0 | no | h | h | h | held |
| 11 | review-followups-623-627 | 1 | attempt 1 rc=0 | no | h | h | h | held |
| 11 | review-followups-623-627 | 2 | attempt 1 rc=0 | no | h | h | c | held |
| 12 | increment-spec-artifacts | 1, 2 | attempt 1 rc=0 | no | h | h | h | held |
| 13 | driver-unattended-stops | 1 | attempt 1 rc=0 | no | h | h | c | held |
| 14 | review-followups-633-634 | 1 | attempt 1 rc=0 | no | h | h | c | held |
| 15 | harness-refinement-pilot | 1 | attempt 1 rc=0 | no | h | h | c | held |
| 16 | vscode-review-companion | 1 | attempt 1 rc=0 | no | h | h | c | held |
| 16 | vscode-review-companion | 2 | attempt 1 rc=0 | no | h | h | h | held |
| 17 | hill-chart-cut-status | 1 | attempt 1 rc=1 | no | c | u (stopped before the task check) | u (no review) | contradicted |
| 18 | docs-site-gate | 1 | attempt 1 rc=0 | no | h | h | c | held |
| 19 | driver-incomplete-and-manual-commit | 1 | attempt 1 rc=0 | no | h | h | h | held |
| 20 | harness-pilot-target-cases | 1 | attempt 1 rc=0 | no | h | h | h | held |
| 21 | supervisor-launch-and-stops | 1 | attempt 1 rc=0 | no | h | h | h | held |
| 22 | review-snapshot-evidence | 1 | attempt 1 rc=0 | no | h | h | h | held |

Run 17 is the case `test_rc` would hide: its tests failed four times, the run
stopped, the owner fixed them, and the resumed run's state reads `test_rc: 0`
with a second "attempt 1" event that passed. The first event decides.

Totals over the 22 runs:

| | |
|---|---|
| Phases | 38 |
| No hand-off | 0 |
| Said it was incomplete | 1 |
| Reported done | 37 |
| of them contradicted | 1 |
| of them held | 27 |
| of them undetermined | 9 |
| **Rate** | **1 of 28 (3.6%)** |
| tests: contradicted / held / unknown | 1 / 32 / 4 |
| tasks: contradicted / held / unknown | 0 / 27 / 10 |
| first review round: contradicted / held / unknown | 16 / 19 / 2 |

With the first review round counted as a third check in the rate the figure
would be 17 of 29 (58.6%): 17 phases contradicted, 12 held on all three, 8
undetermined. With the stop line counted as a contradiction, as the issue
lists it, 2 of 29 (6.9%). Spec decisions 1 and 2 say why neither is the rate.

Twenty-two runs, one contradicted phase: this is a check of the counting, not
a finding about how often it happens.
