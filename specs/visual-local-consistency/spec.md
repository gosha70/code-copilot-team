---
spec_mode: lightweight
feature_id: visual-local-consistency
risk_category: integration
status: approved
date: 2026-12-22
issue: https://github.com/gosha70/code-copilot-team/issues/573
origin:
  issue: https://github.com/gosha70/code-copilot-team/issues/573
  user_messages:
    - "2026-12-22: plan and implement every open, unassigned issue without a human in the loop; agents may commit and push, never merge"
  origin_claim: |
    Add a rubric item, Local consistency, applied when a phase modifies an
    existing screen. The harness records which routes changed in this phase
    (from the diff, or the phase's declared scope) and captures a before
    screenshot from the phase base alongside the after. The critic compares
    new and changed regions against neighbouring existing components on the
    same screen: surface treatment, type roles, spacing rhythm, iconography,
    chart palette. Findings triage like the others
    (Blocker/High/Medium/Nitpick). An inconsistency with a deliberate
    DESIGN.md change is reported, not failed. Use the before render only on
    routes the phase changed. Skip the item when the phase declares a
    redesign scope. Additive rubric item. `spec_mode: lightweight`.
---

# Spec: visual-review rubric item "Local consistency" (#573)

The visual-review rubric scores a screen against `DESIGN.md`. It does not
check whether a component added to an existing screen matches the components
already there. This adds one rubric item for that, and the before/after
capture it needs.

Terms used below:

- **phase base**: the commit the phase started from.
- **changed route**: a route in `ROUTES` whose screen existed at the phase
  base and was modified by the phase.
- **standalone run**: a harness run with no `CCT_VISUAL_REQUEST` (a developer
  or an agent runs `npm run copilot:review`).
- **driver run**: a harness run the auto-build driver started, with
  `CCT_VISUAL_REQUEST` set.

## Requirements

### Declaring what the phase changed

- **FR-1**: The harness MUST read three more environment variables, beside
  `DEV_URL`, `ROUTES` and the rest:
  - `CHANGED_ROUTES`: comma-separated routes the phase changed;
  - `BASE_URL`: the address of a running instance of the app at the phase
    base;
  - `PHASE_SCOPE`: `redesign` when the phase declares a redesign scope.
- **FR-2**: With `CHANGED_ROUTES` unset or empty, the harness MUST behave as
  it does today: no before render, no file removed from `<OUT_DIR>/before/`,
  no extra image sent to a critic, and no new field in
  `critique-feedback.json` or `critique-request.json`.
- **FR-3**: A standalone run MUST stop with a failing artifact that names the
  variable and the remedy, before a browser is launched, when
  `CHANGED_ROUTES` names a route that is not in `ROUTES`; when
  `CHANGED_ROUTES` is set, `PHASE_SCOPE` is not `redesign` and `BASE_URL` is
  empty; or when `PHASE_SCOPE` has a value other than `redesign`.
- **FR-4**: A driver run MUST ignore all three variables, say so in one
  warning line, and write the artifact it writes today, with no new field.

### The before capture

- **FR-5**: After every route has passed the a11y and anti-slop gates and
  its after screenshots are taken, the harness MUST render each changed
  route from `BASE_URL` at the widest configured breakpoint and save it as
  `<OUT_DIR>/before/<label>.png`, where `<label>` is the label of the after
  screenshot of the same route and breakpoint. A run that fails a gate
  renders nothing from the base.
- **FR-6**: A changed route the base answers with HTTP status 404 or 410
  did not exist at the phase base: the harness MUST mark it `new` and take
  no before image for it. A base that did not answer for the route MUST fail
  the run with an artifact that names `BASE_URL`: one that cannot be reached
  at all, one that answers with any other status of 400 or above (the
  artifact names the status), and one that lands on another address, by
  origin or path, ignoring a trailing slash and the query (the artifact
  names the address).
- **FR-7**: A run with `CHANGED_ROUTES` in effect MUST remove the before
  images an earlier run left in `<OUT_DIR>/before/` when it starts, so none
  is ever paired with this run's after. It removes only files under the names
  the harness gives (`<label>.png`). A run without the item (`CHANGED_ROUTES`
  unset, or a driver run) MUST leave the directory as it found it.
- **FR-8**: With `PHASE_SCOPE=redesign` the harness MUST NOT render anything
  from the base and MUST record the item as skipped with the reason.

### The critic

- **FR-9**: Agent critic: `critique-request.json` MUST carry
  `localConsistency` with a status (`pending`, `skipped` or
  `not-applicable`), the reason for the last two, and one entry per changed
  route: the route, `compared` or `new`, and for a compared route the paths
  of its before and after images.
- **FR-10**: Vision critic: for each compared route the request MUST carry
  the before image and its after image at the same breakpoint, each
  preceded by a text label that names the route, the breakpoint and whether
  it is before or after. The before images are the only images added: one
  per compared route. The paired after images are always sent; the other
  after images fill what is left of today's six-image limit. With no
  compared route the request is the one sent today.
- **FR-11**: The vision critic MUST be asked to compare the new and changed
  regions of each pair with the neighbouring components that were already
  on the screen (surface treatment, type roles, spacing rhythm, iconography,
  chart palette) and to answer with a list of findings, each a route, a
  severity (`Blocker`, `High`, `Medium` or `Nitpick`), the finding, and
  `designChange`: true when the difference follows a change recorded in
  `DESIGN.md`.
- **FR-12**: The harness MUST accept the critic's findings only when the
  answer is a list whose every entry names a compared route, one of the four
  severities, a non-empty finding and a boolean `designChange`. Any other
  answer fails the run and the item is recorded `unjudged`.

### The artifact and the verdict

- **FR-13**: When `CHANGED_ROUTES` is set, every `critique-feedback.json` a
  standalone run writes after the capture step MUST carry `localConsistency`:
  `status` (`checked`, `unjudged`, `skipped` or `not-applicable`), `reason`,
  `routes` (as in FR-9) and `findings` (as in FR-11). `not-applicable` means
  every changed route was new at the base. `unjudged` means pairs were
  captured and no critic judged them (no API key, a failed call, an answer
  refused under FR-12).
- **FR-14**: `passed` MUST be false when a finding is `Blocker` or `High`
  and not a `designChange`, and when the status is `unjudged`. A `Medium` or
  `Nitpick` finding, and any finding with `designChange: true`, does not
  change `passed`.
- **FR-15**: Every finding that is not a `designChange` MUST also appear in
  `actionableFixes`, with its severity and route, so the coding agent that
  reads that list today sees it. A `designChange` finding appears only under
  `localConsistency.findings`.

### The rubric

- **FR-16**: `shared/skills/visual-review/SKILL.md` MUST list Local
  consistency as a rubric item: when it applies, what is compared, the
  triage rule of FR-14, the `DESIGN.md` rule, the redesign skip, how the
  changed routes are found (the phase's declared scope, else the files
  changed since the phase base), and how the base is rendered without
  touching the working tree (a throwaway `git worktree` of the phase base,
  started on another port, removed afterwards). The exit criteria MUST name
  the item.
- **FR-17**: The `visual-reviewer` agent MUST apply the item as the agent
  critic: run the harness with the three variables, read each before/after
  pair, triage the findings and report the item in its output table.
- **FR-18**: `shared/templates/ui-harness/DESIGN.md` MUST say that an
  addition to an existing screen matches its neighbours and that a
  deliberate departure is recorded in `DESIGN.md` first, which is what makes
  the item report it instead of failing it.
- **FR-19**: `shared/templates/ui-harness/PROJECT.md` MUST document the
  three variables and `before/`. `docs/auto-build.md` MUST say that the
  driver-owned visual gate does not run the item.

## Acceptance criteria

- **AC-1**: `bash tests/test-ui-harness.sh` passes with new cases, run with
  the suite's stub browser and a local stub of the vision endpoint, for:
  FR-2 (no `before/`, no new field, the request body has no added image);
  each refusal of FR-3; FR-4; a compared route (the before file exists, the
  request to the stub endpoint holds one more image than the same run
  without `CHANGED_ROUTES`, and the labels are present); a `new` route (404 and
  410); an unreachable base; a base that answers 401, 403, 500 or 503 (exit
  1, the status named); a base that redirects the route to another path or
  origin (exit 1, the address named); `PHASE_SCOPE=redesign` (no request to
  the base); a
  `High` finding (exit 1, `passed` false, the finding in `actionableFixes`);
  a `High` finding with `designChange: true` and a `Medium` finding (exit 0,
  `passed` true, both under `findings`); a malformed findings answer
  (`unjudged`, exit 1); no API key with a compared route (`unjudged`,
  `passed` false); the agent critic's request file (FR-9); a stale
  `before/` image removed and every other file there kept, and `before/`
  untouched by a run without `CHANGED_ROUTES` and by a driver run (FR-7).
- **AC-2**: The 87 assertions the suite has today pass unchanged.
- **AC-3**: `scripts/generate.sh` leaves `adapters/` unchanged when run on
  the finished branch.
- **AC-4**: `scripts/check-doc-accuracy.sh` is clean, and
  `tests/test-counts.env` and `docs/repo-structure.md` give the same count
  for `test-ui-harness.sh`.

## Constraints

- No paid model call and no real browser in tests.
- The harness starts no application, as today. It renders from two
  addresses it is given.
- The driver (`scripts/auto-build-loop.sh`) is not changed. Its visual gate
  reads `critique-feedback.json` under a closed list of top-level keys, so a
  driver run's artifact must not gain one (FR-4).
- The `description` of the skill and of the agent stay as they are: both are
  copied into generated tables in the README and the docs.
- Names are chosen so issue #572 (parity mode) can add its own beside them
  without a rename: its variables beside `CHANGED_ROUTES`, `BASE_URL` and
  `PHASE_SCOPE`; its artifact field beside `localConsistency`; its images in
  a directory beside `before/`.

## Out of scope

- Parity mode, reference screenshots, a perceptual diff and a parity score
  (issue #572).
- A DOM diff of computed styles as a pre-filter. The issue lists it as an
  alternative, not as the solution.
- Deriving routes from changed files inside the harness. Which file serves
  which route depends on the framework.
- Starting the base application from the harness.
- Local consistency in the driver-owned visual gate.

## Decisions taken without the owner

1. **The harness is given `BASE_URL`; it does not boot the base.** The
   harness boots nothing today: the agent starts the dev server and passes
   `DEV_URL`, and under the driver the driver owns the app. The skill gives
   the recipe for the second boot (a throwaway `git worktree` of the phase
   base on another port). A harness that created worktrees, installed
   dependencies and managed a second process would need the project's own
   install and start commands and a process lifecycle the harness does not
   have.
2. **The changed routes are declared in `CHANGED_ROUTES`.** The issue allows
   "from the diff, or the phase's declared scope". The agent reads the diff
   and names the routes.
3. **A redesign scope is declared with `PHASE_SCOPE=redesign`.** The phase's
   tasks or plan say it restyles the screen as a whole; the agent passes the
   variable.
4. **One before image per changed route, at the widest breakpoint.** The
   issue prices the feature at "one more image per call". The properties
   compared do not depend on the breakpoint.
5. **A standalone run only.** The issue's phase is the build phase the agent
   or copilot reviews with `npm run copilot:review`. The driver's visual
   gate runs once at landing, answers frozen criteria and reads a closed
   artifact; adding the item there would change the driver and its
   contract.
6. **`Blocker` and `High` fail, `Medium` and `Nitpick` are reported.** This
   is the skill's existing rule for what is handed to the human at the cap.
7. **A set `CHANGED_ROUTES` with no `BASE_URL` is an error, not a skip.** The
   variable is the request for the check; a run that dropped it silently
   would read as a pass.
