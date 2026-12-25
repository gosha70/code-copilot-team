#!/usr/bin/env bash
# check-origin-alignment.sh — verify a feature's origin-alignment gate.
#
# Reads:    specs/<feature-id>/plan.md frontmatter for the origin: block
# Reads:    specs/<feature-id>/s<N>-plan.md frontmatter for each increment's
#           origin: block, and s<N>-plan.md / s<N>-spec.md for staleness
#           (s<N> is a lower-case s followed by digits only: s2, s10)
# Reads:    specs/<feature-id>/origin-alignment-*.md for the latest verdict
#
# Exit codes:
#   0 — aligned, high (proceed clean)
#   1 — aligned, medium/low (proceed with warning)
#       OR partial/derailed with a fresh committed origin-divergence.md
#       (the user has documented the deviation deliberately — option C
#       from the skill body's three-resolution escalation)
#   2 — partial (escalate to user)
#   3 — derailed (escalate to user)
#   4 — missing or stale alignment record
#   5 — origin frontmatter missing or malformed
#
# When exit ≥ 2, the caller (slash command, agent, /phase-complete) must
# surface the three-resolution escalation prompt to the user. See
# shared/skills/origin-confirmation/SKILL.md for the contract.
#
# Bash 3.2 compatible (works with macOS default bash).
#
# Usage: check-origin-alignment.sh <feature-id>

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# CCT_SPECS_DIR overrides the default specs/ root (used by the test
# harness to point at isolated fixture trees). Defaults to $REPO_DIR/specs.
SPECS_DIR="${CCT_SPECS_DIR:-$REPO_DIR/specs}"

