# Origin alignment check — docs-site-gate

Checked 2026-12-24 (UTC time in the file name) by the orchestrating session
of the batch (not by the owner), after two follow-ups of the external review
(a separate agent, not the owner) of pull request #639. It replaces the
earlier record of the day, which went stale when commit e13933e changed
spec.md and plan.md.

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

What changed since the last record: the docs gate now runs the content step
in a check mode that deletes and writes nothing, because restaging the site
made two gates in one checkout break each other (FR-6, FR-9, decision 4);
and the page title the step removes is the first one outside code, so the
home page has step 1 of its install example again (FR-4, FR-5). What the
issue asks is unchanged: the step skips code, and the docs gate runs it.
The second change alters one line of the published site on purpose, and the
comparison with the old output expects exactly that line.

The verdict stands.
