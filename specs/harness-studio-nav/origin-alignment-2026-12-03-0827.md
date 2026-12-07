# Origin alignment check — harness-studio-nav (amended by #400 S9)

Date: 2026-12-03 08:27 EST

Supersedes `origin-alignment-2026-10-28-2330.md`. Slice S9 of #400 (#567)
adds a Studio tab, "LLMs", at `/llms`, on the owner's ruling of 2026-12-03
(`specs/llm-catalog/origin/2026-12-03-s9-rulings.md`, which `spec.md`'s
`origin:` now lists): "Its own tab, 'LLMs'", a top-level tab beside Routing
that amends this spec.

Origin sources: the 2330 record's (the owner's direction of 2026-10-28: a
harness console grouped by the AI SDLC, every existing tab kept, none
hidden), and the ruling above.

## What changed, and where it stands

| The requirement | Amended to | Checked by |
|---|---|---|
| FR-2: the groups and their items, in order | Development holds `/llms` as `LLMs` after `/routing` | `node studio/scripts/nav-check.mjs FR-2` |
| FR-3: the routes the nav reaches | Thirteen: the twelve from before the regroup, and `/llms`; no other route added, removed or redirected | `node studio/scripts/nav-check.mjs FR-3` |
| FR-5: the release gate's pairs | Unchanged in text; `tests/release/ui_checks.sh` also checks `/llms:LLMs` | `node studio/scripts/nav-check.mjs FR-5` |

`verification.yaml` carries the new FR-2 and FR-3 statements and their
recomputed `statement_sha`. FR-6's binding was stale before this change:
`24e084e` reworded FR-6 in `spec.md` without regenerating it, so admission
(`vc_capture_validated`) refused the artifact; it is regenerated here, and
the artifact validates. `docs/repo-structure.md` still named the old product
(FR-6's nav check failed on it, outside CI); it now says Harness Studio.

## Mismatches

- **FR-3's "no route added".** It was the regroup's promise that no URL
  changed. A later feature adding a tab, on the owner's ruling, amends it
  rather than breaking it; the amended text names the one route added and
  why, and keeps the promise for every other route.
- **The direction's spine.** The LLM catalog chooses the model a harness
  session runs on, which is development work, so the tab sits in
  Development, beside Routing.

Verdict: aligned
Confidence: high
