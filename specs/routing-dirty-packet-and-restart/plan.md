---
feature_id: routing-dirty-packet-and-restart
spec_mode: full
risk_category: integration
justification: |
  Part A changes what the scope check of a delegated packet compares the
  packet worktree with, and with it the revert, the hashes and the patches.
  A mistake blames the owner's edits on the packet, or accepts a hidden
  change. Part B changes what a restart does with a recorded decision; a
  mistake launches a session twice or changes provider state twice. So full
  mode.
status: approved
date: 2026-12-27
issue: none
origin:
  transcripts:
    - specs/routing-dirty-packet-and-restart/origin/2026-12-27-owner-instruction.md
  user_messages:
    - "2026-12-27: Fix both bugs"
  origin_claim: |
    On opening pull request 657 the orchestrator wrote: "Two older bugs are
    still open, both already on master: A task handed over while your main
    worktree has uncommitted changes is almost always refused. An ordinary
    routed run stopped just after a session can't continue at the next
    start. Should I fix these two next, in a small PR once #657 is merged?"
    The owner answered "Fix both bugs".
---

# Plan: a packet handed over with uncommitted changes works; a routed attempt stopped after its result goes on

Approved under the owner's answer of 2026-12-27, verbatim: "Fix both bugs",
given to the orchestrator's question whether to fix the two older bugs it
named on opening pull request 657. The owner reviews the pull request;
nobody else merges. The pull request closes no issue. The branch is stacked
on pull request 657, which merges first; `branch.base` stays `master`.

One phase. Neither part needs a redesign.

## Files

| File | Why |
|---|---|
| `scripts/lib/routing-packet.sh` | the capture (FR-1), the check of the recorded diff by its bytes (FR-3) |
| `scripts/cooldown-supervisor.sh` | the starting state and everything measured against it (FR-4 to FR-8); the versioned result and the recovery (FR-11 to FR-14) |
| `tests/test-routing-packet.sh` | SC-1 to SC-7 |
| `tests/test-routing-delegation.sh` | SC-8 to SC-17 |
| `tests/test-routing-failover.sh` | SC-19 to SC-24 |
| `tests/test-counts.env`, `docs/repo-structure.md` | the three pinned counts, in both places |
| `docs/llm-routing.md`, `CHANGELOG.md` | FR-10, FR-17 |

