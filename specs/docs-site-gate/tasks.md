# Tasks: the docs gate runs the site's content step, which skips code (issue #629, item 5)

One phase. It leaves `test.command` passing.

## US1: The content step skips code, and the docs gate runs it

Spec: FR-1 to FR-11; SC-1 to SC-9.

Rules for the build session and every fix session:

- Do not edit `specs/docs-site-gate/spec.md` or `plan.md`; the driver discards
  such an edit. If one of them is wrong, say so in your final message and
  build what the spec says.
- In `docs/` and `CHANGELOG.md`, describe a Markdown link in words; write no
  literal example of link syntax, even in a code span. `test.command` compares
  the new content step with the old one, which reads such an example as a
  link. Literal examples belong only in the test's planted guides.
- Do not touch `scripts/auto-build-loop.sh`, `tests/test-auto-build-loop.sh`
  or any file under a `.claude/` directory.
- In `docs/auto-build.md`, change only the paragraph "What `test.command` has
  to cover": keep its text and add one sentence saying that in this
  repository `scripts/check-doc-accuracy.sh` includes the docs site's content
  step when a usable `node` is on `PATH`, so a `test.command` that runs it
  needs no separate one.
- Never write a closing verb (closes, fixes, resolves, in any form) directly
  before an issue or pull-request number. Refer to "issue #629" or "(#629)".
- Planted guides are removed on exit, also when an assertion fails; restage
  the site after removing them, so no planted page stays under `site/`.
- Never run `tests/test-hooks.sh`, a harness launcher, `cmux`, `osascript` or
  the `ollama` CLI.

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 1 | | Find fenced blocks and code spans, and leave link targets and `<img>` sources inside them as written; the header says so (FR-1 to FR-5) | `site/build-content.mjs` | build | [ ] |
| 2 | | The content-step block, the node check with its skip and its CI error, the last line, and the header's list of checks, flag text and exit codes (FR-6 to FR-9) | `scripts/check-doc-accuracy.sh` | build | [ ] |
| 3 | | Tests for SC-1 to SC-7 | `tests/test-doc-gates.sh` | build | [ ] |
| 4 | | Set up node 22 before the gate; add the content step and the gate's test to the path filter (FR-10) | `.github/workflows/doc-accuracy.yml` | build | [ ] |
| 5 | | Correct the header comment about writes outside the temporary directory (FR-11) | `tests/test-release-map.sh` | build | [ ] |
| 6 | | The one sentence in the guide and the changelog entry under `[Unreleased]`, "Fixed" (FR-11) | `docs/auto-build.md`, `CHANGELOG.md` | build | [ ] |

**Checkpoint US1**
- [ ] A dead link in a published guide fails the gate, with and without `--counts-only`
- [ ] A dead link inside a code span or a fence does not, and is staged as written
- [ ] No shape in SC-3 hides a real link
- [ ] A missing or old node is a printed skip locally and exit 2 with `CI` set
- [ ] `test.command` passes, including the comparison with the old content step
