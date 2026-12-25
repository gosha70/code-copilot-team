---
feature_id: vscode-review-companion
spec_mode: full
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
---

# Spec: the VS Code review companion (#532, second step)

Issue #532 orders its work in two steps: "Start with a focused local review
view ... Then add a thin VS Code companion extension that identifies the
workspace/feature and opens that view, the relevant source locations, and
existing CCT commands." The first step is merged (`specs/ide-review-view/`:
the page `/runs/<key>` in Harness Studio and its two read-only routes). This
spec is the second step: the extension. What each acceptance item of the
issue stands on after it, and what is weaker than it could be, is in "What
this delivers of #532".

## What exists already

- The review page `/runs/<key>` in the Studio and
  `GET /api/runs/{key}/review`, which returns the review record of one run:
  its gates, checkpoints, changes, the decision it waits for (`decision`),
  and its closed list of evidence files (`evidence`, each with a
  project-relative `path` and `exists`).
- The driver's ledger in the project, `.cct/auto-build/<feature-id>/` (and
  `.cct/auto-build-archive/<feature-id>/` for ledgers a person moved), whose
  `state.json` names the feature, the run (`attempt_id`), the status and the
  current phase.
- The guarded decision path: `/review-decide approve|reject|retry`, the
  milestone sign-off line in `automation-summary.md`, and
  `scripts/auto-build-loop.sh <feature-id> --resume`.
- A committed sample run, `sample-greeting`, under
  `scripts/session_analytics/tests/fixtures/review_view/`: a project with a
  ledger and a spec directory, and `expected-review.json`, the record the
  API gives for it (the API test compares the two).

What is missing is a way to reach these from the editor the project is open
in.

## Why the extension can be built now

The first step left the extension out because nothing could run it in an
editor. That is answered, not repeated: on 2026-12-24 the planner ran a
minimal extension and test inside VS Code 1.151.1 on this machine, in a
separate instance with its own throwaway data directory, and it exited by
itself (`plan.md`, "The proof run"). So FR-14 makes the in-editor test part
of the gate.

## User Scenarios

### US1: Open the review of this workspace's run from the editor (Priority: HIGH)

**Given** a project open in VS Code that has an auto-build ledger, with the
Session Analytics API and the Studio running
**When** I run "CCT Review: Open Review Page"
**Then** the review page of that run opens in an editor tab, and I can open
the run's spec, any of its evidence files and any file it changed as
ordinary editor tabs

### US2: Reach the existing decision commands, and nothing new (Priority: HIGH)

**Given** a run that stopped for a person
**When** I ask what it waits for
**Then** I get the recorded reason and actions as text, and I can have one
of the existing commands put in a terminal for me to run; the extension
itself runs nothing, writes nothing and decides nothing

### US3: Be told plainly when the review cannot be shown (Priority: HIGH)

**Given** the API is not running, or serves another project's ledgers
**When** I run a command that needs the review record
**Then** I am told which of the two it is and what to start; the spec still
opens, and nothing is shown from memory or guessed from the ledger

## Requirements

- **FR-1 A package of its own, with no runtime dependency.** The extension
  lives in `packages/vscode-review-companion/`, beside the repository's
  other separately shipped package. It is plain JavaScript the editor loads
  as it is, with `dependencies` absent or empty; everything it needs at run
  time is the editor's API and Node's standard library. It contributes
  exactly six commands (FR-5 to FR-9 and FR-18) and two settings (FR-4), and
  nothing else: no view, no status bar item, no activation at startup (the editor
  activates it when one of its commands is run). It declares nothing about
  untrusted workspaces, so the editor keeps it off in Restricted Mode.
- **FR-2 Runs are found in the open workspace's ledger, read-only.** For
  each workspace folder the extension reads `state.json` of every directory
  directly under `.cct/auto-build/` and `.cct/auto-build-archive/`. A run is
  the state's `feature_id` and `attempt_id` (the run key the API and the
  page use), shown with the ledger's own `status` word and the time of its
  last write. A directory with no readable state, or a state without both
  values, is not a run; when at least one was passed over, the run list says
  how many. With one run the commands use it; with several the person picks
  one; with none the command says no auto-build ledger was found in the
  workspace and does nothing. The extension never says a run is running,
  fresh or passed: those judgements are the page's.
- **FR-3 A name from a file is never trusted as a path.** A `feature_id` or
  run key is used only when it is one path segment of letters, digits, `.`,
  `_` and `-` that does not start with `.`. A file is opened only when its
  path, built from the workspace folder and a relative path with no `..`
  segment, has a real path inside that workspace folder's real path;
  otherwise it is refused and the person is told. This holds for the spec
  path and for every evidence or changed-file path taken from the record.
