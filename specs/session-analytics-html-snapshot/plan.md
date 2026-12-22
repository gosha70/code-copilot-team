---
spec_mode: full
feature_id: session-analytics-html-snapshot
risk_category: security
justification: |
  A new way for data to leave the machine, in a file that can be forwarded.
  Issue #571 asks for spec_mode full for that reason.
status: approved
date: 2026-12-20
issue: https://github.com/gosha70/code-copilot-team/issues/571
origin:
  issue: https://github.com/gosha70/code-copilot-team/issues/571
  user_messages:
    - "2026-12-20: 'Do then in the order of their ids' (#565, #571, #594)"
    - "2026-12-20: spec approved with its differences from the issue, all four views in one PR; session text only with --with-text"
  origin_claim: |
    Add an HTML snapshot export next to the CSV/Parquet slice:
    `session-analytics export --format html --view
    sessions|runs|routing|benchmark [--id …] [--out report.html]`. One
    self-contained file with no network fetches, inline CSS/JS, and data
    embedded as JSON. A banner with the export time, the store's dialect
    (never the DSN), the harness version and "snapshot, does not refresh".
    Views reuse Studio's read paths so the figures match, at round-trip
    precision. Hard privacy requirements: read only the redacted store,
    never raw transcripts; honour per-project redaction; collapse home
    prefixes; never embed the DSN, configured evidence roots or server-side
    set paths; redaction canaries in tests.
---

# Plan: share a Studio view as one HTML file (#571)

## Where this differs from the issue

| The issue says | This plan | Why |
|---|---|---|
| Inline CSS and JS | CSS only; `<details>` for drill-down | With no script, a policy of `default-src 'none'` proves the file fetches nothing, and stored text cannot run |
| Read only the redacted store | Session text is left out unless `--with-text` | The default mode, `code`, keeps people's prose |
| Views reuse Studio's read paths | They do, then copy a fixed list of fields | A field Studio gains later would otherwise be published by default |
| Read only the store | The `runs` view reads the ledgers, as Studio does | Runs are not in the store. Their error text is left out |
| (not mentioned) | Totals leave out opted-out projects | Otherwise `benchmark` publishes their cost and counts |

## Design

1. `scripts/session_analytics/snapshot/` (new package):
   - `views.py`: one function per view. It calls the function the API route
     calls, then `pick()`s the listed fields into a plain dict. `pick`
     raises on a listed field that is missing, so a renamed field fails a
     test instead of vanishing.
   - `page.py`: the dict to HTML. One helper writes a text node or an
     attribute, always escaped. The JSON is the text of a `<pre>`, escaped the
     same way. Nothing else writes markup from data.
   - `__init__.py`: `build(view, options, now) -> (html, left_out)`: policy
     once, view, scrub, page.
2. `api/dashboard.py`: `benchmark_correlation` and `benchmark_outcomes` take
   an optional `outbound_filter`, as `analyze_patterns` does. Without it
   their result is what it was.
3. Scrub: `benchmark_runner.routing_eval.redaction.scrub` over the whole
   dict, before the page is rendered, so the page and the JSON agree.
4. `cli.py`: the options, the refusals of FR-003, the atomic write.

## Fields per view

| View | List | With `--id` |
|---|---|---|
| `sessions` | id, copilot, project, model, phase, turn, tool and error counts, start, end, duration, active time, cost and its coverage, harness versions | the same, plus per turn: number, role, time, latency, sidechain, sentiment, quality, tool calls (name, status, duration, output length); tool usage; error types, reduced to a known class name or "redacted"; the preview with `--with-text` |
| `runs` | feature, profile, backend, branch, status, outcome, reason, phase, start, elapsed, caps, cost, phases (title, status, rounds, verdict, fix sessions), verifiers, escalation count, PR, human verdict | the same, plus event names and times, and earlier stops by reason |
| `routing` | per set: id, state, digests, tasks, arms, Pareto status, record count; the calibration state, gates and staleness | the report and the recommendations, as the API serves them |
| `benchmark` | coverage and per-result attempts, linked sessions, cost, average duration | not available |

## Test strategy

- The canary corpus through `capture_snapshot`, for every view, both with
  and without `--with-text`, added to `capture_all` so the floor tests cover
  it. The leak tests run with the scrub off, so that the field lists and
  the policy are what they prove. Like export, it is not in the coverage map
  of network senders.
- SC-002 to SC-005 as their own tests; `html.parser` from the standard
  library checks the structure.
- Before review, each view opened in a browser: `runs` from the owner's real
  ledgers, the others from a test store. The owner's own store predates the
  schema and only its owner may recreate it.

## Risks

- **A leak through a listed free-text field** (a phase title, a branch
  name). The scrub runs on every string, and the plan lists each one.
- **Figures that differ from Studio** when a project is opted out. That is
  intended; the banner says how many sessions were left out.
- **A large file.** `--limit` bounds the list, and one session's turns are
  the only unbounded part.

## Order

1. Page and banner. 2. `sessions`. 3. `benchmark`. 4. `runs`.
5. `routing`. 6. CLI and docs. One PR.
