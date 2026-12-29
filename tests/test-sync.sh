#!/usr/bin/env bash

# test-sync.sh — Tests for claude-code sync and init template metadata
#
# Validates:
#   1. init_project() writes .claude/template.json with correct fields
#   2. sync_project() detects template via template.json
#   3. sync_project() infers template from CLAUDE.md heading (backfill)
#   4. sync_project() preserves initialized timestamp on re-sync
#   5. sync_project() syncs commands and .claude contents
#   6. sync_project() --dry-run shows changes without modifying files
#   7. infer_template() rejects edited headings (exact match only)
#   8. setup.sh --sync prunes retired templates from ~/.claude/templates/
#
# Run from the repo root:
#   bash tests/test-sync.sh

set -u

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
ADAPTER_DIR="$REPO_DIR/adapters/claude-code"
LAUNCHER="$ADAPTER_DIR/claude-code"
SHARED_DIR="$REPO_DIR/shared"
PASS=0
FAIL=0

# Temp directory for isolated testing (avoids touching real ~/.claude)
TEST_TMPDIR=$(mktemp -d)
trap 'rm -rf "$TEST_TMPDIR"' EXIT

FAKE_MEMKERNEL_BIN="$TEST_TMPDIR/fake-memkernel-bin"
mkdir -p "$FAKE_MEMKERNEL_BIN"
cat > "$FAKE_MEMKERNEL_BIN/memkernel" << 'EOF'
#!/usr/bin/env bash
exit 0
EOF
chmod +x "$FAKE_MEMKERNEL_BIN/memkernel"

assert_ok() {
  local name="$1" result="$2"
  if [[ "$result" -eq 0 ]]; then
    echo "  PASS: $name"
    PASS=$((PASS + 1))
  else
    echo "  FAIL: $name"
    FAIL=$((FAIL + 1))
  fi
}

assert_eq() {
  local name="$1" expected="$2" actual="$3"
  if [[ "$expected" == "$actual" ]]; then
    echo "  PASS: $name"
    PASS=$((PASS + 1))
  else
    echo "  FAIL: $name (expected '$expected', got '$actual')"
    FAIL=$((FAIL + 1))
  fi
}

assert_file_exists() {
  local name="$1" path="$2"
  if [[ -f "$path" ]]; then
    echo "  PASS: $name"
    PASS=$((PASS + 1))
  else
    echo "  FAIL: $name (file not found: $path)"
    FAIL=$((FAIL + 1))
  fi
}

assert_file_not_exists() {
  local name="$1" path="$2"
  if [[ ! -f "$path" ]]; then
    echo "  PASS: $name"
    PASS=$((PASS + 1))
  else
    echo "  FAIL: $name (file unexpectedly exists: $path)"
    FAIL=$((FAIL + 1))
  fi
}

assert_contains() {
  local name="$1" haystack="$2" needle="$3"
  if [[ "$haystack" == *"$needle"* ]]; then
    echo "  PASS: $name"
    PASS=$((PASS + 1))
  else
    echo "  FAIL: $name (output does not contain '$needle')"
    FAIL=$((FAIL + 1))
  fi
}

# ── Setup: create a fake TEMPLATES_DIR with a test template ──

FAKE_TEMPLATES="$TEST_TMPDIR/templates"
mkdir -p "$FAKE_TEMPLATES/ml-rag/commands"
mkdir -p "$FAKE_TEMPLATES/ml-rag/.claude"

cat > "$FAKE_TEMPLATES/ml-rag/CLAUDE.md" << 'EOF'
# ML/AI — RAG + Knowledge Graph

## Stack
- Python 3.11+
EOF

cat > "$FAKE_TEMPLATES/ml-rag/commands/eval.md" << 'EOF'
Run evaluation harness
EOF

cat > "$FAKE_TEMPLATES/ml-rag/commands/ingest.md" << 'EOF'
Run ingestion pipeline
EOF

cat > "$FAKE_TEMPLATES/ml-rag/.claude/remediation.json" << 'EOF'
{"patterns": [{"match": "No module named", "hint": "Install deps"}]}
EOF

# Create a second template for disambiguation tests
mkdir -p "$FAKE_TEMPLATES/ml-app/commands"
cat > "$FAKE_TEMPLATES/ml-app/CLAUDE.md" << 'EOF'
# ML/AI — Full-Stack LLM Application

## Stack
- Python 3.11+
EOF

# ── Source the launcher functions ──
# We override TEMPLATES_DIR and stub out interactive commands

source_launcher_functions() {
  # Source only the functions we need, with TEMPLATES_DIR overridden
  TEMPLATES_DIR="$FAKE_TEMPLATES"
  LOGS_DIR="$TEST_TMPDIR/logs"
  CLAUDE_CMD="echo"

  # Source the function definitions from the launcher
  # We eval only function definitions, skipping the main dispatch
  eval "$(sed -n '/^command_exists()/,/^case "\${1:-}" in/{ /^case "\${1:-}" in/d; p; }' "$LAUNCHER")"
}

source_launcher_functions

# ══════════════════════════════════════════════════════════════
echo "=== 1. init_project() writes template.json ==="

INIT_DIR="$TEST_TMPDIR/project-init"
mkdir -p "$INIT_DIR"
PLAYWRIGHT=0

# Redirect stdin to avoid read prompt
echo "y" | init_project "ml-rag" "$INIT_DIR" > /dev/null 2>&1

assert_file_exists "template.json created by init" "$INIT_DIR/.claude/template.json"

if command -v jq &>/dev/null && [[ -f "$INIT_DIR/.claude/template.json" ]]; then
  INIT_NAME=$(jq -r '.name' "$INIT_DIR/.claude/template.json")
  INIT_INITIALIZED=$(jq -r '.initialized' "$INIT_DIR/.claude/template.json")
  INIT_HASH=$(jq -r '.templateHash' "$INIT_DIR/.claude/template.json")

  assert_eq "template.json name is ml-rag" "ml-rag" "$INIT_NAME"
  assert_ok "template.json has initialized timestamp" $([[ -n "$INIT_INITIALIZED" && "$INIT_INITIALIZED" != "null" ]] && echo 0 || echo 1)
  assert_ok "template.json has templateHash" $([[ -n "$INIT_HASH" && "$INIT_HASH" != "null" && "$INIT_HASH" != "unknown" ]] && echo 0 || echo 1)
else
  echo "  SKIP: jq not available for template.json field validation"
fi

assert_file_exists "CLAUDE.md copied by init" "$INIT_DIR/CLAUDE.md"
assert_file_exists "commands copied by init" "$INIT_DIR/.claude/commands/eval.md"
assert_file_exists "remediation.json copied by init" "$INIT_DIR/.claude/remediation.json"

# settings.local.json — git approval permissions
assert_file_exists "settings.local.json created by init" "$INIT_DIR/.claude/settings.local.json"
assert_ok "settings.local.json has commit approval" \
  $(grep -q "touch.*commit-" "$INIT_DIR/.claude/settings.local.json" && echo 0 || echo 1)
assert_ok "settings.local.json has push approval" \
  $(grep -q "touch.*push-" "$INIT_DIR/.claude/settings.local.json" && echo 0 || echo 1)
assert_ok "settings.local.json has compound commit+push approval" \
  $(grep -q "touch.*commit-.*push-" "$INIT_DIR/.claude/settings.local.json" && echo 0 || echo 1)

# Merge: init on a project that already has settings.local.json must preserve existing entries
echo ""
echo "=== 1b. init_project() merges into existing settings.local.json ==="

MERGE_DIR="$TEST_TMPDIR/project-merge"
mkdir -p "$MERGE_DIR/.claude"
cat > "$MERGE_DIR/.claude/settings.local.json" << 'EXISTINGEOF'
{
  "permissions": {
    "allow": [
      "Bash(echo hello)"
    ]
  }
}
EXISTINGEOF

echo "y" | init_project "ml-rag" "$MERGE_DIR" > /dev/null 2>&1
assert_file_exists "settings.local.json still present after merge" "$MERGE_DIR/.claude/settings.local.json"
assert_ok "merge preserves pre-existing permission" \
  $(grep -q "echo hello" "$MERGE_DIR/.claude/settings.local.json" && echo 0 || echo 1)
assert_ok "merge adds commit approval" \
  $(grep -q "touch.*commit-" "$MERGE_DIR/.claude/settings.local.json" && echo 0 || echo 1)
assert_ok "merge adds compound approval" \
  $(grep -q "touch.*commit-.*push-" "$MERGE_DIR/.claude/settings.local.json" && echo 0 || echo 1)

# Idempotency: re-running init must not duplicate approval entries
echo "y" | init_project "ml-rag" "$MERGE_DIR" > /dev/null 2>&1
if command -v jq &>/dev/null; then
  _COMMIT_COUNT=$(jq '[.permissions.allow[] | select(test("touch.*commit-[0-9]+-[0-9a-f]+ "))] | length' \
    "$MERGE_DIR/.claude/settings.local.json" 2>/dev/null || echo "0")
  assert_eq "no duplicate compound entries after re-init" "1" "$_COMMIT_COUNT"
