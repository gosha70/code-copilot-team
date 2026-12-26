---
feature_id: review-snapshot-evidence
spec_mode: full
status: approved
date: 2026-12-25
issue: none
origin:
  transcripts:
    - specs/review-snapshot-evidence/origin/2026-12-25-snapshot-stop.md
---

# Spec: the review snapshot is copied without a pipe, and a snapshot that fails says which step failed

There is no GitHub issue. The origin is a note of what is known about one
intermittent stop, written on 2026-12-25 and kept verbatim in
`origin/2026-12-25-snapshot-stop.md`; the stop is also described in pull
request 645. This pull request is linked to no issue.

## What was seen, what is guessed, what this change does

**Seen.** Once, in a full run of `tests/test-auto-build-loop.sh` on macOS, the
scenario "#405: a pitch run moves its hill chart" ended with exit 4 in phase
1. The suite deleted the run's output and its project, so the reason of the
stop was never read. The scenario passed in the next full run, 54 times
alone, and in CI.

**Guessed, not proven.** The stop was `runner_error`, raised by the snapshot
step of `scripts/review-round-runner.sh`. That step is one pipeline under
`pipefail`: a list of files, a `tar` that writes an archive to a pipe, and a
`tar` that reads it. If the reading `tar` stops at the archive's end marker
before the writing `tar` has sent its last padding, the writer gets a broken
pipe, the pipeline fails, and the runner exits 4 although every file was
extracted. With the padding delayed on purpose the pipeline fails every time;
with the real `tar` on both ends it did not fail in 2,000 runs. Nothing ties
the stop that was seen to this step.

**What this change does, whatever the cause was.**

1. The snapshot no longer has a pipe between two `tar` processes, so the
   failure the guess describes cannot happen in it. This is true of the
   guessed mechanism; it is not a claim about the stop that was seen.
2. A snapshot that fails says which of its steps failed, with that step's
   exit status and its error output, on stderr and in a file the driver
   keeps. Today it says only "could not snapshot the project" and throws the
   error output away.
3. A driver run in `tests/test-auto-build-loop.sh` that ends with an
   unexpected exit code names its stop in the failure line, so the next
   intermittent failure of that suite is not lost with its project.

If the stop comes back after this change, the guess was wrong or incomplete,
and points 2 and 3 are what will say so.

## Terms

- **Runner**: `scripts/review-round-runner.sh`.
- **Driver**: `scripts/auto-build-loop.sh`. It is not changed here.
- **Snapshot**: the copy of the project the runner makes in a temporary
  directory before it invokes a reviewer. The reviewer's working directory is
  the snapshot's `workspace/` directory. The snapshot holds the files git
  knows about that exist (tracked, plus untracked files that are not
  ignored), never `.git`, never what `.gitignore` excludes; for a project
  that is not a git repository it holds the whole tree without `.git`.
- **Snapshot directory**: the temporary directory the runner creates with
  `mktemp -d`, the parent of `workspace/`. The runner removes it when it
  exits.
- **Review directory**: `$CCT_REVIEW_DIR`, by default `.cct/review/` in the
  project: where the runner keeps `state.json` and the findings files.
- **Step**: one of the three things the snapshot does, each named in a
  message exactly so: **listing the files** (repository only), **writing the
  archive**, **reading the archive**.

## User Scenarios

### US1: A snapshot cannot fail because of how one process reads another's pipe, and a snapshot that does fail names its step (Priority: HIGH)

An unattended run stops as `runner_error` in the middle of the night. Today
the owner finds "could not snapshot the project" in the terminal, if the
terminal is still there, and nothing else. After this change the snapshot is
made in steps that each finish before the next starts, so a step's status is
that step's own; and when one fails, the terminal and
`.cct/review/snapshot-error.txt` name the step, its exit status and what it
wrote to stderr. A snapshot that lacks a file still stops the round.

The same pull request makes the driver suite print the stop of a run whose
exit code was not the expected one.

## Requirements

### The snapshot is made in steps (point 2 of the origin's review request)

- **FR-1 No pipe between the archive's writer and its reader.** The runner
  writes the archive to a file in the snapshot directory, outside
  `workspace/`, and when that has finished, extracts the file into
  `workspace/`. For a repository, the list of files is complete before the
  archive is written: the `tar` that writes does not read the list from a
  process that is still running. This holds for both paths of the snapshot:
  the repository and the project that is not a repository.
