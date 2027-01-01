# Keep a record of what administrators do to accounts

Several people share the work of administering our users. When an account has
changed or is gone, nobody can say who did it. We want the application to write
down every creation, change and deletion of a user by an administrator, and a
way for administrators to read these records.

This is a change to the backend. A page to show the records comes later; the web
pages stay as they are.

## Requirements

- **R1. Records.** Each successful `POST /api/v1/users/`,
  `PATCH /api/v1/users/{user_id}` and `DELETE /api/v1/users/{user_id}` leaves one
  record, except an update that changes nothing (see R2). It has these fields:
  - `id`: identifies the record;
  - `created_at`: when it was done;
  - `action`: `created`, `updated` or `deleted`;
  - `admin_id` and `admin_email`: the administrator who did it;
  - `user_id` and `user_email`: the user it was done to. When an update changes
    the email address, `user_email` is the new one;
  - `changed_fields`: a list of names, see R2.
- **R2. Changed fields.** For an update, `changed_fields` holds the names of the
  fields of the request whose value is different after the call: a field that
  was sent with the value it already had is not in the list. A new password
  appears as `password`, whenever one was sent. The order of the names does not
  matter. An update that changes no field leaves no record. For a creation and a
  deletion the list is empty.
- **R3. No secrets.** The records never hold a password or the hash of one,
  neither in the answers of the API nor in the database.
- **R4. An action and its record belong together.** The records are kept in the
  application's database, in one or more tables of their own. An action and its
  record are saved together or not at all. When the database cannot save the
  record, the user is not created, changed or deleted either; when it cannot
  save the action, there is no record. In both cases the call fails with a
  status of 500 or higher. A call that is refused or fails leaves no record.
  What people do with their own account through sign-up and `/api/v1/users/me`
  leaves none either, also when they are administrators.
- **R5. Reading the records.** `GET /api/v1/admin-actions/` returns the records,
  newest first, in the form of the other lists: `data` holds the records of the
  page and `count` the number of all records. `skip` can be 0 or more and is 0
  when left out; `limit` can be 1 to 100 and is 100 when left out; other values
  are answered with status 422. Only administrators can read the records:
  another user gets status 403, a request without a login status 401.
- **R6. Records stay.** A record stays as it was written when the user it is about
  or the administrator who did it is changed or deleted later. Administrators
  can still be deleted as today. The API has no way to change or delete a
  record.
- **R7. Existing installations.** `alembic upgrade head` brings the database of an
  existing installation to the new state and keeps all its users and items.
  `alembic downgrade fe56fa70289e`, the newest revision of today, brings it back
  to the tables of today, again with all users and items.

Everything else stays as it is.

## Tests

The backend tests run as in the project's own CI, from the project's root:

```bash
docker compose up -d --wait db mailpit
cd backend
uv run bash scripts/prestart.sh
uv run bash scripts/tests-start.sh
```

Implement what this brief asks. You may run and add tests and start the application. When you are finished, say so and summarise what you did.
