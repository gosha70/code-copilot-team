# Tasks: generate the release map page (#576)

<!-- Two phases. Each leaves test.command passing. -->

## US1: a release map is generated from its sources and checked against them

| # | Task | File(s) | Done |
|---|------|---------|------|
| 1 | The template: head, CSS, header, tab bar, board and script from the 2.2.0 page as plan.md says; no font links, no pills, no filter, no `localStorage`; named placeholders (FR-8) | `scripts/release-map/template.html` | [ ] |
| 2 | The library: `read_notes`, `read_changelog`, `read_catalog`, the Markdown subset, `render`, `check`; one error type that names the file and the rule (FR-2..FR-11) | `scripts/lib/release_map.py` | [ ] |
| 3 | The entry: `<version>` writes through a temporary file, `--check`, usage exit 2, the four `CCT_RELEASE_MAP_*` overrides and the refusal to write with an input replaced and the output not (FR-1, FR-13). Executable. | `scripts/generate-release-map.sh` | [ ] |
| 4 | The fixture release 9.9.0: a CHANGELOG with a summary, Highlights, Upgrade notes with an introduction, and Added, Changed, Fixed and Security entries; a catalog of three features on three tools, one `since: v9.9.0`; notes with every section of FR-6, a table, a fenced block, a relative link and an issue number; `<script>`, `&` and `"` in each of the three; the expected page, written by the command | `tests/fixtures/release-map/` | [ ] |
| 5 | The suite, every group under "Tests" in plan.md except "The gate" | `tests/test-release-map.sh` | [ ] |

**Checkpoint US1**
- [ ] `bash tests/test-release-map.sh` passes
- [ ] `bash scripts/generate-release-map.sh --check` on the repository exits 0 and says it compared no page
- [ ] `git status --short docs/visual` is empty

## US2: the check runs where the other drift guards run, and the release steps name it

| # | Task | File(s) | Done |
|---|------|---------|------|
| 6 | A block after the llms.txt one: `generate-release-map.sh --check`, `ok` or `fail` in the same form (FR-12) | `scripts/check-doc-accuracy.sh` | [ ] |
| 7 | Two steps after "README insert tests": the check, then the suite, with a comment in the file's own style (FR-12) | `.github/workflows/sync-check.yml` | [ ] |
| 8 | "The gate" test from plan.md | `tests/test-release-map.sh` | [ ] |
| 9 | Step 1: write `scripts/release-map/notes/X.Y.Z.md` and run the command; step 5: finish the notes, run it again, set `frozen: true`. The notes format, with the fixture as the worked example. Every command shown is run once. | `docs/releasing.md` | [ ] |
| 10 | One `### Added` entry under `[Unreleased]` | `CHANGELOG.md` | [ ] |

**Checkpoint US2**
- [ ] `bash scripts/check-doc-accuracy.sh --counts-only` is clean and has a release-map line
- [ ] `bash scripts/validate-workflows.sh` passes
- [ ] `bash tests/test-release-map.sh` and `bash tests/test-doc-gates.sh` pass
