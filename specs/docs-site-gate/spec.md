---
spec_mode: full
feature_id: docs-site-gate
risk_category: integration
status: approved
date: 2026-12-24
issue: https://github.com/gosha70/code-copilot-team/issues/629
---

# Spec: the docs gate runs the site's content step, which skips code (issue #629, item 5)

A documentation change can pass every local gate and break the docs site on
the pull request. `docs/releasing.md` once showed a Markdown link as a
literal example inside a code span; the site's content step
(`site/build-content.mjs`) read it as a link and failed on a target that does
not exist. Two changes: the content step leaves code alone, and
`scripts/check-doc-accuracy.sh` (below: the gate) runs the content step.

This is item 5 of issue #629 only. The pull request closes no issue.

## User Scenarios

### US1: A broken site link is caught before the pull request (Priority: HIGH)

**Given** a guide with a link to a file that does not exist
**When** I run `bash scripts/check-doc-accuracy.sh`, with or without
`--counts-only`
**Then** the gate fails and names the guide and the target

### US2: A link shown as an example is not a link (Priority: HIGH)

**Given** a guide that shows link syntax inside a code span or a fenced block
**When** the content step stages it
**Then** the example is staged as written and nothing is reported, while every
real link around it is rewritten and checked as before

### US3: A machine without a usable node still gets the rest of the gate (Priority: MEDIUM)

**Given** no `node`, or one older than the content step supports
**When** I run the gate on my machine
**Then** every other check runs, the skipped step is named with its reason,
and the last line says so too; in CI the same situation is an error

## Requirements

### The content step

- **FR-1** A link target or an `<img>` source that lies inside a code span or
  a fenced code block is staged exactly as written: not rewritten, not
  resolved, not counted as unresolved.
- **FR-2** A fenced code block:
  - Opens on a line whose first content, after any block-quote markers,
    indentation and list markers, is a run of three or more backticks or
    three or more tildes. After a backtick run, the rest of the line has no
    backtick.
  - Closes on the first later line that holds only a run of the same
    character, at least as long. Outside a list item that line is indented
    by at most three spaces.
  - Ends unclosed, and is then not a fence, when before a closing line there
    is a line with fewer block-quote markers than the opening line, the end
    of the document or, in a list item, a non-blank line indented less than
    the opening run. A closing line may itself be indented less.
  - Counts as in a list item from the item's first line until an unindented
    line starts a new block, and also when its opening line starts with four
    spaces or a tab.
- **FR-3** A code span:
  - Opens with a run of N backticks and closes with the next run of exactly
    N in the same block. A run with no such partner is ordinary text, and
    the search goes on after it.
  - Outside a span, a backtick after an odd number of backslashes does not
    open one. Inside a span a backslash means nothing.
  - May cross a line break, but not a blank line, a fenced block, the
    opening line of an unclosed fence, a change of block-quote depth, a
    heading's underline, a thematic break, or the start of a heading, list
    item or table row (a line starting with a pipe). In such a table row it
    does not cross an unescaped pipe.
- **FR-4** Everything outside code is treated as today: a real link beside a
  span, a link whose text is a code span, images, anchors, the exit code and
  the wording of the error for a dead link. The page's own H1, which the step
  removes because the site shows the title itself, is the first line that
  starts with `# ` outside code; such a line inside code stays.
- **FR-5** The staged output for every document the repository publishes is
  byte for byte what the content step at commit `3c1c0d8` writes for the same
  documents, except one line of the home page: the first `# ` line of
  `README.md`, a shell comment in its install example, is staged, where the
  old step left an empty line.

### The gate

- **FR-6** The gate runs the content step in every mode, `--counts-only`
  included: the step needs no network and takes about a tenth of a second.
  Success prints an `ok:` line with the number of documents checked. Failure
  prints the step's own output, then one `DRIFT:` line that names the site
  content step; the remaining checks still run and the gate exits 1.
- **FR-7** The step needs `node` 16 or later, read from `node --version`. A
  `node` that is absent, cannot run, or prints no version counts as missing.
  When it is missing or older, and `CI` is unset or empty, the gate prints a
  line with `SKIPPED`, the reason and the version needed, does not count a
  failure, and repeats the skip on its last line, which still starts with
  `check-doc-accuracy: clean` when nothing else failed.
- **FR-8** The same situation with `CI` set to anything non-empty is a
  tooling error: the message names node, and the gate exits 2, as it does
  for a missing `lychee`.
- **FR-9** The gate runs the step with `--check`, which reports what the real
  step reports, except a failure of the writing itself, and deletes and writes
  nothing. Gates started together in one checkout do not disturb each other or
  a site preview.

### Around them

- **FR-10** The `doc-accuracy` workflow sets up node 22 explicitly, as the
  site build does, and also runs when `site/build-content.mjs` or
  `tests/test-doc-gates.sh` changes, because that job runs the tests of both.
- **FR-11** What is written about these scripts is true afterwards: the
  headers of the content step and the gate, the paragraph "What
  `test.command` has to cover" in `docs/auto-build.md`, and an entry under
  `[Unreleased]` in `CHANGELOG.md`. The header of `tests/test-release-map.sh`
  (it says the suite writes nothing outside its temporary directory) stays
  true, because the gate it runs writes nothing.

