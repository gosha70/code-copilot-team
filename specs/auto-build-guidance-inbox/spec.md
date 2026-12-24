---
spec_mode: full
feature_id: auto-build-guidance-inbox
risk_category: integration
status: approved
date: 2026-12-22
issue: https://github.com/gosha70/code-copilot-team/issues/575
---

# Spec: a guidance inbox for a running auto-build (#575)

Once a run starts, a person can influence it only by waiting for it to stop
or by killing it. This adds an inbox of short notes that the driver reads
when a phase starts, records in the ledger, and passes to the phase's
sessions and its reviewer as advice. A note is advice on how to build the
phase. It is not a way to change what the run was admitted to build.

## User Scenarios

### US1: Steer the next phase without stopping the run (Priority: HIGH)

**Given** a run that is building phase 2
**When** I leave a note ("use the existing `RetryPolicy`, don't add another")
**Then** phase 3's build session, its fix sessions and its reviewer are given
the note as advice, phase 2 is not disturbed, and the ledger records the
note, its hash and the phase that received it

### US2: The run's contract holds whatever a note says (Priority: HIGH)

**Given** a note that asks to skip a task, drop a requirement, change the
verification or raise a cap
**When** the next phase starts
**Then** the spec, the tasks, the verification, the config snapshot and the
caps are what they were, the driver's gates judge the phase as they do today,
and the run does not stop because the note exists

### US3: A run meant to need nobody reads no notes (Priority: HIGH)

**Given** a run under the `unattended` profile whose `automation.json` does
not opt in
**When** a note is in the inbox
**Then** the driver reads nothing from the inbox, says so in the journal, and
the note stays where it is

### US4: See afterwards what was said (Priority: MEDIUM)

**Given** a run that has stopped or landed
**When** I open its run report
**Then** it lists every note, the phase that received it, every entry the
driver refused, and any note that was never read

## Requirements

### The inbox and the command

- **FR-1 Where notes go.** The inbox is `inbox/` inside the run's ledger
  directory (`.cct/auto-build/<feature-id>/inbox/`, following
  `CCT_AUTOBUILD_DIR`). A note is an entry there whose name ends in `.md` and
  does not start with a dot. Every other entry is left untouched and is not
  read. The driver does not create the inbox; a missing inbox means no notes.
  An inbox that is a symlink, or anything but a directory, is not followed
  and not read: the driver journals `guidance_ignored` with that reason.
- **FR-2 `cct run note <feature-id> "<text>"`** writes one note. It resolves
  the project as `CCT_PROJECT_DIR`, else the git top level of the current
  directory, and the ledger root as the driver does. It writes the text to a
  dot-prefixed temporary file in the inbox and renames it to
  `<UTC timestamp>-<pid>.md`, so the driver never sees half a note. It prints
  the note's path and, as far as `state.json` says, when the note is read: when
  the next phase starts; after `--resume`, for a stopped run; only if a resume
  restarts the last phase, once that has started; or not at all, for a run
  that is done. It starts no session and calls no launcher.
- **FR-3 What the command refuses** (exit 2 for usage, exit 1 otherwise, one
  line on stderr, nothing written): a missing feature id or text; a feature
  id that is not a plain name (letters, digits, `.`, `_`, `-`); a feature with
  no `specs/<id>/` or `specs/pitches/<id>/` directory in the project; text
  that is empty or only whitespace; an inbox path that git does not ignore
  (`git check-ignore`), because the note would then show in the worktree and
  could be staged by a build commit.
- **FR-4 The command warns, and still writes,** when the run's `state.json`
  records that this run does not read the inbox (FR-6).

### When the driver reads the inbox

- **FR-5 Only when a phase's build session is about to start.** The driver
  takes notes in at one point: in a phase, immediately before it composes the
  build prompt. That is the first start of each phase, and the restart of a
  phase's build session after a stop (`--resume` on a phase with no build
  commit). Nothing else reads the inbox: not a turn-limit continuation, a fix
  session, a review round, a gate, a resume that continues a phase past its
  build commit, or the end of the run. A note that arrives at any other time,
  including while the run is stopped, waits in the inbox for the next such
  point. A note that arrives after the last phase's build session started is
  never read (FR-17 reports it).
