---
spec_mode: full
feature_id: auto-build-guidance-inbox
risk_category: integration
justification: |
  Issue #575 asks for spec_mode full: the feature touches the autonomy and
  anti-drift contract of the auto-build driver.
status: approved
date: 2026-12-22
issue: https://github.com/gosha70/code-copilot-team/issues/575
origin:
  issue: https://github.com/gosha70/code-copilot-team/issues/575
  user_messages:
    - "2026-12-22: plan and implement every open, unassigned issue without a human in the loop; agents may commit and push, never merge; the owner reviews the PRs by hand"
  origin_claim: |
    A guidance inbox per run, read only at phase boundaries:
    `.cct/auto-build/<feature>/inbox/` takes plain markdown notes, written by
    hand or with `cct run note <feature> "…"`. At the start of each phase the
    driver moves pending notes into the ledger (`guidance/<n>.md`), journals a
    `guidance_received` event with a content hash, and passes them to the
    build agent as advisory context, clearly separated from the spec. The
    phase review sees the same notes. The run report (#570) lists every note
    and the phase that received it. Guidance can't change the frozen
    contract: not `spec.md`, `verification.yaml`, scope or caps; a note asking
    for that is rejected and journaled, and the run continues. Notes are read
    only at phase boundaries, never mid-phase. The `unattended` profile
    ignores the inbox by default (opt-in per `automation.json`). Every note
    is in the ledger, so the audit trail stays complete.
---

# Plan: a guidance inbox for a running auto-build (#575)

Approved under the owner's standing instruction of 2026-12-22 for this batch
(plan and implement without a human in the loop; the owner reviews the PR).

## Where this differs from the issue

| The issue says | This plan | Why |
|---|---|---|
| The driver "moves" pending notes into the ledger | It copies, records, then removes the original if unchanged | A note still being saved is not lost, and what is hashed is what is delivered |
| A note asking to change the contract "is rejected" | Shape is refused by the driver; a contract change is declined by the session and journaled; the gates never read a note | A shell script cannot judge prose. spec.md, "What is enforced mechanically" |
| Read "at the start of each phase" | Also when a stopped phase's build session restarts | The owner's note after a park should reach the retried session |
| Passed "to the build agent" | Also to that phase's fix sessions | A fix session that lacks the advice undoes it |
| An opt-in flag | A closed `guidance` block: `enabled` and two bounds | The bounds are tunable values and belong in the frozen config |

## Design

One new library, one new script, and small edits at existing seams. Nothing
in `scripts/review-round-runner.sh` changes.

1. **`scripts/lib/run-guidance.sh` (new)**, sourced by the driver and the
   note script, in the style of `lib/run-report.sh`. Pure helpers that take
   paths and print; they write no `state.json` and journal nothing:
   - `rg_inbox <ledger-dir>`: the inbox path; `rg_pending <ledger-dir>`: the
     note names of FR-1 in byte order (nothing when the inbox is missing or
     not a real directory).
   - `rg_refusal <path> <max-bytes>`: prints the reason of FR-9 for one
     entry, or nothing. It tests the type before anything opens the entry.
   - `rg_sha256 <file>`: `shasum -a 256`, else `sha256sum`.
   - `rg_write_note <ledger-dir> <text>`: the atomic write of FR-2; prints
     the path.
   - `rg_block <ledger-dir> <phase> session|review`: the block of FR-14 from
     `state.json` and the copies, or nothing. A copy that fails FR-15 is
     named on stderr as `mismatch<TAB><k>` for the caller to journal.
   The names of the inbox, the guidance directory, the marker and the two
   default bounds are constants here, used by both callers.
2. **`scripts/auto-build-loop.sh`**:
   - `load_config`: read the three keys with `cfg` (the bounds default to the
     library's constants) and compute `GUIDANCE_ENABLED` from the effective
     profile (FR-6).
   - After the ledger exists, on a fresh run and on `--resume`: record
     `guidance.enabled` in `state.json`.
   - `guidance_intake <n>` (new): FR-5 to FR-11. Called from `run_phase`
     inside the branch that has no build commit, immediately before
     `compose_build_prompt`. It is the only reader of the inbox.
   - `compose_build_prompt`, the test-fix prompt in `run_phase` and
     `compose_fix_prompt` (which reads `CURRENT_PHASE`): append
     `rg_block … session`.
   - `write_review_context`: append `rg_block … review`; write the context
     when the phase has a task group or a block (today it returns nothing
     without a group).
   - `run_session`: after a session that was given a block, journal and
     record its declined lines (FR-16), reading the result as
     `session_incomplete_note` does for each backend.
3. **`shared/schemas/automation.schema.json`,
   `scripts/validate-automation-config.sh`**: the `guidance` block (FR-7),
   closed, with the validator's usual messages. `docs/configuration-reference.md`
   is regenerated with `scripts/generate-config-reference.sh`.
4. **`scripts/auto-build-note.sh` (new), `scripts/cct`**: `cct run note`
   (FR-2 to FR-4). `cct` gains a `run` command that dispatches `note` and
   refuses anything else with exit 2; its header, usage text and "Did you
   mean" list name it.
5. **`scripts/lib/run-report.sh`**: the `Guidance` section (FR-17), from
   `state.json` and a count of the notes still in the inbox.
6. **Docs**: a "Guidance Inbox" section in `docs/auto-build.md` (what a note
   is, when it is read, what it cannot do, the unattended opt-in, the
   mechanical limits in the words of the spec's Constraints); one sentence in
   the Ledger paragraph of `shared/skills/auto-build-loop/SKILL.md`, then
   `bash scripts/generate.sh` for the four adapter copies;
   `docs/repo-structure.md` (the two new files and the pinned test counts);
   `CHANGELOG.md` under `[Unreleased]`.

### State and ledger

```
.cct/auto-build/<feature-id>/
  inbox/<name>.md              written by a person or `cct run note`
  guidance/<k>.md              the driver's copy of accepted note k
  guidance/rejected/<k>        refused entry k, renamed here, never opened
  state.json  .guidance = {enabled, notes[], rejected[], declined[]}
  events.jsonl                 guidance_received | _rejected | _ignored | _mismatch | _declined
```

`k` is one more than the highest `id` in `notes[]` and `rejected[]`. A copy
left by an intake that stopped before its record is overwritten by the next
intake under the same `k`.

## Requirement map

| File | Requirements |
|---|---|
| `scripts/lib/run-guidance.sh` | FR-1, FR-2, FR-9, FR-14, FR-15 |
| `scripts/auto-build-loop.sh` | FR-5, FR-6, FR-8 to FR-16 |
| `shared/schemas/automation.schema.json`, `scripts/validate-automation-config.sh`, `docs/configuration-reference.md` | FR-7 |
| `scripts/auto-build-note.sh`, `scripts/cct` | FR-2, FR-3, FR-4 |
| `scripts/lib/run-report.sh` | FR-17 |
| `docs/auto-build.md`, `shared/skills/auto-build-loop/SKILL.md` and its four generated copies, `docs/repo-structure.md`, `CHANGELOG.md` | the feature's documentation |
| `tests/test-auto-build-loop.sh`, `tests/test-automation-config.sh`, `tests/test-cct-cli.sh`, `tests/test-counts.env` | SC-1 to SC-11 |

## Test strategy

All driver behaviour is tested in `tests/test-auto-build-loop.sh` with its
mock `claude` and mock reviewer, as #570 and #609 are:

- A note is planted in the fixture project's inbox before a run, or by the
  mock session's scriptlet (`MOCK_CLAUDE_SCRIPT`) to arrive mid-phase.
- Assertions read `phase-N/build-prompt.md`, `phase-N/fix-prompt-*.md`,
  `phase-N/review-context.md`, `state.json`, `events.jsonl`, the `guidance/`
  tree, `run-report.md`, `git status` and `git log`.
- The library is also sourced directly (as `RR_LIB` is) for the refusal
  cases of FR-9 and the block's quoting, which need no driver run.
- SC-2 reuses the cut fixture of #609 (`cut_fixture`) for the `pr` stop.
- SC-11 goes in `tests/test-automation-config.sh`; SC-10 in
  `tests/test-cct-cli.sh` (a temporary git project with `.cct/` ignored; the
  command is run with `CCT_PROJECT_DIR`).

`tests/test-counts.env` and the two count lines of `docs/repo-structure.md`
move with every assertion added, in the phase that adds it.

`test.command` runs the validator suite, the `cct` suite, the config
reference check, the generator suite, the documented counts, a check that
`docs/repo-structure.md` carries the pinned counts (CI's
`test-shared-structure.sh` asserts it, and that suite needs an installed
home, so it is not run here), and the driver suite. It uses a throwaway
`HOME`, failing `cmux` and `osascript` stubs, node 24 first on `PATH`, and
takes the installed launchers' directory off `PATH`.

## Risks

- **The driver suite is about 30 minutes** and runs after each phase and
  each test-fix (31 minutes measured on 2026-12-23 with two other builds
  running). Two phases keep that bounded; `test.timeout_sec` is 5400.
- **`C2-T4: the two checks share one deadline`** in the driver suite fails
  rarely by one second on a loaded machine. It is not related to this work.
- **A prompt that changed for runs without notes** would break existing
  assertions and every later run. FR-14's last sentence and SC-5 pin it.
- **A FIFO or a symlink in the inbox**: opening one can block the run or read
  a file outside the project. `rg_refusal` tests the type first; SC-4 covers
  both.
- **Shared file with #574** (`scripts/cct`, an open PR adds `cct refresh`):
  a textual merge conflict in the usage text is possible; the changes are
  independent.
- **`state.json` grows a key** (`guidance`). Its other readers (the run
  report, the cooldown supervisor, Session Analytics' runs view) should be
  checked in review for code that refuses a key it does not know.
