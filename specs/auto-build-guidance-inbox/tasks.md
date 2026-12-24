# Tasks: a guidance inbox for a running auto-build (#575)

Two phases. Each leaves `test.command` passing, so each moves the pinned test
counts (`tests/test-counts.env` and the matching lines of
`docs/repo-structure.md`) for the assertions it adds.

## US1: Notes reach a phase, and only as advice

Spec: FR-1, FR-5 to FR-16; SC-1 to SC-6, SC-8, SC-9, SC-11.

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 1 | | The library: inbox listing, the refusal reasons, hashing, the atomic note write, the guidance block with its copy check | `scripts/lib/run-guidance.sh` | build | [ ] |
| 2 | | The driver: read the `guidance` keys, record `guidance.enabled`, intake before the build prompt, the block in the build, test-fix and review-fix prompts and in the review context, declined lines after a session | `scripts/auto-build-loop.sh` | build | [ ] |
| 3 | | The `guidance` block in the schema and the validator, and the regenerated reference | `shared/schemas/automation.schema.json`, `scripts/validate-automation-config.sh`, `docs/configuration-reference.md` | build | [ ] |
| 4 | | Tests for SC-1 to SC-6, SC-8, SC-9 (driver suite) and SC-11 (validator suite), with the pinned counts | `tests/test-auto-build-loop.sh`, `tests/test-automation-config.sh`, `tests/test-counts.env`, `docs/repo-structure.md` | build | [ ] |

**Checkpoint US1**
- [ ] A run with no notes composes the same build prompt and review context as before
- [ ] A note written mid-phase is first seen by the next phase
- [ ] No note changes `config.snapshot.json`, the caps, or what the task check accepts
- [ ] `test.command` passes

---

## US2: Write a note, and read afterwards what was said

Spec: FR-2 to FR-4, FR-17; SC-7, SC-10.

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 5 | | `cct run note`: the script, and the `run` command in `cct` (header, usage, "Did you mean") | `scripts/auto-build-note.sh`, `scripts/cct` | build | [ ] |
| 6 | | The `Guidance` section of the run report, ledger and committed copies | `scripts/lib/run-report.sh` | build | [ ] |
| 7 | | Tests for SC-7 (driver suite) and SC-10 (`cct` suite), with the pinned counts | `tests/test-auto-build-loop.sh`, `tests/test-cct-cli.sh`, `tests/test-counts.env` | build | [ ] |
| 8 | | Docs: the "Guidance Inbox" section, the ledger sentence in the skill and its regenerated copies (`bash scripts/generate.sh`), the two new files and the counts in the repository layout, the changelog entry | `docs/auto-build.md`, `shared/skills/auto-build-loop/SKILL.md`, `adapters/claude-code/plugin/skills/auto-build-loop/SKILL.md`, `adapters/cursor/.cursor/rules/auto-build-loop.mdc`, `adapters/github-copilot/.github/instructions/auto-build-loop.instructions.md`, `adapters/pi/resources/skills/auto-build-loop/SKILL.md`, `docs/repo-structure.md`, `CHANGELOG.md` | build | [ ] |

**Checkpoint US2**
- [ ] `cct run note demo "…"` writes a note that the next phase receives
- [ ] The run report lists accepted, refused and unread notes; the committed copy has no note text
- [ ] `docs/auto-build.md` says what is and is not enforced mechanically
- [ ] `bash scripts/generate.sh` leaves nothing to commit; `test.command` passes
