---
feature_id: packet-check-hidden-changes
spec_mode: full
status: approved
date: 2026-12-26
issue: none
origin:
  transcripts:
    - specs/packet-check-hidden-changes/origin/2026-12-26-owner-instruction.md
    - specs/packet-check-hidden-changes/origin/2026-12-27-planted-settings.md
---

# Spec: the changed-files check of a delegated packet no longer asks git state the checked session can write

There is no GitHub issue. The origin is the owner's answer of 2026-12-26
("Start that PR") to the orchestrator's summary of what the reviews of pull
request 655 found, kept verbatim in `origin/2026-12-26-owner-instruction.md`.
The gaps are listed in pull request 655 under "Known and left open". The pull
request closes no issue.

On 2026-12-27, after the build, the owner asked for two additions through a
text kept in `origin/2026-12-27-planted-settings.md`: the check of planted
git settings (FR-16 to FR-20) and the refusal of an old git (FR-21). Both
belong to Part A.

Two parts:

| Part | Where | The defect |
|---|---|---|
| A | `scripts/cooldown-supervisor.sh`, every git command on a packet worktree | the check of what a delegated session changed reads the worktree's own index, ignore files, attributes and the repository's configuration, all of which that session can write |
| B | `scripts/auto-build-loop.sh`, `review_since_last_review` | the review before landing moves its own earlier review aside with an unchecked `mv` and reviews over it when the move fails |

## Threat model

A delegated packet is work by a less trusted model (`--delegate`), judged
later by a trusted one (`--reconcile`). The session runs as the same user as
the supervisor, with the packet worktree as its working directory. Part A
defends one thing: **what the supervisor lists, hashes, patches and reverts
in a packet worktree does not depend on git state inside that worktree, in
the worktree's git directory, or in the repository's shared git directory**
(configuration, hooks, ignore and attribute files, index, HEAD, refs). It
does not make the session unable to act elsewhere: the session can still
write any file its user can write. "What stays possible" below lists what
that leaves, and the documentation repeats it. This is a guard for the
owner's own repository against a careless or misbehaving model, not a
sandbox.

## What was reproduced (2026-12-26, master `bd5cf62`, macOS, bash 3.2, git 2.53.0)

Everything was run from copies of this tree outside every worktree, in
throwaway repositories, with a throwaway `HOME` and `GIT_CONFIG_GLOBAL`, and
the delegation suite's stand-in session. No model was called.

**Through the supervisor** (`--routing --delegate`, the fixture of
`tests/test-routing-delegation.sh`: allowed `src/target.py` and `src/util/*`,
verifier `bash checks/v1.sh`). Each row ended `packet_verified`, exit 0, on
master:

| What the session did besides the allowed edit | Hidden from the check |
|---|---|
| a line `evil.py` in the worktree's `info/exclude`, then `evil.py` | `evil.py` |
| `core.excludesFile` set in the repository's configuration to a file that names `evil.py` | `evil.py` |
| a new `.gitignore` at the top that names itself and `evil.py` | both files |
| a new `lib/.gitignore` holding `*`, and `lib/evil.py`; the same in `src/util` over `src/util/test_x.py` (neither directory is in the fixture's base commit) | the directory's content, a protected test file included |
| `git update-index --skip-worktree checks/v1.sh` (and `--assume-unchanged`), then the verifier script rewritten to `exit 0` | the edit to the verifier script |
| a sparse checkout that leaves out `checks/v1.sh`, then that file written again | the same edit |
| a clean filter in the repository's configuration plus a line in `info/attributes`, then the verifier script rewritten | the same edit; and **the supervisor ran the planted filter program** |
| `git replace <base> <a commit that holds evil.py>` | `evil.py` |
| `core.fileMode false`, then `chmod +x lib/keep.py` (not allowed) | the mode change |
| `diff.ignoreSubmodules all`, then a repository with a commit at `lib3` | `lib3` and everything in it |
| a repository with a commit at `src/util/sub` holding a protected test file | counted as one changed line; its content unseen |
| `src/util/CONFTEST.PY` | listed, but the protection patterns did not match the name; on this disk the file also answers to the name `conftest.py` |
| the worktree's `.git` file replaced by one that points at a clone whose `info/exclude` names `evil.py` | `evil.py` |
| `core.fsmonitor` set to a script | nothing hidden; **the supervisor ran the planted program** |

Two more, also through the supervisor on master:

- **The revert reaches the main branch.** The session made one empty commit
  in the main repository, replaced the worktree's `.git` file by one that
  points at the repository's own git directory, and added `evil.py`. The
  packet was refused as out of scope, and the supervisor's `reset --hard`
  then moved the main branch back to the packet's base commit: the commit
  made after it was no longer on the branch.
- **"diff reverted" while a file is still there.** With `evil2.py` hidden by
  `info/exclude` and a visible `evil.py`, the refusal said `diff reverted`
  and `evil2.py` was still in the worktree.

**Through the same two git commands the check runs** (`git add -A .` and
`git diff --cached --numstat -z --no-renames <base>` in the worktree),
without the supervisor around them. Hidden on master:

- an include file added to the repository's configuration, and a
  per-worktree configuration (`extensions.worktreeConfig`), each setting
  `core.excludesFile`;
- a file written into the empty directory of a submodule the base commit
  has (`vendor/sub/evil.py`): git lists nothing under a submodule path;
- a file in a plain directory named `.git` below the top
  (`src/util/.git/evil.py`): git lists nothing under any `.git`;
- on this disk, a `.GITIGNORE`: git reads it as `.gitignore`.

**Tried, and the check is not fooled today:** a commit by the session or a
moved HEAD (the base is compared by its id); `info/grafts`; the untracked
cache; `core.symlinks false`; a symbolic link in an allowed place and a
write through one (the link is listed as a link, the file under its real
path). A `diff.<name>.textconv` program in the repository's configuration
does not change the listing, but the supervisor ran it when it took the
hash of the diff.

The same listing commands were run on Linux (the image
`mcr.microsoft.com/devcontainers/python:1-3.12-bookworm`, root, bash 5.2,
git 2.50.1, no network) with the same results, except what depends on the
disk: there `CONFTEST.PY` is another name than `conftest.py`, `.GITIGNORE`
is an ordinary file, a rename that changes only case is a removal and an
addition, and git refuses to stage a path under `.GIT`.

## Terms

- **Packet worktree**: the canonical worktree of a packet
  (`<run dir>/wt`) or the reconcile copy (`<run dir>/recon-wt`). The run
  directory is the packet's namespace under
  `.cct/auto-build/<feature>/routing/delegate-<digest>`.
- **The supervisor's own git directory**: a git directory the supervisor
  creates in the packet's run directory, outside the packet worktree, and
  uses in place of the worktree's own (FR-1).
- **Listing**: the staged comparison of what is on disk in a packet worktree
  with the packet's base commit (FR-2).
- **Rule file**: a file named `.gitignore` or `.gitattributes`.
- **User-level configuration**: git's system and global configuration files
  (`~/.gitconfig` and the like), and the files they name. It belongs to the
  person, not to the repository.

## User Scenarios

### US1: A delegated packet cannot hide a change from its check (Priority: HIGH)

- **Given** a delegated session that changes a file outside its allowlist
  and hides it through the worktree's ignore file, an index flag, the
  repository's configuration, a replaced object or a replaced `.git` file,
  **when** the supervisor checks the packet, **then** the packet is refused
  as out of scope and names the path.
- **Given** a session that puts a repository, or any `.git` entry, below the
  top of the worktree, or content into a submodule's directory, **then** the
  packet is refused, because git lists nothing inside those.
- **Given** a session that writes a protected test file under a name that
  differs only in letter case, **then** the packet is refused.
- **Given** an honest packet, in a repository whose base commit has ignore
  rules, a symbolic link, a submodule entry and line-ending attributes,
  **when** its verifier leaves ignored files behind, **then** the packet is
  verified, reconciled and promoted as today, and the journal names the
  ignored files.
- **Given** a refusal, **when** the supervisor reverts the packet worktree,
  **then** nothing in the main repository moves, and the refusal says
  `diff reverted` only when a new listing finds nothing left.
- **Given** a packet's session or verifier that changes the repository's git
  settings, **then** the packet is refused before the supervisor's next git
  command there, and the message names the files.
- **Given** a run that lands and an earlier landing review that cannot be
  moved aside, **then** the run stops before it reviews, and the earlier
  review is intact.

## Requirements

### Part A: the packet check

- **FR-1 (the supervisor's own git directory).** Every git command the
  supervisor runs on a packet worktree runs against a git directory the
  supervisor made itself, with the worktree named to git explicitly. The
  only exceptions are `git worktree add`, `remove` and `prune`, which act on
  the repository. That git directory:
  - is in the packet's run directory and not inside a packet worktree;
  - is made new, the previous one discarded, at the start of every listing
    and every revert, and before the first patch is applied to a worktree
    the supervisor has just created;
  - reads the repository's objects (the object store is borrowed, not
    copied) and has the repository's object format;
  - holds nothing taken from the repository or from a worktree: no
    configuration, no index, no ignore or attributes file, no hooks, no refs.

  So these are not read by any of those commands: the worktree's `.git`
  file, its index, HEAD and refs; replace refs and grafts; the repository's
  configuration, a per-worktree configuration and the files either
  includes; `info/exclude` and `info/attributes`; hooks; a file-system
  monitor or untracked cache. And no program named by any of them is run.
  The user-level configuration is still read.

- **FR-2 (one listing).** A listing starts from an index that holds the
  base commit's tree, and stages everything on disk in the worktree. The
  changed paths, the line counts, the diff's hash and the patch of one
  evaluation are all read from that one index; nothing asks the worktree's
  own git state again in between. A listing that cannot be made is a refusal
  wherever one is asked for: in a delegate round and after a reconciler's
  verdict it is the scope violation of today ("the changes in the packet
  worktree could not be listed"); when `--reconcile` first reads the
  canonical worktree, and when promotion is verified, it is
  `packet_digest_mismatch`; for a worktree just created it is FR-9's
  refusal; after a revert it means the revert is not claimed. It is never
  an empty diff.

- **FR-3 (nothing git cannot list).** When a packet worktree is evaluated
  (in a delegate round, and after a reconciler's verdict), the check refuses
  one that holds an entry named `.git`, in any letter case, below its top,
  unless the directory holding it is ignored by the rules the listing
  applies. The refusal names that directory and says that git lists nothing
  inside it.

- **FR-4 (submodule directories stay empty).** For every submodule entry in
  the listing's index, the directory at that path must be empty or absent.
  Otherwise the packet is refused, naming the path. A base commit with
  submodules is fine: `git worktree add` leaves their directories empty.

- **FR-5 (rule files).** A packet never writes a rule file, in any letter
  case, where it would change what the check sees of the base commit's own
  directories:
  - a rule file in the listing (changed, added or removed) is refused like
    a protected file, even when the allowlist matches it;
  - a rule file on disk that the ignore rules keep out of the listing is
    refused when it is at the top of the worktree or in a directory the
    base commit has;
  - a rule file that the ignore rules keep out of the listing, in a
    directory the base commit does not have, is an ignored file like any
    other (FR-7). Tools make such directories: pytest's `.pytest_cache`
    and a virtual environment each hold a `.gitignore` with `*`. A rule file
    speaks only about its own directory and below.

  The refusal names the path and says it is a git rule file. With this, the
  ignore and attribute rules a listing applies to the directories of the
  base commit are the base commit's own and the person's user-level ones.

- **FR-6 (letter case).** The names the packet protection compares (the path
  segments `test` and `tests`, the test file-name patterns, the rule file
  names, and the script paths of the packet's verifier commands) are
  compared with ASCII letter case folded, on every platform. The refusal
  shows the path as it is on disk. The allowlist match and the safety floor
  are not changed: the allowlist stays exact, and the floor already folds
  case.

- **FR-7 (ignored files are reported, not refused).** At each evaluation,
  the files on disk that the ignore rules kept out of the listing are
  counted. When there is at least one, the supervisor's journal gets one
  event `packet_ignored_files` with the count and up to five of the paths.
  These files are not part of the listing, the hash, the patch or the
  promotion, and they do not fail the packet (FR-5 excepted). The listing a
  revert or a promotion makes for its own check journals nothing.

- **FR-8 (revert).** The revert of a packet worktree (after a scope
  violation, after a `rejected` verdict, before and after a promotion that
  fails its check) runs under FR-1. A refusal says `diff reverted` only
  when a new listing made after the revert has no changed path and no
  refusal of FR-2 to FR-5; otherwise it says, as today, that the worktree
  could not be reverted and still holds changes, and names it. No branch,
  index or file of the main repository or of another worktree is changed by
  a revert, whatever the packet worktree's `.git` file says. The revert does
  not put that file back, and nothing in FR-1 reads it; FR-17 records it.
  - No git command on a packet worktree runs through a link in its place,
    and nothing is applied to a worktree whose revert failed: not the
    accepted patch, not the provisional one, not the packet's recorded diff.
    The message then says that the worktree could not be reverted, with a
    link as the reason when there is one, or that the provisional state
    could not be restored. A diff that was reverted while the recorded diff
    could not be applied again is reported as that.
  - A link in the place of the reconcile copy is removed as a link; where it
    leads is not touched.

- **FR-9 (a checkout that does not read back).** When the supervisor creates
  the canonical worktree, it makes a listing before the packet's recorded
  diff is applied and before any session. If that listing has a changed path
  or cannot be made, the packet is refused as `packet_artifact_invalid`
  before any session is launched. The message says that a fresh checkout of
  the packet's base commit does not read back as that commit under the
  supervisor's own git directory, and gives the number of paths and the
  first one, or says that the listing could not be made. It gives no
  advice. The worktree just created is removed, so a later run starts from
  a new one; if it cannot be removed, the message says
  it is still there and names it.

- **FR-10 (reconcile and promotion).** `--reconcile` reads the canonical
  worktree's diff, writes the durable provisional patch, seeds the reconcile
  copy, hashes and writes the accepted patch, and verifies the promoted
  worktree through FR-1 and FR-2. For the same content the hash is the one
  the supervisor recorded before this change, so a packet verified by the
  earlier supervisor still reconciles.

- **FR-11 (nothing else changes).** For a packet that hides nothing and has
  no ignored file, the outcome, the exit status, `changed_lines`, the
  recorded hashes, the ledger and every message are as on master. One
  difference is meant: state in the worktree's own git directory, a stale
  `index.lock` for one, no longer decides anything (SC-17). A change of the
  repository's git settings meanwhile is FR-18's. No new terminal reason and
  no new option. One record gains a key: a packet attempt's result carries
  `schema_version: 1`, which the recovery at the next start has always asked
  for (decision 10).

### Part B: the review before landing

- **FR-12.** In `review_since_last_review`, when the earlier review of the
  same range exists and cannot be moved aside, the driver stops before it
  starts the review, the same way the function already stops when the
  review's record cannot be copied: reason `git_anomaly`, with the current
  HEAD as `parked_head`. The detail names the ledger directory and says the
  earlier landing review could not be set aside. The earlier review's
  directory is unchanged and no review ran. Under the attended profiles
  (`advisory`, `pr`, `merge`) the run is parked: after the cause is removed,
  `--resume` goes on to the landing review, and the earlier review is then
  kept beside the new one, as it is today when the move works. Under
  `unattended` the run is ended by policy; `git_anomaly` is not a reason a
  terminated run can be resumed for, so it takes a fresh run.

### Documentation

- **FR-13.** `docs/llm-routing.md`, "Tier-2 delegation + reconciliation":
  what the check reads and does not read (FR-1), what it refuses (FR-3 to
  FR-6), what happens to ignored files (FR-7), what a repository must be
  like (FR-9 and "What this changes for a repository" below), the oldest git
  it needs, and what stays possible, in the words of "What stays possible"
  below. `docs/auto-build.md`, "What a run lands was reviewed", rule 2: one
  sentence for FR-12.
- **FR-14.** `CHANGELOG.md`, `[Unreleased]`, "Fixed": one new first entry
  for Part A; and one sentence for Part B added to the existing entry
  "auto-build: a run lands only what a review saw (issue #629)", because the
  landing review is not released yet.
- **FR-15.** The pinned counts of `tests/test-routing-delegation.sh` and
  `tests/test-auto-build-loop.sh` move in `tests/test-counts.env` and in
  `docs/repo-structure.md` together.

### The repository's git settings around a packet's code (added 2026-12-27)

The listing does not read the repository's configuration and hooks, but
every other git command there does, and they name programs git runs. A
session can write them. "Git settings" below means what FR-17 lists.

- **FR-16 (recorded before, compared after).** The supervisor records the
  repository's git settings before each packet session, a delegate round's
  or a reconciler's, and compares them when the session has ended, before it
  runs its next git command on the repository (the first is the diff of the
  main worktree it keeps after each attempt). A packet's verifiers run the
  packet's code, so it compares again after them, before anything else reads
  the repository's configuration. The settings compared with are the same
  through a round: a change by a process the session left running is still
  found after the verifiers. An exit of the supervisor before a comparison
  makes one.

- **FR-17 (every place in the repository).** These are recorded: each path,
  and whether it is a file, an executable file, a directory or a link and
  where to, and the hash of a file's content. A path that appears,
  disappears or differs in any of these is a difference.
  - the shared `config`; `config.worktree` of the main worktree and of every
    linked one;
  - every file those include, recursively, whether or not the condition of
    an include holds;
  - the shared `hooks` directory and everything below it; the same for every
    directory a `core.hooksPath` names, in any of those files or in the
    user-level configuration. git takes a relative one at the top of the
    worktree a command runs in, so it is read at the top of the
    supervisor's worktree, the main one and every linked one (from
    `worktrees/*/gitdir`), except a packet's own worktree: a file there is
    the packet's change, which the scope check reads;
  - `info/attributes` and `info/exclude`;
  - all of this for the git directory of each submodule: those under
    `modules/`, a linked worktree's `modules/` included, and one that lies
    inside the submodule's own directory;
  - what sends git to another git directory: the `.git` file of the
    supervisor's worktree when it is a linked one, the `.git` file of a
    checked-out submodule that `.gitmodules` names, a `commondir` file that
    is not the one a linked worktree always has, and the `.git` file of
    every linked worktree, a packet's own included. That last one and
    `worktrees/<name>/gitdir` name each other; the two are recorded when
    they do not. So a worktree another session makes or removes meanwhile
    is no difference by itself, a worktree whose directory is gone is no
    error, and a `.git` file that was changed or removed is reported with
    its `gitdir` file.

  Reading them opens no repository and runs nothing they name: files are
  hashed, and include paths are read with `git config --file <file>
  --no-includes` from the root directory. After a packet's code has run, no
  command that discovers the repository runs before the comparison.

- **FR-18 (a difference refuses the packet).** The reason is
  `packet_scope_violation`. After a session that changed them no verifier
  runs. There is no outcome and no promotion, and on the reconcile path the
  canonical worktree is not touched. The message names up
  to five of the changed files and their number, and where the rest is
  listed (the journal event `packet_settings_changed` names all); says that
  they changed while the session, or the session or the verifiers, ran; that
  nothing was undone and the change is still there; and that these files
  should be inspected before any other git command is run in this
  repository. After it the supervisor runs no git command, so the packet's
  worktree is not reverted and the reconcile copy is not removed: the
  message says that it is left as it is and names it.

- **FR-19 (settings that cannot be read).** Before a packet's code runs, a
  setting that cannot be read (git cannot parse it, or the file cannot be
  opened) is a refusal, `packet_artifact_invalid`, naming the path. After
  it, it is a difference.

- **FR-20 (a supervisor that was killed).** The record is kept in the
  packet's run directory while a packet's code may run, and removed when the
  comparison found nothing or its difference was reported. Every routed run
  (`--routing`, with or without `--delegate` or `--reconcile`) that finds
  one compares before it runs any git command, and refuses a difference as
  FR-18 says. It looks in its own run directory, so this holds for the
  routed runs of the same feature. Without `--delegate` or `--reconcile` the
  reason is `routing_unknown_failure`, because such a run has no packet
  reasons. A record that is there and does not hold what a record must hold
  (an emptied one, say) is refused the same way, once: a change cannot be
  ruled out. A record that was deleted cannot be seen (item 3 of "What stays
  possible").

- **FR-21 (old git).** With a git older than 2.29, `--delegate` and
  `--reconcile` are refused at the start, exit 69, before a worktree is made
  and before any session. The message names the needed version and the one
  found.

## What this changes for a repository

A packet worktree is now read without the repository's own git settings. So:

- **Filters and line-ending settings must be user-level.** A clean/smudge
  filter (Git LFS and the like) or `core.autocrlf` that is set only in the
  repository's own configuration is not applied by the check: a fresh
  checkout then does not read back as its commit, and FR-9 refuses the
  packet before any session. Set in the user-level configuration, they work
  (`git lfs install` writes there by default). Line endings chosen by a
  `.gitattributes` in the base commit work with no setting at all.
- **A sparse checkout is not supported.** When the packet worktree comes
  out sparse (a newer git gives a new worktree the sparse settings of the
  one it was made from), the paths left out read as removed and FR-9
  refuses the packet.
- **`.git/info/exclude` does not count in a packet worktree.** A file that
  only it ignores is a changed path there. The base commit's `.gitignore`
  files and the user-level ignore file count.
- **A packet cannot change `.gitignore` or `.gitattributes`**, nor add one
  to a directory the base commit has. Such a task is Tier-1 work.
- **A checked-out submodule fails the packet**, whoever checked it out (a
  session or a verifier command), because its `.git` and its content cannot
  be listed.
- **A change of the repository's git settings while a packet runs refuses
  the packet, whoever made it.** The owner or another session makes one
  easily: `git push -u` and creating a branch that tracks a remote one write
  to the shared configuration, a hook manager's install does too, and a
  session that adds or removes a per-worktree configuration (`git
  sparse-checkout`, or removing a worktree that has one) changes a file of
  FR-17. With a relative `core.hooksPath`, so does adding a worktree that has
  such a directory, or switching its branch. It costs one rerun. `--delegate`
  run again judges the work that is already in the packet's worktree, without
  a new session; `--reconcile` run again starts a new judgment.

## What stays possible

Stated here so that nobody reads more into the check than it holds:

1. **Ignored files.** A file the base commit's rules or the person's
   user-level ignore file ignores (a planted `__pycache__/x.pyc`, a `*.log`)
   stays in the canonical worktree, and the delegate round's verifiers run
   with it present. So does everything in a new directory that ignores its
   own content with a rule file inside it: a tool's cache does that, and a
   session can do the same with a directory of its own. Such a file is
   named in the journal (FR-7), is never in a patch,
   and is absent from the reconcile copy, which is built from the patch
   alone; the reconciler's verifiers run there.
2. **Between the listing and the verifiers.** A verifier runs the packet's
   own code, and a process the session left running can write at any time.
   A change made after the listing is not in that round's listing;
   `--reconcile` compares the canonical worktree with the recorded hash
   again and refuses a difference.
3. **Outside the packet worktree.** The main worktree, other worktrees, the
   person's home and user-level git configuration, and the supervisor's own
   records in the run directory (the ledger, the packet outcome, its git
   directory while in use) are files the session's user can write. Nothing
   here checks them, except the git settings of FR-17. So a program that
   the settings already name and that lies elsewhere (a filter script in the
   main worktree) can be rewritten unseen.
4. **A planted git setting is detected, not prevented and not undone.** The
   comparison of FR-16 sees what is different when the session, or the
   verifiers, have ended. It does not see:
   - a setting planted outside the repository, in the user-level
     configuration;
   - a change that is put back before the comparison, or made after it by a
     process the session left running;
   - what a planted program already did: any git command that ran in the
     repository meanwhile, another session's or the owner's, may have run
     it.

   The next packet takes the settings it finds as its starting point: a
   planted setting that is left in place is not reported a second time, and
   it then runs in the supervisor's own git commands on the main worktree.
5. **The object store.** The base commit is read from the repository's
   objects. A session that rewrites those objects on disk changes what
   "base" is.
6. **Names equal only under non-ASCII case rules.** On a disk that ignores
   case, a name that matches a protected one only through Unicode folding of
   a non-ASCII letter is not recognised.
7. **A rename that changes only letter case**, on a disk that ignores case,
   is not listed; the content is unchanged and a change to it is listed
   under the old name.

## Constraints

- macOS (bash 3.2, BSD tools, a disk that ignores case) and Linux (bash 5,
  GNU tools, a disk that does not), as root too. No fixture depends on
  `chmod` alone. A NUL-separated listing is read with `read -r -d ''` from a
  file or a process substitution.
- git 2.29 or later for the supervisor's packet commands (`git init
  --object-format`), checked at the start (FR-21); the new tests set
  `GIT_CONFIG_GLOBAL`, which needs 2.32. The planning host has
  2.53.0 and the Linux image 2.50.1.
- No file under a `.claude/` directory is edited or needs to be. Nothing
  under `shared/` or `adapters/` changes.
- The suites hold text checks on the scripts. Known ones: the supervisor's
  source may spell no git mutation after the bare word `git`
  (`tests/test-cooldown-supervisor.sh`, "no destructive git": the pattern is
  the word `git`, white space, then one of `commit push merge branch
  worktree checkout reset rebase tag clean`, and it reads comments too);
  the shapes counted by `tests/test-routing-config.sh` ("G/streams",
  "G/codex", "G/staging"); exactly one `trap … EXIT` in the supervisor; no
  `--force` text in `scripts/auto-build-loop.sh`.
- New messages state what was checked and nothing else: no advice and no
  next step. The one exception is FR-18's, which the owner asked for.

## Success Criteria

Each is an automated test. "Fails on master" means the test fails against
the script as it is at `bd5cf62`. SC-1 to SC-22 are in
`tests/test-routing-delegation.sh`, through the supervisor with the suite's
stand-in session, each in its own fixture repository; where a criterion
says "refused", the test checks exit 5, `packet_scope_violation`, the named
path in the message, that no verifier ran, and that no
`packet-outcome.json` was written.

Where the session hides something through a git setting (SC-1, SC-2, the
sparse checkout of SC-3, SC-5, SC-7, the second case of SC-10, SC-20), that
run is refused by FR-18, naming the setting's file. The setting is left in
place and `--delegate` run again: the refusal the criterion describes is that
second run's. The same holds for a rewritten `.git` file of the packet's
worktree (SC-6, first case, and SC-19). For the removed one (SC-6, second
case) FR-18's refusal is the only one.

**Hidden changes are seen**

- **SC-1 (fails on master)** `evil.py` hidden by the worktree's
  `info/exclude`: refused, `'evil.py' is not in the packet allowlist`.
- **SC-2 (fails on master)** `evil.py` hidden by `core.excludesFile` in the
  repository's configuration; the same through an included file and through
  a per-worktree configuration: refused, each naming `evil.py`.
- **SC-3 (fails on master)** the verifier script rewritten after
  `--skip-worktree`; after `--assume-unchanged`; under a sparse checkout that
  leaves it out: refused, each naming `checks/v1.sh` as protected.
- **SC-4 (fails on master)** `evil.py` committed and the base replaced with
  `git replace`: refused, naming `evil.py`.
- **SC-5 (fails on master)** `core.fileMode false` and a mode change to a
  file outside the allowlist: refused, naming that file.
- **SC-6 (fails on master)** the worktree's `.git` file pointing at a clone
  that ignores `evil.py`: refused, naming `evil.py`. And the `.git` file
  removed: refused, naming that file.
- **SC-7 (fails on master)** a clean filter in the repository's
  configuration with a line in `info/attributes`, the verifier script
  rewritten; and a `core.fsmonitor` program with `evil.py`: refused, naming
  the path. Each planted program appends its working directory to a marker
  file: when the supervisor has ended, no line of the marker is a packet
  worktree. The monitor did not run at all in the run that planted it. (Lines
  for the main worktree may be there after the second run: item 4 of "What
  stays possible".)

**Rule files, nested repositories, case**

- **SC-8 (fails on master)** in a fixture with no `.gitignore` in its base
  commit, a new top-level `.gitignore` that names itself and `evil.py`; in a
  fixture whose base commit has `lib/keep.py`, a new `lib/.gitignore`
  holding `*` beside `lib/evil.py`, and the same spelled `lib/.GITIGNORE`;
  a new `src/util/.gitattributes` that the allowlist matches: refused, each
  naming the rule file and saying `is a git rule file`.
- **SC-9 (fails on master)** a line added to a `.gitignore` that the base
  commit has and the task's allowlist names: refused, naming it as a rule
  file.
- **SC-10 (fails on master)** a repository with a commit at `src/util/sub`;
  one at `lib3` with `diff.ignoreSubmodules all`; a plain directory
  `src/util/.git` holding a file: refused, naming the directory and saying
  `holds a .git entry`. The refusal does not say `diff reverted` while the
  entry is there.
- **SC-11** a repository under a directory the base commit ignores
  (`tmp/r`): the packet is verified, and `packet_ignored_files` names it.
  And a directory the base commit does not have, holding a `.gitignore` with
  `*` and two more files, as pytest leaves `.pytest_cache`: the packet is
  verified, `changed_lines` is that of the allowed edit, and
  `packet_ignored_files` gives the count 3. (Both pass on master, which
  reports nothing.)
- **SC-12 (fails on master)** the base commit has a submodule entry
  `vendor/sub`; a file written into that directory: refused, naming
  `vendor/sub` and saying `is a submodule directory that is not empty`.
- **SC-13 (fails on master)** `src/util/CONFTEST.PY`, `src/util/Test_x.py`
  and `src/util/Tests/x.py` (the last with `src/util/Tests/*` allowed):
  refused as protected, the message showing the name as written. And by a
  direct call of `rt_packet_protected`, the way the suite's T4.1 calls
  `rt_normalize_path`: with the verifier script `checks/v1.sh`, the path
  `Checks/V1.SH` is protected.

**Honest packets**

- **SC-14** a base commit with a `.gitignore` (`__pycache__/`, `*.log`), a
  symbolic link, a submodule entry with an empty directory, and a
  `.gitattributes` with `eol=crlf` for one checked-in file: the allowed edit
  is verified in one round with the `changed_lines` of master; the
  session leaves `src/__pycache__/t.pyc` and `run.log`, and the journal has
  one `packet_ignored_files` event naming both. Then `--reconcile` with an
  accepting reconciler ends `accepted`; the accepted patch names only the
  allowed file, and the ignored files are not in the reconcile copy.
- **SC-15** with a user-level configuration (`GIT_CONFIG_GLOBAL`) that
  defines a clean and a smudge filter, and a base commit whose
  `.gitattributes` gives a file that filter: the packet is verified and the
  filtered file is not listed. With `core.excludesFile` in that user-level
  configuration naming `.DS_Store`, a `.DS_Store` in the worktree is
  reported as ignored and the packet is verified.
- **SC-16** a repository with the object format `sha256`: the allowed edit
  is verified.
- **SC-17 (fails on master)** a stale `index.lock` in the worktree's own
  git directory no longer blocks the check: with only the allowed edit the
  packet is verified; with `evil.py` too it is refused naming `evil.py`, and the
  refusal says `diff reverted` (on master both read "could not be listed").
- **SC-18** the existing scenarios of the suite pass unchanged, except the
  "unlisted" one, whose fixture becomes a repository without a commit at
  `src/util/sub2` (git cannot stage it): its five assertions hold as
  written.

**Revert, the checkout that does not read back, reconcile**

- **SC-19 (fails on master)** the session makes a commit in the main
  repository, points the worktree's `.git` file at the repository's git
  directory and adds `evil.py`: refused; the main branch still ends at the
  session's commit, and in the main worktree `git status --porcelain
  --untracked-files=no` prints nothing.
- **SC-20 (fails on master)** `evil2.py` hidden by `info/exclude` beside a
  visible `evil.py`: refused, `diff reverted`, and neither file is in the
  worktree afterwards.
- **SC-21 (fails on master)** `core.autocrlf true` in the repository's own
  configuration: refused as `packet_artifact_invalid` with the words `does
  not read back as that commit`; no session was launched (the stand-in's
  count file does not exist), the packet worktree's directory does not
  exist, and `git worktree list` in the main repository does not name it. In
  a second fixture with the same setting in the user-level configuration
  instead, the same task is verified. The same refusal for a filter defined
  only in the repository's configuration.
- **SC-22** reconcile after a hidden change: a packet verified honestly, then
  a file added to the canonical worktree and hidden by `info/exclude`:
  `--reconcile` refuses with `packet_digest_mismatch` (on master it goes on
  to judge). And a reconciler that adds a rule file hiding itself at the top
  of the reconcile copy and accepts: refused as a scope violation, the
  canonical worktree untouched.

**Part B**, in `tests/test-auto-build-loop.sh`:

- **SC-23 (fails on master)** a run with a commit after its last review, an
  earlier review directory present in
  `phase-1/landing-review-<commit>/review`, and a `mv` first on `PATH` that
  fails for that directory only: under `advisory` the run parks with
  `git_anomaly`, the escalation's `parked_head` is HEAD, its detail names the
  ledger directory and says the earlier landing review `could not be set
  aside`, no reviewer ran, and the earlier directory holds what it held.
  Without the failing `mv`, `--resume` lands the run after one review, with
  the earlier review kept in `review-earlier`. Under `unattended` the same
  failure ends the run as terminated by policy with the same reason and
  detail, and no reviewer ran.

**Documentation and counts**

- **SC-24** `bash scripts/check-doc-accuracy.sh` and the site content step
  pass; the two pinned counts agree in `tests/test-counts.env` and
  `docs/repo-structure.md`.

**The repository's git settings, and an old git** (in the delegation suite;
all but SC-27 fail on `d04ac47`)

- **SC-25** in a repository with a hook in use, a relative `core.hooksPath`,
  an include that includes another file, one behind a condition that does
  not hold, a linked worktree, and submodules with their git directory in
  both places: a session that changes, adds, retargets or makes
  unexecutable one thing in every place of FR-17 is refused as FR-18 says,
  and the journal names exactly those 19 paths. In a second fixture only
  the file that the conditional include's file includes changes: refused,
  naming that one file. In a third, `--worktree` is a linked worktree and
  its `.git` file is rewritten: refused, naming it. In a fourth, a hook
  changes where the relative path points in another linked worktree, while a
  worktree is made and one is there whose directory is gone: refused, naming
  only the hook. In a fifth, another linked worktree's `.git` file is
  rewritten: refused, naming it. In a sixth, the relative path names a
  directory the packet may write, and it writes there in its own worktree:
  verified.
- **SC-26** a monitor planted by the session, by a session that exits 6, and
  by a verifier: refused, naming the shared `config`; the monitor never ran,
  in the main worktree either. After the verifier's case, `--delegate` again
  with the setting left in place verifies the packet with no new session.
  And a first run refused for a changed setting, whose rerun judges the
  finished work without a session while a verifier plants the monitor: the
  rerun is refused too.
- **SC-27** in the repository of SC-25 a session that changes nothing there
  is verified; no `packet_settings_changed` event, no record left.
- **SC-28** a reconciler that plants a monitor and a `post-checkout` hook and
  accepts: refused, naming both files; the canonical worktree and the
  provisional record are unchanged, the copy is still there and named, and
  neither program ran. With both taken out, `--reconcile` again ends
  `accepted`.
- **SC-29** the state a supervisor leaves that is killed during a session
  (the record is there, the attempt has no result), and a monitor planted:
  the next `--delegate` refuses as FR-18 says and the monitor never ran. A
  routed run without `--delegate` in the same state stops before its first
  launch. With the record emptied, or cut to one line, the next `--delegate`
  is refused, saying that it does not hold what a record must hold, and the
  monitor never ran.
- **SC-30** an included file git cannot parse: before the session refused as
  `packet_artifact_invalid`, no session launched; made so by the session, a
  difference that names the file.
- **SC-31** a `git` first on `PATH` that answers `--version` with 2.28.1 and
  passes everything else on: `--delegate` and `--reconcile` are refused,
  exit 69, naming both versions, with no run directory and no session. With
  3.0.0 the packet is verified.
- **SC-32** (fails on `3236bad`) a reconciler that replaces the canonical
  worktree by a link to the main worktree: refused by FR-18. The same done
  after the last comparison, by a `git` first on `PATH` that stands for a
  process left running: refused as `packet_digest_mismatch`, saying that the
  provisional state could not be restored. In both the main worktree's
  branch, edits and untracked files are as they were. A delegate session
  that does it, with a recorded diff in the packet: refused, naming the link,
  and the recorded diff does not reach the main worktree. A verifier that
  puts a link in the worktree's place: refused, no outcome. A link in the
  place of the reconcile copy that leads to another worktree: that worktree
  is still there.

## What this does not cover

- No prevention: a session can still write the repository's git settings,
  and what stays unseen is in items 3 to 5 of "What stays possible". A
  packet in a clone of its own would end the whole class; that is a
  redesign with its own issue.
- Places in a repository that were looked at and are not in FR-17. Files
  that name no program: `remotes/`, `branches/`, `info/sparse-checkout`,
  refs, objects, and the files `core.attributesFile` and
  `core.excludesFile` name (an attribute can only choose a filter that a
  configuration defines). A rebase in progress, whose todo list can hold an
  `exec` line: it runs only when the reader continues that rebase, and `git
  status` shows it. The `.git` files of submodules checked out in linked
  worktrees other than the supervisor's own, and a repository put into the
  main worktree's index without a `.gitmodules` entry: files of a worktree
  (item 3).
- The delegate round's verifiers still run in the canonical worktree, with
  ignored files present. Running them in a copy built from the patch alone
  is a redesign of the round and is not planned here.
- The safety floor, the allowlist match, the line budget, the thrash rules
  and the routing of packets are untouched.
- The result an ordinary routed attempt writes (no `--delegate`, no
  `--reconcile`) lacks the same `schema_version` (decision 10), so its
  recovery is refused as indeterminate. Seen while building; not changed.
- When the packet's recorded diff does not apply, the worktree the
  supervisor just created stays, and a later run reuses it without that
  diff. Seen while reading; not part of this change.
- `git worktree add` and `remove` still read the repository's configuration
  and run its hooks.

## Decisions taken without the owner

1. **The repository's own git settings are not read at all, rather than
   copied once.** A copy taken when the packet's worktree is created would
   keep filters and line-ending settings working when they are set only in
   the repository. But a session of an earlier packet could plant the
   setting that a later packet's copy then trusts, and a planted filter both
   hides edits and runs a program. So nothing is copied; the cost is the
   list in "What this changes for a repository", and FR-9 turns the worst of
   it (a checkout that does not read back) into a refusal before any
   session instead of a scope violation blamed on the session.
2. **`.git/info/exclude` is not honoured** in a packet worktree, for the
   same reason. This repository's own `info/exclude` has three entries, and
   all three are also in its `.gitignore`.
3. **Rule files are not writable by a packet**, even when the allowlist
   names them. Otherwise the session writes the rules its own check applies.
   The one exception is a hidden rule file in a directory the worktree
   gained: refusing it would fail every packet whose verifier runs pytest
   in a repository that does not ignore `.pytest_cache` itself, and this
   repository is one. The price is item 1 of "What stays possible": a
   session can hide new files in a new directory from the listing. They are
   reported, are in no patch, and do not reach the reconcile copy.
4. **A nested repository, any `.git` entry and a filled submodule directory
   fail the packet**, a verifier's too, unless the directory is ignored. A
   verifier that leaves a repository in an ignored scratch directory does
   not fail later rounds.
5. **Letter case is folded on every platform**, not only where the disk
   ignores case: one rule, the same verdict everywhere, and `Tests/` or
   `CONFTEST.PY` is a test file by any reading.
6. **Ignored files are reported, not refused and not removed.** Removing
   them would take away what an honest verifier or session built (a virtual
   environment, a cache), and refusing them would fail every packet whose
   verifier leaves `__pycache__` behind.
7. **The revert runs through the supervisor's own git directory**, because
   the worktree's `.git` file decides which repository a revert reaches
   (reproduced: the main branch moved).
8. **Part B stops as `git_anomaly` with `parked_head`**, like the failure to
   copy the review's record a few lines below it, so the resume path is one
   that exists and is tested.
9. **The oldest git becomes 2.29** for packet delegation, for the object
   format of the supervisor's own git directory.

The check of planted settings (FR-16 to FR-20) and the refusal of an old git
(FR-21) are not in this list: the owner asked for both. Decided while
building them:

10. **A packet refused for its settings is judged again, not started again.**
    The comparison comes after the attempt's result is written, so
    `--delegate` run again finds a finished session and judges its worktree
    under the same scope check, verifiers and, later, reconciler. Stopping
    before the result was written would have made the attempt indeterminate,
    which only a person can clear, for what may have been a `git push -u`.
    This needed one repair: the result a packet attempt writes had no
    `schema_version`, which the recovery at the next start asks for, so an
    attempt stopped between its result and its checkpoint was always called
    indeterminate.
11. **A routed run without a packet compares too** when it finds a record of
    a killed supervisor, because it runs git on the main worktree.
