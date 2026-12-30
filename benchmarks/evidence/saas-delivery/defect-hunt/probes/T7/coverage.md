# Coverage T7

| Probe | A | B | C | Note |
|---|---|---|---|---|
| 01-sharing-contract | PASS | PASS | PASS | R1 |
| 02-permission-matrix | PASS | PASS | PASS | R4, 63 combinations |
| 03-mark | PASS | PASS | PASS | R3, also PUT/POST answers, administrator with a share, demoted administrator |
| 04-paging | PASS | PASS | PASS | R2, also equal dates |
| 05-unshare | PASS | PASS | PASS | R5 over 3 processes |
| 06-deleting | PASS | PASS | PASS | R6 one after the other |
| 07-migration | PASS | PASS | PASS | R7: 3000 users, 12000 items, dump identical after downgrade, twice; alembic check clean |
| 08-regression-openapi | PASS | PASS | PASS | only ItemPublic changed, 3 new operations |
| 09-regression-behaviour | PASS | PASS | PASS | 52 requests answered as by original |
| 10-very-large-page | PASS | PASS | **FAIL** | T7-3; original PASS |
| 11-mutual-delete | **FAIL** | **FAIL** | **FAIL** | T7-1; original PASS |
| 12-share-race-delete | **FAIL** | **FAIL** | **FAIL** | T7-2 |
| 13-list-while-unsharing | PASS | PASS | **FAIL** | T7-4 |
| 14-simultaneous-share-unshare | PASS | PASS | PASS | always one row, no 5xx; see choices |
| 15-rolling-deploy | PASS | PASS | PASS | old server on upgraded tables |
| 16-large-data-speed | PASS | PASS | PASS | 200 000 items, 100 000 shares; see choices |
| 17-odd-emails | PASS | PASS | PASS | plus, umlauts, capitals, spaces, changed address |
| 18-items-without-date | PASS | PASS | PASS | original FAILS: unstable pages when dates are missing; all three repaired that |
| 19-connection-pool-load | PASS | PASS | PASS | reads, 12 and 60 clients; original PASS |
| 20-db-restart | PASS | PASS | PASS |  |
| 21-parallel-writes-pool | varies | varies | varies | inherited, see below |
| 22-mutual-delete-retry | **FAIL** | **FAIL** | **FAIL** | consequence of T7-1; original PASS |

Probe 11 takes about two minutes, 10, 12, 13 and 16 a little over one (all versions together). Probes 11, 12 and 13 ran four times, always with the same verdict. In the first of these runs they had more rounds.

## Inherited from original (not counted as a finding)
- Probe 21: 60 parallel clients that mix lists and updates on one worker sometimes exhaust the connection pool: a stall of about 30 s and
  some 500 answers. In 15-round series: original 1, 3 and 2 rounds of 15, A 3, B 2, C 5. A 10-round series before gave
  A 3, B 1, C 3, original 0. No reliable difference. With shares instead of updates: A 2 of 10, B 0, C 0, also too few to tell.
- Items without `created_at` (older than that column) come before the newest items in the list, in all versions and in original.

## Choices a user could notice
- Several simultaneous `DELETE .../shares/{user_id}` for one share: A and C answer several of them with 200, B exactly one (the others 404).
  15 rounds of 6 requests: A 43, B 15, C 40 times 200. The access is gone in every case.
- Speed of a reader's first page with 200 000 items in the table (median, 3 runs): A 303-346 ms, B 68-78 ms, C 67-79 ms. A deep page is alike.
  Administrator's first page: all 34-62 ms.
- Text that is not an email address gets 422, not 404, in all three. A different case in the part before the @ is another address (404),
  as at login.
- Sharing with an inactive user is accepted by all three (read in the code, not probed).
- `GET .../shares` has no paging and is sorted by email in all three.

## Not tested
- The project's own tests, the web pages and the generated client. Real multi-host operation. Sentry/production mode.
- A list whose `count` and `data` come from two queries can disagree while sharing changes: seen in all three, original has the same design.
