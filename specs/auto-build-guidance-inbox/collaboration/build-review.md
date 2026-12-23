---
feature_id: auto-build-guidance-inbox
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
target_ref: feature/575-auto-build-guidance-inbox
rounds_completed: 2
attempt_count: 1
bypass: false
---

# Peer Review: auto-build-guidance-inbox — Build Phase

**Reviewer**: deepseek
**Scope**: both
**Rounds**: 2
**Verdict**: PASS

## Summary

The Round 1 blocking finding (`where_detail`) is resolved: the function is defined at `scripts/lib/run-report.sh:74` and the committed-mode declined-note path renders correctly, as the new SC-7 test asserts. The US2 task group is fully built — `cct run note`, the Guidance report section, SC-7/SC-10 tests, docs, regenerated skill copies, repo-structure and changelog — and the counts are updated. I found no blocking issues; a few warnings and notes remain around the report's event parsing and the note-writer's edge cases.

## Findings

- [warning] f-56db3231: The report now reads `events.jsonl` via process substitution and parses each line with `fromjson? // null  (scripts/lib/run-report.sh)
- [warning] f-9136490f: The withheld-note row parses `^guidance ([0-9]+) phase ([0-9]+):` from the journal detail and `unique[]`s the pairs. If the same note is withheld in two different phases (e.g. a resume re-renders), the pair differs by phase and both rows appear — that is probably intended, but the `unique` is on `[k, phase]` not on `k`, so a note withheld twice in the same phase collapses to one row while a note withheld in two phases shows two. Confirm this is the intended dedup key; the doc says "each withheld copy" without specifying. (scripts/lib/run-report.sh)
- [warning] f-6e4a5303: The warning only fires when `state.json` exists and records `guidance.enabled: false`. For an `unattended` run whose `state.json` does not yet record `guidance.enabled: true` (the default is off for unattended), the command writes the note with no warning, even though the driver will ignore it. The doc says the command "warns, and still writes, when the run records that it does not read the inbox" — so this matches the doc, but a person leaving a note for an unattended run gets no signal that it will be ignored. (scripts/auto-build-note.sh)
- [note] f-2d417d6a: The probe loop treats `rc -eq 1` as "not ignored" and any other non-zero as "git cannot say". `git check-ignore` exits 128 outside a work tree or on a bad pathspec; the message "git cannot say whether ... is ignored" is accurate but the underlying cause (e.g. `$PROJECT_DIR` is a git dir but the inbox path is outside the work tree) is not surfaced. Minor diagnosability issue. (scripts/auto-build-note.sh)
- [note] f-2acbb993: As noted in Round 1 (f-2df474ae, deferred), the scriptlet keys note placement on file existence rather than phase markers. It is deterministic today because the driver's session order is fixed, but a future change to session count or order would silently move the notes and the assertions would fail confusingly. (tests/test-auto-build-loop.sh)
- [note] f-141d9369: The doc describes the mismatch journaling and the report's Withheld row, but does not state that the report parses the `guidance <k> phase <n>:` prefix of the journal detail. The builder added a code comment at the journal call (f-5f78ed1d fixed), but the doc-side coupling is still implicit. (docs/auto-build.md)
