---
spec_mode: full
feature_id: visual-parity-mode
risk_category: integration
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

# Spec: visual-review parity mode (#572)

The visual-review loop scores a rendered screen against `DESIGN.md`. That
does not fit a migration or a rebuild, where the target is an existing
screen and the question is "how close is this to that". Parity mode lets a
project give the harness reference images. The harness measures each
screenshot against its reference, and the critic scores how well the
structure matches.

This branch is stacked on issue #573 (Local consistency, PR #624), which
changed the same harness, skill and artifact. Parity is added beside it and
renames nothing of it.

Terms used below:

- **reference**: a PNG of the screen to match, for one route at one
  breakpoint.
- **comparison**: one screenshot of this run paired with its reference.
- **judged comparison**: for each route that has a reference, the
  comparison at the widest breakpoint that has one. It is the pair the
  critic scores.
- **pixel score**: the share of pixels that match, 0 to 100. A signal.
- **structural score**: the critic's score for layout, hierarchy and
  content present, 0 to 100. The number the threshold applies to.
- **standalone run** / **driver run**: as in #573, a harness run without /
  with `CCT_VISUAL_REQUEST`.

## User Scenarios

- **US-A.** I am rebuilding a legacy screen. I save a screenshot of the old
  screen as `design/reference/reports@1440.png`, run the review with
  `REFERENCE_DIR` set, and read in `critique-feedback.json` how close the
  rebuild is and what is missing.
- **US-B.** The old screen uses colours and type the new `DESIGN.md`
  replaces on purpose. The review does not fail the rebuild for following
  `DESIGN.md`; it lists each such conflict so I can see the modernisation
  was deliberate.
- **US-C.** The reference shows a customer's data. I keep it in a
  git-ignored directory and point `REFERENCE_DIR` at it.
- **US-D.** I do not use parity. Nothing about my review changes.

## Requirements

### Declaring the references

- **FR-1**: The harness MUST read two more environment variables:
  - `REFERENCE_DIR`: a directory of reference images;
  - `PARITY_THRESHOLD`: the lowest structural score a route may have, a
    whole number from 0 to 100. Read only when `REFERENCE_DIR` is set.
    Default 80.
- **FR-2**: With `REFERENCE_DIR` unset or empty the harness MUST behave as
  it does on the #573 branch: no `parity/` directory, no file removed from
  one that exists, no image or text added to the critic request, the same
  request body, and no new field in `critique-feedback.json` or
  `critique-request.json`.
- **FR-3**: The reference of a route at a breakpoint is the file
  `<REFERENCE_DIR>/<name>@<width>.png`. `<name>` is the route without its
  leading and trailing `/`, each remaining run of characters outside
  `[A-Za-z0-9_]` replaced by `_`, and `root` when that leaves nothing
  (`/` gives `root@1440.png`, `/reports` gives `reports@1440.png`,
  `/admin/users` gives `admin_users@1440.png`). A route and breakpoint with
  no such file has no reference and takes no part in parity.
- **FR-4**: A standalone run MUST stop with a failing artifact that names
  the variable or the file and the remedy, before a browser is launched,
  when:
  1. `REFERENCE_DIR` is not an existing directory, or it is, or lies
     inside, `<OUT_DIR>/parity/` or `<OUT_DIR>/before/`, where the harness
     writes and removes its own images. The real paths are compared, so a
     link or a `..` does not get round it;
  2. `PARITY_THRESHOLD` is not a whole number from 0 to 100;
  3. two routes in `ROUTES` give the same `<name>`, or the same screenshot
     label (`/x/` and `/x-` do);
  4. no route in `ROUTES` has a reference at any breakpoint in
     `BREAKPOINTS`;
  5. a reference that is present cannot be read as a PNG the harness
     supports (FR-7).
  A run stopped here MUST NOT have removed any file from `parity/`.
- **FR-5**: A `.png` file in `REFERENCE_DIR` that is the reference of no
  configured route and breakpoint MUST be named in one warning line. It
  does not stop the run.
- **FR-6**: A driver run MUST ignore both variables, say so in one warning
  line of its own, and write the artifact it writes today, with no new
  field. The warning line #573 prints for its variables is not changed.

### The pixel comparison (deterministic, no model)

