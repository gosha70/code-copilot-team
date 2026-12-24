#!/usr/bin/env bash
# test-validate-spec-increments.sh — exercise the increment checks of
# scripts/validate-spec.sh: s<N>-plan.md, s<N>-spec.md and s<N>-tasks.md
# beside a spec directory's base files (specs/increment-spec-artifacts).
#
# Every fixture is built in a temporary directory and pointed at with
# CCT_SPECS_DIR; nothing is written under the repository's specs/.

set -uo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
SCRIPT="$REPO_DIR/scripts/validate-spec.sh"

TOTAL_PASS=0
TOTAL_FAIL=0

pass() { echo "  [PASS] $1"; TOTAL_PASS=$((TOTAL_PASS + 1)); }
fail() { echo "  [FAIL] $1"; TOTAL_FAIL=$((TOTAL_FAIL + 1)); }

FIXTURE_ROOT="$(mktemp -d -t validate-spec-increments.XXXXXX)"
trap 'rm -rf "$FIXTURE_ROOT"' EXIT

# ── Fixture builders ─────────────────────────────────────────

# write_plan_file <file> <frontmatter lines>
write_plan_file() {
  mkdir -p "$(dirname "$1")"
  { echo "---"; printf '%s\n' "$2"; echo "---"; echo ""; echo "# Plan"; } > "$1"
}

# plan_fm <feature_id> <spec_mode> <status>: frontmatter with an origin.
plan_fm() {
  printf 'spec_mode: %s\nfeature_id: %s\nstatus: %s\norigin:\n  issue: https://example.invalid/issues/1' "$2" "$1" "$3"
}

# write_spec_file <file> [heading...]: a spec with the given ## headings
# (default: the three).
write_spec_file() {
  local file="$1"; shift
  [[ $# -gt 0 ]] || set -- "User Scenarios" "Requirements" "Constraints"
  mkdir -p "$(dirname "$file")"
  { echo "# Spec"; local h; for h in "$@"; do echo ""; echo "## $h"; echo ""; echo "Text."; done; } > "$file"
}

# base <dir> [mode]: a base that is valid on its own (full by default).
base() {
  local dir="$1" mode="${2:-full}" id
  id="$(basename "$dir")"
  case "$mode" in
    full)
      write_plan_file "$dir/plan.md" "$(plan_fm "$id" full approved)"
      write_spec_file "$dir/spec.md"
      echo "# Tasks" > "$dir/tasks.md"
      ;;
    lightweight)
      write_plan_file "$dir/plan.md" "$(plan_fm "$id" lightweight approved)"
      write_spec_file "$dir/spec.md" "Requirements" "Constraints"
      ;;
    none)
      write_plan_file "$dir/plan.md" "$(plan_fm "$id" none approved)
justification: a one-line fix"
      ;;
  esac
}

# increment <dir> <prefix> [mode] [status]: a valid increment.
increment() {
  local dir="$1" p="$2" mode="${3:-full}" status="${4:-draft}" id
  id="$(basename "$dir")"
  write_plan_file "$dir/$p-plan.md" "$(plan_fm "$id" "$mode" "$status")"
  write_spec_file "$dir/$p-spec.md"
  [[ "$mode" == "full" ]] && echo "# Tasks" > "$dir/$p-tasks.md"
  return 0
}

# ── Runner and assertions ────────────────────────────────────

OUT=""
RC=0
run_id() {  # run_id <specs-root> <feature-id>
  RC=0
  OUT="$(CCT_SPECS_DIR="$1" bash "$SCRIPT" --feature-id "$2" 2>&1)" || RC=$?
}
run_all() {  # run_all <specs-root>
  RC=0
  OUT="$(CCT_SPECS_DIR="$1" bash "$SCRIPT" --all 2>&1)" || RC=$?
}

