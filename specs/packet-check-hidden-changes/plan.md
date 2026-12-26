---
feature_id: packet-check-hidden-changes
spec_mode: full
risk_category: integration
justification: |
  The change is in the check that decides whether work by a less trusted
  model stayed inside its allowlist, and in the revert, the hash and the
  patch that follow it. A mistake accepts a hidden change, or refuses or
  reverts an honest packet. So full mode.
status: approved
date: 2026-12-26
issue: none
origin:
  transcripts:
    - specs/packet-check-hidden-changes/origin/2026-12-26-owner-instruction.md
  user_messages:
    - "2026-12-26: Start that PR"
  origin_claim: |
    The orchestrator wrote: "the reviews of #655 found ways a delegated task
    could still get a change past the changed-files check: hiding a file or
    an edit through Git's own settings; adding a nested repository; writing a
    protected test file's name in capitals, on a disk that ignores case.
    These aren't new, and they matter only if you hand tasks to less trusted
    models with `--delegate`. I'd fix them in one PR, together with the
    unchecked move in the review before landing. Should I start on that PR?"
    The owner answered "Start that PR".
---

# Plan: the changed-files check of a delegated packet no longer asks git state the checked session can write

Approved under the owner's answer of 2026-12-26, verbatim: "Start that PR",
given to the orchestrator's question whether to fix, in one pull request, the
ways past the changed-files check that the reviews of pull request 655 found,
"together with the unchecked move in the review before landing". The owner
reviews the pull request; nobody else merges. The pull request closes no
issue.

## Files

| File | Why |
|---|---|
| `scripts/cooldown-supervisor.sh` | Part A: FR-1 to FR-11 |
| `tests/test-routing-delegation.sh` | SC-1 to SC-22 |
| `scripts/auto-build-loop.sh` | Part B: FR-12, one statement in `review_since_last_review` |
| `tests/test-auto-build-loop.sh` | SC-23 |
| `tests/test-counts.env`, `docs/repo-structure.md` | the two pinned counts (FR-15) |
| `docs/llm-routing.md`, `docs/auto-build.md` | FR-13 |
| `CHANGELOG.md` | FR-14 |

Nothing under `scripts/lib/`, `shared/`, `adapters/` or a `.claude/`
directory. No schema, no new option, no new terminal reason.

## Design

One idea carries Part A: **the supervisor stops using the packet worktree's
git directory.** Today every question (`git -C <worktree> add`, `diff
--cached`, `show`, `apply`, `reset`, `clean`, `status`) goes through the
worktree's `.git` file to an index, a configuration, ignore and attribute
files and hooks that the checked session can write. Instead the supervisor
makes a git directory of its own and points git at it (`GIT_DIR`) and at the
worktree (`GIT_WORK_TREE`). What the session can still write is then only
what is in the worktree itself, and the three things git reads from there
are closed one by one: rule files (FR-5), `.git` entries (FR-3) and
submodule directories (FR-4).

Line numbers are those of `bd5cf62`.

### The supervisor's own git directory (FR-1)

Three small functions beside `rt_delegate_worktree` (line 1193):

- **make it new**: discard the previous one, `git init` a directory under
  `$RT_DIR` (not inside `wt` or `recon-wt`) with the object format of
  `$WORKTREE` (`git -C "$WORKTREE" rev-parse --show-object-format`), and
  write the absolute path of the repository's object directory (from
  `git rev-parse --git-common-dir`, resolved from `$WORKTREE`) into its
  `objects/info/alternates`. Nothing else is written into it. `git init`
  probes the disk for `core.ignorecase`, `core.filemode`, `core.symlinks`
  and `core.precomposeunicode`; the directory is on the same disk as the
  worktree, so those are right for it.
- **run git in it**: `GIT_DIR=<that directory> GIT_WORK_TREE=<worktree> git
  -C <worktree> "$@"`. The wrapper is the only place that spells `git` for a
  packet worktree, and it takes the subcommand from its arguments, so the
  suite's text check on git mutations still holds (spec.md, "Constraints").
