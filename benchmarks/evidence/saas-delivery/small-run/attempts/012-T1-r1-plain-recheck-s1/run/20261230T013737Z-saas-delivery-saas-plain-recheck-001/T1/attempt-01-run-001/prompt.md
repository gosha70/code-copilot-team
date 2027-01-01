# Find items in a long list

Some of our customers now have several hundred items. `GET /api/v1/items/`
gives them back newest first, one page at a time, and that is all it does. To
find one item, the teams that use our API load every page and search on their
own side. We want the API to do this for them.

This is a change to `GET /api/v1/items/` only. The web pages will use it in a
later piece of work and stay as they are for now.

## Requirements

- **R1. Search.** There is a new optional query parameter `search`. With it,
  the list holds only the items whose title or description contains that text.
  Upper and lower case make no difference. The text is taken literally: a
  search for `100%` finds the items that contain `100%`, and a search for `a_b`
  the items that contain `a_b`. An empty `search` is the same as none.
- **R2. Sorting.** There are two new optional query parameters. `sort_by` is
  `created_at` or `title`, `sort_order` is `asc` or `desc`. When left out they
  are `created_at` and `desc`, which is the order of today. Titles are compared
  without regard to upper and lower case. Items whose titles are equal in that
  comparison come newest first, whichever the direction.
- **R3. Paging.** `skip` and `limit` work on the list as it is after searching
  and sorting.
- **R4. Limits and bad values.** `limit` can be 1 to 100 and is 100 when left
  out. `skip` can be 0 or more and is 0 when left out. `search` can be up to 100
  characters long. A value outside these limits, and a `sort_by` or
  `sort_order` that is not one of the values of R2, is answered with status 422.
- **R5. Count.** `count` in the answer is the number of all items that match the
  search, whatever page was asked for.
- **R6. Access.** Who may see which items does not change: a user finds and
  counts only their own items, an administrator the items of all users.

Everything else stays as it is, here and in the other endpoints: the shape of
the answer, who may call them, and what a request without the new parameters
returns.

## Tests

The backend tests run as in the project's own CI, from the project's root:

```bash
docker compose up -d --wait db mailpit
cd backend
uv run bash scripts/prestart.sh
uv run bash scripts/tests-start.sh
```

Implement what this brief asks. You may run and add tests and start the application. When you are finished, say so and summarise what you did.
