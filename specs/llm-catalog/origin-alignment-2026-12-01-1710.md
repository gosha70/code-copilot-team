# Origin alignment check — llm-catalog (S7, after #560's review)

Date: 2026-12-01 17:10 EST

Supersedes the 2026-12-01 16:02 record (S6, after #560's review) and the
2026-12-01 10:09 record (S7). The S7 branch takes in S6's review fixes by a
merge, and #560's review has one consequence for Pi, which this record
covers; everything the 10:09 record says of S7 stands.

Origin sources: the 10:09 and 16:02 records', and the review of #560
(2026-12-01), which asked that its first point be checked for Pi as well.

## What changed, and where it stands

| The review's point, for Pi | Resolution |
|---|---|
| 1. The match's `date` dialect | Not in Pi's path: a Pi stamp is keyed by the id the launcher chose, and its session file is found by that id; no date is computed |
| 3. A launch stamp read for ever | Not in Pi's path: no launch stamp is waiting to be matched, and `--no-session` gets no stamp |
| 4. A fork established by its source's reply | Applies to Pi too: a fork's file holds its source's entries first, copied with their ids and times (`verification/pi-capture.md`, section 12). An entry whose id the source's file holds no longer promotes the fork; the FR-17 S7 note says so, and a suite check covers it |
| 5. What the guard sees | Pi's guard is an extension's `tool_call` handler, which blocks every call but the canary's `bash` command. That the handler is given `write` and `edit` calls too is documented, not observed: the installed package's `examples/extensions/protected-paths.ts` blocks them through `tool_call` |
| The turn limit across the probe's runs | Not in Pi's path: the guard counts in its own process, and each run is one |

## Mismatches

- **Unchanged since the 10:09 and 16:02 records:** the rulings, FR-14's single version for the table (S7 makes it 4), managed settings not read, and the native notice for `--continue` printing only where stamps exist.

Verdict: aligned
Confidence: high
