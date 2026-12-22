#!/usr/bin/env bash
# test-origin-alignment.sh — exercise scripts/check-origin-alignment.sh
# across all six exit codes against isolated fixture spec trees.
#
# Uses CCT_SPECS_DIR env var to point the script at a temp dir.

set -uo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
SCRIPT="$REPO_DIR/scripts/check-origin-alignment.sh"

if [[ ! -x "$SCRIPT" ]]; then
  echo "FAIL: $SCRIPT not executable"
  exit 1
fi

TOTAL_PASS=0
TOTAL_FAIL=0

pass() { echo "  [PASS] $1"; TOTAL_PASS=$((TOTAL_PASS + 1)); }
fail() { echo "  [FAIL] $1"; TOTAL_FAIL=$((TOTAL_FAIL + 1)); }

# Run the script against a fixture, assert the expected exit code.
expect_exit() {
  local fixture="$1" expected="$2" label="$3"
  CCT_SPECS_DIR="$FIXTURE_ROOT" bash "$SCRIPT" "$fixture" >/dev/null 2>&1
  local got=$?
  if [[ "$got" -eq "$expected" ]]; then
    pass "$label (expected $expected, got $got)"
  else
    fail "$label (expected $expected, got $got)"
  fi
}

# Build a plan.md with given frontmatter content.
write_plan() {
  local dir="$1" frontmatter="$2"
  mkdir -p "$dir"
  {
    echo "---"
    printf '%s\n' "$frontmatter"
    echo "---"
    echo ""
    echo "# Plan body"
  } > "$dir/plan.md"
}

# Build an alignment record with the given verdict and confidence.
write_alignment() {
  local dir="$1" verdict="$2" confidence="$3" stamp="${4:-2030-01-01-1200}"
  cat > "$dir/origin-alignment-$stamp.md" <<EOF
# Origin alignment check

Verdict: $verdict
Confidence: $confidence
EOF
}

# Set up isolated fixture root.
FIXTURE_ROOT="$(mktemp -d -t origin-align-tests.XXXXXX)"
trap 'rm -rf "$FIXTURE_ROOT"' EXIT

echo "=== Origin alignment script: exit codes ==="
echo "FIXTURE_ROOT=$FIXTURE_ROOT"

# ── Exit 0: aligned, high ────────────────────────────────────
DIR="$FIXTURE_ROOT/fix-aligned-high"
write_plan "$DIR" "feature_id: fix-aligned-high
spec_mode: lightweight
status: draft
origin:
  issue: gosha70/code-copilot-team#1
  origin_claim: |
    User said: build it."
write_alignment "$DIR" "aligned" "high"
expect_exit "fix-aligned-high" 0 "aligned, high → exit 0"

# ── Exit 1: aligned, medium ──────────────────────────────────
DIR="$FIXTURE_ROOT/fix-aligned-medium"
write_plan "$DIR" "feature_id: fix-aligned-medium
spec_mode: lightweight
status: draft
origin:
  issue: gosha70/code-copilot-team#2
  origin_claim: |
    User said: build it."
write_alignment "$DIR" "aligned" "medium"
expect_exit "fix-aligned-medium" 1 "aligned, medium → exit 1"

# ── Exit 1: aligned, low ─────────────────────────────────────
DIR="$FIXTURE_ROOT/fix-aligned-low"
write_plan "$DIR" "feature_id: fix-aligned-low
spec_mode: lightweight
status: draft
origin:
  issue: gosha70/code-copilot-team#3
  origin_claim: |
    User said: build it."
write_alignment "$DIR" "aligned" "low"
expect_exit "fix-aligned-low" 1 "aligned, low → exit 1"

# ── Exit 2: partial ──────────────────────────────────────────
DIR="$FIXTURE_ROOT/fix-partial"
write_plan "$DIR" "feature_id: fix-partial
spec_mode: lightweight
status: draft
origin:
  issue: gosha70/code-copilot-team#4
  origin_claim: |
    User said: build it."
write_alignment "$DIR" "partial" "high"
expect_exit "fix-partial" 2 "partial → exit 2"

# ── Exit 3: derailed ─────────────────────────────────────────
DIR="$FIXTURE_ROOT/fix-derailed"
write_plan "$DIR" "feature_id: fix-derailed
spec_mode: lightweight
status: draft
origin:
  issue: gosha70/code-copilot-team#5
  origin_claim: |
    User said: build it."