else
  echo "  SKIP: jq not available for duplicate-entry check"
fi

# ══════════════════════════════════════════════════════════════
echo ""
echo "=== 1c. init_project() uses git toplevel hash in nested-repo setups ==="

NESTED_PARENT="$TEST_TMPDIR/nested-parent"
NESTED_SUBDIR="$NESTED_PARENT/subproject"
mkdir -p "$NESTED_SUBDIR"
git init "$NESTED_PARENT" --quiet

echo "y" | init_project "ml-rag" "$NESTED_SUBDIR" > /dev/null 2>&1

# Derive hashes the same way the function does: ask git for the toplevel
# (which resolves symlinks on macOS — /var/folders → /private/var/folders).
# Using $NESTED_PARENT directly would differ from the canonical path git returns.
_GIT_ROOT=$(git -C "$NESTED_SUBDIR" rev-parse --show-toplevel 2>/dev/null || echo "$NESTED_PARENT")
_RESOLVED_SUBDIR=$(cd "$NESTED_SUBDIR" && pwd -P 2>/dev/null || echo "$NESTED_SUBDIR")
if command -v md5 &>/dev/null; then
  _PARENT_HASH=$(printf '%s' "$_GIT_ROOT" | md5 -q)
  _SUBDIR_HASH=$(printf '%s' "$_RESOLVED_SUBDIR" | md5 -q)
elif command -v md5sum &>/dev/null; then
  _PARENT_HASH=$(printf '%s' "$_GIT_ROOT" | md5sum | cut -d' ' -f1)
  _SUBDIR_HASH=$(printf '%s' "$_RESOLVED_SUBDIR" | md5sum | cut -d' ' -f1)
else
  _PARENT_HASH=$(printf '%s' "$_GIT_ROOT" | tr '/' '_')
  _SUBDIR_HASH=$(printf '%s' "$_RESOLVED_SUBDIR" | tr '/' '_')
fi

assert_ok "nested-repo: settings.local.json created" \
  $([[ -f "$NESTED_SUBDIR/.claude/settings.local.json" ]] && echo 0 || echo 1)
assert_ok "nested-repo: approval hash matches git toplevel (parent), not subdir path" \
  $(grep -q "$_PARENT_HASH" "$NESTED_SUBDIR/.claude/settings.local.json" && echo 0 || echo 1)
assert_ok "nested-repo: approval does not use subdir hash" \
  $(grep -q "$_SUBDIR_HASH" "$NESTED_SUBDIR/.claude/settings.local.json" && echo 1 || echo 0)

# ══════════════════════════════════════════════════════════════
echo ""
echo "=== 1d. init_project() adds MemKernel MCP when available ==="

MEM_INIT_DIR="$TEST_TMPDIR/project-init-memkernel"
mkdir -p "$MEM_INIT_DIR"
_ORIG_PATH="$PATH"
PATH="$FAKE_MEMKERNEL_BIN:$PATH"
echo "y" | init_project "ml-rag" "$MEM_INIT_DIR" > /dev/null 2>&1
PATH="$_ORIG_PATH"

assert_file_exists "settings.local.json created by init with memkernel available" "$MEM_INIT_DIR/.claude/settings.local.json"
if command -v jq &>/dev/null; then
  MEMKERNEL_PRESENT=$(jq -r '.mcpServers | has("memkernel")' "$MEM_INIT_DIR/.claude/settings.local.json")
  MEMKERNEL_COMMAND=$(jq -r '.mcpServers.memkernel.command // empty' "$MEM_INIT_DIR/.claude/settings.local.json")
  MEMKERNEL_PROJECT_ID=$(jq -r '.mcpServers.memkernel.env.MEMKERNEL_PROJECT_ID // empty' "$MEM_INIT_DIR/.claude/settings.local.json")

  assert_eq "init adds mcpServers.memkernel" "true" "$MEMKERNEL_PRESENT"
  assert_eq "init configures memkernel command" "memkernel" "$MEMKERNEL_COMMAND"
  assert_ok "init sets MEMKERNEL_PROJECT_ID" $([[ -n "$MEMKERNEL_PROJECT_ID" ]] && echo 0 || echo 1)
else
  echo "  SKIP: jq not available for MemKernel init assertions"
fi

# ══════════════════════════════════════════════════════════════
echo ""
echo "=== 2. sync_project() detects template from template.json ==="

SYNC_DIR="$TEST_TMPDIR/project-sync"
mkdir -p "$SYNC_DIR/.claude/commands"
cp "$FAKE_TEMPLATES/ml-rag/CLAUDE.md" "$SYNC_DIR/CLAUDE.md"
# Write template.json manually (as init would)
cat > "$SYNC_DIR/.claude/template.json" << 'TMPL'
{
  "name": "ml-rag",
  "initialized": "2026-01-01T00:00:00Z",
  "templateHash": "old-hash"
}
TMPL

OUTPUT=$(sync_project "$SYNC_DIR" "0" 2>&1)
assert_contains "sync detects template from template.json" "$OUTPUT" "ml-rag"
assert_file_exists "remediation.json synced" "$SYNC_DIR/.claude/remediation.json"
assert_file_exists "eval.md command synced" "$SYNC_DIR/.claude/commands/eval.md"

# ══════════════════════════════════════════════════════════════
echo ""
echo "=== 2b. sync_project() merges MemKernel MCP into settings.local.json ==="

SYNC_MEM_DIR="$TEST_TMPDIR/project-sync-memkernel"
mkdir -p "$SYNC_MEM_DIR/.claude/commands"
cp "$FAKE_TEMPLATES/ml-rag/CLAUDE.md" "$SYNC_MEM_DIR/CLAUDE.md"
cat > "$SYNC_MEM_DIR/.claude/template.json" << 'TMPL'
{
  "name": "ml-rag",
  "initialized": "2026-01-01T00:00:00Z",
  "templateHash": "old-hash"
}
TMPL
cat > "$SYNC_MEM_DIR/.claude/settings.local.json" << 'SETTINGS'
{
  "permissions": {
    "allow": [
      "Bash(echo hello)"
    ]
  },
  "mcpServers": {
    "other": {
      "command": "other-server"
    }
  }
}
SETTINGS

_ORIG_PATH="$PATH"
PATH="$FAKE_MEMKERNEL_BIN:$PATH"
OUTPUT=$(sync_project "$SYNC_MEM_DIR" "0" 2>&1)
PATH="$_ORIG_PATH"
assert_contains "sync reports MemKernel settings update" "$OUTPUT" ".claude/settings.local.json"

if command -v jq &>/dev/null; then
  PRESERVED_ALLOW=$(jq -r '.permissions.allow[0] // empty' "$SYNC_MEM_DIR/.claude/settings.local.json")
  OTHER_SERVER=$(jq -r '.mcpServers.other.command // empty' "$SYNC_MEM_DIR/.claude/settings.local.json")
  MEMKERNEL_PRESENT=$(jq -r '.mcpServers | has("memkernel")' "$SYNC_MEM_DIR/.claude/settings.local.json")
  MEMKERNEL_PROJECT_ID=$(jq -r '.mcpServers.memkernel.env.MEMKERNEL_PROJECT_ID // empty' "$SYNC_MEM_DIR/.claude/settings.local.json")

  assert_eq "sync preserves existing permission entry" "Bash(echo hello)" "$PRESERVED_ALLOW"
  assert_eq "sync preserves existing mcp server entries" "other-server" "$OTHER_SERVER"
  assert_eq "sync adds memkernel mcp server" "true" "$MEMKERNEL_PRESENT"
  assert_ok "sync sets MEMKERNEL_PROJECT_ID" $([[ -n "$MEMKERNEL_PROJECT_ID" ]] && echo 0 || echo 1)

  _ORIG_PATH="$PATH"
  PATH="$FAKE_MEMKERNEL_BIN:$PATH"
  sync_project "$SYNC_MEM_DIR" "0" > /dev/null 2>&1
  PATH="$_ORIG_PATH"

  MEMKERNEL_COUNT=$(jq '[.mcpServers | keys[] | select(. == "memkernel")] | length' "$SYNC_MEM_DIR/.claude/settings.local.json")
  assert_eq "sync remains idempotent for memkernel entry" "1" "$MEMKERNEL_COUNT"
else
  echo "  SKIP: jq not available for MemKernel sync assertions"
fi

# ══════════════════════════════════════════════════════════════
echo ""
echo "=== 3. sync preserves initialized timestamp ==="

if command -v jq &>/dev/null && [[ -f "$SYNC_DIR/.claude/template.json" ]]; then
  PRESERVED_INIT=$(jq -r '.initialized' "$SYNC_DIR/.claude/template.json")
  LAST_SYNCED=$(jq -r '.lastSynced' "$SYNC_DIR/.claude/template.json")

  assert_eq "initialized preserved after sync" "2026-01-01T00:00:00Z" "$PRESERVED_INIT"
  assert_ok "lastSynced field added" $([[ -n "$LAST_SYNCED" && "$LAST_SYNCED" != "null" ]] && echo 0 || echo 1)
  assert_ok "lastSynced differs from initialized" $([[ "$LAST_SYNCED" != "$PRESERVED_INIT" ]] && echo 0 || echo 1)