usage() {
  cat <<'USAGE'
Usage: check-origin-alignment.sh <feature-id>

Validates that the feature's plan.md carries an origin: block and that
the latest origin-alignment-*.md record is fresh and indicates an
acceptable verdict. Increment files beside the base (s<N>-plan.md and
s<N>-spec.md, s<N> being a lower-case s followed by digits only) are read
too: each increment plan needs its own origin: block, and one record
covers the base and every increment.

Exit codes:
  0 — aligned, high (proceed clean)
  1 — aligned, medium/low (proceed with warning) — also returned when
      a fresh origin-divergence.md is present (option C, deliberate
      divergence acknowledged by the user)
  2 — partial (escalate to user)
  3 — derailed (escalate to user)
  4 — missing or stale alignment record (stale: older than plan.md,
      spec.md, or an increment's s<N>-plan.md or s<N>-spec.md)
  5 — origin frontmatter missing or malformed, in plan.md or in an
      increment's s<N>-plan.md (or an s<N>-spec.md without its plan)

When exit ≥ 2, the caller must surface the three-resolution escalation
prompt to the user (rescope / restart / document-divergence). See
shared/skills/origin-confirmation/SKILL.md for the full contract.
USAGE
}

if [[ $# -eq 0 ]]; then
  usage
  exit 5
fi

case "${1:-}" in
  -h|--help)
    usage
    exit 0
    ;;
esac

FEATURE_ID="$1"

# Resolve the spec directory.
if [[ -d "$SPECS_DIR/$FEATURE_ID" ]]; then
  SPEC_DIR="$SPECS_DIR/$FEATURE_ID"
elif [[ -d "$SPECS_DIR/pitches/$FEATURE_ID" ]]; then
  SPEC_DIR="$SPECS_DIR/pitches/$FEATURE_ID"
else
  echo "  ✗ specs/$FEATURE_ID/ or specs/pitches/$FEATURE_ID/ not found" >&2
  exit 5
fi

PLAN="$SPEC_DIR/plan.md"
SPEC="$SPEC_DIR/spec.md"

if [[ ! -f "$PLAN" ]]; then
  echo "  ✗ $FEATURE_ID: plan.md not found at $PLAN" >&2
  exit 5
fi

# ── Frontmatter helpers ──────────────────────────────────────

# Print frontmatter body (between the first two --- lines).
extract_frontmatter() {
  awk 'BEGIN{n=0} /^---[[:space:]]*$/{n++; if(n==1){infm=1; next} if(n==2){exit}} infm{print}' "$1"
}

# Print the body of a top-level YAML block (keys nested under a top-level key).
# Continues until the next non-indented top-level key or EOF.
fm_block_body() {
  local file="$1" key="$2"
  extract_frontmatter "$file" | awk -v k="$key" '
    !inblock && $0 ~ "^"k":[[:space:]]*$" { inblock=1; next }
    inblock && /^[A-Za-z_]/ { exit }
    inblock { print }
  '
}

# Print a top-level scalar field value (e.g., "feature_id: foo").
fm_top_field() {
  local file="$1" key="$2"
  extract_frontmatter "$file" | awk -v k="$key" '
    $0 ~ "^"k":[[:space:]]+[^[:space:]]" {
      sub("^"k":[[:space:]]*", "")
      gsub(/^"|"$/, "")
      gsub(/^\047|\047$/, "")
      print
      exit
    }
  '
}

# Print a sub-field value from inside a top-level block.
# Example: fm_sub_field plan.md origin issue
fm_sub_field() {
  local file="$1" parent="$2" key="$3"
  fm_block_body "$file" "$parent" | awk -v k="$key" '
    $0 ~ "^[[:space:]]+"k":[[:space:]]+[^[:space:]]" {
      sub("^[[:space:]]+"k":[[:space:]]*", "")
      gsub(/^"|"$/, "")
      gsub(/^\047|\047$/, "")
      print
      exit
    }
  '
}

# True (exit 0) if a sub-list under a top-level block has at least one entry.
fm_sub_list_nonempty() {
  local file="$1" parent="$2" key="$3"
  fm_block_body "$file" "$parent" | awk -v k="$key" '
    $0 ~ "^[[:space:]]+"k":[[:space:]]*$" { in_list=1; next }
    in_list && $0 ~ "^[[:space:]]+-[[:space:]]+" { found=1; exit }
    in_list && $0 ~ "^[[:space:]]+[A-Za-z_]" && !($0 ~ "^[[:space:]]+-") { in_list=0 }
    END { exit found ? 0 : 1 }
  '
}

# Cross-platform mtime in epoch seconds.
file_mtime() {
  if stat -f '%m' "$1" >/dev/null 2>&1; then
    stat -f '%m' "$1"
  else
    stat -c '%Y' "$1"
  fi
}

# The commit that last touched <file>, when the file is tracked and has no
# staged or unstaged change against HEAD; nonzero otherwise (untracked,
# modified, not in a repository).
clean_file_commit() {
  local dir base
  dir="$(dirname "$1")"; base="$(basename "$1")"
  git -C "$dir" ls-files --error-unmatch -- "$base" >/dev/null 2>&1 || return 1
  git -C "$dir" diff --quiet HEAD -- "$base" >/dev/null 2>&1 || return 1
  git -C "$dir" log -1 --format=%H -- "$base" 2>/dev/null
}

# True (exit 0) if <a> is older than <b>. Two files that are both tracked
# and unmodified are ordered by the commits that last touched them: a
# checkout, a `git switch` or a fresh clone rewrites mtimes, so the same
# commit read "stale" in one checkout and "passes" in another. One commit
# touching both is not older. An uncommitted edit is newer than any commit,
# so as soon as either file is untracked or modified, mtimes decide.
is_older() {
  local a="$1" b="$2" ca cb dir
  if ca="$(clean_file_commit "$a")" && [[ -n "$ca" ]] \
     && cb="$(clean_file_commit "$b")" && [[ -n "$cb" ]]; then
    [[ "$ca" == "$cb" ]] && return 1
    dir="$(dirname "$a")"
    git -C "$dir" merge-base --is-ancestor "$ca" "$cb" 2>/dev/null && return 0
    git -C "$dir" merge-base --is-ancestor "$cb" "$ca" 2>/dev/null && return 1
    # Neither is an ancestor of the other (merged branches): commit times.
    # Equal times are not older, the same tie rule as mtimes below.
    [[ "$(git -C "$dir" log -1 --format=%ct "$ca" 2>/dev/null || echo 0)" \
       -lt "$(git -C "$dir" log -1 --format=%ct "$cb" 2>/dev/null || echo 0)" ]]
    return
  fi
  [[ "$(file_mtime "$a" 2>/dev/null || echo 0)" -lt "$(file_mtime "$b" 2>/dev/null || echo 0)" ]]
}

# ── Increments ───────────────────────────────────────────────
# The distinct prefixes of the regular files named <prefix>-plan.md or
# <prefix>-spec.md, where <prefix> is s plus digits only (the glob also
# gives s2a-plan.md; the pattern test drops it). A space-separated string,
# not an array: "${arr[@]}" of an empty array ends a Bash 3.2 script under
# set -u.
# The same prefix rule is tested by increment_prefixes in
# scripts/validate-spec.sh and by spec_files_owned in
# scripts/auto-build-loop.sh; the "Increment Artifacts" section of
# shared/skills/spec-workflow/SKILL.md states it. The "#629" section of
# tests/test-auto-build-loop.sh checks the driver against this script.

INCREMENTS=""
for f in "$SPEC_DIR"/s[0-9]*-plan.md "$SPEC_DIR"/s[0-9]*-spec.md; do
  [[ -f "$f" ]] || continue
  name="${f##*/}"
  case "$name" in
    *-plan.md) prefix="${name%-plan.md}" ;;
    *) prefix="${name%-spec.md}" ;;
  esac
  [[ "$prefix" =~ ^s[0-9]+$ ]] || continue
  case " $INCREMENTS " in *" $prefix "*) continue ;; esac
  INCREMENTS="${INCREMENTS:+$INCREMENTS }$prefix"
