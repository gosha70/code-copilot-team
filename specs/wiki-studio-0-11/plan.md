---
feature_id: wiki-studio-0-11
spec_mode: full
risk_category: integration
justification: |
  A dependency bump that follows the written procedure in
  knowledge/wiki-studio-dependency.md. It changes the hash lock, the three
  fingerprinted schema documents and about thirty files that name the
  version, so the spec-workflow table puts it in full mode.
status: approved
date: 2026-12-22
issue: https://github.com/gosha70/code-copilot-team/issues/620
origin:
  issue: gosha70/code-copilot-team#620
  urls:
    - https://github.com/gosha70/code-copilot-team/issues/620
    - https://github.com/gosha70/wiki-studio/releases/tag/v0.11.0
    - https://pypi.org/project/wiki-studio/0.11.0/
    - https://github.com/gosha70/wiki-studio/blob/v0.11.0/CHANGELOG.md
  transcripts:
    - specs/wiki-studio-0-11/origin/2026-12-22-issue-620.md
    - specs/wiki-studio-0-11/origin/2026-12-22-batch-instruction.md
  origin_claim: |
    "`scripts/wiki-requirements.txt` pins `wiki-studio==0.9.0` by hash, so
    this repository's wiki commands get nothing from wiki-studio 0.10.0 or
    0.11.0 until the pin moves. A bump is one reviewed change, never a
    version-only edit; the procedure is `knowledge/wiki-studio-dependency.md`."
    It covers the lock (version, wheel SHA-256, provenance), the schema copy
    and its fingerprint, every place that names the version, and the stale
    example in the infra-verification skill. "Done when: the lock, the
    schema copy and every version mention agree on 0.11.0, `cct doctor` and
    the wiki test suites pass, and the contract evidence the procedure asks
    for is recorded." (issue #620)
---

# Plan: move the wiki-studio pin from 0.9.0 to 0.11.0 (#620)

Approved under the owner's standing instruction of 2026-12-22 for this batch
(plan and implement without a human in the loop; the owner reviews the PR).

## Approach

The procedure in `knowledge/wiki-studio-dependency.md` has seven steps. Two
phases cover them:

| Procedure step | Phase | Requirement |
|---|---|---|
| 1 Read the provenance | 1 | FR-1 |
| 2 Update the lock, `wiki_env.sh`, workflows, catalogue | 1 (lock, version); 2 (catalogue) | FR-1, FR-2, FR-6 |
| 3 Install the way users do | 1 | FR-9 |
| 4 Reconcile the schema | 1 | FR-4, FR-5 |
| 5 Run the contract | 1 and 2 (`test.command`) | FR-3, FR-9 |
| 6 Refresh what reads the pin | 2 | FR-6, FR-7, FR-8 |
| 7 Open the PR | after the run | see "What the PR body must say" |

The catalogue moves to phase 2 with the other prose mentions, so its
generated outputs are regenerated once. Phase 1 must hold the lock, the
expected version, the two suites' fixtures and the schema together: the
launcher refuses a version other than `WIKI_STUDIO_VERSION`, the schema
suite compares the copy with the installed package, and the setup and
launcher suites expect the version `wiki_env.sh` names. Any one of them
alone leaves `test.command` red.

Tried on a scratch copy of `77bbb4c` on 2026-12-22: with the lock, the
version, the fixtures and the schema moved as phase 1 describes, the four
wiki suites pass with their pinned counts (54, 24, 20, 42), `./scripts/wiki
lint` reports 23 pages and 0 violations, and `cct doctor` shows the three
Wiki rows ok. The fingerprint computed there was
`4313b33956bfbf69891f0adb85c87ac617c85a1ba60b599a6319966a5d83344c`, and the
retained delta had four hunks (one in `audit-rules.md`, three in
`lint-rules.md`). These are cross-checks for the builder's own results, not
values to paste.

## Files

### Phase 1: the pin and the schema

| File | Change |
|---|---|
| `scripts/wiki-requirements.txt` | `wiki-studio==0.11.0`, the wheel hash, the provenance comment (tag, commit, attestation, wheel file name) |
| `scripts/lib/wiki_env.sh` | `WIKI_STUDIO_VERSION="0.11.0"`; the range constants stay |
| `scripts/setup-wiki.sh` | three comment lines that name 0.9.0 |
| `.github/workflows/wiki-ingest-tests.yml` | the matrix comment that names 0.9.0; the matrix stays |
| `tests/test-wiki-setup.sh`, `tests/test-wiki-launcher.sh` | the throwaway wheel and every expected string move to 0.11.0; `0.8.0` stays as the other version |
| `knowledge/wiki/schema/WIKI_MAINTAINER.md`, `citation-rules.md`, `ingest-rules.md`, `page-types.md` | replaced by the package's 0.11.0 text, byte for byte |
| `knowledge/wiki/schema/lint-rules.md` | the package's 0.11.0 text with the three retained launcher hunks reapplied |
| `tests/fixtures/wiki-schema/retained-delta.patch`, `fingerprint.txt` | regenerated |
| `knowledge/wiki/schema/POLICY.md` | title, the new reconciliation section, the fingerprint |

`knowledge/wiki/schema/audit-rules.md` does not change: upstream did not
touch it and its one retained hunk stays.

