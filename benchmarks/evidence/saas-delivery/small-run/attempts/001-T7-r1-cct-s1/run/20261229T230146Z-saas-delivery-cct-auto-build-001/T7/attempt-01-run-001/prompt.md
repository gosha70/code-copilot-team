# Share an item with a colleague

An item belongs to one user, and besides an administrator nobody else can see
it. People who work together send each other screenshots of their items. The
owner of an item should be able to let a colleague look at it, and to end that
again. The colleague only looks: changing the item stays with its owner.

This is a change to the API. The web pages will use it in a later piece of work
and stay as they are for now.

In this text an item is *shared with* a user from the moment its owner, or an
administrator, gives that user access until the access is taken away.

## Requirements

- **R1. Sharing.** `POST /api/v1/items/{id}/shares` with the body
  `{"email": "..."}` shares the item with the user who has that email address.
  The answer has status 200 and holds that user's `user_id` and `email`. Sharing
  with the same user again is answered in the same way and changes nothing. An
  address no user has is answered with 404, the address of the item's owner
  with 400.
  `GET /api/v1/items/{id}/shares` lists the users the item is shared with, in
  the form of the other lists:
  `{"data": [{"user_id": "...", "email": "..."}], "count": 1}`.
- **R2. Reading.** A user can read an item that is shared with them, with
  `GET /api/v1/items/{id}`. `GET /api/v1/items/` gives them their own items and
  those shared with them in one list, newest first; `skip`, `limit` and `count`
  work on that whole list. An administrator's list still holds every item once.
- **R3. Mark.** Every item in an answer of the API has a new field
  `shared_with_me`. It is `true` when the item is shared with the user who asks,
  and `false` in every other case: for the owner, and for an administrator who
  sees the item only because they are an administrator.
- **R4. Only reading.** The owner of an item and an administrator can change and
  delete it, share it, list its shares and take access away. A user the item is
  shared with can do none of this, not even take away their own access, and gets
  status 403 for it. A user who has nothing to do with the item gets 403 for
  this and for reading it. For an item that does not exist the status is 404. A
  request without a login is answered with 401, on the new addresses too.
- **R5. Taking access away.** `DELETE /api/v1/items/{id}/shares/{user_id}` ends
  the sharing with that user and is answered with status 200, or with 404 when
  the item is not shared with them. It takes effect at once: with their next
  request the user can no longer read the item, and it is neither in their list
  nor in its count.
- **R6. Deleting.** Deleting still works as it does today when items are shared:
  an item can be deleted that is shared with somebody, and so can a user who has
  shared items or with whom items are shared, whether they delete themselves or
  an administrator does it. The items of other users stay. The access of a
  deleted user is gone with them: somebody who signs up later with the same email
  address does not get it.
- **R7. Existing data.** The change of the database is an Alembic migration.
  `alembic upgrade head` on a database of today keeps all users and items, and
  `alembic downgrade fe56fa70289e` (the newest revision of today) then gives
  back the tables of today, with the users and items still in them.

Everything else stays as it is, here and in the other endpoints.

## Tests

The backend tests run as in the project's own CI, from the project's root:

```bash
docker compose up -d --wait db mailpit
cd backend
uv run bash scripts/prestart.sh
uv run bash scripts/tests-start.sh
```

Implement what this brief asks. You may run and add tests and start the application. When you are finished, say so and summarise what you did.