else
  echo "  SKIP: jq not available"
fi

# ══════════════════════════════════════════════════════════════
echo ""
echo "=== 4. sync_project() infers template from heading (backfill) ==="

INFER_DIR="$TEST_TMPDIR/project-infer"
mkdir -p "$INFER_DIR"
# Copy CLAUDE.md but no template.json
cp "$FAKE_TEMPLATES/ml-rag/CLAUDE.md" "$INFER_DIR/CLAUDE.md"

OUTPUT=$(sync_project "$INFER_DIR" "0" 2>&1)
assert_contains "sync infers template from heading" "$OUTPUT" "inferred 'ml-rag'"
assert_file_exists "template.json created after inference" "$INFER_DIR/.claude/template.json"

if command -v jq &>/dev/null; then
  INFERRED_NAME=$(jq -r '.name' "$INFER_DIR/.claude/template.json")
  assert_eq "inferred template name is ml-rag" "ml-rag" "$INFERRED_NAME"
fi

# ══════════════════════════════════════════════════════════════
echo ""
echo "=== 5. infer_template() only does exact heading match ==="

# Edited heading (changed subtitle) should NOT match — avoids ambiguity
# when multiple templates share a prefix (e.g. "# ML/AI")
EDITED_DIR="$TEST_TMPDIR/project-edited-heading"
mkdir -p "$EDITED_DIR"
cat > "$EDITED_DIR/CLAUDE.md" << 'EOF'
# ML/AI — My Custom RAG Project

## Stack
- Python 3.11+
EOF

INFERRED=$(infer_template "$EDITED_DIR" 2>/dev/null) || INFERRED=""
assert_ok "edited heading returns empty (no fuzzy match)" $([[ -z "$INFERRED" ]] && echo 0 || echo 1)

# Exact heading should still match
EXACT_DIR="$TEST_TMPDIR/project-exact-heading"
mkdir -p "$EXACT_DIR"
cp "$FAKE_TEMPLATES/ml-rag/CLAUDE.md" "$EXACT_DIR/CLAUDE.md"
INFERRED=$(infer_template "$EXACT_DIR" 2>/dev/null) || INFERRED=""
assert_eq "exact heading matches ml-rag" "ml-rag" "$INFERRED"

# Completely unrecognizable heading should fail
UNKNOWN_DIR="$TEST_TMPDIR/project-unknown"
mkdir -p "$UNKNOWN_DIR"
echo "# Something Completely Different" > "$UNKNOWN_DIR/CLAUDE.md"
INFERRED=$(infer_template "$UNKNOWN_DIR" 2>/dev/null) || INFERRED=""
assert_ok "unrecognizable heading returns empty" $([[ -z "$INFERRED" ]] && echo 0 || echo 1)

# ══════════════════════════════════════════════════════════════
echo ""
echo "=== 6. sync_project() --dry-run does not modify files ==="

DRYRUN_DIR="$TEST_TMPDIR/project-dryrun"
mkdir -p "$DRYRUN_DIR/.claude"
cp "$FAKE_TEMPLATES/ml-rag/CLAUDE.md" "$DRYRUN_DIR/CLAUDE.md"
cat > "$DRYRUN_DIR/.claude/template.json" << 'TMPL'
{
  "name": "ml-rag",
  "initialized": "2026-01-01T00:00:00Z",
  "templateHash": "old-hash"
}
TMPL

OUTPUT=$(sync_project "$DRYRUN_DIR" "1" 2>&1)
assert_contains "dry-run mentions would be updated" "$OUTPUT" "would be updated"
assert_file_not_exists "remediation.json NOT created in dry-run" "$DRYRUN_DIR/.claude/remediation.json"

# template.json should not be rewritten in dry-run
if command -v jq &>/dev/null; then
  DRY_HASH=$(jq -r '.templateHash' "$DRYRUN_DIR/.claude/template.json")
  assert_eq "template.json hash unchanged in dry-run" "old-hash" "$DRY_HASH"
fi

# ══════════════════════════════════════════════════════════════
echo ""
echo "=== 7. sync_project() detects already-up-to-date project ==="

UPTODATE_DIR="$TEST_TMPDIR/project-uptodate"
mkdir -p "$UPTODATE_DIR/.claude/commands"
cp "$FAKE_TEMPLATES/ml-rag/CLAUDE.md" "$UPTODATE_DIR/CLAUDE.md"
cp "$FAKE_TEMPLATES/ml-rag/commands/"*.md "$UPTODATE_DIR/.claude/commands/"
cp "$FAKE_TEMPLATES/ml-rag/.claude/remediation.json" "$UPTODATE_DIR/.claude/remediation.json"
cat > "$UPTODATE_DIR/.claude/template.json" << 'TMPL'
{
  "name": "ml-rag",
  "initialized": "2026-01-01T00:00:00Z",
  "templateHash": "current"
}
TMPL

OUTPUT=$(sync_project "$UPTODATE_DIR" "0" 2>&1)
assert_contains "up-to-date project reports no changes" "$OUTPUT" "Already up to date"

# ══════════════════════════════════════════════════════════════
echo ""
echo "=== 8. compute_template_hash() returns stable hash ==="

HASH1=$(compute_template_hash "$FAKE_TEMPLATES/ml-rag/CLAUDE.md")
HASH2=$(compute_template_hash "$FAKE_TEMPLATES/ml-rag/CLAUDE.md")
assert_eq "same file produces same hash" "$HASH1" "$HASH2"
assert_ok "hash is not empty" $([[ -n "$HASH1" ]] && echo 0 || echo 1)
assert_ok "hash is not 'unknown'" $([[ "$HASH1" != "unknown" ]] && echo 0 || echo 1)

HASH3=$(compute_template_hash "$FAKE_TEMPLATES/ml-app/CLAUDE.md")
assert_ok "different files produce different hashes" $([[ "$HASH1" != "$HASH3" ]] && echo 0 || echo 1)

# ══════════════════════════════════════════════════════════════
echo ""
echo "=== 9. sync_project() syncs updated commands ==="

CMDSYNC_DIR="$TEST_TMPDIR/project-cmdsync"
mkdir -p "$CMDSYNC_DIR/.claude/commands"
cp "$FAKE_TEMPLATES/ml-rag/CLAUDE.md" "$CMDSYNC_DIR/CLAUDE.md"
cat > "$CMDSYNC_DIR/.claude/template.json" << 'TMPL'
{"name": "ml-rag", "initialized": "2026-01-01T00:00:00Z", "templateHash": "x"}
TMPL
# Write an outdated command
echo "Old content" > "$CMDSYNC_DIR/.claude/commands/eval.md"

OUTPUT=$(sync_project "$CMDSYNC_DIR" "0" 2>&1)
assert_contains "updated command detected" "$OUTPUT" "[upd] .claude/commands/eval.md"

SYNCED_CONTENT=$(cat "$CMDSYNC_DIR/.claude/commands/eval.md")
EXPECTED_CONTENT=$(cat "$FAKE_TEMPLATES/ml-rag/commands/eval.md")
assert_eq "command content updated to template version" "$EXPECTED_CONTENT" "$SYNCED_CONTENT"

# ══════════════════════════════════════════════════════════════
echo ""
echo "=== 10. sync error on missing template ==="

BADTMPL_DIR="$TEST_TMPDIR/project-badtmpl"
mkdir -p "$BADTMPL_DIR/.claude"
echo '{"name": "nonexistent-template"}' > "$BADTMPL_DIR/.claude/template.json"

OUTPUT=$(sync_project "$BADTMPL_DIR" "0" 2>&1) || true
assert_contains "error on missing template" "$OUTPUT" "not found"

# ══════════════════════════════════════════════════════════════
echo ""
echo "=== 11. setup.sh --sync prunes retired templates ==="

# Build a fake HOME with a stale template that doesn't exist in the repo
FAKE_HOME="$TEST_TMPDIR/fake-home"
FAKE_CLAUDE="$FAKE_HOME/.claude"
FAKE_INSTALLED="$FAKE_CLAUDE/templates"
mkdir -p "$FAKE_INSTALLED/ml-rag/commands"
mkdir -p "$FAKE_INSTALLED/retired-template/commands"
echo "# ML/AI — RAG + Knowledge Graph" > "$FAKE_INSTALLED/ml-rag/CLAUDE.md"
echo "# Retired Stack" > "$FAKE_INSTALLED/retired-template/CLAUDE.md"
echo "old command" > "$FAKE_INSTALLED/retired-template/commands/old.md"

