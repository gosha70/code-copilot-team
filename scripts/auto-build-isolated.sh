#!/usr/bin/env bash
# auto-build-isolated.sh — cct build's isolation entry point (#671 Part A).
#
# Creates, for each run:
#   * its own Git clone (independent .git, hooks, config, refs and objects;
#     no hardlinks or alternates; untracked/ignored owner files such as .env
#     are not copied), with the run's .cct/auto-build ledger path linked to
#     the owner's ledger directory so the report and state remain visible;
#   * a fixed copy of the harness (scripts/ + shared/) taken at launch; the
#     driver and every helper it invokes run from that copy, so an edit to
#     the live checkout during the run cannot change them.
#
# The driver is started in the clone with CCT_AUTO_BUILD_ISOLATED=1 and the
# snapshot paths; its preflight verifies the isolation and refuses to start
# if any piece is missing (validate_isolation_prerequisites in
# auto-build-loop.sh).  --dry-run runs the snapshot driver against the
# owner checkout without creating a clone (no session runs).
#
# The owner's checkout is never checked out, committed to or pushed from:
# the clone gets the owner's remote URLs (never a remote pointing at the
# owner checkout itself) and only local user identity is copied.  For a
# landed run the reviewed diff is written to the owner ledger as
# reviewed.patch; the clone is kept for inspection/resume.  Same-user
# isolation limits remain: a session can still reach paths outside the
# clone by absolute path (docs/auto-build.md).

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=lib/cct-home.sh
source "$SCRIPT_DIR/lib/cct-home.sh"

die() { echo "Error: [auto-build-isolated] $*" >&2; exit 1; }

ORIG_ARGS=("$@")

FEATURE_ID=""
CONFIG_ARG=""
RESUME=false
DRY_RUN=false
DETACH=false
HELP=false
while [[ $# -gt 0 ]]; do
    case "$1" in
        --profile|--config|--max-phases|--start-phase)
            [[ $# -ge 2 ]] || die "$1 requires a value"
            [[ "$1" == "--config" ]] && CONFIG_ARG="$2"
            shift 2 ;;
        --resume)      RESUME=true; shift ;;
        --detach)      DETACH=true; shift ;;
        --dry-run)     DRY_RUN=true; shift ;;
        -h|--help)     HELP=true; shift ;;
        -*)            die "Unknown option: $1" ;;
        *)
            if [[ -z "$FEATURE_ID" ]]; then FEATURE_ID="$1"; shift
            else die "Unexpected argument: $1"; fi ;;
    esac
done

if [[ "$HELP" == "true" ]]; then
    exec bash "$SCRIPT_DIR/auto-build-loop.sh" --help
