---
spec_mode: full
feature_id: supervisor-launch-and-stops
risk_category: integration
status: approved
date: 2026-12-25
issue: https://github.com/gosha70/code-copilot-team/issues/629
---

# Spec: the cooldown supervisor starts a run, and reads a stop from the driver's record (issue #629)

`scripts/cooldown-supervisor.sh` keeps an auto-build run alive over
usage-limit pauses: it launches the driver, `scripts/auto-build-loop.sh`,
and after each exit decides whether to wait and launch again, to stop for a
person, or to end. Two defects make it unsafe to leave a night to it:

1. It cannot start a run. Every launch passes `--resume`, and the driver
   refuses `--resume` when the feature has no ledger yet. Issue #629 records
   this under "Also seen, smaller".
2. It can take a stop that needs a person for a usage limit. It searches
   everything the driver printed for words such as "quota", "capacity",
   "rate limit" and "429". A stop that quotes a session's own words can
   contain one; the supervisor then waits and launches the driver again.
   Pull request #643 records this under "Seen while doing this", item 2.

The pull request closes no issue: issue #629 stays open for its other items.

## What was seen and reproduced

All on this branch at `5feb38b`, with the supervisor run from a copy of
`scripts/` beside a stand-in driver that records its arguments and keeps a
ledger shaped like the driver's, and, where it says so, over the real driver
with the driver suite's mock sessions.

- **No ledger.** The supervisor launches `auto-build-loop.sh <id> --resume`,
  the driver prints `Error: --resume but no ledger at …/state.json.` and
  exits 1, and the supervisor parks ("non-usage breaker: harness exit 1").
  With `--routing` the same launch parks as `routing_unknown_failure`.
- **A stop taken for a limit.** A driver stop `incomplete_phase` whose detail
  reads "… the build session said: AUTO-BUILD-INCOMPLETE: disk quota values
  are not specified", exit 4: the supervisor records a usage limit, waits and
  launches again. The same stop with "size" in place of "quota" parks.
- **What the relaunch does.** For `incomplete_phase` with a clean tree and no
  phase commit, the driver's `--resume` runs the phase's build session again.
  So the mistake spends a session on a stop that was the owner's to decide.

The same search also misreads these (each run against the unchanged script):

| The driver | Its output has a pattern word | Before this change |
|---|---|---|
| pauses at a milestone (exit 3) | a phase titled "rate limiter" | waits, launches again |
| parks for any reason (exit 4) | in a session's or a reviewer's quoted words | waits, launches again |
| refuses `--resume` of a parked run (exit 1) | the refusal quotes what the build session said | waits and relaunches until the cooldown cap, then ends `failed` |
| lands the run (exit 0) | anywhere in the run's output | records a usage limit, notifies a cooldown, waits, launches again |

## Terms

- **The driver's ledger**: the directory the driver keeps for a feature,
  `<worktree>/<root>/<feature-id>/`, where `<root>` is `CCT_AUTOBUILD_DIR`
  when set and `.cct/auto-build` otherwise. Its `state.json` holds the run's
  `status`; `escalations/esc-N.json` holds one record per park, numbered
  from 1, each with `reason`, `detail` and `resolved`.
- **The stop record of a launch**: the highest-numbered escalation record in
  the driver's ledger after the launch, when all of these hold: its number is
  higher than the highest number that was there before the launch; it is a
  JSON object; `resolved` is `false`; `reason` and `detail` are strings. A
  launch with no such record has no stop record.
- **The limit wording**: the words the driver itself puts at the start of a
  `build_session_error` detail when a session ended on the account's usage
  limit (`session_cutoff_guard`): `the session ended on a usage limit ` or
  `the session hit the usage limit `. The session's own text follows these
  words in the detail and never precedes them.
- **The usage pattern**: `CCT_SUPERVISOR_USAGE_PATTERN`, by default
  `CCT_SUPERVISOR_DEFAULT_USAGE_PATTERN` in
  `scripts/lib/supervisor-defaults.sh`. It does not change.
