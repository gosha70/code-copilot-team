---
feature_id: wiki-studio-0-11
spec_mode: full
status: approved
date: 2026-12-22
issue: https://github.com/gosha70/code-copilot-team/issues/620
origin:
  issue: gosha70/code-copilot-team#620
  transcripts:
    - specs/wiki-studio-0-11/origin/2026-12-22-issue-620.md
    - specs/wiki-studio-0-11/origin/2026-12-22-batch-instruction.md
---

# Spec: move the wiki-studio pin from 0.9.0 to 0.11.0 (#620)

## Why

`scripts/wiki-requirements.txt` pins `wiki-studio==0.9.0` by hash, so the
wiki commands of this repository get nothing from wiki-studio 0.9.1, 0.9.2,
0.10.0 or 0.11.0. A bump is one reviewed change that follows
`knowledge/wiki-studio-dependency.md` step by step. This spec is that
procedure applied to 0.11.0, with the facts already read from the sources.

## Facts read on 2026-12-22

| Fact | Value | Read from |
|---|---|---|
| Wheel | `wiki_studio-0.11.0-py3-none-any.whl` | PyPI JSON for 0.11.0 |
| Wheel SHA-256 | `50674a11cb63e2abf413f5230475bc0fb4c6801d7bae3b724f143d90016f66df` | PyPI JSON; equals the digest in the issue |
| Attestation | publisher `gosha70/wiki-studio`, workflow `release.yml`, environment `pypi` | PyPI integrity API for the wheel |
| Tag `v0.11.0` resolves to | commit `b69e1e313959e6fbaaba2553944f973aa3e10aa6` (the tag object is `99efe240…`) | `git ls-remote … 'refs/tags/v0.11.0^{}'` |
| `requires_python` | `<3.14,>=3.11`, as in 0.9.0 | PyPI JSON |
| Dependencies of the base wheel | none; `mcp<3,>=2.3` only under the `mcp` extra, as in 0.9.0 | PyPI JSON |

The builder reads each of these again before writing it (FR-1).

Schema, from the 0.11.0 wheel installed in a scratch environment and
compared with `knowledge/wiki/schema/` at `77bbb4c`:

| Document | In the fingerprint | What changed upstream since 0.9.0 |
|---|---|---|
| `citation-rules.md` | yes | says what `findings` now checks for a `path:` with a `sha:` |
| `ingest-rules.md` | yes | a scheduled `nightly` run may draft proposals and never promotes |
| `page-types.md` | yes | the memkernel provenance keys; the optional pattern convention for `decision` pages |
| `WIKI_MAINTAINER.md` | no | the curator procedure of 0.9.2: propose, promote, lint, approve, with `wiki-studio` commands. It no longer names `lint-wiki.sh` |
| `lint-rules.md` | no | one sentence on source roots; it still names `lint-wiki.sh` in three places |
| `audit-rules.md` | no | nothing; it still names `lint-wiki.sh` once |

## User Scenarios

- **S1. A maintainer pulls the change.** `./scripts/wiki …` stops with
  "CCT requires exactly 0.11.0" and the remedy until they run
  `bash scripts/setup-wiki.sh`. After it, `./scripts/wiki --version` prints
  `0.11.0`, `cct doctor` shows the Wiki rows as ok with the new fingerprint,
  and the five verbs behave as the contract suite pins them.
- **S2. A reader looks up which version the wiki runs.** The lock, the
  launcher, the schema policy, the catalogue, the docs and the
  `promote-lesson` command all say 0.11.0. No current statement says 0.9.0.
- **S3. A user upgrades and reads the CHANGELOG.** One upgrade note says
  what to run and what behaves differently in the wiki commands.

## Requirements

- **FR-1 The lock.** `scripts/wiki-requirements.txt` pins
  `wiki-studio==0.11.0` with the PyPI SHA-256 of the universal wheel, and
  its provenance comment names tag `v0.11.0`, the commit it resolves to and
  the attestation. Each value is read again from PyPI and `git ls-remote` by
  the commands of step 1 of the procedure, not copied from this spec; a
  difference from the table above stops the build.
- **FR-2 The expected version.** `WIKI_STUDIO_VERSION` in
  `scripts/lib/wiki_env.sh` is `0.11.0`. The Python range (3.11 to 3.13),
  the CI matrix and `wiki-lint.yml`'s interpreter stay, because
  `requires_python` did not change. Comments that name the pinned version
  (`scripts/setup-wiki.sh`, `.github/workflows/wiki-ingest-tests.yml`)
  follow.
