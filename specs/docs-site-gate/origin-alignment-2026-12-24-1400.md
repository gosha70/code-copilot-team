# Origin alignment check — docs-site-gate

Checked 2026-12-24 by the planning agent (not by the owner).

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
