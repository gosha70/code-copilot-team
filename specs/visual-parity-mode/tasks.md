# Tasks: visual-review parity mode (#572)

Contracts are in `plan.md`; requirements in `spec.md`. Each phase leaves
`test.command` of `automation.json` passing. This branch is stacked on
#573: rename nothing of it, edit none of its assertions, and leave
`scripts/auto-build-loop.sh` and `harness/package.json` untouched.

## US1: The pixel comparison and the artifact rules

Read first: `plan.md` sections "New file `harness/src/parity.ts`",
"`feedback.ts`" and "Test strategy" (fixtures; the cases "Directly on
`parity.ts`" and "Directly on `feedback.ts`"); `spec.md` FR-3, FR-7 to
FR-9, FR-16 to FR-20. Nothing in this phase touches `runner.ts`.

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 1 | | `decodePng`, `encodePng`, `diffPixels`, `referenceName`, `PIXEL_TOLERANCE`, `PngError`, with Node's `zlib` only (FR-3, FR-7 to FR-9) | `shared/templates/ui-harness/harness/src/parity.ts` | build | [ ] |
| 2 | | Parity types, `adoptParityScores`, and `composeFeedback` with the optional `parity` (FR-16 to FR-20) | `shared/templates/ui-harness/harness/src/feedback.ts` | build | [ ] |
| 3 | | Section 6 of the suite: the fixtures from `plan.md`, the direct cases on `parity.ts` and on `feedback.ts`; the 186 existing assertions unchanged | `tests/test-ui-harness.sh` | build | [ ] |
| 4 | | The new assertion count, the same number in both files | `tests/test-counts.env`, `docs/repo-structure.md` | build | [ ] |

**Checkpoint US1**
- [ ] `bash tests/test-ui-harness.sh` passes with the new count
- [ ] One PNG written by `encodePng` was opened once with a tool that is not the harness (`sips -g pixelWidth -g pixelHeight <file>` on macOS, or Pillow) and gave the right size
- [ ] `git diff feature/573-visual-local-consistency -- shared/templates/ui-harness/harness/package.json` is empty

---

## US2: The harness compares, asks the critic and applies the threshold

Read first: `plan.md` sections "What #573 left in place", "Config",
"`runner.ts`" and "Test strategy" (the end-to-end cases); `spec.md` FR-1 to
FR-6, FR-8 to FR-15, FR-17 and AC-1, AC-2.

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 5 | | Read `REFERENCE_DIR` and `PARITY_THRESHOLD`; ignore them under a driver request with a warning of their own (FR-6); the refusals of FR-4 before the browser; the warning of FR-5; empty `parity/` at start (FR-10); the comparisons and diff images after the gates (FR-8, FR-9); `critique-request.json` (FR-12); the vision request, image budget, prompt and answer (FR-13 to FR-16); `parity` on every artifact after the comparison step (FR-17) | `shared/templates/ui-harness/harness/src/runner.ts` | build | [ ] |
| 6 | | The stub browser copies `STUB_SHOT_PNG` when set; the end-to-end cases of AC-1 against the vision stub on 8782; the existing assertions unchanged | `tests/test-ui-harness.sh` | build | [ ] |
| 7 | | The new assertion count, the same number in both files | `tests/test-counts.env`, `docs/repo-structure.md` | build | [ ] |

**Checkpoint US2**
- [ ] `bash tests/test-ui-harness.sh` passes with the new count
- [ ] A run without `REFERENCE_DIR` sends the request body and writes the artifact it did before this phase (#573's FR-2 assertions pass unedited)
- [ ] `git diff feature/573-visual-local-consistency -- scripts/auto-build-loop.sh` is empty

---

## US3: The skill, the agent critic and the docs

Read first: `plan.md` section "Skill, agent, templates, docs"; `spec.md`
FR-21 to FR-24 and AC-3, AC-4. Do not change the frontmatter `description`
of the skill or the agent. Generated copies come from
`bash scripts/generate.sh`, never from a hand edit.

**The agent file must be changed.** `claude_code/.claude/agents/visual-reviewer.md`
is under a path Claude Code treats as sensitive, and the edit tool may
refuse it. A refused edit is not a reason to skip task 9 or to report the
phase incomplete: write the file another way (a shell heredoc, `python3`,
or `git apply` of a patch), then confirm with `git diff` that it changed.

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 8 | | The "Parity mode" section: when to use it, naming and `REFERENCE_DIR`, the pixel score as a signal, the structural score and `PARITY_THRESHOLD`, tokens win, `unjudged`, the a11y gate and anti-slop flags still apply, the cost, where references are stored and the git-ignored location; the loop diagram and the exit criteria (FR-21, FR-22) | `shared/skills/visual-review/SKILL.md` | build | [ ] |
| 9 | | The agent critic applies parity: steps 2, 4, 5 and 6, the output table row, the tokens-win rule (FR-23) | `claude_code/.claude/agents/visual-reviewer.md` | build | [ ] |
| 10 | [P] | Tokens win over a reference; the two variables, the file naming, `parity/`, the accepted PNG formats, `src/parity.ts`, storage and confidentiality; parity in the review command's step 3 (FR-22, FR-24) | `shared/templates/ui-harness/DESIGN.md`, `shared/templates/ui-harness/PROJECT.md`, `shared/templates/ui-harness/commands/team-review.md` | build | [ ] |
| 11 | | Run `bash scripts/generate.sh` and keep its output | `adapters/claude-code/plugin/skills/visual-review/SKILL.md`, `adapters/cursor/.cursor/rules/visual-review.mdc`, `adapters/github-copilot/.github/instructions/visual-review.instructions.md`, `adapters/pi/resources/skills/visual-review/SKILL.md`, `adapters/claude-code/.claude/agents/visual-reviewer.md`, `adapters/claude-code/plugin/agents/visual-reviewer.md` | build | [ ] |
| 12 | [P] | One bullet under "Visual Verification Gate": the driver-owned gate does not run parity (FR-24); the `[Unreleased]` → `Added` entry | `docs/auto-build.md`, `CHANGELOG.md` | build | [ ] |

**Checkpoint US3**
- [ ] `git diff --stat` shows `claude_code/.claude/agents/visual-reviewer.md` and both generated agent copies
- [ ] `bash scripts/generate.sh` run a second time changes nothing under `adapters/`
- [ ] `bash scripts/check-doc-accuracy.sh` is clean
- [ ] The example command in the skill was run once against the suite's stub project, or its variables were checked against `runner.ts` by name
