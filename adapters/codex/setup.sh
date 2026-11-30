#!/bin/bash
# setup.sh — Install Codex adapter to ~/.codex/, and the codex-code launcher
# to ~/.local/bin (CCT_BIN_DIR overrides; #400 S6)
#
# Usage:
#   ./adapters/codex/setup.sh           # install to ~/.codex/
#   ./adapters/codex/setup.sh --sync    # regenerate AGENTS.md then install

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$(readlink -f "$0" 2>/dev/null || realpath "$0" 2>/dev/null || echo "$0")")" && pwd)"
REPO_DIR="$SCRIPT_DIR/../.."

# Provider config: delegate --provider to the shared translator (T2.2).
source "$REPO_DIR/shared/scripts/provider-setup.sh"
if cct_handle_provider_flag "codex" "$@"; then exit 0; fi
CODEX_HOME="${CODEX_HOME:-$HOME/.codex}"

# ── Flags ──────────────────────────────────────────────────
SYNC=false
for arg in "$@"; do
  case "$arg" in
    --sync) SYNC=true ;;
    *) echo "[WARN] Unknown flag: $arg" ;;
  esac
done

# ── Regenerate if --sync ───────────────────────────────────
if $SYNC; then
  echo "[sync] Regenerating adapter configs..."
  bash "$REPO_DIR/scripts/generate.sh"
fi

# ── Install ────────────────────────────────────────────────
echo "=== Installing Codex adapter to $CODEX_HOME ==="

mkdir -p "$CODEX_HOME"
mkdir -p "$CODEX_HOME/.agents/skills"

# AGENTS.md
if [[ -f "$SCRIPT_DIR/AGENTS.md" ]]; then
  cp "$SCRIPT_DIR/AGENTS.md" "$CODEX_HOME/AGENTS.md"
  echo "  Installed AGENTS.md"
else
  echo "[WARN] AGENTS.md not found. Run ./scripts/generate.sh first."
fi

# config.toml
cp "$SCRIPT_DIR/config.toml" "$CODEX_HOME/config.toml"
echo "  Installed config.toml"

# Skills
for skill_dir in "$SCRIPT_DIR/.agents/skills"/*/; do
  skill_name="$(basename "$skill_dir")"
  mkdir -p "$CODEX_HOME/.agents/skills/$skill_name"
  cp "$skill_dir/SKILL.md" "$CODEX_HOME/.agents/skills/$skill_name/SKILL.md"
  echo "  Installed skill: $skill_name"
done

# Launcher: codex-code runs codex as it is, or on a target from the LLM
# catalog with --llm (#400 S6, #559). Its --llm path loads this checkout's
# libraries, so the checkout is baked in, single-quoted (CCT_REPO_DIR still
# wins). A codex-code that CCT did not install is never replaced.
BIN_DIR="${CCT_BIN_DIR:-$HOME/.local/bin}"
LAUNCHER_TARGET="$BIN_DIR/codex-code"
if [[ -f "$LAUNCHER_TARGET" ]] && ! head -3 "$LAUNCHER_TARGET" | grep -q "CCT-MANAGED"; then
  echo "[ERROR] $LAUNCHER_TARGET exists and is not CCT-managed. Refusing to overwrite."
  echo "        Move it aside or set CCT_BIN_DIR to another directory."
  exit 1
fi
mkdir -p "$BIN_DIR"
LAUNCHER_TMP="$(mktemp "$BIN_DIR/.codex-code.XXXXXX")"
CCT_REPO_ROOT="$(cd "$REPO_DIR" && pwd)" awk '
  /^CCT_REPO_DIR_DEFAULT=/ { p = ENVIRON["CCT_REPO_ROOT"]; gsub(/\047/, "\047\\\047\047", p); printf "CCT_REPO_DIR_DEFAULT=\047%s\047\n", p; next }
  { print }' "$SCRIPT_DIR/bin/codex-code" > "$LAUNCHER_TMP"
chmod 0755 "$LAUNCHER_TMP"
mv "$LAUNCHER_TMP" "$LAUNCHER_TARGET"
echo "  Installed launcher: $LAUNCHER_TARGET"
case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *) echo "[WARN] $BIN_DIR is not on PATH — add it to your shell profile." ;;
esac

echo "=== Codex setup complete ==="
echo ""
echo "Verify: ls ~/.codex/AGENTS.md ~/.codex/.agents/skills/*/SKILL.md $LAUNCHER_TARGET"
