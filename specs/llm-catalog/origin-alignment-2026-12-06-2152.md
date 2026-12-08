# Origin alignment check — llm-catalog (S10, merged with master after #564)

Date: 2026-12-06 21:52 EST

This supersedes the 2026-12-06 20:38 record. Master moved after S10's
first merge: #564 (issue #540, batch 2 of the launch's environment
decisions) merged, and S10's branch has merged master again.

#564 changes tests, docs and the spec, and no script. It adds a "Batch 2
(account and identity)" note to FR-30: `ANTHROPIC_CONFIG_DIR` and the
workload identity federation settings stay on a `--llm` launch. That note
merged into `spec.md` without a conflict, beside S10's notes on FR-2,
FR-25 and FR-27. No requirement is removed, and none of S10's changes.

Origin sources: those of the 20:38 record, and #564 (the change to FR-30
it records was reviewed there). Nothing new from the owner since then.

## What changed, and where it stands

- **S10's delivery stands as the 2026-12-06 20:38 record and the
  2026-12-03 13:38 record list it.** Since then, the branch's own
  commits add:
  - `cct routing explain` names an llm profile's target and applies
    selection's gate (FR-25's display, task S10.6);
  - tests for a woken run on an llm profile, the delegate and reconcile
    launches, and a profile re-pointed to another model.

  Neither changes a requirement.
- **#564's FR-30 note** concerns the variables a selected claude-code
  launch keeps. A routed llm profile launches through that same launcher,
  so the note applies to routed launches as it does to any other, and
  needs nothing from routing.
- **The merge changed one count:** llm-launch is 321, from master. Master
  had left `docs/repo-structure.md` at 306; the merge sets it to 321 too.

## Mismatches

- **Carried by the 2026-12-06 20:38 record, unchanged.**

Every requirement #400 specifies is built; its slices S1 to S10 are each
their own pull request.

Verdict: aligned
Confidence: high
