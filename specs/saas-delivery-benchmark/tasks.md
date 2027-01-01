# Tasks: a controlled comparison of CCT with a plain coding agent (issue 658)

**Approved for P1 to P3 on 2026-12-27; P4 and P5 each wait for the owner.**
Six phases. The first three spend nothing on runs. The fourth and fifth are
paid and each starts only on the owner's explicit word, after the gate
named for it. No phase's pull request closes an issue except the last.

Rules for every build session of every phase:

- No model call for a benchmark attempt, no harness launcher (`claude-code`,
  `codex-code`, `pi-code`, `kiro-code`, `cct start`), no `claude plugin
  eval`, no `scripts/benchmark` run with a real backend, in code, in a test
  or by hand. Tests use stand-ins. Only P4 and P5 run real models, and the
  owner starts them.
- No change to a shared schema under `benchmarks/schema/`, to
  `scripts/auto-build-loop.sh`, to review automation or to
  `scripts/session_analytics/`. If one seems needed, stop and say so.
- Nothing from a private repository or a third party's sessions.

## US1: The fixture pipeline, with no spending (P1)

Delivers the whole path on a toy task with stand-ins: run, seal, grade,
report, compare. Spec: US1, FR-1, FR-8 to FR-11, FR-14 to FR-26, SC-1.
Plan: test strategy 1, 2, 4, 6.

| # | Task | File(s) |
|---|---|---|
| 0 | **First, and a stop if it fails:** the attempt's machine (no shared folder, its own Docker, no route to the Mac's services, a fresh copy per attempt) and the isolation probe, shown to pass on it and to fail on a machine with a folder shared on purpose; the starting repository's stack builds and its tests run inside. The owner's running Lima machine and Docker are not touched | `benchmarks/adapters/saas_delivery/machine.py`, `benchmarks/adapters/saas_delivery/machine.yaml`, `benchmarks/evidence/saas-delivery/isolation/` |
| 1 | The adapter, with a toy application and one toy task whose checks are not sealed | `benchmarks/adapters/saas_delivery/__init__.py`, `benchmarks/adapters/saas_delivery/adapter.py`, `benchmarks/adapters/saas_delivery/fixture/` |
| 2 | Seal and unseal; the refusal to start beside a readable copy | `benchmarks/adapters/saas_delivery/seal.py` |
| 3 | Grading: clean copy, three runs, requirement verdicts, `acceptance.json`, the transcript search of FR-8 (requests to the public starting project, not mentions) | `benchmarks/adapters/saas_delivery/grade.py`, `benchmarks/adapters/saas_delivery/schema/acceptance.schema.json` |
| 4 | The stage runner: manifest, block order, ceilings, pause rules, attempt end states, intervention log | `benchmarks/adapters/saas_delivery/stage.py`, `benchmarks/adapters/saas_delivery/schema/manifest.schema.json` |
| 5 | The report and the paired comparison, every measure with counts and unknowns | `benchmarks/adapters/saas_delivery/report.py` |
| 6 | Registration, and stand-in backends for the tests that replay scripted ends | `scripts/benchmark_runner/_register.py`, `scripts/benchmark_runner/tests/fixtures/saas_delivery/` |
| 7 | Tests | `scripts/benchmark_runner/tests/test_saas_delivery_pipeline.py`, `scripts/benchmark_runner/tests/test_saas_delivery_analysis.py` |
| 8 | README: the adapter, the changed statement on authoring tasks (D7), and the status line of the harness's own gates, which were run on 2026-07-18 | `benchmarks/README.md` |
| 9 | Structure, changelog, pinned counts | `docs/repo-structure.md`, `CHANGELOG.md`, `tests/test-counts.env` |

Done when: the fixture run prints the same paired table twice, with a
failed, a timed-out, a budget-stopped, a void and an unknown attempt each in
its own place, and the isolation record of task 0 is committed.

## US2: The ten tasks and their validation, with no spending on runs (P2)

Spec: FR-6, FR-7, FR-9, FR-12, FR-13, "The tasks", SC-2. The largest phase:
about 10.5 days of authoring. It may be split into one pull request per two
tasks. Briefs, checks and solutions stay outside the repository until the
report: it is public. What is committed before is the hash of each.