How the schema step is done, so it is repeatable:

1. `bash scripts/setup-wiki.sh --require` after the lock and
   `wiki_env.sh` are edited. It creates or reuses the worktree's own
   `.venv` (ignored by git) and installs the hashed wheel.
2. Find the packaged schema as `tests/test-wiki-schema.sh` does:
   `.venv/bin/python -c 'import pathlib, wiki_studio; print(pathlib.Path(wiki_studio.__file__).parent / "schema")'`.
3. Before overwriting, record for POLICY.md, per document, the hunk count
   and the lines only on each side of `diff -u <packaged> <project copy>`.
4. Copy the six packaged documents over the project copies. In
   `audit-rules.md` and `lint-rules.md` reapply the retained hunks exactly
   as the current `retained-delta.patch` has them (the text after each
   `+`). `git diff` must then show no change in `audit-rules.md`.
5. Regenerate `retained-delta.patch` with the `schema_delta` loop of
   `tests/test-wiki-schema.sh` (one labelled `diff -u` per document, never
   `diff -r`) and `fingerprint.txt` with the suite's recipe.
6. `bash tests/test-wiki-schema.sh` passes with 20 assertions. Its
   assertions on the delta (every added line names `wiki lint`, every
   removed line named `lint-wiki`, no fingerprinted document touched) hold
   unchanged; if one does not, the reconciliation is wrong, not the test.

### Phase 2: every mention, the upgrade note, the evidence

| File | Change |
|---|---|
| `shared/features/catalog.yaml` | the `wiki-maintainer` prerequisite line |
| `adapters/claude-code/.claude/commands/promote-lesson.md` | the source of the command: three mentions |
| `claude_code/.claude/commands/promote-lesson.md` | the hand-kept mirror, identical to the source today |
| `shared/skills/wiki-first-query/SKILL.md` | one mention |
| `shared/skills/infra-verification/SKILL.md` | FR-7 |
| `adapters/` (generated) | whatever `bash scripts/generate.sh` rewrites: the `promote-lesson`, `wiki-first-query` and `infra-verification` copies for Claude Code's plugin, Pi, Cursor, GitHub Copilot, Codex, Windsurf and Aider |
| `knowledge/README.md` | every mention of the version |
| `docs/repo-structure.md` | the `wiki` and `wiki-requirements.txt` rows |
| `CHANGELOG.md` | FR-8, under `[Unreleased]` |
| `specs/wiki-studio-0-11/evidence.md` | FR-9, new |

After the edits: `bash scripts/generate.sh`, then
`bash scripts/generate-feature-index.sh`,
`bash scripts/generate-readme-inserts.sh` and
`bash scripts/generate-capability-docs.sh`. On the scratch copy the last
three changed nothing; if they do, their outputs are part of the phase.

No interface, option or configuration key is added.

## Test strategy

No new test. The existing suites are the contract, and `test.command` runs
them the way CI's wiki jobs and `sync-check` do, with a throwaway `HOME`:

1. `bash scripts/setup-wiki.sh --require`: installs the wheel the lock
   names, by hash, into the worktree's `.venv`. A wrong hash or version
   fails here. It needs PyPI.
2. `tests/test-wiki-setup.sh`, `test-wiki-launcher.sh`,
   `test-wiki-schema.sh` (which also drives `cct doctor --no-network`),
   `test-wiki-ingest.sh`.
3. `./scripts/wiki lint` on the repository's wiki.
4. `adapters/claude-code/setup.sh` into the throwaway `HOME`, then
   `tests/test-shared-structure.sh`, as `sync-check` does. It holds the
   `promote-lesson` copies, the workflow matrix and the count pins.
5. `scripts/generate.sh` must leave the tree as it found it (stale
   generated copies fail), then `validate-features.sh` and the three
   `--check` generators.

Measured on the unbuilt branch on 2026-12-22: exit 0 in 63 seconds.

The build host has Python 3.11 and 3.13, not 3.12. The three-version
matrix runs in `wiki-ingest-tests.yml` on the pull request.

## Risks

| Risk | Handling |
|---|---|
| The adopted `WIKI_MAINTAINER.md` describes a propose, promote, lint, approve procedure, while `/promote-lesson` stays a direct manual edit | Recorded as decision 1 in the spec and in POLICY.md; the engine does not load this document. The owner sees it in the PR body |
| The fingerprint changes for every later proposal | Stated in POLICY.md, the CHANGELOG and the PR body, as the procedure requires |
| `test.command` reaches PyPI on every run | Same as CI. An offline run fails at step 1 with the installer's message, never silently |
| A hand edit of a generated copy | Step 5 of `test.command` regenerates and compares |
| The owner's own `.venv` in the main checkout stays on 0.9.0 until they run setup | That is scenario S1 of the spec; the upgrade note says it |
| `findings` now reports revision kinds for this wiki's pages | Out of scope; `lint`, CI and the contract do not run `findings` |

## What the PR body must say

Procedure step 7: version 0.11.0; wheel SHA-256; tag `v0.11.0` and its
commit; the old and new schema fingerprint and that every proposal written
from now on records the new one; decision 1 (the adopted
`WIKI_MAINTAINER.md`); that the wiki workflows must be green on 3.11, 3.12
and 3.13 before merging; that issue #552 keeps the Harness² question.