- **The default command**: the driver as the supervisor launches it when
  `CCT_SUPERVISOR_HARNESS_CMD` is not set.
- **Plain mode** and **routed mode**: the supervisor without and with
  `--routing`.

## User Scenarios

### US1: Start an unattended night with the supervisor (Priority: HIGH)

- **Given** an approved feature with no driver ledger, **when** the owner
  runs the supervisor, **then** the first launch is the driver without
  `--resume`, and every later launch of that run is with `--resume`.
- **Given** a run the owner started with the driver, **when** the owner runs
  the supervisor, **then** it resumes that run, as it does today.
- **Given** a first launch that ended before the driver wrote a ledger,
  **when** the supervisor launches again, **then** that launch is again
  without `--resume`.
- **Given** a supervised run whose driver ledger the supervisor has found and
  no longer finds, **when** the next launch is due, **then** nothing is
  launched and the supervisor parks, naming the ledger.

### US2: A stop for a person is left for the person (Priority: HIGH)

- **Given** a driver stop that is not a usage limit, **when** its text holds
  a word of the usage pattern, **then** the supervisor parks at once: no
  cooldown, no second launch.
- **Given** a session that ended on the usage limit under an attended
  profile, **when** the driver parks, **then** the supervisor waits the
  cooldown and resumes, as it does today.

## Requirements

### The launch

- **FR-1** Before each launch of the default command, in plain and in routed
  mode, the supervisor looks for `state.json` in the driver's ledger. If a
  file of any kind is there (a regular file, a directory, a link, a link
  whose target is missing), the launch passes `--resume`. If nothing is
  there, the launch does not pass `--resume`. Nothing else about the command
  or its environment differs between the two.
- **FR-2** The supervisor gets no new option. A first launch takes the
  profile from the supervisor's `--profile`, through the same environment
  variables a resume gets, and the backend the same way. The driver's
  `--start-phase`, `--config` and `--max-phases` are not passed: an owner who
  needs one starts the driver, and the supervisor then resumes that run
  (FR-1).
- **FR-3** The supervisor remembers, in its own ledger, that it has found
  the driver's ledger: when it finds `state.json` before a launch, and when
  it finds it after a launch returns, in plain and in routed mode. Once that
  is recorded, a launch of the default command that would find no
  `state.json` is not made. The supervisor ends `parked` with exit 4, sends
  the `parked` notification, and the reason names the missing path. The
  refused launch is not counted as an attempt.
- **FR-4** A launch that returns without a `state.json` in the driver's
  ledger records nothing under FR-3. The next launch, in the same supervisor
  run or a later one, is then decided by FR-1 alone, so it is again a launch
  without `--resume`. It is counted and capped like any launch (FR-14).
- **FR-5** When `CCT_SUPERVISOR_HARNESS_CMD` is set, the command is used as
  given, as today, and the refusal of FR-3 does not apply.
- **FR-6** Each time the supervisor decides that the next launch goes
  without `--resume`, its journal records that the driver had no ledger and
  the path it looked at.

### What a driver exit means (plain mode)

The order is the order of the rules. The first that applies decides. They
hold whatever command is launched: exit 3, 4 and 6 are read as the driver's
exit codes under `CCT_SUPERVISOR_HARNESS_CMD` too.

- **FR-7** Exit 6 is terminal, as today, before any other rule.
- **FR-8** Exit 3 (the driver paused at a milestone) parks. The output is
  not searched.
- **FR-9** Exit 4 (the driver parked) is decided by the stop record of the
  launch, and the output is not searched:
  - **a.** reason `build_session_error` and a detail that starts with the
    limit wording: a usage limit. The evidence kept is the detail.
  - **b.** reason `provider_unavailable` and a detail that matches the usage
    pattern: a usage limit. The evidence kept is the detail.
  - **c.** any other stop record, and no stop record: the supervisor parks.