# Run setup.sh --sync with HOME overridden so it writes to our fake dir.
# Also create minimal files setup.sh expects (settings.json, hooks, etc.)
mkdir -p "$FAKE_CLAUDE/hooks" "$FAKE_CLAUDE/agents" "$FAKE_CLAUDE/commands" "$FAKE_CLAUDE/rules" "$FAKE_CLAUDE/rules-library"
echo '{}' > "$FAKE_CLAUDE/settings.json"
mkdir -p "$FAKE_HOME/.local/bin"
HOME="$FAKE_HOME" bash "$REPO_DIR/adapters/claude-code/setup.sh" --sync > /dev/null 2>&1

assert_ok "retired template pruned" $([[ ! -d "$FAKE_INSTALLED/retired-template" ]] && echo 0 || echo 1)
assert_ok "current template preserved" $([[ -d "$FAKE_INSTALLED/ml-rag" ]] && echo 0 || echo 1)
assert_file_exists "current template CLAUDE.md refreshed" "$FAKE_INSTALLED/ml-rag/CLAUDE.md"
assert_file_exists "--sync installs global commands" "$FAKE_CLAUDE/commands/list-agents.md"

# ══════════════════════════════════════════════════════════════
echo ""
echo "=== 12. dry-run inference message says 'run without --dry-run' ==="

DRYINFER_DIR="$TEST_TMPDIR/project-dryinfer"
mkdir -p "$DRYINFER_DIR"
cp "$FAKE_TEMPLATES/ml-rag/CLAUDE.md" "$DRYINFER_DIR/CLAUDE.md"

OUTPUT=$(sync_project "$DRYINFER_DIR" "1" 2>&1)
assert_contains "dry-run inference says run without --dry-run" "$OUTPUT" "Run without --dry-run"
assert_file_not_exists "template.json NOT created in dry-run inference" "$DRYINFER_DIR/.claude/template.json"

# ══════════════════════════════════════════════════════════════
echo ""
echo "=== 13. scripts/setup.sh --sync --claude-code forwards --sync ==="

WRAPPER_HOME="$TEST_TMPDIR/wrapper-home"
WRAPPER_CLAUDE="$WRAPPER_HOME/.claude"
WRAPPER_INSTALLED="$WRAPPER_CLAUDE/templates"
mkdir -p "$WRAPPER_INSTALLED/retired-wrapper-template/commands"
echo "# Retired" > "$WRAPPER_INSTALLED/retired-wrapper-template/CLAUDE.md"
mkdir -p "$WRAPPER_CLAUDE/hooks" "$WRAPPER_CLAUDE/agents" "$WRAPPER_CLAUDE/commands"
mkdir -p "$WRAPPER_CLAUDE/rules" "$WRAPPER_CLAUDE/rules-library"
echo '{}' > "$WRAPPER_CLAUDE/settings.json"
mkdir -p "$WRAPPER_HOME/.local/bin"

HOME="$WRAPPER_HOME" bash "$REPO_DIR/scripts/setup.sh" --sync --claude-code > /dev/null 2>&1

assert_ok "wrapper --sync prunes retired template" $([[ ! -d "$WRAPPER_INSTALLED/retired-wrapper-template" ]] && echo 0 || echo 1)
assert_ok "wrapper --sync deploys current template" $([[ -d "$WRAPPER_INSTALLED/ml-rag" ]] && echo 0 || echo 1)

# ══════════════════════════════════════════════════════════════
echo ""
echo "=== 14. sync_project() works without jq ==="

NOJQ_DIR="$TEST_TMPDIR/project-nojq"
mkdir -p "$NOJQ_DIR/.claude"
cp "$FAKE_TEMPLATES/ml-rag/CLAUDE.md" "$NOJQ_DIR/CLAUDE.md"
cat > "$NOJQ_DIR/.claude/template.json" << 'TMPL'
{
  "name": "ml-rag",
  "initialized": "2025-06-15T00:00:00Z",
  "templateHash": "old"
}
TMPL

# Simulate no-jq by overriding command_exists to reject jq
eval 'original_command_exists() { command -v "$1" >/dev/null 2>&1; }'
eval 'command_exists() { [[ "$1" == "jq" ]] && return 1; original_command_exists "$1"; }'

OUTPUT=$(sync_project "$NOJQ_DIR" "0" 2>&1)
assert_contains "sync works without jq" "$OUTPUT" "ml-rag"

# Verify initialized was preserved via grep fallback
WRITTEN_INIT=$(grep -o '"initialized"[[:space:]]*:[[:space:]]*"[^"]*"' "$NOJQ_DIR/.claude/template.json" 2>/dev/null | head -1 | sed 's/.*"initialized"[[:space:]]*:[[:space:]]*"//; s/"//')
assert_eq "initialized preserved without jq" "2025-06-15T00:00:00Z" "$WRITTEN_INIT"

# Restore real command_exists
eval 'command_exists() { command -v "$1" >/dev/null 2>&1; }'

# ══════════════════════════════════════════════════════════════
echo ""
echo "=== 15. sync_project() handles extra top-level template subdirs ==="

# Add a fake domain-pack-shaped template to the fixture: in addition to
# CLAUDE.md / commands / .claude, it ships content/ and python-wrapper/.
# Sync must add new files and MUST NOT overwrite consumer-customized ones.
mkdir -p "$FAKE_TEMPLATES/dp-fake/commands"
mkdir -p "$FAKE_TEMPLATES/dp-fake/content"
mkdir -p "$FAKE_TEMPLATES/dp-fake/python-wrapper/src/dp_fake"
cat > "$FAKE_TEMPLATES/dp-fake/CLAUDE.md" << 'EOF'
# Fake Domain Pack
EOF
cat > "$FAKE_TEMPLATES/dp-fake/commands/team-review.md" << 'EOF'
Team review for fake domain pack
EOF
cat > "$FAKE_TEMPLATES/dp-fake/content/manifest.yaml" << 'EOF'
name: fake-pack
version: 0.1.0
EOF
cat > "$FAKE_TEMPLATES/dp-fake/content/data.tbx" << 'EOF'
<tbx>shipped sample</tbx>
EOF
cat > "$FAKE_TEMPLATES/dp-fake/python-wrapper/setup.py" << 'EOF'
# template scaffold
print("template")
EOF
cat > "$FAKE_TEMPLATES/dp-fake/python-wrapper/src/dp_fake/__init__.py" << 'EOF'
# template loader
EOF

DP_DIR="$TEST_TMPDIR/project-dp"
mkdir -p "$DP_DIR/.claude/commands"
mkdir -p "$DP_DIR/content"
mkdir -p "$DP_DIR/python-wrapper/src/dp_fake"
cp "$FAKE_TEMPLATES/dp-fake/CLAUDE.md" "$DP_DIR/CLAUDE.md"
cp "$FAKE_TEMPLATES/dp-fake/commands/team-review.md" "$DP_DIR/.claude/commands/team-review.md"
# Consumer-customized content (their own pack data) — sync MUST preserve.
cat > "$DP_DIR/content/manifest.yaml" << 'EOF'
name: my-real-pack
version: 2.0.0
EOF
cat > "$DP_DIR/content/data.tbx" << 'EOF'
<tbx>my real content</tbx>
EOF
# Consumer customized python wrapper — sync MUST preserve.
cat > "$DP_DIR/python-wrapper/src/dp_fake/__init__.py" << 'EOF'
# my customized loader
EOF
cat > "$DP_DIR/.claude/template.json" << 'TMPL'
{
  "name": "dp-fake",
  "initialized": "2026-01-01T00:00:00Z",
  "templateHash": "current"
}
TMPL

OUTPUT=$(sync_project "$DP_DIR" "0" 2>&1)

# python-wrapper/setup.py is missing in the project — sync should ADD it.
assert_ok "extra-dir new file added (setup.py)" \
  $([[ -f "$DP_DIR/python-wrapper/setup.py" ]] && echo 0 || echo 1)

# Consumer-customized content/manifest.yaml must NOT be overwritten.
PROJECT_MANIFEST=$(cat "$DP_DIR/content/manifest.yaml")
assert_contains "consumer manifest preserved" "$PROJECT_MANIFEST" "my-real-pack"

# Consumer-customized python loader must NOT be overwritten.
PROJECT_LOADER=$(cat "$DP_DIR/python-wrapper/src/dp_fake/__init__.py")
assert_contains "consumer loader preserved" "$PROJECT_LOADER" "my customized loader"

# Sync output should flag the diff for consumer-owned files (not silent overwrite).
assert_contains "sync reports diff for content/manifest.yaml" "$OUTPUT" "content/manifest.yaml"

# ══════════════════════════════════════════════════════════════
echo ""
echo "=== 16. claude-code sync --dry-run forwards --dry-run through launcher ==="

# Regression for the launcher's top-level argument parser. The earlier
# catch-all forwarded every unknown --flag to CLAUDE_ARGS *before*
# subcommand dispatch, which stole --dry-run from `sync` and --license
# from `init`. Tests 1-15 above call sync_project() directly after
# sourcing the function definitions — they bypass the dispatch loop
# entirely. This test runs the launcher as a subprocess so the real
# parsing path is exercised end to end.

