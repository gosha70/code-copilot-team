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

# ── Increments: s<N>-plan.md / s<N>-spec.md beside the base ──
# specs/increment-spec-artifacts, FR-8 to FR-14.

# write_inc_plan <dir> <prefix> <frontmatter>: the same shape write_plan gives.
write_inc_plan() {
  local dir="$1" p="$2" frontmatter="$3"
  mkdir -p "$dir"
  {
    echo "---"
    printf '%s\n' "$frontmatter"
    echo "---"
    echo ""
    echo "# Increment plan body"
  } > "$dir/$p-plan.md"
}
write_inc_spec() { mkdir -p "$1"; echo "# Increment spec $2" > "$1/$2-spec.md"; }

INC_FM_ISSUE="feature_id: inc
spec_mode: lightweight
status: draft
origin:
  issue: gosha70/code-copilot-team#631
  origin_claim: |
    User said: add an increment."

# A base that passes on its own with an aligned, high record.
inc_base() {
  write_plan "$1" "feature_id: $(basename "$1")
spec_mode: lightweight
status: draft
origin:
  issue: gosha70/code-copilot-team#9
  origin_claim: |
    User said: build it."
}
# A valid increment s<N> (plan with an issue, and its spec).
inc_valid() { write_inc_plan "$1" "$2" "$INC_FM_ISSUE"; write_inc_spec "$1" "$2"; }
# Set files' mtimes to a fixed time: age <stamp> <file...>.
age() { local stamp="$1"; shift; touch -t "$stamp" "$@"; }

# Run, capture standard error, assert the exit code and a text in it.
INC_ERR=""
expect_exit_msg() {
  local fixture="$1" expected="$2" text="$3" label="$4" got
  INC_ERR="$(CCT_SPECS_DIR="$FIXTURE_ROOT" bash "$SCRIPT" "$fixture" 2>&1 >/dev/null)"
  got=$?
  if [[ "$got" -eq "$expected" ]] && printf '%s\n' "$INC_ERR" | grep -qF -- "$text"; then
    pass "$label (expected $expected, got $got)"
  else
    fail "$label (expected $expected and '$text', got $got: $INC_ERR)"
  fi
}

# 1. Base aligned and high, a valid increment, the record newer than all.
DIR="$FIXTURE_ROOT/inc-ok"
inc_base "$DIR"; inc_valid "$DIR" s2
age 198001010000 "$DIR/plan.md" "$DIR/s2-plan.md" "$DIR/s2-spec.md"
write_alignment "$DIR" "aligned" "high"
expect_exit "inc-ok" 0 "increment: valid s2 with an issue, fresh record → exit 0"

# 2. An increment plan without origin:.
DIR="$FIXTURE_ROOT/inc-no-origin"
inc_base "$DIR"; inc_valid "$DIR" s2
write_inc_plan "$DIR" s2 "feature_id: inc
spec_mode: lightweight
status: draft"
write_alignment "$DIR" "aligned" "high"
expect_exit_msg "inc-no-origin" 5 "inc-no-origin: s2-plan.md is missing an origin: block" \
  "increment: s2-plan.md without origin: → exit 5, names s2-plan.md"

# 3. An increment origin with only origin_claim.
DIR="$FIXTURE_ROOT/inc-claim-only"
inc_base "$DIR"; inc_valid "$DIR" s2
write_inc_plan "$DIR" s2 "feature_id: inc
origin:
  origin_claim: |
    No identifier."
write_alignment "$DIR" "aligned" "high"
expect_exit_msg "inc-claim-only" 5 "s2-plan.md origin: must include at least one of issue, urls, transcripts" \
  "increment: origin with only origin_claim → exit 5"
INC_SECOND="an increment's origin must be the block form with an issue, urls or transcripts; type: internal is not accepted for an increment"
# The second line is printed for an inline origin only (FR-13 of
# specs/review-followups-633-634): expect_second_line <yes|no> <label>.
expect_second_line() {
  local n
  n="$(printf '%s\n' "$INC_ERR" | grep -cxF -- "    $INC_SECOND")"
  if [[ "$1" == "yes" && "$n" -eq 1 ]] || [[ "$1" == "no" && "$n" -eq 0 ]]; then
    pass "$2"
  else
    fail "$2 (second line expected: $1; stderr: $INC_ERR)"
  fi
}
expect_second_line no "increment: a block-form origin with no identifier gets the first line only"

