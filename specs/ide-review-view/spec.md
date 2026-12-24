---
feature_id: ide-review-view
spec_mode: full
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
---

# Spec: a review view for one auto-build run (#532, first step)

Issue #532 asks for a place to review and steer a CCT cycle, and orders the
work itself: "Start with a focused local review view backed by CCT's existing
run artifacts and APIs (reuse Harness Studio where it fits). Then add a thin
VS Code companion extension." This spec is the first step only: one page in
Harness Studio for one run, read from the run's ledger. The pull request does
not close #532 (see "What this delivers of #532").

## What exists already

- The driver's ledger, `.cct/auto-build/<feature-id>/`: `state.json`,
  `events.jsonl`, `escalations/esc-N.json`, `phase-N/` (test logs, the review
  loop's summary and findings), `verification-results.json`, `run-report.md`.
- `GET /api/runs` and `GET /api/runs/{key}` (`api/auto_build.py`), which read
  those ledgers on each request, and the Studio's Runs page, a list of runs.
- The guarded decision path: `/review-decide approve|reject|retry`
  (`scripts/review-decide.sh`), the milestone sign-off line in
  `automation-summary.md`, and `scripts/auto-build-loop.sh <id> --resume`.

What is missing is the page for one run: which gate stands on what evidence,
what happened since a person last looked, and what the run is waiting for.
Nothing new is stored and no decision path is added.

## User Scenarios

### US1: See where a run stands (Priority: HIGH)

**Given** a run that is parked, paused, terminated, landed or still going
**When** I open its review page from the Runs list
**Then** I see the feature, the run, the phase it is in, and for every gate
of every phase one of seven states, with the time it was recorded and a link
to the file that says so

### US2: See what changed since I last looked (Priority: HIGH)

**Given** a run I resumed or decided on earlier
**When** I open its review page
**Then** the phases that finished or stopped after my last checkpoint are
listed with their changed files, test result and reviewer findings, each
linked to its source

### US3: Know what the run is waiting for (Priority: HIGH)

**Given** a run that stopped for a person
**When** I open its review page
**Then** I see why it stopped, the actions the driver recorded for it, what
each does, and the files to read first; the page itself changes nothing

### US4: Not be told a bypass or old evidence is a pass (Priority: HIGH)

**Given** a phase accepted on a human bypass, or a branch that moved after
its last review
**When** I look at that gate
**Then** it reads "bypassed" with the decision that was recorded, or "stale"
with the commits that came after, and never "passed"

## Requirements

- **FR-1 One read-only record per run.** `GET /api/runs/{key}/review` returns
  the review record of the run whose attempt id is `{key}` (404 as
  `GET /api/runs/{key}` gives). It is derived on each request from the ledger
  directory, the feature's `specs/<feature-id>/` directory and git, and is
  stored nowhere. The project directory is the parent of the ledger root (the
  driver writes `<project>/.cct/auto-build/<feature-id>/`). The live status
  comes from the ledger only; the Session Analytics store adds nothing to
  this record.
- **FR-2 Stable identifiers.** A feature is its `feature_id`; a run is its
  attempt id, the `key` the Runs API already uses; a phase is its number. A
  gate is `phase-<n>/tests`, `phase-<n>/tasks`, `phase-<n>/review`,
  `run/verifier/<FR>` or `run/landing-tests`. A checkpoint is `start` or
  `resume-<k>` (the k-th `resumed` event of the ledger). An evidence file has
  an id that is one URL segment (FR-10). The page is `/runs/<key>`, with an
  HTML id on every phase, gate and the decision panel, so a link can point at
  one of them. These are documented as the contract for a later editor
  extension.
- **FR-3 Seven states, one per gate.** Each gate carries `state`, the
  ledger's own word in `recorded`, the time it was recorded when the ledger
  has one, and the ids of its evidence files.

  | Gate | passed | failed | inconclusive | missing |
  |---|---|---|---|---|
  | tests | `test_rc` is 0 | `test_rc` is not 0 | — | no `test_rc` |
  | tasks | `task_check` is `passed` | `noted` | `skipped` | no `task_check` |
  | review | summary verdict is `PASS` | any other verdict | the summary is unreadable or has no verdict | no summary |
  | verifier (per FR) | `green` is true | `green` is false | — | mapped at admission, no result |
  | landing tests | the newest `landing_tests` event has `rc=0` | another rc | the event has no readable rc | no such event |

  - **parked**: an unresolved escalation of the same phase whose reason is the
    gate's own stop reason (`test_failure` for tests, `incomplete_phase` for
    tasks, `review_breaker` for review; a `test_failure` whose history has
    `landing_rc` belongs to landing tests). Any other open escalation is the
    run's stop and is shown in the decision panel (FR-9), not on a gate.
  - **bypassed**: FR-4.
  - **stale**: FR-5.
  - A state the ledger does not support is never guessed: a gate with no
    record is `missing` and says what is absent.
