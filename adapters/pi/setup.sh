#!/usr/bin/env bash
# setup.sh — Install the Code Copilot Team Pi adapter (ENFORCED mode)
#
# Installs:
#   ~/.cct/pi/runtime/      Enforcement runtime (authored)   (the CCT home, #411)
#   ~/.cct/pi/resources/    Generated advisory resources
#   ~/.cct/pi/permissions/  Reused Claude permission profiles
#   ~/.cct/pi/compat.env    Pi version compatibility
#   ~/.local/bin/pi-code                  Launcher
#
# Usage:
#   ./adapters/pi/setup.sh              # install
#   ./adapters/pi/setup.sh --sync       # regenerate resources, then install
#   ./adapters/pi/setup.sh --repair     # diagnose a managed install, restore what is missing
#   ./adapters/pi/setup.sh --uninstall  # remove managed install
#
# Advisory-only alternative (no enforcement, no pi-code):
#   pi install git:github.com/gosha70/code-copilot-team@<tag>

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$(readlink -f "$0" 2>/dev/null || realpath "$0" 2>/dev/null || echo "$0")")" && pwd)"
REPO_DIR="$SCRIPT_DIR/../.."

# Provider config: delegate --provider to the shared translator (T2.2).
source "$REPO_DIR/shared/scripts/provider-setup.sh"
if cct_handle_provider_flag "pi" "$@"; then exit 0; fi
# shellcheck source=../../scripts/lib/cct-home.sh
source "$REPO_DIR/scripts/lib/cct-home.sh"   # the CCT home (#411)
MANAGED_DIR="$(cct_home_path pi)"
BIN_DIR="${CCT_BIN_DIR:-$HOME/.local/bin}"
LAUNCHER_TARGET="$BIN_DIR/pi-code"

SYNC=false
UNINSTALL=false
REPAIR=false
for arg in "$@"; do
  case "$arg" in
    --sync)      SYNC=true ;;
    --uninstall) UNINSTALL=true ;;
    --repair)    REPAIR=true ;;
    *) echo "[WARN] Unknown flag: $arg" ;;
  esac
done

# An install still in the old home (#594) is moved first: a second one beside
# it would split pi/, audit log included, and migrate never overwrites.
if HOME_NOTE="$(cct_home_unmigrated_note "$MANAGED_DIR")"; then
  echo "[ERROR] $HOME_NOTE" >&2
  echo "        Then run this again. Nothing was changed." >&2
  exit 1
fi

launcher_is_ours() {
  # Only manage a pi-code we installed (marker in header) — never
  # overwrite an unrelated executable of the same name (FR-001).
  [[ -f "$1" ]] && head -3 "$1" | grep -q "CCT-MANAGED"
}

if $UNINSTALL; then
  echo "=== Uninstalling Pi adapter ==="
  if [[ -f "$LAUNCHER_TARGET" ]]; then
    if launcher_is_ours "$LAUNCHER_TARGET"; then
      rm -f "$LAUNCHER_TARGET"
      echo "  Removed $LAUNCHER_TARGET"
    else
      echo "  [SKIP] $LAUNCHER_TARGET is not CCT-managed — left in place"
    fi
  fi
  rm -rf "$MANAGED_DIR"
  echo "  Removed $MANAGED_DIR"
  echo "=== Pi adapter uninstalled ==="
  exit 0
fi

if $REPAIR; then
  # Diagnose the managed install before restoring it, so the operator sees
  # what was actually broken rather than a silent reinstall.
  echo "=== Diagnosing Pi adapter install ==="
  MISSING=0
  check() {
    if [[ -e "$2" ]]; then
      echo "  [ok]      $1"
    else
      echo "  [missing] $1 ($2)"
      MISSING=$((MISSING + 1))
    fi
  }
  check "runtime"     "$MANAGED_DIR/runtime/index.ts"
  check "resources"   "$MANAGED_DIR/resources"
  check "permissions" "$MANAGED_DIR/permissions"
  check "compat.env"  "$MANAGED_DIR/compat.env"
  check "launcher"    "$LAUNCHER_TARGET"

  if [[ -f "$LAUNCHER_TARGET" ]] && ! launcher_is_ours "$LAUNCHER_TARGET"; then
    echo "[ERROR] $LAUNCHER_TARGET exists and is not CCT-managed."
    echo "        Repair will not overwrite it. Move it aside or set CCT_BIN_DIR."
    exit 1
  fi

  if [[ "$MISSING" -eq 0 ]]; then
    echo "  Install is complete; restoring from the repo anyway to correct any drift."
  else
    echo "  $MISSING component(s) missing — restoring from the repo."
  fi
  echo ""
