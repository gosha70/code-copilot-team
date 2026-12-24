---
feature_id: ide-review-view
spec_mode: full
risk_category: integration
justification: |
  A new API surface (two read routes, one of which returns file text from
  disk), a new Studio page, a read of git from the API, and a change to what
  an existing field says for a bypassed phase. More than two files, and a
  trust boundary (which files a request may read), so full mode.
status: approved
date: 2026-12-23
issue: https://github.com/gosha70/code-copilot-team/issues/532
origin:
  issue: gosha70/code-copilot-team#532
  urls:
    - https://github.com/gosha70/code-copilot-team/issues/532
  transcripts:
    - specs/ide-review-view/origin/2026-12-23-issue-532.md
    - specs/ide-review-view/origin/2026-12-23-batch-instruction.md
  origin_claim: |
    "The useful product enhancement is an in-editor review and steering
    surface for CCT cycles. An editor extension should make the existing
    evidence and human decision points easy to reach; it should not become a
    new agent runtime." It shows where we are, what changed since the last
    human checkpoint, and what needs a human decision. "Start with a focused
    local review view backed by CCT's existing run artifacts and APIs (reuse
    Harness Studio where it fits). Then add a thin VS Code companion
    extension". "Prefer the existing auto-build ledger and phase artifacts
    for live run status." "The UI must not silently turn a failed or
    incomplete check into approval." (issue #532)
---

# Plan: a review view for one auto-build run (#532, first step)

Approved under the owner's standing instruction of 2026-12-22 for this batch
(plan and implement without a human in the loop; the owner reviews the PR).

## Where this differs from the issue

| The issue says | This plan | Why |
|---|---|---|
| A local review view, then a VS Code extension | The view only | The extension cannot be run in an editor in this batch (spec, decision 1). The PR does not close #532; see `origin-divergence.md` |
| Open a run "from the editor" | Open `/runs/<key>` in a browser; every evidence file is named by its project-relative path | Same reason. The identifiers and the URL are what the extension will use |
| "passed, failed, parked, bypassed, or not yet evaluated" and "inconclusive, missing, stale" | Seven states; "not yet evaluated" is `missing` with the reason | One list, each state with a rule a test can check |
| Approving and retrying go through existing guarded commands | The page shows those commands as text and has no control | Nothing in the Studio can write a decision today, and this adds nothing that can |

## Design

The smallest thing that answers the three questions: one derived record, one
page that draws it, one route that returns a listed file's text.

1. **`scripts/session_analytics/api/run_review.py`** (new). Pure functions
   over a run the existing reader already found:
   - `review_record(db, cfg, key, *, now) -> Optional[dict]`: calls
     `auto_build._find_run`, then builds the record of the spec's Key
     Entities from `state.json`, `events.jsonl`, `escalations/*.json`,
     `phase-N/review/loop-summary.json`, the newest
     `phase-N/review/findings-round-N.json`, `verification-results.json`
     and git. It reuses the module's readers (`_read_json`, `_read_events`,
     `_int`, `_str`, `_phase_order`, `resolve_root`); those it needs lose
     their leading underscore only if the builder prefers importing public
     names, with no behaviour change.
   - `evidence_entries(project, ledger, spec_dir) -> list[dict]`: the closed
     list of FR-10 from the patterns in `config_data/run-evidence.json`
     (loaded with `config.load_map`, as `api/docs.py` loads
     `learn-sections.json`). An id is the area (`spec` or `ledger`) and the
     relative path with `/` written as `--`; a file whose name has a
     character outside `[A-Za-z0-9._-]` is not listed.
   - `evidence_text(db, cfg, key, evidence_id) -> Optional[dict]`: finds the
     id in that list, checks `os.path.realpath` of the file is inside the
     real ledger directory or the real spec directory, reads at most
     `cfg.auto_build.evidence_max_bytes` bytes, decodes UTF-8 with
     replacement, returns `{id, label, path, text, bytes, truncated}`.
   - Git: one helper that runs `git -C <project> <fixed arguments>` with
     `subprocess.run` (argument list, a timeout, `GIT_OPTIONAL_LOCKS=0`),
     used for `diff --name-status --no-renames <base> <head>` and
     `log --format=%H%x09%s <ref>..refs/heads/<branch>`. A ref is used only
     when it matches `^[0-9a-f]{7,40}$`; a branch name only as
     `refs/heads/<name>`, and only when `git check-ref-format
     refs/heads/<name>` accepts it. Any failure is a reason
     string in the record, never an exception out of the route.
   - `feature_id` is used as a path segment only when it matches the pattern
     `scripts/review-decide.sh` uses (`^[A-Za-z0-9][A-Za-z0-9._-]*$`).
