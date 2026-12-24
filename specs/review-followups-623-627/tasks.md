# Tasks: review follow-ups for the release map generator and the review view

Two phases, one per parent pull request. Each builds its whole group and
leaves `test.command` passing. `spec.md` has the requirements (FR) and the
success criteria (SC); `plan.md` has the design and the test list. The
reviewer whose items these are is a separate agent, not the owner.

Use no closing verb in front of an issue or pull request number in any
commit message or document.

## US1: The release map generator's items (PR #623)

| # | Task | File(s) | Done |
|---|------|---------|------|
| 1 | `split_headings` takes the path and raises `a fenced block is not closed`, at the opening fence's line, when its lines end inside a block; its three callers pass the path (FR-1). `read_changelog` raises on a second `### Highlights` and on a second upgrade notes group, with the messages of FR-2 | `scripts/lib/release_map.py` | [ ] |
| 2 | The refusal cases of plan.md "Test strategy" on copies of the fixture (SC-1, SC-2); the `links=False` pin (FR-3); the last assertion's `git status` given the two `HAND_BUILT` paths instead of `docs/visual` (FR-4) | `tests/test-release-map.sh` | [ ] |
| 3 | Append `## Correction (2026-12-23)` after the Findings: what the Summary's sentence says, what the code does with `links=False`, that the code is as its docstring and PR #623's description say, and that the reviewer's text above is left as written. Do not touch the frontmatter or any existing line (FR-3) | `specs/release-map-generator/collaboration/build-review-phase-1.md` | [ ] |
| 4 | "The release map notes": an unclosed fenced block, and a second `### Highlights` or upgrade notes group, stop the command (FR-5) | `docs/releasing.md` | [ ] |
| 5 | Amend the `[Unreleased]` entry "The release map is generated." with one sentence for FR-1 and FR-2. No new entry (FR-5) | `CHANGELOG.md` | [ ] |

**Checkpoint US1**
- [ ] `bash tests/test-release-map.sh` passes, and passes once more with an untracked scratch file in `docs/visual`; the scratch file is removed and `git status --short docs/visual` is empty (SC-3)
- [ ] `tests/fixtures/release-map/` is unchanged
- [ ] `bash scripts/validate-collaboration.sh` passes
- [ ] `specs/release-map-generator/spec.md` and `plan.md` are unchanged

---

## US2: The review view's items (PR #627)

| # | Task | File(s) | Done |
|---|------|---------|------|
| 6 | The phase key pattern (`[0-9]+`) and the known state schema versions as named constants (FR-9, FR-10) | `scripts/session_analytics/constants.py` | [ ] |
| 7 | The one opener of plan.md "Design" (FR-6). `evidence_text` and `exists` through it; `_contained` removed (FR-7). Every parsed read through it (FR-8). Phase keys filtered once; `notices` in the record, before the scrub (FR-9, FR-10). `-c log.showSignature=false` in `_git` (FR-11). `re.fullmatch` at every use of the three patterns and the phase directory pattern (FR-12) | `scripts/session_analytics/api/run_review.py` | [ ] |
| 8 | In `_phases`, a key that is not all ASCII digits reads no file (no summary, no session). The event-line parsing callable on an open file, so `run_review.py` shares it. Nothing else changes (FR-8, FR-9) | `scripts/session_analytics/api/auto_build.py` | [ ] |
| 9 | The tests of plan.md "Test strategy" (SC-4 to SC-8). Every hostile fixture is built inside the test's temporary directory and each test asserts the outside marker text is not returned. The stand-in signature program writes a marker file and exits 1; no fixture raises a signal | `scripts/session_analytics/tests/test_run_review.py` | [ ] |
| 10 | Regenerate as the test file's header says. The only difference is `"notices": []`; explain any other in the final message instead of committing over it | `scripts/session_analytics/tests/fixtures/review_view/expected-review.json` | [ ] |
| 11 | `notices: string[]` on `RunReview` | `studio/lib/api.ts` | [ ] |
| 12 | One banner per notice above the first section, in the page's existing styles, with a `data-review` attribute the check can find; nothing when the list is empty (FR-10) | `studio/components/RunReview.tsx` | [ ] |
| 13 | A record with a notice renders the banner with its text; the fixture renders none (SC-6) | `studio/scripts/states-check.mjs` | [ ] |
| 14 | "The Review View": a listed name is not served when any part of its path below the ledger or the spec directory is a symlink or when the file has more than one hard link; the record's `notices`; and the limit in plain words (a session that can write in the ledger can put any text under a listed name; the list says which names are read, not who wrote them; a hard link whose other name is gone is not detected). Do not claim that build session results are never served (FR-13) | `docs/auto-build.md` | [ ] |
| 15 | The two route paragraphs: the same rules, `notices` in the record's fields, `-c log.showSignature=false` in the git sentence (FR-13) | `scripts/session_analytics/README.md` | [ ] |
| 16 | Amend the `[Unreleased]` entry "A review page for one auto-build run." with one or two sentences for FR-6 to FR-10. No new entry (FR-13) | `CHANGELOG.md` | [ ] |

**Checkpoint US2**
- [ ] SC-4 to SC-8 hold in `test_run_review.py`; the whole Session Analytics suite passes
- [ ] `grep -n "_contained\|AB._read_json\|\.match(" scripts/session_analytics/api/run_review.py` shows no read that bypasses the opener and no pattern from FR-12 applied with `match`
- [ ] `npm run states-check` and `npm run build` pass in `studio/`
- [ ] `specs/ide-review-view/spec.md`, `plan.md` and `origin-divergence.md` are unchanged
- [ ] No test writes outside its temporary directory