- **FR-4 Two settings, loopback only, `GET` only.** `cctReview.apiUrl`
  (default `http://127.0.0.1:8765`) and `cctReview.studioUrl` (default
  `http://127.0.0.1:3000`), both with machine scope so a workspace's own
  settings file cannot set them. The defaults are in the package manifest,
  not in code. A value is used only when it is an `http` URL whose host is
  `127.0.0.1` or `localhost`, with no user name, password, query or
  fragment; anything else is refused and named. The extension's only
  requests are `GET {apiUrl}/api/runs/{key}/review` and
  `GET {studioUrl}/runs/{key}`, each with a timeout; the page's is the
  longer one, because the Studio compiles the page on its first request. It
  sends no other method and contacts no other host.
- **FR-5 Open the review page in the editor.** "CCT Review: Open Review
  Page" asks the API for the run's record, then the Studio for the page, and
  when both answer opens an editor tab that shows `{studioUrl}/runs/{key}`
  in a frame. The tab's own content is the frame and nothing else; its
  content security policy allows that one origin as a frame source and
  nothing more. The page inside the frame runs as it does in a browser
  (scripts on), so it polls and opens evidence text as the Studio does.
- **FR-6 Open the spec.** "CCT Review: Open Spec" opens
  `specs/<feature-id>/spec.md` of the run's workspace folder in an ordinary
  editor tab, for editing. It needs no API. A missing file is reported, not
  created.
- **FR-7 Open an evidence file.** "CCT Review: Open Evidence File" lists
  the record's evidence entries whose file exists in the workspace (label
  and project-relative path) and opens the chosen one in an ordinary editor
  tab. An entry the record marks as absent, or whose file is not there, is
  listed as missing and cannot be opened. The command also accepts an
  evidence id as its argument, so a key binding can open one directly.
- **FR-8 Show what the run waits for, as text.** "CCT Review: Show What the
  Run Waits For" opens a read-only text document made from the record's
  `decision`, in this order: the first line of FR-12; feature, run and the
  time the record was read; the kind, reason, detail, phase and time; for
  each open escalation its id, its recorded `human_actions` word for word,
  whether the record says `--resume` can continue it, and, when the record
  carries them, the `/review-decide` choices; the sign-off line and the file
  it goes in; the resume command; and one line saying that what each choice
  does is on the review page, section "What needs a decision". A value the
  record does not carry is left out, never filled in. When the record has no
  decision the document says that the record names nothing that waits for a
  person, with the status word as recorded. The document cannot be edited
  or saved in place, and it is not refreshed: it says when it was read. For
  an archived run (its ledger is under `.cct/auto-build-archive/`) the
  document says that the run is archived and that `/review-decide`,
  `--resume` and a sign-off line act on the project's current run; it leaves
  out the choices, the sign-off, both `--resume` lines, the resume command
  and the line about the review page, and keeps the recorded
  `human_actions`.
- **FR-9 Put an existing command in a terminal, not run.** "CCT Review: Put
  a Run Command in the Terminal" offers only texts the record carries and
  that have one of two exact shapes: `/review-decide ` followed by
  `approve`, `reject` or `retry`, built from an escalation's
  `review_decide`; and `scripts/auto-build-loop.sh <feature-id> --resume`,
  equal to the record's `resume_command`, where `<feature-id>` passes FR-3,
  does not start with `-` (the script would read it as an option) and is the
  run's own. Any other text is not offered. The chosen text is
  typed into a terminal the extension owns, named `CCT review` and opened in
  the run's workspace folder (created when there is none or it was closed,
  reused otherwise), never into a terminal of the person's, **without a
  line end**, and a message names the terminal and says the text was not
  run. When the record offers none, the command says so. For an archived run it
  offers none, whatever the record carries, and says that the run is archived
  and that the commands act on the project's current run. The extension never
  presses Enter.