2. **`api/auto_build.py`**: `_phases` reports `review_verdict` as the
   constant `bypassed` when the state has `bypass_approved` for the phase or
   the summary has `bypass: true` (FR-4). One place, so the Runs list, the
   CLI and the snapshot follow.
3. **`api/server.py`**: `GET /api/runs/{key}/review` and
   `GET /api/runs/{key}/evidence/{evidence_id}`, written like the two
   existing run routes (same connection handling, 404 with a detail string).
4. **Configuration**: `auto_build.evidence_max_bytes` in
   `config_data/defaults.json`, a field on `AutoBuildConfig`, its key in
   `constants.py`. The gate kinds, the seven state words, the stop reason of
   each gate, the `[auto-build]` subject tag and the git timeout are named
   constants in `constants.py` (fixed internal values).
5. **Studio**:
   - `studio/lib/api.ts`: the `RunReview` and `RunEvidence` types and
     `api.runReview(key)`, `api.runEvidence(key, id)`.
   - `studio/lib/reviewView.ts`: the page as data, pure, as `runsView.ts` is:
     the state's label and style, the header lines, the staleness lines, the
     decision panel's rows (the three `/review-decide` consequences are one
     constant here, with a comment naming
     `adapters/claude-code/.claude/commands/review-decide.md` as their
     source), the grouping of gates by phase, the split of changed files into
     spec files and the rest.
   - `studio/app/runs/[key]/page.tsx`: a client page like
     `app/sessions/[id]/page.tsx`, built from `Card`, `Loading`, `ErrorNote`
     and `useApi`, with the sections of FR-11. State is carried by a word and
     a colour together, never colour alone. Long paths and commit ids wrap
     (`break-all`) so the page does not scroll sideways.
   - `studio/app/runs/page.tsx`: a "Review →" link on each run card.
6. **Fixture**: `scripts/session_analytics/tests/fixtures/review_view/`:
   `project/.cct/auto-build/sample-greeting/` (the ledger),
   `project/specs/sample-greeting/` (spec, plan, tasks, summary, two review
   records) and `expected-review.json` (the record of that project with no
   git, at a fixed `now`). The run is parked, so nothing in the record
   depends on the clock.

Not built: a review-view snapshot, an extension, a diff viewer, a store
table, a CLI subcommand, a deep-link scheme beyond the URL and HTML ids.

## Test strategy

- `scripts/session_analytics/tests/test_run_review.py` (new, `unittest`):
  - the fixture's record equals `expected-review.json`, and holds the six
    states of SC-1;
  - each rule of the FR-3 table, FR-4 (both sources of a bypass,
    `owner_resolved`), FR-6 (start only; two resumes; a done phase with no
    finish) on small ledgers written into a temp root, as
    `test_auto_build_runs.py` does;
  - git in a temp repository made by the test: changed files of a phase with
    the spec files marked; FR-5 rule 2 with an untagged commit after the
    last review (stale, `recorded` kept, bypass still bypassed), with only
    `[auto-build]` commits after it (not stale), and with no repository
    (`checked: false` and a reason); a ref that is not hex is never passed
    to git;
  - evidence: a listed id returns its text; an unknown id, an id with `..`
    and a symlink that leaves the ledger return nothing (SC-4); a long file
    is cut at the configured size and marked; no payload contains the temp
    root's absolute path;
  - the routes through the API test client: 200, 404 for an unknown key, and
    405 for `POST`, `PUT` and `DELETE` on both (SC-5).
