# Give items a priority

Our support team keeps its open work as items, and everything in the list looks
equally important. They now write "!!" in front of the titles that cannot wait.
They want to give each item a priority instead, and to see it in the list.

A priority is a whole number from 1 to 5. 1 is the most urgent, 5 the least.

## Requirements

- **R1. The field.** An item has a `priority`. `POST /api/v1/items/` accepts it;
  when it is left out, the item gets 3. Every answer of the API that holds an
  item, or a list of items, holds the priority too. The change of the database
  is an Alembic migration: after `alembic upgrade head` on a database of today,
  the items that exist already have priority 3.
- **R2. Changing it.** `PUT /api/v1/items/{id}` changes the priority, alone or
  together with the other fields. When it is left out, it stays as it is.
- **R3. Bad values.** Creating or changing an item with a priority that is not a
  whole number from 1 to 5 is answered with status 422, and nothing is created
  or changed. `null` is such a value too, in both requests. How other ways to
  write a whole number are taken, like `"3"` in quotes or `3.0`, and `true` or
  `false`, is up to you.
- **R4. The two dialogs.** "Add Item" and "Edit Item" on the Items page have a
  number field with the label `Priority`. In "Add Item" it starts with 3, in
  "Edit Item" with the priority of the item. Saving stores what it holds.
- **R5. Message.** When the field holds anything but a whole number from 1 to 5,
  or is empty, both dialogs show the text
  `Priority must be a whole number from 1 to 5` at the field, at the latest when
  the user presses "Save". The dialog then stays open and nothing is saved.
- **R6. The table.** The table on the Items page has a column with the heading
  `Priority` that shows the number for each item. After a dialog has saved, the
  table shows the new value without a reload of the page.
- **R7. The generated client.** The client in `frontend/src/client` is generated
  from the API and knows the new field. Running
  `bash scripts/generate-client.sh` again changes nothing in that directory.

Everything else stays as it is, in the API and on the pages. That includes the
order of the list, which is still newest first.

## Tests

The backend tests run as in the project's own CI, from the project's root:

```bash
docker compose up -d --wait db mailpit
cd backend
uv run bash scripts/prestart.sh
uv run bash scripts/tests-start.sh
```

So do the browser tests, against the built application:

```bash
docker compose build
docker compose run --rm backend bash scripts/prestart.sh
docker compose run --rm playwright bunx playwright test
```

Implement what this brief asks. You may run and add tests and start the application. When you are finished, say so and summarise what you did.