- **FR-7**: The harness MUST read PNG files itself, with Node's `zlib` and
  no new package: 8-bit RGB and 8-bit RGBA, not interlaced, with all five
  scanline filters. Any other PNG (16-bit, palette, greyscale, interlaced)
  and any file that is not a PNG is refused with a message that names the
  file, what was found, and the remedy (save it as an 8-bit RGB or RGBA
  PNG without interlacing). So is a PNG that:
  - is damaged: the checksum of a chunk does not match;
  - would need a guess: a second `IHDR`, a compression or filter method
    other than 0, an unknown critical chunk, or a transparent colour key
    (`tRNS`), which the harness does not apply (the remedy there is RGBA,
    or no transparency);
  - has more than 67,108,864 (2^26) pixels, width × height. A
    3840-pixel-wide page 16384 pixels tall fits; the remedy is to capture
    it at the breakpoint width;
  - holds more image data than its header needs. Decompression MUST stop at
    the size the header gives, so a small file cannot make the harness
    allocate without a bound.
- **FR-8**: After every route has passed the a11y and anti-slop gates and
  its screenshots are taken, the harness MUST compare each screenshot that
  has a reference with it, pixel by pixel from the top-left corner:
  - two pixels match when no channel (red, green, blue, alpha) differs by
    more than the pixel tolerance, a fixed 16 of 255;
  - the compared area is as wide as the wider image and as tall as the
    taller one; a pixel that only one image has does not match;
  - the pixel score is 100 × matching pixels ÷ pixels of the compared
    area, rounded to two decimals. 100 is identical within the tolerance;
    0 is no pixel in common.
  Images of different sizes are compared by this rule and reported
  (`sizeMismatch`, both sizes). They are never resampled, and are an error
  only when the compared area is past FR-7's limit of pixels: the run then
  fails, naming both files and the area. A run that fails a gate
  compares nothing.
- **FR-9**: For each comparison the harness MUST write a diff image
  `<OUT_DIR>/parity/<label>.diff.png`, where `<label>` is the label of the
  screenshot, of the size of the compared area: a pixel that does not match
  is magenta (`#ff00ff`); a pixel that matches is the screenshot's pixel
  lightened. The diff image MUST NOT contain a pixel taken from the
  reference.
- **FR-10**: A run with parity on MUST remove the diff images an earlier run
  left in `<OUT_DIR>/parity/`, once its configuration is accepted (FR-4) and
  before a browser is launched, so none is ever read as this run's. It
  removes only files under the names the harness gives
  (`<label>.diff.png`). A run without parity (`REFERENCE_DIR` unset, or a
  driver run) MUST leave the directory as it found it.
- **FR-11**: The pixel score MUST NOT change `passed` or the exit code. It
  is reported in the artifact and shown to the critic as a signal.

### The critic

- **FR-12**: Agent critic: `critique-request.json` MUST carry `parity` with
  the status `pending`, the threshold, the pixel tolerance, and one entry
  per comparison: route, width, the paths of the reference, the screenshot
  and the diff image, the pixel score, both sizes, `sizeMismatch`, and
  `judged`.
- **FR-13**: Vision critic: for each judged comparison the request MUST
  carry the reference image, preceded by a text label that names the
  route, the breakpoint and that it is the reference; and its screenshot,
  labelled as the render. When that screenshot is already sent as the
  after image of a Local consistency pair it is not sent twice: the label
  points to that image.
- **FR-14**: The image budget. Each judged comparison adds exactly one
  image to the call, its reference. Reference images, the screenshots they
  are judged against and #573's before/after pairs are always sent. The
  other screenshots fill what is left of today's limit of six screenshots,
  counted over the distinct screenshots already sent in a pair, and are
  dropped from the end of the capture order first. Diff images are never
  sent.
- **FR-15**: The vision critic MUST be asked, for each judged comparison,
  to score structural parity from 0 to 100 on layout, hierarchy and
  content present, separately from its `DESIGN.md` verdict; to list what
  differs; and, where the reference conflicts with a `DESIGN.md` token
  (colour, type, spacing, radius), to treat the token as right, not lower
  the score for it, and list the conflict. The prompt MUST give the pixel
  score of each judged comparison and say that it is a signal that fonts
  and renderers disturb.
- **FR-16**: The harness MUST accept the critic's parity answer only when
  it is a list with exactly one entry for each route that has a judged
  comparison, each naming that route, a whole-number `structuralScore`
  from 0 to 100, `differences` (a list of non-empty strings) and
  `tokenConflicts` (a list of non-empty strings). Any other answer fails
  the run and parity is recorded `unjudged`.

### The artifact and the verdict

