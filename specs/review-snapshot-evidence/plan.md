---
feature_id: review-snapshot-evidence
spec_mode: full
risk_category: integration
justification: |
  The change is small, but it is in the step every gating review round passes
  through before a reviewer runs, and a mistake there either stops every
  unattended run or lets a reviewer pass a copy that lacks files. So full
  mode.
status: approved
date: 2026-12-25
issue: none
origin:
  transcripts:
    - specs/review-snapshot-evidence/origin/2026-12-25-snapshot-stop.md
  origin_claim: |
    One intermittent stop was seen once in the driver suite ("exit 4 in phase
    1"), its reason unknown because the suite deleted the run. "The best
    guess, not proven: the snapshot step of scripts/review-round-runner.sh
    (`_rr_snapshot_list | tar -cf - ... | tar -xf -` under `pipefail`)". An
    external reviewer (a separate agent, not the owner) asked of any fix:
    "Evidence first: the stop should record which side of the pipe failed and
    its error output, so the next natural failure confirms or rules out the
    theory" and "A check on the result, not the exit code alone: if every
    file arrived, the copy should count as done. That must not hide a copy
    that is really incomplete." Our code reviewer proposed: "when a driver
    run in the suite ends with an unexpected exit code, print the `PARK:`
    line from its output, so that a failed scenario names its stop."
---

# Plan: the review snapshot is copied without a pipe, and a snapshot that fails says which step failed

Approved under the owner's instruction of 2026-12-25, verbatim: "continue
working on the next issues. You are allowed to init a group of agents - each
group works on each issue: you can use Fable for plan and final CR; otherwise
- use Opus 5.6 with appropriate effort". The owner reviews the pull request;
nobody else merges.

The reviewer quoted in the origin is a separate agent, not the owner. This
pull request is linked to no issue. The cause of the stop that was seen is
not proven, and nothing here may say it is fixed (spec.md, "What was seen,
what is guessed, what this change does").

## Files

| File | Change | Requirement |
|---|---|---|
| `scripts/review-round-runner.sh` | the snapshot step only: list, archive file, extraction as three steps; the failure message and `snapshot-error.txt`; the comment above the step | FR-1 to FR-7 |
| `tests/test-review-loop.sh` | tests for SC-1 to SC-7 and SC-11, after the existing snapshot tests | SC-1 to SC-8, SC-11 |
| `tests/test-counts.env`, `docs/repo-structure.md` | the pinned count of `test-review-loop.sh`, the same number in both; no other line | SC-9 |
| `tests/test-auto-build-loop.sh` | the body of `assert_exit`, nothing else | FR-8, FR-9 |
| `CHANGELOG.md` | one new entry under `[Unreleased]`, "Changed" | FR-10 |

No other file changes. In particular: not `scripts/auto-build-loop.sh`, not
`scripts/cooldown-supervisor.sh`, not `scripts/harness-probe.sh`, nothing
under a `.claude/` directory, nothing under `shared/` (so nothing is
regenerated), and not the pinned count of `test-auto-build-loop.sh`.

## Design

### The snapshot in steps (FR-1 to FR-4)

Today (repository): the list function, a `tar` writing to stdout and a `tar`
reading stdin are one pipeline, with all error output discarded; any
non-zero status in it fails the snapshot. The project that is not a
repository has the same pipeline without the list.

After:

1. **Listing the files** (repository only). The existing list function writes
   its NUL-separated list to a file in the snapshot directory. The `git
   ls-files` inside it no longer discards its stderr. The step's status is
   the function's.
2. **Writing the archive.** `tar` writes the archive to a file in the
   snapshot directory, reading the names from the list file (repository) or
   taking the whole tree without `.git` (not a repository), with the options
   it has today.
3. **Reading the archive.** `tar` extracts that file into `workspace/`.

Each step runs to its end before the next starts, has its stderr captured in
a shell variable (a file in the snapshot directory would be lost on a full
disk, spec D2), and is checked on its own exit status. The
first step that exits non-zero ends the snapshot through one failure
function (below). After the third step the archive and the list are removed;
then the existing check for a `.git` in
the workspace runs as today.

The runner is under `set -euo pipefail`. A step's status must be collected
without `set -e` ending the script first, and without a bare `local x=$(...)`
or a pipeline hiding it.

Options used are ones both bsdtar (macOS) and GNU tar accept: `-C`, `--null`,
`-T <file>`, `--exclude`, `-cf <file>`, `-xf <file>`.

### The failure function (FR-5 to FR-7)

One function takes the step's name, its exit status and its captured
stderr, from which it drops control characters other than newline and tab. It builds the text once (the fatal line; then either the
labelled last lines, each prefixed, or the line saying there was no error
output), writes it to stderr and to `snapshot-error.txt` in the review
directory, and exits 4. Writing the record must not be able to change the
exit code or suppress the stderr text. The line limit is a named constant
(20). The runner's existing EXIT handler removes the snapshot directory.

The fatal line keeps the words `could not snapshot the project` and the
ending `-- RUNNER_ERROR (code 4)`.

At the start of the snapshot step the runner removes a `snapshot-error.txt`
left in the review directory.

The step names are spelled as spec.md "Terms" spells them; the tests look
for them.

### The suite's failure line (FR-8, FR-9)

Inside `assert_exit` of `tests/test-auto-build-loop.sh`, in the failing
branch, after the existing `FAIL:` line and the `FAIL` count: select from
`${OUTPUT:-}` the lines containing `PARK:` or `[review-runner] FATAL` (fixed
strings), or else its last 5 lines, and print each as four spaces, `last
captured output: `, the line. The suite runs under `set -uo pipefail`: a
`grep` that finds nothing must not end or fail anything, and an unset
`OUTPUT` must not be an error. No helper function is added outside
`assert_exit`: `tests/test-review-loop.sh` extracts that one function to
check it.

## Test strategy

All new tests are in `tests/test-review-loop.sh`, directly after the test of
the failed `mktemp`, using that suite's `setup_project`, `write_state` and
the pattern of the existing snapshot tests (a reviewer script that records
what it sees and answers PASS; a stand-in put first on `PATH` for one runner
call). The stand-ins, as prototyped (scratch files are not part of the
bundle; the behaviour below is what matters):

- **The pipe stand-in (SC-1, SC-2, SC-5).** A `tar` script that resolves the
  real `tar` when the fixture is written. Called to write an archive to
  stdout: it has the real `tar` write the archive to a file in the fixture's
  state directory, sends that file to stdout, waits (bounded) for the reader
  stand-in's "done" marker, then ignores SIGPIPE and keeps writing blocks of
  zeros until a write is refused, and exits 141; if no write is refused
  within its bound it exits 0. Called to read an archive from stdin: it waits
  (bounded) for the writer's file, feeds exactly that many bytes of stdin to
  the real `tar`, writes its "done" marker and exits with the real `tar`'s
  status without reading further. Any other call goes to the real `tar`
  unchanged. On master this fails the runner every time; it does so on Linux
  as on macOS because the stand-in, not the real `tar`, decides when reading
  stops. It raises no signal: 141 is an exit code.
- **The losing reader (SC-3, SC-4).** A `tar` script: on an extracting call it
  runs the real `tar`, deletes one tracked file from the destination, writes
  31 lines to stderr of which the first and the last are recognisable, and
  exits 7.
- **The failing writer (SC-6).** A `tar` script: on an archive-writing call it
  exits 9 and writes nothing. It also serves the project that is not a
  repository.
- **The full disk (SC-6a).** A `tar` script: on an archive-writing call it
  writes one line to stderr with a UTF-8 letter and an escape sequence,
  empties every file beside the workspace and exits 1.
- **The failing list (SC-7).** A `git` script that exits 128 with a message
  for `ls-files` and passes every other call to the real `git`.

The stand-ins must match the call by what it does (create, extract, to or
from a pipe), not by one exact spelling of the arguments, where that is
practical.

Each SC that says "no reviewer is invoked" is checked by a marker file the
reviewer script would have written and by the absence of a findings file.

SC-1 is the test that fails before and passes after: run it against master's
runner once and record the failing output in the build's final message.

`tests/test-auto-build-loop.sh` gets no test (spec D6). Its `assert_exit` is
checked by `tests/test-review-loop.sh`, in a section after the snapshot
tests: the function is cut out of the driver suite and run in a shell of its
own (SC-11), and the whole suite is run by `test.command`
because the driver calls the runner in every scenario that reaches a review.

## test.command

`automation.json` holds it. In order, under a throwaway `HOME`, failing
`cmux` and `osascript` stand-ins first on `PATH`, node 24 next, and
`LC_ALL=en_US.UTF-8`:

1. `bash scripts/check-doc-accuracy.sh` and the site content step (the
   changelog and `docs/repo-structure.md` change).
2. The `test-review-loop.sh` line of `docs/repo-structure.md` gives the
   number in `tests/test-counts.env`.
3. `tests/test-peer-review.sh`, `tests/test-review-loop.sh`,
   `tests/test-auto-build-loop.sh`.

Measured on this Mac on 2026-12-25, before the build: steps 1 and 2 and the
first two suites took 73 seconds. The driver suite was not run whole by the
planner; it takes 40 to 46 minutes here, so `timeout_sec` is 5400.

## Phases

One phase (tasks.md, US1). The work is one small change with its tests; a
second phase would cost two more runs of the driver suite for nothing.

## Risks

- **A step's status lost to `set -e` or to a pipeline.** The list function
  ends in a pipeline of `git` and a `while` loop; with `pipefail` its status
  is git's when git fails. SC-7 is the test.
- **Disk.** The archive doubles the temporary space the snapshot needs while
  it is made (spec D2). A full temporary file system now fails with a named
  step and the tool's message.
- **GNU tar and bsdtar differ in exit codes and messages.** The tests assert
  the stand-ins' codes and words, never the real tools'.
- **The driver suite calls `assert_exit` several hundred times.** A mistake in it
  could fail or abort the suite; the whole suite is in `test.command`, and
  SC-11 pins its output.
- **Group A edits `tests/test-auto-build-loop.sh` at the same time.** The
  edit here is confined to `assert_exit` so that a merge is trivial.
- **The pinned count of `test-review-loop.sh`** is in two shared files; only
  that suite's line is touched in each.
- **Not proven.** If the stop that was seen had another cause, this change
  does not remove it. FR-5, FR-6 and FR-8 are there so that its next
  occurrence can be read.