- **FR-2 Each step decides for itself.** A step that exits non-zero fails the
  snapshot: the runner exits 4 before any reviewer is invoked, exactly as a
  failed snapshot does today. No step's failure is forgiven, and no
  comparison of the copy with the project is added (see "Decisions", D1).
  The review gate is therefore not weaker than today: every failure the
  pipeline reported as non-zero is still reported by the step it belongs to.
- **FR-3 What the snapshot holds does not change.** The same files as today,
  with the same exclusions; read-only directories in the project are still
  copied (the reason `tar` is used); a tracked file deleted from the working
  tree is still skipped; `workspace/.git` present after the copy is still a
  failure with its own message.
- **FR-4 Nothing of the copy is left beside the workspace.** Before a
  reviewer is invoked, the archive file and the list are removed; a step's
  error output is never a file there. When the reviewer starts, the snapshot directory holds
  `workspace/` and nothing else, as today. When the snapshot fails, the
  runner's existing exit handler removes the snapshot directory with what is
  in it.

### A failed snapshot names its step (point 1)

- **FR-5 The message.** When a step fails, the runner writes to stderr:
  - a first line that starts with `[review-runner] FATAL: could not snapshot
    the project`, names the step (as "Terms" spells it) and its exit status, and ends
    with `-- RUNNER_ERROR (code 4)` as the runner's other fatal lines do;
  - then the step's error output: the last 20 lines of what the step wrote to
    stderr, each line prefixed `[review-runner]`, under a line that says
    whose output it is and that it is the last 20 lines; or, when the step
    wrote nothing to stderr, one line that says so.
  The error output of the step is not discarded any more: `git ls-files` and
  both `tar` runs write stderr where the runner can read it back. It is held
  in memory, not in a file, because a full disk under the snapshot directory
  would lose the text that says so. Control characters other than newline and
  tab are dropped from it, byte by byte, so that a file name cannot send an
  escape sequence to a terminal; UTF-8 names stay readable. Error output of a
  step that succeeds is not shown.
- **FR-6 The record.** The same text is written to `snapshot-error.txt` in
  the review directory. The driver leaves the review directory in place at a
  `runner_error` stop and a later run sets it aside under
  `.cct/review-stale-<time>` without deleting it, so the file is there after
  the run. The runner removes a `snapshot-error.txt` left by an earlier round
  when it starts a snapshot, so the file never describes a snapshot other
  than the last one. If the file cannot be written, the snapshot failure is
  reported on stderr all the same and the exit code is still 4.
