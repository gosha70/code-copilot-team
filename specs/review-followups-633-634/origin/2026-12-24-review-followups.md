# Review follow-ups for PR #633 (increment spec artifacts) and PR #634 (driver stops)

This is the origin of the work: there is no GitHub issue for it. An external
reviewer (a separate agent, not the owner) reviewed both pull requests on
2026-12-24, approved both (#633 at `15f8b7e`, #634 at `d9ccf43`), and left the
five comments below as follow-ups. Both pull requests are merged (`ef58461`
and `3c1c0d8`). The reviewer's advice on order, which the owner passed on:
merge both, then fix these in one small pull request branched from master;
"the increment-file restore is the one item that matters; the four nits can
ride along. It touches the driver, so it needs the full driver suite and the
pinned count moved again." The text between the rules is the reviewer's,
verbatim. Issue #629 stays open whatever this pull request does; issue #631
is closed by PR #633.

---

## Comments for #634

**Should fix (follow-up, not blocking)** — `scripts/auto-build-loop.sh`, line 461

`SPEC_FILES_OWNED=(spec.md plan.md)`

**Issue:** PR #633 makes the origin gate also date `s<N>-plan.md` and `s<N>-spec.md`. This list does not include them. Once both PRs are merged, a session's edit to `s2-plan.md` lands in the phase commit, the alignment record becomes stale, and the run stops at `origin_gate` — the stop this PR removes for the base files.

**Fix:** in `session_discard_spec_edits`, also restore every tracked file in the spec directory matching `s[0-9]*-plan.md` / `s[0-9]*-spec.md` whose prefix is `s` plus digits only, and name them in `spec_files_rule`.

**Nit** — `scripts/auto-build-loop.sh`, lines 468-470

`if git -C "$PROJECT_DIR" checkout HEAD -- "$rel" >/dev/null 2>&1; then`

**Issue:** the session's edit is thrown away and only the file name is journaled. If the session's final message does not repeat what it wanted changed, the owner cannot see the proposal.

**Fix:** before the checkout, write `git diff HEAD -- "$rel"` to a file in the phase's ledger directory and name that file in the journal line.

**Nit** — `scripts/auto-build-loop.sh`, line 7110

`journal "review_record_committed" "phase $n: $rec and $SPEC_REL/collaboration/build-review.md committed ..."`

**Issue:** when the record the ledger names is missing, only `build-review.md` is committed, but this line still says both were.

**Fix:** build the message from the files that existed, or refuse the resume when the named record is missing.

**Nit** — `scripts/auto-build-loop.sh`, lines 462-475

`session_discard_spec_edits()`

**Issue:** after a session runs `git mv plan.md plan2.md`, `plan.md` is restored but the staged copy `plan2.md` remains and lands in the phase commit.

**Fix:** none needed now; note it under "Known and left alone", or unstage and remove an added file whose content matches the restored one.

## Comment for #633

**Nit** — `scripts/check-origin-alignment.sh`, lines 306-310

`echo "  ✗ $FEATURE_ID: $P-plan.md origin: must include at least one of issue, urls, transcripts" >&2`

**Issue:** an increment whose origin is written inline — `origin: { type: internal, reason: x }` or `origin: { issue: 631 }` — passes `validate-spec.sh` and then fails here with this message. It does not say that an increment has no `internal` exemption or that only the block form is read.

**Fix:** when `fm_top_field "$INC_PLAN" "origin"` is non-empty, print a second line: "an increment's origin must be the block form with an issue, urls or transcripts; type: internal is not accepted for an increment".

---
