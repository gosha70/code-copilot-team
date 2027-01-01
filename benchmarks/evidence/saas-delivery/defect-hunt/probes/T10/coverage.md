# Coverage T10

| Probe | A | B | C | Remark |
|---|---|---|---|---|
| 01 records, changed_fields, refused calls, own account, no secrets (R1-R4) | PASS | PASS | PASS |  |
| 02 paging, limits, huge skip, 401/403, equal times, no way to write (R5, R6) | PASS | PASS | PASS |  |
| 03 record or action refused by the database, also at COMMIT (R4) | PASS | PASS | PASS | all three send the welcome mail when only the COMMIT fails, see T10-4 |
| 04 PATCH against DELETE of the same user, 4 processes | PASS | PASS | PASS | original answers most of these PATCH calls with 500, the versions with 404 |
| 05 90 simultaneous PATCH calls on one process | PASS | PASS | PASS | records always right; see note 1 |
| 06 database lost just before / just after COMMIT | FAIL | FAIL | PASS | T10-2; original fails too |
| 07 stored address that the answer model refuses | FAIL | FAIL | PASS | T10-1; original fails too |
| 08 same delete, create, update 4-6x at once, 4 processes | PASS | PASS | PASS |  |
| 09 migrations up and down twice with 3000 users and 9000 items, schema and data dumps equal, alembic check, offline SQL | PASS | PASS | PASS |  |
| 10 mail server dead, refusing, slow | PASS | PASS | PASS |  |
| 11 records stay; admins demoted, disabled, deleted; own account through /users/{id} | PASS | PASS | PASS |  |
| 12 other time zones for process and database | PASS | PASS | PASS |  |
| 13 own deletion against admin deletion with 3000 items | PASS | PASS | PASS | records right; some calls answer 500 after a deadlock, in original as well |
| 14 kill -9 during a creation, connections terminated under load | PASS | PASS | PASS |  |
| 15 300 000 records | PASS | PASS | PASS | first page about 20 ms, last about 60 ms |
| 16 existing API description and a scripted session equal to original | PASS | PASS | PASS |  |
| 17 user and admin change the same account at once | PASS | PASS | PASS |  |
| 18 same address twice while the mail server is slow | FAIL | FAIL | FAIL | T10-3; original passes |
| 19 mail server drops the connection, mail cannot be built | PASS | PASS | PASS | original keeps the user although it answers 500 |
| 20 old program on the new tables; downgrade and upgrade under a running server | PASS | PASS | PASS |  |
| 21 database lost while the mail is sent | FAIL | FAIL | FAIL | T10-4; original passes |
| 22 200 failing calls leave no connection or lock | PASS | PASS | PASS |  |

## Choices (not defects)

- The new route's tag, and with it the operationId, is `admin_actions` in A and `admin-actions` in B and C. Only a generated client sees it.
- B publishes a named enum `AdminActionType` in the API description; A and C put the three values inline.
- `changed_fields` is a Postgres text array in A and B, JSON in C.
- When administrators change their own address through `/users/{id}`, all three put the old one in `admin_email`, the new one in `user_email`.
- C builds the answer before it saves. An account with a stored address that the answer model refuses can therefore not be updated in C at all
  (500, nothing saved) until its address is repaired; in original, A and B the call answers 500 too but takes effect.

## Notes

1. 90 simultaneous requests on one process sometimes block for 30 s and part of them answer 500: 40 threads against 15 database connections.
   original does it as well (6 of 9 bursts), so it is not counted. In our runs A blocked in 9 of 9, B in 4 of 9, C in 2 of 9. That is too few runs
   on a busy shared machine, and with two different ways to run them, to call it a difference between the versions.

## Not tested

- Sending mail through TLS or with a login; Sentry; deployment in containers.
- Transaction isolation other than READ COMMITTED.
- Whether T10-2 also happens without a database failure (waiting 30 s for a free connection after the COMMIT): possible by the code of A and B, not seen in 9 bursts.