write_alignment "$DIR" "derailed" "high"
expect_exit "fix-derailed" 3 "derailed → exit 3"

# ── Exit 1: derailed + fresh origin-divergence.md (option C) ─
DIR="$FIXTURE_ROOT/fix-derailed-with-divergence"
write_plan "$DIR" "feature_id: fix-derailed-with-divergence
spec_mode: lightweight
status: draft
origin:
  issue: gosha70/code-copilot-team#5
  origin_claim: |
    User said: build it."
write_alignment "$DIR" "derailed" "high"
# Divergence file written AFTER the alignment record (option C committed).
sleep 1
echo "User accepted this divergence on 2026-05-06." > "$DIR/origin-divergence.md"
expect_exit "fix-derailed-with-divergence" 1 "derailed + fresh origin-divergence.md → exit 1 (option C unblock)"

# ── Exit 1: partial + fresh origin-divergence.md (option C) ──
DIR="$FIXTURE_ROOT/fix-partial-with-divergence"
write_plan "$DIR" "feature_id: fix-partial-with-divergence
spec_mode: lightweight
status: draft
origin:
  issue: gosha70/code-copilot-team#5
  origin_claim: |
    User said: build it."
write_alignment "$DIR" "partial" "high"
sleep 1
echo "Partial scope acknowledged." > "$DIR/origin-divergence.md"
expect_exit "fix-partial-with-divergence" 1 "partial + fresh origin-divergence.md → exit 1 (option C unblock)"

# ── Exit 3: derailed + STALE origin-divergence.md (older than record) ─
DIR="$FIXTURE_ROOT/fix-derailed-stale-divergence"
write_plan "$DIR" "feature_id: fix-derailed-stale-divergence
spec_mode: lightweight
status: draft
origin:
  issue: gosha70/code-copilot-team#5
  origin_claim: |
    User said: build it."
# Divergence written FIRST, alignment record AFTER → divergence is stale.
echo "Old divergence note." > "$DIR/origin-divergence.md"
touch -t 199001010000 "$DIR/origin-divergence.md"
write_alignment "$DIR" "derailed" "high"
expect_exit "fix-derailed-stale-divergence" 3 "derailed + stale origin-divergence.md → exit 3 (no unblock)"

# ── Exit 4: no alignment record ──────────────────────────────
DIR="$FIXTURE_ROOT/fix-no-record"
write_plan "$DIR" "feature_id: fix-no-record
spec_mode: lightweight
status: draft
origin:
  issue: gosha70/code-copilot-team#6
  origin_claim: |
    User said: build it."
expect_exit "fix-no-record" 4 "no alignment record → exit 4"

# ── Exit 4: stale alignment record ───────────────────────────
DIR="$FIXTURE_ROOT/fix-stale"
write_plan "$DIR" "feature_id: fix-stale
spec_mode: lightweight
status: draft
origin:
  issue: gosha70/code-copilot-team#7
  origin_claim: |
    User said: build it."
write_alignment "$DIR" "aligned" "high" "1990-01-01-0000"
# Force the alignment record's mtime to be earlier than plan.md's.
touch -t 199001010000 "$DIR/origin-alignment-1990-01-01-0000.md"
touch "$DIR/plan.md"
expect_exit "fix-stale" 4 "stale alignment record (older than plan.md) → exit 4"

# ── Tracked and unmodified files: git commit order, not mtimes ─
# A checkout, a `git switch` or a fresh clone sets every mtime to the time
# of the write, so mtimes said "stale" in one checkout and "passes" in a
# clone of the same commit. When the record and the spec files are tracked
# and unmodified, the commits that last touched them decide.
GIT_ROOT="$(mktemp -d -t origin-align-git.XXXXXX)"
trap 'rm -rf "$FIXTURE_ROOT" "$GIT_ROOT"' EXIT
git -C "$GIT_ROOT" init -q
git -C "$GIT_ROOT" config user.email "test@test.local"
git -C "$GIT_ROOT" config user.name "Test"
git_commit() { git -C "$GIT_ROOT" add -A && git -C "$GIT_ROOT" commit -q -m "$1"; }
expect_git_exit() {
  local fixture="$1" expected="$2" label="$3"
  CCT_SPECS_DIR="$GIT_ROOT/specs" bash "$SCRIPT" "$fixture" >/dev/null 2>&1
  local got=$?
  if [[ "$got" -eq "$expected" ]]; then
    pass "$label (expected $expected, got $got)"
  else
    fail "$label (expected $expected, got $got)"
  fi
}
git_plan() {
  write_plan "$GIT_ROOT/specs/$1" "feature_id: $1
spec_mode: lightweight
status: draft
origin:
  issue: gosha70/code-copilot-team#8
  origin_claim: |
    User said: build it."
}

