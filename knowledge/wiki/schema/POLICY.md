# Wiki schema policy — the project copy versus wiki-studio 0.11.0

`knowledge/wiki/schema/` is CCT's project copy of the six schema documents
wiki-studio ships. The engine loads three of them as **overrides** —
`ingest-rules.md`, `page-types.md`, `citation-rules.md` — and hashes those
three (name, NUL, raw bytes, sorted by name) into the schema fingerprint
that `./scripts/wiki info` reports. The other three (`WIKI_MAINTAINER.md`,
`audit-rules.md`, `lint-rules.md`) are documentation for curators; the
engine's behaviour for lint and the audit trail is code, not these files.

This record is the three-way classification FR-7 of `specs/wiki-studio-adoption`
requires. This file lives under `schema/` because the engine ignores files there other than the six it knows and the linters exclude the directory. The mechanical proof is `tests/test-wiki-schema.sh`: the diff of
the packaged schema against this directory must equal
`tests/fixtures/wiki-schema/retained-delta.patch` byte for byte, and the
fingerprint of the three overrides must equal
`tests/fixtures/wiki-schema/fingerprint.txt`. Any line that is not in the
recorded delta fails the test.

`WIKI_MAINTAINER.md` is the package's text, unedited. Where it differs from
these rules, these rules apply in this repository:

- **Approval.** A person approves wiki pages here; do not run `wiki-studio approve`.
  This holds with or without a manifest. The wiki has none today, so
  `approve` exits 4, but the rule does not depend on that.
- **Who writes a page.** A lesson promoted by hand or with `/promote-lesson`
  follows `knowledge/wiki/workflows/promote-lesson-to-wiki.md`: the curator
  edits the page, `index.md` and `log.md` directly, runs the linter, and a
  person reviews the diff. The draft, propose and promote steps of
  `WIKI_MAINTAINER.md` are for changes that go through a wiki-studio
  proposal.

## Reconciliation on 2026-12-22, against wiki-studio 0.11.0

