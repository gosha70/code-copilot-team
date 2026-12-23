---
feature_id: release-map-generator
spec_mode: lightweight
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

# Spec: generate the release map page (#576)

## Problem

A release map is built by hand for each release: 965 lines for 2.1.0 and 992
for 2.2.0, about 600 of them CSS and rendering script. Its facts are copied
by hand from two files that keep changing while the page is drafted. The
2.2.0 page was changed again when a fix merged during its draft (35fe823),
and it types the same counts ("13 Added, 4 Security, 12 Changed and 12
Fixed", "10 highlights and 12 upgrade notes") in two places.

## What is derived and what is written

| Part of the page | Source |
|---|---|
| Counts per kind of entry | the `## [<version>]` section of `CHANGELOG.md` |
| Highlights | `### Highlights` in that section |
| Upgrade steps | `### Upgrade notes` in that section |
| Tool support: totals per tool, the feature matrix, each feature's detail | `shared/features/catalog.yaml` |
| How it was released, who does what, a first session, old and new commands, what comes next | the release's notes file |
| Layout, CSS, script | one template |

## Requirements

- **FR-1 The command.** `scripts/generate-release-map.sh <version>` writes
  `docs/visual/cct-<version>-release-map.html`. `scripts/generate-release-map.sh
  --check` writes nothing, and exits 1 when a page it checks is missing or
  differs from what the sources give now, naming the page and the command
  that rewrites it. Anything else is a usage error, exit 2.
- **FR-2 Sources, or nothing.** A page is made from four files: the template,
  `scripts/release-map/notes/<version>.md`, the `## [<version>]` section of
  `CHANGELOG.md`, and `shared/features/catalog.yaml`. If one is missing,
  unreadable, empty of what it must hold, or breaks a rule below, the command
  exits 1, names the file and the rule, and leaves the page on disk as it
  was.
- **FR-3 What's new.** The tab shows the section's summary (its text before
  the first `###`), one count for each `###` group other than Highlights and
  Upgrade notes, in the section's order, and one box per highlight. An entry
  is a top-level `- ` bullet. A highlight's title is its bold lead; its
  detail is the bullet's whole text.
- **FR-4 Upgrade.** The tab shows one step per bullet of the `###` group whose
  name ends in "upgrade notes" (any case), in order, with any text before the
  first bullet as its introduction. A highlight or upgrade bullet with no bold
  lead is an error under FR-2. A section with no such group gives a page
  without that part.
- **FR-5 Tool support.** For each tool, in the catalog's order: how many
  features it enforces and how many it delivers as advice. Then one row per
  feature, in the catalog's order: title, maturity, `since`, and its support
  on each tool. A feature's detail gives its `problem`, its support per tool
  and a link to its `guide`. A feature whose `since` is `v<version>` or
  `unreleased` is marked as new.
- **FR-6 The notes file.** `scripts/release-map/notes/<version>.md` has a
  frontmatter of plain `key: value` lines (`version`, which must equal the
  file's name; `previous`; `released`, empty while the release is in
  preparation; `frozen`) and `##` sections from a fixed list: Release status,
  What's new, Who does what, First session, Upgrade, Commands, Tool support,
  What comes next. The tabs come in that order. A section's text before its
  first `###` introduces the tab. Each `###` is a box: its heading is the
  title, its first paragraph the line under the title, the rest its detail.
  Under What's new, Upgrade and Tool support the introduction is shown above
  the derived content and the boxes after it. A tab with nothing to show is
  left out. A `##` heading outside the list is an error under FR-2.
- **FR-7 The text is a subset of Markdown.** In the notes and in the
  CHANGELOG section: paragraphs, one level of `- ` bullets, fenced code
  blocks (shown with a Copy button), pipe tables, `` `code` ``, `**bold**`,
  `[text](target)`, and `#<number>` as a link to that issue. A link target
  with no scheme is a path in the repository and points at it on GitHub at
  the tag `v<version>`, as a feature's guide does. Everything else is shown
  as written. All text is HTML-escaped; no HTML from a source reaches the
  page as markup.
- **FR-8 One file, offline.** The page holds its CSS and script. It has no
  stylesheet link, no script source, no `@import` and no `url()` that names
  a host, so opening it makes no request to another machine. The Google
  Fonts links of the hand-built pages are gone; the font stacks keep their
  system fallbacks. The only other file is `cct-logo.png` beside it, as now.
  Links a reader clicks go to GitHub.
- **FR-9 Same sources, same bytes.** The page holds no date, time, host name
  or absolute path that the sources do not hold.
- **FR-10 A frozen release.** With `frozen: true` in its notes, a release's
  page is a record: `--check` requires that it exists and does not compare
  it, and the command refuses to write it, naming the flag. `--check` prints
  how many pages it compared and how many are frozen, so a run that compared
  none says so.
- **FR-11 The hand-built pages.** `cct-2.1.0-release-map.html` and
  `cct-2.2.0-release-map.html` have no notes file. The command never writes a
  page without one, and `--check` does not read them.
- **FR-12 Where the check runs.** `--check` runs on every pull request in
  `.github/workflows/sync-check.yml`, beside the README check, with the
  generator's tests; and in `scripts/check-doc-accuracy.sh`, which the release
  readiness check runs.
- **FR-13 Tests can point it elsewhere.** `CCT_RELEASE_MAP_NOTES_DIR`,
  `CCT_RELEASE_MAP_CHANGELOG` and `CCT_RELEASE_MAP_CATALOG` replace the three
  inputs, and `CCT_RELEASE_MAP_OUT_DIR` the directory of the pages. With an
  input replaced and the output directory not, the command refuses to write
  (exit 2): a fixture must not overwrite a real page.

## Constraints

- python3 standard library and bash only. No new dependency, no Markdown or
  YAML package. The catalog is read with `cct_features.parse_minimal_yaml`,
  the reader `generate-feature-index.sh` uses, for the reason given in
  `scripts/lib/feature_index_rows.py`.
- The repository's address comes from `package.json` (`repository.url`).
- The look is the 2.2.0 page's: its header, tab bar, boxes with a detail
  panel, command blocks with Copy, and the tool matrix. The template takes
  its CSS from that page.
- Nothing under `docs/` gains a `.md` file: every guide there must be in the
  Learn registry, and a notes file is not a guide.

## Decisions taken without the owner

1. **The first generated page is the next release's. The two hand-built
   pages stay as they are (FR-11).** The 2.2.0 page's highlights and upgrade
   steps are not the CHANGELOG's: nine boxes with commands and per-harness
   detail against ten bullets, thirteen steps with an audience filter against
   twelve notes. Regenerating it would either lose that text or need a notes
   file that carries some 300 lines of HTML inside script, which is the
   hand-built copy again. A released page also shows the catalog as it was at
   its tag. The issue allows this ("can stay as is").
2. **The generator is proved on real data by a test, and `--check` guards a
   fixture page.** No release is in preparation, so there is no real page to
   generate yet. A test generates a page for 2.2.0 from the real CHANGELOG
   and catalog into a temporary directory and compares its counts with the
   ones the hand-built page states. A complete fixture release, with its
   expected page committed, is what the suite's `--check` guards, so a change
   to the template shows as a page diff in review.
3. **Notes live in `scripts/release-map/notes/`, not `docs/visual/release-notes/`**
   (the issue's example). `scripts/check-doc-accuracy.sh` fails any `.md`
   under `docs/` that the Learn registry does not list.
4. **A release is frozen by a flag (FR-10).** After the tag the catalog moves
   on, and a check against it would fail the first time a feature is added.
   The flag is set when the page is finished after the tag.
5. **Highlights and upgrade steps are shown in the CHANGELOG's words.** A
   release that wants more adds boxes in its notes under the same tab.
6. **`scripts/prepare-release.sh` does not call it.** The release workflow
   runs that script at the tag, and `docs/releasing.md` finishes the map
   after the tag; a stale page must not stop a tagged release from being
   published. The check already runs on every pull request and in the
   readiness check.
7. **Web fonts are dropped, not self-hosted.** The logo stays a file beside
   the page, as it is for both hand-built pages.

## Not included

- Any change to the two hand-built pages or to `docs/visual/cct-field-guide.html`.
- The hand-built pages' status pills in the header, the audience filter on
  the upgrade tab, and the checklists saved in the browser.
- A notes file for a real release. The next release writes the first one.
- A page for `[Unreleased]`.

## Done when

- `bash tests/test-release-map.sh` passes, and in it: the fixture page is
  current; a changed catalog, a changed CHANGELOG section, a changed notes
  file and a hand-edited page each fail `--check` by name; a frozen release
  does not; a page from the real `[2.2.0]` section shows 13 Added, 4
  Security, 12 Changed, 12 Fixed, 10 highlights and 12 upgrade steps, and one
  matrix row per feature of the real catalog; the page has none of the
  constructs FR-8 forbids; text with `<`, `&` and `"` in each source arrives
  escaped.
- `bash scripts/check-doc-accuracy.sh --counts-only` reports the release maps,
  and fails on a stale one.
- `sync-check.yml` runs the check and the suite.
- `docs/releasing.md` tells the release's author how to write the notes, run
  the command and freeze the page, and the CHANGELOG has the entry.