- **make a listing** (FR-2): make the directory new, `read-tree <base>`,
  `add -A .`. `read-tree` first is needed: with an empty index a submodule's
  empty directory would read as a removed submodule.

Every `git -C "$PKT_WT" …`, `git -C "$CANON_WT" …` and `git -C "$RECON_WT"
…` in the script becomes a call of the wrapper or of the listing: lines
1206, 1225 to 1226, 1265, 1334 to 1339, 1356, 1944 to 1953, 2018, 2217 to
2218 and 2248 to 2265. The `git -C "$WORKTREE" worktree …` lines stay.

The user-level configuration is still read. That is deliberate: Git LFS is
set up there, and so is a person's own ignore file.

### The evaluation (`rt_packet_evaluate`, line 1221)

In this order, each failure setting `EVAL_VIOLATION` and returning, as the
function does today:

1. The listing, then `diff --cached --numstat -z --no-renames <base>` from
   it into the records the function already loops over.
2. FR-3: `find` in the worktree, below its top, for an entry named `.git` in
   any case (`-mindepth 2 -iname .git -prune -print0`, the same on BSD and
   GNU). For each, the directory that holds it is asked of `check-ignore`
   through the wrapper; one that is not ignored is the refusal.
3. FR-4: `ls-files -s -z` through the wrapper; for each entry of mode
   `160000`, the directory must be empty or absent.
4. The existing loop over the changed paths: normalize, protected, allowed.
   `rt_packet_protected` (line 1153) folds ASCII case (`LC_ALL=C tr`, bash
   3.2 has no `${x,,}`) before it compares segments, file-name patterns and
   verifier tokens, and knows the two rule file names (FR-5, FR-6). The
   message keeps the path as given.
5. FR-5 and FR-7: `ls-files -o -z` through the wrapper, with no exclude
   option, lists what is on disk and not staged, which after `add -A` is
   exactly what the ignore rules kept out. A rule file among them is the
   refusal when it is at the top or when its directory is in the base
   commit (`cat-file -e <base>:<directory>` through the wrapper). Everything
   else is counted and, when there is any, journaled once.
   Do not add `--directory`: a directory that hides its content with its own
   `.gitignore` would then be one line and the rule file unseen.
6. The existing budget and rewrite loop, unchanged, reading the base file
   through the wrapper.

The index of step 1 stays as it is until the function's caller has read the
hash and the patch from it (line 1356; lines 2248 to 2252). So the names, the
counts, the hash and the patch describe one snapshot.

### The revert (FR-8)

One function replaces the four `reset --hard` / `clean -fd` pairs (lines
1334 to 1337, 2217 to 2218, 2256 to 2257, 2263 to 2264): make the git
directory new, fill its index from the base, restore the worktree to the
base through the wrapper, remove what is untracked and not ignored, then
make a listing and call the evaluation's checks; it succeeds only when that
finds no changed path and no refusal. It must save and restore the
`EVAL_*` values of its caller, which the refusal message still needs.

The restore may be the two commands the script uses now, through the
wrapper, or `read-tree` with a checkout of the index; the requirement is
FR-8, not the command. Whatever is used, it acts on the supervisor's own
git directory: its HEAD and refs are the supervisor's, and the main
repository has no part in it.

### The checkout that does not read back (FR-9)

In `rt_delegate_worktree`, between the `git worktree add` (line 1203) and
the `apply` of the packet's recorded diff (line 1206): make a listing and
count the changed paths. More than none, or no listing, removes the worktree
(`git -C "$WORKTREE" worktree remove --force`, the way the reconcile copy is
discarded) and refuses with `packet_artifact_invalid`. A reused worktree is
not checked: it is no longer a fresh checkout.

### Reconcile and promotion (FR-10)

