#!/usr/bin/env bash

# test-pre-pr-check.sh — scripts/pre-pr-check.sh, the close-keyword audit a
# hand-opened PR runs before `gh pr create` (#408).
#
# The script scans the branch's commit messages, the body file and the
# title for GitHub's nine close-keyword forms and compares every match
# with --closes; `--closes none` declares a PR that closes nothing. A bare
# --base resolves to its remote-tracking ref, so a local base branch behind
# its remote does not put already-merged commits in the audit (#608). These
# assertions drive it against throwaway repositories, so no real branch
# is read.
#
# Run from the repo root:
#   bash tests/test-pre-pr-check.sh

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
CHECK="$REPO_DIR/scripts/pre-pr-check.sh"
COUNTS_FILE="$SCRIPT_DIR/test-counts.env"
# shellcheck source=/dev/null
source "$COUNTS_FILE"
PASS=0
FAIL=0

assert_eq() {
  local name="$1" expected="$2" actual="$3"
  if [[ "$expected" == "$actual" ]]; then
    echo "  PASS: $name"; PASS=$((PASS + 1))
  else
    echo "  FAIL: $name (expected '$expected', got '$actual')"; FAIL=$((FAIL + 1))
  fi
}

assert_contains() {
  local name="$1" haystack="$2" needle="$3"
  if [[ "$haystack" == *"$needle"* ]]; then
    echo "  PASS: $name"; PASS=$((PASS + 1))
  else
    echo "  FAIL: $name (missing '$needle')"; FAIL=$((FAIL + 1))
  fi
}

assert_not_contains() {
  local name="$1" haystack="$2" needle="$3"
  if [[ "$haystack" != *"$needle"* ]]; then
    echo "  PASS: $name"; PASS=$((PASS + 1))
  else
    echo "  FAIL: $name (found '$needle')"; FAIL=$((FAIL + 1))
  fi
}

# A repository with a master branch and a feature branch one commit on.
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
GIT=(git -C "$WORK" -c user.name=t -c user.email=t@example.com)
"${GIT[@]}" init -q
"${GIT[@]}" checkout -q -b master
"${GIT[@]}" commit -q --allow-empty -m "root"
"${GIT[@]}" checkout -q -b feature/x
"${GIT[@]}" commit -q --allow-empty -m "docs: tighten the audit wording"

run_check() {
  # run_check <closes> <title> <body text> → RC, OUTPUT (stdout + stderr)
  local body="$WORK/body.md"
  printf '%s\n' "$3" > "$body"
  RC=0
  OUTPUT=$(cd "$WORK" && bash "$CHECK" --closes "$1" --title "$2" --body-file "$body" --base master 2>&1) || RC=$?
}

echo "=== pre-pr-check: --closes <N> ==="
run_check 5 "feat(x): the thing (Closes #5)" "Closes #5."
assert_eq "an intended close passes" 0 "$RC"
run_check 5 "feat(x): the thing" "Closes #5."
assert_eq "a title without its marker still fails when the PR closes an issue" 1 "$RC"
run_check 5 "feat(x): the thing (Closes #5)" "The body names no close keyword."
assert_eq "#471: a close keyword only in the title fails" 1 "$RC"
assert_contains "...naming the unlinked issue" "$OUTPUT" "#5 has no close keyword in the body"
run_check "5,6" "feat(x): the thing (Closes #5)" "Closes #5."
assert_eq "#471: every --closes number must be linked, not just the first" 1 "$RC"
assert_contains "...naming the one that is missing" "$OUTPUT" "#6 has no close keyword"
run_check "5,abc" "t" "b"
assert_eq "a non-integer --closes is a usage error (exit 2)" 2 "$RC"

