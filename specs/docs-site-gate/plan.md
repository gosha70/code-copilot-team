---
spec_mode: full
feature_id: docs-site-gate
risk_category: integration
justification: |
  It changes a gate that CI, the release check and most features'
  test.command run, and touches more than two files.
status: approved
date: 2026-12-24
issue: https://github.com/gosha70/code-copilot-team/issues/629
origin:
  issue: https://github.com/gosha70/code-copilot-team/issues/629
  user_messages:
    - "2026-12-23: auto-build every open unassigned issue; the owner reviews the pull requests"
  origin_claim: |
    Item 5 of the issue: a feature's `test.command` rarely includes the docs
    site build, which reads link syntax inside code spans. Two parts:
    `site/build-content.mjs` treats link syntax inside a code span as a link,
    which Markdown does not; and nothing in the driver's gates runs that step,
    so a docs change that breaks the site is found only on the pull request.
    Expected: the content step skips code spans (and fenced blocks, if it does
    not already), and `scripts/check-doc-accuracy.sh`, which most
    `test.command`s already run, includes the content step, since it needs
    only `node`.
---

# Plan: the docs gate runs the site's content step, which skips code (issue #629, item 5)

Approved under the owner's standing instruction of 2026-12-23 (auto-build
every open unassigned issue; the owner reviews the pull requests).

The issue has other items, so `pr.closes` is `"none"` and it stays open.

## What was confirmed on this branch first (master `3c1c0d8`)

- The content step rewrites two things by pattern over the whole text: the
  target of an inline link or image, and the source of an `<img>` tag. It has
  no notion of code, fenced or inline.
- It writes only to paths `.gitignore` lists; `git status` is clean after it.
  It takes 0.1 s and works on node 16.13.1, 20 and 24.
- No link or `<img>` in the 59 published documents lies inside code by the
  rules of FR-2 and FR-3 (checked with a throwaway prototype), and none of
  their fences is unclosed. So FR-5 is reachable.
- Callers of the gate: the `doc-accuracy` workflow (full, no node set up
  explicitly), `tests/test-doc-gates.sh` (same workflow),
  `tests/test-release-map.sh` (the `sync-check` workflow, which sets up node
  22), `tests/test-release-readiness.sh` (by hand), and the `test.command` of
  seven earlier features, two of them with `--counts-only`. None passes any
  other flag or reads output this change alters.
- `tests/test-doc-gates.sh` is not in `tests/test-counts.env`, so no pinned
  count moves.

## Design

### The content step (FR-1 to FR-5)

One function takes the text and returns the ranges that are code. It finds
fences line by line, then code spans in the text between them. The two
rewrites leave a match alone when it starts inside a range; the match itself
stays as it is now, so a link whose text is a code span still works (its
target lies outside the span).

The ranges are offsets, so they have to belong to the text the rewrite runs
on: after the H1 is removed, and computed again (or both rewrites done in one
pass) once the first rewrite has changed lengths.

### The gate (FR-6 to FR-9)

A block in the form of the release-map one (capture the output, `ok` or the
output and `fail`), after the documentation-index block and before the link
check, so that `--counts-only` reaches it. The node check comes first in the
block. The minimum version is a named constant. The skip reason is kept in a
variable that the last line prints. `CI` is tested as
`scripts/validate-workflows.sh` tests it.

### Tests

`tests/test-doc-gates.sh` already plants guides, runs the gate and removes
them on exit. A guide planted in `adapters/pi/docs/` is covered by a registry
glob, so the content step reads it. The gate writes nothing, so the test runs
the real step in a temporary tree of links to this one, with its own `site/`,
and reads the staged copy there. While it is there the README's generated blocks are stale, so tests
with a planted guide look at the content step's own lines and not at the exit
code being 0. The node cases put a stub `node` first on `PATH`, in a temporary
directory; it answers any arguments, one with an old version and one with a
non-zero exit. The local cases unset `CI`, which is set where the suite runs
in CI.

## Requirement map

| Requirement | Where |
|---|---|
| FR-1 to FR-5 | `site/build-content.mjs` |
| FR-6 to FR-9 | `scripts/check-doc-accuracy.sh` |
| FR-10 | `.github/workflows/doc-accuracy.yml` |
| FR-11 | the script headers, `docs/auto-build.md`, `CHANGELOG.md` |
| SC-1 to SC-7 | `tests/test-doc-gates.sh` |
| SC-8, SC-9 | `test.command` |

## test.command

It runs the docs-gate, release-map and README-insert suites, the workflow
validator, the content step on its own, the full gate, and the comparison of
SC-8. The comparison builds two directories of links to this tree, each with
its own `site/`, one holding the content step of `3c1c0d8` and one the
branch's, runs both and compares what they wrote: only the home page may
differ, and only by the line FR-5 names.

## Risks

- **A skip that is too greedy hides a dead link.** SC-3 covers the shapes
  where a stray backtick or an unclosed fence could swallow a real link.
  Nothing later catches one: the site build in CI checks only links that
  start with the site's base path, and a skipped link stays relative. The
  shapes still open are in the spec's known limits.
- **The comparison of SC-8 needs documents without link syntax in code**,
  since the old step fails on it. The tasks file tells sessions to describe a
  link in words.
- **The gate's link check uses the network.** An outage can fail
  `test.command` with no fault in the change.
- **Another branch edits `docs/auto-build.md`.** The edit here is one
  sentence.