fi

if $SYNC; then
  echo "[sync] Regenerating adapter configs..."
  bash "$REPO_DIR/scripts/generate.sh"
fi

echo "=== Installing Pi adapter (enforced mode) to $MANAGED_DIR ==="

if [[ ! -d "$SCRIPT_DIR/resources/skills" ]]; then
  echo "[WARN] Generated resources missing. Run ./scripts/generate.sh first."
fi

mkdir -p "$MANAGED_DIR" "$BIN_DIR"

# Runtime + compat (authored) and resources (generated)
rm -rf "$MANAGED_DIR/runtime" "$MANAGED_DIR/resources"
cp -R "$SCRIPT_DIR/runtime" "$MANAGED_DIR/runtime"
[[ -d "$SCRIPT_DIR/resources" ]] && cp -R "$SCRIPT_DIR/resources" "$MANAGED_DIR/resources"
cp "$SCRIPT_DIR/compat.env" "$MANAGED_DIR/compat.env"

# Reused Claude permission profiles (authored) — the Pi runtime imports these
# live (T5.2, FR-009). Bundled so live-wiring works in the managed install, not
# only a repo checkout, where adapters/claude-code/ is absent.
PERMISSIONS_SRC="$SCRIPT_DIR/../claude-code/permissions"
rm -rf "$MANAGED_DIR/permissions"
[[ -d "$PERMISSIONS_SRC" ]] && cp -R "$PERMISSIONS_SRC" "$MANAGED_DIR/permissions"
echo "  Installed runtime, resources, compat.env, permissions"

# Launcher — refuse to clobber an unrelated pi-code
if [[ -f "$LAUNCHER_TARGET" ]] && ! launcher_is_ours "$LAUNCHER_TARGET"; then
  echo "[ERROR] $LAUNCHER_TARGET exists and is not CCT-managed. Refusing to overwrite."
  echo "        Move it aside or set CCT_BIN_DIR to another directory."
  exit 1
fi
# The checkout is baked in, single-quoted, for `pi-code --llm`, which loads
# its libraries (#400 S7); CCT_REPO_DIR still wins.
LAUNCHER_TMP="$(mktemp "$BIN_DIR/.pi-code.XXXXXX")"
CCT_REPO_ROOT="$(cd "$REPO_DIR" && pwd)" awk '
  /^CCT_REPO_DIR_DEFAULT=/ { p = ENVIRON["CCT_REPO_ROOT"]; gsub(/\047/, "\047\\\047\047", p); printf "CCT_REPO_DIR_DEFAULT=\047%s\047\n", p; next }
  { print }' "$SCRIPT_DIR/bin/pi-code" > "$LAUNCHER_TMP"
chmod 0755 "$LAUNCHER_TMP"
mv "$LAUNCHER_TMP" "$LAUNCHER_TARGET"
echo "  Installed launcher: $LAUNCHER_TARGET"

# Pi review-provider adapter (T3.2) — on PATH so the [providers.pi] command
# `pi-review-provider --input {review_request}` resolves for the review runner.
PI_REVIEW_SRC="$SCRIPT_DIR/../../scripts/provider-adapters/pi-review-provider.sh"
if [[ -f "$PI_REVIEW_SRC" ]]; then
  install -m 0755 "$PI_REVIEW_SRC" "$BIN_DIR/pi-review-provider"
  echo "  Installed review provider: $BIN_DIR/pi-review-provider"
fi

case ":$PATH:" in
  *":$BIN_DIR:"*) ;;
  *) echo "[WARN] $BIN_DIR is not on PATH — add it to your shell profile." ;;
esac

echo ""
echo "=== Verification (pi-code doctor) ==="
"$LAUNCHER_TARGET" doctor || true
echo ""
echo "=== Pi adapter setup complete ==="
echo "Enforced sessions:  pi-code [project]"
echo "Plain pi:           pi   (unchanged — bare pi stays unenforced)"
