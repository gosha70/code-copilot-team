# Origin alignment check — docs-site-gate

Checked 2026-12-24 (UTC time in the file name) by the orchestrating session
of the batch (not by the owner), after the code review of the built branch.
It replaces the earlier record of the day, which went stale when the review
fixes (commit c33cd1e) changed spec.md and plan.md.

Origin: https://github.com/gosha70/code-copilot-team/issues/629, "### 5."
(no comments), and the owner's standing instruction of 2026-12-23.

Origin claim:
> A feature's `test.command` rarely includes the docs site build, which reads
> link syntax inside code spans. `site/build-content.mjs` treats link syntax
> inside a code span as a link, which Markdown does not; and nothing in the
> driver's gates runs that step. Expected: the content step skips code spans
> (and fenced blocks, if it does not already), and
> `scripts/check-doc-accuracy.sh`, which most `test.command`s already run,
> includes the content step, since it needs only `node`.

Working claim:
> The content step leaves link targets and image sources inside code spans
> and fenced blocks as written and stages every published document exactly as
> before; the docs gate runs the content step in both of its modes, with a
> printed skip when node is missing or older than 16 on a developer's machine
> and an error in CI.

Mismatches:
  - none for item 5. The issue's other items are outside this bundle, as the
    issue allows ("each can be fixed on its own"), so the pull request closes
    no issue.

Verdict: aligned
Confidence: high

What changed since the last record: how exactly the content step decides
that a line is code. The code reviewer found two shapes in which a fenced
block was taken to run too far and a real dead link after it went
unreported, which is the opposite of what the issue wants. FR-2 and FR-3
now say when a fence closes and what a code span may not cross, SC-3 names
the shapes, the known limits name what is still open, and plan.md no longer
says that the site build would catch a skipped link. What the issue asks
is unchanged: the step skips code, and the docs gate runs the step.

The verdict stands.