- **FR-17**: When `REFERENCE_DIR` is set, every `critique-feedback.json` a
  standalone run writes after the comparison step MUST carry `parity`:
  `status` (`checked` or `unjudged`), `reason`, `threshold`,
  `pixelTolerance`, `comparisons` (as in FR-12) and `scores` (as in FR-16;
  empty unless `checked`). `unjudged` means the comparisons were made and
  no critic scored them (no API key, a failed call, an answer that could
  not be parsed, an answer refused under FR-16).
- **FR-18**: `passed` MUST be false when a route's structural score is
  below the threshold, and when the status is `unjudged`. A token conflict
  does not change `passed`. The a11y gate, the anti-slop rubric, the
  `DESIGN.md` verdict and Local consistency apply as they do without
  parity.
- **FR-19**: For each route below the threshold, every difference the
  critic listed MUST also appear in `actionableFixes`, with the route, its
  score and the threshold; a route below the threshold with no difference
  listed gets one entry that says so. Token conflicts and the differences
  of a route at or above the threshold appear only under `parity`.
- **FR-20**: `parity` MUST NOT appear beside driver criteria. The driver
  (`scripts/auto-build-loop.sh`) is not changed.

### The skill, the agent and the docs

- **FR-21**: `shared/skills/visual-review/SKILL.md` MUST describe parity
  mode: when to use it, how references are named and declared, the pixel
  score and what it means, that it is a signal and not a gate, the
  structural score and the threshold, the tokens-win rule, the `unjudged`
  rule, and that the a11y gate and anti-slop flags still apply. The loop
  diagram and the exit criteria MUST name it. It MUST state the cost: the
  agent critic adds no spend; the runner critic makes one paid vision call
  per iteration as today and parity adds one reference image per route
  with a reference to each call, under the iteration cap of 3.
- **FR-22**: The skill and `shared/templates/ui-harness/PROJECT.md` MUST
  say that references are committed to the project repository by default
  (`design/reference/`); that a confidential reference belongs in a
  git-ignored directory or outside the repository, with `REFERENCE_DIR`
  pointing at it; that either critic sends the reference image to the
  model provider; and that the diff images hold no reference pixels.
- **FR-23**: The `visual-reviewer` agent MUST apply parity as the agent
  critic: run the harness with `REFERENCE_DIR`, read each judged
  comparison's reference and screenshot (and its diff image when useful),
  score structure, apply the threshold and the tokens-win rule, and report
  parity in its output table.
- **FR-24**: `shared/templates/ui-harness/PROJECT.md` MUST document the two
  variables, the file naming, `parity/`, the PNG formats accepted and
  `src/parity.ts`. `shared/templates/ui-harness/DESIGN.md` MUST say that
  where a reference image and these tokens disagree, the tokens win.
  `docs/auto-build.md` MUST say that the driver-owned visual gate does not
  run parity.

## Key Entities

- **Reference image**: `<REFERENCE_DIR>/<name>@<width>.png`. Owned by the
  project. Read, never written.
- **Comparison**: route, width, reference path, screenshot path, diff
  path, pixel score, both sizes, `sizeMismatch`, `judged`.
- **Parity score**: route, `structuralScore`, `differences`,
  `tokenConflicts`. Written only by a critic's accepted answer.
- **`parity`**: the field in `critique-feedback.json` and
  `critique-request.json`, beside `localConsistency`.
- **`<OUT_DIR>/parity/`**: the diff images, beside `before/`.

## Constraints

- No new package in `harness/package.json`. The suite's fixtures use stub
  `node_modules` and run offline; a real dependency would need a network
  install there.
- No paid model call and no real browser in tests. PNG fixtures are a few
  pixels, generated; never a screenshot of a product.
- The driver and its visual gate are not changed. Its gate reads
  `critique-feedback.json` under a closed list of top-level keys, so a
  driver run's artifact must not gain one (FR-6, FR-20).
- Nothing of #573 is renamed: `CHANGED_ROUTES`, `BASE_URL`, `PHASE_SCOPE`,
  `localConsistency`, `before/`, their messages and their tests stay.
- The 186 assertions `tests/test-ui-harness.sh` has on this branch pass
  unchanged.
- The `description` of the skill and of the agent stay as they are: both
  are copied into generated tables.

## Out of scope

- Parity in the driver-owned visual gate, and parity criteria in a
  verification spec.
- SSIM, anti-aliasing detection, resampling a reference to the screenshot's
  size, masks for dynamic regions.
