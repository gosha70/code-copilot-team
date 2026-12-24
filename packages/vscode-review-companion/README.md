# CCT Review Companion (VS Code)

Shows what the auto-build driver recorded. It enforces nothing and decides
nothing: gates, caps and decisions are the driver's.

This is the second step of issue #532. From a project open in VS Code, it
opens the Harness Studio review page of that project's auto-build run in an
editor tab, opens the run's spec, its evidence files and the files it
changed as ordinary editor tabs, shows what the run waits for as read-only
text, and can type one of the existing CCT commands into a terminal for you
to run.

## What it is not

- **No decision path.** It has no approve, reject, retry, resume or verdict
  control. It never runs `/review-decide`, `--resume` or any script, and it
  never presses Enter in a terminal: a person does.
- **No writes, and no command run.** It writes no file (not the ledger, not
  the spec directory, not the store) and runs no command. (Opening its
  terminal starts your shell, as opening any terminal does.) A unit test
  reads every file the package ships and fails on a file write, a process
  start, an editor command or a request other than the two below.
- **No second derivation.** It reads the ledger's `state.json` only to find
  which run belongs to the workspace. Gates, findings, staleness, the
  evidence list and the decision come from the API's review record, which
  the Studio page shows. The extension computes no state of its own.
- **No change to enforcement.** It changes nothing about what any harness
  enforces. The advisory adapters stay advisory; installing this extension
  does not make them enforce anything.
- No tree view, status bar item, file watcher, background polling,
  clipboard use or external browser.

## Commands

| Command | What it does | Needs the API |
|---|---|---|
| CCT Review: Open Review Page | Asks the API for the run's review record, then the Studio for `/runs/<key>`, and when both answer opens an editor tab that holds that page in a frame. One tab per run, reused. | yes, and the Studio |
| CCT Review: Open Spec | Opens `specs/<feature-id>/spec.md` of the workspace for editing. A missing file is reported, not created. | no |
| CCT Review: Open Evidence File | Lists the record's evidence files that exist in the workspace, and the missing ones as missing, and opens the one you pick. Takes an evidence id as its argument, so a key binding can open one directly. | yes |
| CCT Review: Open Changed File | Lists the files each phase changed, by phase, from the record, and opens the one you pick as it is in the workspace now (not a diff). A deleted file, a file that is gone and a path leading outside the workspace are listed as such and not opened. A phase whose changed files the record does not know is listed with the recorded reason. Takes a path of the list as its argument. | yes |
| CCT Review: Show What the Run Waits For | Opens a read-only text document made from the record's decision: the kind, reason, detail, phase and time, each open escalation's recorded actions word for word, the `/review-decide` choices when the record carries them, the sign-off line and its file, and the resume command. It says when it was read and is not refreshed. For an archived run it says that the run is archived, and leaves out the choices, the sign-off line and the resume command: they act on the project's current run. | yes |
| CCT Review: Put a Run Command in the Terminal | Offers only `/review-decide approve`, `reject` or `retry` (from an escalation that carries them) and `scripts/auto-build-loop.sh <feature-id> --resume` (only when the record's resume command is exactly that text, for this run's feature; another form, such as one starting `./`, or a feature id starting with `-`, is not offered). The chosen text is typed into the extension's own terminal, named `CCT review` and opened in the run's workspace folder (created when there is none or it was closed, reused otherwise), never into a terminal of yours, **without a line end**. It is not run. Clear any text already on the line first: a command placed earlier and not run is still there, and the two run together. `/review-decide` is a Claude Code command, not a shell one: start Claude Code in that terminal first. For an archived run it offers nothing and says why: the commands act on the project's current run. | yes |

Runs are found in each workspace folder's `.cct/auto-build/` and
`.cct/auto-build-archive/`: a run is a directory whose `state.json` has a
`feature_id` and an `attempt_id` (the run key). With one run the commands
use it; with several you pick one. A name from a file is used only when it
is one plain path segment, and a file is opened only when its real path is
inside the workspace folder. A run under `.cct/auto-build-archive/` is an
archived one: its page, spec, evidence and changed files open as any run's
do, and no command is offered for it. The page marks it as archived in a
notice above its first section, and still lists the commands recorded for
it: they act on the project's current run.

## Settings

| Setting | Default | |
|---|---|---|
| `cctReview.apiUrl` | `http://127.0.0.1:8765` | the Session Analytics API |
| `cctReview.studioUrl` | `http://127.0.0.1:3000` | Harness Studio |

Both have machine scope, so a workspace's own settings file cannot set them.
A value is used only when it is an `http` URL whose host is `127.0.0.1` or
`localhost`, with no user name, password, query or fragment. The extension's
only requests are `GET {apiUrl}/api/runs/{key}/review` and
`GET {studioUrl}/runs/{key}`, with timeouts of 5 and 30 seconds: the Studio
compiles the page on its first request.

## When the review cannot be shown

Every command returns a result with `ok` and, when not ok, one reason, and
shows one message for it. The extension keeps no copy of a record between
commands: with the API down, Open Spec still works and the other five stop.

