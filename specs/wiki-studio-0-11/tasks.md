# Tasks: move the wiki-studio pin from 0.9.0 to 0.11.0 (#620)

<!-- Two phases, one commit each, driven by scripts/auto-build-loop.sh. A
     build session sees its own `## US<n>:` section plus spec.md. Each phase
     leaves `test.command` of automation.json green. Text above the first
     `## US` heading is not shown to any session. -->

## US1: the pin and the schema move together (FR-1 to FR-5)

**Read first:** `knowledge/wiki-studio-dependency.md` (steps 1 to 5),
`knowledge/wiki/schema/POLICY.md`, `tests/test-wiki-schema.sh`, and in
`specs/wiki-studio-0-11/plan.md` the sections "Approach" and "Phase 1",
whose six numbered steps are the way to do the schema.

**Rules for this session:** do not commit, push or change branches. Do not
edit `spec.md`, `plan.md`, `tasks.md` or `automation.json`. Work only in
this worktree; its `.venv` is this worktree's own and is ignored by git.
Never run a harness launcher (`claude-code`, `codex-code`, `pi-code`,
`kiro-code`, `cct start`), `cmux`, `osascript`, `tests/test-hooks.sh`,
`tests/test-sync.sh` or the `ollama` CLI. Use `export LC_ALL=en_US.UTF-8`.
Read the hash, the tag's commit and the attestation from PyPI and
`git ls-remote` yourself; if one differs from the table in `spec.md`, stop
and end your final message with a line starting `AUTO-BUILD-INCOMPLETE:`.
Do not add or remove an assertion in any suite, and do not edit
`tests/test-counts.env`. Do not touch `knowledge/wiki/schema/audit-rules.md`
or `scripts/lib/cct_doctor.py`.

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 1 | | FR-1: version, wheel SHA-256 and provenance comment for 0.11.0, each read again from its source | `scripts/wiki-requirements.txt` | build | [ ] |
| 2 | | FR-2: the expected version, and the comments that name the pinned version | `scripts/lib/wiki_env.sh`, `scripts/setup-wiki.sh`, `.github/workflows/wiki-ingest-tests.yml` | build | [ ] |
| 3 | | FR-3: the throwaway wheel and every expected string in the two suites move to 0.11.0; `0.8.0` stays | `tests/test-wiki-setup.sh`, `tests/test-wiki-launcher.sh` | build | [ ] |
| 4 | | FR-4: install with `bash scripts/setup-wiki.sh --require`, then rebuild the schema copy from the installed package and reapply only the retained launcher hunks | `knowledge/wiki/schema/WIKI_MAINTAINER.md`, `knowledge/wiki/schema/citation-rules.md`, `knowledge/wiki/schema/ingest-rules.md`, `knowledge/wiki/schema/page-types.md`, `knowledge/wiki/schema/lint-rules.md` | build | [ ] |
| 5 | | FR-4: regenerate the two fixtures with the suite's loop and recipe | `tests/fixtures/wiki-schema/retained-delta.patch`, `tests/fixtures/wiki-schema/fingerprint.txt` | build | [ ] |
| 6 | | FR-5: the 0.11.0 reconciliation in the policy record, the 0.9.0 one kept as history | `knowledge/wiki/schema/POLICY.md` | build | [ ] |

**Checkpoint US1**
- [ ] `./scripts/wiki --version` prints `0.11.0`
- [ ] The four wiki suites pass with 54, 24, 20 and 42 assertions
- [ ] `diff` of each of `citation-rules.md`, `ingest-rules.md`, `page-types.md` and `WIKI_MAINTAINER.md` against the installed package's copy is empty
- [ ] `git diff --stat` shows no change in `audit-rules.md`
- [ ] The `test.command` of `specs/wiki-studio-0-11/automation.json` exits 0

---

## US2: every mention, the upgrade note and the evidence (FR-6 to FR-9)

**Read first:** `knowledge/wiki-studio-dependency.md` (steps 5 and 6), in
`specs/wiki-studio-0-11/plan.md` the section "Phase 2", and wiki-studio's
CHANGELOG for 0.10.0 and 0.11.0 at tag `v0.11.0`
(`gh api 'repos/gosha70/wiki-studio/contents/CHANGELOG.md?ref=v0.11.0' -H 'Accept: application/vnd.github.raw'`).

**Rules for this session:** the rules of US1 apply. Generated files under
`adapters/` are written by `bash scripts/generate.sh`, never by hand. Leave
the records of the past listed under "Constraints" in `spec.md` as they
are. In `CHANGELOG.md` and `evidence.md` write no closing verb (`closes`,
`fixes`, `resolves`) before an issue number. Every command the CHANGELOG
entry shows is run once and recorded in `evidence.md`. Run `findings`,
`similar` and `nightly` read-only, `nightly` without `--backend`.

| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 7 | | FR-6: the catalogue prerequisite, the command source and its mirror, the skill | `shared/features/catalog.yaml`, `adapters/claude-code/.claude/commands/promote-lesson.md`, `claude_code/.claude/commands/promote-lesson.md`, `shared/skills/wiki-first-query/SKILL.md` | build | [ ] |
| 8 | | FR-7: the infra-verification paragraph reads as a past incident; its facts and versions stay | `shared/skills/infra-verification/SKILL.md` | build | [ ] |
| 9 | | FR-6: regenerate the adapter copies with `bash scripts/generate.sh`, then run the three other generators | `adapters/claude-code/plugin/commands/promote-lesson.md`, `adapters/pi/resources/prompts/promote-lesson.md`, `adapters/claude-code/plugin/skills/wiki-first-query/SKILL.md`, `adapters/claude-code/plugin/skills/infra-verification/SKILL.md`, `adapters/codex/AGENTS.md` | build | [ ] |
| 10 | [P] | FR-6: the docs that name the version | `knowledge/README.md`, `docs/repo-structure.md` | build | [ ] |
| 11 | | FR-8: the upgrade note and the changed-behaviour entry under `[Unreleased]` | `CHANGELOG.md` | build | [ ] |
| 12 | | FR-9: the contract evidence, with each command and its relevant output | `specs/wiki-studio-0-11/evidence.md` | build | [ ] |

**Checkpoint US2**
- [ ] SC-2 of `spec.md`: no current statement names 0.9.0
- [ ] `bash scripts/generate.sh` run twice changes nothing the second time
- [ ] `bash scripts/cct doctor --no-network` shows the three Wiki rows ok (run with a throwaway `HOME`)
- [ ] The `test.command` of `specs/wiki-studio-0-11/automation.json` exits 0
