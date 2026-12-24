# Origin alignment check — auto-build-guidance-inbox

Checked 2026-12-23, before implementation.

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

Verdict: aligned
Confidence: high

Checked by re-reading issue #575 in full against spec.md, plan.md and
tasks.md, and the driver's phase start, prompt assembly, review context,
task check, config snapshot, resume paths and run report.
