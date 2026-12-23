---
feature_id: ide-review-view
date: 2026-12-23
status: final
phase: build
mode: review
subject_provider: claude
peer_provider: deepseek
peer_profile: deepseek
runner_fingerprint: ae8dc147cf1264834bab35d116b6ab96b06618f438763cde3a90621d78036dba
verdict: PASS
blocking_findings_open: 0
target_ref: feature/532-ide-review-view
rounds_completed: 2
attempt_count: 1
bypass: false
---

# Peer Review: ide-review-view — Build Phase

**Reviewer**: deepseek
**Scope**: both
**Rounds**: 2
**Verdict**: PASS

## Summary

The diff builds all seven tasks of US2: the review record types and two GET calls, the pure view module, the page with polling and evidence-on-click, the "Review →" link on run cards, the states-check block, and the browser/release-stack wiring. Round 1 findings are addressed (keyed remount, request-token guard, `||` fallbacks, duplicate-phase guard, nested-`<li>` guard, clearer messages). I found no blocking defects; a handful of correctness warnings remain around the evidence pane and polling lifecycle.

## Findings

- [warning] f-5a5f32fa: The evidence request token is a plain counter, but `open` is not guarded against a run change within the same mount: `RunReviewOf` is keyed on `key`, so a remount resets `asked`, but if `key` is empty (e.g. `useParams()` returns `{}` during a transition) the component mounts with `key=""` and `api.runReview("")` fires a request to `/api/runs//review`. The remount then discards it, but the request is still sent. (studio/app/runs/[key]/page.tsx)
- [warning] f-76117ce5: `setLast(data.report)` runs on every successful poll, replacing the object identity each time. `RunReviewView` re-renders on every poll (every 5s) even when nothing changed, and `pane` state is preserved but the `selected` highlight and evidence list re-render. Not a bug, but the `last && last.key === key` guard is now redundant since the component is keyed on `key` — the guard can never be false after a successful fetch for the current key. Harmless; note only. (studio/app/runs/[key]/page.tsx)
- [warning] f-34113bad: `refreshError` is computed as `data && !data.ok ? describeError(...) : error`. When a poll fails after a successful load, `useApi` may keep the previous `data` (ok) and set `error`; the expression then falls through to `error`, which is correct. But if `useApi` clears `data` on error, `last` still holds the old record and `refreshError` shows the error — also correct. The only gap: if `data` is `ok` but for a *different* key (shouldn't happen post-remount), `refreshError` is null and the stale `last` renders. Covered by the remount; note only. (studio/app/runs/[key]/page.tsx)
- [warning] f-66f0b94e: `selected` is `pane.body.id` for `text`, `pane.id` for `loading`/`error`. When a request errors, the previously highlighted file loses its highlight and the errored id is highlighted — reasonable. But when `pane.state === "idle"` after a run change (remount), `selected` is null — correct. No defect; note only. (studio/components/RunReview.tsx)
- [warning] f-387a6d40: The `seen` set is populated from `r.phases` including `null` (unnumbered phases). An orphan gate with `phase: null` is excluded from orphans (correct, it goes to the run group). But a phase entry with `n: null` and a gate with `phase: null` — the gate goes to the run group, not the unnumbered phase group, so an unnumbered phase's gates are never shown under that phase. This matches the record's semantics (phase gates have numeric phases) but is worth a comment. (studio/lib/reviewView.ts)
- [warning] f-53ffaf09: `+05:30` is returned verbatim as the zone label, producing `2026-12-20 11:52:05 +05:30`. That is correct and readable. A timestamp with `+0530` (no colon) also matches and is returned verbatim — fine. No defect. (studio/lib/reviewView.ts)
- [warning] f-ffb2e8ef: The guard `row.indexOf("<li", 3) < 0` checks for a nested `<li>` after the opening tag. But `row` is sliced from `html.lastIndexOf("<li", at)` to the first `</li>` after `at`. If a nested `<li>` appears *before* the anchor (impossible for a gate row) or the first `</li>` belongs to a nested list, the slice is short and the guard catches it. Correct as written. (studio/scripts/states-check.mjs)
- [warning] f-bbf9ac1e: `document.querySelector("a[href^=\"/runs/\"]")` picks the first link starting with `/runs/`. On the Runs page, the "Review →" links are `/runs/<key>`; but if any other link (e.g. a breadcrumb or a run detail link) starts with `/runs/` and appears earlier in DOM order, it could be selected instead. The Runs page currently has no such link before the cards, so it works today. (tests/release/ui_checks.sh)
- [warning] f-aa513e39: `#evidence button[data-evidence]` clicks the first evidence button. If the first listed evidence entry is `exists: false` it renders a `<span>`, not a button, so the selector skips to the next button — actually correct, since `button[data-evidence]` only matches present files. The check fails only if *no* present file exists. Good. (tests/release/ui_checks.sh)
- [note] f-92071990: The `page` field is declared and documented but never read by the client. It mirrors the server contract (covered by `test_run_review.py`), so it stays; note only. (studio/lib/api.ts)
- [note] f-0a8c6a40: `key={e.id ?? i}` — if two escalations share an id (malformed record), React warns. Same class as the findings key fix; low risk since escalation ids are driver-assigned. (studio/components/RunReview.tsx)
- [note] f-3165482b: `key={p.n ?? "?"}` — two unnumbered phases (`n: null`) would collide. The `gatesByPhase` fix dedupes phase numbers for gates, but `phasesSince` does not dedupe, so two `n: null` phases since the checkpoint would produce duplicate keys. (studio/components/RunReview.tsx)
- [note] f-21d38427: `/\bapi\.(\w+)/g` over the concatenated source matches `api.runReview` and `api.runEvidence` in the page, and also any `api.` mention in comments. The current sources have no other `api.` mentions, so the assertion holds; a future comment mentioning `api.setRunVerdict` would fail the check spuriously. (studio/scripts/states-check.mjs)