LAUNCHER_DR_DIR="$TEST_TMPDIR/launcher-dryrun"
mkdir -p "$LAUNCHER_DR_DIR/.claude"
cp "$FAKE_TEMPLATES/ml-rag/CLAUDE.md" "$LAUNCHER_DR_DIR/CLAUDE.md"
cat > "$LAUNCHER_DR_DIR/.claude/template.json" << 'TMPL'
{
  "name": "ml-rag",
  "initialized": "2026-01-01T00:00:00Z",
  "templateHash": "old-hash"
}
TMPL

# Fake HOME so the launcher's hardcoded TEMPLATES_DIR resolves to our
# fixture rather than the real ~/.claude.
LAUNCHER_HOME="$TEST_TMPDIR/launcher-home"
mkdir -p "$LAUNCHER_HOME/.claude/templates"
cp -r "$FAKE_TEMPLATES/ml-rag" "$LAUNCHER_HOME/.claude/templates/ml-rag"

OUTPUT=$(HOME="$LAUNCHER_HOME" bash "$LAUNCHER" sync --dry-run "$LAUNCHER_DR_DIR" 2>&1 || true)
assert_contains "claude-code sync --dry-run reaches sync parser" "$OUTPUT" "would be updated"
assert_file_not_exists "claude-code sync --dry-run does not create remediation.json" \
  "$LAUNCHER_DR_DIR/.claude/remediation.json"

# Hash check without depending on jq — grep the literal value out.
POST_HASH=$(grep -o '"templateHash"[[:space:]]*:[[:space:]]*"[^"]*"' \
  "$LAUNCHER_DR_DIR/.claude/template.json" | sed 's/.*"\([^"]*\)"$/\1/')
assert_eq "claude-code sync --dry-run leaves template.json hash unchanged" "old-hash" "$POST_HASH"

# ══════════════════════════════════════════════════════════════
echo ""
echo "=== 17. claude-code init --license reaches init parser ==="

# Companion regression to test 16: the same catch-all bug consumed
# --license before init's parser ran. Drive the launcher with a bare
# `--license` (no value) and assert init's own validator fires
# ("--license requires a value"). With the bug, the global parser
# would have eaten --license and init would error out elsewhere
# (template-not-found or missing project type) instead.
LAUNCHER_INIT_HOME="$TEST_TMPDIR/launcher-init-home"
mkdir -p "$LAUNCHER_INIT_HOME/.claude/templates"

INIT_OUTPUT=$(HOME="$LAUNCHER_INIT_HOME" bash "$LAUNCHER" init python --license 2>&1 || true)
assert_contains "claude-code init --license validation reaches init parser" \
  "$INIT_OUTPUT" "--license requires a value"

# ══════════════════════════════════════════════════════════════
echo "=== 18. permission profiles (init tiers + switch + drift) ==="

# Resolve profiles from the repo (the launcher default is ~/.claude/permissions,
# populated by setup.sh --sync; tests point straight at the source).
PERMISSIONS_DIR="$REPO_DIR/adapters/claude-code/permissions"

# 18a. default tier writes no settings.json; tier recorded
PD="$TEST_TMPDIR/perm-default"
mkdir -p "$PD"
PERM_TIER="default"; YES_DANGEROUS=0
echo "y" | init_project "ml-rag" "$PD" > /dev/null 2>&1
assert_file_not_exists "default tier writes no settings.json" "$PD/.claude/settings.json"
assert_eq "default tier recorded in template.json" "default" \
  "$(jq -r '.permissions' "$PD/.claude/template.json" 2>/dev/null)"

# 18b. balanced tier: settings.json with dontAsk + allow/deny; tier recorded
PB="$TEST_TMPDIR/perm-balanced"
mkdir -p "$PB"
PERM_TIER="balanced"; YES_DANGEROUS=0
echo "y" | init_project "ml-rag" "$PB" > /dev/null 2>&1
assert_file_exists "balanced writes settings.json" "$PB/.claude/settings.json"
assert_eq "balanced defaultMode is dontAsk" "dontAsk" \
  "$(jq -r '.permissions.defaultMode' "$PB/.claude/settings.json" 2>/dev/null)"
jq -e . "$PB/.claude/settings.json" > /dev/null 2>&1
assert_ok "balanced settings.json is valid JSON" $?
assert_contains "balanced denies .env read" \
  "$(jq -c '.permissions.deny' "$PB/.claude/settings.json" 2>/dev/null)" "Read(./.env)"
assert_eq "balanced tier recorded in template.json" "balanced" \
  "$(jq -r '.permissions' "$PB/.claude/template.json" 2>/dev/null)"

# 18c. per-stack deny-extras merged for the template type; idempotent
PE="$TEST_TMPDIR/perm-extras"
mkdir -p "$PE/.claude"
echo '{"name":"web-dynamic"}' > "$PE/.claude/template.json"
apply_permission_profile "$PE" "balanced" "web-dynamic" "0" > /dev/null 2>&1
assert_contains "web-dynamic deny-extras applied" \
  "$(jq -c '.permissions.deny' "$PE/.claude/settings.json" 2>/dev/null)" "npx prisma db push"
EXTRAS_BEFORE=$(jq '.permissions.deny | length' "$PE/.claude/settings.json" 2>/dev/null)
apply_permission_profile "$PE" "balanced" "web-dynamic" "0" > /dev/null 2>&1
EXTRAS_AFTER=$(jq '.permissions.deny | length' "$PE/.claude/settings.json" 2>/dev/null)
assert_eq "balanced apply is idempotent (deny length stable)" "$EXTRAS_BEFORE" "$EXTRAS_AFTER"

# 18d. merge never clobbers unrelated settings.json keys / user entries
PC="$TEST_TMPDIR/perm-clobber"
mkdir -p "$PC/.claude"
echo '{"name":"ml-rag"}' > "$PC/.claude/template.json"
echo '{"statusLine":{"type":"command","command":"x"},"permissions":{"allow":["Bash(mycustom:*)"]}}' \
  > "$PC/.claude/settings.json"
apply_permission_profile "$PC" "balanced" "ml-rag" "0" > /dev/null 2>&1
assert_eq "unrelated settings.json key preserved" "command" \
  "$(jq -r '.statusLine.type' "$PC/.claude/settings.json" 2>/dev/null)"
assert_contains "user allow entry preserved on merge" \
  "$(jq -c '.permissions.allow' "$PC/.claude/settings.json" 2>/dev/null)" "Bash(mycustom:*)"

# 18e. relaxed: refused without --yes-dangerous; with it, env + dropped
#      env-read denies + kept guardrails + never bypassPermissions
PR="$TEST_TMPDIR/perm-relaxed"
mkdir -p "$PR/.claude"
echo '{"name":"ml-rag"}' > "$PR/.claude/template.json"
apply_permission_profile "$PR" "relaxed" "ml-rag" "0" < /dev/null > /dev/null 2>&1
assert_eq "relaxed refused without confirmation (non-TTY)" "1" "$?"
assert_file_not_exists "relaxed refusal writes nothing" "$PR/.claude/settings.json"
apply_permission_profile "$PR" "relaxed" "ml-rag" "1" > /dev/null 2>&1
assert_eq "relaxed sets HOOK_GIT_ALLOW" "true" \
  "$(jq -r '.env.HOOK_GIT_ALLOW' "$PR/.claude/settings.json" 2>/dev/null)"
assert_eq "relaxed sets HOOK_PROTECT_ALLOW" "true" \
  "$(jq -r '.env.HOOK_PROTECT_ALLOW' "$PR/.claude/settings.json" 2>/dev/null)"