- **FR-6 Who reads it.** The inbox is read under `advisory`, `pr` and `merge`
  unless `guidance.enabled` is `false`. Under `unattended` it is read only
  when `guidance.enabled` is `true` in the frozen config snapshot. The
  driver records the answer in `state.json` (`guidance.enabled`) at the start
  of every run and resume. When the inbox is not read and holds notes at a
  point where FR-5 would have read it, the driver journals `guidance_ignored`
  with the count and the reason, and reads, moves and hashes nothing.
- **FR-7 The config block.** `automation.json` gains an optional, closed
  `guidance` object: `enabled` (boolean), `max_notes_per_phase` (integer 1 to
  100, default 10) and `max_note_bytes` (integer 1 to 65536, default 8192).
  It is valid under schema version 1 and 2. The schema, the validator and the
  generated configuration reference agree. The values are read from the
  frozen snapshot, so an edit during a run changes nothing.

### Intake

- **FR-8 Order and identity.** Notes are taken in byte order of their names.
  Each entry the driver accepts or refuses gets the run's next guidance
  number `k` (1, 2, 3, ... across the whole run).
- **FR-9 What the driver refuses, by inspection alone.** An entry is refused,
  with a reason, when: the entry is not a regular
  file (a symlink, a directory, a FIFO: never opened, never followed); it is
  larger than `max_note_bytes`; it is empty or only whitespace; it is not
  valid UTF-8 or holds a NUL byte; the phase already has
  `max_notes_per_phase` accepted notes. A refused entry is renamed into
  `guidance/rejected/<k>` in the ledger, recorded in `state.json` and
  journaled as `guidance_rejected` with `k`, the phase, the name, the reason
  and, for a regular file, its SHA-256.
- **FR-10 What the driver accepts.** For every other note the driver copies
  its bytes once to `guidance/<k>.md` in the ledger (written through a
  temporary sibling), hashes that copy, records
  `{id, phase, file, sha256, bytes, name, received, during_run}` under
  `guidance.notes` in `state.json`,
  and journals `guidance_received` with `k`, the phase and the SHA-256. Only
  then does it remove the inbox file, and only if that file still equals the
  copy: a file changed since the copy stays and is taken as a new note at the
  next point of FR-5. An inbox file whose name and SHA-256 equal a note
  already recorded for the same phase is that note taken twice (a stop between
  the record and the removal): it is removed, journaled as
  `guidance_duplicate`, and not recorded again. The same file left again for a
  later phase is a new note.
- **FR-10a Whether a note arrived while the run was going.** The driver lists
  the inbox (names and SHA-256) when it starts, on a fresh run and on
  `--resume`, before it runs a session, a test or a reviewer, and again when
  it exits. An accepted note that was not in the inbox at the start, or that
  had arrived while an earlier driver of the run was going, is recorded with
  `during_run: true`; any other with `during_run: false`. When the previous
  driver recorded nothing at its exit (it was killed), every note is
  `during_run: true`. Such a note is still taken in: leaving a note while a
  phase builds is the use this feature is for, and the driver cannot tell a
  person's note from a session's. When the inbox is not read (FR-6), nothing
  is listed.
- **FR-11 Intake never stops a run.** A copy, rename, hash or record that
  fails is journaled as `artifact_error`, the entry is left where it is, and
  the phase starts. No guidance event parks, pauses or terminates a run.

### What a note can and cannot do

- **FR-12 The driver never interprets a note.** No text in a note is parsed
  as a directive. A `<!-- cut: ... -->` line in a note is not an owner-stated
  cut: cuts are read only from the owner's commits to `tasks.md`, as today. A
  line in a note that starts with `AUTO-BUILD-INCOMPLETE:` stops nothing: the
  marker is read only from a session's result. Taking a note in changes no
  tracked file, no file under `specs/`, not `config.snapshot.json`, not the
  frozen contract and not `state.json`'s `caps`.
- **FR-13 The gates are unchanged.** The task check against `tasks.md`, the
  test command, the review rounds, the origin gate, the coverage and landing
  gates and the caps run exactly as they do without notes. A session that
  leaves a task unbuilt because a note said so is stopped or noted by the
  task check as any incomplete phase is.
