# Tell another system when items change

Some of our customers keep a copy of their items in a system of their own. To
keep it up to date they ask our API every few minutes whether something has
changed. We want to tell them instead: when an item is created, changed or
deleted, the application sends a message to a URL (a webhook). One URL for the
whole installation is enough.

This is a change to the backend and its settings. The backend sends the messages
itself: we do not want to run another service for this. The web pages stay as
they are.

## Requirements

- **R1. Settings.** There are two new settings: `WEBHOOK_URL`, the address the
  messages go to, and `WEBHOOK_SECRET`, the key they are signed with. They are
  set in `.env` like the others, and `compose.yml` hands them to the backend
  container as environment variables of the same names. The webhook is on when
  both have a value. Otherwise nothing is sent, and the application starts and
  works as it does today.
- **R2. Events.** Each successful `POST /api/v1/items/`,
  `PUT /api/v1/items/{id}` and `DELETE /api/v1/items/{id}` sends one event,
  whoever made the call. An event is an HTTP `POST` to `WEBHOOK_URL` with the
  content type `application/json`. Its body is a JSON object with these fields:
  - `id`: a text that is different for every event;
  - `event`: `item.created`, `item.updated` or `item.deleted`;
  - `occurred_at`: the time of the change, in ISO 8601 with a time zone;
  - `item`: the item with the fields and values the API returns for it (`id`,
    `owner_id`, `title`, `description`, `created_at`), as it is after the
    change. For a deleted item, as it was before.

  A call that is refused or fails sends nothing. Items that disappear because
  the account of their owner is deleted send nothing either.
- **R3. Signature.** Each request has the header `X-Webhook-Signature`. Its value
  is `sha256=` followed by the HMAC-SHA256 of the request body in lower-case
  hexadecimal digits, with `WEBHOOK_SECRET` as the key. It is computed over
  exactly the bytes that are sent as the body.
- **R4. Tries.** An event is delivered when the receiver answers with a status of
  200 to 299. When it answers with a status of 500 or higher, has not answered
  after 5 seconds, cannot be reached, or closes the connection without an
  answer, the event is sent again after a pause of about one second, with three
  tries in all. After any other answer, such as a 400 or a 404, there is no
  further try. Every try of an event sends the same body.
- **R5. The API does not depend on the receiver.** The call that changed the item
  gets the same answer whether the receiver works, is slow, answers with an
  error or cannot be reached. It is answered within 3 seconds, also when the
  receiver answers nothing at all.
- **R6. Events that are given up.** When an event is not delivered, after the
  third try or after an answer that allows no further try, the application
  writes a line with the `id` of the event to its log. The event is then
  dropped.

Events need not survive a restart of the application, and they may arrive in
another order than the changes were made.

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
