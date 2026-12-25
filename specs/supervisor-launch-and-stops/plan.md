---
spec_mode: full
feature_id: supervisor-launch-and-stops
risk_category: integration
justification: |
  It changes when the cooldown supervisor launches the driver again and how
  it starts a run, in the loop an unattended night is left to.
status: approved
date: 2026-12-25
issue: https://github.com/gosha70/code-copilot-team/issues/629
origin:
  issue: https://github.com/gosha70/code-copilot-team/issues/629
  urls:
    - https://github.com/gosha70/code-copilot-team/pull/643
  transcripts:
    - specs/supervisor-launch-and-stops/origin/2026-12-25-issue-629-and-pr-643.md
  user_messages:
    - "2026-12-25: continue working on the next issues. You are allowed to init a group of agents - each group works on each issue: you can use Fable for plan and final CR; otherwise - use Opus 5.6 with appropriate effort"
  origin_claim: |
    Issue #629, "Also seen, smaller": "`cooldown-supervisor.sh` always
    launches the driver with `--resume`, so it cannot start a run that has no
    ledger yet (`--resume but no ledger`). The first launch has to be the
    driver itself, and the supervisor takes over after the first park."
    Pull request #643, "Seen while doing this, older than this change, not
    fixed", item 2: "The supervisor can take a stop for a usage limit. If the
    session's words include one like "quota", `cooldown-supervisor.sh` waits
    and restarts instead of stopping. Reproduced." Expected: the supervisor
    can start a run, and a stop that needs a person is left for the person,
    while a real usage limit is still waited out.
---

# Plan: the cooldown supervisor starts a run, and reads a stop from the driver's record

Approved under the owner's instruction of 2026-12-25 for this batch:
"continue working on the next issues. You are allowed to init a group of
agents - each group works on each issue: you can use Fable for plan and final
CR; otherwise - use Opus 5.6 with appropriate effort". The owner reviews the
pull request; nobody else merges.

## Files

| File | Change | Requirement |
|---|---|---|
| `scripts/cooldown-supervisor.sh` | where the driver's ledger is; the launch with or without `--resume` at both launch sites; the refusal when a ledger it found is gone; what a driver exit means; the park's reason; one line of the header comment | FR-1 to FR-17 |
| `tests/test-cooldown-supervisor.sh` | the scenarios SC-1 to SC-18, with a stand-in driver | SC-1 to SC-20 |
| `docs/auto-build.md` | one paragraph of "A Session That Did Not Finish" and one new section | FR-18 |
| `adapters/pi/docs/unattended-runs.md` | "Resuming after a usage-limit pause" | FR-18 |
| `CHANGELOG.md` | one new entry under `[Unreleased]`, "Fixed" | FR-18 |

Not changed: `scripts/auto-build-loop.sh`, anything under `scripts/lib/`,
any routing suite, `tests/test-counts.env`, `docs/repo-structure.md` (the
supervisor's suite has no pinned count), `shared/skills/auto-build-loop/SKILL.md`
(its one sentence about the supervisor, that exit 6 is terminal, stays true),
`docs/llm-routing.md` (it says nothing about how a routed run is started).

## Design

### Where the driver's ledger is

The supervisor computes the driver's ledger directory by the driver's own
rule (spec, Terms) from its `--worktree`, `CCT_AUTOBUILD_DIR` and the feature
id. It reads `state.json` and `escalations/esc-N.json` there with `jq` and
plain file tests, and writes nothing there.

### The launch (FR-1 to FR-6)

One decision, made in the supervision loop after the caps checks and before
either mode launches, so plain and routed mode share it:

- `CCT_SUPERVISOR_HARNESS_CMD` set: nothing is decided; the command runs as
  given.
- `state.json` is there (any kind of file, a dangling link included): this
  launch passes `--resume`, and the supervisor's ledger records that the
  driver's ledger has been found.
- it is not there, and the supervisor's ledger says it has been found
  before: park (FR-3), without counting an attempt and without launching.
- it is not there otherwise: this launch goes without `--resume`, and the
  journal says so (FR-6).

Both launch sites, `run_harness` and the launch inside `routing_iteration`,
take the same decision; the routed site's command is a string given to
`bash -c`, so the option is added or left out inside that string. After a
launch returns, at both sites, the supervisor looks again and records the
ledger as found when it is there. That second look is what catches a ledger
that a first launch made and that is gone by the next launch.

The decision is not taken inside `routing_iteration` once the routed
attempt's started record is written: a park there would leave a started
record with no result, which routed recovery reads as an attempt of unknown
outcome.

The record is one boolean in the supervisor's `run.json`. An older
supervisor ledger has no such field, which reads as "not found yet".

A value that is sometimes empty must not be expanded as an empty array under
`set -u`: Bash 3.2 fails on that.

### What a driver exit means (FR-7 to FR-13)

All in `classify`, which keeps setting `KIND` and `EVIDENCE` without a
subshell. Before a launch the loop notes the highest escalation number in
the driver's ledger (counting up from `esc-1.json`, as the driver does when
it numbers a new one). After the launch `classify` applies the rules of the
spec in order. Three things to keep exact:

