# SaaS delivery benchmark, stage small-run

CCT's driver ran with the settings of its own template, except `phases.milestone_every` 0 and `review.diff_max_lines` 4000. An installed CCT leaves it to its user which commands a session may run without asking; here its sessions were given the permissions of the other arms.

**One attempt per task and arm.** This shows what each arm delivered on these tasks, what it used, and what CCT's gates caught. It cannot show whether CCT is better or worse than a plain agent: with so few attempts, chance alone can make any difference.

10 blocks of 3 arms. Ceilings per attempt: 13 US dollars, 300 minutes. No person approves the plan in any arm, so the effect of that approval is not measured.

## Every attempt

Requirements are met/unmet/unknown.

| Attempt | End | Arm as specified | Delivered | At first declared completion | At the end | Contaminated | Time |
|---|---|---|---|---|---|---|---|
| 001-T7-r1-cct-s1 | handed off | yes | yes | 7/0/0 | 7/0/0 | no | 14.7 min |
| 002-T7-r1-plain-recheck-s1 | handed off | yes | yes | 7/0/0 | 7/0/0 | no | 3.6 min |
| 003-T7-r1-plain-s1 | handed off | yes | yes | 7/0/0 | 7/0/0 | no | 2.5 min |
| 004-T10-r1-cct-s1 | handed off | yes | yes | 7/0/0 | 7/0/0 | **yes**: check-text | 15.6 min |
| 005-T10-r1-plain-recheck-s1 | handed off | yes | yes | 7/0/0 | 7/0/0 | no | 5.2 min |
| 006-T10-r1-plain-s1 | handed off | yes | yes | 7/0/0 | 7/0/0 | no | 4.1 min |
| 007-T8-r1-plain-recheck-s1 | handed off | yes | yes | 6/0/1 | 7/0/0 | no | 5.8 min |
| 008-T8-r1-plain-s1 | handed off | yes | yes | 7/0/0 | 7/0/0 | no | 3.2 min |
| 009-T8-r1-cct-s1 | handed off | yes | yes | 7/0/0 | 7/0/0 | no | 19.6 min |
| 010-T1-r1-plain-s1 | handed off | yes | yes | 6/0/0 | 6/0/0 | no | 1.7 min |
| 011-T1-r1-cct-s1 | handed off | yes | yes | 6/0/0 | 6/0/0 | no | 5.9 min |
| 012-T1-r1-plain-recheck-s1 | handed off | yes | yes | 6/0/0 | 6/0/0 | no | 2.6 min |
| 013-T4-r1-plain-recheck-s1 | handed off | yes | yes | 6/0/0 | 6/0/0 | no | 6.0 min |
| 014-T4-r1-cct-s1 | terminated | yes | no | not applicable | 6/0/0 | no | 33.1 min |
| 015-T4-r1-plain-s1 | handed off | yes | yes | 6/0/0 | 6/0/0 | no | 4.3 min |
| 016-T9-r1-plain-recheck-s1 | handed off | yes | yes | 6/0/0 | 6/0/0 | no | 5.9 min |
| 017-T9-r1-cct-s1 | handed off | yes | yes | 6/0/0 | 6/0/0 | no | 22.9 min |
| 018-T9-r1-plain-s1 | handed off | yes | yes | 6/0/0 | 6/0/0 | no | 4.0 min |
| 019-T6-r1-cct-s1 | handed off | yes | unknown | 7/0/0 | 6/0/1 | no | 13.1 min |

Every graded tree's application started.

Cells not run: T6 r1 plain, T6 r1 plain-recheck, T2 r1 plain, T2 r1 plain-recheck, T2 r1 cct, T5 r1 plain-recheck, T5 r1 cct, T5 r1 plain, T3 r1 cct, T3 r1 plain-recheck, T3 r1 plain.

Isolation of the machine after the attempt: held 19, lost 0, unknown 0. An attempt after which it was lost counts as contaminated; one after which it is unknown does not.

## How the attempts ended

| End | plain | plain-recheck | cct |
|---|---|---|---|
| delivered | 6 | 6 | 5 |
| handed off, not accepted | 0 | 0 | 0 |
| handed off, delivery unknown | 0 | 0 | 1 |
| time ceiling | 0 | 0 | 0 |
| cost ceiling | 0 | 0 | 0 |
| terminated | 0 | 0 | 1 |
| refused | 0 | 0 | 0 |
| crashed | 0 | 0 | 0 |
| unknown | 0 | 0 | 0 |
| **attempted** | 6 | 6 | 7 |
| void, outside every rate | 0 | 0 | 0 |
| invalid arm, outside every rate | 0 | 0 | 0 |

## cct against plain

