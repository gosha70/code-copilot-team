# Origin alignment check — release-map-generator

Checked 2026-12-22 23:50, at plan approval, before the build.

Origin: https://github.com/gosha70/code-copilot-team/issues/576 (snapshot:
specs/release-map-generator/origin/2026-12-22-issue-576.md)

Origin claim:
> Generate the data-bearing parts of the release map: a generator (e.g.
> `scripts/generate-release-map.sh <version>`) that reads `catalog.yaml`
> (features, maturity, adapter support), the version's `CHANGELOG.md`
> section, and the upgrade notes, and writes
> `docs/visual/cct-<version>-release-map.html`. The hand-written narrative
> lives in a small source file per release and is merged in. Design and
> layout come from one template, so every release looks the same. A `--check`
> mode in CI, the same as the README drift guard, fails when the page is
> stale against its sources.

Working claim:
> spec.md binds that as FR-1..FR-13: `scripts/generate-release-map.sh
> <version>` writes the page from one template, a notes file per release, the
> version's CHANGELOG section (counts, highlights, upgrade notes) and the
> feature catalog (tool totals, matrix, feature detail); `--check` fails on a
> stale or missing page and runs in sync-check.yml and
> check-doc-accuracy.sh. The page is one offline file without web fonts.

Mismatches:
  - none

Verdict: aligned
Confidence: high

Where the issue left a choice, the spec's "Decisions taken without the owner"
records it: the notes file is under `scripts/release-map/notes/` (the issue's
path was an example, and a `.md` under `docs/` fails the documentation
gates); the two hand-built pages stay as they are (the issue allows it);
`prepare-release.sh` does not call the generator (the issue marks it
optional); a finished release is frozen by a flag, because its catalog moves
on after the tag.

Checked by reading issue #576 (no comments), both hand-built pages and their
history, `docs/releasing.md`, the `[2.2.0]` CHANGELOG section,
`scripts/generate-readme-inserts.sh`, `scripts/generate-feature-index.sh`,
`scripts/check-doc-accuracy.sh` and `.github/workflows/sync-check.yml`.