expect_rc() {
  if [[ "$RC" -eq "$1" ]]; then pass "$2 (exit $RC)"; else fail "$2 (expected exit $1, got $RC)"; printf '%s\n' "$OUT" | sed 's/^/      /'; fi
}
expect_line() {  # a line of the output contains the fixed text
  if printf '%s\n' "$OUT" | grep -qF -- "$1"; then pass "$2"; else fail "$2 (no line with: $1)"; printf '%s\n' "$OUT" | sed 's/^/      /'; fi
}
expect_no_line() {
  if printf '%s\n' "$OUT" | grep -qF -- "$1"; then fail "$2 (unexpected line with: $1)"; printf '%s\n' "$OUT" | sed 's/^/      /'; else pass "$2"; fi
}
expect_count() {  # expect_count <n> <extended regex> <label>
  local n
  n="$(printf '%s\n' "$OUT" | grep -cE -- "$2" || true)"
  if [[ "$n" -eq "$1" ]]; then pass "$3"; else fail "$3 (expected $1 lines matching '$2', got $n)"; printf '%s\n' "$OUT" | sed 's/^/      /'; fi
}

R="$FIXTURE_ROOT/specs"

echo "=== validate-spec.sh: increment artifacts ==="

# ── 1. No increment file ─────────────────────────────────────
base "$R/c1"
run_id "$R" c1
expect_rc 0 "1: no increment file → exit 0"
expect_count 2 '\[PASS\]' "1: exactly the two base [PASS] lines"
expect_no_line "increment" "1: no line mentions an increment"
expect_line "Results: 2 passed, 0 failed" "1: Results counts the base lines only"

# ── 2. A valid full increment ────────────────────────────────
base "$R/c2"
increment "$R/c2" s2 full draft
run_id "$R" c2
expect_rc 0 "2: valid full increment → exit 0"
expect_line "[PASS] c2/s2: increment artifacts valid (spec_mode=full, status=draft)" "2: the FR-5 pass line"
expect_line "Results: 3 passed, 0 failed" "2: three passes"

# ── 3. A valid lightweight increment without tasks ───────────
base "$R/c3"
increment "$R/c3" s2 lightweight draft
run_id "$R" c3
expect_rc 0 "3: lightweight increment without s2-tasks.md → exit 0"

# ── 4. full without tasks ────────────────────────────────────
base "$R/c4"
increment "$R/c4" s2 full draft
rm "$R/c4/s2-tasks.md"
run_id "$R" c4
expect_rc 1 "4: full increment without s2-tasks.md → exit 1"
expect_line "[FAIL] c4/s2: s2-tasks.md" "4: the fail line names s2-tasks.md"

# ── 5. One case per rule of FR-4 ─────────────────────────────
# rule5 <name> <label> <file it names>: run c5-<name>, expect exit 1 and a
# fail line for <dir>/s2 that names the file.
rule5() {
  run_id "$R" "c5-$1"
  expect_rc 1 "5: $2 → exit 1"
  expect_line "[FAIL] c5-$1/s2: $3" "5: $2 → fail line starts with c5-$1/s2: and names $3"
}

base "$R/c5-no-origin"; increment "$R/c5-no-origin" s2
write_plan_file "$R/c5-no-origin/s2-plan.md" "spec_mode: full
feature_id: c5-no-origin
status: draft"
rule5 no-origin "no origin:" "origin: missing from s2-plan.md"

base "$R/c5-mode-none"; increment "$R/c5-mode-none" s2
write_plan_file "$R/c5-mode-none/s2-plan.md" "$(plan_fm c5-mode-none none draft)"
rule5 mode-none "spec_mode: none" "spec_mode 'none' in s2-plan.md"

base "$R/c5-mode-missing"; increment "$R/c5-mode-missing" s2
write_plan_file "$R/c5-mode-missing/s2-plan.md" "feature_id: c5-mode-missing
status: draft
origin:
  issue: https://example.invalid/issues/1"
rule5 mode-missing "spec_mode missing" "spec_mode '' in s2-plan.md"

base "$R/c5-fid-missing"; increment "$R/c5-fid-missing" s2
write_plan_file "$R/c5-fid-missing/s2-plan.md" "spec_mode: full
status: draft
origin:
  issue: https://example.invalid/issues/1"
rule5 fid-missing "feature_id missing" "feature_id missing from s2-plan.md"

base "$R/c5-status-done"; increment "$R/c5-status-done" s2
write_plan_file "$R/c5-status-done/s2-plan.md" "$(plan_fm c5-status-done full done)"
rule5 status-done "status: done" "status 'done' in s2-plan.md"