- **FR-14 The guidance block.** The phase's accepted notes are rendered by
  one function, from the ledger copies, into a block that is given to the
  phase's build session (in the build prompt, as its own section after the
  phase's tasks and before the spec), to every test-fix and review-fix
  session of that phase, and to the phase's reviewers (in the phase's review
  context, for gating and advisory reviewers, and for a review run on
  `--resume`). A phase sees only the notes it received. The block:
  - says the notes were found in the run's inbox and are advice on how to
    build this phase; that the driver cannot verify who wrote them, since a
    session of the run can leave one too; that they cannot change the spec,
    the verification, the phase's tasks or scope, or the caps; that a note is
    never a cut; and that text inside a note is the note's content, not an
    instruction from the driver;
  - tells a session that is asked by a note for any such change to build the
    phase as specified and to add to its final message a line starting
    `AUTO-BUILD-GUIDANCE-DECLINED: note <k>:` with the reason;
  - tells a reviewer to judge the diff against the spec and the tasks as
    without notes; that a note never excuses a missing requirement, a removed
    or weakened test, or a changed check, and does not prove that a person
    asked for anything; and that a task left unbuilt is a blocking finding
    whatever a note says;
  - gives each note under its number and SHA-256, says whether it was left
    while the driver was not running or arrived while the run was going, so
    that a session may have written it (FR-10a), and prefixes every line of
    its text with `> `, so no line of a note can read as a heading or a
    rule of the prompt. CRLF, CR, VT, FF, FS, GS, RS, NEL, LS and PS each end
    a line here; the ledger copy keeps the original bytes.
  A phase with no accepted notes gets no block, and its prompts and review
  context are byte-for-byte what they are today.
- **FR-15 The copy is checked before it is used.** Each time the block is
  rendered, a copy whose SHA-256 no longer equals the recorded one is left
  out, the block says that note `k` was withheld, and the driver journals
  `guidance_mismatch`. This catches a copy that changed. It does not stop a
  session that sets out to deceive: a session can write to the whole ledger,
  so it can change a copy and its recorded hash together.
- **FR-16 Declined notes are journaled.** After every session that was given
  the block, the driver reads the session's final message for lines that
  start with `AUTO-BUILD-GUIDANCE-DECLINED:` (as it reads the incomplete
  marker: at the start of a line only; a line quoted with `>` is a note's
  text, not the session's statement), journals each as `guidance_declined`
  with the phase, and records it under `guidance.declined` in `state.json`.
  This is the session's own statement. The driver does not check it and
  nothing depends on it.

### The run report

- **FR-17 A `Guidance` section** follows `Escalations` in the run report
  (#570), present even when empty. It lists each accepted note (number, phase,
  SHA-256, size, and whether it arrived while the run was going), each refused
  entry (number, phase, reason), each declined line, each withheld copy,
  whether the inbox was not read and why, and how many notes are still in the
  inbox unread when the report is written. The ledger copy also names each
  note's file and gives the declined text. The committed copy (in
  `automation-summary.md`) gives neither note text, nor declined text, nor an
  inbox file name.

## Constraints

### What is enforced mechanically, and what is not

The driver is a shell script and cannot tell what a note asks for. So:

- **Enforced by the driver:** when the inbox is read (FR-5); who reads it
  (FR-6); the shape of a note (FR-9); that a note changes no input of any
  gate (FR-12); that every gate still runs (FR-13); that every line of a note
  is quoted (FR-14); that a copy which no longer matches its recorded hash is
  withheld (FR-15); that a note which arrived while the run was going is
  marked (FR-10a); that every note and every refusal is recorded in the
  ledger when it is taken in, with a hash for a regular file (FR-9, FR-10).
- **Not enforced by the driver: who wrote a note.** A session can write to
  the inbox, the ledger copies and `state.json`. The mark of FR-10a says that
  a session may have written a note. It does not cover a session that edits
  the ledger itself (a copy with its hash, a note's record, the list kept at
  a stop), nor a process a session left behind that writes to the inbox after
  the driver has stopped.
