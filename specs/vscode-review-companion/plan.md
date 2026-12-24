---
feature_id: vscode-review-companion
spec_mode: full
risk_category: integration
justification: |
  A new shipped package that runs inside the user's editor, reads names and
  paths from files and from a local API (a trust boundary: what may be
  opened, and what text may be put in a terminal), a test that starts a real
  editor on the developer's machine, and a new CI workflow. Full mode.
status: approved
date: 2026-12-24
issue: https://github.com/gosha70/code-copilot-team/issues/532
origin:
  issue: gosha70/code-copilot-team#532
  urls:
    - https://github.com/gosha70/code-copilot-team/issues/532
  transcripts:
    - specs/vscode-review-companion/origin/2026-12-24-issue-532.md
    - specs/vscode-review-companion/origin/2026-12-24-task-instruction.md
  origin_claim: |
    "The useful product enhancement is an in-editor review and steering
    surface for CCT cycles. An editor extension should make the existing
    evidence and human decision points easy to reach; it should not become a
    new agent runtime." "Start with a focused local review view ... Then add
    a thin VS Code companion extension that identifies the workspace/feature
    and opens that view, the relevant source locations, and existing CCT
    commands. The extension displays the authoritative state; CCT's runtime
    continues to own execution, policy, gates, and review decisions." "No
    new approval path can skip CCT's existing audit record or safety
    checks." "The IDE extension does not imply runtime enforcement where CCT
    has none." (issue #532)
---

# Plan: the VS Code review companion (#532, second step)

Approved under the owner's standing instruction of 2026-12-22 for this batch
(plan and implement without a human in the loop; the owner reviews the PR).
The batch of 2026-12-24 runs under the same instruction; the task for this
issue is in `origin/2026-12-24-task-instruction.md`.

## Where this differs from the issue

| The issue says | This plan | Why |
|---|---|---|
| "opens ... existing CCT commands" | Shows them as text and can type one of two exact command shapes into a terminal without running it | The extension must add no decision path; the person presses Enter |
| "Support for other editors can follow" | VS Code only, one version | As the issue says |
| A sample feature demonstrates a cycle | The committed sample run of the first step, driven from the editor by the in-editor test | A live cycle cannot be part of a test; the spec says so beside item 5 |

Each acceptance item of the issue has an answer; what each stands on is the
table in `spec.md`, "What this delivers of #532". Item 1's links to the
changed files were missing from the first build and were added after its
code review (FR-18).

## The proof run (2026-12-24, by the planner, outside the worktree)

A minimal extension and test were run in VS Code 1.151.1
(`/Applications/Visual Studio Code.app/Contents/MacOS/Code`), started
directly with `--extensionDevelopmentPath`, `--extensionTestsPath`,
`--user-data-dir` and `--extensions-dir` under a fresh temporary directory,
while the owner's own VS Code was running. What it established:

1. The instance starts as a separate one, the test's `run()` executes inside
   its extension host, and the process exits by itself with the test's
   result as its exit code (0 on pass), 15 to 25 seconds in all.
2. A tab the extension owns, holding a frame, loads a page from a loopback
   port, and the page's script runs **only when the tab allows scripts**:
   with scripts off the frame's document was requested but its script never
   ran. A check that only sees the request would pass on a dead page.
3. Text sent to a terminal without a line end was not run; the same text
   sent with one was (a control), within a second.
4. `@vscode/vsce` 4.1.1 packaged the extension, and the editor's
   command-line tool installed that `.vsix` into the throwaway extensions
   directory in under a second with no window; the instance then loaded the
   installed copy.
5. **A test instance writes outside its profile unless told not to.** The
   first run rewrote the owner's `~/.vscode/argv.json`: the throwaway
   profile turned telemetry off, and the editor copies that into
   `enable-crash-reporter` in `argv.json`, which is per user, not per
   profile. That run also ended early with exit 1 and no test error. With
   `VSCODE_PORTABLE` set to a directory inside the temporary one, the
   instance kept its own `argv.json` there and three runs out of three
   passed with the owner's file unchanged (digest compared).
6. With `VSCODE_PORTABLE`, the data directory's path must be short: the
   editor's socket path has a 103-character limit, and a long name under
   the macOS temporary directory stopped the instance in two seconds.
7. A throwaway `HOME` is worse, not better: the frame took 15 seconds
   instead of half a second, and one run in three never exited (the
   launcher's time limit ended it by process id, which is how that path was
   exercised).
8. Each instance leaves one small log file in `~/.copilot/logs/`.
9. The Studio's review page sends no header that forbids framing (read from
   a Studio started on a spare port and stopped again).

Not established: anything on Linux or Windows; any other VS Code version.

## Design

### The package