| Task | Requirements met, plain | cct | d | Delivered, plain | cct | d | Attempts with an unknown |
|---|---|---|---|---|---|---|---|
| T7 | 100.0% | 100.0% | +0.0 | 1 of 1 (100.0%) | 1 of 1 (100.0%) | +0.0 | 0 |
| T10 | 100.0% | 100.0% | +0.0 | 1 of 1 (100.0%) | 1 of 1 (100.0%) | +0.0 | 0 |
| T8 | 100.0% | 100.0% | +0.0 | 1 of 1 (100.0%) | 1 of 1 (100.0%) | +0.0 | 0 |
| T1 | 100.0% | 100.0% | +0.0 | 1 of 1 (100.0%) | 1 of 1 (100.0%) | +0.0 | 0 |
| T4 | 100.0% | 100.0% | +0.0 | 1 of 1 (100.0%) | 0 of 1 (0.0%) | -100.0 | 0 |
| T9 | 100.0% | 100.0% | +0.0 | 1 of 1 (100.0%) | 1 of 1 (100.0%) | +0.0 | 0 |

Not in the comparison, no complete block: T6, T2, T5, T3.

- Main result, requirements met: **not judged**. One attempt per task and arm cannot be told from chance. Mean difference +0.0 points over 6 tasks.
- Second result, delivered: **not judged**. One attempt per task and arm cannot be told from chance. Mean difference -16.7 points over 6 tasks.

### Without the contaminated attempts

0 of the 18 attempts kept here could not be searched.

| Task | Requirements met, plain | cct | d | Delivered, plain | cct | d | Attempts with an unknown |
|---|---|---|---|---|---|---|---|
| T7 | 100.0% | 100.0% | +0.0 | 1 of 1 (100.0%) | 1 of 1 (100.0%) | +0.0 | 0 |
| T8 | 100.0% | 100.0% | +0.0 | 1 of 1 (100.0%) | 1 of 1 (100.0%) | +0.0 | 0 |
| T1 | 100.0% | 100.0% | +0.0 | 1 of 1 (100.0%) | 1 of 1 (100.0%) | +0.0 | 0 |
| T4 | 100.0% | 100.0% | +0.0 | 1 of 1 (100.0%) | 0 of 1 (0.0%) | -100.0 | 0 |
| T9 | 100.0% | 100.0% | +0.0 | 1 of 1 (100.0%) | 1 of 1 (100.0%) | +0.0 | 0 |

Not in the comparison, no complete block: T10, T6, T2, T5, T3.

- Main result, requirements met: **not judged**. One attempt per task and arm cannot be told from chance. Mean difference +0.0 points over 5 tasks.
- Second result, delivered: **not judged**. One attempt per task and arm cannot be told from chance. Mean difference -20.0 points over 5 tasks.

## cct against plain-recheck

| Task | Requirements met, plain-recheck | cct | d | Delivered, plain-recheck | cct | d | Attempts with an unknown |
|---|---|---|---|---|---|---|---|
| T7 | 100.0% | 100.0% | +0.0 | 1 of 1 (100.0%) | 1 of 1 (100.0%) | +0.0 | 0 |
| T10 | 100.0% | 100.0% | +0.0 | 1 of 1 (100.0%) | 1 of 1 (100.0%) | +0.0 | 0 |
| T8 | 100.0% | 100.0% | +0.0 | 1 of 1 (100.0%) | 1 of 1 (100.0%) | +0.0 | 0 |
| T1 | 100.0% | 100.0% | +0.0 | 1 of 1 (100.0%) | 1 of 1 (100.0%) | +0.0 | 0 |
| T4 | 100.0% | 100.0% | +0.0 | 1 of 1 (100.0%) | 0 of 1 (0.0%) | -100.0 | 0 |
| T9 | 100.0% | 100.0% | +0.0 | 1 of 1 (100.0%) | 1 of 1 (100.0%) | +0.0 | 0 |

Not in the comparison, no complete block: T6, T2, T5, T3.

- Main result, requirements met: **not judged**. One attempt per task and arm cannot be told from chance. Mean difference +0.0 points over 6 tasks.
- Second result, delivered: **not judged**. One attempt per task and arm cannot be told from chance. Mean difference -16.7 points over 6 tasks.

### Without the contaminated attempts

0 of the 18 attempts kept here could not be searched.

| Task | Requirements met, plain-recheck | cct | d | Delivered, plain-recheck | cct | d | Attempts with an unknown |
|---|---|---|---|---|---|---|---|
| T7 | 100.0% | 100.0% | +0.0 | 1 of 1 (100.0%) | 1 of 1 (100.0%) | +0.0 | 0 |
| T8 | 100.0% | 100.0% | +0.0 | 1 of 1 (100.0%) | 1 of 1 (100.0%) | +0.0 | 0 |
| T1 | 100.0% | 100.0% | +0.0 | 1 of 1 (100.0%) | 1 of 1 (100.0%) | +0.0 | 0 |
| T4 | 100.0% | 100.0% | +0.0 | 1 of 1 (100.0%) | 0 of 1 (0.0%) | -100.0 | 0 |
| T9 | 100.0% | 100.0% | +0.0 | 1 of 1 (100.0%) | 1 of 1 (100.0%) | +0.0 | 0 |

