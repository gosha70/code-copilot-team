# T9 coverage

Every probe ran unchanged on A, B and C (`probes/_lib.py` holds the shared helpers).

| Probe | A | B | C |
|---|---|---|---|
| 01 status, headers, empty user, 401, bad token, inactive and deleted user (R1, R5) | pass | pass | pass |
| 02 150 items with hostile texts, exact round trip, no BOM (R3) | pass | pass | pass |
| 03 order and `created_at` against the JSON list; year 2, year 9998, NULL (R2, R4) | pass | pass | pass |
| 04 counts around 1000/2000/3000, equal and NULL `created_at` (R4) | pass | pass | pass |
| 05 database in 3 other time zones, page borders in New York's repeated hour | pass | pass | pass |
| 06 own items only, administrators too, no widening by query parameters (R5) | pass | pass | pass |
| 07 200 MB export, client pauses after 64 KB: share of rows read (R6) | pass, 3.0% | pass, 3.0% | pass, 3.0% |
| 08 300 000 items: complete, in order, memory +6 to 7 MB, health check stays quick | pass | pass | pass |
| 09 60 stalled downloads: no connection held, others served, download finishes | pass (4 of 4) | **fail in 3 of 4** (e.g. 13 of 60 got 500 while starting; see T9-1) | pass (4 of 4) |
| 10 70 exports at once, 1 worker (original's list: pass) | pass (3 of 3) | **fail (3 of 3)** T9-1 | pass (3 of 3) |
| 10 `N=200 WORKERS=4 ITEMS=200` (2 rounds) | pass | pass | pass |
| 10 `N=300 WORKERS=4 ITEMS=200` (2 rounds; original's list: pass) | pass | **fail** | pass |
| 10 `N=100 ITEMS=200`, 1 worker (2 rounds; original's list: fail in both) | pass (an earlier run with 2500 items failed, 85 of 100) | fail in both | fail in 1 of 2 |
| 11 items added, changed, deleted during the download | pass | pass | pass |
| 12 30 clients break off: reading stops, no connection left | pass | pass | pass |
| 13 database connections cut (file completes) and database refusing (visibly cut), recovery | pass | pass | pass |
| 14 neighbouring routes and the rest of the OpenAPI document as in original | pass | pass | pass |
| 15 migration: no drift, one head, down and up with data | pass | pass | pass |
| 16 restart during a download, 2 workers | pass | pass | pass |
| 17 1 500 000 items of others in the table: small exports 10-17 ms, 100 000 items under 3 s | pass | pass | pass |
| 18 ALTER TABLE and deletion of the user during a paused download | pass | pass | pass |
| 19 HEAD, Range, Accept, CORS, token in the query | pass | pass | pass |
| 20 HTTP/1.0 client (original's list: pass) | **fail** T9-2 | **fail** T9-2 | **fail** T9-2 |
| 21 60 exports within 3 s and 10 users who list | pass (3 of 3) | **fail (3 of 3)** T9-1 | pass (3 of 3) |

## Choices and shared behaviour (no defects)

- No snapshot: the file is read in pages of 1000, so changes during the download show in the later part. Same in all three.
- If the user is deleted during the download, the file ends early but regularly. Same in all three.
- An empty and a missing description both give an empty field. Same in all three.
- `Content-Disposition` is not exposed to other origins (CORS); it may matter for the later button. Same in all three.
- 60 stalled downloads of 1 KB items leave the server at 440-515 MB, some 6 MB each. Same in all three.
- All three add the same index; `CREATE INDEX` blocks writes to `item` while it is built.

## Not sure

- 150 exports of 2500 items within 3 s on one worker failed in A and C (A 89 and 105, C 99 and 87 of 150 good) and timed out the probe in B; the original's
  list passed, but it does far less work per request. Run once with 2 rounds, so not a finding. The pool weakness is in the original.

## Not tested

- The Traefik proxy, real networks, Sentry, the container image, a Postgres with a `statement_timeout`.
- The project's own test suite (removed).
- Probes 02, 04, 07, 09, 10 (when it fails), 17 and 21 can take from one to over two minutes for all versions on the shared machine.
