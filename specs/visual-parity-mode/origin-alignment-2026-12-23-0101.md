# Origin alignment check — visual-parity-mode

Checked 2026-12-23, at the phase 1 gate of the build, by the orchestrating
session of the batch (not by the owner). It replaces the record of 01:00,
which went stale when the review-fix session of phase 1 edited plan.md in
commit e5e3673.

Origin: issue #572, "visual-review parity mode — score rendered UI against
reference screenshots" (read in full; it has no comments).

Origin claim:
> Add an optional parity mode to the visual-review harness. Accept reference
> images per route and breakpoint (e.g. design/reference/<route>@1440.png),
> declared in the harness config. Deterministic pre-check: a perceptual diff
> (SSIM or pixel-diff with tolerance) between the screenshot and the
> reference at each breakpoint, written into critique-feedback.json as a
> score with a diff image. Critic: score structural parity (layout,
> hierarchy, content present), separately from the DESIGN.md rubric. Where
> the reference conflicts with DESIGN.md tokens, the tokens win and the
> conflict is reported. Exit criteria add a parity threshold. The a11y gate
> and anti-slop flags still apply. A pixel diff is too brittle to use as a
> gate, so it stays a signal and the critic makes the judgment. Parity adds
> a reference image to each paid vision call and must run under the loop's
> existing hard iteration cap. Reference images may be confidential:
> document that they are committed to the project repo, and support a
> gitignored location. Off unless references are configured. spec_mode full.

Working claim:
> The spec adds `REFERENCE_DIR` (references named `<route>@<width>.png`) and
> `PARITY_THRESHOLD`. The harness compares every screenshot that has a
> reference with it by a pixel diff with a tolerance, and writes a 0 to 100
> pixel score and a diff image per breakpoint under `parity` in
> `critique-feedback.json`. The critic scores structural parity per route
> from 0 to 100, separately from its DESIGN.md verdict, and lists token
> conflicts, which never lower the score or fail the run. A structural
> score below the threshold fails; the pixel score never gates; with no
> critic parity is `unjudged` and the run does not pass. The a11y gate, the
> anti-slop rubric and Local consistency are unchanged. One reference image
> per route is added to each vision call. The docs state the cost, that
> references are committed by default, and the git-ignored location. With
> `REFERENCE_DIR` unset nothing changes.

Mismatches:
  - The threshold applies to the critic's structural score and not to the
    pixel score. The issue asks for both a threshold and a pixel diff that
    stays a signal; this is the reading that keeps both. Decision 1 in
    spec.md.
  - Pixel diff with a tolerance, not SSIM, read with Node's zlib and limited
    to 8-bit RGB and RGBA PNG. The issue allows either method. Decision 3.
  - Parity is not run in the driver-owned visual gate. The issue names that
    gate only "if parity is used there". Decision 5.
  - The critic scores one comparison per route, the widest breakpoint with a
    reference; every breakpoint still gets its pixel score and diff image.
    Decision 6.

Verdict: aligned
Confidence: high

What changed since the last record: one sentence in plan.md. The pixel
score formula now says the score is held at 99.99 when any pixel does not
match and at 0.01 when any pixel matches, so rounding cannot turn "almost
identical" into 100 or "almost nothing" into 0. That keeps the meaning FR-8
gives 100 and 0; spec.md is unchanged, and so is the working claim above.
A build session is not meant to edit plan.md; the edit is kept because it
only records what the code does and FR-8 requires, and it is named in the
pull request.

Checked by re-reading issue #572 against spec.md and the changed plan.md.
