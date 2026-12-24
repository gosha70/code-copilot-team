# Tasks: a review view for one auto-build run (#532, first step)

Every phase builds its whole group and leaves `test.command` passing. The
spec's FR and SC numbers say what each row must satisfy; `plan.md` has the
design and the test list.

## US1: The review record, the evidence route and the sample run

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 1 | | The evidence patterns, the gate stop reasons and the state words as data and constants; `auto_build.evidence_max_bytes` | `scripts/session_analytics/config_data/run-evidence.json`, `scripts/session_analytics/config_data/defaults.json`, `scripts/session_analytics/config.py`, `scripts/session_analytics/constants.py` | build | [ ] |
| 2 | | `review_record`, `evidence_entries`, `evidence_text` and the git helper (FR-1 to FR-10) | `scripts/session_analytics/api/run_review.py` | build | [ ] |
| 3 | | A bypassed phase's `review_verdict` is the word `bypassed` (FR-4), with its test | `scripts/session_analytics/api/auto_build.py`, `scripts/session_analytics/tests/test_auto_build_runs.py` | build | [ ] |
| 4 | | `GET /api/runs/{key}/review` and `GET /api/runs/{key}/evidence/{evidence_id}` | `scripts/session_analytics/api/server.py` | build | [ ] |
| 5 | | The sample project (ledger and spec directory of `sample-greeting`: phase 1 reviewed, phase 2 bypassed by a person and resumed, phase 3 parked on failing tests) and `expected-review.json` (FR-13) | `scripts/session_analytics/tests/fixtures/review_view/` | build | [ ] |
| 6 | | The tests of plan.md "Test strategy": fixture equality, the state table, bypass, checkpoints, git in a temp repository, evidence containment and size, the routes and their methods | `scripts/session_analytics/tests/test_run_review.py` | build | [ ] |

**Checkpoint US1**
- [ ] SC-1 to SC-5 hold in `test_run_review.py`; SC-7 holds
- [ ] No payload of either route contains an absolute path
- [ ] The fixture has no `build-result`, prompt or config snapshot file, and no real name, path or key

---

## US2: The review page in the Studio

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 7 | | The `RunReview` and `RunEvidence` types and the two `GET` calls | `studio/lib/api.ts` | build | [ ] |
| 8 | | The page as data: state labels and styles, header and staleness lines, decision rows, gates by phase, changed-file groups | `studio/lib/reviewView.ts` | build | [ ] |
| 9 | | The page (FR-11, FR-12): sections, loading, error and not-found states, evidence text on click, polling while not concluded | `studio/app/runs/[key]/page.tsx` | build | [ ] |
| 10 | | A "Review →" link on each run card | `studio/app/runs/page.tsx` | build | [ ] |
| 11 | | The "review view" block of the states check, rendered from `expected-review.json` and its variants | `studio/scripts/states-check.mjs` | build | [ ] |
| 12 | | The browser gate knows the page: the Runs tab mark, contrast on `/runs` and on the review page, no sideways scroll at 1440; the release stack reads the fixture ledgers | `tests/release/ui_checks.sh`, `tests/test-release-readiness.sh` | build | [ ] |
| 13 | | Boot the scratch stack of plan.md on ports 8532 and 3532 (never 8765 or 3000), run `tests/release/ui_checks.sh` with `--require-browser`, fix what it finds, stop the two processes by pid; record the result line in the phase's final message | — | build | [ ] |

**Checkpoint US2**
- [ ] `npm run build` and `npm run states-check` pass in `studio/`
- [ ] SC-2, SC-5 and SC-6 hold; the page has no control that sends anything but `GET`
- [ ] `bash -n tests/test-release-readiness.sh` passes; the script itself is not run (it runs `pi-code` and `cct`)

---

## US3: Documents

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 14 | | "The Review View": what it shows, the seven states and their rules, the two staleness rules, the checkpoints, that it enforces nothing and adds no decision path, the identifiers and URL a later extension will use | `docs/auto-build.md` | build | [ ] |
| 15 | [P] | The two routes, the record, the evidence list and `auto_build.evidence_max_bytes`; a Runs row in the Tabs table with the review page | `scripts/session_analytics/README.md`, `studio/README.md` | build | [ ] |
| 16 | [P] | `[Unreleased]`: the review view, the `bypassed` word in the Runs list, and that #532's extension is not part of it | `CHANGELOG.md` | build | [ ] |

**Checkpoint US3**
- [x] Every command and route a changed page shows was run or requested once against the fixture
  - Run 2026-12-23 (review round 1, f-33c7bfc0): the README's `serve --no-ui --api-port 8532` block against `tests/fixtures/review_view/project/.cct`. `/review` gave 200 (key `41001-532000001`, feature `sample-greeting`, page `/runs/41001-532000001`, phase-2 review `bypassed`, phase-3 tests `parked`) and `/evidence/ledger--phase-3--test-2.log` gave 200 (180 bytes, not truncated). `docs/auto-build.md`'s `serve` was run with the Studio on `--ui-port 3532` instead of 3000, which another process on this host holds. `GET /api/runs` listed `41001-532000001`, and `/runs/41001-532000001` compiled and gave 200. All processes were stopped by pid.
- [ ] No close keyword stands before an issue number in any changed document or commit message; #532 is referred to as "issue #532"
