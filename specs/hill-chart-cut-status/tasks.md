# Tasks: every reader of a hill-chart scope treats `cut` as decided (#630)

One phase. It leaves `test.command` passing.

Rules for the build and fix sessions:

- Do not edit `spec.md` or `plan.md`. An edit to either stops the run at the
  origin gate. If something in them looks wrong, say so in your final message
  and build what they say.
- Do not edit `scripts/auto-build-loop.sh`, `scripts/validate-pitch.sh`,
  `shared/templates/sdd/hill-chart.json`, `tests/test-auto-build-loop.sh`,
  `tests/test-counts.env`, the `/hill` and `/cycle-start` commands or the
  `scope-executor` agent. They already handle `cut`.
- Do not change the first line of a command file or the `description:` line
  of an agent.
- Files under `adapters/claude-code/plugin/` and `adapters/pi/` are
  generated: run `bash scripts/generate.sh` and keep its output; never edit
  them by hand.
- Keep each fixed string of SC-3 and SC-6 on one line of the file that
  carries it (`cut by decision`, `## Scopes cut by decision`,
  `decides what to build from`).
- In the docs, describe a Markdown link in words; do not write a literal
  example of link syntax, also not inside a code span.

## US1: Reports and `/cooldown` read a cut scope as cut by decision

Spec: FR-1 to FR-13; SC-1 to SC-7.

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 1 | | `/cooldown`: the outcome rules of step 3 with cut scopes set aside, and the bet log line of step 4 (FR-1, FR-2). The same text in both authored copies, byte for byte | `claude_code/.claude/commands/cooldown.md`, `adapters/claude-code/.claude/commands/cooldown.md` | build | [ ] |
| 2 | | The `cooldown-report` agent: read `hill.json` of the closed cycle's pitches, the `## Scopes cut by decision` section, the carryover rule, the empty case (FR-3 to FR-5). The same body in both authored copies; the adapter copy keeps its `effort:` line | `claude_code/.claude/agents/cooldown-report.md`, `adapters/claude-code/.claude/agents/cooldown-report.md` | build | [ ] |
| 3 | | The `cycle-retro` agent: what a cut scope means in the retro (FR-7). The same body in both authored copies; the adapter copy keeps its `effort:` line | `claude_code/.claude/agents/cycle-retro.md`, `adapters/claude-code/.claude/agents/cycle-retro.md` | build | [ ] |
| 4 | | The templates: the cuts section before `## Carryover` in the cooldown report (FR-6), the two comment lines in the cycle retro and the scopes comment of the pitch (FR-8) | `shared/templates/sdd/cooldown-report-template.md`, `shared/templates/sdd/cycle-retro-template.md`, `shared/templates/sdd/pitch-template.md` | build | [ ] |
| 5 | | The guides: one paragraph in "Hill Chart" (FR-10); the `cycle-retro`, `cooldown-report` and `/cooldown` rows and the diagram's cooldown condition (FR-11) | `docs/auto-build.md`, `docs/shape-up-workflow.md` | build | [ ] |
| 6 | | The contract test for SC-1 to SC-6, written as plan.md describes ("The contract test"); run it and see it pass | `tests/test-hill-cut-readers.sh` | build | [ ] |
| 7 | | Run `bash scripts/generate.sh` and keep the regenerated copies | `adapters/claude-code/plugin/commands/cooldown.md`, `adapters/claude-code/plugin/agents/cooldown-report.md`, `adapters/claude-code/plugin/agents/cycle-retro.md`, `adapters/claude-code/plugin/templates/sdd/cooldown-report-template.md`, `adapters/claude-code/plugin/templates/sdd/cycle-retro-template.md`, `adapters/claude-code/plugin/templates/sdd/pitch-template.md`, `adapters/pi/resources/prompts/cooldown.md` | build | [ ] |
| 8 | | One entry of its own under `[Unreleased]` (FR-13): what `/cooldown`, the cooldown report and the cycle retro now do with a cut scope, that the status came with #609, and the issue number 630 written without a closing verb before it | `CHANGELOG.md` | build | [ ] |

**Checkpoint US1**
- [ ] `bash tests/test-hill-cut-readers.sh` passes, and fails when `cut by decision` is removed from one copy of `cooldown.md` (try it, then restore the file)
- [ ] `bash tests/test-cooldown-recommendation.sh` and `bash tests/test-validate-pitch.sh` still pass
- [ ] `bash scripts/generate.sh` leaves nothing more to change
- [ ] `git diff --stat` shows no file from the "do not edit" list above
- [ ] `test.command` passes