# Record committed after the plan, but its mtime is older (a checkout wrote
# the plan last): the commits say fresh.
git_plan git-fresh
git_commit "git-fresh: plan"
write_alignment "$GIT_ROOT/specs/git-fresh" "aligned" "high"
git_commit "git-fresh: record"
touch -t 199001010000 "$GIT_ROOT/specs/git-fresh/origin-alignment-2030-01-01-1200.md"
expect_git_exit "git-fresh" 0 "tracked: record committed after plan.md, older mtime → exit 0 (commit order)"

# Plan amended in a later commit, but the record's mtime is newer (a fresh
# clone wrote it last): the commits say stale.
git_plan git-stale
write_alignment "$GIT_ROOT/specs/git-stale" "aligned" "high"
git_commit "git-stale: plan and record"
printf '\nAmended at a milestone pause.\n' >> "$GIT_ROOT/specs/git-stale/plan.md"
git_commit "git-stale: amend the plan"
touch -t 199001010000 "$GIT_ROOT/specs/git-stale/plan.md"
expect_git_exit "git-stale" 4 "tracked: plan.md amended in a later commit, newer record mtime → exit 4 (commit order)"

# spec.md amended in a later commit is stale the same way.
git_plan git-stale-spec
echo "# Spec" > "$GIT_ROOT/specs/git-stale-spec/spec.md"
write_alignment "$GIT_ROOT/specs/git-stale-spec" "aligned" "high"
git_commit "git-stale-spec: plan, spec and record"
echo "- FR-9: added at the pause." >> "$GIT_ROOT/specs/git-stale-spec/spec.md"
git_commit "git-stale-spec: amend the spec"
touch -t 199001010000 "$GIT_ROOT/specs/git-stale-spec/spec.md"
expect_git_exit "git-stale-spec" 4 "tracked: spec.md amended in a later commit → exit 4 (commit order)"

# Plan amendment and fresh record in ONE commit: the record was written
# for that plan, whatever the mtimes say.
git_plan git-same
git_commit "git-same: plan"
printf '\nAmended.\n' >> "$GIT_ROOT/specs/git-same/plan.md"
write_alignment "$GIT_ROOT/specs/git-same" "aligned" "high"
git_commit "git-same: amended plan and its record"
touch -t 199001010000 "$GIT_ROOT/specs/git-same/origin-alignment-2030-01-01-1200.md"
expect_git_exit "git-same" 0 "tracked: plan.md and record in one commit, older record mtime → exit 0"

# An uncommitted edit to a tracked plan is newer than any commit: mtimes
# decide, and the edit makes the record stale.
git_plan git-dirty
write_alignment "$GIT_ROOT/specs/git-dirty" "aligned" "high"
git_commit "git-dirty: plan and record"
touch -t 199001010000 "$GIT_ROOT/specs/git-dirty/origin-alignment-2030-01-01-1200.md"
printf '\nEdited, not committed.\n' >> "$GIT_ROOT/specs/git-dirty/plan.md"
expect_git_exit "git-dirty" 4 "tracked: uncommitted plan.md edit after the record → exit 4 (mtime fallback)"
git -C "$GIT_ROOT" checkout -q -- specs/git-dirty/plan.md

# A fresh record not yet committed, over a committed plan: mtimes decide.
git_plan git-untracked
git_commit "git-untracked: plan"
touch -t 199001010000 "$GIT_ROOT/specs/git-untracked/plan.md"
write_alignment "$GIT_ROOT/specs/git-untracked" "aligned" "high"
expect_git_exit "git-untracked" 0 "untracked fresh record over a committed plan.md → exit 0 (mtime fallback)"
git_commit "git-untracked: record"