done

# 1 when the base origin is the internal exemption AND increments exist. The
# script then does not exit at the exemption but runs on to the end:
#   - skipped for the base: the identifier check and the staleness checks of
#     plan.md and spec.md;
#   - still applied: each increment's origin check, the record lookup (exit 4
#     without one), the staleness checks of the increment files, and the
#     record's verdict, which decides the exit code.
BASE_EXEMPT=0

# ── Validate origin block ────────────────────────────────────

ORIGIN_BODY="$(fm_block_body "$PLAN" "origin")"

if [[ -z "$ORIGIN_BODY" ]]; then
  # Try inline form: origin: { type: internal, reason: "..." }
  ORIGIN_INLINE="$(fm_top_field "$PLAN" "origin")"
  if [[ -z "$ORIGIN_INLINE" ]]; then
    echo "  ✗ $FEATURE_ID: origin: missing from plan.md frontmatter" >&2
    exit 5
  fi
  case "$ORIGIN_INLINE" in
    *"type: internal"*|*"type:internal"*)
      if [[ -z "$INCREMENTS" ]]; then
        echo "  ✓ $FEATURE_ID: origin: { type: internal } — gate passes by exemption"
        exit 0
      fi
      BASE_EXEMPT=1   # no exit: the increments and the record decide below
      ;;
    *"type: unrecoverable"*|*"type:unrecoverable"*)
      echo "  ✗ $FEATURE_ID: origin: { type: unrecoverable } — origin not recoverable" >&2
      exit 5
      ;;
    *)
      echo "  ✗ $FEATURE_ID: origin: '$ORIGIN_INLINE' is not a recognized inline form" >&2
      exit 5
      ;;
  esac
fi

ORIGIN_TYPE="$(fm_sub_field "$PLAN" "origin" "type")"
if [[ "$ORIGIN_TYPE" == "internal" ]]; then
  REASON="$(fm_sub_field "$PLAN" "origin" "reason")"
  if [[ -z "$REASON" ]]; then
    echo "  ✗ $FEATURE_ID: origin: { type: internal } requires a reason field" >&2
    exit 5
  fi
  if [[ -z "$INCREMENTS" ]]; then
    echo "  ✓ $FEATURE_ID: origin: { type: internal, reason: \"$REASON\" } — gate passes by exemption"
    exit 0
  fi
  BASE_EXEMPT=1   # no exit: the increments and the record decide below
fi
if [[ "$ORIGIN_TYPE" == "unrecoverable" ]]; then
  NOTE="$(fm_sub_field "$PLAN" "origin" "note")"
  echo "  ✗ $FEATURE_ID: origin: { type: unrecoverable, note: \"$NOTE\" } — origin not recoverable" >&2
  exit 5
fi

# Must have at least one identifier: issue | urls | transcripts. An exempt
# base (BASE_EXEMPT) needs none.
ORIGIN_ISSUE="$(fm_sub_field "$PLAN" "origin" "issue")"
HAS_URLS=0
HAS_TRANSCRIPTS=0
fm_sub_list_nonempty "$PLAN" "origin" "urls" && HAS_URLS=1
fm_sub_list_nonempty "$PLAN" "origin" "transcripts" && HAS_TRANSCRIPTS=1

