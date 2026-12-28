# SaaS delivery benchmark, stage dry-starter

A dry stage: the arms ran with a stand-in for the model. This says nothing about any agent.

CCT's driver ran with the settings of its own template, except `phases.milestone_every` 0 and `review.diff_max_lines` 4000.

1 blocks of 3 arms. Ceilings per attempt: 25 US dollars, 300 minutes. No person approves the plan in any arm, so the effect of that approval is not measured.

## Every attempt

Requirements are met/unmet/unknown.

| Attempt | End | Arm as specified | Delivered | At first declared completion | At the end | Contaminated | Time |
|---|---|---|---|---|---|---|---|
| 001-starter-check-r1-cct-s1 | handed off | yes | yes | 1/0/0 | 1/0/0 | no | 0.7 min |
| 002-starter-check-r1-plain-recheck-s1 | handed off | yes | yes | 1/0/0 | 1/0/0 | no | 0.0 min |
| 003-starter-check-r1-plain-s1 | handed off | yes | yes | 1/0/0 | 1/0/0 | no | 0.0 min |

Every graded tree's application started.

Cells not run: none.

## How the attempts ended

| End | plain | plain-recheck | cct |
|---|---|---|---|
| delivered | 1 | 1 | 1 |
| handed off, not accepted | 0 | 0 | 0 |
| handed off, delivery unknown | 0 | 0 | 0 |
| time ceiling | 0 | 0 | 0 |
| cost ceiling | 0 | 0 | 0 |
| terminated | 0 | 0 | 0 |
| refused | 0 | 0 | 0 |
| crashed | 0 | 0 | 0 |
| unknown | 0 | 0 | 0 |
| **attempted** | 1 | 1 | 1 |
| void, outside every rate | 0 | 0 | 0 |
| invalid arm, outside every rate | 0 | 0 | 0 |

## cct against plain

| Task | Requirements met, plain | cct | d | Delivered, plain | cct | d | Attempts with an unknown |
|---|---|---|---|---|---|---|---|
| starter-check | 100.0% | 100.0% | +0.0 | 1 of 1 (100.0%) | 1 of 1 (100.0%) | +0.0 | 0 |

- Main result, requirements met: **not distinguished**. 1 tasks give no interval.
- Second result, delivered: **not distinguished**. 1 tasks give no interval.

## cct against plain-recheck

| Task | Requirements met, plain-recheck | cct | d | Delivered, plain-recheck | cct | d | Attempts with an unknown |
|---|---|---|---|---|---|---|---|
| starter-check | 100.0% | 100.0% | +0.0 | 1 of 1 (100.0%) | 1 of 1 (100.0%) | +0.0 | 0 |

- Main result, requirements met: **not distinguished**. 1 tasks give no interval.
- Second result, delivered: **not distinguished**. 1 tasks give no interval.

## Measures, all tasks

In `cct` the first declared completion already contains the effect of the gates on earlier phases, so the step to the end understates what the gates did.

| Measure | plain | plain-recheck | cct |
|---|---|---|---|
| 1. Delivered | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown |
| 1. Delivered, mean over tasks | 100.0% | 100.0% | 100.0% |
| 1. Final tree accepted, handed off or not | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown |
| 2. Requirements met at first declared completion | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown |
| 2. Requirements met at the end (main result) | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown |
| 3. First review round rejected | not applicable | not applicable | 1 of 2 (50.0%) phases, 0 without an ended first round |
| 3. Attempts with such a phase | not applicable | not applicable | 1 of 1 (100.0%) attempts, 0 without one |
| 4. Blocking findings | not applicable | not applicable | 1 in 2 reviewed phases (correctness 1) |
| 5. Fix rounds | not applicable | one extra turn by design | 1 further rounds, 1 fix sessions, in 2 phases |
| 6. Rework time, first hand-off to acceptance | not applicable | not applicable | 0.1 min |
| 6. Rework tokens (fix and review) | not applicable | not applicable | input 1,000 + 3 unknown, output 200 + 3 unknown, cache read 5,000 + 3 unknown, cache write 300 + 3 unknown |
| 7. Unmet at first declared completion | 0 of 1 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 1 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 1 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts |
| 7. Unmet at hand-off | 0 of 1 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 1 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 1 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts |
| 9. Time to verified acceptance | median 0.0 min, 0.0 min to 0.0 min, over 1 delivered; 0 not delivered or unknown | median 0.0 min, 0.0 min to 0.0 min, over 1 delivered; 0 not delivered or unknown | median 0.7 min, 0.7 min to 0.7 min, over 1 delivered; 0 not delivered or unknown |
| 11. Time by role | build 0.0 min, between sessions 0.0 min | build 0.0 min, fix 0.0 min, between sessions 0.0 min | plan 0.0 min, build 0.0 min, fix 0.0 min, review 0.0 min, between sessions 0.7 min |
| 12. Tokens by role and model | build by stand-in-builder: input 1,000, output 200, cache read 5,000, cache write 300 | build by stand-in-builder: input 1,000, output 200, cache read 5,000, cache write 300<br>fix by stand-in-builder: input 1,000, output 200, cache read 5,000, cache write 300 | plan by stand-in-builder: input 1,000, output 200, cache read 5,000, cache write 300<br>build by stand-in-builder: input 2,000, output 400, cache read 10,000, cache write 600<br>fix by stand-in-builder: input 1,000, output 200, cache read 5,000, cache write 300<br>review by stand-in-reviewer: input unknown, output unknown, cache read unknown, cache write unknown |
| 13. Operator actions during attempts | 0 | 0 | 0 |
| 13. Time a person spends reading results | unknown (not measured) | unknown (not measured) | unknown (not measured) |