- **The stop record is this launch's.** Only a record numbered above the
  number noted before the launch counts. An older unresolved record, a
  record that does not parse, and a record that reads `resolved: true` are
  all "no stop record", and exit 4 without one parks.
- **The limit wording is matched at the start of the detail**, and only
  under reason `build_session_error`. The same words later in the detail, or
  under another reason, are a session's quoted text.
- **The usage pattern is applied to the detail of a `provider_unavailable`
  record**, never to the output, when the exit is 4.

The driver's `status` is read once for FR-10 and FR-11. A `state.json` that
is missing or does not parse reads as no status, and the exit then falls to
FR-12.

A park that these rules decide keeps the existing reason text, "non-usage
breaker: harness exit N", and adds what decided it (FR-13). The same text
goes to the notification.

### Messages that can appear together

- A park under FR-8, FR-9c or FR-11 follows the driver's own output of that
  launch, which the supervisor passes through: the driver's `PARK:` line, its
  report line, or its refusal. The driver's text says how to go on. The
  supervisor's line adds what it read and no instruction, so the two cannot
  disagree.
- The park of FR-3 is printed with no driver output, because nothing was
  launched. It is the only message of this change that tells the owner what
  to do (FR-17), and SC-7 follows both ways it names.
- A first launch prints one line saying that no driver ledger was found,
  before the existing "launch attempt" line.

### Seen in the driver, not changed here