| # | Task | File(s) |
|---|---|---|
| 1 | Pin the starting repository; the fetch into a cache; the host requirements (Docker, `uv`, the front end's tools, Playwright browsers) stated and checked by a preflight | `benchmarks/adapters/saas_delivery/REVISION`, `benchmarks/adapters/saas_delivery/fetch.py`, `benchmarks/adapters/saas_delivery/adapter.py` |
| 2 | T1 to T10: brief with numbered requirements, task metadata. Read from a directory outside the repository, named by a setting; **never committed before the report** | none in the repository; the hashes in `specs/saas-delivery-benchmark/commitments.md` |
| 3 | For each task: checks, reference solution, at least two wrong solutions. Written into the evaluator directory and sealed; **never committed before the report** | none in the repository |
| 4 | The validation command and its record | `benchmarks/adapters/saas_delivery/validate.py`, `scripts/benchmark_runner/tests/test_saas_delivery_validate.py` |
| 5 | Run the validation for all ten tasks; commit the record (which names checks by identifier and category, not by content) | `benchmarks/evidence/saas-delivery/validation/` |
| 6 | Check the starting project's newest public version for overlap with each task (FR-12) | `benchmarks/evidence/saas-delivery/validation/` |
| 7 | Pinned counts | `tests/test-counts.env` |

Owner in person: read each brief with its requirement and check list
(about 2.5 hours), sign the record, type the passphrase to seal.

Done when: every task's record shows reference passes, start fails the
new-behaviour checks and passes the regression checks, each wrong solution
fails, three runs agree, and the owner's signature.

## US3: The CCT arm and the proof of what each arm loaded, with stand-ins (P3)

Spec: FR-2 to FR-5, FR-14. Plan: test strategy 3 and 5.

| # | Task | File(s) |
|---|---|---|
| 1 | The `cct` backend: install a CCT copy without this feature's directories (FR-8) into the attempt's configuration directory, plan session, automatic approval, `automation.json`, driver, outcome; the snapshot wrapper | `scripts/benchmark_runner/backends/cct_auto_build.py` |
| 2 | The wrapper of the `plain` arm (cost ceiling, end state, cost, time to hand-off, full transcript) and `plain-recheck` on top of it | `scripts/benchmark_runner/backends/claude_code_recheck.py` |
| 3 | The arm record and `invalid_arm` | `benchmarks/adapters/saas_delivery/stage.py` |
| 4 | Registration and tests with a stand-in `claude` | `scripts/benchmark_runner/_register.py`, `scripts/benchmark_runner/tests/test_saas_delivery_arms.py` |
| 5 | Running an arm inside the machine; commands to start, resume, end early and grade a stage that is not a fixture; the pooling rule of FR-20 | `benchmarks/adapters/saas_delivery/stage.py`, `benchmarks/adapters/saas_delivery/__main__.py`, `benchmarks/adapters/saas_delivery/report.py` |
| 6 | A dry stage on the real starting repository with the stand-in, graded in the machine: both arms' records, the ledger, the two trees | `benchmarks/evidence/saas-delivery/dry-stage/` |
| 7 | README, pinned counts | `benchmarks/README.md`, `tests/test-counts.env` |

Done when: the dry stage shows a clean arm record for both arms, a ledger
for `cct`, both trees saved, and the report printed from them. If the
driver cannot run unattended on the starting repository without a change
to it, the phase stops and reports that.

## US4: The small run (P4, paid: the owner's "go")

It takes the place of the pilot and the full run below. Gate before it: US1 to
US3 merged; a clean trial; the checks sealed and their readable copies removed;
the manifest frozen and merged to the default branch (FR-19). Spec: "The small run".
At most 50 US dollars for all benchmark runs together.

| # | Task | File(s) |
|---|---|---|
| 1 | Freeze the manifest: ten tasks in the drawn order; three arms; one repetition; 13 dollars for an attempt, stop at 32, pause at 40% | `benchmarks/evidence/saas-delivery/small-run/manifest.json` |
| 2 | Run it; show the owner costs and times at the pause; go on or end | `benchmarks/evidence/saas-delivery/small-run/` |
| 3 | Unseal and grade; commit the records of every attempt | `benchmarks/evidence/saas-delivery/small-run/` |
| 4 | The report, and the documents of US6 at the size of this run | `docs/` |

Done when: the owner has a report in which every attempt is listed.

Done on 2026-12-30, with the documents of US6: 19 attempts, six complete tasks.

## Not run now: the pilot of the larger experiment

Gate before it: US1 to US3 merged; D1 to D7 decided; the key and its spend
limit in place; the pilot's manifest frozen, committed and pushed, with the
hashes of the
briefs and archives (FR-19). Spec: "The run
matrix and the budget", SC-3. Ceiling 300 US dollars.

| # | Task | File(s) |
|---|---|---|
| 1 | The second reader's pass over the ten briefs and check lists (FR-12); fix what it finds, re-validate | `benchmarks/evidence/saas-delivery/validation/` |
| 2 | Freeze the pilot manifest: T1, T2, T4; `plain` and `cct`; two repetitions | `benchmarks/evidence/saas-delivery/pilot/manifest.json` |
| 3 | Run the stage, unattended; then unseal and grade | `benchmarks/evidence/saas-delivery/pilot/` |
| 4 | The pilot note: the six points of "The pilot must show", each yes or no from the records; measured cost and time per attempt; how many attempts of each arm reached each ceiling; the full run's ceilings restated from them | `benchmarks/evidence/saas-delivery/pilot/PILOT.md` |

Done when: the owner has the note and decides on the full run.

## Not run now: US5, the full run of the larger experiment

Gate before it: the pilot note; the owner's decision on D3 and D4 with the
pilot's figures; the full manifest frozen and pushed; the overlap check
repeated that day. Spec: FR-17 to FR-20, SC-4.
Ceiling 700 US dollars with two arms, 900 with three.

| # | Task | File(s) |
|---|---|---|
| 1 | Freeze the full manifest | `benchmarks/evidence/saas-delivery/full/manifest.json` |
| 2 | Run the stage; unseal and grade | `benchmarks/evidence/saas-delivery/full/` |
| 3 | Commit the per-attempt records and the grading records; now publish the checks, references and wrong solutions | `benchmarks/evidence/saas-delivery/full/`, `benchmarks/adapters/saas_delivery/evaluator/` |

## US6: The three documents (P6)

Spec: "Documents", "The summary's sentences", FR-27, SC-5, SC-6. Plan: test
strategy 7.

| # | Task | File(s) |
|---|---|---|
| 1 | The technical report | `docs/saas-delivery-benchmark.md` |
| 2 | The one-page summary | `docs/saas-delivery-benchmark-summary.md` |
| 3 | The design-partner guide | `docs/saas-delivery-benchmark-partner-guide.md` |
| 4 | The wording test | `scripts/benchmark_runner/tests/test_saas_delivery_wording.py` |
| 5 | Links, changelog, pinned counts | `docs/README.md`, `benchmarks/README.md`, `CHANGELOG.md`, `tests/test-counts.env` |

Done when: a reader who was not part of the run rebuilds the summary's
figures from the committed records with the report's commands.