Not changed: `scripts/auto-build-loop.sh` (it does not use packets and does
not read the supervisor's routing records), `scripts/lib/routing-tasks.sh`
and every other library, `scripts/benchmark_runner/`, schemas, `shared/`,
`adapters/`, anything under a `.claude/` directory.

## Part A

### The capture (FR-1 to FR-3), `rp_build` and `rp_artifact_check`

Today: `diff=$(git -C "$root" diff HEAD 2>/dev/null) || diff=""`, hashed
and written with `printf '%s'`. The substitution drops the final newline
and every NUL byte, a failed `git diff` becomes an empty diff, and the
person's configuration shapes the text.

Write the capture into a file in the build's own temporary directory, hash
that file, and copy that file to the recorded diff's place. A failed capture
refuses the build.

A form that met SC-2 and SC-3 on macOS (git 2.53.0) and in the Linux image
as root (git 2.50.1), with the configuration of SC-3 and from a
subdirectory:

```
git -C "$root" diff --binary --no-color --no-ext-diff --no-textconv \
    --no-renames --unified=3 --src-prefix=a/ --dst-prefix=b/ \
    --ignore-submodules=all --no-relative HEAD
```

The same options gave the same tree in the index under the hostile
configuration and under none, and no configured program ran. What they do
not make equal is the text itself: `core.quotePath` and `diff.algorithm`
still change bytes, and `GIT_DIFF_OPTS` overrides `--unified`. That is fine:
the requirement is that the diff applies and gives the right content, and
that unchanged inputs in an unchanged environment give the same bytes.
`--default-prefix` is newer than git 2.29; the two explicit prefixes are
not.

`rp_artifact_check` hashes the file (`shasum -a 256 < file`, as the
supervisor does elsewhere), not `"$(cat file)"`. A recorded diff of an
earlier version holds exactly the bytes that version hashed, so it still
verifies. `vc_sha256` takes a string and stays as it is for its other
callers.

The clean case must stay byte-identical: an empty file hashes to the value
`vc_sha256 ""` gave, so the envelope, the digest and the id do not move.

### The starting state (FR-4), in the supervisor's own git directory

Pull request 657 gave the supervisor a git directory of its own per packet
(`rt_packet_git_new`, `rt_packet_git`, `rt_packet_list`), made new before
every listing and every revert, with an index read from the base commit.
The starting state fits there: after the index holds the base commit, apply
the recorded diff to the index only and write the tree. Every place that
names the base commit for a comparison then names that tree instead:

- the listing's `diff --cached --numstat`;
- the directories of the rule about rule files (`ls-tree -r -d`);
- the base lines of the rewrite rule (`show <tree>:<path>`);
- every `diff --cached` that writes a hash or a patch
  (`provisional_diff_sha256`, the live hash at reconcile, `prestate.patch`,
  `accepted-N.patch`, the hash after promotion);
- the revert.

`$PKT_BASE` stays the commit: `git worktree add`, `cat-file -e`, the journal
lines and the first check of a fresh checkout (pull request 657's FR-9) use
the commit.

Prototype (a copy outside every worktree; throwaway projects):

```
rt_packet_git "$wt" read-tree "$PKT_BASE"
rt_packet_git "$wt" apply --cached --whitespace=nowarn "$PKT_DIR/$PKT_ART"
tree=$(rt_packet_git "$wt" write-tree)
```

- `apply --cached` touches the index only, so it can run with any directory
  as the working directory, before a worktree exists. That is how the
  starting state is computed "before a packet worktree is created".
- `--whitespace=nowarn` is what makes the content exact under the person's
  `apply.whitespace` (seen with `error` and with `fix`). Leave the other
  `apply` calls (the provisional and the accepted patch) as they are: a test
  of pull request 657 ("a promotion that fails its check") relies on the
  person's setting there.
- The tree object is written into the supervisor's own git directory, which
  is discarded and made new each time, so the tree is computed again each
  time. Before each computation, compare the recorded diff's SHA-256 with
  the `current_diff_sha256` of the packet the run validated (it is in
  `$PKT_JSON`, in memory). A mismatch must reach the caller as "no listing"
  with words that name the recorded diff (FR-4, SC-16). This last point was
  not prototyped; the attack it answers was (a session that appended a
  patch for its own file to the recorded diff was verified by the
  prototype without it).

### The revert and the fresh worktree (FR-5, FR-7)

`reset --hard` takes a commit, and the starting state is a tree. In the
prototype the revert's restore became `read-tree --reset -u <tree>` followed
by the existing `clean -fd`, through the same wrapper. With a fresh index
(no stat data) that rewrites every tracked path and replaces a directory in
a file's place and a file in a directory's place, as `reset --hard` does
(tried: a tracked file replaced by a directory with a file in it, a tracked
directory replaced by a file, a symbolic link added, a mode changed; with
and without a recorded diff). The other way is to keep `reset --hard` and
give the tree a commit of the supervisor's own (`commit-tree`, with the
identity and date given in the environment, since no configuration may be
needed for it). Either is fine; the criteria decide.

Because "put the worktree at the starting state and check it with a listing"
is exactly what the revert function does, it can also fill a fresh
worktree: after `git worktree add` and the first check against the commit,
call it, and refuse (FR-5) when it fails. Then the recorded diff is applied
in one place only, the supervisor's index, and the worktree's content comes
from the same tree the comparison uses. The prototype did this for the
delegate worktree and for the reconciler's copy (worktree at the commit,
then the starting state, then the provisional patch), and dropped the two
`apply` calls of the recorded diff onto a worktree, with the message of the
second.

A worktree found without any `started-N.json` in the packet's run directory
(FR-5): the prototype removed it (`git -C "$WORKTREE" worktree remove
--force`, as the function already does after a failed first check) and
created it anew. Putting it at the starting state through the revert
function and checking it meets FR-5 as well.

Mind the first check of a fresh checkout: it compares with the base commit,
before the recorded diff is in the worktree, so that listing must not use
the starting state.

### What the prototype showed

With these changes in a copy, on macOS:

- `tests/test-routing-delegation.sh` 357 of 357, `tests/test-routing-packet.sh`
  102 of 102, `tests/test-routing-tasks.sh` 160, `tests/test-routing-config.sh`
  379, `tests/test-routing-failover.sh` 260, `tests/test-routing-recovery.sh`
  426, `tests/test-cooldown-supervisor.sh` 182, and the two routing-eval test
  modules (34 tests): no existing assertion had to change.
- SC-8 (binary, deleted, staged new file, untracked), SC-9's budget case,
  SC-10, SC-11 (accepted, accepted with changes, rejected; the accepted
  patch applies in the main worktree), SC-12, SC-13, SC-14, SC-15 and SC-17
  behaved as the spec says. The same scenarios ran in the Linux image as
  root (`--network none`) with the same results.
- A clean packet that the unchanged supervisor verified was reconciled by
  the prototype with the hash the unchanged supervisor had recorded.
- FR-9 (b) is as written: the unchanged supervisor verified a dirty packet
  whose diff ended in the marker, and the prototype's `--reconcile` refused
  it as `packet_digest_mismatch`.

