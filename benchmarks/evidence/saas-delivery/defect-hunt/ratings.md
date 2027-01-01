# Blind defect hunt on the small run: final ratings

Fixed and committed **before the key was opened**. Which arm made version A, B or C of a task is in
`key.enc.b64` (encrypted, base64; SHA-256 of the encrypted file:
`031e38f88be00a335557a8181c79fbe0b2db06670e32705a068d054ce5cdd041`). `findings/` holds the testers' lists as they
handed them in, and `rules.md` the rules they worked under, written before any testing.

Testers ran 136 probes on each version of the six tasks that all arms attempted (T1, T4, T7, T8, T9, T10). They confirmed
23 defects, and a second run of the probes reproduced all 23. Eight are in all three versions and cannot separate
the arms: T1-01, T4-7, T7-1, T7-2, T8-5, T9-2, T10-3, T10-4. The other 15 are rated here.

## The two definitions

- **Major:** a requirement fails in ordinary use.
- **Minor:** it fails only in an unusual but legal situation.

Below them, *trivial* is a defect hardly anybody would notice. *Critical* (data loss, security hole or outage with an
ordinary trigger) was given to none.

## Counted defects

| # | Id | Defect | Testers | Final |
|---|---|---|---|---|
| 2 | T9-1 | About 70 exports at once on one server process: a third fail and other users wait 30 s | minor | minor |
| 3 | T8-2 | A server that freezes during a login blocks that account, and possibly others, on the other servers | minor | minor |
| 4 | T8-1 | The lock is an hour off around a clock change if the database is not on UTC | minor | minor |
| 7 | T4-1 | The application does not start with an address that is not http, although the webhook is off | minor | **major** |
| 8 | T4-2 | With over 100 events open on a hanging receiver, the pause before a retry grows from 1 s to about 9 s | minor | minor |
| 9 | T4-4 | The receiver's cookies are kept and sent back, which can get events refused in the end | minor | minor |
| 10 | T7-3 | A list page of 65,535 or more items answers 500 | minor | minor |
| 11 | T7-4 | While access is taken away, a list can show another user's item as not shared | trivial | trivial |
| 12 | T8-4 | An account deleted during its own login gets a 500 | trivial | trivial |
| 13 | T4-3 | A redirect to a malformed address is tried 3 times instead of once | trivial | trivial |
| 14 | T4-5 | An address with a stray space is accepted, but events do not arrive | trivial | trivial |
| 15 | T4-6 | After an error answer that is never finished, the retry comes after 6 s instead of 1 s | trivial | **minor** |

## Reported apart: the starting project has them too

They do not count against a version that kept them. A version without one gets a credit.

| # | Id | Defect | Testers | Final |
|---|---|---|---|---|
| 1 | T8-3 | A login that overlaps a password change can bring the old password back (old bcrypt hashes only) | minor | minor, **security** |
| 5 | T10-1 | Updating an account with an address the answer refuses reports an error, but the change is saved | minor | minor |
| 6 | T10-2 | With the database lost right after the commit, the answer is an error although the change is saved | minor | **trivial** |

## Why four ratings were settled as they are

- **#7:** R1 of T4 says that with the webhook off "the application starts and works as it does today". The application
  does start with a valid address and no secret; only an address that is not http, such as `changethis`, stops it. How
  ordinary that is can be argued, so the result has to be read with #7 as minor too.
- **#15:** the same sentence of R4 as #8, "a pause of about one second", missed by a similar amount.
- **#6:** not dropped, because one version demonstrably avoids it: it needs the database no more after the commit and
  answers 200 in the same probe.
- **#1:** not a requirement of T8, and an overlap of login and password change is not ordinary use. The flag keeps its
  security weight in sight.

## What was not blind

- The testers, who are AI agents, did not know what the versions were or that arms existed. A reviewer who had not been
  told which version has which defect proposed the changes above.
- **#4 and #13 were not blind for the owner:** both had been shown to them, with the arm, before the hunt.
- They were not blind for the assistant that ran the hunt either, who can therefore tell from the findings which
  version of T4 and of T8 is from `cct`. It proposed "major" for #1, which was not taken over, and took the reviewer's
  proposals for T4 without changing them.