if [[ "$BASE_EXEMPT" -eq 0 && -z "$ORIGIN_ISSUE" && "$HAS_URLS" -eq 0 && "$HAS_TRANSCRIPTS" -eq 0 ]]; then
  echo "  ✗ $FEATURE_ID: origin: must include at least one of issue, urls, transcripts" >&2
  exit 5
fi

# ── Validate each increment's origin ─────────────────────────
# Every increment, before the record is looked for, so exit 5 wins over
# exit 4. An increment has no exemption: type: internal / unrecoverable are
# not read for it, and the identifiers are read from the block form only.

# shellcheck disable=SC2086  # prefixes are s plus digits, no spaces or globs
for P in $INCREMENTS; do
  INC_PLAN="$SPEC_DIR/$P-plan.md"
  if [[ ! -f "$INC_PLAN" ]]; then
    echo "  ✗ $FEATURE_ID: $P-spec.md is present without $P-plan.md" >&2
    exit 5
  fi
  if [[ -z "$(fm_block_body "$INC_PLAN" "origin")" && -z "$(fm_top_field "$INC_PLAN" "origin")" ]]; then
    echo "  ✗ $FEATURE_ID: $P-plan.md is missing an origin: block" >&2
    exit 5
  fi
  if [[ -z "$(fm_sub_field "$INC_PLAN" "origin" "issue")" ]] \
     && ! fm_sub_list_nonempty "$INC_PLAN" "origin" "urls" \
     && ! fm_sub_list_nonempty "$INC_PLAN" "origin" "transcripts"; then
    echo "  ✗ $FEATURE_ID: $P-plan.md origin: must include at least one of issue, urls, transcripts" >&2
    # A value on the origin: line; "origin:   # why" carries a comment only.
    if extract_frontmatter "$INC_PLAN" | grep -E '^origin:[[:space:]]+[^[:space:]#]' >/dev/null; then
      echo "    an increment's origin must be the block form with an issue, urls or transcripts; type: internal is not accepted for an increment" >&2
    fi
    exit 5
  fi
done

# ── Find latest alignment record ─────────────────────────────
# Format: origin-alignment-YYYY-MM-DD-HHMM.md (lexicographic = chronological).

LATEST_RECORD=""
for f in "$SPEC_DIR"/origin-alignment-*.md; do
  [[ -f "$f" ]] || continue
  if [[ -z "$LATEST_RECORD" ]] || [[ "$f" > "$LATEST_RECORD" ]]; then
    LATEST_RECORD="$f"
  fi
done

if [[ -z "$LATEST_RECORD" ]]; then
  echo "  ✗ $FEATURE_ID: no origin-alignment-*.md record found in $SPEC_DIR" >&2
  if [[ "$BASE_EXEMPT" -eq 1 ]]; then
    echo "    plan.md is exempt (type: internal), but its increments are not ($INCREMENTS): they need a record." >&2
  fi
  echo "    Run /origin-check $FEATURE_ID to produce a fresh record." >&2
  exit 4
fi

# Staleness check: alignment record must be newer than plan.md (and spec.md
# if present), then than each increment's s<N>-plan.md and s<N>-spec.md
# when present: by commit order when all are tracked and unmodified, else by
# mtime (is_older). An exempt base's own files are not dated.
if [[ "$BASE_EXEMPT" -eq 0 ]] && is_older "$LATEST_RECORD" "$PLAN"; then
  echo "  ✗ $FEATURE_ID: alignment record older than plan.md (stale)" >&2
  echo "    record: ${LATEST_RECORD#$REPO_DIR/}" >&2
  echo "    Run /origin-check $FEATURE_ID to produce a fresh record." >&2
  exit 4
fi
if [[ "$BASE_EXEMPT" -eq 0 && -f "$SPEC" ]] && is_older "$LATEST_RECORD" "$SPEC"; then
  echo "  ✗ $FEATURE_ID: alignment record older than spec.md (stale)" >&2
  echo "    record: ${LATEST_RECORD#$REPO_DIR/}" >&2
  echo "    Run /origin-check $FEATURE_ID to produce a fresh record." >&2
  exit 4