echo "=== pre-pr-check: --closes none ==="
run_check none "docs(rules): close-keyword audit for hand-opened PRs" "Adds the audit step to the skill. Leaves #10 open."
assert_eq "a PR that closes nothing passes with --closes none" 0 "$RC"
assert_contains "...and is handed the gh pr create command" "$OUTPUT" "gh pr create"
assert_contains "...with the title accepted without a close marker" "$OUTPUT" "title carries no close marker"

run_check none "docs(rules): audit" "Also Closes #5 by restatement."
assert_eq "a body keyword fails under --closes none" 1 "$RC"
assert_contains "...naming the body match" "$OUTPUT" "[FAIL] body: #5 NOT in --closes (none)"

run_check none "docs(rules): audit (Closes #5)" "Clean body."
assert_eq "a title marker fails under --closes none" 1 "$RC"

"${GIT[@]}" commit -q --allow-empty -m "note: the earlier slice closed #7 by accident"
run_check none "docs(rules): audit" "Clean body."
assert_eq "a past-tense keyword in a commit message fails under --closes none" 1 "$RC"
assert_contains "...naming the commit" "$OUTPUT" "[FAIL] commit"

run_check 7 "fix(x): the earlier slice (Closes #7)" "The commit message carries the keyword."
assert_eq "#471: a close keyword only in a commit message fails (a squash merge drops it)" 1 "$RC"
assert_contains "...with a warning that only a commit message closes it" "$OUTPUT" "#7 is closed only by a commit message"

echo "=== pre-pr-check: --base against a remote ==="
# The repository above has no remote: a bare --base is the local branch.
run_check none "docs(rules): audit" "Clean body."
assert_contains "with no remote, a bare --base audits the local branch" "$OUTPUT" "base: master (local branch"

# A local base branch behind its remote (wiki-studio, 2026-12-17): an earlier
# PR merged on the remote with "(Closes #154)" in its merge commit, the
# feature branch starts from origin/master, and local master was never
# fast-forwarded. Only the feature commit is part of this PR.
#
# ORDER MATTERS: the $CLONE cases below run in sequence and each starts
# from the state the one before it left. Every case marked "[$CLONE: ...]"
# names the state it needs, and "->" what it leaves. Add a new case at the
# end of the sequence, or give it repositories of its own as the fork case
# does; a case inserted between them must leave $CLONE as it found it.
gitc() { git -C "$1" -c user.name=t -c user.email=t@example.com "${@:2}"; }
ORIGIN="$WORK/origin.git"
SEED="$WORK/seed"
CLONE="$WORK/clone"
git init -q --bare "$ORIGIN"
git init -q "$SEED"
gitc "$SEED" checkout -q -b master
gitc "$SEED" commit -q --allow-empty -m "root"
gitc "$SEED" push -q "$ORIGIN" master
git clone -q -b master "$ORIGIN" "$CLONE"
gitc "$SEED" commit -q --allow-empty -m "Merge pull request #9 from o/earlier (Closes #154)"
gitc "$SEED" push -q "$ORIGIN" master
gitc "$CLONE" fetch -q origin
gitc "$CLONE" checkout -q -b feature/y origin/master
gitc "$CLONE" commit -q --allow-empty -m "feat(y): the change"

run_check_in() {
  # run_check_in <dir> <base> <closes> <title> <body text> → RC, OUTPUT
  local body="$WORK/body.md"
  printf '%s\n' "$5" > "$body"
  RC=0
  OUTPUT=$(cd "$1" && bash "$CHECK" --closes "$3" --title "$4" --body-file "$body" --base "$2" 2>&1) || RC=$?
}

# [$CLONE: as built above; master tracks origin/master]
run_check_in "$CLONE" master 5 "feat(y): the change (Closes #5)" "Closes #5."
assert_eq "a local base behind its upstream: a close keyword already on the remote passes" 0 "$RC"
assert_contains "...the audit names the upstream ref it used" "$OUTPUT" "base: origin/master (upstream of master"
assert_contains "...and the range" "$OUTPUT" "range: origin/master..HEAD"
assert_not_contains "...and never reads the merged commit's #154" "$OUTPUT" "#154"

