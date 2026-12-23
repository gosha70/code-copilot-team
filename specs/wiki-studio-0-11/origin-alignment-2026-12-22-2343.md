# Origin alignment check — wiki-studio-0-11

Checked 2026-12-22, at plan approval (gate 1), before any build.

Origin: https://github.com/gosha70/code-copilot-team/issues/620 (read in
full with `gh issue view 620 --comments`: open, no assignee, no comments;
snapshot in `origin/2026-12-22-issue-620.md`). Also read in full this
session: `knowledge/wiki-studio-dependency.md`, wiki-studio's CHANGELOG for
0.9.1 to 0.11.0 at tag `v0.11.0`, the PyPI JSON and attestation for 0.11.0,
and `git ls-remote` for the tag.

Origin claim:
> `scripts/wiki-requirements.txt` pins `wiki-studio==0.9.0` by hash, so this
> repository's wiki commands get nothing from wiki-studio 0.10.0 or 0.11.0
> until the pin moves. A bump is one reviewed change, never a version-only
> edit; the procedure is `knowledge/wiki-studio-dependency.md`. Done when the
> lock, the schema copy and every version mention agree on 0.11.0,
> `cct doctor` and the wiki test suites pass, and the contract evidence the
> procedure asks for is recorded.

Working claim:
> One change in two phases. Phase 1 moves the hash lock (version, SHA-256,
> tag and commit, attestation), the version the launcher and doctor demand,
> the two suites' fixtures, and rebuilds the schema copy from the 0.11.0
> package with only the retained launcher hunks, with the delta fixture, the
> fingerprint and POLICY.md. Phase 2 moves every current mention of the
> version (catalogue, `promote-lesson` and its copies, `wiki-first-query`,
> `knowledge/README.md`, `docs/repo-structure.md`), rewords the
> infra-verification example, writes the CHANGELOG upgrade note with what
> changes for users of the wiki commands, and records the contract evidence
> in `evidence.md`. The gate after each phase installs the locked wheel and
> runs the four wiki suites, `wiki lint`, the structure suite (which drives
> doctor through the schema suite) and the generated-copy checks.

Mismatches:
  - none in what is delivered. Three readings of the issue are recorded in
    spec.md under "Decisions taken without the owner": the
    infra-verification example keeps its 0.8.1 version because it is the
    record of an incident, and is reworded so it cannot be read as a current
    pin; the adopted `WIKI_MAINTAINER.md` is the package's text; the new
    verbs are described in the CHANGELOG only.
  - The issue's "To decide in the same change or after it" items are taken
    as "after it", as the task for this batch says: the `--harness-edit`
    question stays with issue #552 and the `[mcp]` extra stays out. The
    issue offers both timings, so this is not a reduction of scope.

Verdict: aligned
Confidence: high