- **FR-4 A bypass is a human decision and reads as one.** The review gate of
  a phase is `bypassed` when the state has `bypass_approved` for it or its
  review summary has `bypass: true`. The gate names the escalation, who
  resolved it, when, and the recorded resolution text, and links the
  escalation and the kept decision file. A tasks gate whose `task_check` is
  `owner_resolved` is `bypassed` the same way (the owner resumed after
  `incomplete_phase`). A bypassed gate is never shown as passed, in any
  state, including stale. The existing run record's `review_verdict` for such
  a phase becomes the word `bypassed` in place of the summary's verdict, so
  the Runs list, `session-analytics runs show` and the HTML snapshot cannot
  print a reviewer verdict for it either.
- **FR-5 Staleness, two rules, both from recorded facts.**
  1. *Status.* A run that has not concluded and whose last state write is
     older than `auto_build.active_window_seconds` has a stale status: the
     page says how long ago the driver last wrote and does not call it
     running. (This is the existing `concluded`/`live` pair.)
  2. *Evidence against the branch.* For a run that has concluded or is
     paused at a milestone, the reference commit is the newest
     `last_reviewed_ref` of a done phase. Commits on the run's branch after
     it whose subject does not carry `[auto-build]` (the tag of every driver
     commit) were made after the last recorded review. When there is at
     least one, every gate that was passed, failed, bypassed or inconclusive
     is `stale`, keeps its `recorded` word, and the page lists those commits.
     When the check cannot be made (no git work tree, no done phase, the
     branch or the commit is not in this checkout) the record says
     `checked: false` with the reason, and the page shows that reason; an
     unchecked run is not described as fresh.
- **FR-6 Human checkpoints.** The checkpoints of a run are its start (the
  run was started under an approved plan) and every `resumed` event in
  `events.jsonl` (a person ran `--resume`, after a decision, a sign-off or a
  fix), each with its time and the event's text. The last one is "the last
  human checkpoint". A phase is "since the checkpoint" when it is not done,
  or its recorded finish is later than the checkpoint; a done phase with no
  recorded finish (an older ledger) says "not recorded" and is listed.
- **FR-7 Changed files come from git, named, not summarised.** For each
  phase with a `phase_base_ref` and a later recorded commit, the record lists
  `git diff --name-status` between them: status letter and path, with the
  files under `specs/<feature-id>/` marked so spec, plan and task edits stand
  out. Each phase also gives its two commit ids. When git cannot answer, the
  record says why and the page shows the two commit ids alone. Refs from the
  ledger are passed to git only after they match a hex commit id; the branch
  name only as `refs/heads/<name>`; never through a shell.
- **FR-8 Reviewer findings, labelled as the reviewer's.** Per phase, from the
  newest `findings-round-N.json`: each finding's id, severity, file, line
  hint, description and disposition as recorded, the count per disposition,
  and the reviewer provider. The page labels this text as written by the
  reviewer model and links the findings file; a finding with no disposition
  is shown as open.
