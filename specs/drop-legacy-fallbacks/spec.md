---
feature_id: drop-legacy-fallbacks
spec_mode: lightweight
status: approved
date: 2026-12-20
issue: https://github.com/gosha70/code-copilot-team/issues/594
---

# Spec: stop reading the two legacy locations (#594)

## Why now

2.1.0 moved the user home from `~/.code-copilot-team` to `~/.cct`, and a
project's Pi files from `.code-copilot-team/` to `.cct.toml` and its
siblings. Both old places are still read. The owner set the removal for
2.3.0 (2026-12-20).

Deleting the fallback and nothing else would hurt someone who has not
migrated, in two ways the issue does not name:

- **Their file is shadowed.** Setup would write a template `providers.toml`,
  the stamp hook a new ledger, `pi-code` a new `pi/`. `cct home migrate`
  never overwrites, so the real entry is then a conflict to solve by hand.
- **Their settings go back to defaults without a word.** Session Analytics
  treats a missing config as defaults, so a project they opted out is
  ingested. `pi-code` treats a missing `config.toml` the same way, security
  settings included.

## User scenarios

- **US1.** I migrated, or never had the old home. Nothing changes.
- **US2.** I did not migrate and upgrade to 2.3.0. The first command that
  needs an old file stops, names it and the command that moves it. I run
  that, and everything is as it was.
- **US3.** A teammate's repository still has `.code-copilot-team/config.toml`.
  `pi-code` there stops and names `pi-code migrate`, instead of running
  without the team's settings.

An entry is **unmigrated** when it is in the old place and not in the new one.

## Requirements

- **FR-1 One place.** Each resolver returns the new path, always. No code
  reads or writes an entry in an old place, except the two `migrate`
  commands.
- **FR-2 Nothing shadows an unmigrated entry.** No code creates an entry in
  the new home while that entry is unmigrated. Setup checks before it
  installs anything and exits 1. The stamp hook writes nothing and stays
  silent, since it must never disturb a session.
- **FR-3 Settings are never dropped in silence.** Session Analytics and
  `pi-code` refuse to start while their configuration or data is unmigrated.
  For a project's files `pi-code` refuses unless `--no-project-config` is
  given. The Pi runtime, when Pi loads it without `pi-code`, cannot stop a
  session: it reports the unmigrated file as a configuration error, as it
  does a malformed one, and writes no audit log beside the old one.
- **FR-4 One message.** A command that needs an unmigrated entry says what it
  is, where it is, and the command that moves it: `cct home migrate`, or
  `pi-code migrate` for a project. Peer review, routing, auto-build and
  `--llm` say it in place of their "not found".
- **FR-5 The way out always works.** `cct home`, `cct home migrate`,
  `cct doctor`, `pi-code migrate`, `pi-code doctor`, `--help` and `--version`
  run whatever is unmigrated.
- **FR-6 Still named.** `cct home`, `cct doctor` and `setup.sh` keep listing
  what is in the old home, as not read.
- **FR-7 Unchanged.** `CCT_HOME` set: the old home is not looked at. An entry
  in both places: the new one is read, the old one reported. Nothing is
  moved or deleted except by the two `migrate` commands.

## Constraints

- The rule stays the same in Bash, Python and TypeScript, and the installed
  Bash copies stay identical to the library.
- No new configuration key, and no switch to bring the fallback back.

## Not included

- Removing the `migrate` commands, or the conflict and leftover reports.
- What the Pi runtime does with a configuration error. Today it reports it
  and goes on with defaults, for a malformed file too.
- The released pages in `docs/visual/`.

## Done when

- For each place that creates an entry, a test starts with it unmigrated,
  runs it, and finds the new home without that entry and the old file
  unchanged.
- Tests show that an opted-out project and a Pi security setting, both
  unmigrated, stop the command instead of being ignored.
- After `migrate`, each stopped command works.
- The tests that pinned the fallback now pin its removal.
- `docs/cct-home.md`, the Pi reference and quickstart describe the new rule,
  and the changelog has an upgrade note.
