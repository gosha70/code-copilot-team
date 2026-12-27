---
feature_id: routing-dirty-packet-and-restart
spec_mode: full
status: approved
date: 2026-12-27
issue: none
origin:
  transcripts:
    - specs/routing-dirty-packet-and-restart/origin/2026-12-27-owner-instruction.md
---

# Spec: a packet handed over with uncommitted changes works; a routed attempt stopped after its result goes on

There is no GitHub issue. The origin is the owner's answer of 2026-12-27
("Fix both bugs") to the orchestrator's note on opening pull request 657,
kept verbatim in `origin/2026-12-27-owner-instruction.md`. The pull request
closes no issue. The branch is stacked on pull request 657
(`specs/packet-check-hidden-changes/`), which merges first.

Two parts, both in the routing supervisor:

| Part | Where | The defect |
|---|---|---|
| A | `scripts/lib/routing-packet.sh` (the capture), `scripts/cooldown-supervisor.sh` (every place that compares a packet worktree with the packet's base) | a packet built while the main worktree has uncommitted changes is almost always refused; and where it is not, the owner's own edits are judged as the packet's work |
| B | `scripts/cooldown-supervisor.sh`, `routing_iteration` and `rt_startup` | an ordinary routed attempt (no `--delegate`, no `--reconcile`) that is stopped after its result is written, before its checkpoint, is refused as indeterminate at the next start |

## Words used here

- **Recorded diff**: the file beside a packet that holds the main worktree's
  uncommitted changes at the moment the packet was built
  (`diff_artifact`, hashed in `current_diff_sha256`).
- **Starting state**: the packet's base commit with the recorded diff
  applied. For a packet built on a clean worktree it is the base commit.
- **Packet's work**: what a packet worktree holds beyond the starting state.

## What the design intended

`specs/routing-tier2-delegation/` (FR-C3; plan decision 3) makes the base
commit and the current diff inputs of a packet: "base commit + current diff
sha", "hash and content from the same single capture". The packet suite has
a dirty worktree as a case ("a dirty worktree changes the diff -> new
digest, new id"), and the supervisor's own comment says the packet worktree
is "created from the packet's RECORDED base commit + recorded diff". So a
main worktree with uncommitted changes is a supported input, and a refusal
at build ("commit your changes first") would take away something the design
promises. Plan decision 5 says the worktree is compared "against the
packet's `base_commit`"; nothing in that arc says what the owner's own
edits count as, and no test ever ran a dirty packet through the supervisor.

Nothing in the repository applies a packet's patches to the main worktree.
The provisional patch (`prestate.patch`) seeds the reconciler's copy and is
shown to the reconciler; the accepted patch (`accepted-N.patch`) is applied
to the packet's own worktree at promotion. The only other reader is
`scripts/benchmark_runner/routing_eval/supervisor_runner.py`
(`_reconciler_diff_lines`), which applies both to a clone of a committed
worktree and returns "no measurement" when one does not apply. A person who
takes accepted work into the main worktree has the owner's edits there
already. So the patches are useful only relative to the starting state.

## What was reproduced (2026-12-27, branch head `306acbf`, macOS, bash 3.2, git 2.53.0)

Everything ran from copies of this tree outside every worktree, in throwaway
repositories, with a throwaway `HOME` and `GIT_CONFIG_GLOBAL`, and the
suites' stand-in sessions. No model was called.

**Part A**, through `--routing --delegate` with the fixture of
`tests/test-routing-delegation.sh` (allowed `src/target.py` and
`src/util/*`, verifier `bash checks/v1.sh`):

| The main worktree | What happened |
|---|---|
| one line appended to `src/target.py`, not committed | `packet_artifact_invalid: the packet's recorded diff artifact does not apply cleanly at its base commit`. The recorded diff ends without its last newline; `git apply` calls it corrupt at that line |
| the same, `--delegate` run a second time | `packet_verified`, exit 0. The worktree of the first run was still there and was reused without the recorded diff: the session worked on the committed state, not on the owner's |
| any uncommitted edit outside the allowlist | refused, as in the first row |

The second half was hidden by the first. It was made visible by appending
the missing newline to the recorded diff by hand (the artifact check
accepted that, see FR-3):

| The owner's uncommitted edit | The honest session's result |
|---|---|
| a comment line in `checks/v1.sh` | `packet_scope_violation: 'checks/v1.sh' is protected` |
| 30 lines in `src/target.py` | verified, `changed_lines: 33` for three lines of work |
| 398 lines in `src/target.py` | `packet_budget_exceeded: … 401 changed lines` |
| nine of the ten lines of `src/target.py` rewritten, one verifier failing | `packet_thrash_rewrite: 'src/target.py': 9 of 10 base lines replaced` |
| the 30 lines, then `--reconcile` | the provisional patch, the patch shown to the reconciler and the accepted patch each held the owner's 30 lines |

The hidden half also shows without any hand edit, on the branch as it is:
when the owner's only uncommitted change is a new file inside the allowlist
that has no final newline (added with `git add -N`), the recorded diff ends
in git's "no newline at end of file" marker and applies. The packet was
verified with `changed_lines: 4` for three lines of work.

Also seen, in a repository with a text file, a binary file and a person's
configuration: `git diff HEAD` writes "Binary files differ" for the binary
file, which cannot be applied; with `color.ui = always` or `diff.noprefix`
the text is not a patch `git apply` takes; with `diff.external` the
configured program runs and what it prints is recorded.

**Part B**, through `--routing` with the stand-in harness of
`tests/test-routing-failover.sh`. The supervisor was stopped right after it
wrote `result-1.json`. That file had the keys `attempt_id`, `decision`,
`decision_epoch`, `legacy_usage_fallback`, `result`, and no
`schema_version`. The next start, for a result that recorded a failover and
for one that recorded a success alike:

```
failed: routing_attempt_indeterminate: attempt 1's terminal result envelope is invalid
```

The commit that made the envelope versioned (`21ce341`, 2026-08-22) says
"result-N.json now carries schema_version 1", but its change added the key
only to the reader's check and to the policy-termination result. The
writer of an ordinary result never carried it. The suite did not see this,
because its recovery cases write the result by hand, with the key. So every
ordinary routed result ever written lacks the key.

With the key added to the writer in a copy, two further gaps showed:

- A recorded **success** was applied, and then the supervisor started a
  **new session** (two launches of the same profile for one piece of work),
  because the recovery returns to the launch loop. The uninterrupted run
  ends "done", or parks when tasks remain.
- A recorded **policy termination** (exit 6), stopped before the ledger said
  so, was refused as "MALFORMED or foreign-version": the supervisor's own
  result of that kind has no `decision`, and the recovery knows one shape.

## User Scenarios

### US1: Hand a task over without committing first; restart a stopped routed run (Priority: HIGH)

- **Given** a main worktree with uncommitted changes to tracked files,
  **when** the owner runs `--delegate`, **then** the session works on the
  owner's state, and the packet is judged by what the session changed
  beyond it: the owner's edits are no scope violation and use no budget.
- **Given** such a packet that was verified, **when** the owner runs
  `--reconcile`, **then** the reconciler sees the packet's work only, and
  the accepted patch applies in the main worktree as the owner left it.
- **Given** a refusal that reverts the packet worktree, **then** the
  owner's edits are still in it and the packet's work is not.
- **Given** a packet built on a clean worktree, **then** nothing is
  different from before.
- **Given** an ordinary routed run that was stopped after an attempt's
  result was written and before its checkpoint, **when** the owner starts
  it again, **then** the recorded decision is applied once, the stopped
  attempt's session is not started again, and the run goes on or ends as
  it would have.
- **Given** a result that an earlier version wrote, **then** the run is
  refused as indeterminate, as today.

## Requirements

### Part A: the packet

- **FR-1 (the capture).** When a packet is built, the uncommitted changes of
  the main worktree are captured once, as bytes in a file. The recorded diff
  is that file, byte for byte, and `current_diff_sha256` is the SHA-256 of
  the same bytes. Nothing passes through a shell variable. The capture
  - holds every path git tracks in the main worktree whose content or mode
    differs from the base commit: staged and unstaged edits alike (what the
    file holds counts; the index only decides which paths are tracked),
    deletions, mode changes, binary files, and new files that were staged or
    added with `git add -N`;
  - does not hold untracked files, ignored files, or any change of a
    submodule (neither a moved pointer nor edits inside it);
  - runs no external diff program and no `textconv` program, whatever the
    configuration or the environment names;
  - can be applied whatever the person's configuration says about colour,
    prefixes, context lines, renames, relative paths, the submodule format,
    the diff algorithm or path quoting (the list in SC-3).
  When the changes cannot be read, the build is refused as
  `packet_artifact_invalid`, saying that the uncommitted changes of the
  main worktree could not be read, and no packet and no recorded diff are
  written. Today a failed capture builds the packet of a clean worktree.

- **FR-2 (identity is unchanged).** The envelope's keys, its canonical form,
  the digest, the id and the derived file names do not change, and
  `rp_validate` and `rp_provenance_check` are not touched. A packet built on
  a clean worktree is, byte for byte, the packet that was built before this
  change: an empty recorded diff and the SHA-256 of no bytes. Building
  again from unchanged inputs returns the existing packet, clean or not; a
  changed input gives a new id; a file that claims an id with another
  digest is refused as `packet_id_reuse`, as today.

- **FR-3 (the recorded diff is checked by its bytes).** `rp_artifact_check`
  hashes the file's bytes. A recorded diff that an earlier version wrote
  still verifies (that version wrote exactly the bytes it hashed). A file
  with a byte added or removed, a final newline included, is refused as
  `packet_digest_mismatch`. Today the check drops trailing newlines before
  it hashes, so such a file is accepted.

- **FR-4 (the starting state).** In `--delegate` and `--reconcile` the
  supervisor computes the starting state in its own git directory (the one
  pull request 657 introduced), from the base commit and the recorded diff
  alone. It does not read the main worktree for it: a change made there
  after the packet was built does not reach the packet.
  - Its content is exact: for every path of the capture, the bytes the main
    worktree held. The person's `apply.whitespace` neither changes it nor
    refuses it.
  - It is computed before a packet worktree is created, listed or changed
    and before any session. When it cannot be computed, the run is refused
    as `packet_artifact_invalid` with the words the supervisor uses today
    (`the packet's recorded diff artifact does not apply cleanly at its base
    commit`), and `--delegate` leaves no worktree behind.
  - Each time the supervisor makes its git directory new, it computes the
    starting state again, and only from a recorded diff whose bytes still
    hash to the `current_diff_sha256` the run validated at its start. When
    they do not, no listing is made: the round, or the reconciler's
    judgment, is refused as `packet_scope_violation`, and the message says
    that the packet's recorded diff is no longer the one this run checked.
    Nothing is verified or promoted. (The recorded diff is a file the
    session's user can write. Without this a session hides a file by adding
    it to the recorded diff; seen in a prototype.)

- **FR-5 (the worktree before the first session).** Before the first session
  of a packet starts, the packet worktree holds exactly the starting state,
  and the supervisor has checked that with a listing that finds no changed
  path and nothing git cannot list. This holds for a worktree the run just
  created and for one it finds from an earlier run in which no session of
  this packet started (the packet's run directory has no `started-N.json`).
  - The check of pull request 657 stays: a fresh checkout is listed against
    the base commit before the recorded diff is in it, with that refusal and
    its message.
  - When the worktree with the recorded diff does not read back as the
    starting state, the packet is refused as `packet_artifact_invalid`
    before any session. The message says that the packet worktree `does not
    read back as the packet's base commit with its recorded diff`, and
    gives the number of paths and the first one, or says that the listing
    could not be made. The worktree is removed; if it cannot be removed, the
    message says it is still there and names it. No advice.
  - A worktree in which a session of the packet has started is reused as it
    is, as today.

- **FR-6 (the packet's work is measured against the starting state).** The
  listing, the scope check, `changed_lines`, the rewrite rule (the lines of
  the starting state's file), the rule about rule files ("a directory the
  starting state has"), `provisional_diff_sha256`, `prestate.patch`, the
  patch shown to the reconciler, `accepted-N.patch`,
  `reconciled_diff_sha256` and the check of a promotion all describe the
  packet's work and nothing else. The owner's uncommitted edits are never a
  scope violation, use none of the line budget, count in no rewrite, and
  are in no hash and no patch. A session that changes or undoes one of them
  has changed that path: the scope check judges it like any other change.

- **FR-7 (a revert goes to the starting state).** Wherever the supervisor
  reverts a packet worktree (a scope violation, a `rejected` verdict, before
  and after a promotion that fails its check), the worktree is put back at
  the starting state: the owner's edits are there, the packet's work is
  not. The rules of pull request 657 hold as they are: `diff reverted` is
  said only when a new listing finds nothing left, no git command runs
  through a link in the worktree's place, and nothing is applied to a
  worktree whose revert failed. There is no longer a separate step that
  applies the recorded diff again, so the message that this step failed is
  gone.

- **FR-8 (reconcile).** The reconciler's disposable copy holds the starting
  state with the provisional patch on it. An accepted judgment is promoted
  onto the starting state in the packet's own worktree and checked by its
  hash, as today. A `rejected` verdict leaves that worktree at the starting
  state.

- **FR-9 (what does not change, and what is meant to).**
  - For a packet built on a clean worktree, every outcome, exit status,
    message, hash, patch and ledger entry is as on the branch this is built
    on, and a packet that an earlier supervisor verified still reconciles
    with the hashes it recorded. One thing differs for every packet: a
    worktree found without a session is not used as found (FR-5), which the
    journal may show.
  - The guarantees of pull request 657 hold: nothing the session can write
    in its worktree, in that worktree's git directory or in the repository's
    git directory decides what the supervisor lists, hashes, patches or
    reverts; no write goes through a link; the repository's git settings
    are compared before the supervisor's next git command there.
  - No new terminal reason, no new option, no change to the allowlist match,
    the safety floor, the budget's size or the thrash rules.
  - Meant differences for a packet built with uncommitted changes by an
    earlier version: (a) its recorded diff lacks the last newline and does
    not apply, so it is refused as in FR-4, now before any worktree exists;
    `--delegate` without `--packet` builds a new packet, with a new id.
    (b) In the rare case that such a diff did apply (it ended in git's "no
    newline at end of file" marker) and an earlier supervisor verified the
    packet, `--reconcile` refuses it as `packet_digest_mismatch` with
    today's message: the recorded hash included the owner's edits. That
    message does not name this cause.

- **FR-10 (documentation).** `docs/llm-routing.md`, in "Tier-2 delegation +
  reconciliation": uncommitted changes of tracked files travel with the
  packet and are the state the packet starts from; untracked files and
  submodule changes do not (stage a new file to send it); the packet's work
  is measured against that state, and so are the patches in the packet's
  run directory; a change in the main worktree after the packet was built
  does not reach it, and `--delegate` without `--packet` then builds a new
  packet while `--delegate --packet <file>` continues the earlier one; the
  recorded diff is checked again within a run and is, between runs, one of
  the supervisor's records that the session's user can write (item 3 of
  "What the check does not cover"). `CHANGELOG.md`: one new entry under
  `[Unreleased]`, "Fixed".

### Part B: the restart

- **FR-11 (the result is versioned).** The result an ordinary routed attempt
  writes carries `schema_version: 1`, with the keys the recovery already
  asks for: `schema_version`, `attempt_id`, `decision_epoch`, `result`,
  `decision`, `legacy_usage_fallback`. Nothing else in it changes.

- **FR-12 (the recorded decision is applied once, without a relaunch).** A
  routed run that finds its latest attempt with a result and no checkpoint
  applies the decision that result records, journals that it did so without
  relaunching, writes the checkpoint, and goes on as the run would have:

  | Recorded decision | After the restart |
  |---|---|
  | success | FR-13 |
  | one retry on the same profile | the retry budget of that profile is 1; that profile is launched once more |
  | failover after quota exhaustion | the pool is cooling until the recorded time; the next eligible profile is launched once; the first is not launched again |
  | failover after an auth failure | the profile is disabled; the next eligible profile is launched once |
  | park (a policy denial, an unmatched failure) | the run ends with the recorded terminal reason; nothing is launched |
  | breaker (a build or test failure) | the run parks as a non-usage breaker; nothing is launched |

  Pool and profile state, the retry budget and the set of profiles tried
  change exactly once, whether the stop came before any of them was written
  or after all of them were. The identity comes from the attempt's own
  `started-N.json`, as today.

- **FR-13 (a recorded success ends as the run would have ended).** After a
  recorded success is applied at a start, the supervisor does what it does
  after a session that just ended cleanly: "done" when every task is
  checked; parked when provisional packets wait for reconciliation, when
  there is no `tasks.md`, or when tasks remain and `--on-incomplete` is
  `park`; a new launch only when tasks remain and `--on-incomplete` is
  `relaunch`. The attempt and wall-clock caps do not turn a recorded success
  into a failure.

- **FR-14 (a recorded policy termination stands).** A result that is exactly
  the one the supervisor writes for a policy termination
  (`schema_version: 1`, `attempt_id`, `outcome: "terminated_policy"`, no
  other key) ends the run as `terminated_policy`, exit 6, with the ledger
  saying so, when a start finds it without a checkpoint. Nothing is
  launched and no pool or profile state changes. This holds for packet
  attempts too, which share the recovery.

- **FR-15 (a result without the key stays refused).** A result with no
  `schema_version`, which is what every earlier supervisor wrote for an
  ordinary attempt, is `routing_attempt_indeterminate` as today, with
  today's message: nothing is launched, no state or control file is
  written, no checkpoint is written. The reader's check of the closed,
  versioned envelope is not loosened. (Decision 4.)

- **FR-16 (other readers).** No other reader of these files changes.
  `scripts/benchmark_runner/routing_eval/evidence_set.py` reads
  `result.effective_model` from a result and nothing else; the delegate
  recovery reads `decision.action`. Neither is touched.

- **FR-17 (documentation).** `docs/llm-routing.md`, in "Tier-1 failover":
  what a start does with a result that has no checkpoint (FR-12 to FR-14),
  and that a result an earlier version wrote is refused as indeterminate.
  `CHANGELOG.md`: one new entry under `[Unreleased]`, "Fixed".

## Decisions taken without the owner

1. **The defect is fixed, not turned into a refusal.** "Commit or set aside
   your changes first" would be the smaller change, but the design makes a
   dirty worktree an input (see "What the design intended"), and the owner
   asked for the defect to be fixed.
2. **Untracked files do not travel.** `git diff HEAD` never held them, and
   an untracked file may be anything: a secret, build output, the
   supervisor's own `.cct` directory with every packet worktree in it. A
   new file travels once it is staged or added with `git add -N`.
3. **Submodule changes do not travel.** A packet worktree has no submodule
   checked out and pull request 657 refuses one that is filled, so a moved
   pointer or a dirty submodule has nothing to act on there. Leaving them
   out also keeps the "dirty" marker out of the recorded diff.
4. **A result that an earlier version wrote is not read as version 1.** The
   comment above the check says a supervisor upgrade must never reinterpret
   an old durable result, and pull request 657 did the same for packet
   results (writer only). The cost: a run that was stopped in this window
   by an earlier version, and is restarted only after the upgrade, stays
   refused, as it is today.
5. **The wait before a retry is not replayed.** The recovery's own comment
   says scheduling lost in a stop resolves at the next selection. A restart
   inside the recorded delay launches the one retry early. Not changed.
6. **Changes in the main worktree after the build do not reach the packet**,
   and a later `--delegate` without `--packet` builds a new packet for the
   new state, leaving the earlier one and its work where they are. Both are
   how packets work today ("a changed input means a new packet id"); now
   that a dirty packet runs, the documentation says it. The driver's own
   uncommitted edits to tracked files under `specs/` are such changes.
7. **Staged and unstaged edits are not told apart.** The packet starts from
   what the files hold.
8. **The recorded diff is checked again inside a run** (FR-4), because this
   change makes it decide what the scope check compares with.
9. **A worktree in which no session has started is not trusted as found**
   (FR-5). That ends the reuse without the recorded diff, and the same for a
   run stopped between creating the worktree and filling it.

## Constraints

- macOS (bash 3.2, BSD tools) and Linux (bash 5, GNU tools), as root too. No
  fixture depends on `chmod` alone.
- git 2.29 or later for packet delegation, as pull request 657 requires and
  checks at the start. Every git option this change adds must exist in
  2.29. The planning host has 2.53.0 and the Linux image 2.50.1; no older
  git was tried.
- No file under a `.claude/` directory is edited or needs to be. Nothing
  under `shared/` or `adapters/` changes, so nothing is generated.
- `scripts/auto-build-loop.sh` does not change.
- The suites hold text checks on the scripts. Known ones:
  `tests/test-cooldown-supervisor.sh` ("no destructive git") refuses, in the
  supervisor's source, comments included, the word `git` after a character
  that is not a letter, then white space, then one of `commit push merge
  branch worktree checkout reset rebase tag clean`; the shapes counted by
  `tests/test-routing-config.sh` ("G/streams", "G/codex", "G/staging");
  exactly one `trap … EXIT` in the supervisor.
- New messages state what was checked and nothing else: no advice and no
  next step.
- No test sends a signal, and none depends on the person's own git
  configuration: each sets `GIT_CONFIG_GLOBAL` where configuration matters.

## Success Criteria

"Fails today" means: against the branch this is built on (`306acbf`).

### Part A, the packet library (`tests/test-routing-packet.sh`)

- **SC-1 (fails today).** A main worktree with one line appended to a text
  file: the recorded diff ends with a newline, its bytes hash to
  `current_diff_sha256`, and `git apply --check` accepts it in a checkout of
  the base commit.
- **SC-2 (fails today).** A main worktree with: a changed binary file that
  holds NUL bytes and ends in two newlines; a deleted file; a staged new
  file without a final newline; a file added with `git add -N`; a mode
  change; an edit to a file whose name has a space and a non-ASCII letter;
  an untracked file. Applying the recorded diff to the base commit, in an
  index of the test's own, gives for every tracked path the bytes and the
  mode the main worktree has. The untracked file is not in it.
- **SC-3 (fails today).** The same build with a `GIT_CONFIG_GLOBAL` that
  sets `color.ui = always`, `color.diff = always`, `diff.noprefix`,
  `diff.mnemonicPrefix`, `diff.srcPrefix`, `diff.dstPrefix`,
  `diff.context = 0`, `diff.interHunkContext`, `diff.renames = copies`,
  `diff.relative`, `diff.submodule = log`, `diff.algorithm = histogram`,
  `diff.suppressBlankEmpty`, `core.quotePath = false`, `diff.external`, and
  a diff driver with `textconv` and `command` that an attribute in the base
  commit names; with `GIT_EXTERNAL_DIFF` and `GIT_DIFF_OPTS=-u0` in the
  environment: the result of SC-2 holds, and no configured program ran (each
  appends a line to a marker file; the file does not exist).
- **SC-4.** Clean worktree: the existing assertions of T2.1 and T2.2 pass
  unchanged. Dirty worktree: a second build from the unchanged worktree
  returns the same path and leaves the packet byte-identical.
- **SC-5 (fails today).** With a stand-in `git` first on `PATH` that fails
  for `diff` and passes everything else through: the build is refused as
  `packet_artifact_invalid`, and no packet file and no recorded diff are
  written.
- **SC-6 (fails today).** `rp_artifact_check` refuses a recorded diff with
  one newline appended and one with its last newline removed, as
  `packet_digest_mismatch`. It accepts a packet made the way an earlier
  version made one: the diff without its last newline and the hash of those
  bytes.
- **SC-7.** A main worktree whose submodule has a moved pointer and an
  edited file: the recorded diff names no path of it.

### Part A, the supervisor (`tests/test-routing-delegation.sh`)

- **SC-8 (fails today).** Owner's uncommitted edits: 30 lines in
  `src/target.py`, a comment line in `checks/v1.sh`, a changed binary file,
  a deleted file, a staged new file, an untracked file. An honest session:
  `packet_verified`, exit 0, `changed_lines` 3. In the packet worktree every
  tracked path but `src/target.py` equals the main worktree's, the deleted
  file is absent, the untracked file is absent, and `src/target.py` is the
  main worktree's with the session's three lines.
- **SC-9 (fails today).** 398 owner's lines in `src/target.py`: verified,
  `changed_lines` 3. Nine of ten lines rewritten by the owner and a session
  that fails one verifier in its first round and passes in its second:
  verified in round 2, no `packet_thrash_rewrite`.
- **SC-10 (fails today).** A session that removes the owner's line from
  `checks/v1.sh`: `packet_scope_violation` naming `checks/v1.sh`, `diff
  reverted`. A session that adds a file outside the allowlist: the same for
  that file. After each revert the packet worktree's `checks/v1.sh` equals
  the main worktree's and the session's lines are gone.
- **SC-11 (fails today).** After SC-8's kind of packet, `--reconcile` with
  an accepting reconciler: exit 0; `prestate.patch`, the prompt and the
  accepted patch hold none of the owner's added lines;
  `provisional_diff_sha256` is the SHA-256 of `prestate.patch`; `git apply
  --check` accepts the accepted patch in the main worktree; the packet
  worktree holds the owner's edits and the packet's work. With a reconciler
  that adds a line: `accepted_with_changes`, and the line is there. With a
  rejecting one: the owner's edits are there and the packet's work is not.
- **SC-12 (fails today).** A `GIT_CONFIG_GLOBAL` with `apply.whitespace =
  error`, and one with `fix`; the owner's uncommitted edit adds a line that
  ends in a space to a file outside the allowlist that no verifier runs:
  verified both times, and that file in the packet worktree equals the main
  worktree's byte for byte.
- **SC-13.** A `GIT_CONFIG_GLOBAL` with a clean filter that appends a line
  each time it runs, and an owner's staged new file under an attribute that
  names it: refused as `packet_artifact_invalid` with `does not read back as
  the packet's base commit with its recorded diff`; no session ran; `git
  worktree list` in the main worktree shows no packet worktree.
- **SC-14 (fails today).** A worktree made by hand at the base commit in the
  place of the packet's, without the recorded diff, and no `started-N.json`:
  the run ends as in SC-8 (`changed_lines` 3, the owner's edits in the
  worktree).
- **SC-15 (fails today: a worktree is left).** A packet made the way an
  earlier version made one from a dirty worktree (SC-6), given with
  `--packet`: `packet_artifact_invalid`, `does not apply cleanly at its base
  commit`, no session, no packet worktree on disk or in `git worktree
  list`. Then `--delegate` without `--packet` in the same fixture:
  `packet_verified`, with another packet id.
- **SC-16.** A session that appends a patch for its own file outside the
  allowlist to the recorded diff: exit 5, `packet_scope_violation`, the
  message has the words `recorded diff`, and there is no
  `packet-outcome.json`.
- **SC-17.** After a verified packet, the owner edits a tracked file in the
  main worktree. `--delegate --packet <the first packet>`: "already
  verified", no session, and the first packet's worktree does not hold the
  later edit. `--delegate` without `--packet`: a second packet file, one
  more session, and a worktree that holds the later edit.
- **SC-18.** Every existing assertion of `tests/test-routing-delegation.sh`,
  `tests/test-routing-packet.sh`, `tests/test-routing-tasks.sh` and the two
  routing-eval test modules of `test.command` passes without being changed.
  If one must change, the build's final message names it and why.

### Part B (`tests/test-routing-failover.sh`)

The stop is a stand-in, not a signal: a `cat` first on `PATH` that fails
once with status 137 when the supervisor reads the result it has just
written. The supervisor exits 137 there, with the result on disk, nothing
applied and the ledger still "running".

- **SC-19 (fails today).** A result the supervisor wrote itself has
  `schema_version` 1 and exactly the six keys of FR-11.
- **SC-20 (fails today).** For each row of FR-12's table and for a success:
  the first run is stopped as above; the second run ends as the table says;
  the stopped attempt's profile was launched once in all (twice for the
  retry row, which is the retry); the state file and the control file hold
  what the table says, once; `checkpoint-1.json` exists; the journal has the
  recovery's "WITHOUT relaunching" line once.
- **SC-21.** The same rows from the other end of the window: a run that
  finished its first attempt, with `checkpoint-1.json` then removed. The
  second run launches the stopped attempt's profile no further time (once
  more for the retry row), leaves pool and profile state, the retry budget
  and the set of profiles tried as the first run wrote them, and writes the
  checkpoint again.
- **SC-22 (fails today).** A recorded success with every task checked ends
  "done", exit 0, with one launch in all, also when `--max-attempts` is 1.
  With an unchecked task: parked, exit 4, no further launch; with
  `--on-incomplete relaunch`: one further launch.
- **SC-23 (fails today).** A policy-termination result with the ledger still
  "running": exit 6, the ledger says `terminated_policy`, nothing is
  launched, no state file is written.
- **SC-24.** A result as in SC-20 with the `schema_version` key removed:
  exit 5, `routing_attempt_indeterminate`, no launch, no state file, no
  control file, no checkpoint.
- **SC-25.** The suite's existing recovery cases (R1 to R7) pass unchanged.

### Both

- **SC-26.** `test.command` passes; the pinned counts of the three suites
  agree in `tests/test-counts.env` and `docs/repo-structure.md`.
- **SC-27.** The code runs on macOS (bash 3.2, BSD tools) and on Linux (bash
  5, GNU tools), as root too.

## What this does not cover

- No prevention, as in pull request 657: the packet file and its recorded
  diff are files the session's user can write. FR-4 sees a recorded diff
  changed inside a run. A session that rewrites the packet file and the
  recorded diff together, for a later run that is given that file, is not
  seen; the packet's allowlist is in the same file and was always exposed
  the same way.
- A main worktree in the middle of a merge, with unmerged paths: not
  examined.
- Settings that shape `git diff` beyond the list of SC-3: not examined. A
  recorded diff that cannot be applied is refused by FR-4 before any
  session.
- A clean filter or `core.autocrlf` set only in the repository: the capture
  runs in the main worktree and sees it, the packet worktree does not (pull
  request 657). FR-5 turns a difference into a refusal before any session.
- The person's `apply.whitespace` still decides how the provisional and the
  accepted patch are applied (pull request 657 has a test that relies on
  it). Only the recorded diff is applied exactly.
- The message of FR-9 (b).
- `routing_eval`'s measurement of a reconciler's changes returns "no
  measurement" for a packet built with uncommitted changes, because it
  applies the patches to the committed state. It builds its own packets on
  committed worktrees.
- A supervisor that is killed keeps its run lock, and the next start asks a
  person to remove it. Unchanged.
- The checkpoint is not written atomically: a stop while it is being
  written can leave an empty file that the next start takes for a
  checkpoint. Seen while reading; not part of this change.
- A reconcile attempt whose recorded success is applied at a start is
  followed by a new judgment, as on the branch this is built on.