Not prototyped: the check of the recorded diff's hash before each
computation (above); SC-7's submodule fixture; SC-9's two-round rewrite
case (its one-round form was: no `packet_thrash_rewrite`).

## Part B

### The writer (FR-11)

`routing_iteration` writes `result-$attempt_no.json` with `jq -n` near its
end. Add `schema_version:1` to that object, as pull request 657 did for the
two packet writers. Nothing else in the object changes.

### The recovery (FR-12 to FR-15), `rt_startup` and the launch loop

`rt_startup` already applies a recorded decision through `rt_apply_result`,
which is idempotent by attempt id for the state file and for the control
file. With the key in the writer, the rows of FR-12 other than "success"
came out right in the prototype at both ends of the window, on macOS and in
the Linux image.

Two things are missing:

1. **A recorded success.** `rt_startup` returns, and the launch loop starts
   a session. The loop already has the disposition for a clean exit in its
   routed branch (`RT_CLEAN_FALLTHROUGH`). The prototype let `rt_startup`
   remember that it applied a recorded `proceed` (only the ordinary routed
   run reads that; `delegate_run` and `reconcile_run` have their own
   handling), and let the loop, on its first pass, skip the caps,
   `decide_launch` and `routing_iteration` and fall into that disposition.
   With every task checked the run ended "done" with one launch in all.
   Keep the legacy (non-routing) path of the loop as it is.
2. **A recorded policy termination.** Before the check of the closed
   envelope, recognise the supervisor's own policy-termination result by
   its exact shape and end through `terminate "terminated_policy" 6` with
   the reason the uninterrupted run gives. Prototype: exit 6, ledger
   `terminated_policy`, no launch.

The check of the closed envelope itself is not touched, so a result without
the key is refused as today (FR-15; seen in the prototype: exit 5, no state
file, no control file, no checkpoint).

## Test strategy

Tests first. Each criterion marked "fails today" is seen failing against
the unchanged scripts before the scripts change.

- **Packet library**: beside T2.2 of `tests/test-routing-packet.sh`. The
  round trip of SC-2 and SC-3 uses an index of the test's own (a bare
  repository in the test's temporary directory with the fixture's objects as
  alternates, or `git apply --cached` in a second clone), never the
  fixture's own index. The hostile configuration is a file named by
  `GIT_CONFIG_GLOBAL`; each configured program appends a line to a marker
  file and does nothing else.
- **Supervisor, Part A**: beside the scope tests of T4.2 and the reconcile
  tests of T5 in `tests/test-routing-delegation.sh`, with the suite's own
  helpers (`delegate_fixture`, `session`, `sup_del`, `sup_rec`,
  `packet_dir`, `packet_outcome`, `refused`, `forge_packet`). SC-15's
  packet is made from a new one: the recorded diff without its last
  newline, `current_diff_sha256` set to the hash of those bytes, and the
  digest, id and file names derived again, as `forge_packet` does.
- **Supervisor, Part B**: beside the recovery cases of
  `tests/test-routing-failover.sh`, with `sup_run` and the stand-in harness.
  The stop of SC-20 is the stand-in `cat` the spec describes; it sends no
  signal. SC-21 removes the checkpoint of a finished attempt
  (`--max-attempts 1` ends the first run after one attempt where the
  decision would launch another).
- **Both platforms**: nothing in a fixture depends on `chmod` alone; names
  are read NUL-separated where they are compared.

`test.command` runs, at the same time: the delegation suite; the recovery
suite; the failover and configuration suites; the supervisor, packet and
task suites followed by the two routing-eval test modules (they run
`--delegate` and `--reconcile` end to end and read the patches); and, in the
foreground, the document check, the site content step and the pinned
counts. On the unchanged branch it passed in 7 min 43 s on the planning
host, with other work running beside it. The 45-minute driver suite is not
in it: `scripts/auto-build-loop.sh` does not change, does not use packets,
and does not read a file this change touches.

## Risks

- **A text check on the supervisor's source.** `tests/test-routing-config.sh`
  counts exact lines of `scripts/cooldown-supervisor.sh` (the "G/streams",
  "G/codex" and "G/staging" groups and others), and
  `tests/test-routing-delegation.sh` and `tests/test-routing-failover.sh`
  grep it too. Search the suites before rewording a line.
- **The first check of a fresh checkout** must keep comparing with the
  commit (above).
- **`EVAL_*` values across a revert**: the revert function saves its
  caller's `EVAL_VIOLATION`; a new call of it from the creation path must
  not leak a violation into the evaluation that follows.
- **A recorded success under the caps**: the disposition must come before
  the "max attempts" and wall-clock checks (SC-22).
- **Reconcile of an old dirty packet** (FR-9 b) is refused with a message
  that does not name the cause. Accepted, and stated.
- **Linux**: the prototype's scenarios ran there; the suites as changed by
  the build run there only in CI and in the final review.