- **FR-7 Nothing else about the stop changes.** Exit code 4; the driver's
  `runner_error` stop, its detail text, its escalation and its refusal to
  resume are untouched (the driver is another group's script in this batch).
  The other fatal messages of the runner are untouched, including "could not
  create the snapshot directory" and "could not create the snapshot
  workspace".

### How the message reaches a reader (traced, not changed)

The driver runs the runner with the runner's stdout and stderr sent to the
driver's own stderr. So FR-5's lines appear on the driver's stderr directly
above its `PARK:` line. The driver does not copy them anywhere: its stop
detail for exit 4 is a fixed sentence, and neither the escalation file nor the
journal carries the runner's words. A reader who has only the ledger
therefore learns the step from `.cct/review/snapshot-error.txt` (FR-6) and
from nowhere else. Naming that file in the driver's stop detail is a change
to the driver and is left as a follow-up (see "Out of scope").

### The suite names a run's stop (point 3)

- **FR-8** In `tests/test-auto-build-loop.sh`, when `assert_exit` fails, it
  prints, after its `FAIL:` line and indented under it, what the suite's
  `OUTPUT` variable holds about a stop: every line that contains `PARK:` or
  `[review-runner] FATAL`; when there is no such line, the last 5 lines; when
  `OUTPUT` is empty or unset, nothing. The lines keep their order, and each
  is printed as four spaces, `last captured output: ` and the line. The
  label is deliberate: `assert_exit` is also called
  for exit codes that did not come from the last driver run, and `OUTPUT` is
  then the most recent capture, not necessarily that command's.
- **FR-9** Nothing else in that suite changes: no assertion is added, removed
  or loosened; `PASS` and `FAIL` are counted as before; a passing
  `assert_exit` prints what it printed before; the pinned count stays as it
  is. The whole change is inside the body of `assert_exit`.

### Docs

- **FR-10** One new entry in `CHANGELOG.md` under `[Unreleased]`, "Changed".
  It says what was seen, that the cause is not proven, and what the change
  does; it does not say that a stop was fixed. No other document describes
  the snapshot's mechanics or the `runner_error` stop today, and none is
  changed.

## Constraints / What NOT to Build

- No claim, in code comments, the changelog, commit messages or the pull
  request text, that this change fixes the stop that was seen.
- No change to `scripts/auto-build-loop.sh`, `scripts/cooldown-supervisor.sh`,
  `scripts/harness-probe.sh` or anything under a `.claude/` directory.
- No comparison of the snapshot with the project (file counts, sizes or
  contents), no retry of a failed step, no fallback to another copy method.
- No new configuration key or environment variable. The number of error
  lines shown is a named constant in the runner.
- No change to which files the snapshot holds, to the sandbox environment, or
  to any exit code.
- In `tests/test-auto-build-loop.sh`, nothing outside the body of
  `assert_exit`.
- `shared/skills/review-loop/SKILL.md` is not edited (see "Out of scope").

## What was reproduced (2026-12-25, macOS, bash 3.2, bsdtar 3.5.3)

- **The forced failure.** With a stand-in `tar` first on `PATH` that behaves
  as the guess describes (the reader stops at the end of the archive; the
  writer then sends more padding and exits 141 when the write is refused),
  the runner on master exits 4 with "could not snapshot the project" and no
  reviewer runs. With a prototype of FR-1 the same round passes and the
  reviewer sees every file. The stand-in is a shell script; it raises no
  signal.
- **The three real failures** (a stand-in that fails one step each): master
  prints the same single line for all three; the prototype names "reading
  the archive (exit 7)" with the stand-in's stderr, "writing the archive
  (exit 9)" with the line for no error output, and "listing the files (exit
  128)" with git's message. In all three no reviewer runs, on master and on
  the prototype.
- **A project that is not a repository** reaches the snapshot and passes a
  round, so that path is reachable and is covered (SC-5).
- **Cost** on this repository (2,619 files, 34 MB): the pipeline 1.7 to 2.0
  s; list file, archive file, extraction 2.7 to 2.9 s; the archive file is
  the size of the sources (34 MB) and exists only during the copy. The two
  copies were identical (`diff -r`).
- **The existing suite**: `tests/test-review-loop.sh` passes 239 of 239
  against the prototype.

## Success Criteria

In `tests/test-review-loop.sh`, beside the existing snapshot tests, each in a
throwaway project with stand-ins in a temporary directory put first on `PATH`
for that run only:

- **SC-1 (the forced failure; fails on master, passes after)** Under a
  stand-in `tar` that models the guess for an archive written to and read
  from a pipe, and passes every other call to the real `tar`: the round
  passes (exit 0), and a reviewer that lists its working directory saw every
  tracked file of the project.
- **SC-2** In that same round the reviewer saw nothing beside `workspace/` in
  the snapshot directory (FR-4).
- **SC-3 (a file is missing: the gate holds)** Under a stand-in whose
  extraction loses a tracked file, writes 31 lines to stderr and exits 7: the
  runner exits 4; no reviewer is invoked and no findings file is written; the
  message names "reading the archive" and "exit 7"; it carries the last line
  the stand-in wrote and does not carry its first line (the 20-line limit).
- **SC-4** `snapshot-error.txt` in the review directory holds the same step,
  status and last line; and a following round in the same project without
  the stand-in passes and leaves no `snapshot-error.txt`.
- **SC-5** Under the stand-in of SC-1, a project that is not a git repository
  passes its round and the reviewer saw its file.
- **SC-6** Under a stand-in whose archive-writing call exits 9 and writes
  nothing: exit 4, the message names "writing the archive" and "exit 9" and
  says that the step wrote no error output. The same stand-in stops a
  project that is not a git repository in the same way: exit 4, "writing the
  archive", no reviewer.
- **SC-6a** Under a stand-in whose archive-writing call names a file with a
  UTF-8 letter and an escape sequence, then empties every file beside
  `workspace/` as a full disk would, and exits 1: exit 4, and the message
  carries that line with the letter and without the escape character.
- **SC-7** Under a stand-in `git` that fails only `ls-files` with exit 128
  and a message: exit 4, the message names "listing the files", "exit 128"
  and git's message.
- **SC-8** Every existing assertion of `tests/test-review-loop.sh` still
  passes unchanged, among them: read-only directories in the project, the
  ignored trees and `.git` absent from the snapshot, and the failed `mktemp`.
- **SC-9** The pinned count of `tests/test-review-loop.sh` is the suite's
  real total, the same number in `tests/test-counts.env` and in the
  `test-review-loop.sh` line of `docs/repo-structure.md`.

For the driver suite:

- **SC-10** `tests/test-auto-build-loop.sh` passes whole with its pinned
  count unchanged by this work, and `git diff 5feb38b -- tests/test-auto-build-loop.sh`
  shows changes only inside `assert_exit`.
- **SC-11** `tests/test-review-loop.sh` cuts `assert_exit` out of the driver
  suite and holds its output: a failing call prints the `PARK:` line and the
  runner's fatal line of a sample output, the last 5 lines of an output
  without either, nothing extra for an empty or unset output, and counts one
  failure each time; a passing call prints one `PASS:` line. With the
  function gone, or without its text, these assertions fail.

For the text:

- **SC-12** The changelog entry and the pull request text state what was
  seen, what is guessed and what the change does, and neither says the stop
  was fixed.

## Out of scope, left as follow-ups

- **The driver's stop detail does not name the runner's message.** A
  `runner_error` escalation would be easier to read if its detail quoted the
  runner's fatal line or named `.cct/review/snapshot-error.txt`. That is a
  change to `scripts/auto-build-loop.sh`.
- **`scripts/harness-probe.sh` has a pipeline of the same shape** (`git
  archive` into `tar -x`). It was not examined here.
- **`shared/skills/review-loop/SKILL.md` says the snapshot is made with `cp
  -R`.** It has not been true since the snapshot moved to `tar`; correcting
  it means regenerating the adapters and is not part of this work.
- The other fatal exits of the runner keep their one-line messages.

## Decisions taken without the owner

- **D1: the archive goes through a file; the copy is not compared with the
  project.** The review asked that the result decide and not the exit status
  alone. Two designs meet the purpose. (a) Keep the pipe and, when it reports
  a failure, compare the copy with the list (every file present, same size
  or same content) and accept the snapshot when they agree. (b) Remove the
  pipe, so that no step can fail because of another's reading, and keep
  trusting each step's own status. (b) is chosen, alone. With (a) a non-zero
  status would be forgiven on the strength of a check that has to be right
  about symbolic links, modes, files changing under it and files `tar`
  truncated, in a place where a wrong "complete" lets a reviewer pass code it
  never saw; and it costs a second read of every file. With (b) there is
  nothing to forgive: a step that reports a failure failed at its own work,
  and that stops the round as it does today. What (b) does not do: accept a
  snapshot whose `tar` exits non-zero for a reason of its own although the
  files arrived. That case fails today and still fails, now with its error
  output.
- **D2: where the archive file goes, and what it costs.** In the snapshot
  directory, beside `workspace/` and never inside it, and it is removed
  before a reviewer runs, so the reviewer's sandbox sees what it sees today.
  The snapshot directory is already where a full copy of the sources is
  written, so the archive adds, for the length of the copy, as much disk
  again as the sources take (what git knows about, not ignored trees), on
  the same file system. Measured here it added about one second to a
  two-second copy. A project whose sources do not fit twice in the temporary
  file system now fails at "writing the archive" or "reading the archive"
  with the tool's message, where before it failed at the copy with none. The
  message survives because a step's error output is held in a shell variable
  and not in a file on the disk that is full (FR-5).
- **D3: the record is a file in the review directory.** It is the one place
  the runner can write that the driver keeps after a `runner_error` stop
  without a change to the driver.
- **D4: 20 lines of error output.** Enough for `tar`'s per-file messages to
  show their pattern, small enough for a terminal. The first line of the
  message and the record always carry the step and status.
- **D5: the suite's failure line also shows the runner's fatal line.** The
  request was for the `PARK:` line. For a `runner_error` stop that line says
  only that the runner crashed; the line that names the step is the runner's,
  printed just above it, so both are shown.
- **D6: the check of `assert_exit` lives in `tests/test-review-loop.sh`, not
  in the driver suite.** A test inside the driver suite would move its pinned
  count, which this work must not do; a check in this feature's
  `test.command` would run nowhere else and end with the feature.
- **D7: `tests/test-peer-review.sh` gets no test.** It tests
  `scripts/peer-review-runner.sh`, which makes no snapshot. It is run by
  `test.command` and not edited.