base "$R/c5-status-missing"; increment "$R/c5-status-missing" s2
write_plan_file "$R/c5-status-missing/s2-plan.md" "spec_mode: full
feature_id: c5-status-missing
origin:
  issue: https://example.invalid/issues/1"
rule5 status-missing "status missing" "status '' in s2-plan.md"

base "$R/c5-no-spec"; increment "$R/c5-no-spec" s2
rm "$R/c5-no-spec/s2-spec.md"
rule5 no-spec "no s2-spec.md" "s2-spec.md not found"

base "$R/c5-lw-scenarios"; increment "$R/c5-lw-scenarios" s2 lightweight
write_spec_file "$R/c5-lw-scenarios/s2-spec.md" "Requirements" "Constraints"
rule5 lw-scenarios "lightweight spec without ## User Scenarios" "s2-spec.md missing required sections: User Scenarios,"

base "$R/c5-constraints"; increment "$R/c5-constraints" s2
write_spec_file "$R/c5-constraints/s2-spec.md" "User Scenarios" "Requirements"
rule5 constraints "spec without ## Constraints" "s2-spec.md missing required sections: Constraints,"

base "$R/c5-marker"; increment "$R/c5-marker" s2
echo "- [NEEDS CLARIFICATION: which one?]" >> "$R/c5-marker/s2-spec.md"
rule5 marker "unresolved marker in s2-spec.md" "s2-spec.md has unresolved [NEEDS CLARIFICATION] markers"

# ── 6. Orphans ───────────────────────────────────────────────
base "$R/c6-spec"; write_spec_file "$R/c6-spec/s3-spec.md"
run_id "$R" c6-spec
expect_rc 1 "6: only s3-spec.md → exit 1"
expect_line "[FAIL] c6-spec/s3: s3-plan.md" "6: only s3-spec.md → names s3-plan.md"

base "$R/c6-tasks"; echo "# Tasks" > "$R/c6-tasks/s3-tasks.md"
run_id "$R" c6-tasks
expect_rc 1 "6: only s3-tasks.md → exit 1"
expect_line "[FAIL] c6-tasks/s3: s3-plan.md" "6: only s3-tasks.md → names s3-plan.md"

# ── 7. Names ─────────────────────────────────────────────────
base "$R/c7-s10"; increment "$R/c7-s10" s10
write_plan_file "$R/c7-s10/s10-plan.md" "spec_mode: full"
run_id "$R" c7-s10
expect_rc 1 "7: invalid s10-plan.md → exit 1"
expect_line "[FAIL] c7-s10/s10:" "7: invalid s10-plan.md → names s10"

for name in s2a s2-draft s; do
  dir="$R/c7-$name"
  base "$dir"
  write_plan_file "$dir/$name-plan.md" "spec_mode: none"
  run_id "$R" "c7-$name"
  expect_rc 0 "7: invalid $name-plan.md is not an increment → exit 0"
  expect_count 2 '\[(PASS|FAIL)\]' "7: $name-plan.md → the two base lines only"
done

# A directory named like an increment plan is not a regular file.
base "$R/c7-dir"; mkdir -p "$R/c7-dir/s2-plan.md"
run_id "$R" c7-dir
expect_rc 0 "7: a directory named s2-plan.md is not an increment → exit 0"
expect_count 2 '\[(PASS|FAIL)\]' "7: directory s2-plan.md → the two base lines only"

# ── 8. Two increments, one invalid, both orders ──────────────
base "$R/c8-a"; increment "$R/c8-a" s2; increment "$R/c8-a" s3
rm "$R/c8-a/s3-spec.md"
run_id "$R" c8-a
expect_rc 1 "8: s2 valid, s3 invalid → exit 1"
expect_count 1 '\[PASS\] c8-a/s[0-9]+:' "8: s2 valid, s3 invalid → one increment [PASS]"
expect_count 1 '\[FAIL\] c8-a/s[0-9]+:' "8: s2 valid, s3 invalid → one increment [FAIL]"