The pin moved from 0.9.0 to 0.11.0 (issue #620). The project copy before
this reconciliation was the 0.9.0 result recorded below. Its difference
from the 0.11.0 package, per file (`diff -u <packaged> <project copy>`),
and where every hunk went:

| File | Loaded by the engine | Hunks | Lines only in CCT | Lines only upstream | Classification |
|---|---|---|---|---|---|
| `ingest-rules.md` | yes (fingerprinted) | 1 | 4 | 5 | 3 — adopted upstream |
| `page-types.md` | yes (fingerprinted) | 2 | 0 | 29 | 3 — adopted upstream |
| `citation-rules.md` | yes (fingerprinted) | 1 | 2 | 12 | 3 — adopted upstream |
| `WIKI_MAINTAINER.md` | no | 2 | 17 | 186 | 3 — adopted upstream; its two category-1 hunks no longer apply |
| `audit-rules.md` | no | 1 | 1 | 1 | 1 — retained (unchanged upstream) |
| `lint-rules.md` | no | 4 | 5 | 7 | 1 — three hunks retained; one hunk 3 — adopted upstream |

- **Category 3 (adopted).** Every CCT-only line in the three
  fingerprinted documents was 0.9.0 package text that upstream has since
  reworded: `ingest-rules.md` now says a scheduled `nightly` run may
  draft proposals and never promotes; `citation-rules.md` says what
  `findings` checks for a `path:` with a `sha:`; `page-types.md` adds the
  memkernel provenance keys and the optional pattern convention for
  `decision` pages. The three are byte-identical to the package's again.
  In `lint-rules.md`, the one non-launcher hunk is upstream's new sentence
  on source roots, adopted.
- **`WIKI_MAINTAINER.md` is adopted as shipped.** Upstream replaced the
  step list with the curator procedure of 0.9.2 (propose, promote, lint,
  approve) and no longer names `lint-wiki.sh`, so the two retained
  launcher hunks of 0.9.0 have nothing left to change. Keeping the old
  text would have made it CCT policy, which it never was. The adopted
  text names `wiki-studio <verb>` commands; in a CCT checkout each is
  `./scripts/wiki <verb>`, the launcher that runs the pinned package from
  the repository `.venv`.
- **Category 1 (retained CCT policy): the launcher name.** Four hunks
  remain in `retained-delta.patch`: one in `audit-rules.md` (untouched
  upstream, so the project copy did not change) and three in
  `lint-rules.md`, reapplied over the 0.11.0 text. Each replaces a
  mention of `lint-wiki.sh` with `wiki lint`; none touches a
  fingerprinted document.
- **A reference that is not in this repository.** `lint-rules.md` names
  `docs/knowledge-contract.md`. That file is in the wiki-studio repository:
  [`docs/knowledge-contract.md` at v0.11.0](https://github.com/gosha70/wiki-studio/blob/v0.11.0/docs/knowledge-contract.md).

## Reconciliation on 2026-11-10, against wiki-studio 0.9.0

Before reconciliation, the project copy was the extraction-era text (CCT
commits `0434bfb`, `f6b1ee7`). Its difference from the 0.9.0 package, per
file, and where every hunk went:

| File | Loaded by the engine | Hunks | Lines only in CCT | Lines only upstream | Classification |
|---|---|---|---|---|---|
| `ingest-rules.md` | yes (fingerprinted) | 1 | 0 | 11 | 3 — adopted upstream |
| `page-types.md` | yes (fingerprinted) | 3 | 0 | 25 | 3 — adopted upstream |
| `citation-rules.md` | yes (fingerprinted) | 1 | 0 | 113 | 3 — adopted upstream |
| `WIKI_MAINTAINER.md` | no | 2 | 1 | 21 | 2 — extraction drift, replaced; then 1 (below) |
| `audit-rules.md` | no | 4 | 9 | 54 | 2 — extraction drift, replaced; then 1 (below) |
| `lint-rules.md` | no | 2 | 8 | 67 | 2 — extraction drift, replaced; then 1 (below) |

- **Category 3 (adopted).** The three fingerprinted documents had no
  CCT-only line: every difference was text upstream added after the
  extraction (the `findings` marker rules in citation-rules, the page-id
  and superseded-by rules in page-types, the multi-page ingest rules).
  The project copies are now byte-identical to the package's, so the
  override mechanism selects the same bytes the package would use and the
  fingerprint pins them.
- **Category 2 (drift, replaced).** The CCT-only lines in the three
  documentation files were older wording of what upstream later rewrote:
  the `proposal_hash` recipe before `hash_recipe` existed, the link-rule
  and non-goals prose of the Bash linter, the maintainer step list. None
  was a CCT decision; all were replaced by the 0.9.0 text.
- **Category 1 (retained CCT policy): the launcher name.** Upstream's own
  copies of `lint-rules.md`, `audit-rules.md` and `WIKI_MAINTAINER.md`
  still tell the reader to run `bash knowledge/wiki/scripts/lint-wiki.sh`
  and call the linter `lint-wiki.sh`. CCT deletes that script (FR-6) and
  its structural lint is `./scripts/wiki lint`. The six hunks in
  `retained-delta.patch` change exactly those mentions and nothing else;
  they touch no fingerprinted document, so the fingerprint stays equal to
  the one upstream's unmodified overrides would produce. Upstream should
  make the same change; until it does, this is the one deliberate
  divergence.

## Fingerprint

`4313b33956bfbf69891f0adb85c87ac617c85a1ba60b599a6319966a5d83344c` — the
three overrides as shipped in wiki-studio 0.11.0. No manifest declares it
(the wiki stays in legacy, manifest-less mode, FR-8); CCT's test pins it.

It replaced `db33e49453ac9bdb3a0bb50a37f91fb9b8d79adf41c1a6082382f2c88ead05a1`,
the three overrides as shipped in wiki-studio 0.9.0. Every proposal the
engine writes after the 0.11.0 change records the new value.

## Updating

A wiki-studio bump (FR-15) redoes this table against the new package:
start from the new packaged documents, reapply only category-1 hunks,
regenerate `retained-delta.patch` (the `schema_delta` loop in
`tests/test-wiki-schema.sh`: one `diff -u` per document with explicit
`--label upstream/<f>` / `--label project/<f>`, never `diff -r`, whose
per-file header differs between GNU and BSD diff) and `fingerprint.txt`,
and record the new numbers here. A change
to a fingerprinted document is a schema change for every proposal the
engine writes; it is never made silently.