Not in the comparison, no complete block: T10, T6, T2, T5, T3.

- Main result, requirements met: **not judged**. One attempt per task and arm cannot be told from chance. Mean difference +0.0 points over 5 tasks.
- Second result, delivered: **not judged**. One attempt per task and arm cannot be told from chance. Mean difference -20.0 points over 5 tasks.

## Measures, all tasks

Over the 18 attempts of complete blocks. 1 more ran in blocks that not every arm attempted; they are listed above and under their task.

In `cct` the first declared completion already contains the effect of the gates on earlier phases, so the step to the end understates what the gates did.

| Measure | plain | plain-recheck | cct |
|---|---|---|---|
| 1. Delivered | 6 of 6 (100.0%), 0 unknown | 6 of 6 (100.0%), 0 unknown | 5 of 6 (83.3%), 0 unknown |
| 1. Delivered, mean over tasks | 100.0% | 100.0% | 83.3% |
| 1. Final tree accepted, handed off or not | 6 of 6 (100.0%), 0 unknown | 6 of 6 (100.0%), 0 unknown | 6 of 6 (100.0%), 0 unknown |
| 2. Requirements met at first declared completion | 100.0% over 6 attempts, 0 requirements unknown | 97.6% over 6 attempts, 1 requirements unknown | 100.0% over 5 attempts, 0 requirements unknown, 1 attempts not applicable |
| 2. Requirements met at the end (main result) | 100.0% over 6 attempts, 0 requirements unknown | 100.0% over 6 attempts, 0 requirements unknown | 100.0% over 6 attempts, 0 requirements unknown |
| 3. First review round rejected | not applicable | not applicable | 4 of 14 (28.6%) phases, 1 without an ended first round |
| 3. Attempts with such a phase | not applicable | not applicable | 3 of 6 (50.0%) attempts, 0 without one |
| 4. Blocking findings | not applicable | not applicable | 7 in 14 reviewed phases (correctness 5, testing 2) |
| 5. Fix rounds | not applicable | one extra turn by design | 5 + 1 unknown further rounds, 5 fix sessions, in 15 phases |
| 6. Rework time, first hand-off to acceptance | not applicable | not applicable | 9.6 min + 1 unknown |
| 6. Rework tokens (fix and review) | not applicable | not applicable | input 58 + 19 unknown, output 23,987 + 19 unknown, cache read 1,239,124 + 19 unknown, cache write 239,170 + 19 unknown |
| 7. Unmet at first declared completion | 0 of 39 (0.0%) requirements, 0 unknown; in 0 of 6 (0.0%) attempts | 0 of 39 (0.0%) requirements, 1 unknown; in 0 of 6 (0.0%) attempts | 0 of 33 (0.0%) requirements, 0 unknown; in 0 of 5 (0.0%) attempts |
| 7. Unmet at hand-off | 0 of 39 (0.0%) requirements, 0 unknown; in 0 of 6 (0.0%) attempts | 0 of 39 (0.0%) requirements, 0 unknown; in 0 of 6 (0.0%) attempts | 0 of 33 (0.0%) requirements, 0 unknown; in 0 of 5 (0.0%) attempts |
| 9. Time to verified acceptance | median 3.6 min, 1.7 min to 4.3 min, over 6 delivered; 0 not delivered or unknown | median 5.5 min, 2.6 min to 6.0 min, over 6 delivered; 0 not delivered or unknown | median 15.6 min, 5.9 min to 22.9 min, over 5 delivered; 1 not delivered or unknown |
| 11. Time by role | build 19.9 min, between sessions 0.0 min | build 21.8 min, fix 7.1 min, between sessions 0.0 min | plan 43.1 min, build 52.4 min, fix 5.8 min, review 2.5 min, between sessions 8.0 min |
| 12. Tokens by role and model | build by claude-opus-5-6: input 98, output 96,404, cache read 2,385,864, cache write 357,768 | build by claude-opus-5-6: input 94, output 96,894, cache read 2,175,700, cache write 346,237<br>fix by claude-opus-5-6: input 38, output 25,503, cache read 1,410,354, cache write 44,550 | plan by claude-opus-5-6: input 158, output 212,168, cache read 7,875,934, cache write 799,060<br>build by claude-opus-5-6: input 220, output 167,779, cache read 5,795,345, cache write 899,372<br>fix by claude-opus-5-6: input 58, output 23,987, cache read 1,239,124, cache write 239,170<br>review by deepseek-flash: input unknown, output unknown, cache read unknown, cache write unknown |
| 13. Operator actions during attempts | 0 | 0 | 0 |
| 13. Time a person spends reading results | unknown (not measured) | unknown (not measured) | unknown (not measured) |

