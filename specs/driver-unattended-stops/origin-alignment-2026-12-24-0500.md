# Origin alignment check — driver-unattended-stops

Checked 2026-12-24 by the orchestrating session of the batch (not by the
owner), after the code review of the built branch. It replaces the record of
02:00, which went stale when the review fix (commit 94d7ea7) corrected one
sentence of spec.md.

Origin: https://github.com/gosha70/code-copilot-team/issues/629 (no
comments), and the owner's standing instruction of 2026-12-24 for this batch.

Origin claim:
> Five things stopped an unattended auto-build run, or let a defect through,
> and each needed a person's hands; each can be fixed on its own. (1) A
> session's edit to `spec.md` or `plan.md` should not reach a driver commit.
> (2) A resume from an `origin_gate` park should commit the pending review
> artifact itself, or the park should commit it. (3) The fix prompt should
> name the pinned-count rule, and a `test_failure` after a review fix should
> give the session one fix attempt before it parks. (4) The breaker cannot
> tell "the code is not converging" from "the reviewer keeps moving";
> options to weigh: instruct the reviewer, or record in the park whether each
> round's blocking findings were new or repeated. (5) The docs site content
> step should skip code spans and `check-doc-accuracy.sh` should include it.
> Smaller: a session cannot edit files under `claude_code/.claude/`, and
> `cooldown-supervisor.sh` always launches with `--resume`.

Working claim:
> specs/driver-unattended-stops/{spec.md,plan.md,tasks.md} bind items 1, 2
> and 3 as FR-1 to FR-15 (a session's uncommitted edit to the spec files is
> put back and journaled, and the prompts say so; the `origin_gate` resume
> commits the stopped phase's review record; one test-fix session follows a
> test failure after a review fix, and the review-fix prompt states the
> count rule in general words). Item 4 is bound as FR-16 to FR-18 by the
> second of the issue's two options: per-round counts of new and repeated
> blocking findings in the `review_breaker` stop. Item 5 is bound only as a
> paragraph in the guide (FR-19).

Mismatches:
  - Item 4's first option (instructing the reviewer) is not built; the issue
    offers the two as options to weigh, and the spec says the first is the
    owner's decision.
  - Item 5's two code changes (the site content step, the docs gate) are not
    built; the spec says so and why.
  - The two smaller items are not built; the spec says so and why.
  - Item 3's prompt sentence does not name this repository's two count
    files, because the driver builds other projects too.
  - Because of these, the pull request closes no issue (`pr.closes` is
    `"none"`), and spec.md lists what stays open.

None of these reverses anything the issue asks for; each is a part left
for the owner, stated in the spec ("What stays open in issue #629") and in
plan.md ("Where this differs from the issue"). The issue itself says each
item can be fixed on its own.

Verdict: aligned
Confidence: high

Checked by re-reading issue #629 against spec.md, plan.md and tasks.md, and
by reproducing items 1 to 4 on this branch with the driver suite's mocks
(plan.md, "What was confirmed on this branch first").

What changed since the last record: one sentence in decision 2 of spec.md.
It said a phase whose task is to edit its own plan "will stop at the task
check". The code reviewer ran that case and it is not what the driver does
under every profile. The sentence now says: the edit is lost and the task
check reports it, as a stop (`incomplete_phase`) under `pr`, `merge` and
`unattended` and as a note (`task_check_noted`) under `advisory`; and a phase
that changed nothing else stops before the task check, under every profile,
because there is nothing to commit. The guide's matching sentence was
corrected with it. No requirement changed: this is what FR-1 to FR-6 and
the existing task check already did; the sentence described it wrongly.

Also since the last record, in the code and not in the spec: the per-round
counts of FR-16 to FR-18 are now `null` whenever a round's findings file is
not exactly one JSON object, which is a stricter reading of FR-18's "missing
or unreadable" and changes no stop.

The verdict stands.