| Reason | When | The message says |
|---|---|---|
| `no_workspace` | no folder is open | open the project folder |
| `no_run` | no ledger with a readable run | where the extension looked |
| `cancelled` | you closed a pick | nothing |
| `invalid_setting` | a URL setting is not a loopback `http` URL | which setting and why |
| `api_unreachable` | the API did not answer in time | the URL tried, and to start `./scripts/session-analytics serve` in the CCT checkout |
| `run_not_served` | the API answered 404 for the key, or its record names another feature | that the API reads another ledger root, and to start it with `CCT_SA_AUTO_BUILD_ROOT` set to this workspace's `.cct` directory |
| `record_unreadable` | any other status, or a body that is not the record | the status |
| `studio_unreachable` | the page did not answer | the URL tried; after a timeout, also that the Studio may still be compiling the page and to try again |
| `file_missing` | the file to open is not there | its project-relative path, and that the run deleted it when the record says so |
| `file_not_text` | the editor cannot open the file as text (an image, say) | its project-relative path |
| `no_changed_files` | the record lists no changed file | that, with each phase's recorded reason when the list is not known |
| `path_refused` | a name or path was refused | that it was refused, not the refused text |
| `nothing_to_place` | the record carries no command to put in a terminal, the command asked for is not one it offers, or the run is archived | that the record carries no command, that the command asked for is not offered and how many are, or that the run is archived and the commands act on the project's current run |

## Build and install

From a CCT checkout, in `packages/vscode-review-companion/` (Node 22 or
later):

```bash
npm ci
npm run check          # type check of the JavaScript against the editor's API types
npm test               # unit tests, Node's own test runner, no editor
npm run package        # writes cct-review-companion.vsix (not committed)
npm run test:editor    # the in-editor test, below
code --install-extension cct-review-companion.vsix
```

The extension is not published to a marketplace; it is installed from a
checkout, as the Studio is run from one. Start the API and the Studio as
`docs/auto-build.md`, "The Review View", describes, then run the commands
from the command palette.

It was run on VS Code 1.151.1 on macOS only. The manifest's
`engines.vscode` is `^1.151.0` for that reason; no other editor and no other
VS Code version is claimed.

## The in-editor test

`npm run test:editor` runs the packaged extension inside a real VS Code and
prints one line per check and a summary line.

- **Which editor.** The executable named by `CCT_VSCODE_BIN` (the editor's
  main executable, `.../Contents/MacOS/Code`) when that is set, and then only
  it; otherwise `/Applications/Visual Studio Code.app/Contents/MacOS/Code`.
  With none found it prints
  `SKIPPED: in-editor test not run: no VS Code found` and exits 0; with
  `CCT_VSCODE_REQUIRED=1` that case fails with exit 1.
- **What it starts.** One separate VS Code instance, with its own throwaway
  profile, beside any VS Code you have open. A window appears for about 20
  seconds. The `.vsix` is installed into the throwaway extensions directory
  with the editor's own command-line tool (what `code --install-extension`
  runs), and the instance loads that installed copy. The workspace is a copy
  of the committed sample run (`scripts/session_analytics/tests/fixtures/review_view/project`),
  whose `scripts/auto-build-loop.sh` is replaced by a stand-in that only
  appends a line to a mark file. A stand-in server on a loopback port chosen
  at run time plays the API and the Studio. Terminals in the instance use
  `/bin/sh`, so your shell's start-up files are not read.
- **What it checks.** The six commands exist in the installed copy; the
  review page opens in a tab and its script ran; the spec and the failing
  test log of the sample run open as editor tabs; a changed file opens, and
  a deleted, missing, outside or binary one does not; the decision document
  has the recorded reason and actions and cannot be typed into; a placed command
  is in the extension's own terminal in the run's folder and was not run,
  while the same text sent with a line end to a second terminal was (the
  control), and a terminal that was active in another folder received
  nothing; the review-breaker texts are offered; a resume command carrying
  `; touch x` is not; and the `run_not_served` and `api_unreachable`
  results.
- **Isolation.** Everything the instance owns is in one fresh temporary
  directory: `VSCODE_PORTABLE` points inside it, and so do `--user-data-dir`
  and `--extensions-dir`, so its profile, its extensions and its `argv.json`
  are there. The directory names are kept short (the editor's socket path
  has a length limit). `HOME` is not changed.
- **What it checks outside.** It prints the digest of `~/.vscode/argv.json`
  and the number of entries of this extension in `~/.vscode/extensions`
  before and after, and fails when the digest changed or an entry appeared.
  It fails when a process of the instance is left after the run.
- **What it still touches outside.** Each instance's built-in agent host
  writes one small log file into `~/.copilot/logs/`. Nothing else was seen
  to change.
- **It always ends.** The launcher keeps the instance's process id, waits at
  most 120 seconds, then ends that process id and nothing else; a timeout
  is a failure. It removes the temporary directory unless
  `CCT_VSCODE_KEEP=1`.
- **No desktop driving.** No `osascript`, no clipboard, no external
  browser, no window found by name.

### Against a real API and Studio

With `CCT_REVIEW_LIVE_API_URL` and `CCT_REVIEW_LIVE_STUDIO_URL` both set to
loopback URLs, the instance uses them instead of the stand-in server and
runs only the checks that need no stand-in (the commands exist, the page
opens, the spec and the failing test log open, the decision document),
printing which checks it left out. The API must serve the sample run, that
is, run with `CCT_SA_AUTO_BUILD_ROOT` set to the sample project's `.cct`
directory. This mode is not part of the repository's gate.

### Where it was run

On macOS with VS Code 1.151.1, by the build of this package. A hosted CI
runner has no VS Code, so there the launcher prints the `SKIPPED:` line;
installing an editor and a display server on one was not tried.
