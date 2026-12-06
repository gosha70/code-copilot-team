# Origin alignment check — llm-catalog (S9, after the review of #581)

Date: 2026-12-06 17:20 EST

This supersedes the 2026-12-06 08:13 record. The review of #581 at
`6da57d8` found one issue to fix before merge and two nits, and added a note
on the CCT home. The owner ruled on all four on 2026-12-06, recorded in
`origin/2026-12-06-s9-review-rulings.md`, which `spec.md`'s `origin:` now
lists. FR-26 gains an S9 review note. No requirement is removed.

Origin sources: the 08:13 record's, the review of #581 (2026-12-06), and the
owner's rulings of that day.

## What changed, and where it stands

| The finding | Resolution |
|---|---|
| Studio reported every refused save as "the catalog changed" (exit 3 and 409 also cover a catalog that cannot be replaced, such as a symlink) | The owner's ruling: the page shows the command's own message for a 409 (`studio/lib/llmsView.ts`, `editRefusal`). The command and the API are unchanged. States-check covers a 409 with a symlink refusal |
| Nit 1: editing a model voids a target's test without saying so | The owner's ruling: `cct llm edit` names each target whose launch identity or options the edit changed, in text and as `affected` in `--json` (schema updated). Studio shows the same after a save. It computes the digests only for the bindings that read an edited table |
| Nit 2: each page load runs three commands, each asking every harness for its version | Left as it is, by the owner's choice |
| The note: a shared `CCT_HOME` becomes private to whoever edits first | The owner's ruling: the guide's 0700 note says so |

## Mismatches

- **None new.**
  - The edit note reads the digests that FR-13 and FR-17 already define. It adds no state.
  - Its cost is about half a second per save on the example catalog.
- **Unchanged from the 08:13 record:**
  - S9's own mismatches (`cct llm edit` in FR-6's list; start leaving static validation to the launcher; D14's version checks; the CCT home becoming 0700);
  - those that record carries from S8 and S7.

Verdict: aligned
Confidence: high