`packages/vscode-review-companion/`: the manifest, the extension's source,
its unit tests, the in-editor test (a launcher run by Node and a suite the
editor runs), the README, a licence file and an ignore file for the `.vsix`
and `node_modules`. The root `.gitignore` already ignores `node_modules/`,
`dist/` and `build/`: no source may live in a directory with one of those
names.

Plain JavaScript in CommonJS, type-checked with `tsc --noEmit` and
`checkJs` against `@types/vscode`. No bundler and no emit: what is checked
is what ships.

The code that decides anything is kept free of the editor's API so the unit
tests can load it under plain Node:

- **runs**: FR-2, from a folder path to the list of workspace runs and the
  count passed over;
- **names and paths**: FR-3;
- **settings and requests**: FR-4, the URL rule, the two `GET`s with a
  timeout, and the mapping of an answer to `ok` or a reason of FR-11
  (including the feature check behind `run_not_served`);
- **changed files**: FR-18, from a record and a folder to the phases and
  what may be opened of each;
- **decision text and placeable commands**: FR-8 and FR-9, from a record to
  lines of text and to the list of offered command texts.

The part that touches the editor registers the six commands, shows picks
and messages, opens documents, owns the page tab, serves the FR-8 document
through a read-only content provider, and types into its own terminal in
the run's folder. Each command returns the FR-11 result.