fi
# shellcheck disable=SC2086  # prefixes are s plus digits, no spaces or globs
for P in $INCREMENTS; do
  for INC_FILE in "$P-plan.md" "$P-spec.md"; do
    if [[ -f "$SPEC_DIR/$INC_FILE" ]] && is_older "$LATEST_RECORD" "$SPEC_DIR/$INC_FILE"; then
      echo "  ✗ $FEATURE_ID: alignment record older than $INC_FILE (stale)" >&2
      echo "    record: ${LATEST_RECORD#$REPO_DIR/}" >&2
      echo "    Run /origin-check $FEATURE_ID to produce a fresh record." >&2
      exit 4
    fi
  done
done

# ── Parse verdict ────────────────────────────────────────────

VERDICT_RAW="$(grep -E '^Verdict:[[:space:]]*' "$LATEST_RECORD" | head -1 | sed 's/^Verdict:[[:space:]]*//')"
CONFIDENCE_RAW="$(grep -E '^Confidence:[[:space:]]*' "$LATEST_RECORD" | head -1 | sed 's/^Confidence:[[:space:]]*//')"

# Lowercase + strip trailing whitespace and any trailing punctuation.
VERDICT="$(printf '%s' "$VERDICT_RAW" | tr '[:upper:]' '[:lower:]' | awk '{print $1}' | tr -d ',.;')"
CONFIDENCE="$(printf '%s' "$CONFIDENCE_RAW" | tr '[:upper:]' '[:lower:]' | awk '{print $1}' | tr -d ',.;')"

if [[ -z "$VERDICT" ]]; then
  echo "  ✗ $FEATURE_ID: no 'Verdict:' line in ${LATEST_RECORD#$REPO_DIR/}" >&2
  exit 4
fi

# A committed origin-divergence.md (resolution C from the skill body)
# unblocks a partial/derailed verdict if it is at least as new as the
# alignment record. The user has acknowledged the deviation in writing
# and committed it; the gate downgrades to "proceed with warning" so
# reviewers see both the deviation and the user's deliberate choice.
DIVERGENCE_FILE="$SPEC_DIR/origin-divergence.md"
HAS_FRESH_DIVERGENCE=0
if [[ -f "$DIVERGENCE_FILE" ]] && ! is_older "$DIVERGENCE_FILE" "$LATEST_RECORD"; then
  HAS_FRESH_DIVERGENCE=1
fi

case "$VERDICT" in
  aligned)
    case "$CONFIDENCE" in
      high)
        echo "  ✓ $FEATURE_ID: aligned, high — gate passes (record: ${LATEST_RECORD#$REPO_DIR/})"
        exit 0
        ;;
      medium|low)
        echo "  ⚠ $FEATURE_ID: aligned, $CONFIDENCE — gate passes with warning (record: ${LATEST_RECORD#$REPO_DIR/})"
        exit 1
        ;;
      *)
        echo "  ⚠ $FEATURE_ID: aligned, confidence missing — treating as low (record: ${LATEST_RECORD#$REPO_DIR/})"
        exit 1
        ;;
    esac
    ;;
  partial)
    if [[ "$HAS_FRESH_DIVERGENCE" -eq 1 ]]; then
      echo "  ⚠ $FEATURE_ID: partial — gate passes with documented divergence" >&2
      echo "    record:     ${LATEST_RECORD#$REPO_DIR/}" >&2
      echo "    divergence: ${DIVERGENCE_FILE#$REPO_DIR/}" >&2
      exit 1
    fi
    echo "  ✗ $FEATURE_ID: partial alignment — escalate to user (record: ${LATEST_RECORD#$REPO_DIR/})" >&2
    echo "    Resolutions: A) rescope spec  B) restart from origin  C) document divergence" >&2
    exit 2
    ;;
  derailed)
    if [[ "$HAS_FRESH_DIVERGENCE" -eq 1 ]]; then
      echo "  ⚠ $FEATURE_ID: derailed — gate passes with documented divergence" >&2
      echo "    record:     ${LATEST_RECORD#$REPO_DIR/}" >&2
      echo "    divergence: ${DIVERGENCE_FILE#$REPO_DIR/}" >&2
      exit 1
    fi
    echo "  ✗ $FEATURE_ID: derailed — escalate to user (record: ${LATEST_RECORD#$REPO_DIR/})" >&2
    echo "    Resolutions: A) rescope spec  B) restart from origin  C) document divergence" >&2
    exit 3
    ;;
  *)
    echo "  ✗ $FEATURE_ID: unknown verdict '$VERDICT' in ${LATEST_RECORD#$REPO_DIR/}" >&2
    exit 4
    ;;
esac
