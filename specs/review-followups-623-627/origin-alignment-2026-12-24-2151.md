# Origin alignment check — review-followups-623-627

Checked 2026-12-24 (UTC time in the file name) by the orchestrating session
of the batch (not by the owner). It replaces the earlier record, which went
stale when commit 6434358 changed spec.md.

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

What changed since the last record: FR-10 lists three notices of the review
page instead of two. The third says that a run is archived and that the
commands shown act on the project's current run. The page showed them
without saying so; the code review of the follow-ups to pull request #637
found it. It adds a notice of the kind FR-10 already describes and changes
nothing else about the page.

The verdict stands.
