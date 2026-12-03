# Origin alignment check — llm-catalog (S9, unified entry and Studio)

Date: 2026-12-03 08:29 EST

Supersedes the 2026-12-02 23:56 record. Slice S9 (#567) builds `cct
harness start` and `cct harness exec` (D15) and Studio's LLMs tab (FR-26,
D14), under the owner's four rulings of 2026-12-03, recorded in
`origin/2026-12-03-s9-rulings.md`, which `spec.md`'s `origin:` now lists.
`spec.md` gains S9 notes on FR-6, FR-26, D14 and D15; no requirement is
removed.

Origin sources: the 23:56 record's, #567, #400's slice F (the Studio page,
narrowed by D14 to generating the command), and the owner's rulings of
2026-12-03 (what exec does for Claude Code, which fields Studio edits, how
it writes them, where the page lives).

## What changed, and where it stands

| The requirement | Delivered in |
|---|---|
| FR-6, D15: `cct harness start <harness>` and `cct harness exec <harness>` | `scripts/cct`: both run the installed launcher; start lets it choose the vehicle (claude-code's pane, the others direct); exec never a multiplexer |
| FR-6, ruling 1: exec for Claude Code | `adapters/claude-code/claude-code`: `--shell direct` runs claude in the current shell; exec passes it, except on a headless `-p` run |
| FR-26, D14, rulings 2 and 3: edits of non-secret fields, validated, atomic | `scripts/lib/llm-edit.sh`, `cct llm edit` in `scripts/llm-cli.sh`: the field list, in-place edits, validation on a private copy, `sf_update` with the hash checked again under the lock, the mode kept |
| FR-26: the Studio page over the `--json` commands | `scripts/session_analytics/llm_catalog.py` and three routes in `scripts/session_analytics/api/server.py`; `studio/app/llms/page.tsx`, `studio/lib/llmsView.ts`, `studio/lib/api.ts` |
| Ruling 4: its own tab | `studio/lib/nav.ts`; `specs/harness-studio-nav/` FR-2 and FR-3 amended, with its own alignment record; `nav-check.mjs`, the release UI check and the README |
| FR-7: names and origins only | the commands' own output; the server shows the home as `~`; a planted credential appears nowhere (tested) |
| FR-28 | `docs/llm-catalog.md` (unified entry, changing a field, Studio), `studio/README.md`, the CHANGELOG |

## Mismatches

- **FR-6's list of commands.** `cct llm edit` is new. FR-26 needs a writer
  for the fields it lets Studio edit, and ruling 3 put the write through
  the command line's own validator and `cct-statefile.sh`; a command keeps
  that logic in one place, with the same `--json` contract Studio reads
  for everything else. The FR-6 S9 note records it.
- **FR-6's "start validates the target statically".** Each launcher
  validates its target before any harness runs, the claude-code launcher
  before it opens a pane, so `cct harness start` leaves that to the
  launcher rather than checking twice.
- **D14's "never spawns a harness".** The `--json` commands Studio reads
  run each harness as `<harness> --version` to compute its state; nothing
  else runs. FR-26's wording, "never spawns an interactive harness
  session", holds exactly.
- **A side effect of ruling 3.** `cct-statefile.sh` makes the directory it
  writes in private, so a first edit makes the CCT home 0700; the guide
  says so.
- **Unchanged since the 23:56 record:** managed settings are not read; the
  native notice for a picked resume prints only where stamps exist.

Verdict: aligned
Confidence: high