- PNG formats beyond 8-bit RGB and RGBA; JPEG or WebP references.
- Capturing references (from a legacy app or a design tool). The project
  supplies the files.
- A reference for a component or a region. References are whole screens.

## Success Criteria

- **AC-1**: `bash tests/test-ui-harness.sh` passes with new cases for:
  the PNG reader on fixtures written by an independent encoder (all five
  filters, RGB and RGBA) and each refusal of FR-7 (no browser launched);
  the pixel rule of FR-8 (identical, within tolerance, one pixel over,
  different sizes, an area past the limit) and the diff image of FR-9; the names of FR-3; each refusal of FR-4 (no browser
  launched), with a reference directory inside `parity/` or `before/` left
  as it was; FR-5; FR-6; FR-2 (no `parity/`); a comparison end to end (the
  diff file exists, `parity` in the artifact, the request to the stub
  endpoint holds exactly one more image than the same run without
  `REFERENCE_DIR`, the labels and the pixel score are in it); a score
  below the threshold (exit 1, `passed` false, the difference in
  `actionableFixes`); a score at the threshold with a token conflict
  (exit 0, `passed` true, the conflict only under `parity`);
  `PARITY_THRESHOLD` moving the line; an answer refused under FR-16
  (`unjudged`, exit 1); no API key (`unjudged`, `passed` false, the pixel
  scores present); the agent critic's request file (FR-12); a stale
  `parity/` diff image removed and every other file there kept, and
  `parity/` untouched by a run without `REFERENCE_DIR` and by a driver run
  (FR-10); parity and Local consistency on the same
  route (the screenshot sent once); more judged comparisons than the
  six-screenshot limit (every pair sent, no other screenshot).
- **AC-2**: The 186 assertions the suite has on this branch pass
  unchanged.
- **AC-3**: `scripts/generate.sh` leaves `adapters/` unchanged when run on
  the finished branch.
- **AC-4**: `scripts/check-doc-accuracy.sh` is clean, and
  `tests/test-counts.env` and `docs/repo-structure.md` give the same count
  for `test-ui-harness.sh`.
- **AC-5**: `git diff` of `scripts/auto-build-loop.sh` and
  `shared/templates/ui-harness/harness/package.json` against the branch
  base is empty.

## Decisions taken without the owner

1. **The threshold applies to the critic's structural score, not to the
   pixel score.** The issue asks for a parity threshold in the exit
   criteria, and also says a pixel diff is "too brittle across fonts and
   renderers to use as a gate, so it stays a signal and the critic makes
   the judgment". So the pixel score is computed, written and shown to the
   critic, and never gates (FR-11); the threshold gates the structural
   score (FR-18).
2. **With no critic, parity is `unjudged` and the run does not pass.** As
   #573 does for its pairs. A set `REFERENCE_DIR` is the request for the
   check; a run that dropped it would read as a pass.
3. **Pixel diff with a tolerance, not SSIM, and no new dependency.** The
   issue allows either. The harness reads and writes PNG with Node's
   `zlib`: about 150 lines, against two packages (`pngjs`, `pixelmatch`)
   that the offline suite could not install. The price is FR-7's limit to
   8-bit RGB and RGBA, which is what Playwright, browsers and design tools
   export; anything else is refused with the remedy.
4. **Different sizes are compared from the top-left and reported.**
   Full-page screenshots rarely have the height of a reference. Refusing
   would make parity unusable; resampling would make the score depend on a
   filter. The part only one image has counts as not matching.
5. **Standalone runs only.** As #573 decided for its item: the driver's
   visual gate answers frozen criteria and reads a closed artifact. Parity
   there would change the driver and its contract. `parity` never meets
   driver criteria.
6. **The critic scores one comparison per route**, the widest breakpoint
   with a reference. The issue prices parity at "a reference image" per
   call; structure is judged best at the widest render. Every comparison
   still gets its pixel score and diff image.
7. **The default threshold is 80, the tolerance is a fixed 16 of 255.**
   The threshold is the operator's to move (`PARITY_THRESHOLD`). The
   tolerance only shapes a signal, so it is a named constant, written into
   the artifact beside the scores it produced.
8. **`REFERENCE_DIR` is one directory with a naming rule**, as the issue's
   example `design/reference/<route>@1440.png` suggests, not a list of
   route-to-file pairs. It can be any path, which is what supports a
   git-ignored location.
9. **Every pair is always sent.** As #573: with more judged comparisons
   than the limit, the pairs go and no other screenshot does. A route
   without its reference in the call would be `unjudged` and fail.