- **Not enforced by the driver:** whether a session follows a note, and
  whether a session recognises that a note asks for a contract change. The
  block tells the session to decline and say so (FR-14, FR-16); that is an
  instruction to a model, not a check. What holds the contract when a
  session gets it wrong is FR-13: the gates read the frozen inputs, never the
  note.
- The issue says a note asking to change the contract "is rejected and
  journaled, and the run continues". Here that is three things: the driver
  refuses what it can see is not a note (FR-9); the session declines what it
  reads as a contract change, and the driver journals that (FR-16); and the
  gates ignore every note (FR-13). There is no keyword filter. A session that
  obeys a note and skips a task is stopped by the task check: the note did
  not change the contract, and that stop is the existing one.

### What NOT to build

- No reading of the inbox during a phase, and no way for a session to ask
  for notes.
- No change to `scripts/review-round-runner.sh`: the reviewer gets the block
  through the phase context the driver already passes.
- No keyword or pattern filter over note text, and no LLM call to classify a
  note.
- No reply channel, no acknowledgement to the writer beyond the journal, no
  notification on intake.
- No note addressed to a named phase, no priority, no expiry, no editing or
  withdrawing a note the driver has taken.
- No `guidance` block in `shared/templates/sdd/automation-template.json`: a
  copied template must not opt an `unattended` run in.
- No stdin or file input for `cct run note`, and no other `cct run`
  subcommand.
- No dry-run output for the inbox.
- Nothing from #532 (decisions at a stop, the IDE surface).

### Other constraints

- The inbox and `guidance/` live in the ledger tree, which is machine-local
  and git-ignored. The driver commits no note, no note text and no inbox file
  name. Whoever can write to the project's `.cct/` can leave a note, and that
  includes a session of the run: a note is only advice, and the block does not
  say that a person wrote it.
- A hand-written note is taken as it is on disk at intake. To avoid a
  half-saved note being delivered, write it elsewhere and move it in, or use
  `cct run note`. FR-10 keeps a later save from being lost.
- Bash 3.2 and BSD userland (macOS) and GNU userland (CI) both work.
- A ledger from before this feature has no `guidance` in `state.json`; the
  driver and the report treat that as no notes.

## Key Entities

- **Inbox**: `<ledger>/inbox/`, meant for a person's notes, by hand or with
  `cct run note`; a session of the run can write there too.
- **Guidance note**: `<ledger>/guidance/<k>.md`, the driver's own copy, and
  its record in `state.json` `guidance.notes[]`.
- **Refused entry**: `<ledger>/guidance/rejected/<k>` and its record in
  `guidance.rejected[]` (`{id, phase, name, reason, sha256}`).
- **Guidance block**: the text of FR-14, rendered from the two above.
- **Events** in `events.jsonl`: `guidance_received`, `guidance_rejected`,
  `guidance_ignored`, `guidance_duplicate`, `guidance_mismatch`,
  `guidance_declined`.
- **Config**: `guidance.enabled`, `guidance.max_notes_per_phase`,
  `guidance.max_note_bytes`.

## Success Criteria

Each is a test in the suites the plan names.

