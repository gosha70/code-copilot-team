# Origin alignment check — visual-local-consistency

Checked 2026-12-22, after planning, before the build.

Origin: issue #573, "visual-review rubric — local consistency check for
components added to an existing screen" (read in full; it has no comments).

Origin claim:
> Add a rubric item, Local consistency, applied when a phase modifies an
> existing screen. The harness records which routes changed in this phase
> (from the diff, or the phase's declared scope) and captures a before
> screenshot from the phase base alongside the after. The critic compares
> new and changed regions against neighbouring existing components on the
> same screen: surface treatment, type roles, spacing rhythm, iconography,
> chart palette. Findings triage like the others
> (Blocker/High/Medium/Nitpick). An inconsistency with a deliberate
> DESIGN.md change is reported, not failed. Use the before render only on
> routes the phase changed. Skip the item when the phase declares a redesign
> scope. Additive rubric item. spec_mode lightweight.

Working claim:
> The spec adds the rubric item to the skill, the agent critic and the
> DESIGN.md template; the harness takes the changed routes
> (`CHANGED_ROUTES`), renders each from the phase base (`BASE_URL`) into
> `before/` beside the after, sends one before image per changed route to
> the vision critic, records triaged findings under `localConsistency`,
> fails on Blocker/High, reports a finding that follows a recorded
> DESIGN.md change, and skips the item under `PHASE_SCOPE=redesign`. With no
> changed route nothing is rendered or added.

Mismatches:
  - The harness is given the address of a running phase-base instance; the
    second boot is done by the agent from a throwaway worktree, by the
    skill's recipe. The issue's "second boot of the phase base" is kept, by
    a different actor. Recorded as decision 1 in spec.md.
  - The changed routes are declared, not derived from the diff inside the
    harness. The issue allows either. Decision 2.
  - The item is not run in the driver-owned visual gate. The issue does not
    ask for it there. Decision 5.

Verdict: aligned
Confidence: high

Checked by re-reading issue #573 against spec.md and plan.md.