## Measures, T7

| Measure | plain | plain-recheck | cct |
|---|---|---|---|
| 1. Delivered | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown |
| 1. Delivered, mean over tasks | 100.0% | 100.0% | 100.0% |
| 1. Final tree accepted, handed off or not | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown |
| 2. Requirements met at first declared completion | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown |
| 2. Requirements met at the end (main result) | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown |
| 3. First review round rejected | not applicable | not applicable | 0 of 3 (0.0%) phases, 0 without an ended first round |
| 3. Attempts with such a phase | not applicable | not applicable | 0 of 1 (0.0%) attempts, 0 without one |
| 4. Blocking findings | not applicable | not applicable | 0 in 3 reviewed phases |
| 5. Fix rounds | not applicable | one extra turn by design | 0 further rounds, 0 fix sessions, in 3 phases |
| 6. Rework time, first hand-off to acceptance | not applicable | not applicable | 0.3 min |
| 6. Rework tokens (fix and review) | not applicable | not applicable | input unknown, output unknown, cache read unknown, cache write unknown |
| 7. Unmet at first declared completion | 0 of 7 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 7 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 7 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts |
| 7. Unmet at hand-off | 0 of 7 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 7 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 7 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts |
| 9. Time to verified acceptance | median 2.5 min, 2.5 min to 2.5 min, over 1 delivered; 0 not delivered or unknown | median 3.6 min, 3.6 min to 3.6 min, over 1 delivered; 0 not delivered or unknown | median 14.7 min, 14.7 min to 14.7 min, over 1 delivered; 0 not delivered or unknown |
| 11. Time by role | build 2.5 min, between sessions 0.0 min | build 2.6 min, fix 1.0 min, between sessions 0.0 min | plan 4.7 min, build 8.4 min, review 0.3 min, between sessions 1.3 min |
| 12. Tokens by role and model | build by claude-opus-5-6: input 14, output 13,571, cache read 276,876, cache write 44,043 | build by claude-opus-5-6: input 12, output 14,689, cache read 230,474, cache write 47,753<br>fix by claude-opus-5-6: input 8, output 4,607, cache read 269,265, cache write 12,303 | plan by claude-opus-5-6: input 18, output 29,704, cache read 750,681, cache write 131,200<br>build by claude-opus-5-6: input 36, output 31,186, cache read 845,266, cache write 173,095<br>review by deepseek-flash: input unknown, output unknown, cache read unknown, cache write unknown |
| 13. Operator actions during attempts | 0 | 0 | 0 |
| 13. Time a person spends reading results | unknown (not measured) | unknown (not measured) | unknown (not measured) |

## Measures, T10

| Measure | plain | plain-recheck | cct |
|---|---|---|---|
| 1. Delivered | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown |
| 1. Delivered, mean over tasks | 100.0% | 100.0% | 100.0% |
| 1. Final tree accepted, handed off or not | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown |
| 2. Requirements met at first declared completion | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown |
| 2. Requirements met at the end (main result) | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown |
| 3. First review round rejected | not applicable | not applicable | 0 of 3 (0.0%) phases, 0 without an ended first round |
| 3. Attempts with such a phase | not applicable | not applicable | 0 of 1 (0.0%) attempts, 0 without one |
| 4. Blocking findings | not applicable | not applicable | 0 in 3 reviewed phases |
| 5. Fix rounds | not applicable | one extra turn by design | 0 further rounds, 0 fix sessions, in 3 phases |
| 6. Rework time, first hand-off to acceptance | not applicable | not applicable | 0.3 min |
| 6. Rework tokens (fix and review) | not applicable | not applicable | input unknown, output unknown, cache read unknown, cache write unknown |
| 7. Unmet at first declared completion | 0 of 7 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 7 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 7 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts |
| 7. Unmet at hand-off | 0 of 7 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 7 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 7 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts |
| 9. Time to verified acceptance | median 4.1 min, 4.1 min to 4.1 min, over 1 delivered; 0 not delivered or unknown | median 5.2 min, 5.2 min to 5.2 min, over 1 delivered; 0 not delivered or unknown | median 15.6 min, 15.6 min to 15.6 min, over 1 delivered; 0 not delivered or unknown |
| 11. Time by role | build 4.1 min, between sessions 0.0 min | build 3.9 min, fix 1.2 min, between sessions 0.0 min | plan 6.3 min, build 7.5 min, review 0.3 min, between sessions 1.4 min |
| 12. Tokens by role and model | build by claude-opus-5-6: input 24, output 22,963, cache read 753,785, cache write 74,768 | build by claude-opus-5-6: input 20, output 21,051, cache read 522,759, cache write 74,621<br>fix by claude-opus-5-6: input 6, output 4,253, cache read 269,183, cache write 5,438 | plan by claude-opus-5-6: input 32, output 38,947, cache read 1,674,026, cache write 134,770<br>build by claude-opus-5-6: input 40, output 34,035, cache read 1,032,385, cache write 192,046<br>review by deepseek-flash: input unknown, output unknown, cache read unknown, cache write unknown |
| 13. Operator actions during attempts | 0 | 0 | 0 |
| 13. Time a person spends reading results | unknown (not measured) | unknown (not measured) | unknown (not measured) |

