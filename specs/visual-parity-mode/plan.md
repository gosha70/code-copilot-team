---
spec_mode: full
feature_id: visual-parity-mode
risk_category: integration
justification: |
  New harness config, a new field in critique-feedback.json and a new exit
  criterion, across the ui-harness runner, its skill, its agent and their
  generated copies. Issue #572 names spec_mode full. The driver and its
  visual gate are not touched, and no dependency is added.
status: approved
date: 2026-12-23
issue: https://github.com/gosha70/code-copilot-team/issues/572
origin:
  issue: https://github.com/gosha70/code-copilot-team/issues/572
  user_messages:
    - "2026-12-22: plan and implement every open, unassigned issue without a human in the loop; agents may commit and push, never merge"
  origin_claim: |
    Add an optional parity mode to the visual-review harness. Accept
    reference images per route and breakpoint (e.g.
    design/reference/<route>@1440.png), declared in the harness config.
    Deterministic pre-check: a perceptual diff (SSIM or pixel-diff with
    tolerance) between the screenshot and the reference at each breakpoint,
    written into critique-feedback.json as a score with a diff image.
    Critic: score structural parity (layout, hierarchy, content present),
    separately from the DESIGN.md rubric. Where the reference conflicts
    with DESIGN.md tokens, the tokens win and the conflict is reported.
    Exit criteria add a parity threshold. The a11y gate and anti-slop flags
    still apply. A pixel diff is too brittle to use as a gate, so it stays
    a signal and the critic makes the judgment. Parity adds a reference
    image to each paid vision call and must run under the loop's existing
    hard iteration cap. Reference images may be confidential: document that
    they are committed to the project repo, and support a gitignored
    location. Off unless references are configured. `spec_mode: full`.
---

# Plan: visual-review parity mode (#572)

Approved under the owner's standing instruction of 2026-12-22 for this batch
(plan and implement without a human in the loop; the owner reviews the PR).