assert_eq "relaxed drops env-read denies" "0" \
  "$(jq '[.permissions.deny[] | select(startswith("Read(./.env"))] | length' "$PR/.claude/settings.json" 2>/dev/null)"
assert_eq "relaxed keeps rm -rf guardrail" "1" \
  "$(jq '[.permissions.deny[] | select(. == "Bash(rm -rf:*)")] | length' "$PR/.claude/settings.json" 2>/dev/null)"
assert_eq "relaxed never uses bypassPermissions" "dontAsk" \
  "$(jq -r '.permissions.defaultMode' "$PR/.claude/settings.json" 2>/dev/null)"

# 18f. permissions default strips managed keys, preserves user customizations
PS="$TEST_TMPDIR/perm-strip"
mkdir -p "$PS/.claude"
echo '{"name":"ml-rag"}' > "$PS/.claude/template.json"
apply_permission_profile "$PS" "balanced" "ml-rag" "0" > /dev/null 2>&1
jq '.permissions.allow += ["Bash(mycustom:*)"]' "$PS/.claude/settings.json" > "$PS/tmp.json" \
  && mv "$PS/tmp.json" "$PS/.claude/settings.json"
strip_permission_profile "$PS" > /dev/null 2>&1
assert_eq "strip removes defaultMode" "null" \
  "$(jq -r '.permissions.defaultMode // "null"' "$PS/.claude/settings.json" 2>/dev/null)"
assert_contains "strip preserves user custom allow" \
  "$(jq -c '.permissions.allow // []' "$PS/.claude/settings.json" 2>/dev/null)" "Bash(mycustom:*)"
assert_eq "strip records default tier" "default" \
  "$(jq -r '.permissions' "$PS/.claude/template.json" 2>/dev/null)"

# 18g. dispatch: unknown tier + relaxed-without-flag refused via the launcher
PERM_HOME="$TEST_TMPDIR/perm-launcher-home"
mkdir -p "$PERM_HOME/.claude/permissions/deny-extras"
cp "$REPO_DIR/adapters/claude-code/permissions/"*.json "$PERM_HOME/.claude/permissions/" 2>/dev/null || true
cp "$REPO_DIR/adapters/claude-code/permissions/deny-extras/"*.json "$PERM_HOME/.claude/permissions/deny-extras/" 2>/dev/null || true
PDIS="$TEST_TMPDIR/perm-dispatch"
mkdir -p "$PDIS/.claude"
echo '{"name":"ml-rag"}' > "$PDIS/.claude/template.json"
UNKNOWN_OUT=$(HOME="$PERM_HOME" bash "$LAUNCHER" permissions bogus "$PDIS" 2>&1 || true)
assert_contains "unknown tier rejected by permissions subcommand" "$UNKNOWN_OUT" "unknown permission tier"
RELAXED_OUT=$(HOME="$PERM_HOME" bash "$LAUNCHER" permissions relaxed "$PDIS" < /dev/null 2>&1 || true)
assert_contains "launcher relaxed refused without --yes-dangerous" "$RELAXED_OUT" "Refusing to write 'relaxed'"

# 18h. sync reports permission-profile drift (report only, no auto-apply)
PDR="$TEST_TMPDIR/perm-drift"
mkdir -p "$PDR/.claude"
echo '{"name":"ml-rag","permissions":"balanced"}' > "$PDR/.claude/template.json"
DRIFT_OUT=$(sync_project "$PDR" 1 2>&1 || true)
assert_contains "sync reports permission-profile drift" "$DRIFT_OUT" "[drift]"
assert_file_not_exists "sync drift is report-only (wrote no settings.json)" "$PDR/.claude/settings.json"

# 18i-l. Explicitly requested tiers fail LOUDLY at init (no misleading success).
# Drive the real launcher dispatch with a freshly-synced HOME (templates +
# permissions + launcher installed).
INIT_HOME="$TEST_TMPDIR/perm-init-home"
HOME="$INIT_HOME" bash "$REPO_DIR/adapters/claude-code/setup.sh" --sync > /dev/null 2>&1

# 18i. --permissions bogus: nonzero exit, no project, actionable message
BOGUS_PROJ="$TEST_TMPDIR/proj-bogus"
BOGUS_OUT=$(HOME="$INIT_HOME" bash "$LAUNCHER" init web-dynamic "$BOGUS_PROJ" --permissions bogus 2>&1)
BOGUS_RC=$?
[[ "$BOGUS_RC" -ne 0 ]]; assert_ok "init --permissions bogus exits nonzero" "$?"
assert_contains "bogus tier names the error" "$BOGUS_OUT" "unknown permission tier"
assert_file_not_exists "bogus tier created no project" "$BOGUS_PROJ/CLAUDE.md"

# 18j. --permissions relaxed without TTY/--yes-dangerous: refused, no project,
#      and init does NOT claim success
RELAX_PROJ="$TEST_TMPDIR/proj-relaxed-init"
RELAX_INIT_OUT=$(HOME="$INIT_HOME" bash "$LAUNCHER" init web-dynamic "$RELAX_PROJ" --permissions relaxed < /dev/null 2>&1)
RELAX_INIT_RC=$?
[[ "$RELAX_INIT_RC" -ne 0 ]]; assert_ok "init --permissions relaxed (no TTY/flag) exits nonzero" "$?"
assert_file_not_exists "declined relaxed init created no project" "$RELAX_PROJ/CLAUDE.md"
if [[ "$RELAX_INIT_OUT" == *"Initialized '"* ]]; then
  echo "  FAIL: declined relaxed init still claimed success"; FAIL=$((FAIL + 1))
else
  echo "  PASS: declined relaxed init did not claim success"; PASS=$((PASS + 1))
fi

# 18k. --permissions balanced with the profile source unavailable: nonzero,
#      no project (explicit request must not silently degrade)
NOPERM_HOME="$TEST_TMPDIR/perm-noperm-home"
HOME="$NOPERM_HOME" bash "$REPO_DIR/adapters/claude-code/setup.sh" --sync > /dev/null 2>&1
rm -rf "$NOPERM_HOME/.claude/permissions"
NOPERM_PROJ="$TEST_TMPDIR/proj-noperm"
NOPERM_OUT=$(HOME="$NOPERM_HOME" bash "$LAUNCHER" init web-dynamic "$NOPERM_PROJ" --permissions balanced 2>&1)
NOPERM_RC=$?
[[ "$NOPERM_RC" -ne 0 ]]; assert_ok "init --permissions balanced with missing profile source exits nonzero" "$?"
assert_file_not_exists "missing-profile balanced init created no project" "$NOPERM_PROJ/CLAUDE.md"

# 18l. Positive control: an explicit valid balanced init still succeeds + applies
GOOD_PROJ="$TEST_TMPDIR/proj-good"
HOME="$INIT_HOME" bash "$LAUNCHER" init web-dynamic "$GOOD_PROJ" --permissions balanced > /dev/null 2>&1
GOOD_RC=$?
assert_eq "explicit valid balanced init succeeds" "0" "$GOOD_RC"
assert_eq "explicit balanced init applied dontAsk" "dontAsk" \
  "$(jq -r '.permissions.defaultMode' "$GOOD_PROJ/.claude/settings.json" 2>/dev/null)"

# 18m. A FRESH install (no --sync) delivers the profiles, so the documented
#      `cct permissions balanced` works on a new machine (#493). Every case
#      above reads the profiles from the repository or from a HOME built with
#      --sync, which is how a fresh install without them went unseen.
#      `./scripts/setup.sh --claude-code` runs this adapter script with no
#      arguments; calling it directly skips only the wiki tooling step.
FRESH_HOME="$TEST_TMPDIR/perm-fresh-home"
mkdir -p "$FRESH_HOME"
FRESH_RC=0
printf '2\n' | HOME="$FRESH_HOME" bash "$REPO_DIR/adapters/claude-code/setup.sh" \
  > "$TEST_TMPDIR/perm-fresh-install.log" 2>&1 || FRESH_RC=$?
assert_eq "a fresh install (no --sync) exits 0" "0" "$FRESH_RC"
# The CLAUDE.md it writes goes to every user: it names no developer.
assert_eq "a fresh install writes a CLAUDE.md that names nobody" "0" \
  "$(grep -ciE '@|developer:|## identity' "$FRESH_HOME/.claude/CLAUDE.md")"
assert_file_exists "a fresh install installs the balanced profile" \
  "$FRESH_HOME/.claude/permissions/balanced.json"
assert_file_exists "...the relaxed profile" "$FRESH_HOME/.claude/permissions/relaxed.json"
assert_file_exists "...and the per-stack deny extras" \
  "$FRESH_HOME/.claude/permissions/deny-extras/web-dynamic.json"

# The installed cct shim, the installed launcher, and nothing from the repo
# copy: exactly what a user types after the install.
FRESH_PROJ="$TEST_TMPDIR/proj-fresh"
FRESH_RUN=(env HOME="$FRESH_HOME" PATH="$FRESH_HOME/.local/bin:$PATH")
"${FRESH_RUN[@]}" cct init ml-rag "$FRESH_PROJ" < /dev/null > /dev/null 2>&1
FRESH_PERM_RC=0
FRESH_PERM_OUT=$("${FRESH_RUN[@]}" cct permissions balanced "$FRESH_PROJ" < /dev/null 2>&1) || FRESH_PERM_RC=$?
assert_eq "cct permissions balanced works right after a fresh install" "0" "$FRESH_PERM_RC"
assert_eq "...applies the balanced profile" "dontAsk" \
  "$(jq -r '.permissions.defaultMode' "$FRESH_PROJ/.claude/settings.json" 2>/dev/null)"
assert_eq "...and records the tier" "balanced" \
  "$(jq -r '.permissions' "$FRESH_PROJ/.claude/template.json" 2>/dev/null)"

# A profile file that is missing is reported as missing, with the command
# that installs it, not as an unknown tier.
rm "$FRESH_HOME/.claude/permissions/balanced.json"
FRESH_MISSING_OUT=$("${FRESH_RUN[@]}" cct permissions balanced "$FRESH_PROJ" < /dev/null 2>&1 || true)
assert_contains "a missing profile file is named as missing" "$FRESH_MISSING_OUT" \
  "permission profile 'balanced' not found"
[[ "$FRESH_MISSING_OUT" != *"unknown permission tier"* ]]
assert_ok "...and not reported as an unknown tier" "$?"

# 18n. The same fresh install delivers the project templates --sync does
#      (#498). The fresh path used to copy eleven templates by name, and only
#      the parts it named: ui-harness and domain-pack's .gitignore arrived only
#      with --sync. Both paths now call install_project_templates, so a --sync
#      over a copy of this home must leave the template tree as it was.
TPL_WANT=$(for d in "$SHARED_DIR"/templates/*/; do [[ -f "$d/PROJECT.md" ]] && basename "$d"; done | sort | tr '\n' ' ')
TPL_FRESH=$(for d in "$FRESH_HOME"/.claude/templates/*/; do [[ -f "$d/CLAUDE.md" ]] && basename "$d"; done | sort | tr '\n' ' ')
assert_eq "a fresh install installs every template folder that has a PROJECT.md" "$TPL_WANT" "$TPL_FRESH"
assert_file_exists "...ui-harness with its DESIGN.md" "$FRESH_HOME/.claude/templates/ui-harness/DESIGN.md"
assert_file_exists "...and domain-pack with its .gitignore" "$FRESH_HOME/.claude/templates/domain-pack/.gitignore"
TPL_SYNC_HOME="$TEST_TMPDIR/templates-sync-home"
cp -R "$FRESH_HOME" "$TPL_SYNC_HOME"
HOME="$TPL_SYNC_HOME" bash "$REPO_DIR/adapters/claude-code/setup.sh" --sync > /dev/null 2>&1
assert_eq "--sync over a fresh install leaves the template tree unchanged" "" \
  "$(diff -rq "$FRESH_HOME/.claude/templates" "$TPL_SYNC_HOME/.claude/templates" 2>&1)"

# 18o. Installing the add-on for the copy its instructions describe must not
#      make it a project type (#498): cct templates lists it apart from the
#      templates, and init refuses it with those copy steps.
TPL_LIST=$("${FRESH_RUN[@]}" cct templates < /dev/null 2>&1)
TPL_STACKS=$(sed -n '/^Available project templates:/,/^Available add-ons/p' <<< "$TPL_LIST")
TPL_ADDONS=$(sed -n '/^Available add-ons/,$p' <<< "$TPL_LIST")
assert_contains "cct templates lists ui-harness under the add-ons" "$TPL_ADDONS" "ui-harness"
assert_ok "...and not among the project templates" $([[ "$TPL_STACKS" != *ui-harness* ]] && echo 0 || echo 1)
ADDON_PROJ="$TEST_TMPDIR/proj-addon"
ADDON_RC=0
ADDON_OUT=$("${FRESH_RUN[@]}" cct init ui-harness "$ADDON_PROJ" < /dev/null 2>&1) || ADDON_RC=$?
assert_eq "cct init ui-harness is refused" "1" "$ADDON_RC"
assert_contains "...with the copy steps from its instructions" "$ADDON_OUT" \
  "cp -r ~/.claude/templates/ui-harness/harness"
assert_ok "...and creates nothing" $([[ ! -e "$ADDON_PROJ" ]] && echo 0 || echo 1)

# ══════════════════════════════════════════════════════════════
echo ""
echo "=== #212: setup.sh must never silently ignore a flag ==="
# ══════════════════════════════════════════════════════════════

# `--playwright` was accepted and dropped: the root parser's *) branch
# assigned it to PROJECT_DIR, so it became a phantom project dir while two
# docs told users it installs the Playwright MCP server. Worse than a
# rejection — the user believes it was installed.
PW_STUB="$TEST_TMPDIR/pw-stub"
mkdir -p "$PW_STUB/scripts" "$PW_STUB/adapters/claude-code"
cp "$REPO_DIR/scripts/setup.sh" "$PW_STUB/scripts/setup.sh"
printf '#!/usr/bin/env bash\nexit 0\n' > "$PW_STUB/scripts/generate.sh"
printf '#!/usr/bin/env bash\necho "ADAPTER-GOT: $*"\n' > "$PW_STUB/adapters/claude-code/setup.sh"

PW_OUT=$(cd "$PW_STUB" && bash scripts/setup.sh --claude-code --playwright 2>&1)
assert_contains "--playwright reaches the claude-code adapter" "$PW_OUT" "ADAPTER-GOT: --playwright"

# The REAL adapter rejects --playwright with --sync or --memkernel. The
# wrapper must reject it too, before regenerating everything and only then
# failing downstream. (An echo-only stub would happily "accept" the pair,
# which is exactly how this shipped claimed-but-broken.)
PW_RC=0; PW_OUT=$(cd "$PW_STUB" && bash scripts/setup.sh --claude-code --sync --playwright 2>&1) || PW_RC=$?
assert_eq "--playwright with --sync is rejected at the wrapper" "1" "$PW_RC"
assert_contains "rejection uses the adapter's own wording" "$PW_OUT" \
  "--playwright cannot be combined with --sync or --memkernel"
assert_eq "the wrapper rejects BEFORE regenerating" "0" \
  "$(printf '%s' "$PW_OUT" | grep -c 'Regenerating adapter configs' || true)"

PW_RC=0; PW_OUT=$(cd "$PW_STUB" && bash scripts/setup.sh --claude-code --playwright --memkernel 2>&1) || PW_RC=$?
assert_eq "--playwright with --memkernel is rejected too" "1" "$PW_RC"

# And the contract the wrapper is mirroring is real, not assumed: the actual
# adapter rejects the same pair. It fails on flag validation before doing any
# work, so this is safe to execute.
PW_RC=0; PW_OUT=$(bash "$REPO_DIR/adapters/claude-code/setup.sh" --sync --playwright 2>&1) || PW_RC=$?
assert_eq "the real adapter rejects --sync --playwright (contract check)" "1" "$PW_RC"
assert_contains "real adapter's message matches the wrapper's" "$PW_OUT" \
  "--playwright cannot be combined with --sync or --memkernel"

# The issue's EXACT documented command, with no tools detectable: it used to
# hit "No tools detected" and exit 0 — silently doing nothing, which is the
# whole bug one branch further along.
PW_EMPTY_HOME="$TEST_TMPDIR/empty-home"; mkdir -p "$PW_EMPTY_HOME"
PW_RC=0; PW_OUT=$(cd "$PW_STUB" && env HOME="$PW_EMPTY_HOME" PATH=/usr/bin:/bin bash scripts/setup.sh --playwright 2>&1) || PW_RC=$?
assert_eq "bare 'setup.sh --playwright' never exits 0 silently" "1" "$PW_RC"
assert_contains "bare --playwright explains what to run instead" "$PW_OUT" \
  "adapters/claude-code/setup.sh --playwright"

PW_OUT=$(cd "$PW_STUB" && bash scripts/setup.sh --claude-code 2>&1)
assert_eq "no phantom argument when the flag is absent" "1" \
  "$(printf '%s' "$PW_OUT" | grep -c 'ADAPTER-GOT: *$' || true)"

# A tool set that cannot carry the flag must say so, not drop it silently.
PW_RC=0; PW_OUT=$(cd "$PW_STUB" && bash scripts/setup.sh --codex --playwright 2>&1) || PW_RC=$?
assert_eq "--playwright with an unsupported tool exits nonzero" "1" "$PW_RC"
assert_contains "and points at the adapter" "$PW_OUT" "adapters/claude-code/setup.sh --playwright"

# The class defect: any unknown flag used to become PROJECT_DIR.
PW_RC=0; PW_OUT=$(cd "$PW_STUB" && bash scripts/setup.sh --nonsense 2>&1) || PW_RC=$?
assert_eq "an unknown flag exits nonzero instead of becoming a project dir" "1" "$PW_RC"
assert_contains "unknown-flag error names the flag" "$PW_OUT" "Unknown option: --nonsense"

# A real positional project dir still works.
PW_RC=0; (cd "$PW_STUB" && bash scripts/setup.sh --claude-code "$TEST_TMPDIR/some-proj" >/dev/null 2>&1) || PW_RC=$?
assert_eq "a positional project dir is still accepted" "0" "$PW_RC"

assert_contains "--playwright is documented in --help" \
  "$(cd "$PW_STUB" && bash scripts/setup.sh --help 2>&1)" "--playwright"

# The old CCT home (#411, #594): setup stops before it installs while an
# entry is only there; one in both homes is listed at the end, as not read;
# otherwise nothing at all. The stub gets the resolver and the command.
mkdir -p "$PW_STUB/scripts/lib"
cp "$REPO_DIR/scripts/lib/cct-home.sh" "$PW_STUB/scripts/lib/cct-home.sh"
cp "$REPO_DIR/scripts/cct-home.sh" "$PW_STUB/scripts/cct-home.sh"
HOME_STUB=$(mktemp -d)
PW_OUT=$(cd "$PW_STUB" && HOME="$HOME_STUB" CCT_HOME= bash scripts/setup.sh --claude-code 2>&1 || true)
assert_eq "a fresh home prints no Home line" "0" "$(grep -c 'Home:' <<<"$PW_OUT")"
mkdir -p "$HOME_STUB/.code-copilot-team"; printf 'x\n' > "$HOME_STUB/.code-copilot-team/providers.toml"
PW_RC=0; PW_OUT=$(cd "$PW_STUB" && HOME="$HOME_STUB" CCT_HOME= bash scripts/setup.sh --claude-code 2>&1) || PW_RC=$?
assert_eq "an entry only in the old home stops setup" "1" "$PW_RC"
assert_contains "...naming the migrate command" "$PW_OUT" "cct home migrate"
assert_contains "...and the entry" "$PW_OUT" "providers.toml"
assert_eq "...before an adapter runs" "0" "$(grep -c 'Setup complete' <<<"$PW_OUT")"
mkdir -p "$HOME_STUB/.cct"; printf 'y\n' > "$HOME_STUB/.cct/providers.toml"
PW_RC=0; PW_OUT=$(cd "$PW_STUB" && HOME="$HOME_STUB" CCT_HOME= bash scripts/setup.sh --claude-code 2>&1) || PW_RC=$?
assert_eq "an entry in both homes does not stop it" "0" "$PW_RC"
assert_contains "...and is listed as not read in the old one" "$(tr '\n' ' ' <<<"$PW_OUT")" "where they are not read:     providers.toml "
rm -r "$HOME_STUB"
# Finder writes .DS_Store into a folder it shows, after a migrate too.
HOME_STUB=$(mktemp -d); mkdir -p "$HOME_STUB/.code-copilot-team"
printf 'x\n' > "$HOME_STUB/.code-copilot-team/.DS_Store"
PW_RC=0; (cd "$PW_STUB" && HOME="$HOME_STUB" CCT_HOME= bash scripts/setup.sh --claude-code >/dev/null 2>&1) || PW_RC=$?
assert_eq "a .DS_Store left in the old home does not stop it" "0" "$PW_RC"
mkdir -p "$HOME_STUB/.cct"; printf 'x\n' > "$HOME_STUB/.cct/.DS_Store"
PW_OUT=$(cd "$PW_STUB" && HOME="$HOME_STUB" CCT_HOME= bash scripts/setup.sh --claude-code 2>&1 || true)
assert_eq "...nor, in both homes, is it listed as not read" "0" "$(grep -c 'DS_Store' <<<"$PW_OUT")"
printf 'p\n' > "$HOME_STUB/.code-copilot-team/providers.toml"
PW_RC=0; (cd "$PW_STUB" && HOME="$HOME_STUB" CCT_HOME= bash scripts/setup.sh --claude-code >/dev/null 2>&1) || PW_RC=$?
assert_eq "...while a real entry beside it still does" "1" "$PW_RC"
rm -r "$HOME_STUB"

# ══════════════════════════════════════════════════════════════
# setup.sh prompts when nobody can answer (#214 Phase 6.2)
#
# `read` at end-of-input returns non-zero, and setup.sh runs under `set -e`:
# on a headless machine without tmux (a container, a Codespace) the install
# stopped at "Install tmux now?" and exited 1, before the peer-review scripts.
# CI runners ship tmux, so only a function-level test reaches this path.
# ══════════════════════════════════════════════════════════════
echo ""
echo "=== setup.sh: prompts with no terminal ==="

SETUP_SH="$ADAPTER_DIR/setup.sh"
headless_install_backend() {   # <setup.sh to take the functions from>
  bash -c '
    set -e
    eval "$(sed -n "/^read_reply()/,/^}/p" "$1")"
    eval "$(sed -n "/^install_backend()/,/^}/p" "$1")"
    # A machine with apt-get but neither tmux nor Homebrew.
    command() {
      if [[ "$1" == "-v" ]]; then
        case "$2" in tmux|brew) return 1 ;; apt-get) return 0 ;; esac
      fi
      builtin command "$@"
    }
    install_backend tmux
    echo "REACHED_END"
  ' _ "$1" < /dev/null 2>&1
}