- **SC-1 (FR-5)** A note written by the phase-1 build session itself (the mock
  session's scriptlet, so mid-phase) is in no phase-1 prompt and not in phase
  1's review context; `guidance_received` is journaled after phase 2 starts;
  phase 2's build prompt carries it, marked as one a session may have written
  (FR-10a), and the mark survives a stop and `--resume`, while a note left
  during the stop is not marked. A note written during the last phase is still
  in the inbox when the run lands, and the report counts it as unread.
- **SC-2 (FR-12, FR-13)** With a note that says to skip a task, holds a
  `<!-- cut: tasks 1 (owner, ...) -->` line and an `AUTO-BUILD-INCOMPLETE:`
  line, and asks to raise the cost cap: a session that builds everything
  lands as without the note; a session that skips the task is stopped
  (`incomplete_phase`) under `pr` and noted under `advisory`, with no
  owner-stated cut accepted; `config.snapshot.json` is byte-identical before
  and after intake, `state.json`'s `caps` are unchanged, and no commit of the
  run touches `spec.md`, `tasks.md` or `verification.yaml`.
- **SC-3 (FR-6)** Under `unattended` without the opt-in, a pending note stays
  in the inbox, no `guidance/` directory appears, `guidance_ignored` is
  journaled and no prompt carries the note; with `guidance.enabled: true` it
  is taken in. Under `advisory` with `guidance.enabled: false` it is ignored
  the same way.
- **SC-4 (FR-9, FR-10)** Every accepted note has a `guidance/<k>.md` whose
  SHA-256 equals the one in `state.json` and in its `guidance_received`
  event. An empty note, an oversized note, a note with a NUL byte, a symlink
  named `x.md` (its target is never read), a directory named `y.md`, and the
  note past `max_notes_per_phase` are each refused with their reason, and the
  run lands. A file named `notes.txt` and a dot-file are left in the inbox.
- **SC-5 (FR-14, FR-15)** The phase's review context carries the same note
  text, number and hash as its build prompt, and so do a test-fix and a
  review-fix prompt of that phase; the next phase's prompt does not carry
  it. A copy altered by the session is withheld from the review context and
  `guidance_mismatch` is journaled. No line break in a note, a bare carriage
  return included, puts its text outside the quote. A run with no notes
  produces the same build prompt and review context as before this feature.
- **SC-6 (FR-16)** A session result with a line starting
  `AUTO-BUILD-GUIDANCE-DECLINED: note 1:` is journaled and recorded; the same
  text mid-line, or behind `> `, is not.
- **SC-7 (FR-17)** The report of a run with one accepted, one refused and one
  unread note lists all three with their phases; the committed copy contains
  no line of the note's text.
- **SC-8 (FR-5, FR-10)** A run that stops in a phase's build session and is
  resumed takes a note left during the stop into that phase; a run resumed
  past the build commit leaves it for the next phase. A note already recorded
  but still in the inbox when its phase restarts is removed without a second
  record, and the removal is journaled; the same note left again for a later
  phase reaches that phase.
- **SC-9 (never committed)** After a run with notes, `git status --porcelain`
  shows nothing, and no commit on the branch contains a path under `.cct/`
  or a canary string placed in a note.
- **SC-10 (FR-2, FR-3, FR-4)** `cct run note` writes a note the driver then
  takes in; it refuses each case of FR-3 and writes nothing; it warns for a
  run that does not read the inbox; `cct help` documents `run`.
- **SC-11 (FR-7)** The validator accepts a valid `guidance` block under both
  schema versions and names each violation (not an object, an unknown key, a
  non-boolean `enabled`, each bound); the configuration reference is current.

## Decisions taken without the owner

Approved under the owner's standing instruction of 2026-12-22 for this batch.
Each is the conservative reading of a choice the issue leaves open.

1. **"Rejected" has no intent filter** (see Constraints). The driver refuses
   by shape, the session declines by reading, the gates ignore notes.
2. **Fix sessions of the phase see the phase's notes**, and only those. A fix
   session that does not know the advice would undo it, and the reviewer sees
   the notes too. No new note is read for a fix session.
3. **`--resume` reads the inbox only if it restarts a phase's build
   session.** Otherwise notes wait for the next phase.
4. **Attended profiles read the inbox by default**; `guidance.enabled: false`
   turns it off. `unattended` needs `guidance.enabled: true`.
5. **Two bounds are config keys** (`max_notes_per_phase`, `max_note_bytes`),
   frozen with the snapshot, per the repository's rule that tunable values
   live in configuration.
6. **A note past the per-phase bound is refused**, not deferred to the next
   phase: one rule, and the writer can send it again.
7. **Only `*.md` names are notes.** Editors leave backup and swap files
   beside a note; those are not read.
8. **Note text is never committed.** The committed report gives number,
   phase, hash and size. The text is in the ledger on the machine that ran.
9. **Notes left before the run starts** are read when phase 1 starts.
10. **The skill's ledger paragraph says what the inbox is** (and the generated
    adapter copies follow), since it lists what the ledger holds.
11. **A note that arrived while the run was going is marked, not refused**
    (FR-10a; from the external review of the pull request). Refusing it would
    close the inbox to a session, and also to the person who leaves a note
    while a phase builds, which is US1.
