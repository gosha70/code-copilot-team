# Tasks: visual-review rubric item "Local consistency" (#573)

Contracts are in `plan.md`; requirements in `spec.md`. Each phase leaves
`test.command` of `automation.json` passing.

## US1: The harness captures the before render and carries the findings

Read first: `plan.md` sections "Design" (config, `feedback.ts`, `runner.ts`)
and "Test strategy"; `spec.md` FR-1 to FR-15 and AC-1, AC-2.

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 1 | | Types, `adoptLocalFindings`, and `composeFeedback` with the optional `localConsistency` (FR-12 to FR-15) | `shared/templates/ui-harness/harness/src/feedback.ts` | build | [ ] |
| 2 | | Read `CHANGED_ROUTES`, `BASE_URL`, `PHASE_SCOPE`; the refusals of FR-3; ignore them under a driver request (FR-4); empty `before/` at start (FR-7); the before capture (FR-5, FR-6, FR-8); `critique-request.json` (FR-9); the vision request, prompt and answer (FR-10, FR-11, FR-13) | `shared/templates/ui-harness/harness/src/runner.ts` | build | [ ] |
| 3 | | New cases for AC-1 with the stub browser and a local stub of the vision endpoint; the 87 existing assertions unchanged | `tests/test-ui-harness.sh` | build | [ ] |
| 4 | | The new assertion count, the same number in both files | `tests/test-counts.env`, `docs/repo-structure.md` | build | [ ] |

**Checkpoint US1**
- [ ] `bash tests/test-ui-harness.sh` passes with the new count
- [ ] A run without `CHANGED_ROUTES` writes the artifact and the request it wrote before

---

## US2: The rubric item, the agent critic and the docs

Read first: `plan.md` section "Skill, agent, templates, docs"; `spec.md`
FR-16 to FR-19 and AC-3, AC-4. Do not change the frontmatter `description`
of the skill or the agent. Generated copies come from
`bash scripts/generate.sh`, never from a hand edit.

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 5 | | Rubric item 8 and the "Local consistency" section: when it applies, what is compared, triage, the `DESIGN.md` rule, the redesign skip, finding the changed routes, the throwaway-worktree recipe; the loop diagram and exit criteria (FR-16) | `shared/skills/visual-review/SKILL.md` | build | [ ] |
| 6 | | The agent critic applies the item: steps 2, 4 and 6, the output table row, the working-tree rule (FR-17) | `claude_code/.claude/agents/visual-reviewer.md` | build | [ ] |
| 7 | [P] | The rubric reference in section 8; the three variables and `before/`; the item in the review command's rubric list (FR-18, FR-19) | `shared/templates/ui-harness/DESIGN.md`, `shared/templates/ui-harness/PROJECT.md`, `shared/templates/ui-harness/commands/team-review.md` | build | [ ] |
| 8 | | Run `bash scripts/generate.sh` and keep its output | `adapters/claude-code/plugin/skills/visual-review/SKILL.md`, `adapters/cursor/.cursor/rules/visual-review.mdc`, `adapters/github-copilot/.github/instructions/visual-review.instructions.md`, `adapters/pi/resources/skills/visual-review/SKILL.md`, `adapters/claude-code/.claude/agents/visual-reviewer.md`, `adapters/claude-code/plugin/agents/visual-reviewer.md` | build | [ ] |
| 9 | [P] | One bullet under "Visual Verification Gate": the driver-owned gate does not run the item (FR-19); the `[Unreleased]` → `Added` entry | `docs/auto-build.md`, `CHANGELOG.md` | build | [ ] |

**Checkpoint US2**
- [ ] `bash scripts/generate.sh` run a second time changes nothing under `adapters/`
- [ ] `bash scripts/check-doc-accuracy.sh` is clean
- [ ] The recipe's `git worktree add --detach` and `git worktree remove --force` lines were run once against a scratch repository