## Measures, starter-check

| Measure | plain | plain-recheck | cct |
|---|---|---|---|
| 1. Delivered | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown |
| 1. Delivered, mean over tasks | 100.0% | 100.0% | 100.0% |
| 1. Final tree accepted, handed off or not | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown |
| 2. Requirements met at first declared completion | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown |
| 2. Requirements met at the end (main result) | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown |
| 3. First review round rejected | not applicable | not applicable | 1 of 2 (50.0%) phases, 0 without an ended first round |
| 3. Attempts with such a phase | not applicable | not applicable | 1 of 1 (100.0%) attempts, 0 without one |
| 4. Blocking findings | not applicable | not applicable | 1 in 2 reviewed phases (correctness 1) |
| 5. Fix rounds | not applicable | one extra turn by design | 1 further rounds, 1 fix sessions, in 2 phases |
| 6. Rework time, first hand-off to acceptance | not applicable | not applicable | 0.1 min |
| 6. Rework tokens (fix and review) | not applicable | not applicable | input 1,000 + 3 unknown, output 200 + 3 unknown, cache read 5,000 + 3 unknown, cache write 300 + 3 unknown |
| 7. Unmet at first declared completion | 0 of 1 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 1 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 1 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts |
| 7. Unmet at hand-off | 0 of 1 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 1 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 1 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts |
| 9. Time to verified acceptance | median 0.0 min, 0.0 min to 0.0 min, over 1 delivered; 0 not delivered or unknown | median 0.0 min, 0.0 min to 0.0 min, over 1 delivered; 0 not delivered or unknown | median 0.7 min, 0.7 min to 0.7 min, over 1 delivered; 0 not delivered or unknown |
| 11. Time by role | build 0.0 min, between sessions 0.0 min | build 0.0 min, fix 0.0 min, between sessions 0.0 min | plan 0.0 min, build 0.0 min, fix 0.0 min, review 0.0 min, between sessions 0.7 min |
| 12. Tokens by role and model | build by stand-in-builder: input 1,000, output 200, cache read 5,000, cache write 300 | build by stand-in-builder: input 1,000, output 200, cache read 5,000, cache write 300<br>fix by stand-in-builder: input 1,000, output 200, cache read 5,000, cache write 300 | plan by stand-in-builder: input 1,000, output 200, cache read 5,000, cache write 300<br>build by stand-in-builder: input 2,000, output 400, cache read 10,000, cache write 600<br>fix by stand-in-builder: input 1,000, output 200, cache read 5,000, cache write 300<br>review by stand-in-reviewer: input unknown, output unknown, cache read unknown, cache write unknown |
| 13. Operator actions during attempts | 0 | 0 | 0 |
| 13. Time a person spends reading results | unknown (not measured) | unknown (not measured) | unknown (not measured) |

## 8. Completion claims of the `cct` ledgers

As `session-analytics runs` counts them: phases, `cct` only. Not comparable with any figure above.

completion claims: 0 of 2 checked phases contradicted (0.0%)
per check: tests 0 of 2; tasks 0 of 2; first review round FAIL 1 of 2 (not in the rate)

## Appendix: what the run cost

1.75 US dollars by the tools' own estimate. Not a compared measure.
Operator actions outside attempts: 1.
