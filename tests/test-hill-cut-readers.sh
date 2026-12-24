#!/usr/bin/env bash

# test-hill-cut-readers.sh — Contract test for issue #630.
#
# Pins every reader and writer of a hill-chart scope's status to the `cut`
# status, so that a reader is not missed again. Checks SC-1 to SC-6 of
# specs/hill-chart-cut-status/spec.md:
#
#   SC-1 the schema enum and the validator hold `cut`; the shipped copy of
#        the validator is byte-identical to the source
#   SC-2 every reader names `cut`
#   SC-3 the phrase "cut by decision", the report section and each rule that
#        tells a reader what to do with a cut scope are present
#   SC-4 the hand-kept copies agree, and the generated copies carry SC-3
#   SC-5 the driver writes only `downhill` and `done` to the chart
#   SC-6 the auto-build guide explains both records of a cut
#
# This is a CONTRACT TEST — the commands and agents are prompts run by an
# LLM. Bash only pins their text.
#
# Run from the repo root:
#   bash tests/test-hill-cut-readers.sh

set -u

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PASS=0
FAIL=0

pass() { echo "  [PASS] $1"; PASS=$((PASS + 1)); }
fail() { echo "  [FAIL] $1"; [[ $# -gt 1 ]] && echo "         $2"; FAIL=$((FAIL + 1)); }

assert_grep() {
  local name="$1" pattern="$2" file="$3"
  if grep -qF -- "$pattern" "$file" 2>/dev/null; then
    pass "$name"
  else
    fail "$name" "pattern '$pattern' not in $file"
  fi
}

assert_same() {
  local name="$1" a="$2" b="$3"
  if cmp -s "$a" "$b"; then
    pass "$name"
  else
    fail "$name" "$a and $b differ"
  fi
}

# Agent copies differ only by the adapter's `effort:` frontmatter line.
assert_same_but_effort() {
  local name="$1" a="$2" b="$3"
  if [[ -f "$a" && -f "$b" ]] && diff -q <(grep -v '^effort:' "$a") <(grep -v '^effort:' "$b") >/dev/null; then
    pass "$name"
  else
    fail "$name" "$a and $b differ (lines starting effort: left out)"
  fi
}

# The rules that make a reader treat a cut as the owner's decision. The phrase
# "cut by decision" alone stays in a file whose rules were deleted.
assert_cooldown_rules() {  # <label> <file>
  assert_grep "$1 sets the cut scopes aside first" "Set the \`cut\` scopes aside first" "$2"
  assert_grep "$1 names only uphill and downhill as unfinished" "Name only the \`uphill\` and \`downhill\` scopes as unfinished" "$2"
  assert_grep "$1 names each cut scope in the bet log" "The summary names each \`cut\` scope as cut by decision" "$2"
}
assert_report_rules() {  # <label> <file>
  assert_grep "$1 reads the closed cycle's hill.json" "Read \`specs/pitches/<id>/hill.json\` of every pitch" "$2"
  assert_grep "$1 adds a row for each cut scope" "For each scope whose status is \`cut\`, add one row" "$2"
  assert_grep "$1 never lists a cut as carryover" "Never list it under \`## Carryover\`" "$2"
}
assert_retro_rules() {  # <label> <file>
  assert_grep "$1 does not list a cut as carryover" 'it is not listed under "Carryover into cooldown"' "$2"
  assert_grep "$1 does not call a pitch partial for its cuts" "is not given the outcome \`partial\` on account of its cuts" "$2"
}

CMD_SRC="$REPO_DIR/claude_code/.claude/commands"
CMD_ADP="$REPO_DIR/adapters/claude-code/.claude/commands"
AGT_SRC="$REPO_DIR/claude_code/.claude/agents"
AGT_ADP="$REPO_DIR/adapters/claude-code/.claude/agents"
TPL="$REPO_DIR/shared/templates/sdd"
PLUGIN="$REPO_DIR/adapters/claude-code/plugin"
PI_PROMPTS="$REPO_DIR/adapters/pi/resources/prompts"
DRIVER="$REPO_DIR/scripts/auto-build-loop.sh"
AUTO_DOC="$REPO_DIR/docs/auto-build.md"
SHAPE_DOC="$REPO_DIR/docs/shape-up-workflow.md"

echo "=== SC-1: status vocabulary ==="
if command -v jq >/dev/null 2>&1; then
  if jq -e '.properties.scopes.items.properties.status.enum | index("cut")' \
      "$TPL/hill-chart.json" >/dev/null 2>&1; then
    pass "hill-chart.json status enum holds cut"
  else
    fail "hill-chart.json status enum holds cut"
  fi
else
  assert_grep "hill-chart.json status enum holds cut" '"enum": ["uphill", "downhill", "done", "cut"]' "$TPL/hill-chart.json"
fi
if grep -E '^VALID_HILL_STATUSES=\(' "$REPO_DIR/scripts/validate-pitch.sh" | grep -qF '"cut"'; then
  pass "VALID_HILL_STATUSES holds cut"
else
  fail "VALID_HILL_STATUSES holds cut"
fi
assert_same "shipped validate-pitch.sh is byte-identical to the source" \
  "$REPO_DIR/scripts/validate-pitch.sh" "$TPL/validate-pitch.sh"

echo "=== SC-2: every reader names the status ==="
for f in "$CMD_SRC/hill.md" "$CMD_SRC/cooldown.md" \
         "$AGT_SRC/scope-executor.md" "$AGT_SRC/cycle-retro.md" "$AGT_SRC/cooldown-report.md" \
         "$TPL/cycle-retro-template.md" "$TPL/cooldown-report-template.md" "$TPL/pitch-template.md" \
         "$SHAPE_DOC"; do
  if grep -qw -- "cut" "$f" 2>/dev/null; then
    pass "names cut: ${f#"$REPO_DIR"/}"
  else
    fail "names cut: ${f#"$REPO_DIR"/}"
  fi
done

echo "=== SC-3: the phrase that carries the meaning ==="
for f in "$CMD_SRC/cooldown.md" "$AGT_SRC/cooldown-report.md" "$AGT_SRC/cycle-retro.md" \
         "$TPL/cooldown-report-template.md" "$TPL/cycle-retro-template.md" "$SHAPE_DOC"; do
  assert_grep "cut by decision: ${f#"$REPO_DIR"/}" "cut by decision" "$f"
done
assert_grep "report section in the template" "## Scopes cut by decision" "$TPL/cooldown-report-template.md"
assert_grep "report section in the agent" "## Scopes cut by decision" "$AGT_SRC/cooldown-report.md"
assert_cooldown_rules "/cooldown" "$CMD_SRC/cooldown.md"
assert_report_rules "cooldown-report agent" "$AGT_SRC/cooldown-report.md"
assert_retro_rules "cycle-retro agent" "$AGT_SRC/cycle-retro.md"

echo "=== SC-4: the copies agree ==="
for c in hill.md cooldown.md; do
  assert_same "command copies identical: $c" "$CMD_SRC/$c" "$CMD_ADP/$c"
done
for a in scope-executor.md cycle-retro.md cooldown-report.md; do
  assert_same_but_effort "agent copies identical but effort: $a" "$AGT_SRC/$a" "$AGT_ADP/$a"
done
for f in "$PLUGIN/commands/cooldown.md" "$PLUGIN/agents/cooldown-report.md" "$PLUGIN/agents/cycle-retro.md" \
         "$PLUGIN/templates/sdd/cooldown-report-template.md" "$PLUGIN/templates/sdd/cycle-retro-template.md" \
         "$PI_PROMPTS/cooldown.md"; do
  assert_grep "generated copy carries cut by decision: ${f#"$REPO_DIR"/}" "cut by decision" "$f"
done
assert_grep "generated template carries the report section" "## Scopes cut by decision" "$PLUGIN/templates/sdd/cooldown-report-template.md"
assert_grep "generated agent carries the report section" "## Scopes cut by decision" "$PLUGIN/agents/cooldown-report.md"
assert_cooldown_rules "plugin /cooldown" "$PLUGIN/commands/cooldown.md"
assert_cooldown_rules "pi /cooldown" "$PI_PROMPTS/cooldown.md"
assert_report_rules "plugin cooldown-report agent" "$PLUGIN/agents/cooldown-report.md"
assert_retro_rules "plugin cycle-retro agent" "$PLUGIN/agents/cycle-retro.md"

echo "=== SC-5: the driver writes only downhill and done ==="
# The arguments of every hill_set call, one call per line: continuation lines
# are joined, comment lines and the definition left out, and two calls on one
# line give two. A status that is not a literal is not in the allowed set.
calls=$(awk '
  /\\$/ { sub(/\\$/, ""); buf = buf $0 " "; next }
  { line = buf $0; buf = ""
    if (line ~ /^[[:space:]]*#/) next
    while (match(line, /(^|[^[:alnum:]_])hill_set[[:space:]]+/)) {
      line = substr(line, RSTART + RLENGTH); print line } }
' "$DRIVER")
if [[ -z "$calls" ]]; then
  fail "driver has at least one hill_set call"
else
  pass "driver has at least one hill_set call"
  bad=""
  while IFS= read -r line; do
    status=$(printf '%s\n' "$line" | sed -E 's/^[^[:space:]]+[[:space:]]+([^[:space:];]+).*/\1/' | tr -d "\"'")
    case "$status" in downhill|done) ;; *) bad="$bad [$status]" ;; esac
  done <<< "$calls"
  if [[ -z "$bad" ]]; then
    pass "every hill_set call passes downhill or done"
  else
    fail "every hill_set call passes downhill or done" "other statuses:$bad"
  fi
fi
assert_grep "driver keeps a cut scope" "stays cut" "$DRIVER"

echo "=== SC-6: the auto-build guide explains both records ==="
# The section ends at the next level-2 heading outside a fenced block (the
# section's own example carries `## US<n>:` lines inside a fence).
section=$(awk '/^## Hill Chart/ {on=1; print; next}
               on && /^```/ {fence = !fence}
               on && !fence && /^## / {on=0}
               on {print}' "$AUTO_DOC")
if printf '%s\n' "$section" | grep -qF "decides what to build from"; then
  pass "Hill Chart section says the driver decides what to build from tasks.md"
else
  fail "Hill Chart section says the driver decides what to build from tasks.md"
fi
if printf '%s\n' "$section" | grep -qF "does not skip the phase"; then
  pass "Hill Chart section says a cut line does not skip a phase"
else
  fail "Hill Chart section says a cut line does not skip a phase"
fi
if printf '%s\n' "$section" | grep -qF "renumber the groups after it"; then
  pass "Hill Chart section says to renumber the groups after a removed phase"
else
  fail "Hill Chart section says to renumber the groups after a removed phase"
fi

echo ""
echo "=== Results: $PASS passed, $FAIL failed ==="
[[ $FAIL -eq 0 ]] || exit 1
