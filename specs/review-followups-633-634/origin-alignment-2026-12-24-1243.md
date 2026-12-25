# Origin alignment check — review-followups-633-634

Checked 2026-12-24 12:43, at plan approval, before the build.

Origin: specs/review-followups-633-634/origin/2026-12-24-review-followups.md
(the external review of PR #633 and PR #634, verbatim; there is no issue; the
reviewer is a separate agent, not the owner)

Origin claim:
> An external reviewer (a separate agent, not the owner) approved PR #633
> and PR #634 and left five comments as follow-ups, to be corrected in one
> small pull request from master after both merged. For #634: "in
> `session_discard_spec_edits`, also restore every tracked file in the spec
> directory matching `s[0-9]*-plan.md` / `s[0-9]*-spec.md` whose prefix is
> `s` plus digits only, and name them in `spec_files_rule`"; "before the
> checkout, write `git diff HEAD -- "$rel"` to a file in the phase's ledger
> directory and name that file in the journal line"; "build the message
> from the files that existed, or refuse the resume when the named record
> is missing"; and for `git mv plan.md plan2.md`, "none needed now; note it
> under 'Known and left alone'". For #633: "when
> `fm_top_field "$INC_PLAN" "origin"` is non-empty, print a second line".
> The owner's order: "the increment-file restore is the one item that
> matters; the four nits can ride along."

Working claim:
> spec.md binds the five comments as FR-1 to FR-15 in one phase. Comment 1:
> the driver puts back, beside spec.md and plan.md, every increment
> -plan.md and -spec.md HEAD has, by the gates' prefix rule, and the prompt
> rule names them (FR-1 to FR-5). Comment 2: the file's diff against HEAD is
> written to the phase directory before the put-back and named in the
> journal (FR-6 to FR-9). Comment 3: the resume's journal line names the
> paths its commit holds (FR-10, FR-11). Comment 4: recorded in the guide
> as known and left alone (FR-12). Comment 5: the origin gate's second line
> for an inline increment origin, exit codes unchanged (FR-13, FR-14). Docs
> and the two features' CHANGELOG entries follow (FR-15).

Mismatches:
  - none

Verdict: aligned
Confidence: high

Every comment maps to a requirement, and each was reproduced on the branch
first (spec.md, "What was reproduced"). Where the review offered a choice or
left one open, the spec took the smaller one and recorded it under
"Decisions taken without the owner": the resume's message is built from the
commit instead of refusing the resume (decision 2); `s<N>-tasks.md` is not
put back (decision 1); `validate-spec.sh` keeps passing an inline increment
origin (decision 3); the kept diff is not added to the review view's
evidence list (decision 4). The spec goes past the review's words in two
places, both tied to the same comments: a comment at each of the three
places that test the increment prefix plus a test of the driver against the
origin gate (FR-5), and the reverse case of comment 3, where only the record
is committed, which the same change corrects.

Checked by reading the review's text in full, and
`scripts/auto-build-loop.sh`, `scripts/check-origin-alignment.sh`,
`scripts/validate-spec.sh`, `tests/test-auto-build-loop.sh` ("#629"
section), `tests/test-origin-alignment.sh`,
`specs/increment-spec-artifacts/spec.md`,
`specs/driver-unattended-stops/spec.md`, `docs/auto-build.md` and
`scripts/session_analytics/config_data/run-evidence.json` on this branch,
and by running the five reproductions.
