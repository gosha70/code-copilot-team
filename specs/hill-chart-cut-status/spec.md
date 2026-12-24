---
spec_mode: full
feature_id: hill-chart-cut-status
risk_category: integration
status: approved
date: 2026-12-24
issue: https://github.com/gosha70/code-copilot-team/issues/630
---

# Spec: every reader of a hill-chart scope treats `cut` as decided (#630)

Issue #630 asks for a `cut` status for a hill-chart scope: in the schema,
accepted by `validate-pitch.sh`, settable by `/hill`, read by `/cooldown` and
the cooldown report as "cut by decision", and never set by the auto-build
driver.

Most of that is already on master. Commit `8feba49` (issue #609, 2026-12-19)
added the status while fixing a different defect. This spec builds the part
that commit left out, and pins the whole with one test so that a reader is not
missed again.

## What master already does (verified on this branch, not rebuilt here)

| The issue asks | State on master | Where |
|---|---|---|
| `cut` in the hill-chart schema | done | `shared/templates/sdd/hill-chart.json` (the `status` enum) |
| accepted by `validate-pitch.sh` | done | `scripts/validate-pitch.sh` (`VALID_HILL_STATUSES`), tested by cases 13 and 14 of `tests/test-validate-pitch.sh` |
| settable by `/hill` | done | `/hill <scope> cut`; leaving `cut` needs `--force` |
| the driver never sets it | done | the driver writes only `downhill` and `done`, and leaves a `cut` scope where it is (journal event `hill_scope_kept`); tested in `tests/test-auto-build-loop.sh`, "#609 part 4: the hill chart" |
| `scope-executor` refuses a cut scope | done | the agent's step 4 |
| read by `/cooldown` | partly | "all `done`, or `done` and `cut`" suggests `shipped`; the other two outcomes do not say how a cut scope counts |
| read by the cooldown report | **missing** | the `cooldown-report` agent and its template never read `hill.json` |
| read by the cycle retro | partly | the retro template lists `cut` as a final status; the `cycle-retro` agent is not told what a cut scope means |

No other reader exists: Session Analytics and the Studio do not read
`hill.json` (no reference under `scripts/session_analytics/`).

## User Scenarios

### US1: A cut scope is reported as decided, not as unfinished (Priority: HIGH)

**Given** a pitch whose cycle is closing, with `S1=done S2=done S3=cut` and the
note `owner: cut 2, 2026-12-16` on S3
**When** I run `/cooldown`
**Then** it suggests `shipped`, the bet log line and the cooldown report name
S3 as cut by decision with that note, and neither lists S3 as carryover or
unfinished work

### US2: A cut scope does not hide unfinished ones (Priority: HIGH)

**Given** `S1=done S2=uphill S3=cut`
**When** I run `/cooldown`
**Then** it asks about a partial cycle and names S2 alone as unfinished; S3 is
named apart, as cut by decision

### US3: The retro tells a cut from a miss (Priority: MEDIUM)

**Given** the same pitch
**When** the `cycle-retro` agent writes the cycle's retro
**Then** S3's final status is `cut` with its note, it appears under the
circuit breaker section as cut by decision, and the cuts alone do not make the
pitch's outcome `partial`

## Requirements

### `/cooldown`

- **FR-1 Cut scopes are set aside before the outcome is judged.** Step 3 of
  `/cooldown` reads `hill.json`, sets the `cut` scopes aside and judges the
  outcome on the scopes that remain:
  - every remaining scope is `done` (at least one): suggest `shipped` and name
    the cut scopes (today's behaviour, kept);
  - some remaining scopes are `done` and some are `uphill` or `downhill`:
    suggest `shipped` (partial) or `shelved` and ask, as today. Only the
    `uphill` and `downhill` scopes are named as unfinished. Cut scopes are
    named apart, as cut by decision;
  - no scope is `done`, including the case where every scope is `cut`: suggest
    `shelved` and ask the user to confirm, as today.
- **FR-2 The bet log line.** The one-line summary of the hill's final state
  that step 4 appends to the bet log names each cut scope as cut by decision,
  apart from the unfinished ones (for example `S1, S2 done; S3 cut by
  decision`).

### The cooldown report

- **FR-3 The agent reads the chart.** The `cooldown-report` agent reads
  `specs/pitches/<id>/hill.json` of every pitch whose `cycle:` frontmatter is
  the cycle that just closed. It never writes the file. A pitch with no
  `hill.json` is skipped without an error.
- **FR-4 A section for the cuts.** The report carries a section headed
  `## Scopes cut by decision`, placed directly before `## Carryover`, with one
  table row per `cut` scope: the pitch id, the scope id and name, and the
  scope's `note` as written. A cut scope with no note gets `(no note
  recorded)`; the agent does not invent a reason or a date. When no scope is
  cut the section holds the single line `None.`
- **FR-5 A cut is not carryover.** A `cut` scope is never listed under
  `## Carryover` and is never described in the report as unfinished, open, in
  progress or partial. When the report names scopes as unfinished, only
  `uphill` and `downhill` scopes qualify.
- **FR-6 The template.** `cooldown-report-template.md` carries the section of
  FR-4 with its table header and a comment stating FR-5.

### The cycle retro

- **FR-7 The agent.** The `cycle-retro` agent is told that a `cut` scope is
  the owner's decision: its row in "Hill chart final state" shows `cut` and
  the scope's note; it is listed under "Circuit breaker activations" as cut by
  decision, with the note and no invented trigger; it is not listed under
  "Carryover into cooldown"; and a pitch whose scopes are all `done` or `cut`
  is not given the outcome `partial` on account of its cuts.
- **FR-8 The templates.** The comments of the "Circuit breaker activations"
  and "Carryover into cooldown" sections of `cycle-retro-template.md` say the
  same in one line each, and the scopes comment of `pitch-template.md` names
  `cut` beside `uphill`, `downhill` and `done`.

### The driver and the two meanings of "cut"

- **FR-9 No change to the driver.** `scripts/auto-build-loop.sh` is not
  edited. What it does today is the required behaviour: it never writes the
  status `cut`, and it never moves a `cut` scope to `uphill`, `downhill` or
  `done`.
- **FR-10 The two records are explained together.** The "Hill Chart" section
  of `docs/auto-build.md` says, in one paragraph:
  - the `cut` status in `hill.json` is the owner's record that a whole scope
    was cut. The owner sets it with `/hill`. `/cooldown`, the cooldown report
    and the cycle retro read it;
  - the cut line in `tasks.md` (described under "A Phase That Skips Its
    Tasks") is the owner's statement that named tasks are not built. The
    driver's task check and the phase reviewer read it;
  - the driver and its build sessions write neither;
  - the driver decides what to build from `tasks.md` (its phase list is
    `phases.phases` in `automation.json` when that is set). It does not read
    a scope's status for that, so a listed phase is built even when every
    scope it names is `cut`, and those scopes stay `cut`. A cut line that
    covers all of a phase's tasks does not skip the phase. An owner who cuts
    a scope whose tasks are not built yet removes the phase's `## US<n>:`
    group before the run and renumbers the groups after it, and takes the
    phase out of `phases.phases` as well when that is set.
- **FR-11 The Shape-Up guide.** `docs/shape-up-workflow.md` says that
  `/cooldown`, the cooldown report and the cycle retro read a `cut` scope as
  cut by decision (the `cycle-retro`, `cooldown-report` and `/cooldown` table
  rows), and its workflow diagram's cooldown condition reads "all scopes done
  or cut".

### Keeping the readers together

- **FR-12 One contract test.** A new `tests/test-hill-cut-readers.sh` fails
  when a reader or writer of a scope's status stops naming `cut`, when a
  hand-kept copy drifts from its source, or when the driver source gains a
  chart write other than `downhill` and `done`. Its checks are the success
  criteria SC-1 to SC-6.
- **FR-13 The changelog.** `CHANGELOG.md` gets one entry of its own under
  `[Unreleased]` for this feature. It says the status itself came with #609.

## Decisions taken without the owner

1. **The driver is not changed.** A phase naming only cut scopes is still
   built, as #609 left it and as the driver suite already asserts ("a run over
   a cut scope completes ... and leaves it cut"). Refusing or skipping such a
   phase would be new driver behaviour, would reverse a tested decision of
   2026-12-19, and needs an answer this spec cannot give: what a run does
   with a phase it may not build. FR-10 documents the present behaviour
   instead. Whether the driver should refuse or skip such a phase is a
   question for the owner (see plan.md, "Follow-up for the owner").
2. **`/cooldown` with every scope cut suggests `shelved`.** Nothing was
   built, so `shipped` would be wrong; the user still confirms.
3. **The report section is named `## Scopes cut by decision`** and holds
   `None.` when empty, since the issue's own words are "cut by decision".
4. **A changelog entry of its own**, not an amendment of the #609 entry: that
   entry is about a build session taking a cut, and the reports reading the
   chart is new behaviour.
5. **The contract test is not pinned in `tests/test-counts.env` and not added
   to the CI workflow**, like its two siblings
   (`tests/test-cooldown-recommendation.sh`, `tests/test-validate-pitch.sh`).
   It runs in this feature's `test.command` only.
6. **`spec_mode: full`**: the issue names none, and the change touches more
   than two files.

## Constraints / What NOT to Build

- No edit to `scripts/auto-build-loop.sh`, `scripts/validate-pitch.sh`,
  `shared/templates/sdd/hill-chart.json`, `tests/test-auto-build-loop.sh` or
  `tests/test-counts.env`. The schema, the validator and the driver already
  do what the issue asks.
- No edit to `/hill`, `/cycle-start` or the `scope-executor` agent: they
  already handle `cut`.
- No new status, no new field in `hill.json`, no migration of existing
  charts.
- No skip or refusal of a phase in the driver (decision 1).
- No change to the first line of a command file or to the `description:` of
  an agent: `docs/features.md` and `docs/configuration-layers.md` are
  generated from them.
- No Session Analytics or Studio change.
- The agents stay read-only on `pitch.md` and `hill.json`.

## Key Entities

- **Scope status**: `uphill`, `downhill`, `done`, `cut`, in
  `specs/pitches/<id>/hill.json` (`scopes[].status`), with an optional
  `note`.
- **Cut line**: `<!-- cut: tasks N,M (owner, YYYY-MM-DD) -->` in a feature's
  `tasks.md`; read by the driver, unchanged here.
- **Hand-kept copies**: each command and agent exists as an authored file
  under `claude_code/.claude/` and an authored file under
  `adapters/claude-code/.claude/`. `scripts/generate.sh` copies the second
  into the plugin and the pi prompts; nothing copies the first to the second.
  The two agent copies differ by one frontmatter line that starts `effort:`.

## Success Criteria

`tests/test-hill-cut-readers.sh` checks all of these and exits non-zero when
one fails.

- **SC-1 Status vocabulary.** The `status` enum of
  `shared/templates/sdd/hill-chart.json` and `VALID_HILL_STATUSES` of
  `scripts/validate-pitch.sh` both hold `cut`;
  `shared/templates/sdd/validate-pitch.sh` is byte-identical to
  `scripts/validate-pitch.sh`.
- **SC-2 Every reader names the status.** Each of these files contains the
  word `cut`: the commands `hill.md` and `cooldown.md`; the agents
  `scope-executor.md`, `cycle-retro.md` and `cooldown-report.md`; the
  templates `cycle-retro-template.md`, `cooldown-report-template.md` and
  `pitch-template.md`; `docs/shape-up-workflow.md`.
- **SC-3 The phrase that carries the meaning.** The fixed string `cut by
  decision` is in `cooldown.md`, `cooldown-report.md`, `cycle-retro.md`,
  `cooldown-report-template.md`, `cycle-retro-template.md` and
  `docs/shape-up-workflow.md`. The fixed string `## Scopes cut by decision`
  is in `cooldown-report-template.md` and in `cooldown-report.md`, and
  `cooldown-report.md` contains `hill.json`.
- **SC-4 The copies agree.** For `hill.md` and `cooldown.md` the file under
  `claude_code/.claude/commands/` is byte-identical to the one under
  `adapters/claude-code/.claude/commands/`. For `scope-executor.md`,
  `cycle-retro.md` and `cooldown-report.md` the two agent copies are
  identical once lines starting `effort:` are left out. The strings of SC-3
  are also in the generated copies: `adapters/claude-code/plugin/commands/`,
  `adapters/claude-code/plugin/agents/`,
  `adapters/claude-code/plugin/templates/sdd/` and
  `adapters/pi/resources/prompts/cooldown.md`.
- **SC-5 The driver writes only `downhill` and `done`.** In
  `scripts/auto-build-loop.sh` every call of the chart writer `hill_set`
  passes `downhill` or `done`, at least one call exists, and the source
  contains `stays cut`.
- **SC-6 The auto-build guide explains both records.**
  `docs/auto-build.md` contains the fixed string `decides what to build from`
  in its "Hill Chart" section.
- **SC-7 Nothing else moved.** `test.command` passes: the validator and
  cooldown contract tests, `tests/test-generate.sh`, `adapters/` not stale
  after `scripts/generate.sh`, the feature index and README inserts not
  stale, `scripts/check-doc-accuracy.sh`, and the site content step.

Not covered by any test: what an agent actually writes when it runs. The
commands and agents are prompts; the test pins their text, as
`tests/test-cooldown-recommendation.sh` does for its feature.