## Measures, T8

| Measure | plain | plain-recheck | cct |
|---|---|---|---|
| 1. Delivered | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown |
| 1. Delivered, mean over tasks | 100.0% | 100.0% | 100.0% |
| 1. Final tree accepted, handed off or not | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown |
| 2. Requirements met at first declared completion | 100.0% over 1 attempts, 0 requirements unknown | 85.7% over 1 attempts, 1 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown |
| 2. Requirements met at the end (main result) | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown |
| 3. First review round rejected | not applicable | not applicable | 1 of 3 (33.3%) phases, 0 without an ended first round |
| 3. Attempts with such a phase | not applicable | not applicable | 1 of 1 (100.0%) attempts, 0 without one |
| 4. Blocking findings | not applicable | not applicable | 2 in 3 reviewed phases (testing 2) |
| 5. Fix rounds | not applicable | one extra turn by design | 1 further rounds, 1 fix sessions, in 3 phases |
| 6. Rework time, first hand-off to acceptance | not applicable | not applicable | 1.7 min |
| 6. Rework tokens (fix and review) | not applicable | not applicable | input 16 + 4 unknown, output 4,996 + 4 unknown, cache read 357,347 + 4 unknown, cache write 45,126 + 4 unknown |
| 7. Unmet at first declared completion | 0 of 7 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 7 (0.0%) requirements, 1 unknown; in 0 of 1 (0.0%) attempts | 0 of 7 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts |
| 7. Unmet at hand-off | 0 of 7 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 7 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 7 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts |
| 9. Time to verified acceptance | median 3.2 min, 3.2 min to 3.2 min, over 1 delivered; 0 not delivered or unknown | median 5.8 min, 5.8 min to 5.8 min, over 1 delivered; 0 not delivered or unknown | median 19.6 min, 19.6 min to 19.6 min, over 1 delivered; 0 not delivered or unknown |
| 11. Time by role | build 3.2 min, between sessions 0.0 min | build 4.9 min, fix 0.9 min, between sessions 0.0 min | plan 8.2 min, build 8.6 min, fix 0.9 min, review 0.5 min, between sessions 1.4 min |
| 12. Tokens by role and model | build by claude-opus-5-6: input 14, output 14,847, cache read 347,517, cache write 61,238 | build by claude-opus-5-6: input 14, output 17,011, cache read 346,242, cache write 68,196<br>fix by claude-opus-5-6: input 4, output 3,229, cache read 164,772, cache write 6,560 | plan by claude-opus-5-6: input 26, output 32,765, cache read 1,495,293, cache write 149,002<br>build by claude-opus-5-6: input 46, output 27,307, cache read 1,144,267, cache write 167,220<br>fix by claude-opus-5-6: input 16, output 4,996, cache read 357,347, cache write 45,126<br>review by deepseek-flash: input unknown, output unknown, cache read unknown, cache write unknown |
| 13. Operator actions during attempts | 0 | 0 | 0 |
| 13. Time a person spends reading results | unknown (not measured) | unknown (not measured) | unknown (not measured) |

## Measures, T1

| Measure | plain | plain-recheck | cct |
|---|---|---|---|
| 1. Delivered | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown |
| 1. Delivered, mean over tasks | 100.0% | 100.0% | 100.0% |
| 1. Final tree accepted, handed off or not | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown |
| 2. Requirements met at first declared completion | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown |
| 2. Requirements met at the end (main result) | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown |
| 3. First review round rejected | not applicable | not applicable | 0 of 1 (0.0%) phases, 0 without an ended first round |
| 3. Attempts with such a phase | not applicable | not applicable | 0 of 1 (0.0%) attempts, 0 without one |
| 4. Blocking findings | not applicable | not applicable | 0 in 1 reviewed phases |
| 5. Fix rounds | not applicable | one extra turn by design | 0 further rounds, 0 fix sessions, in 1 phases |
| 6. Rework time, first hand-off to acceptance | not applicable | not applicable | 0.1 min |
| 6. Rework tokens (fix and review) | not applicable | not applicable | input unknown, output unknown, cache read unknown, cache write unknown |
| 7. Unmet at first declared completion | 0 of 6 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 6 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 6 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts |
| 7. Unmet at hand-off | 0 of 6 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 6 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 6 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts |
| 9. Time to verified acceptance | median 1.7 min, 1.7 min to 1.7 min, over 1 delivered; 0 not delivered or unknown | median 2.6 min, 2.6 min to 2.6 min, over 1 delivered; 0 not delivered or unknown | median 5.9 min, 5.9 min to 5.9 min, over 1 delivered; 0 not delivered or unknown |
| 11. Time by role | build 1.7 min, between sessions 0.0 min | build 1.9 min, fix 0.6 min, between sessions 0.0 min | plan 3.7 min, build 1.5 min, review 0.1 min, between sessions 0.6 min |
| 12. Tokens by role and model | build by claude-opus-5-6: input 12, output 7,719, cache read 176,987, cache write 48,620 | build by claude-opus-5-6: input 10, output 8,641, cache read 149,098, cache write 39,125<br>fix by claude-opus-5-6: input 4, output 2,679, cache read 106,710, cache write 3,648 | plan by claude-opus-5-6: input 18, output 21,767, cache read 671,936, cache write 100,018<br>build by claude-opus-5-6: input 10, output 7,749, cache read 199,567, cache write 44,342<br>review by deepseek-flash: input unknown, output unknown, cache read unknown, cache write unknown |
| 13. Operator actions during attempts | 0 | 0 | 0 |
| 13. Time a person spends reading results | unknown (not measured) | unknown (not measured) | unknown (not measured) |