The same replacements. The `|| true` after the first staging of the
canonical worktree (line 1944) becomes a refusal: a canonical worktree that
cannot be listed is `packet_digest_mismatch`. The promotion's check reads
`canon_post` from a new listing and treats no listing as a mismatch.

The hash is of the text `git diff --cached <base>` prints, as today. For the
same content that text is the same under the supervisor's own git directory
(checked: spec.md, "What was reproduced" and "What was tried" below), so
`provisional_diff_sha256` values recorded before this change still match.

### Part B (FR-12)

`scripts/auto-build-loop.sh`, line 5999. The `mv` gets a failure branch that
calls `dispose "git_anomaly" "<detail>" '{parked_head: <cur>}'`, with `cur`
the HEAD the function has already read, exactly as the copy of the review's
record does at lines 6012 to 6014. `dispose` parks under the attended
profiles and ends the run by policy under `unattended`; in both the function
does not go on. On `--resume` the `git_anomaly` arm (line 7998) finds HEAD
equal to `parked_head`, clears the stop, and the run reaches
`review_since_last_review` again.

## Documentation

- `docs/llm-routing.md`, "Tier-2 delegation + reconciliation": replace the
  sentence about the cumulative scope with the new facts in a few plain
  sentences, and add a short list "What the check does not cover" with the
  seven items of spec.md, "What stays possible", and the five of "What this
  changes for a repository". Say that packet delegation needs git 2.29.
- `docs/auto-build.md`, "What a run lands was reviewed", rule 2: one
  sentence. An earlier review of the same range that cannot be moved aside
  stops the run as `git_anomaly` before the review starts.
- `CHANGELOG.md`: FR-14.
- `docs/repo-structure.md` and `tests/test-counts.env`: the two counts.

## Test strategy

Tests first. Every criterion marked "fails on master" is seen failing
against the unchanged scripts before the scripts change.

- **Delegation suite.** One fixture repository per scenario, made by a small
  variant of `delegate_fixture` that adds to the base commit a `.gitignore`
  (`__pycache__/`, `*.log`, `tmp/`), a symbolic link, a submodule entry made
  with `git update-index --add --cacheinfo 160000,<40 hex>,vendor/sub`
  (no second repository is needed), a `.gitattributes` with an `eol=crlf`
  file and `lib/keep.py`. The stand-in session runs the hostile edit. The
  planner's scripts for every row are in the scratch directory named in the
  planner's report; they are a starting point, not the tests.
- **User-level configuration in tests** is a file in the test's temporary
  directory, given to the supervisor through `GIT_CONFIG_GLOBAL`. Never
  `git config --global` without it.
- **Planted programs** write a marker under the test's temporary directory
  and do nothing else.
- **Root and both platforms.** No scenario depends on a file being
  unreadable. SC-13's first three names are refused on both platforms
  because the comparison folds case everywhere.
- **Reconcile.** SC-14 and SC-22 use the suite's reconcile helpers (the
  scenarios after "T5").
- **Driver suite.** SC-23 with a `mv` shim first on `PATH`, the way the
  suite's "#405" scenarios do it, failing only for the one directory.

## What was tried

On the planning host (macOS, git 2.53.0) and in the Linux image (root, git
2.50.1), from copies outside every worktree:

- **The listing as planned, as a standalone script** (own git directory,
  `read-tree`, `add -A`, the three extra checks), against 40 worktree
  states: every hidden change of spec.md's tables is listed or refused; no
  planted filter, monitor, textconv or hook program runs; an ignored
  repository is tolerated and reported; a hidden rule file is refused in a
  directory of the base commit and reported in a new one (a stand-in for
  pytest's cache directory); the honest base (ignore rules,
  symbolic link, submodule entry, `eol=crlf`, a user-level filter, a
  user-level `core.autocrlf`, a user-level ignore file, `sha256`) lists only
  the real edit. A repository-level filter, a repository-level
  `core.autocrlf true` and a sparse checkout make a fresh checkout list
  changes, which is what FR-9 refuses.
