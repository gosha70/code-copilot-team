# Download my items as a CSV file

Many of our users load their items into other programs: an archive, a search
index, a reporting tool. Today they write a small program that fetches the list
page by page. They want one address that gives them everything as a file. The file
is for programs that read it in, not for opening it in a spreadsheet.

This is a change to the API. The web pages will get a button for it in a later
piece of work and stay as they are for now.

## Requirements

- **R1. The file.** `GET /api/v1/items/export` answers a signed-in user with
  status 200 and a CSV file: the content type is `text/csv` with the charset
  `utf-8`, and the header `Content-Disposition` makes it a download
  (`attachment`) with the file name `items.csv`.
- **R2. Columns.** The first line holds the names of the columns:
  `id,title,description,created_at`. After it comes one record per item, with the
  columns in this order. The id is written as in the JSON answers. `created_at`
  is the same moment as in the JSON answers, in ISO 8601 with the offset from
  UTC, for example `2026-12-27T14:03:05.123456Z` or
  `2026-12-27T14:03:05.123456+00:00`. An item without a description has an empty
  field there. A user without items gets the first line only.
- **R3. Any text.** Titles and descriptions can hold commas, double quotes, line
  breaks and letters of any language. The fields are separated by commas and
  quoted as is usual for CSV (RFC 4180), so that a CSV reader gives back exactly
  the text that is stored. Nothing is added to a text or taken from it, also when
  it begins with a character like `=`: a guard against formulas in a spreadsheet
  would change the data and is not part of this work. The file is UTF-8 without a
  byte order mark.
- **R4. All items, newest first.** The file holds all items of the user, however
  many there are, in the order of the list: newest first.
- **R5. Whose items.** Everybody gets only the items they own. This is so for an
  administrator too, who sees the items of all users in the list. Without a login
  the answer is 401.
- **R6. Large exports.** Some users have several hundred thousand items, and the
  server must not hold all of them in memory. The file is sent while the items
  are read: the first records reach the user before the last ones have been read
  from the database. In numbers: when a user has received only the first records
  of an export of 200 MB and takes no more for the moment, less than half of the
  export has been read from the database.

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
