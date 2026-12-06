# Origin alignment check — llm-catalog (S7, on S6 as merged)

Date: 2026-12-04 16:06 EST

Supersedes the 2026-12-04 08:40 record (S6, after the review of `ed86e29`)
and the 2026-12-01 17:10 record (S7). S6 merged as #560 (`2ec23ca`); the S7
branch takes in master by a merge, S6's last changes and #563 with it. What
the 17:10 and 10:09 records say of S7 stands, and what the 08:40 record
says of S6 stands; this record covers how S6's later changes meet Pi.

Origin sources: the 17:10 and 08:40 records', and the owner's rulings of
2026-12-03 and 2026-12-04 (`origin/2026-12-03-s6-recheck-rulings.md`).

## What changed, and where it stands

| S6's later change | For Pi |
|---|---|
| A launch window ends before the next launch's second; a Codex launch names its own provider and is matched by it; every session under a launch's provider id is stamped | Not in Pi's path: a Pi stamp is keyed by the session id the launcher chose and passed with `--session-id`, so no window and no launch stamp is waiting to be matched |
| A plain resume of an unstamped session whose file names a `cct-` provider is refused | Codex alone: `lss_rules` keeps Pi's own rules, and the refusal reads a Codex session file |
| The capture stub logs `capture_*` body fields (#563) | Merged beside S7's output-cap field in `verification/capture-stub.py`; both are logged |
| The count pins | llm-launch 306 (#563), llm-cli 225 (S7), llm-codex 137 (S6), llm-pi 113; `docs/repo-structure.md` now says 306 for llm-launch, which #563 raised in `tests/test-counts.env` alone |

## Mismatches

- **Unchanged since the 17:10 and 08:40 records:** the rulings, FR-14's single version for the table (4 with S7), managed settings not read, and the native notice for `--continue` printing only where stamps exist.

Verdict: aligned
Confidence: high
