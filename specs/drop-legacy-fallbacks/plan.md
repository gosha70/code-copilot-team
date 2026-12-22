---
spec_mode: lightweight
feature_id: drop-legacy-fallbacks
risk_category: integration
justification: |
  Deletes one branch in each of five readers that the approved specs of #411
  and #460 already scheduled for removal, and makes an unmigrated entry stop
  the command that needs it. No schema, no new configuration.
status: approved
date: 2026-12-20
issue: https://github.com/gosha70/code-copilot-team/issues/594
origin:
  issue: https://github.com/gosha70/code-copilot-team/issues/594
  user_messages:
    - "2026-12-20: 'Do then in the order of their ids' (#565, #571, #594)"
    - "2026-12-20: the release that drops the fallbacks is 2.3.0"
    - "2026-12-20: spec approved, stopping included, over a message only"
  origin_claim: |
    Stop reading the legacy user home ~/.code-copilot-team and a Pi
    project's .code-copilot-team/ files. Each resolver drops the legacy
    step; a file left there reads as not found, with a message naming
    `cct home migrate` or `pi-code migrate`. `cct doctor`, `cct home` and
    setup.sh keep naming entries still in the legacy home. The structure
    suite's copy check, the #411 and #460 tests and the docs are updated,
    and the CHANGELOG entry is an upgrade note.
---

# Plan: stop reading the two legacy locations (#594)

## Where this differs from the issue and the earlier specs

| They say | This plan | Why |
|---|---|---|
| A file left behind reads as "not found" | So does this, and no code may create the entry while it is left behind | A template or an empty file would shadow the real one, and `migrate` never overwrites |
| (#460) The project "gets no project layer", and doctor says so | `pi-code` stops | Running without a team's limits or security settings is worse than not running |
| (not mentioned) | Session Analytics stops while its config is unmigrated | Its default is to ingest every project |

## Changes

1. **Resolvers.** `scripts/lib/cct-home.sh` and its three copies,
   `session_analytics/home.py`, `runtime/config/home.ts`: `cct_home_path`
   loses its legacy branch. A new `cct_home_unmigrated <path>` gives the old
   path of an unmigrated entry, and nothing otherwise. It takes the resolved
   path, so one set by an override is never taken for an unmigrated entry.
2. **Creators (FR-2).** `scripts/setup.sh`, the Claude Code and Pi
   `setup.sh`, the stamp hook, `routing-state.sh`, `routing-probe.sh`,
   `llm-sessions.sh`, `llm-compat.sh`, `pi-code`, the Pi audit log, and
   Session Analytics' setup, store and graph.
3. **Settings (FR-3).** `session_analytics/config.py` raises a
   configuration error, also for a store or graph configured inside the old
   home: setup before 2.1 wrote that path into `.env`, and after a migrate it
   would be created again, empty. `pi-code` stops before it runs Pi: nothing in the
   runtime acts on a configuration error at session start, so the launcher
   is the only place that can. The loader adds the error for `doctor`.
4. **Messages (FR-4).** The readers of `providers.toml`, `routing.toml` and
   `llms.toml`.
5. **Project files.** `project_file` in `pi-code` and `projectFile` in
   `project.ts` lose the legacy branch; `init` refuses beside an unmigrated
   config, as it does today.
6. **Reports (FR-6)**, docs, the upgrade note, and the tests of
   `test-cct-home.sh`, `test-pi-launcher.sh`, `pi-runtime/`,
   `test-shared-structure.sh` and `test_home.py`.

## Test strategy

Creators are found by a search for every caller of the resolver, kept as a
table (`tests/fixtures/cct-home/callers.txt`), so that a new caller has to be
listed. Each case runs the real script against a throwaway HOME.

## Risks

- **A creator is missed.** The table above is the guard.
- **An installed older launcher** still has the fallback until
  `setup.sh --sync`. It keeps working as it does today; the upgrade note
  says to migrate, then refresh.
- **The way out is blocked** by a check that runs too early. FR-5 has its
  own tests.

## Order

1. Resolvers and reports. 2. Creators. 3. Settings and messages.
4. Project files. 5. Docs. One PR, for 2.3.0.
