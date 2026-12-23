---
spec_mode: lightweight
feature_id: visual-local-consistency
risk_category: integration
justification: |
  One rubric item and a before/after capture in the ui-harness runner, its
  skill, its agent and their generated copies. Issue #573 names
  spec_mode lightweight. The driver and its visual gate are not touched.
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

# Plan: visual-review rubric item "Local consistency" (#573)

Approved under the owner's standing instruction of 2026-12-22 for this batch
(plan and implement without a human in the loop; the owner reviews the PR).

## Where this differs from the issue

| The issue says | This plan | Why |
|---|---|---|
| The harness records which routes changed, from the diff or the declared scope | The routes are declared in `CHANGED_ROUTES`; the skill tells the agent to read them from the phase's scope or its diff | Which file serves which route depends on the framework |
| The before render is a second boot of the phase base | The harness renders from `BASE_URL`; the agent does the second boot from a throwaway worktree, by the skill's recipe | The harness boots nothing today; see decision 1 in `spec.md` |
| (not mentioned) | Not run under the driver's visual gate | The gate reads a closed artifact against frozen criteria; see decision 5 |

## How the loop works today (what the build must keep)

- `shared/templates/ui-harness/harness/src/runner.ts` reads its config from
  the environment, checks `DESIGN.md`, launches Playwright (or degrades to an
  HTTP smoke), and for each route and breakpoint runs the axe gate, the
  anti-slop rubric and a full-page screenshot into `OUT_DIR`. With
  `CRITIC=agent` it writes `critique-request.json` and exits 0. With
  `CRITIC=vision` it posts the prompt and up to six screenshots to
  `VISION_API_URL` and writes `critique-feedback.json`.
- `harness/src/feedback.ts` holds the pure functions that decide what the
  artifact says. Every write goes through `composeFeedback`.
- Under `CCT_VISUAL_REQUEST` the driver reads the artifact with a closed
  list of top-level keys (`scripts/auto-build-loop.sh`, the visual gate's
  rule 1 and rule 7). An extra key there fails the gate.
- `tests/test-ui-harness.sh` tests `feedback.ts` directly under `tsx`, and
  runs `runner.ts` end to end against a stub `playwright` and a stub
  `@axe-core/playwright` placed in a fixture's `node_modules`. The vision
  endpoint is reached through `VISION_API_URL`, so a local `node` HTTP
  server can stand in for it, as one already does for the HTTP smoke.

## Design

### Config (environment, as the rest of the harness config)

| Variable | Meaning |
|---|---|
| `CHANGED_ROUTES` | Comma-separated routes the phase changed. Unset or empty: the feature is off (FR-2). |
| `BASE_URL` | A running instance of the app at the phase base. |
| `PHASE_SCOPE` | `redesign`: the item is skipped (FR-8). |

No CLI flag: the runner takes none today (`CRITIC` is an environment
variable too). The base ref does not reach the harness; it is used by the
agent to make the worktree `BASE_URL` serves. Issue #572 adds its variables
beside these.

Under `CCT_VISUAL_REQUEST` the three are ignored with one `console.warn`
line (FR-4).

### `feedback.ts` (pure, tested directly)

```ts
export type Severity = 'Blocker' | 'High' | 'Medium' | 'Nitpick';
export type LocalStatus = 'pending' | 'checked' | 'unjudged' | 'skipped' | 'not-applicable';

export interface LocalRoute {
  route: string;
  state: 'compared' | 'new';
  before?: string;   // path of the before image, as screenshots[].file
  after?: string;    // path of the after image at the same breakpoint
}
export interface LocalFinding {
  route: string;
  severity: Severity;
  finding: string;
  designChange: boolean;
}
export interface LocalConsistency {
  status: LocalStatus;
  reason: string;
  routes: LocalRoute[];
  findings: LocalFinding[];
}

/** FR-12. null when the answer is not acceptable. */
export function adoptLocalFindings(routes: LocalRoute[], answers: unknown): LocalFinding[] | null;
```

`Feedback` and the input of `composeFeedback` gain an optional
`localConsistency`. `composeFeedback`:

- throws when `localConsistency` is given together with criteria (a driver
  run never carries it);
- derives `passed` as today, and additionally false for a failing finding or
  the status `unjudged` (FR-14);
- appends each finding that is not a `designChange` to `actionableFixes` as
  `[<severity>] Local consistency <route>: <finding>` (FR-15);
- writes the key only when it was given, so an artifact without the feature
  is the one written today.

`pending` is used only in `critique-request.json`.

### `runner.ts`

1. Read the three variables. Under a request: warn and drop them. Else apply
   FR-3 beside the `DESIGN.md` check, through `fail` with `mode: 'degraded'`
   and `skipped: ['screenshots', 'dom-rubric', 'critic']`, as that check
   does.
2. At the start of `main`, when `CHANGED_ROUTES` is in effect, remove the
   before images an earlier run left in `<OUT_DIR>/before/` (FR-7): only
   files under the names the harness gives, and nothing when the item is
   off or the run is the driver's.
3. After the route loop, inside the same browser session and before it is
   closed: when the feature is on and the scope is not `redesign`, for each
   changed route open `BASE_URL + route` at the widest breakpoint. A thrown
   navigation fails the run and names `BASE_URL`. A response with status 404
   or 410 marks the route `new`; any other status of 400 or above, or a
   page that lands on another address, fails the run like an unreachable
   base (FR-6). Otherwise wait as the after capture does
   and take a full-page screenshot into `before/<label>.png`. No axe run and
   no rubric run on the base.
