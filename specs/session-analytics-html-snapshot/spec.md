---
spec_mode: full
feature_id: session-analytics-html-snapshot
risk_category: security
status: approved
date: 2026-12-20
issue: https://github.com/gosha70/code-copilot-team/issues/571
---

# Spec: share a Studio view as one HTML file (#571)

Studio works only on the machine that holds the store. This adds an export
of one view as a single HTML file: it opens without the API, says when it
was taken, and does not refresh. The file can be forwarded to anyone, so
what may enter it is a fixed list, not whatever Studio shows.

## User Scenarios

### US1: Show a teammate a result (Priority: HIGH)

**Given** a store with sessions, auto-build runs, benchmark results or
routing evidence
**When** I run `session-analytics export --format html --view <view> --out report.html`
**Then** I get one file that opens in a browser with no network, and whose
figures are the ones Studio shows

### US2: Know what the file is (Priority: HIGH)

**Given** a snapshot someone sent me
**When** I open it
**Then** the first thing I see is when it was taken, that it does not
refresh, what it contains and what was left out

### US3: Share without leaking (Priority: HIGH)

**Given** a store with session text, home paths, error output and a project
opted out since ingest
**When** I export any view
**Then** none of that is in the file, unless I asked for session text, which
then leaves under each project's current redaction mode

## Requirements

### The command

- **FR-001**: `export --format html` MUST require `--view
  sessions|runs|routing|benchmark` and write one file to `--out`, or to
  stdout without it, as a CSV table does.
- **FR-002**: `--id` MUST narrow a view to one session, run or evidence set.
  An unknown id fails and writes nothing. `benchmark` takes no `--id`.
- **FR-003**: `--view` without `--format html`, and `--table` or `--raw`
  with it, MUST be refused. There is no raw snapshot.
- **FR-004**: `--limit` MUST bound the `sessions` list (default: the
  search default, 50), and the page MUST say "showing n of m" when it does.

### The file

- **FR-005**: The file MUST make no network request: no script, no remote
  font, image or style, and a Content-Security-Policy of `default-src
  'none'` with inline styles only. A link to a pull request is the one
  outside reference, and it is `https` or left out.
- **FR-006**: The page MUST be rendered when it is exported, with every
  value escaped. It MUST also carry its data as JSON, in a block that no
  value can close.
- **FR-007**: A banner MUST give the export time in UTC, the store's
  dialect, the CCT version, "Snapshot, does not refresh", the view and its
  filters, whether session text is included, and how many sessions were left
  out because their project opted out.
- **FR-008**: Figures MUST come from the functions Studio's API calls, and
  the JSON MUST keep them at full precision. Where the page shows a rounded
  figure Studio also rounds, the JSON has the exact one.
- **FR-009**: The same store, options and time MUST give the same bytes.

### What may enter it

- **FR-010**: Each view MUST copy named fields into the file from a fixed
  list. A field that is not listed, one Studio gains later included, does
  not enter the file.
- **FR-011**: The snapshot MUST apply each project's current settings
  through `OutboundPolicy`, as export, MCP and Ask do: nothing from an
  opted-out project, its sessions taken out of totals and averages too.
- **FR-012**: Session text MUST be left out by default. `--with-text` adds
  the stored turn previews, and only those, each under its project's current
  redaction mode.
- **FR-013**: These MUST NOT enter the file under any option: archived full
  turn text, tool inputs and outputs, error messages, the first line of an
  error stored as its type, feedback and analysis text, developer ids,
  file paths a tool touched, and transcript paths.
- **FR-014**: The `runs` view MUST leave out recorded error text: the detail
  of a stop, event details, probe and fallback errors, and the triage
  report. It gives the reason, the phase and the event names, as a committed
  run report does (#570). It refuses when the project that holds the run
  ledgers is opted out.
- **FR-015**: The file MUST NOT contain the DSN, the store's path, the
  configured evidence, benchmark, calibration or ledger roots, or a path
  built from one.
- **FR-016**: Every string MUST pass the scrub routing evidence is published
  through: known secret patterns removed, and the home directory written as
  `~`.

### Failing safely

- **FR-017**: A file is written whole or not at all, readable by its owner
  only. On any failure the command exits non-zero and leaves an existing
  file as it was.
- **FR-018**: With `--out`, one stderr line MUST say what was left out, in
  counts only, as the CSV export does.

## Constraints

- Read-only. No raw transcript is opened, no store or ledger is changed, no
  new dependency, no schema change, no new configuration key.
- CLI only: no API route, no Studio button.
- The CSV and Parquet exports do not change.
- Studio's payloads and what each redaction mode removes do not change.

## Success Criteria

- **SC-001**: The canary corpus (#457) reaches no snapshot of any view
  without `--with-text`, in any redaction mode, the mode `none` included.
  With it, only what the mode keeps in a turn preview does.
- **SC-002**: A test plants a home path, a secret, the DSN, each configured
  root, `</script>` and an HTML tag in every stored text field; none reaches
  the file as such.
- **SC-003**: A field added to a Studio payload in a test does not appear in
  the file.
- **SC-004**: For each view, the figures in the file's JSON equal the API's
  for a store with nothing opted out.
- **SC-005**: A parse of every view finds no script, no `src`, and no link
  other than an `https` pull request.

## Not included

- Screenshots, hosting, a Studio button, sorting or filtering in the file.
- Charts. The views are tables and figures.
- More than one view, or a comparison of two snapshots, in one file.
