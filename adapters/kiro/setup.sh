#!/bin/bash
# setup.sh — Install the kiro-code launcher to ~/.local/bin (CCT_BIN_DIR
# overrides; #400 S8, #566)
#
# kiro-code runs kiro-cli as it is, or a Kiro session on a target from the
# LLM catalog with --llm. It is a launcher only: nothing is installed into
# Kiro's own settings, agents or steering (D12).
#
# Usage:
#   ./adapters/kiro/setup.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$(readlink -f "$0" 2>/dev/null || realpath "$0" 2>/dev/null || echo "$0")")" && pwd)"
REPO_DIR="$SCRIPT_DIR/../.."

echo "=== Kiro setup ==="

# Its --llm path loads this checkout's libraries, so the checkout is baked
# in, single-quoted (CCT_REPO_DIR still wins). A kiro-code that CCT did not
# install is never replaced.
BIN_DIR="${CCT_BIN_DIR:-$HOME/.local/bin}"
LAUNCHER_TARGET="$BIN_DIR/kiro-code"
if [[ -f "$LAUNCHER_TARGET" ]] && ! head -3 "$LAUNCHER_TARGET" | grep -q "CCT-MANAGED"; then
  echo "[ERROR] $LAUNCHER_TARGET exists and is not CCT-managed. Refusing to overwrite."
  echo "        Move it aside or set CCT_BIN_DIR to another directory."
  exit 1
fi
mkdir -p "$BIN_DIR"
LAUNCHER_TMP="$(mktemp "$BIN_DIR/.kiro-code.XXXXXX")"
CCT_REPO_ROOT="$(cd "$REPO_DIR" && pwd)" awk '
  /^CCT_REPO_DIR_DEFAULT=/ { p = ENVIRON["CCT_REPO_ROOT"]; gsub(/\047/, "\047\\\047\047", p); printf "CCT_REPO_DIR_DEFAULT=\047%s\047\n", p; next }
  { print }' "$SCRIPT_DIR/bin/kiro-code" > "$LAUNCHER_TMP"
chmod 0755 "$LAUNCHER_TMP"
mv "$LAUNCHER_TMP" "$LAUNCHER_TARGET"
echo "  Installed launcher: $LAUNCHER_TARGET"
case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *) echo "[WARN] $BIN_DIR is not on PATH — add it to your shell profile." ;;
esac

echo "=== Kiro setup complete ==="
echo ""
echo "Verify: ls $LAUNCHER_TARGET"