- **FR-10** Exit 0 with `status` `done` in the driver's ledger is a clean
  exit. The output is not searched. What the supervisor does with a clean
  exit does not change.
- **FR-11** Any other non-zero exit, when the driver's ledger reads `parked`,
  `milestone-paused` or `terminated_policy`, parks: the driver did not
  continue a run that is stopped. The output is not searched.
- **FR-12** Every other exit is classified as today: the usage pattern over
  the whole output, then exit 0 as clean and anything else as a park.
- **FR-13** A park under FR-8, FR-9c or FR-11 says what decided it, in the
  supervisor's ledger (`last_reason`), its journal, the line it prints and
  the notification: the driver's reason with the escalation's name, or that
  no escalation record of the launch was found and where it looked, or the
  milestone pause, or the status the driver's ledger reads. It states what
  the supervisor read. It gives no instruction: the way on is in the driver's
  own output and record.
- **FR-14** The caps are untouched. Every launch is counted against
  `--max-attempts`, every cooldown against `--max-cooldowns`, and both caps
  and the wall-clock cap are checked before every launch, including a launch
  without `--resume`. No rule here launches the driver more often than
  before for the same sequence of driver exits.
- **FR-15** The limit wording has one definition in the supervisor, with a
  comment naming the driver function that writes it. The supervisor's suite
  fails when `scripts/auto-build-loop.sh` no longer contains either phrase.
- **FR-16** Routed mode classifies a launch as it does today.

### Messages

- **FR-17** The one new message that says what to do is the park of FR-3.
  It says: that the driver's ledger at the named path was there earlier in
  this supervised run and is gone; that the feature is not started again;
  and that the supervisor resumes the run once that ledger is back, restored
  or made by a run of the driver the owner starts. No other message of this
  change tells the owner what to do.

### Documentation

- **FR-18** `docs/auto-build.md`, `adapters/pi/docs/unattended-runs.md`, the
  supervisor's header comment and `CHANGELOG.md` say what the supervisor now
  does, as plan.md lists. No page describes a behaviour this change does not
  build.

## Constraints

- Bash 3.2 with BSD tools and Bash 5 with GNU tools, as root too. No test
  fixture depends on `chmod` alone, and none raises a real signal.
- The supervisor still issues no git command in plain mode, and its source
  still holds no git mutation command (both checked by its suite).
- The supervisor reads the driver's ledger and never writes it.
- `scripts/auto-build-loop.sh` and `scripts/lib/` are not changed.
- The suite's structural checks on the supervisor's text keep passing
  unchanged (`tests/test-cooldown-supervisor.sh`,
  `tests/test-routing-config.sh`, `tests/test-routing-failover.sh`).

### What each driver exit does, before and after (plain mode)

| The driver | Before | After |
|---|---|---|
| exit 6 | terminal | the same |
| exit 3, no pattern word in the output | parks | parks |
| exit 3, a pattern word in the output | cooldown, launch again | parks |
| exit 4, a session ended on the usage limit (`build_session_error` with the limit wording) | cooldown, resume, because the detail has "usage limit" in it | cooldown, resume, because the record says so |
| exit 4, `provider_unavailable`, the provider's error matches the pattern | cooldown, resume | the same, read from the record's detail |
| exit 4, `provider_unavailable`, no pattern word | parks | parks |
| exit 4, any other reason, a pattern word anywhere in the output | cooldown, resume | parks |
| exit 4, any other reason, no pattern word | parks | parks |
| exit 4, no stop record of the launch, a pattern word in the output | cooldown, resume | parks |
| exit 0, the driver's ledger reads `done`, a pattern word in the output | cooldown, launch again | clean exit |
| exit 0 otherwise | the pattern, then clean | the same |
| another non-zero exit over a ledger that reads `parked`, `milestone-paused` or `terminated_policy`, a pattern word in the output | cooldown and relaunch up to the cap | parks |
| another non-zero exit otherwise | the pattern, then parks | the same |