- **FR-9 What needs a decision, and no new way to make one.** The decision
  panel is present when the run is parked, paused at a milestone, or
  terminated. It gives the reason, detail, phase and time; for each open
  escalation its recorded `human_actions` word for word and whether
  `--resume` can continue it (`resumable`); for an open `review_breaker` the
  three `/review-decide` choices and what each does (approve: the phase is
  accepted on a bypass that every report names; reject: the run is aborted,
  branch and ledger kept; retry: the review loop runs again); for a milestone
  pause the sign-off line and the file it goes in; for a termination the
  reason and a link to the run report, which says whether it can be resumed.
  Commands are shown as text to copy. The review page sends no request other
  than `GET`: it has no approve, retry, resume or verdict control, and the
  two new routes accept `GET` only.
- **FR-10 Every item links to its file, from a closed list.** The record
  lists the run's evidence files: from the spec directory `spec.md`,
  `plan.md`, `tasks.md`, `automation.json`, `automation-summary.md` and
  `collaboration/*.md`; from the ledger `state.json`, `events.jsonl`,
  `run-report.md`, `triage-report.md`, `termination*.json`,
  `verification-results.json`, `landing-test.log`, `reviewer-probe.json`,
  `escalations/*.json`, `conformance/*.log`, and per phase `test*.log`,
  `review-context.md`, `advisory-findings-*.json`,
  `review/loop-summary.json` and `review/findings-round-*.json`. The
  patterns are data (`config_data/run-evidence.json`), not code. Build and
  fix session results, prompts and the config snapshot are not listed. Each
  entry has an id, a label, its path relative to the project, and whether
  the file exists. `GET /api/runs/{key}/evidence/{evidence_id}` returns the
  text of one entry, found by id in that list and never by a path from the
  request; a file whose real path is outside the ledger and the spec
  directory is refused; text longer than `auto_build.evidence_max_bytes` is
  cut and marked. No payload carries an absolute path. A gate, finding,
  checkpoint or decision whose file is absent links nothing and says the
  file is missing.
- **FR-11 The page.** `/runs/<key>` in the Studio, under the Runs tab, with
  these sections in order: where the run is (feature, run, branch, status,
  current phase, last state write, both staleness rules); what needs a
  decision (FR-9), or one line saying nothing does; since the last human
  checkpoint (FR-6 to FR-8); gates by phase and for the run (FR-3); evidence
  (FR-10), where a click shows a file's text and its path. It has the
  existing loading and error states and a not-found state for an unknown
  key; it polls while the run has not concluded, as the Runs list does. Each
  card of the Runs list links to it.
- **FR-12 Honest about enforcement.** The page says once that it shows what
  the driver recorded and enforces nothing: gates, caps and decisions are
  the driver's. A run under the `advisory` profile says that a task gap or a
  review finding was noted and did not stop the run. `docs/auto-build.md`
  says the same of the view.
- **FR-13 A sample run the tests render.** A committed fixture, a small
  project with a ledger and a spec directory for a feature `sample-greeting`,
  tells one story: phase 1 built and passed its review; phase 2 tripped the
  review breaker, a person approved a bypass and resumed; phase 3 failed its
  tests and the run is parked. The API test compares the record of that
  fixture with a committed expected file, and the Studio's states check
  renders the page from that same file.

## Constraints / What NOT to Build

- No VS Code extension in this pull request (see below), and nothing for
  another editor.
- No new approval, bypass, retry or resume path; no write to the ledger,
  the spec directory or the store from the two new routes.
- No new stored state: no table, no cache file, no schema change.
- No change to the driver, `review-decide.sh`, the run report or any gate.
- No LLM call and no generated summary. The only model-written text on the
  page is the reviewer's findings, shown as recorded and labelled.
- No diff rendering: changed files are named, and the diff stays in git.
- Evidence text is shown as it is on disk, to the person whose machine holds
  it, over the loopback API. It is not redacted (the `code` mode would strip
  the fenced blocks a review record consists of), and it is never part of
  the HTML snapshot export.
