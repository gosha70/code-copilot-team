---
page_type: workflow
slug: cut-a-release
title: Cut a Release
status: stable
last_reviewed: 2026-10-05
sources:
  - path: docs/release-runbook.md
---

# Cut a Release

## When to use this

Use this when you are the week's release captain and the changes for the
version are merged.

## Steps

1. Pick the commit to release on `main`.
2. Check the nightly job `canary-nightly`. A commit may be tagged only after
   that job has passed on it. If it has not run on your commit yet, wait for
   the next night or pick an older commit.
3. Cut the release branch and move the changelog entries under the new
   version.
4. Run the release smoke test. The exact command is in
   `docs/release-runbook.md`.
5. Tag the commit and publish.

## Verification

- The tag points at the commit you picked in step 1.
- The published version shows the new changelog section.
