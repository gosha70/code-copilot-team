# Releasing

How a release of CCT is cut, and how the `agentic-records` package is released on its own. Both are the owner's steps from the tag on; everything before the tag is a pull request like any other.

## Two releases, two tags

| What | Tag | Published by |
| --- | --- | --- |
| CCT, the harness | `vX.Y.Z` | `.github/workflows/release.yml`, started by the tag |
| `packages/agentic-records` | `agentic-records-vX.Y.Z` | by hand to a GitHub release; `.github/workflows/publish-agentic-records.yml` then uploads its wheel to PyPI |

`release.yml` runs on tags matching `v*.*.*` only, so an `agentic-records-v*` tag never starts it, and `publish-agentic-records.yml` skips every release whose tag is not `agentic-records-v*`. Neither release depends on the other.

## CCT

### 1. The release pull request

Cut a branch from `master` (`git switch -c release/vX.Y.Z --no-track origin/master`) and change what a release changes, plus anything this release must settle, such as a promise an earlier release made for it:

- **The version, in five places.** `package.json` and `package-lock.json` together, with `npm version X.Y.Z --no-git-tag-version --allow-same-version --ignore-scripts` (lock files are not edited by hand); `"version"` in `adapters/pi/package.json` and in `adapters/claude-code/plugin/.claude-plugin/plugin.json`; `PI_CODE_VERSION` in `adapters/pi/bin/pi-code`.
- **The SBOM:** `LC_ALL=en_US.UTF-8 bash scripts/generate-sbom.sh`. The generator needs a UTF-8 locale; without one it writes an empty file.
- **The feature catalog:** every entry with `since: unreleased` in `shared/features/catalog.yaml` gets `since: vX.Y.Z`, then `bash scripts/generate-feature-index.sh`.
- **The install pins:** the clone line and the "Released as" banner in `README.md`, the clone and update lines in `docs/install.md`, and the version in `docs/codespace-tour.md`. Then `bash scripts/generate-readme-inserts.sh` and `bash scripts/generate-llms-txt.sh`.
- **The CHANGELOG:** a `## [X.Y.Z]` section under an empty `## [Unreleased]`, holding a short summary, `### Highlights`, `### Upgrade notes`, and the entries that were under `[Unreleased]`. `scripts/prepare-release.sh` publishes this section as the release notes.
- **The release map:** write `scripts/release-map/notes/X.Y.Z.md` (its format is under [The release map notes](#the-release-map-notes)), then `bash scripts/generate-release-map.sh X.Y.Z`, which writes `docs/visual/cct-X.Y.Z-release-map.html` from the notes, the `## [X.Y.Z]` section and the feature catalog. Run it again after any change to one of the three: `bash scripts/generate-release-map.sh --check` runs on every pull request and in the readiness check, and fails on a page that is behind its sources.

Open the pull request with `scripts/pre-pr-check.sh` first, as for any other. A release pull request closes no issue.

### 2. The readiness check

On the committed tree of the release pull request:

```bash
bash tests/test-release-readiness.sh --version X.Y.Z --require-browser
```

It checks the version carriers, the generators, every CLI surface, the API contract and Studio in a browser, against its own ports and a throwaway store, and ends READY only when every layer ran. Quote its verdict in the pull request. It prints the few manual checks left for a person at the end.

### 3. Review and merge

The external review passes the release pull request's head; the owner adds the `reviewed` label and merges.

### 4. The tag

The owner tags the head the review passed and pushes the tag:

```bash
git fetch origin pull/<release PR>/head
git tag vX.Y.Z <reviewed head commit>
git push origin vX.Y.Z
```

The tag starts `release.yml`. It runs the capability, SBOM and Pi gates, runs `scripts/prepare-release.sh X.Y.Z`, and publishes a GitHub Release named `vX.Y.Z` with the CHANGELOG section as its notes and `SHA256SUMS` and `adapters/pi/sbom.cdx.json` attached. Check it with `gh run list --workflow release.yml` and `gh release view vX.Y.Z`.

### 5. After the tag

- The release map is finished with what actually happened, in a pull request: in `scripts/release-map/notes/X.Y.Z.md`, the Release status section gets the merge, the tag's commit, the workflow run and the published release, and `released:` the release's date. Run `bash scripts/generate-release-map.sh X.Y.Z` again, then set `frozen: true`. From then on the page is a record: the catalog moves on after the tag, so `--check` only requires that the page exists, and the command refuses to write it again.
- Anything an earlier release promised for this one is either done or moved, in the CHANGELOG and wherever the code says it.

### The release map notes

`scripts/release-map/notes/X.Y.Z.md` holds what the sources cannot give: how the release went, who does what, a first session, the old and new commands, what comes next. `tests/fixtures/release-map/notes/9.9.0.md` is a complete worked example, and `tests/fixtures/release-map/cct-9.9.0-release-map.html` the page made from it. The 2.1.0 and 2.2.0 maps were built by hand and have no notes file; the command never writes a page without one.

It starts with plain `key: value` lines between `---` lines, every key present:

| Key | Value |
| --- | --- |
| `version` | `X.Y.Z`, the file's own name |
| `previous` | the release this one upgrades from, shown as "Upgrade from …" |
| `released` | empty while the release is in preparation, then its date |
| `frozen` | `false`, then `true` once the page is finished after the tag |

Then `##` sections, each one tab, in this order, any left out: Release status, What's new, Who does what, First session, Upgrade, Commands, Tool support, What comes next. Any other `##` heading stops the command. A section's text before its first `###` introduces the tab. Each `###` is a box: its heading is the title, its first paragraph the line under the title, the rest the detail shown when the box is selected.

Three tabs are filled from the sources, and their notes sections only add to them: What's new shows the CHANGELOG section's summary, a count per `###` group and a box per highlight; Upgrade shows a step per upgrade note; Tool support shows the feature catalog's totals per tool and its matrix. Their introduction comes above that content and their boxes after it. Each highlight and upgrade note needs a bold lead (`- **Title.** detail`). The section has at most one `### Highlights` group and one upgrade notes group; a second of either stops the command.

The text, in the notes and in the CHANGELOG section, is a small part of Markdown: paragraphs, one level of `- ` bullets, fenced code blocks (shown with a Copy button), pipe tables with a separator row, `` `code` ``, `**bold**`, links (the text in square brackets, then the target in parentheses), and `#123` as a link to that issue. A target with no scheme is a path in the repository and points at it on GitHub at the tag `vX.Y.Z`. Anything else is shown as written, and no HTML from a source reaches the page. A fenced block that is not closed stops the command, naming the line of its opening fence, since every heading after it would be read as text.

## agentic-records

The package lives in `packages/agentic-records` and is not part of a CCT release. Its version is in four places that a test keeps equal: `pyproject.toml`, `CONTRACT_VERSION` in `agentic_records/model.py`, `x-contract-version` in every `agentic_records/schemas/*.v1.json`, and `agentic_records/vocab/activities.json`, all under `packages/agentic-records`. Each schema's `description` names it too, and some tests assert it as a literal; `git grep -nF 'X.Y.Z' -- packages/agentic-records scripts/session_analytics`, with the current version for `X.Y.Z`, lists every place a patch release changes. A minor or major release also changes the compatible and incompatible versions in `tests/test_ar_testing.py` (`test_incompatible_contract_version`), which name versions next to the current one.

Run these from the repository root, in one terminal, with `<commit>` the tested `master` commit to release:

```bash
# 1. the commit's package, exported so nothing untracked gets in, and its tests
WORK="$(mktemp -d)"
git archive <commit> packages/agentic-records | tar -x -C "$WORK"
PYTHONPATH="$WORK/packages/agentic-records" python3.11 -B -m unittest discover -s "$WORK/packages/agentic-records/tests"

# 2. the wheel, built from that export
python3.11 -m pip wheel --no-index --no-deps --no-build-isolation -w "$WORK/wheels" "$WORK/packages/agentic-records"
shasum -a 256 "$WORK"/wheels/agentic_records-X.Y.Z-py3-none-any.whl

# 3. the tag
git tag -a agentic-records-vX.Y.Z <commit> -m "agentic-records X.Y.Z"
git push origin agentic-records-vX.Y.Z

# 4. the release, not marked latest and a pre-release while the version is 0.x
gh release create agentic-records-vX.Y.Z "$WORK"/wheels/agentic_records-X.Y.Z-py3-none-any.whl \
  --verify-tag --latest=false --prerelease \
  --title "agentic-records X.Y.Z" --notes-file "$WORK/notes.md"
```

Push the tag (step 3) right after the merge: the package README links its example files at the release's tag, and those links 404 on GitHub until the tag exists. PyPI never shows them broken, since the upload follows the release. Write `$WORK/notes.md` from the package's entries in `CHANGELOG.md` before step 4, and end it with the wheel's SHA-256. `--latest=false` keeps the CCT release on the repository's front page. Each build of the wheel has its own SHA-256, so publish the hash of the file you attach.

### PyPI

Publishing the GitHub release in step 4 starts `.github/workflows/publish-agentic-records.yml`. It downloads that release's wheel (and a source distribution, if one is attached) and uploads them to <https://pypi.org/project/agentic-records/> unchanged, so PyPI and the GitHub release carry the same file with the same SHA-256. It never builds: a PyPI version can never be replaced, and a rebuild would have another hash. To upload a release that is already published, run the workflow by hand with its tag:

```bash
gh workflow run publish-agentic-records.yml -f tag=agentic-records-vX.Y.Z
```

The upload uses PyPI trusted publishing, so no token is stored. It needs a one-time setup on PyPI by the account that owns the project: under *Your account › Publishing*, a trusted publisher (before the first upload, a "pending" one, which creates the project) with owner `gosha70`, repository `code-copilot-team`, workflow `publish-agentic-records.yml` and environment `pypi`.

Create the `pypi` environment on GitHub before the workflow first runs, under *Settings › Environments › New environment*:

- **Required reviewers:** the owner, so every upload waits until the owner approves it on the run's page.
- **Deployment branches and tags:** *Selected branches and tags*, with the branch `master` and the tag pattern `agentic-records-v*`.

Do not let the first run create it: GitHub would create it with no rules. PyPI checks the repository, the workflow file and the environment, not the branch, so without these rules anyone who can push a branch could run an edited copy of the workflow from it and upload any file as `agentic-records`. A PyPI version can never be replaced.

The PyPI page shows the description, links and classifiers of the wheel uploaded last; `pyproject.toml` carries them from 0.1.1 on, so 0.1.0's own page has the summary only.
