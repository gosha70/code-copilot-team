# The prototype (a record of what was tried, not the specification)

`spec.md` decides what is built. These two files are what the planner ran
before writing it, kept so that the build can start from something that was
exercised and a reviewer can see what the claims in `plan.md` rest on.

- `driver.diff`: the change to `scripts/auto-build-loop.sh`, against master
  `5feb38b`. `git apply --check` accepts it there. It has every requirement
  of the spec except the documentation. It is not applied on this branch.
- `scenarios.txt`: the scripts the situations were run with, one after the
  other. They are not runnable as they stand: each sources a harness made of
  the suite's first 602 lines and the helpers of its "#629" section, and they
  were run from a copy of the repository outside it, under a throwaway
  `HOME` with failing `cmux` and `osascript` stubs. `PROTO_MODE` says what
  the mock session writes. They show how each stop after a completed phase
  was made and how a branch was put back without a forbidden command.

## What the scenarios showed

| Script | Situations | Spec |
|---|---|---|
| `repro.sh` | the three reproductions, against the unchanged driver and the prototype | "What was seen and reproduced" |
| `scen1.sh` | a rerun over an unreviewed attempt; with a commit by hand first; the earlier feature's SC-12 flow; a rerun over a reviewed attempt | SC-1 to SC-4 |
| `scen2.sh` | a reset after a completed phase and its way on; a clean rebase; a changed phase commit and its way on; a commit by hand between phases; a change in the spec directory only | SC-6, SC-8, SC-9 |
| `scen3.sh` | a commit by hand after the last phase (a rejected push, a milestone pause); a landing test failure repaired by hand; a pause with a sign-off only | SC-10, SC-12, SC-15 |
| `scen4.sh` | a repository without the reviewed commit, the fetch, the way on; a ledger without the newer fields; a landing review that fails once; one that trips the breaker and is approved | SC-11, SC-13, SC-14 |
| `scen5.sh`, `scen5b.sh` | work amended into a completed phase's last commit: the refusal and its steps; the existing scenario's assertions with a milestone pause in its fixture | SC-7 |
| `scen6.sh`, `scen7.sh` | a start without `--resume` over a stopped ledger, with and without `--start-phase`, then `--resume`; the old-ledger fallback | SC-17, SC-14 |

Every situation came out as the spec's criterion says, under each profile
the criterion names.

## The suite, cut into sections

The whole suite was not run in one piece. Its scenarios (lines 603 to the
end) were cut into eight consecutive sections, each run behind the suite's
first 602 lines, once against the unchanged driver and once against the
prototype. A section run this way lacks the setup that earlier sections
leave behind, so some assertions fail in it for both drivers.

| Lines | Passing, both drivers | Failing, both drivers | Differences |
|---|---|---|---|
| 603 to 1392 | 163 | 0 | none |
| 1393 to 3271 | 341 | 1 | none |
| 3272 to 3492 | 24 | 33 | none |
| 3493 to 5150 | 48 | 1 | none |
| 5151 to 6198 | 134 | 4 | none |
| 6199 to 6528 | 41 | 12 | none |
| 6529 to 9337 | 162 | 219 | none but port numbers in two messages |
| 9338 to the end | 996 with the prototype, 1005 without | 28, plus the count check | nine assertions, below |

The nine assertions that differ are the ones the spec replaces or
re-fixtures: five of "an earlier attempt's files are not counted for work
committed by hand (SC-12)" (SC-3 of this spec), and four of "the work
amended into the driver's commit the phase started at (SC-14)" (SC-7).
Nothing else changed, and no scenario met the refusal of FR-17.

So about 1,900 of the suite's 2,384 assertions were seen to pass unchanged
with the prototype; the rest could not be judged this way.