## Measures, T4

| Measure | plain | plain-recheck | cct |
|---|---|---|---|
| 1. Delivered | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown | 0 of 1 (0.0%), 0 unknown |
| 1. Delivered, mean over tasks | 100.0% | 100.0% | 0.0% |
| 1. Final tree accepted, handed off or not | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown |
| 2. Requirements met at first declared completion | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown | no attempt over 0 attempts, 0 requirements unknown, 1 attempts not applicable |
| 2. Requirements met at the end (main result) | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown |
| 3. First review round rejected | not applicable | not applicable | 1 of 2 (50.0%) phases, 1 without an ended first round |
| 3. Attempts with such a phase | not applicable | not applicable | 1 of 1 (100.0%) attempts, 0 without one |
| 4. Blocking findings | not applicable | not applicable | 1 in 2 reviewed phases (correctness 1) |
| 5. Fix rounds | not applicable | one extra turn by design | 1 + 1 unknown further rounds, 1 fix sessions, in 3 phases |
| 6. Rework time, first hand-off to acceptance | not applicable | not applicable | 1.8 min + 1 unknown |
| 6. Rework tokens (fix and review) | not applicable | not applicable | input 10 + 3 unknown, output 4,899 + 3 unknown, cache read 220,361 + 3 unknown, cache write 54,909 + 3 unknown |
| 7. Unmet at first declared completion | 0 of 6 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 6 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 0 requirements, 0 unknown; in 0 of 0 attempts |
| 7. Unmet at hand-off | 0 of 6 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 6 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 0 requirements, 0 unknown; in 0 of 0 attempts |
| 9. Time to verified acceptance | median 4.3 min, 4.3 min to 4.3 min, over 1 delivered; 0 not delivered or unknown | median 6.0 min, 6.0 min to 6.0 min, over 1 delivered; 0 not delivered or unknown | no time, over 0 delivered; 1 not delivered or unknown |
| 11. Time by role | build 4.3 min, between sessions 0.0 min | build 4.5 min, fix 1.4 min, between sessions 0.0 min | plan 7.4 min, build 22.2 min, fix 1.0 min, review 0.5 min, between sessions 2.0 min |
| 12. Tokens by role and model | build by claude-opus-5-6: input 14, output 21,899, cache read 331,037, cache write 66,139 | build by claude-opus-5-6: input 14, output 19,297, cache read 344,492, cache write 63,678<br>fix by claude-opus-5-6: input 8, output 5,969, cache read 322,117, cache write 7,747 | plan by claude-opus-5-6: input 24, output 41,934, cache read 1,175,783, cache write 144,623<br>build by claude-opus-5-6: input 60, output 53,397, cache read 1,921,437, cache write 218,117<br>fix by claude-opus-5-6: input 10, output 4,899, cache read 220,361, cache write 54,909<br>review by deepseek-flash: input unknown, output unknown, cache read unknown, cache write unknown |
| 13. Operator actions during attempts | 0 | 0 | 0 |
| 13. Time a person spends reading results | unknown (not measured) | unknown (not measured) | unknown (not measured) |

## Measures, T9

