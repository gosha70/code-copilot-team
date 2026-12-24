#!/usr/bin/env bash
# check-additive.sh — acceptance check AC-1 of specs/increment-spec-artifacts.
#
# Runs scripts/validate-spec.sh and scripts/check-origin-alignment.sh as they
# are at the base commit and as they are in the working tree, over the same
# specs/ tree, and fails when any output line or exit code differs.
#
# Both versions are copied to temporary directories, so both print the same
# paths, and the working tree is not written to.
#
# It holds only while no directory under specs/ has an increment file
# (s<N>-plan.md, s<N>-spec.md, s<N>-tasks.md): the first such directory is
# reported as a difference, which is then the expected result, and this
# check has done its job and is dropped from test.command.
#
# Usage: bash specs/increment-spec-artifacts/check-additive.sh [<base-ref>]
#   <base-ref> defaults to the merge base of HEAD with origin/master, else master.

set -uo pipefail

ROOT="$(git rev-parse --show-toplevel)" || exit 2
cd "$ROOT" || exit 2

BASE="${1:-}"
if [[ -z "$BASE" ]]; then
  BASE="$(git merge-base HEAD origin/master 2>/dev/null || git merge-base HEAD master 2>/dev/null || true)"
fi
if [[ -z "$BASE" ]] || ! git rev-parse --verify --quiet "$BASE^{commit}" >/dev/null; then
  echo "check-additive: no base commit (tried the merge base with origin/master and master); pass one as the argument" >&2
  exit 2
fi

WORK="$(mktemp -d -t increment-additive.XXXXXX)"
trap 'rm -r "$WORK" 2>/dev/null' EXIT
mkdir -p "$WORK/old" "$WORK/new/scripts" "$WORK/out"

PATHS="scripts/validate-spec.sh scripts/check-origin-alignment.sh scripts/lib"
# shellcheck disable=SC2086  # the list is three fixed paths
git archive "$BASE" $PATHS | tar -x -C "$WORK/old" || { echo "check-additive: cannot read the scripts at $BASE" >&2; exit 2; }
cp scripts/validate-spec.sh scripts/check-origin-alignment.sh "$WORK/new/scripts/"
cp -R scripts/lib "$WORK/new/scripts/lib"

export CCT_SPECS_DIR="$ROOT/specs"
DIFFS=0

run_both() {  # <label> <script> [args...]: run the old and the new copy, compare
  local label="$1" script="$2"; shift 2
  local side rc
  for side in old new; do
    rc=0
    bash "$WORK/$side/scripts/$script" "$@" > "$WORK/out/$side.txt" 2>&1 || rc=$?
    echo "exit=$rc" >> "$WORK/out/$side.txt"
  done
  if ! cmp -s "$WORK/out/old.txt" "$WORK/out/new.txt"; then
    DIFFS=$((DIFFS + 1))
    echo "DIFFERENT: $label"
    diff "$WORK/out/old.txt" "$WORK/out/new.txt" | sed 's/^/    /'
  fi
}

run_both "validate-spec.sh --all" validate-spec.sh --all

COUNT=0
for dir in specs/*/ specs/pitches/*/; do
  [[ -d "$dir" ]] || continue
  id="$(basename "$dir")"
  [[ "$dir" == "specs/pitches/" ]] && continue
  COUNT=$((COUNT + 1))
  run_both "check-origin-alignment.sh $id" check-origin-alignment.sh "$id"
  run_both "validate-spec.sh --feature-id $id" validate-spec.sh --feature-id "$id"
done

if [[ "$DIFFS" -gt 0 ]]; then
  echo "check-additive: $DIFFS difference(s) against $BASE over $COUNT directories" >&2
  exit 1
fi
echo "check-additive: identical to ${BASE:0:12} over $COUNT directories (validate-spec.sh --all and per directory, check-origin-alignment.sh per directory)"
