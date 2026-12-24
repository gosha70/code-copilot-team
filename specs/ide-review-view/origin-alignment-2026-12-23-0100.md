# Origin alignment check — ide-review-view

Checked 2026-12-23, at plan approval, before any build.

Origin: issue #532 (`origin/2026-12-23-issue-532.md`, read in full; no
comments), and the batch instruction (`origin/2026-12-23-batch-instruction.md`).

Origin claim:
> "The useful product enhancement is an in-editor review and steering
> surface for CCT cycles." For a run it shows where we are, what changed
> since the last human checkpoint, and what needs a human decision. "Start
> with a focused local review view backed by CCT's existing run artifacts
> and APIs (reuse Harness Studio where it fits). Then add a thin VS Code
> companion extension that identifies the workspace/feature and opens that
> view, the relevant source locations, and existing CCT commands."

Working claim:
> One read-only page in Harness Studio for one auto-build run,
> `/runs/<key>`, drawn from a record the API derives from the run's ledger,
> its spec directory and git: every gate in one of seven states with its
> evidence file, what changed since the last `--resume`, what the run is
> waiting for and the existing commands that answer it, and a route that
> returns the text of a listed evidence file. A committed sample run is
> rendered by the tests. No extension, no new decision path, nothing stored.

Mismatches:
  - The VS Code companion extension, the issue's second step, is not in the
    working spec.
  - MVP acceptance items 1 and 4 say "from the editor"; the view is opened
    in a browser. Item 6's sentence about the extension has nothing to
    apply to yet.
  - Everything else the issue asks of the review view is in the spec:
    ledger as the source of live status, the seven states, a bypass never
    shown as a reviewer pass, links to source artifacts, labelled generated
    text, no new approval path, a sample with a visible failure, local data
    kept local.

Verdict: partial
Confidence: high

The spec delivers the first of the two steps the issue orders, in full, and
not the second. `origin-divergence.md` records why, and the pull request
does not close the issue (`pr.closes` is `"none"`).
