#!/usr/bin/env bash
# generate-release-map.sh — render docs/visual/cct-<version>-release-map.html
# from its sources, and check the pages against them (#576).
#
# Motivation: a release map was built by hand for each release, ~1,000 lines
# of which ~600 were CSS and script, with its counts and tool matrix copied by
# hand from a CHANGELOG and a catalog that kept changing while it was drafted.
# Now the facts come from their sources, the layout from one template, and the
# narrative from a small notes file per release.
#
# Sources (only these):
#   scripts/release-map/template.html        layout, CSS, script
#   scripts/release-map/notes/<version>.md   the release's own narrative
#   CHANGELOG.md, its ## [<version>] section summary, counts, highlights, upgrade
#   shared/features/catalog.yaml             the tool-support matrix
#   package.json (repository.url)            where links point
#
# Usage:
#   generate-release-map.sh <version>   # write docs/visual/cct-<version>-release-map.html
#   generate-release-map.sh --check     # exit 1 if a page with a notes file is missing or stale
#
# A notes file with `frozen: true` marks a finished page: --check only
# requires it to exist, and the command refuses to write it. A page with no
# notes file (the hand-built 2.1.0 and 2.2.0 maps) is never read or written.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TEMPLATE="$REPO_DIR/scripts/release-map/template.html"
PACKAGE="$REPO_DIR/package.json"
LIB="$REPO_DIR/scripts/lib/release_map.py"
# Overridable so the tests run on a fixture release instead of the real files.
# All four share the CCT_RELEASE_MAP_ prefix, so a generic name exported by
# another tool cannot reach this script.
NOTES_DIR="${CCT_RELEASE_MAP_NOTES_DIR:-$REPO_DIR/scripts/release-map/notes}"
CHANGELOG="${CCT_RELEASE_MAP_CHANGELOG:-$REPO_DIR/CHANGELOG.md}"
CATALOG="${CCT_RELEASE_MAP_CATALOG:-$REPO_DIR/shared/features/catalog.yaml}"
OUT_DIR="${CCT_RELEASE_MAP_OUT_DIR:-$REPO_DIR/docs/visual}"

usage() {
  echo "usage: generate-release-map.sh <version>   (as in 2.3.0)" >&2
  echo "       generate-release-map.sh --check" >&2
  exit 2
}

# A PARTIAL OVERRIDE IS REFUSED (FR-13). An input replaced while the output
# is not would write a fixture's page over a real one in docs/visual, or, for
# --check, compare a fixture against the real pages and report drift that is
# not there. The tests set all four; a leftover export sets one.
assert_override_consistency() {
  [[ -n "${CCT_RELEASE_MAP_OUT_DIR:-}" ]] && return 0
  local set_vars="" v
  for v in CCT_RELEASE_MAP_NOTES_DIR CCT_RELEASE_MAP_CHANGELOG CCT_RELEASE_MAP_CATALOG; do
    [[ -n "${!v:-}" ]] && set_vars="${set_vars:+$set_vars, }$v"
  done
  [[ -z "$set_vars" ]] && return 0
  echo "[ERROR] $set_vars is set but CCT_RELEASE_MAP_OUT_DIR is not." >&2
  echo "        The pages in $OUT_DIR would be compared with or replaced by another source." >&2
  echo "        Set CCT_RELEASE_MAP_OUT_DIR too, or unset $set_vars." >&2
  exit 2
}

lib() {
  python3 "$LIB" "$@" --template "$TEMPLATE" --notes-dir "$NOTES_DIR" \
    --changelog "$CHANGELOG" --catalog "$CATALOG" --package "$PACKAGE"
}

main() {
  [[ $# -eq 1 ]] || usage
  case "$1" in
    --check)
      assert_override_consistency
      lib check --out-dir "$OUT_DIR" ;;
    [0-9]*.[0-9]*.[0-9]*)
      [[ "$1" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || usage
      assert_override_consistency
      local page="$OUT_DIR/cct-$1-release-map.html" tmp
      mkdir -p "$OUT_DIR"
      # Render beside the page, then rename: a run that fails leaves the old
      # page as it was (FR-2), and the rename cannot leave half a page.
      tmp="$(mktemp "$OUT_DIR/.cct-$1-release-map.XXXXXX")"
      if ! lib render "$1" >"$tmp"; then
        rm -f "$tmp"; exit 1
      fi
      chmod 644 "$tmp"
      mv "$tmp" "$page"
      echo "[OK] wrote $page" >&2 ;;
    *) usage ;;
  esac
}

main "$@"