# 4. An increment has no internal exemption, block form and inline form.
DIR="$FIXTURE_ROOT/inc-internal-block"
inc_base "$DIR"; inc_valid "$DIR" s2
write_inc_plan "$DIR" s2 "feature_id: inc
origin:
  type: internal
  reason: \"A refactor.\""
write_alignment "$DIR" "aligned" "high"
expect_exit "inc-internal-block" 5 "increment: type: internal with a reason, block form, no identifier → exit 5"
expect_exit_msg "inc-internal-block" 5 "inc-internal-block: s2-plan.md origin: must include at least one of issue, urls, transcripts" \
  "increment: block-form type: internal → exit 5, the first line"
expect_second_line no "increment: block-form type: internal gets the first line only"
DIR="$FIXTURE_ROOT/inc-internal-inline"
inc_base "$DIR"; inc_valid "$DIR" s2
write_inc_plan "$DIR" s2 "feature_id: inc
origin: { type: internal, reason: \"A refactor.\" }"
write_alignment "$DIR" "aligned" "high"
expect_exit "inc-internal-inline" 5 "increment: type: internal with a reason, inline form → exit 5"
expect_exit_msg "inc-internal-inline" 5 "inc-internal-inline: s2-plan.md origin: must include at least one of issue, urls, transcripts" \
  "increment: inline type: internal → exit 5, the first line as before"
expect_second_line yes "increment: inline type: internal → the second line says why"
DIR="$FIXTURE_ROOT/inc-issue-inline"
inc_base "$DIR"; inc_valid "$DIR" s2
write_inc_plan "$DIR" s2 "feature_id: inc
origin: { issue: 631 }"
write_alignment "$DIR" "aligned" "high"
expect_exit_msg "inc-issue-inline" 5 "inc-issue-inline: s2-plan.md origin: must include at least one of issue, urls, transcripts" \
  "increment: inline origin with an issue → exit 5, the first line as before"
expect_second_line yes "increment: inline origin with an issue → the second line says why"

DIR="$FIXTURE_ROOT/inc-comment-block"
inc_base "$DIR"; inc_valid "$DIR" s2
write_inc_plan "$DIR" s2 "feature_id: inc
origin:   # why
  type: internal"
write_alignment "$DIR" "aligned" "high"
expect_exit_msg "inc-comment-block" 5 "inc-comment-block: s2-plan.md origin: must include at least one of issue, urls, transcripts" \
  "increment: block-form origin with a comment on its line, no identifier → exit 5, the first line"
expect_second_line no "increment: a comment on the origin: line is not the inline form: the first line only"
DIR="$FIXTURE_ROOT/inc-quoted-hash"
inc_base "$DIR"; inc_valid "$DIR" s2
write_inc_plan "$DIR" s2 "feature_id: inc
origin: \"#631\""
write_alignment "$DIR" "aligned" "high"
expect_exit_msg "inc-quoted-hash" 5 "inc-quoted-hash: s2-plan.md origin: must include at least one of issue, urls, transcripts" \
  "increment: a quoted inline value that starts with # → exit 5, the first line"
expect_second_line yes "increment: a quoted inline value that starts with # is no comment: the second line says why"

# 5. An increment spec without its plan.
DIR="$FIXTURE_ROOT/inc-orphan-spec"
inc_base "$DIR"; write_inc_spec "$DIR" s2
write_alignment "$DIR" "aligned" "high"
expect_exit_msg "inc-orphan-spec" 5 "s2-spec.md is present without s2-plan.md" \
  "increment: s2-spec.md without s2-plan.md → exit 5, names both"

# 6. An identifier by urls only, and by transcripts only.
DIR="$FIXTURE_ROOT/inc-urls"
inc_base "$DIR"; inc_valid "$DIR" s2
write_inc_plan "$DIR" s2 "feature_id: inc
origin:
  urls:
    - https://example.invalid/thread"
age 198001010000 "$DIR/plan.md" "$DIR/s2-plan.md" "$DIR/s2-spec.md"
write_alignment "$DIR" "aligned" "high"
expect_exit "inc-urls" 0 "increment: origin with only a urls list → exit 0"
DIR="$FIXTURE_ROOT/inc-transcripts"
inc_base "$DIR"; inc_valid "$DIR" s2
write_inc_plan "$DIR" s2 "feature_id: inc
origin:
  transcripts:
    - specs/inc/origin/t.md"
age 198001010000 "$DIR/plan.md" "$DIR/s2-plan.md" "$DIR/s2-spec.md"
write_alignment "$DIR" "aligned" "high"
expect_exit "inc-transcripts" 0 "increment: origin with only a transcripts list → exit 0"

# 7. The record older than an increment plan, and than an increment spec.
DIR="$FIXTURE_ROOT/inc-stale-plan"
inc_base "$DIR"; inc_valid "$DIR" s2
write_alignment "$DIR" "aligned" "high"
age 198001010000 "$DIR/plan.md" "$DIR/s2-spec.md"
age 199001010000 "$DIR/origin-alignment-2030-01-01-1200.md"
age 200001010000 "$DIR/s2-plan.md"
expect_exit_msg "inc-stale-plan" 4 "inc-stale-plan: alignment record older than s2-plan.md (stale)" \
  "increment: record older than s2-plan.md → exit 4"
if [[ "$(printf '%s\n' "$INC_ERR" | head -1)" == "  ✗ inc-stale-plan: alignment record older than s2-plan.md (stale)" ]]; then
  pass "increment: the stale line is the first of the three"
else
  fail "increment: the stale line is the first of the three (got: $INC_ERR)"
fi
DIR="$FIXTURE_ROOT/inc-stale-spec"
inc_base "$DIR"; inc_valid "$DIR" s2
write_alignment "$DIR" "aligned" "high"
age 198001010000 "$DIR/plan.md" "$DIR/s2-plan.md"
age 199001010000 "$DIR/origin-alignment-2030-01-01-1200.md"
age 200001010000 "$DIR/s2-spec.md"
expect_exit_msg "inc-stale-spec" 4 "alignment record older than s2-spec.md (stale)" \
  "increment: record older than s2-spec.md → exit 4, names s2-spec.md"

# 8. s2-tasks.md is not read.
DIR="$FIXTURE_ROOT/inc-tasks-newer"
inc_base "$DIR"; inc_valid "$DIR" s2
echo "# Tasks" > "$DIR/s2-tasks.md"
write_alignment "$DIR" "aligned" "high"
age 198001010000 "$DIR/plan.md" "$DIR/s2-plan.md" "$DIR/s2-spec.md"
age 199001010000 "$DIR/origin-alignment-2030-01-01-1200.md"
age 200001010000 "$DIR/s2-tasks.md"
expect_exit "inc-tasks-newer" 0 "increment: record older than s2-tasks.md only → exit 0"

# 9. Exit 5 wins over exit 4: no origin and no record.
DIR="$FIXTURE_ROOT/inc-no-origin-no-record"
inc_base "$DIR"; write_inc_spec "$DIR" s2
write_inc_plan "$DIR" s2 "feature_id: inc"
expect_exit "inc-no-origin-no-record" 5 "increment: no origin and no record → exit 5, not 4"

# 10. Names: s2a-plan.md is not an increment, s10-plan.md is.
DIR="$FIXTURE_ROOT/inc-name-s2a"
inc_base "$DIR"
write_inc_plan "$DIR" s2a "feature_id: inc"
write_alignment "$DIR" "aligned" "high"
age 198001010000 "$DIR/plan.md"
age 199001010000 "$DIR/origin-alignment-2030-01-01-1200.md"
expect_exit "inc-name-s2a" 0 "increment: s2a-plan.md without origin, newer than the record → exit 0 (not an increment)"
DIR="$FIXTURE_ROOT/inc-name-s10"
inc_base "$DIR"
write_inc_plan "$DIR" s10 "feature_id: inc"
write_alignment "$DIR" "aligned" "high"
expect_exit_msg "inc-name-s10" 5 "s10-plan.md is missing an origin: block" \
  "increment: s10-plan.md without origin → exit 5"

# 11. Two increments, the second one's spec newer than the record.
DIR="$FIXTURE_ROOT/inc-two-stale"
inc_base "$DIR"; inc_valid "$DIR" s2; inc_valid "$DIR" s3
write_alignment "$DIR" "aligned" "high"
age 198001010000 "$DIR/plan.md" "$DIR/s2-plan.md" "$DIR/s2-spec.md" "$DIR/s3-plan.md"
age 199001010000 "$DIR/origin-alignment-2030-01-01-1200.md"
age 200001010000 "$DIR/s3-spec.md"
expect_exit_msg "inc-two-stale" 4 "alignment record older than s3-spec.md (stale)" \
  "increment: second increment's spec newer than the record → exit 4"

# 12. A partial verdict with a valid increment.
DIR="$FIXTURE_ROOT/inc-partial"
inc_base "$DIR"; inc_valid "$DIR" s2
age 198001010000 "$DIR/plan.md" "$DIR/s2-plan.md" "$DIR/s2-spec.md"
write_alignment "$DIR" "partial" "high"
expect_exit "inc-partial" 2 "increment: partial verdict with a valid increment → exit 2"

# 13. An exempt base with an increment needs a record: inline and block form.
DIR="$FIXTURE_ROOT/inc-exempt-inline-norecord"
write_plan "$DIR" "feature_id: inc-exempt-inline-norecord
spec_mode: lightweight
status: draft
origin: { type: internal, reason: \"Refactor.\" }"
inc_valid "$DIR" s2
expect_exit_msg "inc-exempt-inline-norecord" 4 "plan.md is exempt (type: internal), but its increments are not (s2): they need a record." \
  "increment: exempt base (inline) with an increment, no record → exit 4"
DIR="$FIXTURE_ROOT/inc-exempt-block-norecord"
write_plan "$DIR" "feature_id: inc-exempt-block-norecord
spec_mode: lightweight
status: draft
origin:
  type: internal
  reason: \"Refactor.\""
inc_valid "$DIR" s2
expect_exit_msg "inc-exempt-block-norecord" 4 "plan.md is exempt (type: internal), but its increments are not (s2): they need a record." \
  "increment: exempt base (block) with an increment, no record → exit 4"
# A base that is not exempt gets no such line.
DIR="$FIXTURE_ROOT/inc-norecord"
inc_base "$DIR"; inc_valid "$DIR" s2
expect_exit_msg "inc-norecord" 4 "no origin-alignment-*.md record found" \
  "increment: base with an issue and an increment, no record → exit 4"
if [[ "$INC_ERR" != *"exempt"* ]]; then
  pass "increment: base with an issue, no record → the message does not mention an exemption"
else
  fail "increment: base with an issue, no record → the message does not mention an exemption (got: $INC_ERR)"
fi

# 14. Exempt base, valid increment, a fresh aligned-high record: the verdict
#     decides, not the exemption.
DIR="$FIXTURE_ROOT/inc-exempt-record"
write_plan "$DIR" "feature_id: inc-exempt-record
spec_mode: lightweight
status: draft
origin:
  type: internal
  reason: \"Refactor.\""
inc_valid "$DIR" s2
age 198001010000 "$DIR/plan.md" "$DIR/s2-plan.md" "$DIR/s2-spec.md"
write_alignment "$DIR" "aligned" "high"
INC_OUT="$(CCT_SPECS_DIR="$FIXTURE_ROOT" bash "$SCRIPT" inc-exempt-record 2>&1)"
INC_RC=$?
if [[ "$INC_RC" -eq 0 && "$INC_OUT" == *"aligned, high — gate passes"* && "$INC_OUT" != *"exemption"* ]]; then
  pass "increment: exempt base, valid increment, fresh record → exit 0 with the verdict line"
else
  fail "increment: exempt base, valid increment, fresh record → exit 0 with the verdict line (got $INC_RC: $INC_OUT)"
fi

# 15. Exempt base: its own plan.md is not dated against the record.
DIR="$FIXTURE_ROOT/inc-exempt-base-newer"
write_plan "$DIR" "feature_id: inc-exempt-base-newer
spec_mode: lightweight
status: draft
origin: { type: internal, reason: \"Refactor.\" }"
inc_valid "$DIR" s2
write_alignment "$DIR" "aligned" "high"
age 198001010000 "$DIR/s2-plan.md" "$DIR/s2-spec.md"
age 199001010000 "$DIR/origin-alignment-2030-01-01-1200.md"
age 200001010000 "$DIR/plan.md"
expect_exit "inc-exempt-base-newer" 0 "increment: exempt base newer than the record, increment older → exit 0"

# 15b. Exempt base, inline and block form: the increment is still dated.
for form in inline block; do
  DIR="$FIXTURE_ROOT/inc-exempt-stale-$form"
  if [[ "$form" == "inline" ]]; then
    ORIGIN_FM='origin: { type: internal, reason: "Refactor." }'
  else
    ORIGIN_FM=$'origin:\n  type: internal\n  reason: "Refactor."'
  fi
  write_plan "$DIR" "feature_id: inc-exempt-stale-$form
spec_mode: lightweight
status: draft
$ORIGIN_FM"
  inc_valid "$DIR" s2
  write_alignment "$DIR" "aligned" "high"
  age 198001010000 "$DIR/plan.md" "$DIR/s2-plan.md"
  age 199001010000 "$DIR/origin-alignment-2030-01-01-1200.md"
  age 200001010000 "$DIR/s2-spec.md"
  expect_exit_msg "inc-exempt-stale-$form" 4 "alignment record older than s2-spec.md (stale)" \
    "increment: exempt base ($form), record older than s2-spec.md → exit 4, names s2-spec.md"
done

# 16. Exempt base, an increment without origin.
DIR="$FIXTURE_ROOT/inc-exempt-no-origin"
write_plan "$DIR" "feature_id: inc-exempt-no-origin
spec_mode: lightweight
status: draft
origin: { type: internal, reason: \"Refactor.\" }"
write_inc_spec "$DIR" s2
write_inc_plan "$DIR" s2 "feature_id: inc"
write_alignment "$DIR" "aligned" "high"
expect_exit "inc-exempt-no-origin" 5 "increment: exempt base, increment without origin → exit 5"

# 17. An exempt block-form base without a reason fails as today.
DIR="$FIXTURE_ROOT/inc-exempt-no-reason"
write_plan "$DIR" "feature_id: inc-exempt-no-reason
spec_mode: lightweight
status: draft
origin:
  type: internal"
inc_valid "$DIR" s2
write_alignment "$DIR" "aligned" "high"
expect_exit_msg "inc-exempt-no-reason" 5 "inc-exempt-no-reason: origin: { type: internal } requires a reason field" \
  "increment: exempt base without a reason, valid increment → exit 5 with today's message"

# Commit order (the git fixture above).
git_inc() { inc_valid "$GIT_ROOT/specs/$1" s2; }

# 18. An increment spec amended in a later commit, a newer record mtime: stale.
git_plan git-inc-stale-spec
git_inc git-inc-stale-spec
write_alignment "$GIT_ROOT/specs/git-inc-stale-spec" "aligned" "high"
git_commit "git-inc-stale-spec: base, increment and record"
echo "- FR-2: added later." >> "$GIT_ROOT/specs/git-inc-stale-spec/s2-spec.md"
git_commit "git-inc-stale-spec: amend s2-spec.md"
touch -t 199001010000 "$GIT_ROOT/specs/git-inc-stale-spec/s2-spec.md"
expect_git_exit "git-inc-stale-spec" 4 "tracked: s2-spec.md amended in a later commit, newer record mtime → exit 4 (commit order)"

# 19. The record committed after the increment files, an older mtime: fresh.
git_plan git-inc-fresh
git_inc git-inc-fresh
git_commit "git-inc-fresh: base and increment"
write_alignment "$GIT_ROOT/specs/git-inc-fresh" "aligned" "high"
git_commit "git-inc-fresh: record"
touch -t 199001010000 "$GIT_ROOT/specs/git-inc-fresh/origin-alignment-2030-01-01-1200.md"
expect_git_exit "git-inc-fresh" 0 "tracked: record committed after the increment files, older mtime → exit 0 (commit order)"

# 20. The increment plan amended with a fresh record in one commit.
git_plan git-inc-same
git_inc git-inc-same
git_commit "git-inc-same: base and increment"
printf '\nAmended.\n' >> "$GIT_ROOT/specs/git-inc-same/s2-plan.md"
write_alignment "$GIT_ROOT/specs/git-inc-same" "aligned" "high"
git_commit "git-inc-same: amended s2-plan.md and its record"
touch -t 199001010000 "$GIT_ROOT/specs/git-inc-same/origin-alignment-2030-01-01-1200.md"
expect_git_exit "git-inc-same" 0 "tracked: s2-plan.md and record in one commit, older record mtime → exit 0"

# 21. An uncommitted edit to a tracked s2-plan.md after the record: stale.
git_plan git-inc-dirty
git_inc git-inc-dirty
write_alignment "$GIT_ROOT/specs/git-inc-dirty" "aligned" "high"
git_commit "git-inc-dirty: base, increment and record"
touch -t 199001010000 "$GIT_ROOT/specs/git-inc-dirty/origin-alignment-2030-01-01-1200.md"
printf '\nEdited, not committed.\n' >> "$GIT_ROOT/specs/git-inc-dirty/s2-plan.md"
expect_git_exit "git-inc-dirty" 4 "tracked: uncommitted s2-plan.md edit after the record → exit 4 (mtime fallback)"
git -C "$GIT_ROOT" checkout -q -- specs/git-inc-dirty/s2-plan.md

# ── Summary ──────────────────────────────────────────────────
echo ""
echo "========================================="
printf "  Results: %d passed, %d failed\n" "$TOTAL_PASS" "$TOTAL_FAIL"
echo "========================================="

if [[ $TOTAL_FAIL -gt 0 ]]; then
  exit 1
fi
exit 0