Run on this branch with the real driver and the driver suite's mock session,
`advisory` profile: a run parks; the driver is started again without
`--resume`. It does not refuse. It sets the existing ledger's status to
`building`, runs the phase's build session again, debits it in that ledger,
and at its stop writes a private bundle beside the ledger ("the canonical
ledger belongs to another attempt"), leaving the first run's ledger at
`committing` with its escalation unresolved. The refusal "ledger already
exists" sits in `init_ledger`, which the attended path calls only when no
`state.json` is there. This is the driver's, another group's script, and is
reported to the orchestrator. It is why the supervisor decides by looking
itself (FR-1) and refuses on its own record (FR-3).

## Documentation

- **`docs/auto-build.md`, "A Session That Did Not Finish".** The paragraph
  that begins "Under `scripts/cooldown-supervisor.sh` with an attended
  `--profile`" says today that the park's detail matches the usage-limit
  pattern. It becomes: the supervisor reads the park's record, and for
  `build_session_error` with a detail that opens with the driver's limit
  words it cools down and relaunches with `--resume`. The rest of that
  paragraph (what the resume then needs; exit 6 under `unattended`) stays.
- **`docs/auto-build.md`, a new section "Under the Cooldown Supervisor"**,
  placed directly after "A Session That Did Not Finish". It says: the
  supervisor can start a run (a launch without `--resume` when the feature
  has no ledger in the worktree, with the supervisor's `--profile`; an owner
  who needs `--start-phase`, `--config` or `--max-phases` starts the driver
  and lets the supervisor resume); that a first launch which ends before a
  ledger exists is repeated the same way; the park when a ledger it found is
  gone, with the two ways on; the table of what each driver exit does (the
  "After" column of the spec's table, in the reader's words); that a Codex
  or Pi session that ends on a limit without the driver naming it parks;
  that `--routing` reads a failed launch by the routing rules instead; and
  that a landed run still ends the supervisor `parked` when `tasks.md` keeps
  unchecked boxes. No other section of that file is edited: other changes in
  this batch edit the same file.
- **`adapters/pi/docs/unattended-runs.md`, "Resuming after a usage-limit
  pause".** The first paragraph says a run "always resumes manually"; the
  supervisor paragraph says it "wraps that driver". They say now that the
  supervisor starts the run when there is no ledger and resumes it
  otherwise. The "usage limit" bullet says what counts: the driver's record
  of a session that ended on the limit, or of a rate-limited reviewer, and
  for an exit the driver left no record of, the usage-limit pattern in the
  output. The "any other breaker" bullet says a milestone pause and every
  other park stop for a person whatever their text says.
- **The supervisor's header comment**: the line that gives the default
  command says it passes `--resume` once the feature has a ledger. `--help`
  prints lines 13 to 33 of the file, so the header keeps its line count: the
  line is reworded in place.
- **`CHANGELOG.md`**: one entry under `[Unreleased]`, "Fixed", in the style
  of its neighbours: the supervisor can start a run; a stop is read from the
  driver's record, so a stop for a person is not waited out; what is still
  recognised as a limit; that `--routing` is unchanged there. It refers to
  issue #629 without a closing word.

A Markdown link shown as an example is described in words, never written
out: the site's content step reads link syntax.

## Test strategy

Everything is in `tests/test-cooldown-supervisor.sh`, which has no pinned
count.

- **The stand-in driver.** The default command is
  `<the supervisor's repo>/scripts/auto-build-loop.sh`, so the suite copies
  `scripts/cooldown-supervisor.sh` and `scripts/lib/` into a temporary
  directory's `scripts/` and writes a stand-in `auto-build-loop.sh` beside
  them. The stand-in records its arguments and the profile and backend
  variables, refuses `--resume` without `state.json` (exit 1) and a start
  without `--resume` over one (exit 1), and plays a scripted step per call:
  exit 1 before any ledger; park with a given reason and detail (writes
  `state.json` with `status: parked` and the next `esc-N.json`, exit 4);
  pause (`status: milestone-paused`, exit 3); finish (`status: done`, exit
  0). The launch scenarios SC-1 to SC-8 need it. The classification
  scenarios may use it or the suite's existing mock command, which then
  writes the ledger files itself.
- **Routed mode (SC-8)** uses the same copy with `--routing`, a registry of
  one claude-code profile (the shape `supreg` writes in
  `tests/test-routing-failover.sh`), `CCT_ROUTING_REGISTRY`,
  `CCT_ROUTING_STATE` and a throwaway `HOME`.
- **A ledger that disappears (SC-7)**: the sleep seam,
  `CCT_SUPERVISOR_SLEEP`, is run as one command word, so the test points it
  at a small executable that moves the driver's ledger aside.
- **The wording guard (SC-18)** greps `scripts/auto-build-loop.sh` for the
  two phrases.
- **Each rule broken once (SC-20).**
- Fixtures live in temporary directories, removed with the suite's own
  `rm -r`. Nothing depends on `chmod`.

## What was tried

A prototype of this design was run from a copy of `scripts/` (not in the
repository):

- the supervisor's suite: 67 passed, 0 failed, unchanged;
- `tests/test-routing-failover.sh` 260, `tests/test-routing-recovery.sh` 426,
  `tests/test-routing-delegation.sh` 186 and `tests/test-routing-config.sh`
  379 passed with the prototype in place, so the routed path and the
  structural checks on the script's text hold;
- every scenario SC-1 to SC-17 with a stand-in driver, with the result the
  spec gives, and each "Before" row of the spec's table against the
  unchanged script;
- over the real driver with the driver suite's mock session and reviewer:
  no ledger, a first session that ends on a 429 limit, a cooldown, a
  `--resume` that builds the phase and lands; an `incomplete_phase` stop
  with "quota" in the session's words, which parks after one session; a
  checkout that is not on the feature's branch, which the driver refuses.

## test.command

Hermetic: a throwaway `HOME`, stubs for `cmux` and `osascript` first on
`PATH`, node 24 first when it is installed, `LC_ALL=en_US.UTF-8`. It runs
`bash -n` on the supervisor, the supervisor's suite, the four routing suites
that drive the supervisor or check its text, the docs gate and the site's
content step. On the branch before any build it passed in 581 seconds on the
planning host; `timeout_sec` is 2400.

## Phases

One. The change is one script, its suite and three pages.

## Risks

- **The limit wording is the driver's prose.** If the driver rewords it, the
  supervisor parks where it used to wait: the safe direction, and SC-18 fails
  first.
- **A reviewer's provider error that is not a limit but matches the
  pattern** still gets a cooldown (FR-9b). The resume then checks the
  reviewer's health before anything is paid for, and the caps bound it.
- **The routed launch site** is inside a pipeline with its own recorded
  attempts. The decision is taken before that pipeline starts and only the
  command string and one look after the launch are touched there.
- **The supervisor's structural checks** count exact text in the script
  (launch chains, the single `EXIT` trap, the git-mutation pattern). New
  code must not add a second trap, a `git` command, or text those counts
  match.