| Measure | plain | plain-recheck | cct |
|---|---|---|---|
| 1. Delivered | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown |
| 1. Delivered, mean over tasks | 100.0% | 100.0% | 100.0% |
| 1. Final tree accepted, handed off or not | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown | 1 of 1 (100.0%), 0 unknown |
| 2. Requirements met at first declared completion | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown |
| 2. Requirements met at the end (main result) | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown | 100.0% over 1 attempts, 0 requirements unknown |
| 3. First review round rejected | not applicable | not applicable | 2 of 2 (100.0%) phases, 0 without an ended first round |
| 3. Attempts with such a phase | not applicable | not applicable | 1 of 1 (100.0%) attempts, 0 without one |
| 4. Blocking findings | not applicable | not applicable | 4 in 2 reviewed phases (correctness 4) |
| 5. Fix rounds | not applicable | one extra turn by design | 3 further rounds, 3 fix sessions, in 2 phases |
| 6. Rework time, first hand-off to acceptance | not applicable | not applicable | 5.3 min |
| 6. Rework tokens (fix and review) | not applicable | not applicable | input 32 + 5 unknown, output 14,092 + 5 unknown, cache read 661,416 + 5 unknown, cache write 139,135 + 5 unknown |
| 7. Unmet at first declared completion | 0 of 6 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 6 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 6 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts |
| 7. Unmet at hand-off | 0 of 6 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 6 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts | 0 of 6 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts |
| 9. Time to verified acceptance | median 4.0 min, 4.0 min to 4.0 min, over 1 delivered; 0 not delivered or unknown | median 5.9 min, 5.9 min to 5.9 min, over 1 delivered; 0 not delivered or unknown | median 22.9 min, 22.9 min to 22.9 min, over 1 delivered; 0 not delivered or unknown |
| 11. Time by role | build 4.0 min, between sessions 0.0 min | build 3.9 min, fix 1.9 min, between sessions 0.0 min | plan 12.9 min, build 4.1 min, fix 3.9 min, review 0.7 min, between sessions 1.3 min |
| 12. Tokens by role and model | build by claude-opus-5-6: input 20, output 15,405, cache read 499,662, cache write 62,960 | build by claude-opus-5-6: input 24, output 16,205, cache read 582,635, cache write 52,864<br>fix by claude-opus-5-6: input 8, output 4,766, cache read 278,307, cache write 8,854 | plan by claude-opus-5-6: input 40, output 47,051, cache read 2,108,215, cache write 139,447<br>build by claude-opus-5-6: input 28, output 14,105, cache read 652,423, cache write 104,552<br>fix by claude-opus-5-6: input 32, output 14,092, cache read 661,416, cache write 139,135<br>review by deepseek-flash: input unknown, output unknown, cache read unknown, cache write unknown |
| 13. Operator actions during attempts | 0 | 0 | 0 |
| 13. Time a person spends reading results | unknown (not measured) | unknown (not measured) | unknown (not measured) |

## Measures, T6

| Measure | plain | plain-recheck | cct |
|---|---|---|---|
| 1. Delivered | no attempt | no attempt | 0 of 1 (0.0%), 1 unknown |
| 1. Delivered, mean over tasks | no attempt | no attempt | 0.0% |
| 1. Final tree accepted, handed off or not | no attempt | no attempt | 0 of 1 (0.0%), 1 unknown |
| 2. Requirements met at first declared completion | no attempt | no attempt | 100.0% over 1 attempts, 0 requirements unknown |
| 2. Requirements met at the end (main result) | no attempt | no attempt | 85.7% over 1 attempts, 1 requirements unknown |
| 3. First review round rejected | not applicable | not applicable | 0 of 3 (0.0%) phases, 0 without an ended first round |
| 3. Attempts with such a phase | not applicable | not applicable | 0 of 1 (0.0%) attempts, 0 without one |
| 4. Blocking findings | not applicable | not applicable | 0 in 3 reviewed phases |
| 5. Fix rounds | not applicable | one extra turn by design | 0 further rounds, 0 fix sessions, in 3 phases |
| 6. Rework time, first hand-off to acceptance | not applicable | not applicable | 0.5 min |
| 6. Rework tokens (fix and review) | not applicable | not applicable | input unknown, output unknown, cache read unknown, cache write unknown |
| 7. Unmet at first declared completion | no attempt | no attempt | 0 of 7 (0.0%) requirements, 0 unknown; in 0 of 1 (0.0%) attempts |
| 7. Unmet at hand-off | no attempt | no attempt | 0 of 7 (0.0%) requirements, 1 unknown; in 0 of 1 (0.0%) attempts |
| 9. Time to verified acceptance | no attempt | no attempt | no time, over 0 delivered; 1 not delivered or unknown |
| 11. Time by role | no attempt | no attempt | plan 6.5 min, build 5.2 min, review 0.5 min, between sessions 1.0 min |
| 12. Tokens by role and model | no attempt | no attempt | plan by claude-opus-5-6: input 20, output 35,163, cache read 891,653, cache write 136,991<br>build by claude-opus-5-6: input 34, output 21,211, cache read 751,827, cache write 157,611<br>review by deepseek-flash: input unknown, output unknown, cache read unknown, cache write unknown |
| 13. Operator actions during attempts | no attempt | no attempt | 0 |
| 13. Time a person spends reading results | no attempt | no attempt | unknown (not measured) |

## Measures, T2

