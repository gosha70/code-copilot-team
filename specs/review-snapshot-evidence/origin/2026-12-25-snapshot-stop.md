# The intermittent stop: what is known (2026-12-25). There is no GitHub issue; it is described in pull request 645.

**Seen once.** In a full run of tests/test-auto-build-loop.sh on macOS (bash 3.2), the scenario "#405: a pitch run moves its hill chart" ended with exit 4 in phase 1: S1 at `downhill`, no commit under `collaboration/`. The run's output and its project were deleted by the suite, so the reason is not known. The same scenario passed in the next full run, 54 times alone (50 of them five at a time), and in CI.
An earlier single failure in another loaded full run, in the test of the "corrupt frozen contract" message, passed 3/3 and 72/72 afterwards. No cause was found.

**What the state allows** (from reading): a stop after `hill_phase_start` and no later than the phase's review commit: build_session_error, git_anomaly, test_failure, or one of the review stops (review_breaker, review_inconclusive, provider_unavailable, runner_error, cost_accounting_failed), origin_gate.

**The best guess, not proven:** the snapshot step of scripts/review-round-runner.sh (`_rr_snapshot_list | tar -cf - ... | tar -xf -` under `pipefail`). macOS tar can stop reading at the end marker before the padding arrives; the writing tar then gets a broken pipe and the pipeline fails; the runner exits 4 and the driver stops as runner_error. With the padding delayed on purpose by 10 ms or more the pipeline failed 20 of 20 times although all 9 files were extracted; with 1 ms or less 0 of 20. The real tar on both ends failed 0 of 800 plain runs and 0 of 1,200 runs with an attempt to pause the writer.

**What the external reviewer asked of any fix (a separate agent, not the owner):**
> * Evidence first: the stop should record which side of the pipe failed and its error output, so the next natural failure confirms or rules out the theory.
> * A check on the result, not the exit code alone: if every file arrived, the copy should count as done. That must not hide a copy that is really incomplete.

Also proposed by our code reviewer: when a driver run in the suite ends with an unexpected exit code, print the `PARK:` line from its output, so that a failed scenario names its stop.