- **The same listing wired into a copy of the supervisor** (the evaluation,
  the hashes and the patches through the supervisor's own git directory; the
  revert left as on master): the hidden-change rows end
  `packet_scope_violation`; `tests/test-routing-delegation.sh` passes 205 of
  206, the one failure being the "unlisted" scenario of SC-18;
  `tests/test-cooldown-supervisor.sh`, `test-routing-failover.sh` and
  `test-routing-recovery.sh` pass.
- **Cost**: one listing of a tree of this repository's size (2,760 files)
  takes under a second.
- **The hash**: the same patch text and hash from the worktree's own git
  state and from the supervisor's own git directory, for the same content.

**Not run by the planner:** the revert through the supervisor's own git
directory (FR-8), and FR-9 inside the supervisor. A script of the planner's
that held `git reset --hard` was refused by the session's permission check,
and no other way was tried. The build's suite run is the first execution of
both. The design does not depend on which command restores the worktree.

## test.command

One command, run from the repository root:

1. `bash -n` of the two scripts. A failure stops the command.
2. Two groups start in the background, each with its own throwaway `HOME`
   and log: `tests/test-auto-build-loop.sh`; and the supervisor suite
   followed by `test-routing-config.sh`, `test-routing-failover.sh`,
   `test-routing-delegation.sh` and `test-routing-recovery.sh`.
3. In the foreground meanwhile: `scripts/check-doc-accuracy.sh`, the site
   content step, and the two pinned counts against `docs/repo-structure.md`.
4. It waits for both groups, prints the `FAIL` lines and last lines of a
   failed one, exits 1 if any part failed and names the failed parts.

`test.timeout_sec` is 5400: the driver suite alone takes 40 to 46 minutes on
the planning host. It is in the command only because of Part B.

## Phases

One. Part A is one change to one function family and cannot be split into
two states that are both correct: a listing through the new git directory
with a revert through the old one would make the revert's check disagree
with the evaluation. Part B is one statement. A second phase would add a
45-minute run and a review for nothing.

## Risks

- **The revert was not run by the planner** (above). The final review should
  read it with care and run SC-19 and SC-20 by hand.
- **Honest repositories that set a filter, `core.autocrlf` or a sparse
  checkout only in the repository** can no longer delegate: FR-9 refuses
  them before any session. That is decision 1 of spec.md, and the owner may
  prefer the other answer.
- **A new directory that ignores its own content is reported, not refused**
  (decision 3). The final review should weigh that against a repository
  rule that tool caches must be in the base commit's `.gitignore`.
- **`info/exclude` is not honoured** (decision 2). A verifier that leaves a
  file only `info/exclude` ignores fails the next evaluation of that packet.
- **Text checks in the suites** (spec.md, "Constraints"). A comment that
  holds the word `git` followed by `reset` or `clean` fails the supervisor
  suite.
- **A packet in flight across the change.** A canonical worktree made by the
  earlier supervisor is reused; its recorded hash still matches (checked for
  ordinary content). A repository whose own configuration changes how `git
  diff` prints would differ, and `--reconcile` then refuses with
  `packet_digest_mismatch`, which names the durable patch.
- **The journal event is new.** The suites and the routing evaluation's
  runner (`scripts/benchmark_runner/routing_eval/supervisor_runner.py`) read
  the supervisor's journal. The planner searched for the existing packet
  event names and found no reader that lists them; it did not read the
  runner in full. The final review should confirm that an unknown event name
  is harmless there.
- **Cost in a big repository.** `find` over a large ignored directory
  (`node_modules`) and the loop over ignored files take time. And the
  supervisor's index starts without file times, so every listing reads every
  file again; with a user-level filter (Git LFS) it runs the filter over
  every file that has it. Not measured beyond this repository's size, which
  has no filtered file.