This branch is stacked on `feature/573-visual-local-consistency` (PR #624).
`automation.json` names that branch as `branch.base`, so the driver's phase
base and task check count only this feature's commits. The pull request
targets `master`, contains #573's commits and merges after PR #624.

## Where this differs from the issue

| The issue says | This plan | Why |
|---|---|---|
| Exit criteria add a parity threshold; a pixel diff stays a signal | The threshold applies to the critic's structural score; the pixel score never gates | The issue's two statements, reconciled. Decision 1 in `spec.md` |
| SSIM or pixel diff with tolerance | Pixel diff with a tolerance, read and written with Node's `zlib` | No new dependency; the suite runs offline. Decision 3 |
| References per route and breakpoint, declared in the harness config | One variable, `REFERENCE_DIR`, and a file-name rule | The harness config is the environment; the issue's example is a directory with that naming. Decision 8 |
| "the auto-build visual gate if parity is used there" | Not used there | The gate reads a closed artifact against frozen criteria. Decision 5 |
| (not mentioned) | A reference of another size is compared from the top-left and reported | Decision 4 |
| (not mentioned) | The critic scores one comparison per route | Decision 6 |

## What #573 left in place (the build must keep all of it)

- `runner.ts` reads its config from the environment. `fail` writes a
  failing artifact through `composeFeedback` and exits 1. Config refusals
  happen in `main` after the `DESIGN.md` check and before `launchBrowser`,
  with `mode: 'degraded'`, `skipped: ['screenshots', 'dom-rubric',
  'critic']`, `source: 'Config'`.
- `LOCAL_IGNORED` and its one warning line cover #573's three variables
  under `CCT_VISUAL_REQUEST`. `BEFORE_DIR` is removed at the start of
  `main`. `captureBefore` runs after the route loop, inside the browser
  session.
- `localConsistencyFor`, `unjudgedLocal`, and the vision tail: no key →
  `writeFeedback` + exit 0; failed call → the same; unparseable → `fail`;
  then criteria, then `adoptLocalFindings`, then `composeFeedback` once.
- The vision request: `MAX_CRITIC_AFTER_IMAGES = 6`; `pairContent` (label,
  before, label, after per compared route); the other screenshots
  `slice(0, max(0, 6 - pairs.length))`; `max_tokens: 1024`.
- `feedback.ts`: every write goes through `composeFeedback`, which throws
  on `localConsistency` beside criteria, on `pending`, and on findings
  under a status other than `checked`; the key is written only when given.
- `tests/test-ui-harness.sh`: `run_unit`, `run_lc_unit`,
  `mk_browser_project` (stub `playwright` whose `screenshot` writes the
  text `stub-png`, `goto.log`, `launch.log`, `STUB_MISSING`,
  `STUB_DEAD_PREFIX`), the vision stub on port 8782 (`VISION_BODY`,
  `VISION_ANSWER`, `set_answer`, `run_local`, `images_sent`, `texts_sent`),
  and the count pin at the end of the file.

## Design

### Config

| Variable | Meaning |
|---|---|
| `REFERENCE_DIR` | Directory of reference images. Unset or empty: parity is off (FR-2). Resolved with `path.resolve`, as `OUT_DIR` is. |
| `PARITY_THRESHOLD` | Lowest passing structural score, whole number 0 to 100. Default 80, a named constant. Read only when `REFERENCE_DIR` is set. |

Under `CCT_VISUAL_REQUEST` both are dropped and one `console.warn` line of
their own says so (FR-6). #573's line and `LOCAL_IGNORED` stay as they are.

### New file `harness/src/parity.ts` (pure, no browser, tested directly)

```ts
export interface Rgba { width: number; height: number; data: Uint8Array } // 4 bytes per pixel, row by row

/** The message says what was found and the remedy; the caller adds the file name. */
export class PngError extends Error {}

/** FR-7. 8-bit RGB (colour type 2) or RGBA (6), not interlaced. RGB gets alpha 255. */
export function decodePng(bytes: Uint8Array): Rgba;

/** 8-bit RGBA, filter 0 on every row, one IDAT. */
export function encodePng(img: Rgba): Buffer;

/** FR-8: per-channel difference at or below which two pixels match. */
export const PIXEL_TOLERANCE = 16;

/** FR-8, FR-9. pixelScore is 0 to 100 with two decimals. */
export function diffPixels(shot: Rgba, ref: Rgba, tolerance: number):
  { pixelScore: number; sizeMismatch: boolean; diff: Rgba };

/** FR-3: 'reports@1440.png'. */
export function referenceName(route: string, width: number): string;
```

`decodePng`: check the 8-byte signature; walk the chunks and verify each
one's checksum; `IHDR` must be first and only once; refuse a bit depth other
than 8, a colour type other than 2 or 6, a compression, filter or interlace
method other than 0, and more than `MAX_PIXELS` (2^26) pixels; refuse `tRNS`
and an unknown critical chunk; concatenate every `IDAT`; `zlib.inflateSync`
with `maxOutputLength` set to `height × (1 + width × bpp)`; refuse any other
length; undo the filter of each row (0 None, 1 Sub, 2 Up, 3 Average, 4
Paeth; any other value is refused). Other ancillary chunks and `PLTE` are
skipped. A thrown `zlib` error is rethrown as a `PngError`.

`encodePng`: signature, `IHDR` (8-bit, colour type 6), one `IDAT`
(`zlib.deflateSync` of the rows, each with filter byte 0), `IEND`. The
chunk checksum is a table-driven CRC-32 written in this file, so the
harness does not depend on a Node version that has `zlib.crc32`.

`diffPixels`: the canvas is `max(widths) × max(heights)`, refused above
`MAX_PIXELS`: a tall and a wide image, each small, would otherwise allocate
the product of their sides. A canvas pixel inside both images matches when
the largest difference over the four channels is at most `tolerance`; a
pixel only one image has does not match.
`pixelScore = Math.round(10000 × matching / (canvasWidth × canvasHeight)) / 100`,
held at 99.99 when any pixel does not match and at 0.01 when any pixel
matches, so 100 and 0 keep the meaning FR-8 gives them.
In `diff`: a pixel that does not match is `255, 0, 255, 255`; a pixel that
matches is the screenshot's pixel with each colour channel `c` replaced by
`c + (((255 - c) * 3) >> 2)` and alpha 255. No reference pixel is copied
(FR-9).

`referenceName`: `route.replace(/^\/+|\/+$/g, '').replace(/\W+/g, '_') || 'root'`,
then `@<width>.png`.

### `feedback.ts`

```ts
/** `pending` is written only to critique-request.json. */
export type ParityStatus = 'pending' | 'checked' | 'unjudged';

export interface ParityComparison {
  route: string;
  width: number;
  reference: string;    // absolute path
  screenshot: string;   // absolute path, as screenshots[].file
  diff: string;         // absolute path under OUT_DIR/parity/
  pixelScore: number;   // 0 to 100, two decimals
  referenceSize: { width: number; height: number };
  screenshotSize: { width: number; height: number };
  sizeMismatch: boolean;
  judged: boolean;      // the comparison the critic scores for this route
}
export interface ParityScore {
  route: string;
  structuralScore: number;   // whole number, 0 to 100
  differences: string[];
  tokenConflicts: string[];
}
export interface Parity {
  status: ParityStatus;
  reason: string;
  threshold: number;
  pixelTolerance: number;
  comparisons: ParityComparison[];
  scores: ParityScore[];
}

/** FR-16. null when the answer is not acceptable. Scores come back in the order of the judged comparisons. */
export function adoptParityScores(comparisons: ParityComparison[], answers: unknown): ParityScore[] | null;
```

`Feedback` and the input of `composeFeedback` gain an optional `parity`,
beside `localConsistency`. `composeFeedback`:

- throws when `parity` is given together with criteria (FR-20), when its
  status is `pending`, and when a status other than `checked` carries
  scores: the three rules `localConsistency` has;
- with no criteria, `passed` is the caller's claim, and false when Local
  consistency fails as today, or parity is `unjudged`, or a score is below
  `parity.threshold` (FR-18);
- appends to `actionableFixes`, after #573's entries, for each score below
  the threshold: one entry per difference,
  `Parity <route> (structural score <n>, threshold <t>): <difference>`, or
  when it lists none,
  `Parity <route>: structural score <n> is below the threshold <t>.`
  (FR-19);
- writes the key only when it was given (FR-2).

### `runner.ts`

1. Read the two variables; under a request drop them and warn (FR-6).
2. Once step 3 has accepted the configuration, and only with parity on,
   remove the files in `<OUT_DIR>/parity/` whose names end in
   `__<width>.diff.png` (FR-10), with the helper that clears `before/`.
3. Beside `localConfigError`, a `parityConfigError` applies FR-4 in the
   order the spec lists. It reads and decodes every reference that a
   configured route and breakpoint has, keeps the decoded images for step
   4, and returns the message of the first failure. "Inside `parity/` or
   `before/`" compares `fs.realpathSync.native` of both sides. FR-5's warning is
   printed from the same listing of the directory.
4. After the browser is closed and before the critic: for each screenshot
   with a reference, decode the screenshot (a screenshot that cannot be
   decoded fails the run, `mode: 'full'`, naming the file), `diffPixels`,
   write the diff image, build the `ParityComparison`. Mark `judged` on the
   widest comparison of each route. A run that failed a gate never gets
   here (FR-8).
5. Build the `Parity` value once, `pending`. Every artifact written from
   here on carries it: `unjudged`, with the reason, on no API key, a
   failed call, unparseable output, a refused Local consistency answer and
   a refused parity answer; `checked` with the scores otherwise. A helper
   beside `unjudgedLocal` does this.
6. `CRITIC=agent`: add `parity` to `critique-request.json` (FR-12).
7. `CRITIC=vision` (FR-13 to FR-15), with at least one judged comparison:
   - content order: the prompt; #573's pairs, unchanged; then for each
     judged comparison, in `ROUTES` order, the text
     `Parity — route <r> @ <w>px — REFERENCE (the screen to match)`, the
     reference image, and then either the text
     `Parity — route <r> @ <w>px — RENDER (this run)` and the screenshot,
     or, when that screenshot is the after image of a Local consistency
     pair, the text
     `Parity — route <r> @ <w>px — RENDER: the Local consistency AFTER image of this route above`;
     then the other screenshots;
   - the other screenshots are those in no pair, the first
     `max(0, MAX_CRITIC_AFTER_IMAGES - P)` of them, where `P` is the number
     of distinct screenshots already sent in a Local consistency pair or a
     judged comparison. With parity off this is #573's expression;
   - the prompt gains a `=== PARITY ===` block with FR-15's instructions and
     one line per judged comparison (route, width, pixel score, both sizes
     when they differ), and the answer format gains
     `"parity": [{"route": string, "structuralScore": integer 0-100, "differences": string[], "tokenConflicts": string[]}]`;
   - `max_tokens` stays 1024 without parity and is 2048 with it, both named
     constants: the answer carries a list per route.
   After #573's findings are adopted, `adoptParityScores`; a refusal is a
   `fail` with parity `unjudged`.

Reading a reference for the request uses the bytes of the file, as the
screenshots are read today.

### Skill, agent, templates, docs

- `shared/skills/visual-review/SKILL.md`: a line in the loop diagram; a
  section "Parity mode" after "Local consistency" with the content of
  FR-21 and FR-22, including an example:

  ```bash
  # design/reference/reports@1440.png is the screen to match
  REFERENCE_DIR="$PWD/design/reference" ROUTES=/reports npm run copilot:review
  ```

  and a bullet in the exit criteria. The frontmatter `description` is not
  changed. Parity is not a ninth rubric item: the issue scores it
  separately from the `DESIGN.md` rubric.
- `claude_code/.claude/agents/visual-reviewer.md`: steps 2, 4, 5 and 6, a
  row in the output table, and a rule that the tokens win over the
  reference. The frontmatter is not changed.
- `shared/templates/ui-harness/DESIGN.md`: one sentence in section 12.
- `shared/templates/ui-harness/PROJECT.md`: `src/parity.ts` in "What it
  ships"; a paragraph beside "Local consistency" (FR-22, FR-24).
  `commands/team-review.md`: parity in step 3.
- `docs/auto-build.md`, "Visual Verification Gate": one bullet beside
  #573's (FR-24).
- `CHANGELOG.md`, `[Unreleased]` → `Added`.
- Generated copies, by `bash scripts/generate.sh`, never by hand: the six
  files #573's task 8 lists.

## Test strategy

All in `tests/test-ui-harness.sh`, in a new section 6 after #573's section
5. No existing assertion is edited.

### Fixtures (written by the suite with `node`, from these literals)

Made with encoders that are not the harness's own, and checked against
Pillow 12.1.0 while planning. Pixel `(x, y)`, zero-based.

- `rgba8` (8×8 RGBA, Pillow, filters Sub and Paeth):
  `((x*32+y*7)%256, (y*32+x*5)%256, ((x+y)*16)%256, (x+y)%3 ? 255 : 128)`

  ```
  iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAYAAADED76LAAAAOklEQVR4nGNkYGBoUGAVqFdgFWBQYBVoRGezsCsI1LOzCjCwswo0srNiskEKcEqC2CAFOCVB7MFgBQCrBh3sNS/A3QAAAABJRU5ErkJggg==
  ```
- `rgb8` (8×8 RGB, Pillow, filters None and Paeth):
  `((x*x*9)%256, (x*y*11)%256, (y*y*13)%256)`, alpha 255 after decoding

  ```
  iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAWklEQVR4nG3LMQqDQBCG0VdME8TWPhCwsbfOYmth7TlyDr2GR8hxcpMgCMuq8PgZ+Bh48GJi5cfAl6BWuQra/WrOgvcRnoVgzqHLgk8RetK+wVKEdAi2m4/RH2M1C6A29pePAAAAAElFTkSuQmCC
  ```
- `allfilters` (6 wide × 5 high RGBA, rows filtered None, Sub, Up, Average,
  Paeth in that order, two `IDAT` chunks):
  `((x*40+y*3)%256, (y*50+x*7)%256, (x*y*17)%256, 255-x*20)`

  ```
  iVBORw0KGgoAAAANSUhEUgAAAAYAAAAFCAYAAABmWJ3mAAAAFElEQVR4nGNgYGD4r8HO8DqAj+F6hSjD4fjdvcEAAABMSURBVAUyDOtPKDPMZmQ2AkkIvkHHTEAJBmYjQSBWAmJjIHYB4lAGZrYUhgYxWaVvYrLaQGwMxDZA7PKNBayDHaiDHaiDHaiD3QWMAVcyGfPvel3lAAAAAElFTkSuQmCC
  ```
- `grey16` (2×2, 16-bit greyscale, refused):

  ```
  iVBORw0KGgoAAAANSUhEUgAAAAIAAAACEAAAAAAHTY67AAAAC0lEQVR4nGNggAEAAAoAAX+AdF4AAAAASUVORK5CYII=
  ```
- `palette` (4×4, 2-bit palette, refused):

  ```
  iVBORw0KGgoAAAANSUhEUgAAAAQAAAAEAgMAAADUn3btAAAADFBMVEX/AAAA/wAAAP/////7AGD2AAAAEElEQVR4nGOQZgpkcmUSBQADVgDNicrGRAAAAABJRU5ErkJggg==
  ```

Larger or altered images for the end-to-end cases (a reference equal to
the screenshot, one that differs in a known number of pixels, one of
another size) are produced in the test from pixel arrays with `encodePng`,
after the decode tests above have tied the reader to the independent
fixtures and a round trip has tied the writer to the reader.

### Cases

- **Directly on `parity.ts`** (a `run_parity_unit` beside `run_lc_unit`):
  every pixel of the three good fixtures against its formula; each refusal
  (`grey16`, `palette`, a text file, a PNG cut short, an interlace method of
  1) is a `PngError` whose message names what was found; `encodePng`
  then `decodePng` returns the same pixels; `diffPixels` for identical
  images (100, no magenta pixel), a difference of exactly the tolerance
  (100), one pixel of a 2×2 over it (75, that pixel magenta, the others
  lightened screenshot pixels), 2×2 against 2×3 (66.67, `sizeMismatch`, a
  2×3 diff); `referenceName` for `/`, `/reports`, `/admin/users/`.
- **Directly on `feedback.ts`**: `adoptParityScores` accepted; refused for
  a non-list, a missing route, a route twice, an unknown route, a route
  whose comparisons are not judged, a score of 80.5, 101, -1, `"80"`, a
  non-list `differences`, an empty string in `tokenConflicts`.
  `composeFeedback`: no key when not given; at the threshold passes; one
  below fails with the entries of FR-19; `unjudged` fails; token conflicts
  stay out of `actionableFixes`; the three throws; Local consistency
  failing with parity passing is false.
- **End to end with the stub browser**: extend the stub's `screenshot` so
  that, when `STUB_SHOT_PNG` names a file, it copies that file to the
  path; otherwise it writes `stub-png` as today. The cases are the ones
  AC-1 lists. "No browser launched" is the absence of `launch.log`, as in
  #573's FR-3 cases. The request body is read from `VISION_BODY`.
- The new total goes into `tests/test-counts.env`
  (`TEST_UI_HARNESS_EXPECTED_PASS`) and the same number into
  `docs/repo-structure.md`, in the commit that adds the assertions.

No new port: the cases reuse the vision stub on 8782, started by #573's
section. If section 6 needs it after section 5 kills it, move that `kill`
to the end of the file; do not start a second server.

## Files

| File | Change | Requirement |
|---|---|---|
| `shared/templates/ui-harness/harness/src/parity.ts` (new) | PNG reader and writer, `diffPixels`, `referenceName` | FR-3, FR-7 to FR-9 |
| `shared/templates/ui-harness/harness/src/feedback.ts` | types, `adoptParityScores`, `composeFeedback` | FR-16 to FR-20 |
| `shared/templates/ui-harness/harness/src/runner.ts` | config, refusals, comparisons, request file, vision request | FR-1 to FR-15, FR-17 |
| `tests/test-ui-harness.sh`, `tests/test-counts.env`, `docs/repo-structure.md` | new cases and the count | AC-1, AC-2, AC-4 |
| `shared/skills/visual-review/SKILL.md` and its four generated copies | parity mode | FR-21, FR-22 |
| `claude_code/.claude/agents/visual-reviewer.md` and its two generated copies | agent critic | FR-23 |
| `shared/templates/ui-harness/DESIGN.md`, `PROJECT.md`, `commands/team-review.md` | tokens win, config, storage | FR-22, FR-24 |
| `docs/auto-build.md`, `CHANGELOG.md` | docs | FR-24 |

One new file. No new dependency, no change to `harness/package.json` or to
`scripts/auto-build-loop.sh`.

## Risks

- **A hand-written PNG reader.** It is tied to fixtures from two
  independent encoders that cover the five filters, both colour types and
  split `IDAT` chunks, and to altered copies of a Pillow file for each
  refusal. What it does not read it refuses by name before a
  browser starts; it never guesses.
- **A hand-written PNG writer.** The suite reads its output back with the
  harness's own reader only. The build opens one written diff image with
  an independent tool once (checkpoint of US1).
- **Retina references.** A reference captured at twice the breakpoint
  width is compared from the top-left and scores low. The pixel score does
  not gate, the artifact reports both sizes, and the docs say to capture
  at the breakpoint width at a device scale factor of 1.
- **The request without parity must not move.** #573's FR-2 assertions
  (three images, one text part, today's keys) stay and must pass unedited;
  `max_tokens` stays 1024 on that path.
- **A long answer.** Local consistency findings and parity lists in one
  answer can exceed 1024 tokens and arrive cut, which reads as unparseable
  and `unjudged`. Hence 2048 with parity.
- **Cost with many routes.** Every judged comparison's reference is sent
  (decision 9). Ten routes with references are ten more images per call.
  The docs state the rule; nothing caps it.
- **Model-reported scores vary between calls.** A route near the threshold
  can pass on one iteration and fail on the next. The loop's cap of 3
  bounds it; the residue goes to the human, as the skill already says.
- **The agent file.** `claude_code/.claude/agents/visual-reviewer.md` is
  under a path Claude Code treats as sensitive; in #573's build the edit
  tool refused it and the phase was reported incomplete. `tasks.md` tells
  the builder to write it another way.