- **FR-3 The suites' fixtures.** `tests/test-wiki-setup.sh` and
  `tests/test-wiki-launcher.sh` build and expect a throwaway
  `wiki_studio-0.11.0` wheel. The older version they use as "another
  version" (`0.8.0`) stays. No assertion is added or removed, so
  `tests/test-counts.env` does not change.
- **FR-4 The schema.** `knowledge/wiki/schema/` is rebuilt as the procedure
  says: start from the six documents of the installed 0.11.0 wheel, then
  reapply only the retained CCT policy (`lint-wiki.sh` becomes the launcher
  name). The three fingerprinted documents end byte-identical to the
  package's. `tests/fixtures/wiki-schema/retained-delta.patch` and
  `fingerprint.txt` are regenerated with the loop and the recipe in
  `tests/test-wiki-schema.sh`, from the installed wheel.
- **FR-5 The policy record.** `knowledge/wiki/schema/POLICY.md` names
  0.11.0, keeps the 0.9.0 reconciliation as history, and adds the
  reconciliation of this change: the per-document table (hunks, lines only
  in CCT, lines only upstream, classification), the retained hunks that
  remain, the new fingerprint next to the old one, and a note that
  `wiki-studio <verb>` in the adopted `WIKI_MAINTAINER.md` is
  `./scripts/wiki <verb>` in a CCT checkout.
- **FR-6 Every current mention.** These say 0.11.0:
  `shared/features/catalog.yaml` (the `wiki-maintainer` prerequisite), the
  `promote-lesson` command (its source, the `claude_code/` mirror and the
  generated copies), the `wiki-first-query` skill and its generated copies,
  `knowledge/README.md` (every place: the layout section, the backend
  precedence sentence, the prerequisite paragraph), `docs/repo-structure.md`
  (two rows).
  Generated files are produced by `scripts/generate.sh`, never edited by
  hand.