# [$CLONE: as built above] -> leaves master with no upstream.
gitc "$CLONE" branch -q --unset-upstream master
run_check_in "$CLONE" master 5 "feat(y): the change (Closes #5)" "Closes #5."
assert_eq "with no upstream configured, origin/<base> is used" 0 "$RC"
assert_contains "...and named" "$OUTPUT" "base: origin/master (origin"

# [$CLONE: master has no upstream] -> sets a missing one, then unsets it.
gitc "$CLONE" config branch.master.remote origin
gitc "$CLONE" config branch.master.merge refs/heads/gone
run_check_in "$CLONE" master 5 "feat(y): the change (Closes #5)" "Closes #5."
assert_contains "an upstream with no remote-tracking ref falls back to origin/<base>, saying so" "$OUTPUT" "base: origin/master (origin; the upstream of master has no remote-tracking ref here)"
gitc "$CLONE" config --unset branch.master.remote
gitc "$CLONE" config --unset branch.master.merge

# [$CLONE: feature/y has only its own clean commit on origin/master]
run_check_in "$CLONE" origin/master 5 "feat(y): the change (Closes #5)" "Closes #5."
assert_eq "an explicit --base origin/master is accepted" 0 "$RC"
assert_contains "...and the proposed gh pr create names the branch" "$OUTPUT" "--base master "

# [$CLONE: origin present, master has no upstream] -> leaves a stray close keyword on feature/y.
gitc "$CLONE" commit -q --allow-empty -m "docs(y): this also fixes #77"
run_check_in "$CLONE" master 5 "feat(y): the change (Closes #5)" "Closes #5."
assert_eq "a stray close keyword in a PR commit still fails" 1 "$RC"
assert_contains "...naming that issue" "$OUTPUT" "#77 NOT in --closes"

# Only a local branch, behind a remote that is not the default: the local
# branch is the base, and the warning names the remote ref that is ahead.
# [$CLONE: master has no upstream, local master behind origin/master]
#   -> leaves the remote named fork, with no origin.
gitc "$CLONE" remote rename origin fork
run_check_in "$CLONE" master 5 "feat(y): the change (Closes #5)" "Closes #5."
assert_contains "a local-only base behind a known remote ref is used" "$OUTPUT" "base: master (local branch"
assert_contains "...with a warning naming the remote ref" "$OUTPUT" "behind fork/master"

# [$CLONE: the remote is named fork] -> leaves fork/release/1.x at feature/y.
gitc "$CLONE" push -q fork feature/y:release/1.x
run_check_in "$CLONE" fork/release/1.x 5 "feat(y): the change (Closes #5)" "Closes #5."
assert_eq "an explicit remote ref with a slash in the branch passes" 0 "$RC"
assert_contains "...and gh pr create gets the whole branch name" "$OUTPUT" "--base release/1.x "

# [$CLONE: no origin, local master; feature/y exists] -> checks feature/y out again.
gitc "$CLONE" checkout -q --orphan unrelated
gitc "$CLONE" commit -q --allow-empty -m "an unrelated root"
run_check_in "$CLONE" master 5 "feat(y): the change (Closes #5)" "Closes #5."
assert_contains "a base that shares no history with HEAD is warned about" "$OUTPUT" "share no history"
gitc "$CLONE" checkout -q feature/y

# [$CLONE: no branch, tag or origin ref named no-such-branch]
run_check_in "$CLONE" no-such-branch 5 "feat(y): the change (Closes #5)" "Closes #5."
assert_eq "a --base that resolves to nothing is a usage error (exit 2)" 2 "$RC"

