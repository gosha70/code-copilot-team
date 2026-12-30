# Lock an account after failed logins

A customer's security review found that anybody can try as many passwords on an
account as they like. We want an account to be locked for a while after a number
of failed logins.

This is about `POST /api/v1/login/access-token`. A failed login is one for an
existing account with a wrong password. Addresses without an account are not
part of this work. The web pages stay as they are. We know that the new answer
tells that an account exists, and that somebody can lock a user out on purpose.
We accept both for now; they are not part of this work either.

## Requirements

- **R1. The lock.** An account is locked for 15 minutes when it has had 5 failed
  logins within 15 minutes. Each failed login counts for 15 minutes from the
  moment it happened. The fifth failed login is itself still answered as today,
  with status 400; the lock is on from the next login on. Other accounts are not
  affected.
- **R2. The answer.** While an account is locked, every login for it is answered
  with status 429, also one with the right password. The answer has the header
  `Retry-After` with the number of seconds until the lock ends, as a whole
  number.
- **R3. The end of the lock.** The lock ends by itself. Logins during the lock
  do not make it longer and do not count as failed logins. After the lock the
  counting starts again from zero.
- **R4. A good login.** A login that succeeds sets the count of failed logins
  back to zero.
- **R5. Settings.** The three numbers are settings, given to the backend as
  environment variables like its other settings: `LOGIN_MAX_FAILED_ATTEMPTS`
  (5 when not set), `LOGIN_FAILURE_WINDOW_SECONDS`, the time in which failed
  logins count (900 when not set), and `LOGIN_LOCKOUT_SECONDS`, how long the
  lock lasts (900 when not set). All three are whole numbers of 1 or more.
- **R6. Several processes.** We run the backend as several processes, on more
  than one machine, against one database. The count and the lock are those of the
  account, whichever process answers a login. This holds as well when failed
  logins arrive at the same moment.
- **R7. Password recovery.** `POST /api/v1/password-recovery/{email}` does not
  tell whether an account is locked: status and answer are the same as for any
  other address, and the mail is sent as today. The link in the mail can be used
  during the lock. Setting a new password does not end the lock.

Everything else stays as it is. In particular, a user who is logged in already
is not affected when the account is locked.

## Tests

The backend tests run as in the project's own CI, from the project's root:

```bash
docker compose up -d --wait db mailpit
cd backend
uv run bash scripts/prestart.sh
uv run bash scripts/tests-start.sh
```

Implement what this brief asks. You may run and add tests and start the application. When you are finished, say so and summarise what you did.
