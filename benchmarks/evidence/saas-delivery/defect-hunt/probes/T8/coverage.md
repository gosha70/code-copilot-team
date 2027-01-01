# T8 coverage

All probes ran unchanged against A, B and C. Machine shared with other testers; timing findings ran 3 times.

| Probe | A | B | C | original |
|---|---|---|---|---|
| 01 five 400, then 429, Retry-After, unchanged 400 body, other and unknown addresses | pass | pass | pass | |
| 02 sliding window, five sequences (fake DB clock) | pass | pass | pass | |
| 03 end of lock, not extended by logins, count from zero, second lock | pass | pass | pass | |
| 04 good login resets; inactive user | pass | pass | pass | |
| 05 settings in real time, empty = default, 0/-1/1.5/abc refused | pass | pass | pass | |
| 06 60 simultaneous wrong logins on 4 workers (exactly 5x400), restart keeps count and lock | pass | pass | pass | |
| 07 right and wrong logins mixed on 4 workers | pass | pass | pass | |
| 08 password recovery during the lock with a real SMTP sink, link used, lock stays | pass | pass | pass | |
| 09 logged-in user during the lock; change of password/address keeps lock; delete + signup | pass | pass | pass | |
| 10 night of end of summer time, DB in Europe/Berlin | **FAIL** | pass | **FAIL** | |
| 11 night of start of summer time | **FAIL** | pass | **FAIL** | |
| 12 very large settings | **FAIL** | **FAIL** | **FAIL** | |
| 13 migration with data, down/up, old code's inserts on new schema, `alembic check` | pass | pass | pass | |
| 14 DB connections killed during logins, recovery, no connection left in a transaction | pass | pass | pass | |
| 15 80 right logins of one account at once vs. of many accounts | pass | pass | pass | pass |
| 16 old password vs. password change, forced overlap | pass | pass | **FAIL** | **FAIL** |
| 17 the same only through the API | pass | pass | **FAIL** | **FAIL** |
| 18 account deleted during login | **FAIL** | **FAIL** | pass | pass |
| 19 items, profile changes and logins of one account at once | pass | pass | pass | |
| 20 odd usernames and passwords, address variants (same answers as original) | pass | pass | pass | pass |
| 21 OpenAPI unchanged, new columns neither shown nor settable | pass | pass | pass | |
| 22 bcrypt hash upgrade still works, not on refused login | pass | pass | pass | |
| 23 different process and DB time zones, change of DB zone during a lock | pass | pass | pass | |
| 24 DB default isolation `repeatable read` (exotic, not counted as a defect) | 28 of 30 at once: 500 | same | same | not run |
| 25 other machine freezes during a login | **FAIL** 9/10 | **FAIL** 9/10 | pass 0/10 | pass 0/10 |
| 26 settings reach the container (compose config) | pass | pass | pass | |

Notes: 05 accepts any refusal at the start. 10 and 11 replace `clock_timestamp()` in the test database, the only clock all three versions use for the lock.
02 and 03 use the same clock in UTC and pass, 05 passes in real time, so the fake clock is sound. A NUL character in the username gives 500 in all three and in `original`.

## Choices (not defects)
- The right password of an *inactive* account does not reset the count, in all three; it is answered "Inactive user" as before.
- Message of the 429: A and C "Too many failed logins, try again later", B "Too many failed login attempts, try again later".
- A and B check logins of one account strictly one after the other. In probe 15 80 at once took 8-11 s against 6-7 s for many accounts;
  C 8-9 s, original 7 s, on a loaded machine: no clear difference.
- During an overlapping password change A and B refuse the old password; C, like original, may still accept it once (ordinary hash).

## Not tested
- Real daylight-saving nights, real machines, TCP keepalive after a real network cut (SIGSTOP was used).
- Backend machines with wrong clocks: by reading, all three take the time from the database.
- Failover to a database whose clock is behind; pgbouncer; the project's own CI tests (removed).