echo "=== pre-pr-check: a fork checkout ==="
# Repositories of its own, independent of $CLONE above. origin is the fork
# and upstream is the real repository (PR 615 review, 2026-12-20): upstream
# gains a merged PR whose commit carries "(Closes #154)", the feature branch
# starts from upstream/master, and local master and origin/master (the fork)
# are one commit behind. --base master still resolves to origin/master; the
# audit then reads the merged commit, and a warning names upstream/master.
UPSTREAM="$WORK/upstream.git"
UPSEED="$WORK/upseed"
FORK="$WORK/fork.git"
FORKWORK="$WORK/forkwork"
git init -q --bare "$UPSTREAM"
git init -q "$UPSEED"
gitc "$UPSEED" checkout -q -b master
gitc "$UPSEED" commit -q --allow-empty -m "root"
gitc "$UPSEED" push -q "$UPSTREAM" master
git clone -q --bare "$UPSTREAM" "$FORK"
git clone -q -b master "$FORK" "$FORKWORK"
gitc "$FORKWORK" remote add upstream "$UPSTREAM"
gitc "$UPSEED" commit -q --allow-empty -m "Merge pull request #11 from o/earlier (Closes #154)"
gitc "$UPSEED" push -q "$UPSTREAM" master
gitc "$FORKWORK" fetch -q upstream
gitc "$FORKWORK" checkout -q -b feature/z upstream/master
gitc "$FORKWORK" commit -q --allow-empty -m "feat(z): the change"

run_check_in "$FORKWORK" master 5 "feat(z): the change (Closes #5)" "Closes #5."
assert_eq "a fork's stale origin/<base>: the merged commit is still audited (the rule is unchanged)" 1 "$RC"
assert_contains "...the base is the fork's ref" "$OUTPUT" "base: origin/master (upstream of master"
assert_contains "...with a warning naming the remote ref that is ahead" "$OUTPUT" "[WARN] origin/master is 1 commit(s) behind upstream/master"
assert_contains "...and the --base to pass" "$OUTPUT" "pass --base upstream/master"

run_check_in "$FORKWORK" master "5,154" "feat(z): the change (Closes #5)" "Closes #5. Closes #154."
assert_eq "the warning alone does not fail the check" 0 "$RC"
assert_contains "...and is still printed" "$OUTPUT" "behind upstream/master"

run_check_in "$FORKWORK" upstream/master 5 "feat(z): the change (Closes #5)" "Closes #5."
assert_eq "--base upstream/master passes in a fork checkout" 0 "$RC"
assert_not_contains "...with no warning, since no ref is ahead of it" "$OUTPUT" "[WARN]"

# [$FORKWORK: as built above] -> leaves master with no upstream.
gitc "$FORKWORK" branch -q --unset-upstream master
run_check_in "$FORKWORK" master 5 "feat(z): the change (Closes #5)" "Closes #5."
assert_contains "with no upstream, origin/<base> is used and the warning still names upstream/master" "$OUTPUT" "[WARN] origin/master is 1 commit(s) behind upstream/master"

# [$FORKWORK: master has no upstream] -> leaves other/master with no history
# in common with the rest.
gitc "$FORKWORK" update-ref refs/remotes/other/master "$(gitc "$FORKWORK" commit-tree -m "an unrelated root" "$(gitc "$FORKWORK" mktree </dev/null)")"
run_check_in "$FORKWORK" master 5 "feat(z): the change (Closes #5)" "Closes #5."
assert_not_contains "a remote ref with no history in common is not reported as ahead" "$OUTPUT" "behind other/master"
assert_contains "...while upstream/master, which is ahead, still is" "$OUTPUT" "behind upstream/master"

echo "========================================="
echo "  Results: $PASS passed, $FAIL failed"
echo "========================================="

if [[ "$PASS" -ne "$TEST_PRE_PR_CHECK_EXPECTED_PASS" ]]; then
  echo "  FAIL: assertion-count drift (expected $TEST_PRE_PR_CHECK_EXPECTED_PASS, got $PASS)"
  FAIL=$((FAIL + 1))
fi

if [[ $FAIL -gt 0 ]]; then
  exit 1
fi
exit 0