4. Build the `LocalConsistency` value once: `skipped` (redesign),
   `not-applicable` (no compared route) or pending pairs. Every artifact
   written from here on carries it.
5. `CRITIC=agent`: add it to `critique-request.json` (FR-9).
6. `CRITIC=vision`: with at least one compared route, order the content as
   label, before image, label, after image for each pair, then the other
   after images up to the existing limit; add the local-consistency
   instructions and the `localConsistency` field to the answer format in the
   prompt (FR-10, FR-11). On no API key and on a failed call the item is
   `unjudged`. On an answer `adoptLocalFindings` refuses, `fail` with the
   item `unjudged`. Otherwise `checked` with the findings.

The six-image limit and the widest-breakpoint rule get named constants.

### Skill, agent, templates, docs

- `shared/skills/visual-review/SKILL.md`: rubric item 8; a section "Local
  consistency" with the content of FR-16, including the recipe:

  ```bash
  git worktree add --detach "$BASE_DIR" <phase-base-sha>
  # in "$BASE_DIR": install and start the app on another port
  CHANGED_ROUTES=/reports BASE_URL=http://localhost:3001 npm run copilot:review
  # stop the base app, then:
  git worktree remove --force "$BASE_DIR"
  ```

  The loop diagram and the exit criteria name the item. The frontmatter
  `description` is not changed.
- `claude_code/.claude/agents/visual-reviewer.md`: steps 2, 4 and 6, a row
  in the output table, and the rule that the working tree is never checked
  out or stashed to render the base. The frontmatter is not changed.
- `shared/templates/ui-harness/DESIGN.md`: one bullet in section 8 (FR-18).
- `shared/templates/ui-harness/PROJECT.md`: the three variables and
  `before/` (FR-19). `commands/team-review.md`: the item in the rubric list
  of step 3.
- `docs/auto-build.md`, "Visual Verification Gate": one bullet (FR-19).
- `CHANGELOG.md`, `[Unreleased]` → `Added`.
- Generated copies, by `bash scripts/generate.sh`, never by hand:
  `adapters/claude-code/plugin/skills/visual-review/SKILL.md`,
  `adapters/cursor/.cursor/rules/visual-review.mdc`,
  `adapters/github-copilot/.github/instructions/visual-review.instructions.md`,
  `adapters/pi/resources/skills/visual-review/SKILL.md`,
  `adapters/claude-code/.claude/agents/visual-reviewer.md`,
  `adapters/claude-code/plugin/agents/visual-reviewer.md`.

## Test strategy

All in `tests/test-ui-harness.sh`, in the suite's two existing ways.

- **Directly on `feedback.ts`**: `adoptLocalFindings` (accepted; refused for
  a non-list, an unknown route, a `new` route, a bad severity, an empty
  finding, a non-boolean `designChange`); `composeFeedback` (the key absent
  when not given; `passed` for each row of FR-14; `actionableFixes` per
  FR-15; the throw with criteria).
- **End to end with the stub browser**: extend `mk_browser_project` so the
  stub `goto` returns a response whose status depends on the URL (the base
  address with a route named as missing answers 404, and a mode makes the
  base throw), and records the URLs it was asked for, so "nothing was
  requested from the base" can be asserted. Start a local `node` HTTP server
  as the vision endpoint: it saves the request body to a file and answers
  with a canned Messages-API body whose text is the JSON the case needs.
  The cases are the ones AC-1 lists.
- The agent-critic cases read `critique-request.json`.
- The existing 87 assertions are not edited. The new total goes into
  `tests/test-counts.env` (`TEST_UI_HARNESS_EXPECTED_PASS`) and the same
  number into `docs/repo-structure.md`, in the same commit.

Ports: the suite uses 8781, 8798 and 8799 on 127.0.0.1. The new servers take
other fixed ports in the same range and are killed as the existing one is.

## Files

| File | Change | Requirement |
|---|---|---|
| `shared/templates/ui-harness/harness/src/feedback.ts` | types, `adoptLocalFindings`, `composeFeedback` | FR-12 to FR-15 |
| `shared/templates/ui-harness/harness/src/runner.ts` | config, before capture, request file, vision request | FR-1 to FR-11, FR-13 |
| `tests/test-ui-harness.sh`, `tests/test-counts.env`, `docs/repo-structure.md` | new cases and the count | AC-1, AC-2, AC-4 |
| `shared/skills/visual-review/SKILL.md` and its four generated copies | rubric item | FR-16 |
| `claude_code/.claude/agents/visual-reviewer.md` and its two generated copies | agent critic | FR-17 |
| `shared/templates/ui-harness/DESIGN.md`, `PROJECT.md`, `commands/team-review.md` | rubric reference, config | FR-18, FR-19 |
| `docs/auto-build.md`, `CHANGELOG.md` | docs | FR-19 |

No new file, no new dependency, no change to `scripts/auto-build-loop.sh`.

## Risks

- **The six-image order.** Putting the pairs first changes which after
  images are sent when there are more than six. With no compared route the
  request must be byte-for-byte the one built today; a test compares the
  image count and the absence of labels.
- **A stub that hides a real Playwright difference.** `page.goto` returns
  `null` for some navigations; the runner treats a null response as loaded
  and only a status of 404 or 410 as `new`.
- **A base that shows a styled 404 with status 200.** The route is then
  compared against the 404 page. The skill tells the agent to list only
  routes that existed at the base.
- **Issue #572 stacks on this branch.** It will want a parity field in the
  same artifact and will meet the driver's closed key list for driver runs.
  That decision is #572's; this plan leaves the driver's list as it is.