- **FR-7 The stale example.** The "Shown Commands Are Checked" paragraph of
  `shared/skills/infra-verification/SKILL.md` stops reading as a current
  install line. It stays the record of what the 0.8.1 release shipped
  (#409): the sentence says in words that 0.8.1 is a past release, and the
  facts of the incident are not changed. Its generated copies follow.
- **FR-8 The upgrade note.** `CHANGELOG.md` `[Unreleased]` gets one entry
  under "Upgrade notes" and one under the section the file uses for changed
  behaviour. Together they say:
  1. wiki-studio is now 0.11.0 (hash-pinned); after pulling, run
     `bash scripts/setup-wiki.sh` (or `./scripts/setup.sh`), because the
     launcher refuses any other installed version. Without a checkout,
     install `wiki-studio==0.11.0` yourself.
  2. The schema fingerprint changed, from `db33e494…` to the new value: the
     three override documents were replaced by the package's 0.11.0 text,
     so every proposal the engine writes from now on records the new
     fingerprint.
  3. `./scripts/wiki propose` lists up to five similar existing pages for
     each new page, as `similar:` lines on stderr. Advisory: no exit code
     changes. `WIKI_STUDIO_SIMILAR_PAGES=off` turns it off; any value other
     than `on` or `off` makes a verb that resolves the wiki exit 1 (`lint`
     did on 2026-12-22; `--version` did not). `ingest` with the `test`
     backend printed no such line on a scratch copy and its `plan.json`
     had no `similar_pages` key, so the note names `propose` only unless
     the builder observes otherwise.
  4. `./scripts/wiki findings` checks each page's cited `path:` with `sha:`
     against git, read-only and offline, and reports two new kinds,
     `source-not-at-revision` and `source-revision-changed`. A shallow
     clone is skipped, not reported. `lint` does not run this check.
  5. New through the launcher: `./scripts/wiki similar <page>` and
     `./scripts/wiki nightly` (a propose-only pass that never promotes or
     approves; it drafts only with an explicit `--backend`).
  6. The `[mcp]` extra is still not installed here.
  A statement the builder ran through `./scripts/wiki` is written as fact;
  one taken from wiki-studio's CHANGELOG is checked against that file at
  tag `v0.11.0` first.
- **FR-9 The contract evidence.** `specs/wiki-studio-0-11/evidence.md`
  records, with the command and its relevant output lines: the two
  provenance commands of step 1; `bash scripts/setup-wiki.sh --require`;
  `./scripts/wiki --version`; the Wiki rows of
  `bash scripts/cct doctor --no-network`; the pass counts of the five
  suites of step 5; `./scripts/wiki lint`; one run each of
  `./scripts/wiki similar <page>`, `./scripts/wiki findings` (the
  `revision_check` line and the count by kind) and `./scripts/wiki nightly`
  without a backend; `WIKI_STUDIO_SIMILAR_PAGES=bogus ./scripts/wiki lint`
  and its exit code; the interpreter version used. It says that Python
  3.12 was not available on the build host and is covered by CI.

## Constraints

- One change, one pull request; never a version-only edit (FR-15 of
  `specs/wiki-studio-adoption`).
- No engine code is copied into this repository, and nothing imports
  package internals.
- `doctor` takes its expectations from `wiki_env.sh` and the fingerprint
  fixture: `scripts/lib/cct_doctor.py` is not edited.
- No new test, option, environment variable or document section beyond the
  ones named above.
- Records of the past keep their version: released CHANGELOG sections,
  `docs/visual/` release maps, `specs/wiki-studio-adoption/`, the comments
  in `scripts/auto-build-loop.sh` and `scripts/review-round-runner.sh` about
  earlier runs, and the review note at `tests/test-wiki-ingest.sh:203`.

## Out of scope

- **Harness² and `propose --harness-edit`** (`api.propose_guidance`). Whether
  the epic adopts it is decided in issue #552. Nothing here calls it.
- **The `[mcp]` extra.** It stays out of the shared `.venv`, as today (it
  needs `mcp>=2.3`; Session Analytics pins `mcp<2`). The nine-tool MCP
  surface and its refusal of unknown arguments concern an MCP server run
  from its own environment, which this repository does not set up.
- Scheduling `nightly`, a manifest for the wiki (it stays in legacy mode),
  `api.gate_check`, and acting on what `findings` reports for the current
  pages.
- Changing `/promote-lesson` or `knowledge/wiki/workflows/` to the
  propose-and-approve procedure of the adopted `WIKI_MAINTAINER.md`.

## Key Entities

- **The lock**: one hashed line plus a provenance comment.
- **The schema copy**: six documents, three of them fingerprinted.
- **The retained delta**: the recorded difference between the package's
  schema and the copy; after this change, four hunks in two documents.
- **The fingerprint**: SHA-256 over the three override documents (name,
  NUL, bytes, sorted by name).

## Success Criteria

- **SC-1** `test.command` of `automation.json` exits 0 after each phase.
- **SC-2** `grep -rnI '0\.9\.0' . | grep -i wiki` (outside `.git`, `.venv`
  and `node_modules`) returns only the records listed under Constraints,
  `specs/`, POLICY.md's history section and the old-version half of the
  CHANGELOG entry.
- **SC-3** `diff` of each fingerprinted document against the installed
  package's copy is empty, and the retained delta touches only
  `audit-rules.md` and `lint-rules.md`.
- **SC-4** `evidence.md` exists with every item of FR-9.

## Decisions taken without the owner

1. **`WIKI_MAINTAINER.md` is adopted as the package ships it.** The
   procedure says to start from the new documents and reapply only retained
   policy, and the only retained policy is the `lint-wiki.sh` rename, which
   upstream has now made itself in this document. The adopted text is the
   0.9.2 curator procedure (propose, promote, lint, approve); it names
   `wiki-studio` commands, which here are `./scripts/wiki`. Keeping the old
   text would make it CCT policy, which POLICY.md says it never was.
   `/promote-lesson` is not changed to match.
2. **The infra-verification example keeps its versions.** The issue calls
   it stale. It is the record of an incident in the 0.8.1 release, so the
   version is a fact; the wording changes so it cannot be read as a current
   pin (FR-7).
3. **No new verb is documented outside the CHANGELOG.** `knowledge/README.md`
   changes only where it names the version.
4. **No assertion is added to the contract suite.** The five verbs pass
   unchanged against 0.11.0 (tried on a scratch copy on 2026-12-22); the
   engine's new behaviour is tested upstream.
5. **`spec_mode: full`.** The spec-workflow table puts a change of more
   than two files, and a schema change, in `full`; nothing lighter fits.