- The review view is not added to `session-analytics export --format html`.

## Key Entities

- **Review record**: `run` (the existing run record), `staleness`
  (`status`, `branch`), `checkpoints`, `last_checkpoint`, `phases` (each
  with `since_checkpoint`, commit range, `changed_files`, `findings`),
  `gates`, `decision`, `evidence`.
- **Gate**: `id`, `phase`, `kind`, `state`, `recorded`, `at`, `detail`,
  `evidence` (ids), `decision` (for a bypass).
- **Evidence entry**: `id`, `label`, `path` (project-relative), `exists`.

## Success Criteria

- **SC-1** The fixture's record shows passed, failed, parked, bypassed,
  inconclusive and missing gates; a test with a git repository shows stale.
- **SC-2** In no test does a gate with a recorded bypass have the state
  `passed`, and the rendered page never puts "PASS" on it; the Runs list
  shows `bypassed` for that phase.
- **SC-3** Every gate, finding, checkpoint and decision of the fixture names
  an evidence id that is in the record's list, or says its file is missing.
- **SC-4** An evidence request for an id not in the list, for a path with
  `..`, and for a symlink leaving the ledger each return 404 and no text.
- **SC-5** The two new routes refuse every method but `GET`, and the review
  page's source calls no mutating API function.
- **SC-6** `npm run build` and `npm run states-check` pass; in a browser the
  review page of the fixture run clears the contrast check and has no
  sideways scroll at 1440.
- **SC-7** The Session Analytics suite passes.

## What this delivers of #532

| MVP acceptance item | After this pull request |
|---|---|
| 1. Open a run from the editor and see phase, checkpoint, outcomes and links | The view and its links: done. "From the editor": not done; the page is opened in a browser |
| 2. Seven states distinguished; a bypass never a reviewer PASS | Done |
| 3. Changes since the previous human checkpoint, navigable; generated text labelled | Done |
| 4. Open the spec and reach the guarded review/continue workflow from the editor; no new approval path | The page names the spec file and the existing commands and adds no path. "From the editor": not done |
| 5. A sample feature showing build, peer review, human inspection, decision, next cycle, with a visible failure | Done as a committed fixture the tests render, not a live run |
| 6. Advisory adapters described honestly; the extension implies no enforcement | Done for the view; the extension's own wording waits for the extension |

So `pr.closes` is `"none"` and #532 stays open.

**Follow-up work for the owner to file:**

1. The VS Code companion extension: find the feature of the workspace, open
   `/runs/<key>` and the evidence paths in the editor, show the existing CCT
   commands. It needs a run in a real editor to be verified, which this
   batch may not do.
2. The review view in the HTML snapshot export, with the outbound rules that
   export has.
3. A recorded final head in the ledger, so the staleness rule can name the
   exact commit a landed run ended on.

## Decisions taken without the owner

1. **The extension is left out.** It could be written here, but only its
   pure functions could be tested: the rule for this batch forbids starting
   the owner's editor, and "build it, run it" forbids shipping an extension
   that never ran in one.
2. **The page is a new route under Runs**, `/runs/<key>`, not a new tab: it
   is one run of that list.
3. **Changed files are read with git** by the API, since the ledger records
   commit ids and not file names. Read-only commands, fixed arguments.
4. **Stale means one of two recorded facts** (FR-5). A recovery commit the
   owner made during a park is listed as after the last review even when a
   recovery review covered it, because the ledger does not tie that review
   to a commit; the page states the fact (the commits) and not a judgement.
5. **Every `resumed` event is a human checkpoint.** The ledger has no other
   record of a person looking.
6. **Evidence text is not redacted** and is served only by id from a closed
   list (see Constraints).
7. **A `noted` task check reads as failed**, and `skipped` as inconclusive:
   the first found gaps, the second checked nothing.
8. **One new configuration key**, `auto_build.evidence_max_bytes`, in
   `defaults.json`.
