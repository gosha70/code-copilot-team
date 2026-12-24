# Tasks: both spec gates read increment artifacts (#631)

Requirements are in `spec.md`; where they land and the test cases are in
`plan.md`. Each phase leaves `test.command` of `automation.json` passing.

**Rules for every build and fix session**

- Do not edit `spec.md`, `plan.md` or `check-additive.sh` of this bundle:
  an edit to the first two stops the run at the origin gate. If one of them
  looks wrong, build to `spec.md` and say so in your notes.
- Edit no file under a `.claude/` directory (`claude_code/.claude/`,
  `adapters/claude-code/.claude/`): the edit is refused. Nothing in this
  plan needs one. `bash scripts/generate.sh` may be run as usual.
- Do not edit `scripts/auto-build-loop.sh`, `scripts/validate-collaboration.sh`,
  `adapters/pi/runtime/`, `tests/test-counts.env` or any existing assertion.
- Add no increment file (`s<N>-plan.md`, `s<N>-spec.md`, `s<N>-tasks.md`)
  under `specs/`; fixtures live in `mktemp -d` directories only.
- Never run `tests/test-hooks.sh`, a harness launcher (`claude-code`,
  `codex-code`, `pi-code`, `kiro-code`, `cct start`), `cmux`, `osascript` or
  the `ollama` CLI.
- The issue's two patches (`origin/2026-12-23-issue-631.md`) are the
  proposal, not the code. They differ from `spec.md` in the file-name rule,
  the orphan rule, the exempt base, the dating rule and Bash 3.2 safety;
  `spec.md` wins.

## US1: Both scripts read increment files

Read first: `spec.md` Terms and FR-1 to FR-14; `plan.md` sections
"`scripts/validate-spec.sh`", "`scripts/check-origin-alignment.sh`", "Test
strategy" and "Risks".

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 1 | | Validate every increment of a directory after its base passes: the prefix rule, the nine rules of FR-4 in order, one line per increment, every increment reported (FR-1 to FR-7); the header comment says what is read | `scripts/validate-spec.sh` | build | [ ] |
| 2 | | The new suite, cases 1 to 12 of `plan.md`, fixtures in a temporary directory | `tests/test-validate-spec-increments.sh` | build | [ ] |
| 3 | | One CI step that runs the new suite, next to "Run origin-alignment tests" | `.github/workflows/sync-check.yml` | build | [ ] |
| 4 | | Increment origins (exit 5), increment staleness through the existing `is_older` (exit 4), the exempt base with increments, safe on Bash 3.2 with no increment (FR-8 to FR-14); the header comment and the usage text | `scripts/check-origin-alignment.sh` | build | [ ] |
| 5 | | Cases 1 to 21 of `plan.md` after the existing cases; the 26 existing assertions unchanged | `tests/test-origin-alignment.sh` | build | [ ] |

**Checkpoint US1**
- [ ] `bash tests/test-validate-spec-increments.sh` and `bash tests/test-origin-alignment.sh` pass
- [ ] `bash specs/increment-spec-artifacts/check-additive.sh` prints "identical" (AC-1)
- [ ] `git diff -- scripts/check-origin-alignment.sh` shows no changed line inside `is_older`, `clean_file_commit` or `file_mtime`
- [ ] `bash scripts/check-origin-alignment.sh --help` exits 0 and its text mentions the increment files

---

## US2: The convention is documented

Read first: `spec.md` FR-15 and FR-16; `plan.md` section "Documentation".
Write what US1 built, and check each sentence against the two scripts as
they now are, not against the issue's patches.

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 6 | | The section "Increment Artifacts": names, prefix rule with examples, what `validate-spec.sh` requires, the driver builds `tasks.md` only | `shared/skills/spec-workflow/SKILL.md` | build | [ ] |
| 7 | | Increments in the frontmatter convention, in steps 1 and 3 and in the staleness sentence of step 6; under about 900 bytes added | `shared/skills/origin-confirmation/SKILL.md` | build | [ ] |
| 8 | | Run `bash scripts/generate.sh` and keep what it writes; edit nothing under `adapters/` by hand; nothing under `adapters/claude-code/.claude/` changes | `adapters/` | build | [ ] |
| 9 | | The three files in the directory listing and one paragraph; no made-up example link | `docs/spec-driven-development.md` | build | [ ] |
| 10 | | One entry at the end of `### Added` under `[Unreleased]`, ending with `(#631)`, no closing verb before the number | `CHANGELOG.md` | build | [ ] |

**Checkpoint US2**
- [ ] `bash scripts/generate.sh` run a second time changes nothing
- [ ] `bash scripts/check-doc-accuracy.sh` is clean and `(cd site && node build-content.mjs)` passes with node 24 first on `PATH`
- [ ] `git diff --stat <phase base> -- scripts/ tests/` is empty for this phase
- [ ] `git status --short -- claude_code/.claude adapters/claude-code/.claude` prints nothing
