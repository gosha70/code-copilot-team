---
spec_mode: lightweight
feature_id: release-map-generator
risk_category: docs
justification: |
  A docs generator with no runtime behaviour; issue #576 names the mode.
status: approved
date: 2026-12-22
issue: https://github.com/gosha70/code-copilot-team/issues/576
origin:
  issue: https://github.com/gosha70/code-copilot-team/issues/576
  transcripts:
    - specs/release-map-generator/origin/2026-12-22-issue-576.md
  origin_claim: |
    Generate the data-bearing parts of the release map: a generator (e.g.
    `scripts/generate-release-map.sh <version>`) that reads `catalog.yaml`
    (features, maturity, adapter support), the version's `CHANGELOG.md`
    section, and the upgrade notes, and writes
    `docs/visual/cct-<version>-release-map.html`. The hand-written narrative
    lives in a small source file per release and is merged in. Design and
    layout come from one template, so every release looks the same. A
    `--check` mode in CI, the same as the README drift guard, fails when the
    page is stale against its sources. Optional: call it from
    `scripts/prepare-release.sh`. Keep the offline system-font fallback, and
    consider dropping web fonts so the page stays a single offline file. The
    existing 2.1.0 page can stay as is, or be regenerated as the first test
    case.
---

# Plan: generate the release map page (#576)

Approved under the owner's standing instruction of 2026-12-22 for this batch
(plan and implement without a human in the loop; the owner reviews the PR).

## Files

| File | What it is | Requirement |
|---|---|---|
| `scripts/generate-release-map.sh` | The entry: reads the mode, resolves the four inputs and the output directory (FR-13), calls the library. Thin, like `scripts/generate-config-reference.sh`. | FR-1, FR-13 |
| `scripts/lib/release_map.py` | Reads the notes, the CHANGELOG section and the catalog; renders the page from the template; compares for `--check`. | FR-2..FR-11 |
| `scripts/release-map/template.html` | The page: head, CSS, header, tab bar, board, script. Named placeholders for what the library fills. | FR-8, look |
| `tests/test-release-map.sh` | The suite, in the shape of `tests/test-readme-inserts.sh`. | Done when |
| `tests/fixtures/release-map/` | A complete fixture release 9.9.0: `CHANGELOG.md`, `catalog.yaml`, `notes/9.9.0.md`, and the expected `cct-9.9.0-release-map.html`. A second notes file with `frozen: true` if the frozen cases need one. | decision 2 |
| `.github/workflows/sync-check.yml` | Two steps after "README insert tests": the check, then the suite. | FR-12 |
| `scripts/check-doc-accuracy.sh` | A block after the llms.txt one, same form. | FR-12 |
| `docs/releasing.md` | Step 1 gains the notes file and the command; step 5 says to finish the notes, regenerate, then set `frozen: true`. The notes format is described here, with the fixture named as the worked example. | Done when |
| `CHANGELOG.md` | One entry under `[Unreleased]`, `### Added`. | Done when |

No file under `docs/visual/` changes. `scripts/release-map/notes/` is not
created: git holds no empty directory, and a missing one is "no release in
preparation", not an error.

## How the library is put together

Three readers, one renderer, one comparer. Each reader returns plain data and
raises one error type that carries the file and the rule (FR-2); the entry
turns it into the message and exit 1.

- `read_notes(path)` → frontmatter dict, and an ordered list of tabs, each
  with an introduction and its boxes.
- `read_changelog(path, version)` → summary, the counts in order, the
  highlights, the upgrade introduction and steps. A bullet is its `- ` line
  and the indented lines after it, joined by spaces.
- `read_catalog(path)` → `cct_features.parse_minimal_yaml(path)`; the tools
  are the keys of the features' `adapters`, in first-seen order.
- `render(template, notes, changelog, catalog, repo_url)` → the page as a
  string. The HTML is written here, complete. The template's script only
  shows a tab, shows a box's detail in the panel, copies a command and follows
  the URL fragment; it builds no content. A box is a button that names its
  detail element; the detail elements are in the page, hidden. This keeps
  source text out of script strings, so escaping is HTML escaping and nothing
  else (FR-7).
- One function turns the Markdown subset into HTML, block by block, and is
  used for the notes and the CHANGELOG alike.
- `check(...)`: for each notes file, in version order: frozen → the page must
  exist; otherwise render and compare bytes.

Tab ids are fixed strings in the library, one per name in FR-6's list. Box ids
are the tab id and a position, so they are unique and stable.

