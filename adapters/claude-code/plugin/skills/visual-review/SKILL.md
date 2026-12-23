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
      → pixel diff of each screenshot vs its reference image (Parity mode, a signal)
      → CRITIC scores screenshots vs DESIGN.md rubric (+ before/after pairs)
               + structural parity of each route vs its reference (Parity mode)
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

## Parity mode

**When to use it.** The target is an existing screen: a migration, a rebuild,
a port of a legacy app or of a design-tool export. The question is then "how
close is this to that", which the `DESIGN.md` rubric does not answer. Parity
mode is off unless `REFERENCE_DIR` is set; with it unset or empty nothing
about the review changes. It is not a ninth rubric item: the structural score
is reported beside the `DESIGN.md` verdict, not inside it.

**Naming and declaring the references.** A reference is a PNG of the whole
screen to match, for one route at one breakpoint, saved as
`<REFERENCE_DIR>/<name>@<width>.png`. `<name>` is the route without its
leading and trailing `/`, each other run of characters outside `[A-Za-z0-9_]`
replaced by `_`, and `root` for `/`: `/` → `root@1440.png`, `/reports` →
`reports@1440.png`, `/admin/users` → `admin_users@1440.png`. A route and
breakpoint with no such file takes no part in parity; a `.png` that is the
reference of no configured route and breakpoint is named in one warning line.
References must be 8-bit RGB or RGBA PNGs without interlacing (what
Playwright, browsers and design tools export), of at most 67,108,864 pixels
(3840×16384 fits); any other file, a damaged one, and one with a transparent
colour key (`tRNS`) are refused, naming the file and the remedy.

```bash
# design/reference/reports@1440.png is the screen to match
REFERENCE_DIR="$PWD/design/reference" ROUTES=/reports npm run copilot:review
```

The run stops before a browser is launched, naming the variable or file, when
`REFERENCE_DIR` is not a directory or lies in the harness's own
`tmp/ui-review/parity/` or `tmp/ui-review/before/`, `PARITY_THRESHOLD` is not a
whole number from 0 to 100, two routes give the same `<name>` or the same
screenshot name (`/x/` and `/x-`), no route has a reference at any configured
breakpoint, or a reference cannot be read.

**The pixel score is a signal, not a gate.** After the a11y and anti-slop
gates pass and the screenshots are taken, the harness compares each
screenshot that has a reference with it, pixel by pixel from the top-left
corner. Two pixels match when no channel differs by more than 16 of 255; a
part only one image has (a full-page screenshot taller than its reference)
does not match, and the sizes are reported (`sizeMismatch`), never resampled.
The pixel score is the share of matching pixels, 0 to 100. A diff image goes
to `tmp/ui-review/parity/<label>.diff.png` (magenta where pixels differ, the
render lightened where they match); a parity run first removes the diff
images an earlier run left there, and no other file. Fonts and renderers disturb the pixel score, so it never changes
`passed` or the exit code: it is written into `critique-feedback.json` and
shown to the critic.

**The structural score and `PARITY_THRESHOLD`.** For each route, the critic
judges the comparison at the widest breakpoint that has a reference: it
scores structural parity from 0 to 100 on **layout**, **hierarchy** and
**content present**, separately from its `DESIGN.md` verdict, and lists what
differs. A route whose score is below `PARITY_THRESHOLD` (a whole number,
default 80) fails, and each difference listed for it goes into
`actionableFixes`. The differences of a route at or above the threshold are
reported under `parity` only.

**Tokens win.** Where the reference conflicts with a `DESIGN.md` token
(colour, type, spacing, radius), the token is right: the critic does not
lower the score for it and lists the conflict under `tokenConflicts`. A
conflict never fails the run; it shows that the modernisation was deliberate.

**`unjudged` fails.** Comparisons that were made but no critic scored (no API
key, a failed call, an answer that could not be parsed, an answer without
exactly one well-formed entry per judged route) are recorded `unjudged`, and
`unjudged` does not pass.

**The other gates still apply.** The a11y gate, the anti-slop flags, the
`DESIGN.md` rubric and Local consistency are applied exactly as without
parity. A run that fails a gate compares nothing.

**Cost.** The agent critic adds no spend: it reads the reference and the
render itself. The runner critic still makes one paid vision call per
iteration; parity adds one image to that call per route with a reference (the
reference; its render is a screenshot the call already carries or one sent
beside it), all under the iteration cap of 3. Reference/render pairs and
Local consistency pairs are always sent; the other screenshots fill what is
left of the limit of six, and diff images are never sent.

**Where references are stored.** By default they are committed to the
project repository under `design/reference/`. A confidential reference (a
customer's data, an unreleased screen) belongs in a git-ignored directory or
outside the repository, with `REFERENCE_DIR` pointing at it. Either critic
sends the reference image to the model provider. The diff images hold no
pixel of the reference, but they do hold the render.

The driver-owned visual gate of an auto-build run does not run parity mode:
under `CCT_VISUAL_REQUEST` the harness ignores `REFERENCE_DIR` and
`PARITY_THRESHOLD` with one warning line.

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
- in parity mode: every judged route's structural score is at or above
  `PARITY_THRESHOLD` (default 80), and parity is not `unjudged` — the pixel
  score is a signal and never gates, and a token conflict does not fail, and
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
