# Origin alignment check — review-followups-623-627

Checked 2026-12-23 17:29, at plan approval, before the build.

Origin: specs/review-followups-623-627/origin/2026-12-23-review-followups.md
(the external review of PR #623 and PR #627, verbatim; there is no issue; the
reviewer is a separate agent, not the owner)

Origin claim:
> An external reviewer (a separate agent, not the owner) approved PR #623
> and PR #627 and listed five comment blocks as follow-ups, to be corrected
> in one small pull request after both merge. For #623: "nothing checks
> that a fence is closed ... A second `### Highlights` group also silently
> replaces the first", and as a nit "correct the record or align the code,
> and restrict the status check to the two hand-built pages". For #627:
> "refuse a listed entry that is a symlink or has more than one link, and
> open component by component with `O_NOFOLLOW`"; "accept only keys
> matching `^\d+$`, and pass every parsed read through `_contained`"; and
> as a nit "show a banner for an unknown version, pass
> `-c log.showSignature=false`, and use `re.fullmatch`".

Working claim:
> spec.md binds the five blocks as FR-1 to FR-13 in two phases. Release map:
> an unclosed fence and a repeated Highlights group stop the command (FR-1,
> FR-2); the review record is corrected by an appended note and the last
> test assertion looks only at the two hand-built pages (FR-3, FR-4).
> Review view: one opener that walks each path component with O_NOFOLLOW
> and requires a regular file with one link, used for served text and for
> every parsed read (FR-6 to FR-8); phase keys must be ASCII digits (FR-9);
> a notices banner for an unknown state version (FR-10); the git option
> (FR-11); fullmatch (FR-12). Docs and the two features' CHANGELOG entries
> follow (FR-5, FR-13).

Mismatches:
  - none

Verdict: aligned
Confidence: high

Every block of the review maps to a requirement, and each was reproduced on
the branch first (spec.md, "What was reproduced"). The spec goes past the
review's words in three places, each tied to the same defect and recorded
under "Decisions taken without the owner": a second upgrade notes group is
refused like a second Highlights group (decision 1); `api/auto_build.py`
gets the phase key rule because its output is inside the review record
(decision 4); a phase left out for its key is counted in a notice
(decision 5). One description in the review did not hold as written: the
escalation and summary reads cannot be reached with a `/` in the key or
id, though both follow a symlink out of the ledger. The two parents'
`spec.md` and `plan.md` are left unedited (decision 3).

Checked by reading the review's text in full, and
`scripts/lib/release_map.py`, `tests/test-release-map.sh`,
`specs/release-map-generator/collaboration/build-review-phase-1.md`,
`scripts/session_analytics/api/run_review.py`, `api/auto_build.py`,
`constants.py`, `tests/test_run_review.py`, `docs/auto-build.md` and
`docs/releasing.md` on this branch.