- `test_auto_build_runs.py`: a bypassed phase's `review_verdict` is
  `bypassed`, a reviewed one's is unchanged.
- `studio/scripts/states-check.mjs`, a "review view" block: the page's
  pieces rendered from `expected-review.json` (read from the fixture
  directory) show each state's word once per gate, the bypass decision text
  and never "PASS" on that gate, the decision panel with the recorded
  actions, the missing-file wording; variants of that payload show stale
  with its recorded word, the unchecked-branch reason, the not-found and
  nothing-to-decide states; the page source imports no mutating API call.
- Browser, by the builder in phase 2 (not in `test.command`): the scratch
  stack below, then `tests/release/ui_checks.sh`.

### The scratch stack for the browser check

`tests/test-release-readiness.sh` boots this stack, but it also runs
`pi-code` and `cct`, which this batch may not run. So the builder boots the
same stack by hand, on ports nobody documents, with a throwaway store, and
stops what it started:

1. `W=$(mktemp -d)`; check `lsof -nP -tiTCP:8532 -sTCP:LISTEN` and `:3532`
   print nothing (pick two other free ports if they do; never 8765 or 3000).
2. `python3 tests/release/synth_store.py "$W/transcripts" > "$W/shape.json"`,
   then `PYTHONPATH=scripts:packages/agentic-records:. python3.11 -m
   session_analytics ingest --db "sqlite:///$W/store.db" --copilot
   claude-code --root "$W/transcripts" --full`.
3. API: `CCT_SA_AUTO_BUILD_ROOT=<repo>/scripts/session_analytics/tests/fixtures/review_view/project/.cct`
   and `uvicorn.run(create_app("sqlite:///$W/store.db",
   kuzu_path="$W/graph", ui_port=3532), host="127.0.0.1", port=8532)` under
   `python3.11`, in the background, its pid kept.
4. Studio: copy `studio/` without `node_modules`, `.next` and
   `.states-tmp-*` to `$W/studio`, link `node_modules` there to the
   worktree's own `studio/node_modules`, build with
   `NEXT_PUBLIC_API_BASE=http://127.0.0.1:8532`, `npx next start -p 3532` in
   the background, its pid kept.
5. `bash tests/release/ui_checks.sh http://127.0.0.1:3532 <big-id> <total>
   --require-browser` with the two values the readiness script reads from
   `shape.json` and `/api/sessions`.
6. Kill the two pids it started, by pid, and remove `$W`.

`ui_checks.sh` gains, in its existing sections: `/runs` in the list of
routes whose tab is marked, a review page keeping Runs marked, `/runs` and
the first `a[href^="/runs/"]` of the Runs page in the contrast loop (a
missing link is a failure, as a missing Learn document is), and no sideways
scroll at 1440 on that review page. `test-release-readiness.sh` sets
`CCT_SA_AUTO_BUILD_ROOT` to the fixture for the API it boots, so the release
gate has a run to open and stops reading whatever ledgers the checkout has.

## Phases

1. **US1** the record, the evidence route, the bypass word, the fixture and
   its tests. The tree passes `test.command` with no Studio change.
2. **US2** the page, the link from the list, the states check, the browser
   checks.
3. **US3** the documents and the changelog.

## Risks

- **A path from a request reaching the file system.** Closed list, id
  lookup, real-path containment, tests for each (SC-4).
- **Git arguments from a ledger.** Hex check, `refs/heads/` prefix, argument
  list, tests.
- **A false "stale".** FR-5 rule 2 counts an owner's recovery commit that a
  recovery review covered. It is stated as a fact with the commits listed;
  decision 4 in the spec; follow-up 3 would remove it.
- **The expected file drifting.** It is compared whole in the API test and
  rendered in the states check, so a change to the record's shape fails both
  until the file is regenerated on purpose.
- **A wide page.** Paths and commit ids are long; the 1440 check is run on
  the fixture page.
- **`test-release-readiness.sh` is edited but cannot be run whole here.**
  The edit is one environment variable in the API it boots; the hand-booted
  stack uses the same variable. The owner should run the script once.
