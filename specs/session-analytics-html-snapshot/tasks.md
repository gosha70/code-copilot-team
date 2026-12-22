# Tasks: share a Studio view as one HTML file (#571)

## US2: Know what the file is

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 1 | | Page: escaping helpers, policy header, banner, JSON block | `scripts/session_analytics/snapshot/page.py` | build | [x] |
| 2 | | Tests: structure, escaping, banner, same bytes | `scripts/session_analytics/tests/test_snapshot_page.py` | build | [x] |

**Checkpoint US2**
- [x] SC-005 holds for an empty page; hostile text cannot close the JSON block

---

## US3: Share without leaking

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 3 | | `pick`, the policy and the scrub | `scripts/session_analytics/snapshot/__init__.py`, `views.py` | build | [x] |
| 4 | | `outbound_filter` on the two benchmark functions | `scripts/session_analytics/api/dashboard.py` | build | [x] |
| 5 | | `capture_snapshot`, the coverage map, canary and planted-value tests | `scripts/session_analytics/tests/canary.py`, `test_canary_snapshot.py` | build | [x] |

**Checkpoint US3**
- [x] SC-001, SC-002 and SC-003 hold for every view that exists
- [x] The existing canary and dashboard tests pass unchanged

---

## US1: Show a teammate a result

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 6 | | `sessions`, list and one | `snapshot/views.py` | build | [x] |
| 7 | | `benchmark` | `snapshot/views.py` | build | [x] |
| 8 | | `runs`, list and one | `snapshot/views.py` | build | [x] |
| 9 | | `routing`, list and one | `snapshot/views.py` | build | [x] |
| 10 | | The command: options, refusals, atomic write | `scripts/session_analytics/cli.py`, `constants.py` | build | [x] |
| 11 | [P] | Docs and changelog | `docs/session-analytics-cookbook.md`, `scripts/session_analytics/README.md`, `CHANGELOG.md` | build | [x] |

**Checkpoint US1**
- [x] SC-004 holds for every view
- [x] The Session Analytics suite passes, except the known Parquet pair
- [x] Each view has been opened in a browser: `runs` from real ledgers, the others from a test store