fi
[[ -n "$FEATURE_ID" ]] || die "<feature-id> is required."
if [[ ! "$FEATURE_ID" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]; then
    die "feature id '$FEATURE_ID' is not a safe path segment"
fi

OWNER_DIR="${CCT_PROJECT_DIR:-$PWD}"
OWNER_DIR=$(cd "$OWNER_DIR" 2>/dev/null && pwd -P) || die "project directory not found: ${CCT_PROJECT_DIR:-$PWD}"

if [[ -n "${CCT_AUTO_BUILD_ISOLATION_ROOT:-}" ]]; then
    ROOT="$CCT_AUTO_BUILD_ISOLATION_ROOT"
else
    ISO_HOME="$(cct_home_path auto-build-isolated)"
    if HOME_NOTE="$(cct_home_unmigrated_note "$ISO_HOME")"; then die "$HOME_NOTE"; fi
    ROOT="$ISO_HOME"
fi
git -C "$OWNER_DIR" rev-parse --is-inside-work-tree >/dev/null 2>&1 \
    || die "not a git repository: $OWNER_DIR"
if command -v shasum >/dev/null 2>&1; then
    OWNER_KEY=$(printf '%s' "$OWNER_DIR" | shasum -a 256 | cut -c1-16)
else
    OWNER_KEY=$(printf '%s' "$OWNER_DIR" | sha256sum | cut -c1-16)
fi
RUN_ROOT="$ROOT/$OWNER_KEY/$FEATURE_ID"
CLONE_DIR="$RUN_ROOT/clone"
SNAP_PARENT="$ROOT/$OWNER_KEY/snapshots"
OWNER_LEDGER_BASE="$OWNER_DIR/.cct/auto-build"

# ── Fixed harness copy taken at launch ───────────────────────
_snapshot_fail() {
    rm -rf "${SNAP_DIR:-}" 2>/dev/null || true
    die "$1"
}
make_snapshot() {
    mkdir -p "$SNAP_PARENT" || die "cannot create harness snapshot directory: $SNAP_PARENT"
    SNAP_DIR=$(mktemp -d "$SNAP_PARENT/$FEATURE_ID.XXXXXX") || die "mktemp failed for the harness snapshot"
    mkdir -p "$SNAP_DIR/scripts" "$SNAP_DIR/shared" || _snapshot_fail "cannot prepare harness snapshot $SNAP_DIR"
    cp -R "$SCRIPT_DIR/." "$SNAP_DIR/scripts/" || _snapshot_fail "could not copy scripts/ into the harness snapshot"
    cp -R "$REPO_DIR/shared/." "$SNAP_DIR/shared/" || _snapshot_fail "could not copy shared/ into the harness snapshot"
    local _req
    for _req in scripts/auto-build-loop.sh scripts/lib/review-verdict.sh shared/schemas/automation.schema.json; do
        [[ -f "$SNAP_DIR/$_req" ]] || _snapshot_fail "harness snapshot is incomplete: missing $_req"
    done
    # Read-only so neither the driver nor a session accidentally edits it;
    # the driver also checks the hash it was launched with.
    chmod -R a-w "$SNAP_DIR" 2>/dev/null || true
    if command -v shasum >/dev/null 2>&1; then
        HARNESS_SHA=$(shasum -a 256 "$SNAP_DIR/scripts/auto-build-loop.sh" | cut -d' ' -f1)
    else
        HARNESS_SHA=$(sha256sum "$SNAP_DIR/scripts/auto-build-loop.sh" | cut -d' ' -f1)
    fi
    [[ -n "$HARNESS_SHA" ]] || _snapshot_fail "could not hash the harness snapshot driver"
}
make_snapshot

if [[ "$DRY_RUN" == "true" ]]; then
    # A dry run starts no session and creates no clone; the driver still
    # comes from the fixed snapshot.
    cd "$OWNER_DIR" || die "cannot enter $OWNER_DIR"
    export CCT_PROJECT_DIR="$OWNER_DIR"
    exec bash "$SNAP_DIR/scripts/auto-build-loop.sh" "${ORIG_ARGS[@]}"
fi

# ── Owner checkout preconditions (nothing is changed in it) ──
_dirty=$(git -C "$OWNER_DIR" status --porcelain 2>/dev/null | grep -Ev '^.. \.cct/' || true)
if [[ -n "$_dirty" ]]; then
    die "the owner checkout has uncommitted changes; commit or stash them before cct build so the clone gets the approved state:
$_dirty"
fi
_tracked=$(git -C "$OWNER_DIR" ls-files -- .cct 2>/dev/null | head -1 || true)
if [[ -n "$_tracked" ]]; then
    die ".cct/ is tracked in git ($_tracked). The run ledger must stay out of commits: run 'git rm -r --cached .cct', add '.cct/' to .gitignore or .git/info/exclude, commit, then rerun."
fi
if ! git -C "$OWNER_DIR" check-ignore -q -- .cct/ 2>/dev/null; then
    die ".cct/ is not ignored in the owner checkout. Add '.cct/' to .gitignore or .git/info/exclude, then rerun."
fi

# ── Own clone ────────────────────────────────────────────────
if [[ "$RESUME" == "true" || -f "$OWNER_LEDGER_BASE/$FEATURE_ID/state.json" ]]; then
    if [[ ! -d "$CLONE_DIR/.git" || -L "$CLONE_DIR/.git" ]]; then
        die "cannot resume or continue $FEATURE_ID: its isolated clone is missing at $CLONE_DIR (the owner checkout must not be used in its place). Start a fresh run."
    fi
fi

if [[ ! -d "$CLONE_DIR/.git" ]]; then
    mkdir -p "$RUN_ROOT" || die "cannot create isolation root: $RUN_ROOT"
    rm -rf "$CLONE_DIR" 2>/dev/null || true
    git clone --no-local --no-hardlinks --no-recurse-submodules --quiet \
        "$OWNER_DIR" "$CLONE_DIR" >/dev/null 2>&1 \
        || { rm -rf "$CLONE_DIR" 2>/dev/null || true; die "git clone of $OWNER_DIR into $CLONE_DIR failed"; }
    # Copy the owner's local branches as local branches (clone copies only
    # the checked-out branch locally; others are remote-tracking), so the
    # configured branch.base and an existing feature branch resolve.
    while IFS=' ' read -r ref sha; do
        [[ -n "${ref:-}" && -n "${sha:-}" ]] || continue
        git -C "$CLONE_DIR" update-ref "$ref" "$sha" 2>/dev/null || true
    done < <(git -C "$OWNER_DIR" for-each-ref --format='%(refname) %(objectname)' refs/heads/ refs/tags/ 2>/dev/null)
    # Remotes: same URLs as the owner, never a remote pointing at the owner
    # checkout itself (a push would write into the owner's refs).
    OWNER_ORIGIN=""
    while IFS= read -r _r; do
        [[ -n "$_r" ]] || continue
        _url=$(git -C "$OWNER_DIR" remote get-url "$_r" 2>/dev/null || true)
        [[ -n "$_url" ]] || continue
        case "$_url" in
            "$OWNER_DIR"|"$OWNER_DIR/.git"|"file://$OWNER_DIR"|"file://$OWNER_DIR.git") continue ;;
        esac
        case "$_url" in
            /*|*://*|*@*:*|*:*) ;;
            *) _url="$OWNER_DIR/$_url" ;;
        esac
        if git -C "$CLONE_DIR" remote get-url "$_r" >/dev/null 2>&1; then
            git -C "$CLONE_DIR" remote set-url "$_r" "$_url" 2>/dev/null || true
        else
            git -C "$CLONE_DIR" remote add "$_r" "$_url" 2>/dev/null || true
        fi
        [[ "$_r" == "origin" ]] && OWNER_ORIGIN="$_url"
    done < <(git -C "$OWNER_DIR" remote 2>/dev/null || true)
    if [[ -z "$OWNER_ORIGIN" ]]; then
        git -C "$CLONE_DIR" remote remove origin >/dev/null 2>&1 || true
    fi
    # Local commit identity only (no hooks, filters, aliases or other config
    # are shared with the owner checkout).
    for _k in user.name user.email; do
        _v=$(git -C "$OWNER_DIR" config --local --get "$_k" 2>/dev/null || true)
        [[ -n "$_v" ]] && git -C "$CLONE_DIR" config --local "$_k" "$_v"
    done
    # The clone must be independent before anything runs in it.
    [[ -d "$CLONE_DIR/.git" && ! -L "$CLONE_DIR/.git" ]] || die "the clone at $CLONE_DIR has no independent .git directory"
    [[ ! -e "$CLONE_DIR/.git/objects/info/alternates" ]] || die "the clone at $CLONE_DIR shares the owner's object store (alternates)"
    _gd=$(git -C "$CLONE_DIR" rev-parse --absolute-git-dir 2>/dev/null) || die "cannot resolve the clone's git directory"
    _gcd=$(git -C "$CLONE_DIR" rev-parse --git-common-dir 2>/dev/null) || die "cannot resolve the clone's common git directory"
    _gdr=$(cd "$_gd" 2>/dev/null && pwd -P) || die "cannot resolve the clone's git directory path"
    _cldr=$(cd "$CLONE_DIR" && pwd -P)
    [[ "$_gdr" == "$_cldr/.git" ]] || die "the clone's git directory is not its own ($_gdr)"
    case "$_gcd" in
        /*) _gcdr=$(cd "$_gcd" 2>/dev/null && pwd -P) ;;
        *)  _gcdr=$(cd "$CLONE_DIR/$_gcd" 2>/dev/null && pwd -P) ;;
    esac
    [[ "$_gcdr" == "$_gdr" ]] || die "the clone shares a git common directory ($_gcdr)"
    _origin_url=$(git -C "$CLONE_DIR" remote get-url origin 2>/dev/null || true)
    [[ "$_origin_url" != "$OWNER_DIR" && "$_origin_url" != "$OWNER_DIR/.git" ]] || die "the clone's origin remote points at the owner checkout"
    # Ledger lives in the owner's .cct/auto-build; review state stays in the
    # clone (.cct/review), so the owner's review state is never touched.
    mkdir -p "$CLONE_DIR/.cct" "$OWNER_LEDGER_BASE" || die "cannot prepare .cct in the clone/owner ledger"
    rm -f "$CLONE_DIR/.cct/auto-build" 2>/dev/null || true
    ln -s "$OWNER_LEDGER_BASE" "$CLONE_DIR/.cct/auto-build" || die "cannot link the ledger into the clone"
fi

echo "[auto-build] isolation: clone $CLONE_DIR, harness snapshot $SNAP_DIR (driver $HARNESS_SHA)" >&2
if command -v jq >/dev/null 2>&1; then
    jq -n --arg owner "$OWNER_DIR" --arg clone "$CLONE_DIR" \
        --arg snap "$SNAP_DIR" --arg sha "$HARNESS_SHA" \
        '{version: 1, owner: $owner, clone: $clone, harness_snapshot: $snap, harness_sha: $sha}' \
        > "$RUN_ROOT/isolation.json" 2>/dev/null || true
fi

export CCT_PROJECT_DIR="$CLONE_DIR"
export CCT_AUTO_BUILD_ISOLATED=1
export CCT_AUTO_BUILD_HARNESS_SNAPSHOT="$SNAP_DIR"
export CCT_AUTO_BUILD_HARNESS_SHA="$HARNESS_SHA"
export CCT_AUTO_BUILD_OWNER_DIR="$OWNER_DIR"

if [[ "$DETACH" == "true" ]]; then
    cd "$CLONE_DIR" || die "cannot enter the clone $CLONE_DIR"
    exec bash "$SNAP_DIR/scripts/auto-build-loop.sh" "${ORIG_ARGS[@]}"
fi

cd "$CLONE_DIR" || die "cannot enter the clone $CLONE_DIR"
_child=""
trap 'if [[ -n "${_child:-}" ]]; then kill -TERM "$_child" 2>/dev/null || true; fi' TERM INT HUP
bash "$SNAP_DIR/scripts/auto-build-loop.sh" "${ORIG_ARGS[@]}" &
_child=$!
wait "$_child"
rc=$?
_child=""
trap - TERM INT HUP

# Keep the clone; for a landed run also export the reviewed diff to the
# owner ledger (the owner repository itself is never modified).
if [[ "$rc" -eq 0 ]]; then
    _cfg=""
    if [[ -n "$CONFIG_ARG" ]]; then
        case "$CONFIG_ARG" in
            /*) _cfg="$CONFIG_ARG" ;;
            *)  _cfg="$CLONE_DIR/$CONFIG_ARG" ;;
        esac
    fi
    if [[ -z "$_cfg" || ! -f "$_cfg" ]]; then
        for _d in "$CLONE_DIR/specs/$FEATURE_ID" "$CLONE_DIR/specs/pitches/$FEATURE_ID"; do
            [[ -f "$_d/automation.json" ]] && { _cfg="$_d/automation.json"; break; }
        done
    fi
    _branch=$(jq -r '.branch.name // empty' "$_cfg" 2>/dev/null || true)
    _base=$(jq -r '.branch.base // empty' "$_cfg" 2>/dev/null || true)
    if [[ -n "$_branch" && -n "$_base" ]] \
       && git -C "$CLONE_DIR" show-ref --verify --quiet "refs/heads/$_branch" \
       && git -C "$CLONE_DIR" show-ref --verify --quiet "refs/heads/$_base"; then
        _patch="$OWNER_LEDGER_BASE/$FEATURE_ID/reviewed.patch"
        mkdir -p "$OWNER_LEDGER_BASE/$FEATURE_ID" 2>/dev/null || true
        if git -C "$CLONE_DIR" diff "$_base..$_branch" > "$_patch" 2>/dev/null && [[ -s "$_patch" ]]; then
            echo "[auto-build] reviewed patch exported: .cct/auto-build/$FEATURE_ID/reviewed.patch" >&2
        else
            rm -f "$_patch" 2>/dev/null || true
        fi
    fi
fi
exit "$rc"