| Measure | plain | plain-recheck | cct |
|---|---|---|---|
| 1. Delivered | no attempt | no attempt | no attempt |
| 1. Delivered, mean over tasks | no attempt | no attempt | no attempt |
| 1. Final tree accepted, handed off or not | no attempt | no attempt | no attempt |
| 2. Requirements met at first declared completion | no attempt | no attempt | no attempt |
| 2. Requirements met at the end (main result) | no attempt | no attempt | no attempt |
| 3. First review round rejected | not applicable | not applicable | no attempt |
| 3. Attempts with such a phase | not applicable | not applicable | no attempt |
| 4. Blocking findings | not applicable | not applicable | no attempt |
| 5. Fix rounds | not applicable | one extra turn by design | no attempt |
| 6. Rework time, first hand-off to acceptance | not applicable | not applicable | no attempt |
| 6. Rework tokens (fix and review) | not applicable | not applicable | no attempt |
| 7. Unmet at first declared completion | no attempt | no attempt | no attempt |
| 7. Unmet at hand-off | no attempt | no attempt | no attempt |
| 9. Time to verified acceptance | no attempt | no attempt | no attempt |
| 11. Time by role | no attempt | no attempt | no attempt |
| 12. Tokens by role and model | no attempt | no attempt | no attempt |
| 13. Operator actions during attempts | no attempt | no attempt | no attempt |
| 13. Time a person spends reading results | no attempt | no attempt | no attempt |

## Measures, T5

| Measure | plain | plain-recheck | cct |
|---|---|---|---|
| 1. Delivered | no attempt | no attempt | no attempt |
| 1. Delivered, mean over tasks | no attempt | no attempt | no attempt |
| 1. Final tree accepted, handed off or not | no attempt | no attempt | no attempt |
| 2. Requirements met at first declared completion | no attempt | no attempt | no attempt |
| 2. Requirements met at the end (main result) | no attempt | no attempt | no attempt |
| 3. First review round rejected | not applicable | not applicable | no attempt |
| 3. Attempts with such a phase | not applicable | not applicable | no attempt |
| 4. Blocking findings | not applicable | not applicable | no attempt |
| 5. Fix rounds | not applicable | one extra turn by design | no attempt |
| 6. Rework time, first hand-off to acceptance | not applicable | not applicable | no attempt |
| 6. Rework tokens (fix and review) | not applicable | not applicable | no attempt |
| 7. Unmet at first declared completion | no attempt | no attempt | no attempt |
| 7. Unmet at hand-off | no attempt | no attempt | no attempt |
| 9. Time to verified acceptance | no attempt | no attempt | no attempt |
| 11. Time by role | no attempt | no attempt | no attempt |
| 12. Tokens by role and model | no attempt | no attempt | no attempt |
| 13. Operator actions during attempts | no attempt | no attempt | no attempt |
| 13. Time a person spends reading results | no attempt | no attempt | no attempt |

## Measures, T3

| Measure | plain | plain-recheck | cct |
|---|---|---|---|
| 1. Delivered | no attempt | no attempt | no attempt |
| 1. Delivered, mean over tasks | no attempt | no attempt | no attempt |
| 1. Final tree accepted, handed off or not | no attempt | no attempt | no attempt |
| 2. Requirements met at first declared completion | no attempt | no attempt | no attempt |
| 2. Requirements met at the end (main result) | no attempt | no attempt | no attempt |
| 3. First review round rejected | not applicable | not applicable | no attempt |
| 3. Attempts with such a phase | not applicable | not applicable | no attempt |
| 4. Blocking findings | not applicable | not applicable | no attempt |
| 5. Fix rounds | not applicable | one extra turn by design | no attempt |
| 6. Rework time, first hand-off to acceptance | not applicable | not applicable | no attempt |
| 6. Rework tokens (fix and review) | not applicable | not applicable | no attempt |
| 7. Unmet at first declared completion | no attempt | no attempt | no attempt |
| 7. Unmet at hand-off | no attempt | no attempt | no attempt |
| 9. Time to verified acceptance | no attempt | no attempt | no attempt |
| 11. Time by role | no attempt | no attempt | no attempt |
| 12. Tokens by role and model | no attempt | no attempt | no attempt |
| 13. Operator actions during attempts | no attempt | no attempt | no attempt |
| 13. Time a person spends reading results | no attempt | no attempt | no attempt |

## 8. Completion claims of the `cct` ledgers

As `session-analytics runs` counts them: phases, `cct` only. Not comparable with any figure above.

completion claims: 2 of 17 checked phases contradicted (11.8%); 1 said it was incomplete
per check: tests 0 of 17; tasks 2 of 17; first review round FAIL 4 of 17 (not in the rate)

## Appendix: what the run cost

33.05 US dollars by the tools' own estimate. Not a compared measure.
Operator actions outside attempts: 2.
Tool calls refused, by a missing permission or a hook: plain 0, plain-recheck 0, cct 1.
Tools that some sessions had and others did not: none.