The template's placeholders are few and named (title, header text, tab bar,
views). A placeholder the library does not fill, or a value with no
placeholder, is an error: a template edit cannot drop a part in silence.

Writing goes to a temporary file in the output directory, then a rename, so a
failed run leaves the old page (FR-2).

## What the template takes from the 2.2.0 page

Lines 13 to 319 of `docs/visual/cct-2.2.0-release-map.html` are its CSS;
lines 322 to 374 its header, tab bar and board; from line 874 on, the script
for the panel, selection, tabs, Copy and the fragment (`showPanel`, `select`,
`showTab`, `onSelect`, `fromHash`). Take those, changed to read the detail
from the page instead of building it. Leave out
the three font `<link>` lines, the status pills, the upgrade filter and the
two `localStorage` checklists. Keep every `font-family` stack as it is: the
named fonts are used where installed, the system ones otherwise.

## Tests

One bash suite, no network, no writes outside its temporary directory.

- **The fixture.** `--check` with the three inputs and the output directory
  set to the fixture passes. Then, on a copy: an added catalog feature, a
  changed highlight, a changed notes box and a hand-edited page each fail,
  and the message names the page. A missing page fails. With `frozen: true`
  the changed catalog passes, a missing page still fails, and writing is
  refused.
- **Real data.** A page for 2.2.0 from the repository's `CHANGELOG.md` and
  `shared/features/catalog.yaml`, with the fixture's notes copied as
  `2.2.0.md` (its `version` set to match), into a temporary directory:
  the counts are 13 Added, 4 Security, 12 Changed and 12 Fixed; 10 highlight
  boxes; 12 upgrade steps; as many matrix rows as `scripts/cct features
  --json` lists. The 2.2.0 numbers are the ones the hand-built page prints,
  and a released section does not change.
- **The page.** None of FR-8's constructs. Every box names a detail that
  exists; ids are unique; each tab has its view. Two runs give the same
  bytes. `python3 -c` with `html.parser` reads it to the end without an
  unclosed `section`, `table`, `ul` or `button`.
- **Escaping.** The fixture's notes, CHANGELOG and catalog each carry text
  with `<script>`, `&` and `"`; the page has them escaped and has no
  `<script>` beyond the template's one.
- **Refusals.** Unknown `##` in the notes; `version` that is not the file's
  name; no `## [<version>]` section; a highlight without a bold lead; an
  input override without the output directory. Each exits as the spec says,
  names the file, and leaves no page.
- **The two hand-built pages** are byte for byte what `git` has after every
  command the suite ran against the real tree.
- **The gate** (phase 2): `scripts/check-doc-accuracy.sh --counts-only` with
  the overrides pointing at a stale copy of the fixture prints a DRIFT line
  for the release maps.

The suite ends with the PASS and FAIL totals and exits 1 on any failure, as
the others do. It is not pinned in `tests/test-counts.env`; neither is
`tests/test-readme-inserts.sh`.

## test.command

`check-doc-accuracy.sh --counts-only` (the gate this feature edits),
`tests/test-doc-gates.sh` (the tests of that gate), `validate-workflows.sh`
(the workflow this feature edits), `validate-spec.sh` for this bundle, and
`tests/test-release-map.sh` once it exists. The link check is left out: it
needs the network, and no link under `docs/` is added that it reads
(`docs/releasing.md` gains repository paths only).

`tests/test-shared-structure.sh` is left out. It takes about ten minutes and
an install into a throwaway home, and what it guards here is one rule: the
CCT home guard scans every tracked file except Markdown, `tests/` and
`docs/visual/*.html` for a spelling of the user home. The fixture is under
`tests/`, the notes are Markdown, and generated pages are under
`docs/visual/`. That leaves the generator, the library and the template,
which have no reason to name the user home and must not.

## Risks

- **How the page looks cannot be asserted by a shell test.** The suite
  proves structure, escaping and bytes. The final review opens
  `tests/fixtures/release-map/cct-9.9.0-release-map.html` in a browser,
  offline, beside the 2.2.0 page: tabs, a box's detail, Copy, the matrix on a
  narrow window.
- **The CHANGELOG is prose written by many pull requests.** A bullet shape
  the reader does not know stops the generator, but only for a release in
  preparation, and the message names the line.
- **A frozen page is no longer compared**, so a hand edit to it passes. That
  is what both hand-built pages are today.
- **The fixture page must be regenerated when the template changes.** The
  suite's header gives the command.
- **`#<number>` inside a code span or a fenced block must stay text.** Code
  is taken out before links are made.