Fixed internal values (the two ledger directory names, the name pattern,
the two request timeouts, the terminal's name, the reason words) are named
constants in one place. The two URL defaults are the manifest's.

### The page tab

One tab per run key, reused when the command is run again. Scripts are
allowed in the tab because the framed page needs them (proof run, 2); the
tab's own document contains no script, and its content security policy is
`default-src 'none'` plus a frame source of the Studio's origin and inline
style for the frame's size. The URL placed in the frame is built from the
validated setting and the validated key, nothing else.

### What the extension does not do

It does not parse `human_actions`, does not compute a state, does not watch
files, does not cache a record, does not start the API or the Studio, and
does not open a link outside the editor.

## The in-editor checks

The suite runs in the instance against a copy of the sample project and a
stand-in server it starts on a loopback port chosen at run time. The
stand-in answers `GET /api/runs/<key>/review` with the committed
`expected-review.json`, or a variant of it made in the suite, and
`GET /runs/<key>` with a small page whose script calls the stand-in back;
anything else gets 404. The suite points the two settings at it.

1. The extension is present and its six commands are registered.
2. Open Spec: the active editor is the sample's `spec.md`.
3. Open Review Page: a tab of the extension's type is open, and the
   stand-in saw the page request **and** the script's call.
4. Open Evidence File with `ledger--phase-3--test-2.log`: the active editor
   is that log in the workspace and its text has the failing test's line.
5. Show What the Run Waits For: the active document is the read-only one;
   it has the FR-12 line, `test_failure`, and both recorded action lines
   word for word.
6. Put a Run Command in the Terminal, with the sample's own record: the
   result is `nothing_to_place` (that record carries no command).
7. The same with a milestone variant carrying the resume command, while
   another terminal is active in a different folder, in a workspace whose
   `scripts/auto-build-loop.sh` is a stand-in that appends a line to a mark
   file: the command is placed, and after a wait the mark file does not
   exist. The terminal is the extension's own in the run's folder, and the
   other one received nothing. Then the suite itself sends the same text
   with a line end to a control terminal: the mark file appears with one
   line. The first half means nothing without the second.
8. A review-breaker variant: the three `/review-decide` texts are offered
   and one is placed.
9. A variant whose resume command carries `; touch x`: not offered.
10. The stand-in answering 404: `run_not_served`, and no new tab.
11. Open Changed File with a variant whose phases list files: one that is
    there is the active editor; a deleted one, one that is gone, one with
    `..`, a symlink leaving the workspace and a binary one each give their
    reason and open nothing; with the sample's own record, whose lists are
    `null`, the result is `no_changed_files` with the recorded reason.
12. The stand-in stopped: `api_unreachable` for the page, the evidence, the
    changed files, the document and the terminal commands; Open Spec still
    works.

The instance's terminal uses `/bin/sh` (set in the throwaway profile), so
the owner's shell start-up files are not read.

## Test strategy

- **Unit tests** (`npm test`; Node's test runner; temporary directories):
  - runs: both ledger directories; one, several and no runs; an unreadable
    state; a state missing either value; a `feature_id` or key that fails
    the name rule (`../x`, an absolute path, a leading dot, a space);
  - paths: a relative path with `..`; an absolute path; a symlink inside the
    workspace that points outside it; a path that is fine;
  - settings: the defaults pass; `https`, another host, a user name, a
    query, text that is not a URL are refused and named;
  - requests, against a server the test starts on a loopback port: 200 with
    the record; 404; another status; a body that is not JSON; a record
    naming another feature; no answer within the timeout; a page slower than
    the record's limit; a refused connection, at once; and that only `GET`
    was received;
  - decision text: the sample record's text line by line; a milestone
    variant (sign-off line and file, resume command); a review-breaker
    variant; a terminated variant; no decision; a missing field is left
    out;
  - placeable commands: the two shapes; a fourth choice word; a command
    other than `/review-decide`; a resume command for another feature; one
    with a `;`; one for a feature id starting with `-`; none;
  - evidence: entries that exist, entries the record marks absent, an entry
    whose file is gone, an entry whose path leaves the workspace;
  - changed files (FR-18): by phase; openable, deleted, gone and refused
    entries; a phase with no list and its reason; no list at all; the
    command itself against a stand-in for the editor's API;
  - the manifest: six commands, each with a "CCT Review:" title; two
    settings with machine scope and the documented defaults; no runtime
    dependency; no activation event; the FR-12 sentence in the description;
  - the package's file list from `vsce ls`: the manifest, the shipped
    source, the README, the licence, and no test file;
  - the source scan (FR-10) over the files of that list, which also allows
    only four named modules and no editor command, task, debug session or
    terminal program.
- **In-editor test** (`npm run test:editor`): the checks above, plus the
  launcher's own rules (FR-14.1 to .4), of which the no-editor case
  (SC-6) is a unit test that runs the launcher with `CCT_VSCODE_BIN` naming
  a path that does not exist.
- **By hand, once, in the build** (`tasks.md`): the launcher's live mode
  against the scratch stack below.

### The scratch stack for the live run

Never ports 8765 or 3000, never the owner's store, and every process ended
by the process id that started it.

1. Check `lsof -nP -tiTCP:8532 -sTCP:LISTEN` and `:3532` print nothing (two
   other free ports if they do).
2. API, from the worktree root, in the background, its pid kept:
   `CCT_SA_AUTO_BUILD_ROOT="$PWD/scripts/session_analytics/tests/fixtures/review_view/project/.cct" ./scripts/session-analytics serve --no-ui --api-port 8532 --ui-port 3532 --db "sqlite:///$(mktemp -d)/sample.db"`,
   its output kept in a file. (`--ui-port` is what lets the page on 3532
   read the API.)
3. Studio, in `studio/` after `npm ci`, in the background, its pid kept:
   `NEXT_PUBLIC_API_BASE=http://127.0.0.1:8532 NEXT_TELEMETRY_DISABLED=1 npx next dev -p 3532 -H 127.0.0.1`.
4. `CCT_VSCODE_REQUIRED=1 CCT_REVIEW_LIVE_API_URL=http://127.0.0.1:8532 CCT_REVIEW_LIVE_STUDIO_URL=http://127.0.0.1:3532 npm run test:editor`
   in the package directory.
5. In the API's output, count the lines for
   `GET /api/runs/41001-532000001/review`: the extension asks once per
   command that needs the record, three times in live mode (the page, the
   evidence file, the document), so every line beyond three is the page's
   own request, made from inside the editor tab. Record the count.
6. End the two pids; confirm `git status --short` shows nothing new.

## Phases

1. **US1** the package: source, unit tests, the in-editor test, the README.
   `test.command` builds, checks, tests, packages and runs it in the editor.
2. **US2** the workflow, the documents, the changelog, and the live run.

## Risks

- **A test window on the owner's screen.** Each gate run opens one for
  about 20 seconds; the driver runs the gate after each phase, after each
  fix session and at landing. Two phases keep that small. It cannot be
  hidden without driving the desktop.
- **Touching the owner's editor.** The proof run did, once
  (`~/.vscode/argv.json`). FR-14.2 is the answer, and the launcher fails
  when the file's digest changes.
- **A flaky in-editor test stopping the run.** The time limit is 120
  seconds against a usual 20; the waits inside the suite poll for a
  condition instead of sleeping a fixed time; there is no retry, so a flake
  shows as one.
- **Text in a terminal.** Only two exact shapes, built from validated
  parts; never a line end; checked in the editor with a control.
- **A hostile ledger or record.** FR-3 and FR-9, with unit tests for each.
- **The record's shape drifting from the extension.** The stand-in serves
  the same committed file the API test compares against, so a change to
  the record fails the API test first and this suite second.
- **The real page in the tab is not in the gate.** The gate uses a stand-in
  page; the real one is shown once, by hand, in the live run.
- **A workflow nobody ran.** The new workflow's steps are the same commands
  the gate runs; `scripts/validate-workflows.sh` parses it; its first real
  run is on the pull request.
- **CodeQL on new JavaScript.** The launcher starts a process from an
  environment variable's path. That is a test tool on the developer's own
  machine; if an alert is raised, it is answered there, not by removing the
  variable.
