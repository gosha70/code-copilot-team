---
name: visual-review
description: "Closed visual-review loop for generated UI: render the running app, screenshot per breakpoint, run an axe-core a11y gate, critique against the DESIGN.md rubric, triage findings, and iterate to a quality bar with a hard cap. Drives the shippable harness/ runner."
---

# Visual Review Loop Protocol

Invoke after UI is built against the `design-system` bundle. Generation alone can't
be trusted — this loop verifies the *rendered* result against the committed
`DESIGN.md` and fails the build until the bar is met.

## The loop

```
build → boot dev server → rubric pre-filter (cheap, deterministic)
      → axe-core a11y gate (fail-fast)
      → Playwright screenshot @ 375 / 768 / 1440
      → before render of each changed route from BASE_URL @ widest (Local consistency)
      → CRITIC scores screenshots vs DESIGN.md rubric (+ before/after pairs)
      → triage [Blocker/High/Medium/Nitpick] → write critique-feedback.json
      → coding agent applies fixes → re-run → check exit criteria
```

**Deterministic harness + pluggable critic.** The `harness/` runner does the
identical-for-every-copilot parts (boot, screenshot, axe, rubric pre-filter, emit
artifacts). The **critic** (aesthetic judgment) is either:
- **Agent critic** (Claude Code): the `visual-reviewer` agent reads the PNGs
  directly (a picture is worth 1000 tokens) and scores them.
- **Runner critic** (any other copilot): the runner calls a vision-LLM (provider,
  model, key from env) and writes `critique-feedback.json`.

Same rubric, same gates, same exit criteria — only the critic swaps.

## Running it

From the project root: `npm run copilot:review` (wraps `harness/`). It:
1. runs the a11y + rubric gates; on failure writes `tmp/ui-review/critique-feedback.json`
   and exits non-zero;
2. captures screenshots at the three breakpoints;
3. runs the critic;
4. exits `0` only when all exit criteria pass (vision critic), or after emitting
   artifacts for the agent critic to judge.

The coding agent reads `tmp/ui-review/critique-feedback.json` (`{passed,
critiqueSummary, actionableFixes[]}`), applies the fixes, and re-runs. **Never**
hand-wave a failing gate — fix the UI.

## The critic rubric (score each; source of truth is DESIGN.md)

Phased, adapted from published design-review agents (OneRedOak, Anthropic
frontend-design, shiplightai):
1. **Typography** — modular scale, real hierarchy, committed pairing (no default fonts).
2. **Spacing & layout** — 4/8pt rhythm, internal ≤ external spacing, deliberate
   layout grammar (no lone centered column, no cardocalypse).
3. **Color & theme** — semantic-token discipline, dominant + sharp accent (not evenly
   distributed), light/dark parity, no banned gradients.
4. **Hierarchy** — one primary CTA per screen; attention guided by size/weight/space.
5. **States** — empty/loading/error/success/focus present for every data component.
6. **Anti-slop flags** — any Step-3 tell from `design-system` present ⇒ automatic fail.
7. **Domain fit** — does it match the archetype/density locked in DESIGN.md.
8. **Local consistency** — on a screen that existed before the phase, new and
   changed regions match the components already beside them. Applies only when
   the phase changed an existing screen; see the next section.

## Local consistency

**When it applies.** The phase modified a screen that existed at the *phase
base* (the commit the phase started from). A route that is new in this phase
has nothing to be consistent with: the base answers it with 404 or 410, and
the harness records it `new`. The item is off when `CHANGED_ROUTES` is unset
or empty.

**Finding the changed routes.** Take them from the phase's declared scope (its
tasks or plan name the screens it touches); else from the files changed since
the phase base (`git diff --name-only <phase-base-sha>`), mapped to the routes
those files serve. Every changed route must also be in `ROUTES`.

**What is compared.** The harness renders each changed route from `BASE_URL`
at the widest configured breakpoint into `tmp/ui-review/before/<label>.png`,
beside the after screenshot of the same label. The critic compares the new and
changed regions of the after render with the neighbouring components that were
already on the screen in the before render: **surface treatment** (border,
shadow, radius, fill), **type roles**, **spacing rhythm**, **iconography** and
**chart palette**.

**Triage.** Findings take the same severities as the rest of the rubric.
`[Blocker]` and `[High]` fail the item; `[Medium]` and `[Nitpick]` are
reported and do not fail it. Pairs that were captured but no critic judged
(no API key, a failed call, a refused answer) are `unjudged`, and `unjudged`
fails.

**The `DESIGN.md` rule.** A difference that follows a deliberate change
recorded in `DESIGN.md` is reported with `designChange: true` and does not
fail, whatever its severity. Record the departure in `DESIGN.md` first; an
unrecorded one is a finding like any other.

**The redesign skip.** When the phase declares a redesign scope (it restyles
its screens as a whole), pass `PHASE_SCOPE=redesign`: nothing is rendered from
the base and the item is recorded `skipped`.

**Rendering the base without touching the working tree.** Never check out,
stash or reset the working tree to render the base. Use a throwaway worktree
of the phase base, started on another port, removed afterwards:

```bash
BASE_DIR="$(mktemp -d)/base"
git worktree add --detach "$BASE_DIR" <phase-base-sha>
# in "$BASE_DIR": install and start the app on another port, e.g. 3001
# then, from the project root, with the working tree's dev server on 3000:
DEV_URL=http://localhost:3000 CHANGED_ROUTES=/reports BASE_URL=http://localhost:3001 npm run copilot:review
# stop the base app, then:
git worktree remove --force "$BASE_DIR"
```

`CHANGED_ROUTES` set without `BASE_URL` (and no redesign scope) is an error,
not a skip: the run stops and names the variable. A base that did not answer
for a changed route is an error too: it cannot be reached, it answers with
another error status (a 500, or a 401 behind a sign-in), or it redirects the
route to another address. The driver-owned visual gate of an auto-build run
does not run this item.

## The a11y gate (deterministic, fail-fast)

`@axe-core/playwright` with WCAG 2.2 AA tags (`wcag2a wcag2aa wcag22aa`), **zero
critical violations** to pass. Cheaper than the vision critic, so it runs first.
Note: axe covers ~29.5% of WCAG success criteria — passing ≠ accessible; keyboard +
screen-reader passes remain irreducible. Also verify WCAG 2.2 additions: target size
≥24×24px, visible ≥2px focus (≥3:1), non-drag alternatives, focus not obscured.

## Exit criteria (combine — don't rely on one)

Stop when **all** hold, else iterate:
- axe returns **0 critical** violations, and
- rubric critical items pass, and
- contrast ≥4.5:1 body / ≥3:1 large+UI at **all** breakpoints, and
- **zero** anti-slop flags, and
- when Local consistency applies: no [Blocker]/[High] finding that is not a
  recorded `DESIGN.md` change, and the item is not `unjudged`, and
- within the **iteration cap (3)** — then hand residual [Medium]/[Nitpick] findings
  to the human rather than thrashing.

Loops thrash without a committed rubric and a stable render environment; both are
fixed here (rubric = DESIGN.md; env = the pinned `harness/`).

## Graceful degradation

Mirror the `verify-app` rule: **never auto-install Playwright.** If it's absent, run
an **HTTP-200 smoke only** (the DOM rubric and screenshot critique both need a browser
page, so they are SKIPPED too) and report the visual pass as **SKIP** — do not block
on a tool the environment doesn't have. A dead dev server still **FAILS**, so SKIP
never becomes a false pass.
