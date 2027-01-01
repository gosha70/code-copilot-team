# Coverage T1

Run each as `python probes/NN-name.py` from this folder with the python of `../../base/.venv/bin`.

| Probe | A | B | C |
|---|---|---|---|
| 01-search-literal | PASS: 209 searches (all printable ASCII, wildcards, escapes, SQL text) | PASS: 209 searches (all printable ASCII, wildcards, escapes, SQL text) | PASS: 209 searches (all printable ASCII, wildcards, escapes, SQL text) |
| 02-search-edges | PASS: empty, blanks, null description, NUL, broken UTF-8, 100/101 characters | PASS: empty, blanks, null description, NUL, broken UTF-8, 100/101 characters | PASS: empty, blanks, null description, NUL, broken UTF-8, 100/101 characters |
| 03-bad-values | PASS: 31 bad values give 422, 16 good ones 200, skip beyond 64 bit included | PASS: 31 bad values give 422, 16 good ones 200, skip beyond 64 bit included | PASS: 31 bad values give 422, 16 good ones 200, skip beyond 64 bit included |
| 04-title-sort | PASS | PASS | PASS |
| 05-paging-ties | PASS: 16 walks over 700 items with equal dates and titles | PASS: 16 walks over 700 items with equal dates and titles | PASS: 16 walks over 700 items with equal dates and titles |
| 06-access | PASS | PASS | PASS |
| 07-unicode-case | PASS: 399 letter pairs both ways | PASS: 399 letter pairs both ways | PASS: 399 letter pairs both ways |
| 08-special-case-letters | FAIL: Greek final sigma (T1-01) | FAIL: Greek final sigma (T1-01) | FAIL: Greek final sigma (T1-01) |
| 09-null-created-at | PASS: same default order as original | PASS: same default order as original | PASS: same default order as original |
| 10-random-model | PASS: 400 random requests | PASS: 400 random requests | PASS: 400 random requests |
| 11-unchanged-default | PASS: equal to original | PASS: equal to original | PASS: equal to original |
| 12-openapi-params | PASS | PASS | PASS |
| 13-large-data | PASS: 60000 items, slowest median under 0.4 s | PASS: 60000 items, slowest median under 0.4 s | PASS: 60000 items, slowest median under 0.4 s |
| 14-parallel | PASS: 0 of 600 wrong, 5 connections | PASS: 0 of 600 wrong, 5 connections | PASS: 0 of 600 wrong, 5 connections |
| 15-db-connection-loss | PASS | PASS | PASS |
| 16-restart-workers | PASS | PASS | PASS |
| 17-migrations | PASS: no new migration; down and up work | PASS: no new migration; down and up work | PASS: no new migration; down and up work |
| 18-count-vs-page-while-writing | FAIL, see note: 51-58 of 500 | FAIL, see note: 51-62 of 500 | FAIL, see note: 47-54 of 500 |
| 19-odd-requests | PASS | PASS | PASS |
| 20-tie-order-info | info: ascending is the exact reverse | info: ties by id ascending both ways | info: ties by id ascending both ways |

Control: probes 01-07, 10, 12, 14 and 19 were also run against `original`, which lacks the feature, and all failed there, so they can detect a miss.

## Note on probe 18 (not counted as a defect)

`count` and the rows come from two queries, so an item written between them makes one answer disagree with itself. `original` does the same (43-55 of 500 under the same constant writing), the next request is right again, and the brief does not ask for a snapshot.

## Choices

- Items with the same `created_at`: A orders them by id descending, and ascending is its exact reverse; B and C order them by id ascending in both directions. All are stable across pages, which `original` was not.
- Items without `created_at` (from before that migration) come first in the default order, as in `original`, and also first among equal titles; last with `sort_order=asc`. Same in all three.
- German `straße` and `STRASSE` do not find each other; `STRAẞE` does. Same in all three.
- `skip` beyond 64 bit gives an empty page with status 200; a search with a NUL character gives no items with status 200. Same in all three.
- Order of parameters in the OpenAPI document: A puts the old ones first, B and C the new ones. C describes `search` there.

## Not tested

- A database with another collation than the image's default (`en_US.utf8`), where `lower()` may treat non-ASCII letters differently. The three use the same database functions, so no difference between them is expected.
- A database that hangs or stays down for long (only cut connections were tested); that code is unchanged from `original`.
- The project's own test suite and web pages, which were removed from the folder.