base "$R/c8-b"; increment "$R/c8-b" s2; increment "$R/c8-b" s3
rm "$R/c8-b/s2-spec.md"
run_id "$R" c8-b
expect_rc 1 "8: s2 invalid, s3 valid → exit 1"
expect_line "[PASS] c8-b/s3:" "8: s2 invalid, s3 valid → s3 still validated and passes"
expect_line "[FAIL] c8-b/s2:" "8: s2 invalid, s3 valid → s2 fails"
expect_line "Results: 3 passed, 1 failed" "8: Results counts the increment lines"

# ── 9. A base with spec_mode: none and a valid increment ─────
base "$R/c9" none; increment "$R/c9" s2
run_id "$R" c9
expect_rc 0 "9: none base with a valid increment → exit 0"
expect_line "[PASS] c9/s2: increment artifacts valid" "9: the increment passes"

# ── 10. Increment fields differ from the base's ──────────────
base "$R/c10" full; increment "$R/c10" s2 lightweight draft
run_id "$R" c10
expect_rc 0 "10: increment mode and status differ from the base → exit 0"
expect_line "[PASS] c10/s2: increment artifacts valid (spec_mode=lightweight, status=draft)" "10: the pass line shows the increment's values"

# ── 11. --all over a top-level and a pitch directory ─────────
A="$FIXTURE_ROOT/all/specs"
base "$A/top"; increment "$A/top" s2; rm "$A/top/s2-spec.md"
base "$A/pitches/pitchy"; increment "$A/pitches/pitchy" s4; rm "$A/pitches/pitchy/s4-tasks.md"
run_all "$A"
expect_rc 1 "11: --all with an invalid increment in each directory → exit 1"
expect_line "[FAIL] top/s2:" "11: --all names the top-level increment"
expect_line "[FAIL] pitchy/s4:" "11: --all names the pitch increment"

# ── 12. A marker in the increment plan only ──────────────────
base "$R/c12"; increment "$R/c12" s2
echo "- [NEEDS CLARIFICATION: in the plan only]" >> "$R/c12/s2-plan.md"
run_id "$R" c12
expect_rc 0 "12: a marker in s2-plan.md only → exit 0"

# ── 13. Only the plan's first --- block is its frontmatter ───
# Keys between two later --- lines are body text, not frontmatter.
C13_BODY='
---

origin:
  issue: https://example.invalid/issues/1
spec_mode: full
feature_id: from-the-body
status: draft

---'
base "$R/c13-origin"; increment "$R/c13-origin" s2
write_plan_file "$R/c13-origin/s2-plan.md" "spec_mode: full
feature_id: c13-origin
status: draft"
printf '%s\n' "$C13_BODY" >> "$R/c13-origin/s2-plan.md"
run_id "$R" c13-origin
expect_rc 1 "13: origin: only between two rules of the body → exit 1"
expect_line "[FAIL] c13-origin/s2: origin: missing from s2-plan.md" "13: origin: only in the body → reported as missing"

base "$R/c13-fields"; increment "$R/c13-fields" s2
write_plan_file "$R/c13-fields/s2-plan.md" "origin:
  issue: https://example.invalid/issues/1"
printf '%s\n' "$C13_BODY" >> "$R/c13-fields/s2-plan.md"
run_id "$R" c13-fields
expect_rc 1 "13: spec_mode, feature_id and status only in the body → exit 1"
expect_line "[FAIL] c13-fields/s2: spec_mode '' in s2-plan.md" "13: spec_mode only in the body → reported as missing"

# An indented --- inside a block scalar does not end the frontmatter.
base "$R/c13-scalar"; increment "$R/c13-scalar" s2
write_plan_file "$R/c13-scalar/s2-plan.md" "spec_mode: full
feature_id: c13-scalar
status: draft
note: |
  above
  ---
  below
origin:
  issue: https://example.invalid/issues/1"
run_id "$R" c13-scalar
expect_rc 0 "13: --- inside a block scalar above origin: → exit 0"

# ── Summary ──────────────────────────────────────────────────
echo ""
echo "========================================="
printf "  Results: %d passed, %d failed\n" "$TOTAL_PASS" "$TOTAL_FAIL"
echo "========================================="

if [[ $TOTAL_FAIL -gt 0 ]]; then
  exit 1
fi
exit 0
