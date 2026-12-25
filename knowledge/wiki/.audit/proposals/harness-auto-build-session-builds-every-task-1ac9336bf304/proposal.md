# Proposal: harness-auto-build-session-builds-every-task-1ac9336bf304

**Rationale:** The auto-build-loop skill now says that a build session builds every task of its group, that a cut is the owner's decision alone, and how the driver checks each phase's files against its task rows.

## workflows/auto-build-session-builds-every-task.md
**Action:** update  
**Rationale:** The guidance page replaced by a later accepted harness edit.

```markdown
---
page_type: workflow
slug: auto-build-session-builds-every-task
title: An auto-build session builds every task, and only the owner cuts
status: stable
last_reviewed: 2026-12-22
sources:
  - path: shared/skills/auto-build-loop/SKILL.md
    sha: 0f0ab140f3ffe1f5022d7b2ed975e2daf5cc0b9e
  - issue: 609
  - pr: 614
  - url: https://github.com/gosha70/wiki-studio/blob/e6490a6/specs/retros/cooldown-after-15.md
    retrieved: 2026-12-24
  - path: adapters/claude-code/plugin/skills/auto-build-loop/SKILL.md
    sha: 0f0ab140f3ffe1f5022d7b2ed975e2daf5cc0b9e
  - path: adapters/cursor/.cursor/rules/auto-build-loop.mdc
    sha: 0f0ab140f3ffe1f5022d7b2ed975e2daf5cc0b9e
  - path: adapters/github-copilot/.github/instructions/auto-build-loop.instructions.md
    sha: 0f0ab140f3ffe1f5022d7b2ed975e2daf5cc0b9e
  - path: adapters/pi/resources/skills/auto-build-loop/SKILL.md
    sha: 0f0ab140f3ffe1f5022d7b2ed975e2daf5cc0b9e
page_id: pg-5916e9873ab6426384ba48a41dcd944c
---

# An auto-build session builds every task, and only the owner cuts

## When to use this

Use this when you run the auto-build driver on a spec whose tasks.md, pitch or spec names a cut, a scope drop or a deferral, and when you read a phase that landed with fewer changed files than its task group lists.

## Steps

1. A build session builds every task of its `## US<n>:` group. It never takes a cut on its own reading of the cut's trigger.
2. A session that believes a task cannot or should not be built ends its final message with a line starting `AUTO-BUILD-INCOMPLETE:`, instead of reporting the phase done.
3. Before review, the driver compares the phase's changed files with the File(s) column of the group's task rows. A file never changed, or the `AUTO-BUILD-INCOMPLETE:` line, stops the phase as `incomplete_phase` under the `pr`, `merge` and `unattended` profiles; `advisory` records it and holds the hill scope. A group with no File(s) column is skipped with a note, so the check did not run for it: read the note before you trust the phase.
4. To take a cut, the owner commits a line in tasks.md: `<!-- cut: tasks 19,20,22 (owner, YYYY-MM-DD) -->`. Only rows and cut lines the owner wrote count.
5. To resume an `incomplete_phase` stop: build the missing tasks, or commit the owner's cut line.

## Verification

- The phase's diff changes every file of its uncut task rows.
- No phase is reported done while a task row without a cut line is unbuilt.
- `test.command` is green on the phase head.

## Related

- [workflows/origin-alignment.md](../workflows/origin-alignment.md)

## Evidence

- Change: The auto-build-loop skill now says that a build session builds every task of its group, that a cut is the owner's decision alone, and how the driver checks each phase's files against its task rows.
- Component: skill
- Accepted on: 2026-12-22
- Task: `issue: 609`
- Evidence: `pr: 614`
- Evidence: `url: https://github.com/gosha70/wiki-studio/blob/e6490a6/specs/retros/cooldown-after-15.md (retrieved 2026-12-24)`
- Evidence: `path: adapters/claude-code/plugin/skills/auto-build-loop/SKILL.md at 0f0ab140f3ffe1f5022d7b2ed975e2daf5cc0b9e`
- Evidence: `path: adapters/cursor/.cursor/rules/auto-build-loop.mdc at 0f0ab140f3ffe1f5022d7b2ed975e2daf5cc0b9e`
- Evidence: `path: adapters/github-copilot/.github/instructions/auto-build-loop.instructions.md at 0f0ab140f3ffe1f5022d7b2ed975e2daf5cc0b9e`
- Evidence: `path: adapters/pi/resources/skills/auto-build-loop/SKILL.md at 0f0ab140f3ffe1f5022d7b2ed975e2daf5cc0b9e`
- Reviewed by (the record's claim, not an approval): external review; the reviewed label and the merge by gosha70
```

## log.md
**Action:** append-log  
**Rationale:** Log the accepted harness edit.

```markdown
- 2026-12-22 — update auto-build-session-builds-every-task (workflow): accepted harness edit (skill)
```