## Constraints

### What NOT to build

- No Markdown parser and no new dependency: the gate runs where the site's
  packages are not installed.
- No new flag for the gate, and none for the content step but `--check`.
- No change to `scripts/auto-build-loop.sh`, its suite, the auto-build skill,
  or any other item of issue #629.
- No change to which documents are staged, to titles, slugs or the sidebar.
- No file under a `.claude/` directory.

### Known limits, left as they are

- A code block made by indentation alone is not recognised as code; link
  syntax in one is read as a link, as today, and a dead one fails loudly.
- An unclosed fence is not skipped, though Markdown would show the rest of
  the page as code: a wrong skip would hide dead links silently.
- HTML blocks and comments, and table rows that do not start with a pipe, get
  no special treatment when code is found. A stray backtick in one, or a
  fence line inside an HTML comment, can pair with a later one and hide a
  real link between the two.
- Lists are followed by their markers and indentation, not parsed. A fence
  indented by a tab, or several fences left unclosed, can still be paired
  otherwise than Markdown does, and hide a real link.
- Reference-style links, links with a title, and `<a href>` are not rewritten
  or checked today, and still are not.
- The gate's step does not build the site. Page fragments and links between
  built pages are still checked only by the site build in CI.

## Key Entities

- **Content step**: `node build-content.mjs`, run in `site/`; stages the
  documents of the Learn registry and rewrites their links.
- **Gate**: `scripts/check-doc-accuracy.sh`.
- **Staged document**: a file under `site/src/content/docs/`, git-ignored.

## Success Criteria

SC-1 to SC-7 are assertions in `tests/test-doc-gates.sh`.

- **SC-1** With a planted guide that links to a missing file, the gate under
  `--counts-only` exits 1, prints a `DRIFT:` line for the site content step,
  and names the guide and the target.
- **SC-2** With a planted guide that has a dead link inside each of these, the
  gate reports the content step as `ok`, and the staged copy holds each one as
  written: a single-backtick span, a double-backtick span that contains a
  backtick, a span over a line break, a backtick fence, a tilde fence, a fence
  indented in a list item, a fence in a block quote, and a longer fence that
  contains a shorter one. An `<img>` with a `/docs/images/` source in a span
  is staged as written too. A `# ` line in a fence above the guide's H1 stays,
  and the H1 is the title. The staged home page has the first `# ` line of
  `README.md`.
- **SC-3** In a planted guide, a real link to an existing document is
  rewritten in the staged copy in each of these places: beside a code span on
  the same line; with a code span as its text; after an unmatched backtick; in
  the list item, table row and paragraph after one with an unmatched backtick,
  where a later backtick could pair with it; between two escaped backticks;
  after a closed fence; after an unclosed fence inside a block quote, with
  another fence later in the document; after a fence whose closing line, or
  whose closing line and body, are indented less than its opening line; after
  a fence that holds a run indented by four spaces; under a heading's
  underline that follows an unmatched backtick; and on the unindented line
  that ends a list item's fence, with a closing line after it.
- **SC-4** With a `node` that reports version 14 first on `PATH`, and with
  one that cannot run, and `CI` unset: the output has the `SKIPPED` line, the
  last line starts with `check-doc-accuracy: clean` and names the skip, and
  the exit code is 0.
- **SC-5** The same two with `CI=true`: exit 2, and the message names node.
- **SC-6** The gate on the tree as committed prints the `ok:` line of the
  content step under `--counts-only`.
- **SC-7** `git status --porcelain` is the same before and after the gate. In
  six gates started together in one checkout the content step passes, and the
  staged site is byte for byte as it was. With nothing staged, `--check`
  passes and creates nothing. On a planted dead link it fails with the same
  output as the real step.
- **SC-8** `test.command` stages the same tree with the content step of commit
  `3c1c0d8` and with the branch's, and the two outputs differ in exactly the
  one line of the home page that FR-5 names.
- **SC-9** `bash tests/test-release-map.sh`, `bash tests/test-readme-inserts.sh`,
  `bash scripts/validate-workflows.sh` and the full gate pass.

## Decisions taken without the owner

1. **The step runs under `--counts-only`.** That flag exists to skip the
   check that needs `lychee` and the network. Several `test.command`s use it,
   and they are where the issue wants the breakage caught.
2. **A missing or old node is a printed skip locally and an error in CI**,
   not an error everywhere as for `lychee`: `lychee` has a flag to decline
   it, and callers that work today without node keep working.
3. **The minimum is node 16**, the oldest version checked here (16.13.1
   stages all 59 documents), not the 22 the site build needs.
4. **The gate runs the real step in a check mode** (`--check`), changed after
   the external review of the pull request: restaging the site made two gates
   in one checkout break each other. It is the same code CI runs, with only
   the calls that delete and write replaced.
5. **Doubt is resolved toward "not code"** for an unclosed fence, so a
   mistake shows as a failure and not as a hidden dead link.