A session of the Codex backend that ends on a limit, and one of the Pi
backend that ends with a non-success subtype, reach the supervisor as
`build_session_error` with a detail such as `build session subtype=error
(phase 1)`. That detail has neither the limit wording nor a pattern word, so
the supervisor parks, before this change and after it. Only the driver could
tell these apart, and it does not today.

### What this does not cover

- **Routed mode's reading of a failed launch.** With `--routing` a failed
  launch goes through the routing classifier
  (`scripts/lib/routing-result.sh`), which also reads the driver's whole
  output, with its own patterns. Reproduced on this branch: an
  `incomplete_phase` stop whose quoted words include "rate limit" is given
  one retry on the same profile, which launches the driver again; "quota"
  alone is not. That classifier has its own recorded-decision and recovery
  rules and four suites; changing it is a separate piece of work. FR-1 to
  FR-6 apply to routed mode; FR-7 to FR-13 do not.
- **A landed run that the supervisor reports as parked.** After a clean exit
  the supervisor counts unchecked boxes in `tasks.md`. The bundles of this
  repository keep their checkpoint boxes unchecked, so a run the driver
  landed ends the supervisor as `parked` ("clean exit with N unchecked
  task(s)"), exit 4. Seen with the real driver. Not changed here.
- **Names git quotes in a delegation packet's scope check**
  (`rt_packet_evaluate`). The names are compared as git prints them, so a
  changed file with a non-ASCII letter, a quote or a backslash in its name is
  refused. It fails closed. The fix is not as small as the driver's: the
  line count that guards against a rewrite reads the same quoted names, so
  letting such a name through the scope check alone would switch that guard
  off for it. Left as it is.
- **A usage limit the driver does not name.** See the paragraph under the
  table.
- **A structured field for the limit.** The limit wording is prose the driver
  writes. A field in the escalation record would be better; it needs a change
  in the driver, which this change does not touch. FR-15 guards the wording
  meanwhile.

### What stays open in issue #629

Everything but the supervisor's launch. The pull request names no issue with
a closing word.

### What NOT to build

- No new supervisor option, and no pass-through of driver options.
- No change to the usage pattern, the caps, the cooldown, the notification
  contract or the supervisor's exit codes.
- No change to what a clean exit means (the unchecked-box rule).
- No change to routed mode beyond FR-1 and FR-3.
- No search of other worktrees for a ledger, and no git command in plain
  mode.

## Success Criteria

Each is a scenario of `tests/test-cooldown-supervisor.sh`. "The stand-in
driver" is a script the suite writes beside a copy of the supervisor: it
records its arguments and environment, refuses `--resume` without a ledger
and a fresh start over one as the driver does, and writes `state.json` and
escalation records in the driver's shape.

- **SC-1** No driver ledger: the stand-in is launched once, without
  `--resume`, with the supervisor's profile and backend in its environment;
  the supervisor ends `done`, exit 0. The journal has the entry of FR-6.
- **SC-2** A driver ledger is there: the launch passes `--resume`.
- **SC-3** `state.json` is a directory, and in a second case a link whose
  target is missing: the launch passes `--resume` in both.
- **SC-4** `CCT_AUTOBUILD_DIR` names another root holding the ledger: the
  launch passes `--resume`.
- **SC-5** The first launch exits 1 before writing a ledger: the supervisor
  parks, exit 4. Run again, it launches without `--resume` again and ends
  `done`. Two attempts are recorded.
- **SC-6** The first launch stops on a usage limit (the limit wording); the
  supervisor cools down once and the second launch passes `--resume`; it ends
  `done`. `last_usage_evidence` holds the record's detail.
- **SC-7** The driver's ledger disappears during the cooldown of SC-6's
  kind: no second launch; `parked`, exit 4; the reason names the path; the
  attempt count is still 1. Run again unchanged: still parked, still one
  launch. Then each way of FR-17 is followed to its end in its own project:
  the ledger is put back and the supervisor resumes it to `done`; a ledger is
  made by running the stand-in driver directly and the supervisor resumes it
  to `done`.
- **SC-8** Routed mode with a one-profile registry and no driver ledger: the
  stand-in is launched without `--resume`; run again, with `--resume`.
- **SC-9** `incomplete_phase`, detail "… the build session said:
  AUTO-BUILD-INCOMPLETE: disk quota values are not specified", exit 4:
  `parked`, exit 4, no cooldown, one launch, and `last_reason` names
  `incomplete_phase` and the escalation.
- **SC-10** Both forms of the limit wording, each with the detail the driver
  suite records for it (issue #586's scenarios): one cooldown, then resume.
- **SC-11** `build_session_error` whose detail starts "the session ended
  with an error result" and quotes "quota … rate limit 429": parks.
- **SC-12** The limit wording inside quoted words: under `incomplete_phase`,
  and under `build_session_error` after another opening: parks in both.
- **SC-13** `provider_unavailable` with "HTTP 429 Too Many Requests" in the
  detail: one cooldown, then resume. With "failed healthcheck": parks.
- **SC-14** Exit 3 with "rate limiter" in the output: parks, one launch.
- **SC-15** Exit 4 and a pattern word in the output, with no stop record of
  the launch: an older unresolved limit record is the only one; the newest
  record is not valid JSON; the newest record reads `resolved: true`. Parks
  in all three, one launch each.
- **SC-16** Exit 1 with a pattern word, the driver's ledger reading
  `parked`: parks, one launch. The same exit with no driver ledger: cools
  down, as today.
- **SC-17** Exit 0, the driver's ledger reading `done`, a pattern word in
  the output: `done`, no cooldown, `last_usage_evidence` empty.
- **SC-18** The driver's source holds both phrases of the limit wording
  (FR-15).
- **SC-19** Every assertion the suite had before still passes unchanged, and
  `tests/test-routing-config.sh`, `tests/test-routing-failover.sh`,
  `tests/test-routing-recovery.sh` and `tests/test-routing-delegation.sh`
  pass with their pinned counts unchanged.
- **SC-20** Each new rule has a scenario that fails without it. The builder
  shows this once per rule by breaking the rule, running the scenario, and
  restoring it, and lists the result in its final message.

## Decisions taken without the owner

1. **A first launch is chosen by the ledger's absence, not by an option.**
   The supervisor looks just before each launch and never starts afresh
   when a `state.json` is there. It does not lean on the driver to refuse
   such a start: on an attended profile the driver at `5feb38b` does not
   (plan.md, "Seen in the driver"). A run that lives in another worktree
   holds its branch there, and the driver refuses to start when the checkout
   is not on the configured branch (run over the real driver: `Error:
   current branch 'main-dev' does not match configured`).
2. **A ledger that was there and is gone is never started over** (FR-3).
   Before this change that case stopped with the driver's "no ledger"
   refusal; it still stops.
3. **`provider_unavailable` keeps its cooldown when the provider's error
   matches the pattern** (FR-9b). That stop is about a service, not a
   decision, and the reviewer being rate limited is what the supervisor is
   for. The pattern is read in the record's detail only.
4. **A park with no readable record of the launch stays a park** (FR-9c),
   whatever the output says.
5. **Routed mode's classifier is left alone**, and so are the unchecked-box
   rule and the quoted names (see "What this does not cover").
6. **No driver option is passed through** (FR-2).
7. **Exit 3 and exit 4 mean the driver's pause and park for any launched
   command.** `CCT_SUPERVISOR_HARNESS_CMD` is documented as a test seam, and
   the one other caller in the repository, the routing evaluation, runs
   with `--routing`.
