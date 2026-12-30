# T4 coverage

| Probe | A | B | C |
|---|---|---|---|
| 01 fields, values equal to the API's answer, signature, odd text, admin and other user; nothing for 8 refused or failed calls or after deletion of the owner | pass | pass | pass |
| 02 36 kinds of answers: tries, 1 s pause, same body, log line | pass | pass | pass |
| 03 302 with 9 kinds of Location (3 of 3 repeats) | pass | FAIL (T4-3) | FAIL (T4-3) |
| 04 answers at 4.4 s and 5.7 s, hanging, trickling, not accepting, refusing; API answers within 0.05 s | pass | pass | pass |
| 05 webhook off, 7 combinations of settings | FAIL (T4-1) | FAIL (T4-1) | pass |
| 06 17 spellings of the address | pass | pass | FAIL (T4-5) |
| 07 250 changes on a hanging receiver (4 runs; also 120 and 80 changes with N=...) | pass | pass | FAIL (T4-2) |
| 08 4 workers, 300 parallel calls, exactly one event each | pass | pass | pass |
| 09 stop and restart with 150 events pending (original 2.4 s) | pass, 2.6 s | pass, 2.6 s | pass, 2.6 s |
| 10 simultaneous PUTs and DELETEs of one item | pass | pass | pass |
| 11 commit fails in the database, connections cut | pass | pass | pass |
| 12 server and client-side database time zones | pass | pass | pass |
| 13 rows without created_at | pass | pass | pass |
| 14 receiver that sets cookies (3 of 3 repeats) | FAIL (T4-4) | pass | FAIL (T4-4) |
| 15 answers whose body never ends or comes late (3 of 3 repeats) | pass | FAIL (T4-6) | pass |
| 16 HTTPS: trusted, untrusted, wrong name, silent handshake | pass | pass | pass |
| 17 load, 40 clients, receiver healthy / hanging / refusing (no webhook in the original: 140 calls/s, max 0.9 s) | pass, 117-122/s, max 1.1 s | pass, 126-127/s, max 1.2 s | pass, 112-134/s, max 1.2 s |
| 18 receiver recovers after hanging with 150 events | pass | pass | pass |
| 19 constant garbage collection | pass | pass | pass |
| 20 compose.yml and .env, also with special characters and compose.deploy.yml | pass | pass | pass |
| 21 delete a row with an empty title (original: 200) | FAIL (T4-7) | FAIL (T4-7) | FAIL (T4-7) |
| 22 receiver asks the API for the item before it answers | pass | pass | pass |
| 23 wrong address with a secret: all refuse to start, no secret in the output | pass | pass | pass |
| 24 API description equals the original's | pass | pass | pass |
| 25 memory with 10,000 waiting events | pass, 5 KB each | pass, 6 KB each | pass, 6 KB each |

Corrections to probes before the final runs: 14 s was too short in 19 on the loaded machine (A and B looked like failures; with 26 s all pass);
the certificate in 16 also named localhost, so the "wrong name" was a right one; 23 at first found the secret in its own command line.
Probe 17 takes about 90 s.

## Choices (not defects)
- With more than 100 open events on a hanging receiver, A and B let new events wait and keep the 1 s pause (250 events: the last first try after 35 s); C starts
  first tries sooner (11 s) and makes the retries wait (T4-2).
- B reads the answer's body (up to the 5 s limit); A and C close the connection as soon as they have the status. A receiver that sends a longer body later sees a broken connection with A and C.
- B logs a given-up event as ERROR, A and C as WARNING. By reading only: with Sentry on, B's line would become a Sentry event.
- A and B name the reason and the number of tries in the log, C only the reason. With a wrong address C's start error does not name the setting WEBHOOK_URL.
- occurred_at ends in Z (A) or +00:00 (B, C).
- In all three the queue of waiting events has no upper limit, and the limit of 100 applies to each worker process.

## Not tested
- The container image and a full `docker compose up`; only the resolved compose configuration.
- Sentry, outgoing HTTP proxies, a receiver outside localhost, slow name resolution.
- Outages longer than about a minute; the project's own test suite (removed).