- **FR-10 No decision path, no write, no command run.** The extension's own
  source (everything the package ships) calls no function that writes,
  creates, renames or removes a file, runs no command, starts no process of
  its own (opening a terminal starts the person's shell, FR-9), and makes no
  request other than the two of FR-4. It does not run `review-decide`,
  `--resume` or any script. A test reads the shipped source and fails on any
  of these.
- **FR-11 When the review cannot be shown.** Every command returns a result
  the tests can read: `ok`, and when not ok one reason from a closed list,
  and shows the person one message for it.

  | Reason | When | The message says |
  |---|---|---|
  | `no_workspace` | no folder is open | open the project folder |
  | `no_run` | no ledger with a readable run (FR-2) | where the extension looked |
  | `cancelled` | the person closed a pick | nothing |
  | `invalid_setting` | a URL setting fails FR-4 | which setting and why |
  | `api_unreachable` | the API did not answer in time | the URL tried, and to start `./scripts/session-analytics serve` in the CCT checkout |
  | `run_not_served` | the API answered 404 for the key, or its record names another feature | that the API reads another ledger root, and to start it with `CCT_SA_AUTO_BUILD_ROOT` set to this workspace's `.cct` directory |
  | `record_unreadable` | any other status, or a body that is not the record | the status |
  | `studio_unreachable` | the page did not answer | the URL tried; after a timeout, also that the Studio may still be compiling the page and to try again |
  | `file_missing` | the file to open is not there | its project-relative path, and that the run deleted it when the record says so |
  | `file_not_text` | the editor cannot open the file as text | its project-relative path |
  | `no_changed_files` | the record lists no changed file (FR-18) | that, with each phase's recorded reason when the list is not known |
  | `path_refused` | FR-3 refused a name or path | that it was refused, not the hostile text |
  | `nothing_to_place` | FR-9 has no text to offer | that the record carries no command, or that the run is archived and the commands act on the project's current run |

  The extension keeps no copy of a record between commands. With the API
  down, FR-6 still works and FR-5, FR-7, FR-8, FR-9 and FR-18 stop with the
  reason; no panel, document or terminal text is produced from an earlier answer.
- **FR-12 Honest about enforcement.** The manifest's description, the
  package README and the first line of the FR-8 document say, in these
  words or closer: "Shows what the auto-build driver recorded. It enforces
  nothing and decides nothing: gates, caps and decisions are the driver's."
  No command title, message or document uses "approve", "pass" or "gate" as
  something the extension does. The README says the same of the advisory
  adapters: the extension changes nothing about what any harness enforces.
- **FR-13 Build, package, install.** In the package directory:
  `npm ci`; `npm run check` (the type check of the JavaScript against the
  editor's API types); `npm test` (the unit tests, FR-15); `npm run package`
  (one `.vsix` file, not committed, holding the manifest, the shipped
  source, the README and the licence, and no test file);
  `npm run test:editor` (FR-14). The README gives the install as these steps
  and `code --install-extension <the .vsix>`, says the extension is not
  published to a marketplace, that it was run on VS Code 1.151.1 on macOS
  only, and that the manifest's `engines.vscode` is `^1.151.0` for that
  reason.
- **FR-14 The in-editor test, and what it may touch.** `npm run test:editor`
  runs the packaged extension inside a real VS Code and prints one line per
  check and a summary line.
  1. *Which editor.* The executable named by `CCT_VSCODE_BIN` when that is
     set, and then only it; otherwise the standard macOS application path.
     With none found: the line
     `SKIPPED: in-editor test not run: no VS Code found` and exit 0; with
     `CCT_VSCODE_REQUIRED=1` the same case is a failure with exit 1.
  2. *Isolation.* One fresh temporary directory per run holds everything the
     instance owns. The instance is started with `VSCODE_PORTABLE` set to a
     directory inside it and with `--user-data-dir` and `--extensions-dir`
     pointing inside that, so its profile, its extensions and its
     `argv.json` are all there (the proof run found that without
     `VSCODE_PORTABLE` a test instance rewrites `~/.vscode/argv.json`, and
     that a long data path stops the instance: the directory names are kept
     short). `HOME` is not changed (a throwaway `HOME` made the instance
     slow and once hang). The launcher records a digest of
     `~/.vscode/argv.json` and the entries of `~/.vscode/extensions` that
     carry this extension's id before and after, and fails when the digest
     changed or such an entry appeared.
  3. *What runs.* The `.vsix` from `npm run package` is installed into the
     throwaway extensions directory with the editor's own command-line
     tool, and the instance loads that installed copy; so the README's
     install command is exercised on every run. The workspace is a copy of
     the sample project in the temporary directory.
  4. *It always ends.* The launcher keeps the instance's process id, waits
     at most 120 seconds, then ends that process id and nothing else; a
     timeout is a failure. It removes its temporary directory unless
     `CCT_VSCODE_KEEP=1`.
  5. *What is checked inside the editor* (`plan.md`, "The in-editor
     checks"): the six commands exist; the review page opens in a tab and
     its script ran; the spec and the failing test log of the sample run
     open as editor tabs; a changed file opens, and a deleted, missing,
     outside or binary one does not (FR-18); the FR-8 document has the
     recorded reason and actions; a placed command is in a terminal and was **not** run, shown
     by a control that is run; and the `api_unreachable` and
     `run_not_served` results.
  6. *No desktop driving.* No `osascript`, no clipboard, no opening of an
     external browser, no window found by name.
  7. *Against the real API and Studio, by hand.* With
     `CCT_REVIEW_LIVE_API_URL` and `CCT_REVIEW_LIVE_STUDIO_URL` both set to
     loopback URLs, the instance uses them in place of its stand-in server
     and runs only the checks that need no stand-in (the commands exist,
     the page opens, the spec and the failing test log open, the FR-8
     document), printing which checks it left out. This mode is not part of
     `test.command`; it is run once during the build against a scratch
     stack (`tasks.md`), and is how the owner can repeat that.
- **FR-15 Unit tests** (`npm test`, Node's own test runner, no editor): the
  rules of FR-2 to FR-4, FR-7 to FR-11 and FR-18 on small ledgers and records
  written to a temporary directory, the manifest's shape (FR-1), the
  package's file list (FR-13) and the source scan (FR-10). `plan.md`, "Test
  strategy", lists them.
- **FR-16 Continuous integration.** A workflow runs, on a change to the
  package, to the sample run's fixture or to itself: `npm ci`,
  `npm run check`, `npm test`, `npm run package`, and `npm run test:editor`
  without `CCT_VSCODE_REQUIRED`, in a step whose name says the in-editor
  test is not run there, and which fails unless the `SKIPPED:` line of
  FR-14 was printed. The hosted runner has no VS Code; installing one and a
  display server there could not be tried on this machine, so it is not
  claimed.
- **FR-17 Documents.** `docs/auto-build.md`, "The Review View": the
  sentence that the extension is not built is replaced by a short section on
  the extension (what it opens, where it reads from, that it enforces
  nothing, how to install it, where it was run); the identifier table's
  heading no longer says "later". The package README (FR-12, FR-13, the
  commands, the settings, the FR-11 table, what the in-editor test touches).
  `docs/repo-structure.md`: the package and the workflow. `CHANGELOG.md`
  `[Unreleased]`: a new entry for the extension, and in the review view's
  own entry the clause saying the extension is not part of it is corrected.
- **FR-18 Open a changed file.** "CCT Review: Open Changed File" lists the
  files each phase of the run changed, from the record's
  `phases[].changed_files` (project-relative path and git's status letter),
  grouped by phase, and opens the chosen one, as it is in the workspace now,
  in an ordinary editor tab. The path passes FR-3 first: one that leads
  outside the workspace folder (`..`, an absolute path, a symlink) is
  refused, and its text is not shown. A file the phase deleted and a file that is no
  longer there are listed as such and cannot be opened. A phase whose
  `changed_files` is `null` is listed as not known with the record's
  `changed_files_reason`; when no phase lists a file the command says so,
  with those reasons, and shows no list. The command also accepts a path of
  the list as its argument; when several phases list it, the last one's
  entry is used. The extension asks git nothing, writes nothing and shows no
  diff: the page has the commit ids.

## Constraints / What NOT to Build

- No approve, reject, retry, resume or verdict control, and nothing that
  writes the ledger, the spec directory, the store or any file.
- No reading of gates, findings or staleness from the ledger by the
  extension: one derivation exists, the API's record, and the page shows it.
- No tree view, status bar item, notification on ledger change, file
  watcher or background polling.
- No clipboard use and no external browser.
- No change to the API, the Studio, the driver or `review-decide.sh`, and no
  file under a `.claude/` directory.
- No marketplace publication, no committed `.vsix`, no release asset.
- No support claimed for another editor or another VS Code version than the
  one it was run on.
- No bundler, no TypeScript build step, no test framework dependency.

## Key Entities

- **Workspace run**: `folder`, `ledger` (project-relative), `feature_id`,
  `key`, `status` (the ledger's word), `updated`.
- **Command result**: `ok`, `reason` (FR-11), and what was opened or placed
  (a path, a URL or a text) for the tests.
- **Placeable command**: a text of one of the two shapes of FR-9.

## Success Criteria

- **SC-1** `npm run test:editor` with `CCT_VSCODE_REQUIRED=1` passes on this
  machine: the instance started, every check of FR-14.5 passed inside it,
  and it exited by itself inside the time limit.
- **SC-2** After that run `~/.vscode/argv.json` is unchanged,
  `~/.vscode/extensions` has gained no entry of this extension, and no
  process the launcher started is left.
- **SC-3** In the in-editor test the placed resume command did not run (the
  sample workspace's stand-in script left no mark) and the control did.
- **SC-4** The source scan finds no file write, no process start and no
  request but the two `GET`s in what the package ships.
- **SC-5** A ledger whose `feature_id` is `../x`, an evidence path with
  `..`, and a symlink leaving the workspace are each refused in the unit
  tests, and a record whose `resume_command` carries a `;` is not offered
  for the terminal.
- **SC-6** With no VS Code found and no `CCT_VSCODE_REQUIRED`, the launcher
  prints the `SKIPPED:` line and exits 0; with it, exits 1.
- **SC-7** The documents' gates pass (`test.command`).

## What this delivers of #532

| MVP acceptance item | Where it stands after this pull request |
|---|---|
| 1. Open a run from the editor and see phase, checkpoint, outcomes and links | The page (first step) opens in an editor tab (FR-5); spec and evidence open as editor tabs (FR-6, FR-7), and so do the files the run changed (FR-18), when the API can list them: the project is a git work tree that holds the phases' commits. The command opens a changed file as it is now, not its diff. The committed sample run records no list, so the tests use a record made in the test. Done |
| 2. Seven states distinguished; a bypass never a reviewer PASS | Done in the first step; the extension shows that page and derives no state of its own |
| 3. Changes since the previous human checkpoint, navigable; generated text labelled | Done in the first step |
| 4. Open the spec and reach the guarded review/continue workflow from the editor; no new approval path | FR-6, FR-8, FR-9, FR-10. Done |
| 5. A sample feature showing build, peer review, human inspection, decision, next cycle, with a visible failure | The committed sample run of the first step; the in-editor test opens its page, its spec, its decision text and its failing test log from the editor. It is a fixture the tests drive, not a live cycle |
| 6. Advisory adapters described honestly; the extension implies no enforcement | FR-12 |

So `pr.closes` is `[532]`. Two things in that table are judgements the
owner may not share, and either is a reason to edit the pull request so that
it leaves issue #532 open:

- item 5 stands on a fixture, as the first step said it would;
- the extension was run in one editor version on one operating system, and
  CI does not run it in an editor (FR-16).

**Follow-up work for the owner to file** (none is needed for the items
above): the in-editor test on a hosted runner; a `.vsix` as a release
asset; the two follow-ups the first step listed that are still open (the
review view in the HTML snapshot export; a recorded final head in the
ledger).

## Decisions taken without the owner

1. **The pull request closes #532**, for the reasons and with the two
   caveats above.
2. **The extension reads both the ledger and the API, each for one thing.**
   The ledger's `state.json` says which run belongs to this workspace (the
   issue prefers the ledger for live status, and it needs no server). The
   API's record supplies the evidence list and the decision, because that
   derivation exists once and the extension must not grow a second one.
3. **The page is shown in an editor tab the extension owns**, a frame
   around the Studio page, not through the editor's built-in browser
   command: that command exists in 1.151.1 but is not a documented API.
4. **Commands are both shown as text and placeable in a terminal.** The
   sign-off line is text only: it belongs in a file, and the extension
   writes no file.
5. **Only two command shapes are placeable.** The recorded `human_actions`
   are prose and are shown word for word, never parsed for a command.
6. **It lives in `packages/`, not `adapters/`.** Every directory under
   `adapters/` is read as a copilot adapter by the feature catalog, the
   README inserts and `cct doctor`.
7. **Installed from a checkout**, as the Studio is run from one.
8. **CI skips the in-editor test, visibly** (FR-16).
9. **`engines.vscode` is `^1.151.0`**: the only version it ran on.
10. **Dependencies, all development-only and pinned exactly**:
    `@vscode/vsce` 4.1.1 (MIT; builds the `.vsix`), `@types/vscode` 1.150.0
    (MIT; the editor API's types for the check), `typescript` 5.7.3
    (Apache-2.0; the check; the version the repository root already pins),
    `@types/node` 22.20.8 (MIT; Node's types for the check). No
    `@vscode/test-electron` and no test framework: the launcher starts the
    installed editor itself, which is what lets it own the process id, the
    time limit and the isolation rules.

## What a test instance still touches outside its directory

Found in the proof run and not avoidable without changing `HOME`: each
instance's built-in agent host writes one small log file into
`~/.copilot/logs/`. Nothing else was seen to change. The README says so.