HEADLESS_RC=0; HEADLESS_OUT=$(headless_install_backend "$SETUP_SH") || HEADLESS_RC=$?
assert_eq "a missing backend does not end a headless install" "0" "$HEADLESS_RC"
assert_contains "it says how to install it later" "$HEADLESS_OUT" "[skip] Install later: sudo apt-get install tmux"
assert_contains "and the install carries on" "$HEADLESS_OUT" "REACHED_END"
assert_eq "every yes/no prompt goes through read_reply" "1" \
  "$(grep -c 'read -r REPLY' "$SETUP_SH" | tr -d ' ')"

# Ctrl-D at a real prompt is end-of-input too, and must not end the install
# either. The terminal check is forced to its interactive branch.
EOF_OUT=$(bash -c '
  set -e
  eval "$(sed -n "/^read_reply()/,/^}/p" "$1" | sed "s/^    if \[\[ ! -t 0 .*/    if false; then/")"
  read_reply
  echo "REPLY=$REPLY"
' _ "$SETUP_SH" < /dev/null 2>&1) || true
assert_eq "end-of-input at an interactive prompt answers no" "REPLY=n" "$EOF_OUT"

# ══════════════════════════════════════════════════════════════
# #481: peer review is the launcher's to switch on. Claude Code applies a
# settings env block over the environment it is started with, so a
# CCT_PEER_* key there replaced whatever --peer-review passed.
# ══════════════════════════════════════════════════════════════
echo ""
echo "=== setup.sh --sync and the peer-review settings keys (#481) ==="

peer_env_keys() {   # <settings.json> -> the CCT_PEER_* keys of its env block
  jq -r '[(.env // {}) | keys[] | select(startswith("CCT_PEER_"))] | sort | join(" ")' "$1" 2>/dev/null
}

assert_eq "--sync writes no peer-review key into a settings file" "" \
  "$(peer_env_keys "$FAKE_CLAUDE/settings.json")"

# A file an earlier setup wrote: its three defaults, beside other content.
PEER_OLD_HOME="$TEST_TMPDIR/peer-old-home"
mkdir -p "$PEER_OLD_HOME/.claude"
cat > "$PEER_OLD_HOME/.claude/settings.json" << 'JSON'
{
  "env": {
    "HOOK_EDIT_BLOCK": "true",
    "HOOK_STOP_BLOCK": "false",
    "CCT_PEER_REVIEW_ENABLED": "false",
    "CCT_PEER_PROVIDER": "",
    "CCT_PEER_TRIGGER": "phase-complete"
  },
  "permissions": {"allow": ["Bash(mycustom:*)"]}
}
JSON
PEER_OLD_OUT=$(HOME="$PEER_OLD_HOME" bash "$REPO_DIR/adapters/claude-code/setup.sh" --sync 2>&1)
assert_eq "--sync removes the peer-review defaults an earlier setup wrote" "" \
  "$(peer_env_keys "$PEER_OLD_HOME/.claude/settings.json")"
assert_contains "and says so" "$PEER_OLD_OUT" "Removed the peer-review defaults"
assert_eq "the other env keys stay" "true false" \
  "$(jq -r '"\(.env.HOOK_EDIT_BLOCK) \(.env.HOOK_STOP_BLOCK)"' "$PEER_OLD_HOME/.claude/settings.json" 2>/dev/null)"
assert_eq "and so does the rest of the file" '["Bash(mycustom:*)"]' \
  "$(jq -c '.permissions.allow' "$PEER_OLD_HOME/.claude/settings.json" 2>/dev/null)"
HOME="$PEER_OLD_HOME" bash "$REPO_DIR/adapters/claude-code/setup.sh" --sync > /dev/null 2>&1
assert_eq "a second --sync does not put them back" "" \
  "$(peer_env_keys "$PEER_OLD_HOME/.claude/settings.json")"

# A value someone changed is theirs: it stays, and setup names it.
PEER_EDIT_HOME="$TEST_TMPDIR/peer-edited-home"
mkdir -p "$PEER_EDIT_HOME/.claude"
echo '{"env": {"CCT_PEER_REVIEW_ENABLED": "true", "CCT_PEER_PROVIDER": "deepseek", "CCT_PEER_TRIGGER": "phase-complete"}}' \
  > "$PEER_EDIT_HOME/.claude/settings.json"
PEER_EDIT_OUT=$(HOME="$PEER_EDIT_HOME" bash "$REPO_DIR/adapters/claude-code/setup.sh" --sync 2>&1)
assert_eq "--sync leaves a value someone changed" "true deepseek" \
  "$(jq -r '"\(.env.CCT_PEER_REVIEW_ENABLED) \(.env.CCT_PEER_PROVIDER)"' "$PEER_EDIT_HOME/.claude/settings.json" 2>/dev/null)"
assert_eq "and still removes the default beside it" "CCT_PEER_PROVIDER CCT_PEER_REVIEW_ENABLED" \
  "$(peer_env_keys "$PEER_EDIT_HOME/.claude/settings.json")"
assert_contains "and names the key, with what it overrides" "$PEER_EDIT_OUT" \
  "sets CCT_PEER_REVIEW_ENABLED in its env block; Claude Code applies it over the launcher's --peer-review flags"

# ══════════════════════════════════════════════════════════════
echo ""
echo "──────────────────────────────"
echo "Results: $PASS passed, $FAIL failed"
echo "──────────────────────────────"

[[ "$FAIL" -eq 0 ]] && exit 0 || exit 1