# A divergence note committed after the derailed record unblocks it, though
# a checkout left its mtime older.
git_plan git-divergence
write_alignment "$GIT_ROOT/specs/git-divergence" "derailed" "high"
git_commit "git-divergence: plan and record"
echo "User accepted this divergence." > "$GIT_ROOT/specs/git-divergence/origin-divergence.md"
git_commit "git-divergence: the divergence note"
touch -t 199001010000 "$GIT_ROOT/specs/git-divergence/origin-divergence.md"
expect_git_exit "git-divergence" 1 "tracked: origin-divergence.md committed after the record, older mtime → exit 1"

# ...and one committed before the record stays stale, though its mtime is newer.
git_plan git-old-divergence
echo "An earlier note." > "$GIT_ROOT/specs/git-old-divergence/origin-divergence.md"
git_commit "git-old-divergence: plan and an old divergence note"
write_alignment "$GIT_ROOT/specs/git-old-divergence" "derailed" "high"
git_commit "git-old-divergence: a newer derailed record"
touch -t 199001010000 "$GIT_ROOT/specs/git-old-divergence/origin-alignment-2030-01-01-1200.md"
expect_git_exit "git-old-divergence" 3 "tracked: origin-divergence.md committed before the record, newer mtime → exit 3"

# ── Exit 5: missing origin ───────────────────────────────────
DIR="$FIXTURE_ROOT/fix-missing-origin"
write_plan "$DIR" "feature_id: fix-missing-origin
spec_mode: lightweight
status: draft"
expect_exit "fix-missing-origin" 5 "missing origin block → exit 5"

# ── Exit 0: origin: { type: internal } ───────────────────────
DIR="$FIXTURE_ROOT/fix-internal"
write_plan "$DIR" "feature_id: fix-internal
spec_mode: lightweight
status: draft
origin:
  type: internal
  reason: \"Pure framework refactor.\""
expect_exit "fix-internal" 0 "origin: { type: internal } → exit 0"

# ── Exit 5: origin: { type: internal } without reason ────────
DIR="$FIXTURE_ROOT/fix-internal-no-reason"
write_plan "$DIR" "feature_id: fix-internal-no-reason
spec_mode: lightweight
status: draft
origin:
  type: internal"
expect_exit "fix-internal-no-reason" 5 "origin: { type: internal } missing reason → exit 5"

# ── Exit 5: origin: { type: unrecoverable } ──────────────────
DIR="$FIXTURE_ROOT/fix-unrecoverable"
write_plan "$DIR" "feature_id: fix-unrecoverable
spec_mode: lightweight
status: draft
origin:
  type: unrecoverable
  note: \"Lost to time.\""
expect_exit "fix-unrecoverable" 5 "origin: { type: unrecoverable } → exit 5"

# ── Exit 5: origin block with no identifier ──────────────────
DIR="$FIXTURE_ROOT/fix-empty-origin"
write_plan "$DIR" "feature_id: fix-empty-origin
spec_mode: lightweight
status: draft
origin:
  origin_claim: |
    A claim with no source identifier."
expect_exit "fix-empty-origin" 5 "origin: with only origin_claim → exit 5"

# ── Exit 5: feature dir not found ────────────────────────────
expect_exit "nonexistent-feature-id-xyz" 5 "missing feature dir → exit 5"

# ── --help works ─────────────────────────────────────────────
CCT_SPECS_DIR="$FIXTURE_ROOT" bash "$SCRIPT" --help >/dev/null 2>&1
HELP_EXIT=$?
if [[ "$HELP_EXIT" -eq 0 ]]; then
  pass "--help → exit 0"
else
  fail "--help → exit 0 (got $HELP_EXIT)"
fi

# ── No arguments → usage + exit 5 ────────────────────────────
CCT_SPECS_DIR="$FIXTURE_ROOT" bash "$SCRIPT" >/dev/null 2>&1
NOARG_EXIT=$?
if [[ "$NOARG_EXIT" -eq 5 ]]; then
  pass "no args → exit 5"
else
  fail "no args → exit 5 (got $NOARG_EXIT)"
fi

# ── Summary ──────────────────────────────────────────────────
echo ""
echo "========================================="
printf "  Results: %d passed, %d failed\n" "$TOTAL_PASS" "$TOTAL_FAIL"
echo "========================================="

if [[ $TOTAL_FAIL -gt 0 ]]; then
  exit 1
fi
exit 0
