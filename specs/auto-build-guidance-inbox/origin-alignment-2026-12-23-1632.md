# Origin alignment check — auto-build-guidance-inbox

Checked 2026-12-23, after the fixes for the external review of pull request
#628, by the orchestrating session of the batch (not by the owner). It
replaces the record of 00:15, which went stale when the review fixes edited
spec.md.

Origin: https://github.com/gosha70/code-copilot-team/issues/575 (no comments),
and the owner's standing instruction of 2026-12-22 for this batch.

Origin claim:
> A guidance inbox per run, read only at phase boundaries:
> `.cct/auto-build/<feature>/inbox/` takes plain markdown notes, written by
> hand or with `cct run note <feature> "…"`. At the start of each phase the
> driver moves pending notes into the ledger (`guidance/<n>.md`), journals a
> `guidance_received` event with a content hash, and passes them to the build
> agent as advisory context, clearly separated from the spec. The phase
> review sees the same notes. The run report (#570) lists every note and the
> phase that received it. Guidance can't change the frozen contract; a note
> asking for that is rejected and journaled, and the run continues. Notes are
> read only at phase boundaries, never mid-phase. The `unattended` profile
> ignores the inbox by default (opt-in per `automation.json`). Every note is
> in the ledger.

Working claim:
> specs/auto-build-guidance-inbox/{spec.md,plan.md,tasks.md} bind that as
> FR-1..FR-17. The inbox is `inbox/` in the run's ledger; `cct run note`
> writes to it; the driver takes notes in only immediately before a phase's
> build prompt is composed, copies each to `guidance/<k>.md`, records its
> SHA-256 in `state.json` and journals `guidance_received`; the same block,
> rendered from the ledger copies, goes to the phase's build and fix sessions
> and to its reviewers; the run report gains a Guidance section; `unattended`
> reads the inbox only with `guidance.enabled: true`; no note changes any
> input of any gate.

Mismatches:
  - none that drops or reverses a requirement of the issue. Five refinements
    are recorded in plan.md ("Where this differs from the issue"): copy then
    remove instead of move; "rejected" is a refusal by shape, a decline by
    the session that the driver journals, and gates that never read a note,
    with no intent filter; a stopped phase's restarted build session also
    reads the inbox; the phase's fix sessions see its notes; the opt-in flag
    sits in a `guidance` block with two bounds.
  - The issue speaks of notes a person leaves. The spec no longer says the
    notes come from a person: a session of the run, and the tests and
    reviewers the driver runs, can write to the inbox too, and the driver
    cannot tell. So the block is titled as notes from the run's inbox, and a
    note that arrived while the run was going is recorded and shown as one a
    session may have written (FR-10a). Such a note is still taken in,
    because leaving a note while a phase builds is the use the issue asks
    for. The review of the pull request showed the earlier claim was false.

Verdict: aligned
Confidence: high

What changed since the last record, all in spec.md and all in answer to the
review of #628:

- FR-10a is new (the `during_run` mark), with decision 11 and the "not
  enforced: who wrote a note" paragraph, which also names what the mark does
  not cover (a session that edits the ledger itself, a process left behind).
- FR-14: the block's wording (no claim that a person wrote the notes; a
  reviewer judges the diff as without notes, and a note never excuses a
  missing requirement, a removed or weakened test, or a changed check), and
  every kind of line break ends a quoted line.
- FR-10: a note already recorded is a duplicate only for the same phase,
  and its removal is journaled as `guidance_duplicate`.
- FR-15, FR-16, FR-17, FR-2 and SC-1, SC-5, SC-6, SC-8 follow: what the hash check
  does and does not catch, a quoted declined marker is not a statement, and
  what `cct run note` prints.

The working claim above still holds: where notes are left, when they are
taken in, what is recorded, who is given them, and that no gate reads one.
plan.md and tasks.md are unchanged.

Checked by re-reading issue #575 against the changed spec.md.
