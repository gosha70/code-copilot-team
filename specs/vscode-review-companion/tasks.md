# Tasks: the VS Code review companion (#532, second step)

**A build or fix session must not edit `spec.md` or `plan.md`.** An edit to
either stops the run at the origin gate. If something in them looks wrong,
build what they say, and say what looked wrong in the session's final
message. Ticking boxes and adding result lines in this file is fine.

Every phase builds its whole group and leaves `test.command` passing. The
spec's FR and SC numbers say what each row must satisfy; `plan.md` has the
design, the in-editor checks and the test list.

Rules for every session of this feature:

- Never run a harness launcher (`claude-code`, `codex-code`, `pi-code`,
  `kiro-code`, `cct start`), `cmux`, `osascript`, `tests/test-hooks.sh` or
  the `ollama` CLI. Never edit a file under a `.claude/` directory.
- VS Code is started only by the package's own launcher
  (`npm run test:editor`), never by hand with other options, and never with
  the owner's profile. Read `plan.md`, "The proof run", items 5 to 7, before
  writing the launcher: each is a way the planner's first attempts went
  wrong.
- Node: put `/Users/gosha/.nvm/versions/node/v24.11.1/bin` first on `PATH`
  and `export LC_ALL=en_US.UTF-8`.
- No source file in a directory named `build` or `dist` (ignored at the
  root). Fixtures the tests write, and anything hostile, stay in a temporary
  directory; no fixture raises a real crash signal.

## US1: The extension, its tests and the in-editor run

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 1 | | The manifest (five commands, two settings with machine scope and their defaults, `engines.vscode` `^1.151.0`, no runtime dependency, no activation event, the FR-12 description, the five scripts of FR-13) with the four development dependencies of spec decision 10 pinned exactly, the lock file from `npm install`, the type-check configuration, the ignore files for git and for the `.vsix`, the licence file | `packages/vscode-review-companion/package.json`, `packages/vscode-review-companion/package-lock.json`, `packages/vscode-review-companion/` | build | [x] |
| 2 | | The editor-free code: runs (FR-2), names and paths (FR-3), settings and the two requests (FR-4, FR-11), decision text and placeable commands (FR-8, FR-9), evidence entries (FR-7) | `packages/vscode-review-companion/` | build | [x] |
| 3 | | The editor part: the five commands with their picks, messages and results, the page tab (plan.md, "The page tab"), the read-only document, the terminal placement without a line end | `packages/vscode-review-companion/` | build | [x] |
| 4 | | The unit tests of plan.md, "Test strategy", every bullet, including the manifest, the `vsce ls` file list and the source scan | `packages/vscode-review-companion/` | build | [x] |
| 5 | | The in-editor test: the launcher (FR-14.1 to .4, .6 and .7) and the suite with the eleven checks of plan.md, "The in-editor checks" | `packages/vscode-review-companion/` | build | [x] |
| 6 | | The README: what the extension is and is not (FR-12), the commands, the settings, the FR-11 table, build and install (FR-13), what the in-editor test starts and touches (FR-14, and the log file in `~/.copilot/logs/`), where it was run | `packages/vscode-review-companion/README.md` | build | [x] |

**Checkpoint US1**
- [x] `npm ci`, `npm run check`, `npm test`, `npm run package` and `CCT_VSCODE_REQUIRED=1 npm run test:editor` pass in the package directory; the summary line of the in-editor run is copied here
  - `in-editor: 11 passed, 0 failed, 0 left out; exit 0; 29.5 s; VS Code 1.151.1` (and `npm test`: 50 passed, 0 failed)
- [x] SC-1 to SC-6 hold
- [x] The digest of `~/.vscode/argv.json` is the same before and after a run (the launcher prints both)
  - before and after: `42efcf2d6977790ab572d5c0a209b9c4faaa5522ec046c58c4f15ea3d06b04ef`; entries of `code-copilot-team.cct-review-companion` in `~/.vscode/extensions`: 0 before, 0 after
- [x] `git status --short` shows no `.vsix`, no `node_modules` and nothing outside the package directory

---

## US2: The workflow, the documents and the live run

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 7 | | The workflow of FR-16, modelled on `.github/workflows/site-build.yml` (same action versions, `permissions: contents: read`, `persist-credentials: false`, Node 22, the npm cache keyed on the package's lock file); `bash scripts/validate-workflows.sh` passes | `.github/workflows/vscode-companion.yml` | build | [x] |
| 8 | | "The Review View" (FR-17): replace the sentence saying the extension is not built with a short section on it; the identifier table's heading no longer says "later". Name the package README by its path in backticks, not as a link, and describe any Markdown link in words: the site's content step reads link syntax even inside code spans | `docs/auto-build.md` | build | [x] |
| 9 | [P] | The package under `packages/` and the workflow in the workflow list | `docs/repo-structure.md` | build | [x] |
| 10 | [P] | `[Unreleased]`: a new entry for the extension (what it opens, that it writes and decides nothing, loopback only, how it is tested, that CI does not run it in an editor); in the review view's own entry, correct the clause saying the companion extension is not part of it. No closing verb before an issue number: write "issue #532" | `CHANGELOG.md` | build | [x] |
| 11 | | The live run of plan.md, "The scratch stack for the live run", once; the launcher's summary line and the request count go under the checkpoint below | — | build | [x] |

**Checkpoint US2**
- [x] Every command the README and `docs/auto-build.md` show was run once (the install line is run by the in-editor test; say so)
  - `npm ci`, `npm run check`, `npm test`, `npm run package` and `CCT_VSCODE_REQUIRED=1 npm run test:editor` in the package directory, through `test.command` (`in-editor: 11 passed, 0 failed, 0 left out; exit 0; 29.5 s; VS Code 1.151.1`; unit tests 55 passed, 0 failed); `code --install-extension cct-review-companion.vsix` is what the in-editor test runs on every run (the editor's own command-line tool installs the `.vsix` into the throwaway extensions directory), and was not run against the owner's profile; `./scripts/session-analytics serve` was run in the live run, with the scratch stack's options; the workflow's skip step was run locally with `CCT_VSCODE_BIN` naming a missing path: the `SKIPPED:` line, exit 0, and its `grep` matched
- [x] The live run's result: summary line, and the number of review requests the API logged
  - `in-editor: 5 passed, 0 failed, 6 left out (live mode); exit 0; 15.9 s; VS Code 1.151.1`; `argv.json` digest unchanged (`42efcf2d…b04ef`), 0 entries of the extension before and after
  - review requests the API logged during the run: **3** (4 in all; 1 was a `curl` probe made before the run). Three is the extension's own requests (the page, the evidence file, the document), so the real Studio page inside the editor tab made **no** request for the record before the instance exited: the Studio served `/runs/41001-532000001` twice during the run (the extension's check of the page and the frame), but this run does not show the real page's script running in the tab. The gate's check 3 shows a script running in the frame against the stand-in page; live mode's check 3 only checks that the tab opened
  - the API ran with `python3` resolved to python3.11 through a `PATH` entry in the session scratchpad (the system `python3` has no `fastapi`), and with `--graph-path` in the scratchpad as well as `--db`, so no store of the owner's was opened
- [x] The processes the live run started were ended by their own process ids, and ports 8765 and 3000 were never used
  - API pid 27960; Studio `npm exec` pid 28954, its `next dev` pid 29212 and `next-server` pid 29491: each sent TERM by its own pid, none left, nothing listening on 8532 or 3532 afterwards. Port 3000 was in use by another process (pid 94854) throughout and was not touched; 8765 had no listener and was not used
- [x] No close keyword stands before an issue number in any changed document
