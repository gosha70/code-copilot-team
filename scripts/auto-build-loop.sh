#!/usr/bin/env bash
set -uo pipefail

# auto-build-loop.sh — Autonomous build driver (advisory profile)
#
# Given an approved SDD spec, runs the build loop unattended:
# per-phase headless Claude build sessions, driver-run tests with bounded
# fix sessions, driver-owned commits on an isolated feature branch,
# cross-provider review rounds via review-round-runner.sh, per-phase origin
# re-checks, milestone pauses, and fail-closed parking on any breaker.
#
# Design: specs/auto-build-loop/design.md
# Spec:   specs/auto-build-loop-driver/spec.md (FR references below)
#
# Usage: auto-build-loop.sh <feature-id> [options]
#   --profile advisory|pr|merge|unattended
#                             Autonomy profile: advisory publishes nothing;
#                             pr pushes the branch + opens/updates a PR (never
#                             merges); merge additionally arms GitHub-native
#                             gated auto-merge. 'unattended' (#193) must be
#                             declared in automation.json (schema_version 2)
#                             and pass admission control (validate-spec.sh
#                             --unattended) before anything runs.
#   --config <path>           Config (default: specs/<feature-id>/automation.json)
#   --resume                  Continue a paused/parked run from the ledger
#   --detach                  Run in a new session with no controlling terminal
#                             and return at once; output goes to
#                             <ledger-root>/<feature-id>.log (CCT_AUTOBUILD_LOG
#                             overrides). Use this instead of `nohup … &`, which
#                             a background tcsetattr() stops with SIGTTOU.
#                             Cannot be combined with --dry-run.
#   --dry-run                 Print planned phases/transitions; no side effects
#   --max-phases N            Override config phase cap
#   --start-phase N           Start at phase N (default: from ledger or 1)
#
# Exit: 0 = done (landed) | 3 = milestone-paused | 4 = escalated/parked
#       | 6 = terminated_policy (unattended: deliberate stop at a policy
#         boundary — terminal, never relaunched) | 1 = usage/preflight
#
# Env: CCT_CLAUDE_BIN (default claude-code), CCT_GH_BIN (default gh, pr profile),
#      CCT_AUTOBUILD_DIR (default .cct/auto-build),
#      CCT_AUTOBUILD_PROFILE, CCT_PROVIDER_PROFILE, CCT_REVIEW_* (passed through)

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=lib/cct-home.sh
source "$SCRIPT_DIR/lib/cct-home.sh"   # the CCT home (#411)
# shellcheck source=lib/cct-statefile.sh
source "$SCRIPT_DIR/lib/cct-statefile.sh"   # sf_dir_lock, the ledger lock (#530)
# shellcheck source=lib/supervisor-defaults.sh
source "$SCRIPT_DIR/lib/supervisor-defaults.sh"   # the usage-limit pattern (#586)

# ── routed usage channel (#273, increment G of #109) ────────────────
# The supervisor names the driver-owned evidence artifact via
# CCT_ROUTING_USAGE_OUT. Capture it into a PRIVATE, non-exported
# variable and unset the exported one immediately, BEFORE any backend
# or tool subprocess is launched: an exported path would be inherited
# by untrusted children, any of which could then write the artifact the
# supervisor treats as authoritative driver evidence.
ROUTED_USAGE_OUT="${CCT_ROUTING_USAGE_OUT:-}"
unset CCT_ROUTING_USAGE_OUT
# T5: load coverage and preset libraries (used by contract_initialiser).
# Guard with a file-existence check so test-harness extractions that run
# from tests/ don't emit noise when the lib dir isn't at tests/lib/.
if [[ -f "$SCRIPT_DIR/lib/verification-preset.sh" ]]; then
    # shellcheck source=lib/verification-preset.sh
    source "$SCRIPT_DIR/lib/verification-preset.sh"
fi
if [[ -f "$SCRIPT_DIR/lib/coverage-parse.sh" ]]; then
    # shellcheck source=lib/coverage-parse.sh
    source "$SCRIPT_DIR/lib/coverage-parse.sh"
fi
# C2 (#242): verification-artifact parsing (used by the contract
# initialiser to freeze deterministic verifiers + conformance criteria).
if [[ -f "$SCRIPT_DIR/lib/verification-common.sh" ]]; then
    # shellcheck source=lib/verification-common.sh
    source "$SCRIPT_DIR/lib/verification-common.sh"
fi
# C2 (#242): driver-owned app lifecycle for the landing verifier gate.
if [[ -f "$SCRIPT_DIR/lib/conformance-app.sh" ]]; then
    # shellcheck source=lib/conformance-app.sh
    source "$SCRIPT_DIR/lib/conformance-app.sh"
fi
# The run report (#570).
if [[ -f "$SCRIPT_DIR/lib/run-report.sh" ]]; then
    # shellcheck source=lib/run-report.sh
    source "$SCRIPT_DIR/lib/run-report.sh"
fi
# shellcheck source=lib/run-guidance.sh
source "$SCRIPT_DIR/lib/run-guidance.sh"   # the guidance inbox (#575)
# Project being built: defaults to the repo this toolkit is installed in;
# CCT_PROJECT_DIR points the driver at another project (tests, kick-starts).
PROJECT_DIR="${CCT_PROJECT_DIR:-$(cd "$SCRIPT_DIR/.." && pwd)}"
PROJECT_DIR="$(cd "$PROJECT_DIR" && pwd)"
# #195: default to the BRANDED launcher (symmetric with pi-code below) so
# unattended sessions inherit the same entry point as interactive ones
# (BUN_OPTIONS ipv4 fix, project permission tier/hooks, transcript log).
# claude-code passes -p/--print invocations through to claude headlessly.
CLAUDE_BIN="${CCT_CLAUDE_BIN:-claude-code}"
# Agent backend: claude (default), pi, or codex. subject_provider tracks it.
BACKEND="${CCT_AUTOBUILD_BACKEND:-claude}"
PI_BIN="${CCT_PI_BIN:-pi-code}"
CODEX_BIN="${CCT_CODEX_BIN:-codex}"
# A routed profile that names an LLM catalog target (#400 S10): the
# supervisor passes it as CCT_ROUTING_LLM, and each session launches with
# --llm, codex through codex-code.
CODEX_CODE_BIN="${CCT_CODEX_CODE_BIN:-codex-code}"
SUBJECT_PROVIDER="claude"
[[ "$BACKEND" == "pi" ]] && SUBJECT_PROVIDER="pi"
[[ "$BACKEND" == "codex" ]] && SUBJECT_PROVIDER="codex"
GH_BIN="${CCT_GH_BIN:-gh}"
AUTOBUILD_ROOT="${CCT_AUTOBUILD_DIR:-.cct/auto-build}"
# Gate scripts resolve specs relative to their own repo by default; point
# them at the project under build.
export CCT_SPECS_DIR="$PROJECT_DIR/specs"

# ── Args ──────────────────────────────────────────────────────

FEATURE_ID=""
PROFILE_ARG=""
CONFIG_PATH=""
RESUME=false
DRY_RUN=false
MAX_PHASES_ARG=""
START_PHASE_ARG=""
DETACH=false

usage() {
    # Print the header comment block (everything from line 4 to the first
    # non-comment line) so the range cannot drift as the header grows.
    awk 'NR < 4 { next } !/^#/ { exit } { print }' "$0" | sed 's/^# \{0,1\}//'
}

# The argv --detach re-execs with, minus --detach itself. Captured BEFORE
# the parse loop, which shifts "$@" empty.
ORIGINAL_ARGS=()
for _arg in "$@"; do
    [[ "$_arg" == "--detach" ]] && continue
    ORIGINAL_ARGS+=("$_arg")
done
unset _arg

while [[ $# -gt 0 ]]; do
    case "$1" in
        --profile)     PROFILE_ARG="${2:?--profile requires a value}"; shift 2 ;;
        --config)      CONFIG_PATH="${2:?--config requires a path}"; shift 2 ;;
        --resume)      RESUME=true; shift ;;
        --detach)      DETACH=true; shift ;;
        --dry-run)     DRY_RUN=true; shift ;;
        --max-phases)  MAX_PHASES_ARG="${2:?--max-phases requires a number}"; shift 2 ;;
        --start-phase) START_PHASE_ARG="${2:?--start-phase requires a number}"; shift 2 ;;
        -h|--help)     usage; exit 0 ;;
        -*)            echo "Unknown option: $1" >&2; exit 1 ;;
        *)
            if [[ -z "$FEATURE_ID" ]]; then FEATURE_ID="$1"; shift
            else echo "Unexpected argument: $1" >&2; exit 1; fi
            ;;
    esac
done

if [[ -z "$FEATURE_ID" ]]; then
    echo "Error: <feature-id> is required." >&2
    usage >&2
    exit 1
fi

if ! command -v jq &>/dev/null; then
    echo "Error: jq is required but not installed." >&2
    exit 1
fi

SPEC_DIR="$PROJECT_DIR/specs/$FEATURE_ID"
# A Shape-Up pitch keeps its SDD artifacts under specs/pitches/<id>/ (#405).
# Resolve a bare id the way validate-spec.sh and check-origin-alignment.sh
# already do; FEATURE_ID stays the bare id everywhere else (ledger, branch,
# commit messages, notifications).
if [[ ! -d "$SPEC_DIR" && -d "$PROJECT_DIR/specs/pitches/$FEATURE_ID" ]]; then
    SPEC_DIR="$PROJECT_DIR/specs/pitches/$FEATURE_ID"
fi
SPEC_REL="${SPEC_DIR#"$PROJECT_DIR"/}"
# Hill-chart automation (#405) is active exactly when the pitch has a chart.
HILL_JSON=""
[[ -f "$SPEC_DIR/hill.json" ]] && HILL_JSON="$SPEC_DIR/hill.json"
HILL_MAP=""
CONFIG_PATH="${CONFIG_PATH:-$SPEC_DIR/automation.json}"

# ── Isolation preflight (#671 Part A) ────────────────────────────────
# cct build runs this driver from scripts/auto-build-isolated.sh, which
# creates an independent clone and a fixed harness snapshot and marks the
# launch with CCT_AUTO_BUILD_ISOLATED=1. Never trust the marker alone: the
# driver verifies the pieces before any ledger, session or admission, and
# refuses to start (exit 1) when isolation is not in place. Direct driver
# invocations (development, tests) do not set the marker and keep running
# in place.
_iso_fail() { echo "Error: isolation is not in place: $*" >&2; exit 1; }
validate_isolation_prerequisites() {
    [[ "${CCT_AUTO_BUILD_ISOLATED:-}" == "1" ]] || return 0
    local snap owner snap_r proj_r script_r gd gcd gd_r gcd_r actual_sha dr
    snap="${CCT_AUTO_BUILD_HARNESS_SNAPSHOT:-}"
    owner="${CCT_AUTO_BUILD_OWNER_DIR:-}"
    [[ -n "$snap" && -d "$snap/scripts" ]] \
        || _iso_fail "the fixed harness snapshot is missing (CCT_AUTO_BUILD_HARNESS_SNAPSHOT='${snap}')"
    snap_r=$(cd "$snap" && pwd -P) || _iso_fail "cannot resolve the harness snapshot path '$snap'"
    script_r=$(cd "$SCRIPT_DIR" && pwd -P) || _iso_fail "cannot resolve the driver script directory"
    [[ "$script_r" == "$snap_r/scripts" ]] \
        || _iso_fail "the driver is not running from the fixed harness snapshot (script directory '$script_r', expected '$snap_r/scripts')"
    [[ -n "${CCT_AUTO_BUILD_HARNESS_SHA:-}" ]] \
        || _iso_fail "no harness snapshot hash was recorded for this launch"
    if command -v shasum >/dev/null 2>&1; then
        actual_sha=$(shasum -a 256 "$SCRIPT_DIR/auto-build-loop.sh" 2>/dev/null | cut -d' ' -f1)
    else
        actual_sha=$(sha256sum "$SCRIPT_DIR/auto-build-loop.sh" 2>/dev/null | cut -d' ' -f1)
    fi
    [[ -n "$actual_sha" && "$actual_sha" == "${CCT_AUTO_BUILD_HARNESS_SHA:-}" ]] \
        || _iso_fail "the harness snapshot driver hash does not match the hash recorded at launch ($actual_sha != ${CCT_AUTO_BUILD_HARNESS_SHA:-})"
    [[ -n "$owner" && -d "$owner" ]] \
        || _iso_fail "the owner project directory was not recorded (CCT_AUTO_BUILD_OWNER_DIR='${owner}')"
    proj_r=$(cd "$PROJECT_DIR" && pwd -P) || _iso_fail "cannot resolve the project directory '$PROJECT_DIR'"
    local owner_r
    owner_r=$(cd "$owner" && pwd -P) || _iso_fail "cannot resolve the owner directory '$owner'"
    [[ "$proj_r" != "$owner_r" ]] \
        || _iso_fail "the build is running in the owner checkout ($owner_r), not an isolated clone"
    [[ -d "$PROJECT_DIR/.git" && ! -L "$PROJECT_DIR/.git" ]] \
        || _iso_fail "the build directory has no independent .git directory (a linked worktree or submodule shares the owner's Git directory)"
    gd=$(git -C "$PROJECT_DIR" rev-parse --absolute-git-dir 2>/dev/null) \
        || _iso_fail "cannot resolve the clone's git directory"
    gcd=$(git -C "$PROJECT_DIR" rev-parse --git-common-dir 2>/dev/null) \
        || _iso_fail "cannot resolve the clone's common git directory"
    gd_r=$(cd "$gd" 2>/dev/null && pwd -P) || _iso_fail "cannot resolve the clone's git directory path '$gd'"
    [[ "$gd_r" == "$proj_r/.git" ]] \
        || _iso_fail "the clone's git directory is not its own ($gd_r, expected $proj_r/.git)"
    case "$gcd" in
        /*) gcd_r=$(cd "$gcd" 2>/dev/null && pwd -P) ;;
        *)  gcd_r=$(cd "$proj_r/$gcd" 2>/dev/null && pwd -P) ;;
    esac
    [[ -n "$gcd_r" && "$gcd_r" == "$gd_r" ]] \
        || _iso_fail "the clone shares a git common directory ($gcd_r)"
    [[ ! -e "$gd_r/objects/info/alternates" ]] \
        || _iso_fail "the clone shares the owner's object store (objects/info/alternates)"
    while IFS= read -r dr; do
        [[ -n "$dr" ]] || continue
        case "$dr" in
            "$owner_r"|"$owner_r/.git"|"file://$owner_r"|"file://$owner_r.git")
                _iso_fail "a git remote of the clone points at the owner checkout ($owner_r)" ;;
        esac
    done < <(git -C "$PROJECT_DIR" remote -v 2>/dev/null | awk '{print $2}' | sort -u)
    return 0
}
validate_isolation_prerequisites

# ── Isolation hints (#671 Part A) ────────────────────────────────────
# In an isolated run the clone is the run's repository. Every stop names
# the clone path and the exact command that resumes it from the owner
# checkout: owner decisions made after a stop — caps, the independence
# exception, milestone sign-off, /review-decide, tags — must reach the
# clone, never the owner checkout (which this run never reads).
_iso_active() { [[ "${CCT_AUTO_BUILD_ISOLATED:-}" == "1" && -n "${CCT_AUTO_BUILD_OWNER_DIR:-}" ]]; }
_iso_resume_cmd() {
    if [[ -n "${CCT_AUTO_BUILD_RESUME_CMD:-}" ]]; then
        printf '%s' "$CCT_AUTO_BUILD_RESUME_CMD"
    elif _iso_active && [[ -n "${CCT_AUTO_BUILD_LAUNCHER:-}" ]]; then
        printf 'cd %q && bash %q %q --resume' "$CCT_AUTO_BUILD_OWNER_DIR" "$CCT_AUTO_BUILD_LAUNCHER" "$FEATURE_ID"
    else
        printf 'scripts/auto-build-loop.sh %s --resume' "$FEATURE_ID"
    fi
}
_iso_fresh_cmd() {
    if [[ -n "${CCT_AUTO_BUILD_FRESH_CMD:-}" ]]; then
        printf '%s' "$CCT_AUTO_BUILD_FRESH_CMD"
    elif _iso_active && [[ -n "${CCT_AUTO_BUILD_LAUNCHER:-}" ]]; then
        printf 'cd %q && bash %q %q' "$CCT_AUTO_BUILD_OWNER_DIR" "$CCT_AUTO_BUILD_LAUNCHER" "$FEATURE_ID"
    else
        printf 'scripts/auto-build-loop.sh %s' "$FEATURE_ID"
    fi
}
_iso_notify_note() {
    _iso_active || return 0
    printf ' — isolated run: clone %s (owner decisions belong there); resume: %s' "$PROJECT_DIR" "$(_iso_resume_cmd)"
}
_isolation_stop_hint() {
    _iso_active || return 0
    local clone="${PROJECT_DIR:-}" owner="${CCT_AUTO_BUILD_OWNER_DIR:-}"
    [[ -n "$clone" && -n "$owner" ]] || return 0
    local cfg="${CONFIG_PATH:-}"
    [[ -n "$cfg" ]] || cfg="$clone/specs/$FEATURE_ID/automation.json"
    case "$cfg" in
        /*) ;;
        *) cfg="$clone/$cfg" ;;
    esac
    local summary="${SUMMARY_MD:-$clone/specs/$FEATURE_ID/automation-summary.md}"
    local rcmd
    rcmd=$(_iso_resume_cmd)
    {
        echo ""
        echo "[auto-build] isolated run — the run's repository is the clone: $clone"
        echo "  The owner checkout ($owner) is not read by this run. Apply owner decisions in the clone:"
        echo "    caps (caps.*) and the independence exception (review.allow_same_model.reason): edit and commit $cfg in the clone"
        echo "    milestone sign-off: add 'approved-by: <name> <date>' to $summary in the clone"
        echo "    review decision: cd $(printf '%q' "$clone") && /review-decide approve|reject|retry"
        echo "    tags (for example a1b-vectors-approved): git -C $(printf '%q' "$clone") tag <name>"
        echo "  Resume: $rcmd"
    } >&2
}

# ── --detach: start an unattended run that survives the terminal ──────
#
# WHY THIS EXISTS. `nohup auto-build-loop.sh … &` does not work, and the
# failure looks like a hang: the job stops immediately with "suspended
# (tty output)". The cause is not the `tostop` tty flag — the observed
# failure happened with tostop OFF. Something in the toolchain calls
# tcsetattr() to configure the terminal, and tcsetattr from a background
# process group raises SIGTTOU unconditionally. Redirecting stdout and
# stderr cannot help, because the call is on the terminal itself rather
# than on a stream.
#
# The only reliable fix is to leave the terminal's session, so there is
# no controlling terminal to configure: fork, setsid, then exec. macOS
# ships no setsid(1), so python3 performs the fork — it is already a hard
# dependency of this toolkit.
#
# Observed 2026-10-28: a run launched with `nohup … &` sat stopped at
# preflight indefinitely, doing nothing, while appearing to be running.
if [[ "$DETACH" == "true" ]]; then
    if [[ "$DRY_RUN" == "true" ]]; then
        echo "Error: --detach and --dry-run are contradictory (a dry run prints its plan to this terminal)." >&2
        exit 1
    fi
    if ! command -v python3 &>/dev/null; then
        echo "Error: --detach needs python3 (macOS has no setsid(1))." >&2
        exit 1
    fi
    DETACH_LOG="${CCT_AUTOBUILD_LOG:-$PROJECT_DIR/$AUTOBUILD_ROOT/$FEATURE_ID.log}"
    mkdir -p "$(dirname "$DETACH_LOG")"
    # Re-detaching is prevented by ORIGINAL_ARGS, which excludes --detach —
    # not by any environment flag. Nothing here reads one.
    python3 - "$0" "$DETACH_LOG" "$PROJECT_DIR" \
        "${ORIGINAL_ARGS[@]}" <<'DETACH_PY'
import os, sys

script, log, project = sys.argv[1], sys.argv[2], sys.argv[3]
passthrough = sys.argv[4:]

# STARTUP HANDSHAKE, NOT A BARE FORK.
# A bare fork lets the parent print "detached" and exit 0 while the child has
# not yet called setsid(), opened the log, or crossed exec — so "started" was
# a guess. Closing the terminal in that window, or a failing exec, produced a
# success message and no run. The pipe closes this gap: its write end is
# close-on-exec (Python's default for os.pipe), so a SUCCESSFUL exec closes it
# and the parent's read returns EOF. A FAILING exec writes the reason through
# it first. The parent therefore blocks until the child has really detached
# and really crossed exec, and reports whichever actually happened.
read_fd, write_fd = os.pipe()

pid = os.fork()
if pid > 0:
    os.close(write_fd)
    reply = b""
    while True:
        chunk = os.read(read_fd, 4096)
        if not chunk:
            break
        reply += chunk
    os.close(read_fd)
    # EOF ALONE IS NOT SUCCESS. A child killed between fork and exec — a
    # signal, an OOM kill, an interpreter crash — closes the pipe without
    # writing, which is byte-for-byte what a successful exec looks like. The
    # child therefore sends a READY sentinel immediately before exec: EOF
    # preceded by the sentinel means exec ran, EOF without it means the child
    # died before reaching exec, and a sentinel followed by text means exec
    # itself failed and said why.
    if not reply.startswith(b"\x01"):
        # A reason means the child reported its own failure before reaching
        # the sentinel; print it as it stands rather than wrapping it in a
        # verdict of our own, which would both double the prefix and claim
        # something less precise than what the child already said.
        sys.stderr.write(
            reply.decode("utf-8", "replace") if reply
            else "auto-build: the detached child died before it could start the run"
                 " (no reason reported)\n"
        )
        raise SystemExit(127)
    reason = reply[1:]
    if reason:
        sys.stderr.write(reason.decode("utf-8", "replace"))
        raise SystemExit(127)
    print(f"auto-build detached — pid {pid}, log: {log}")
    print(f"follow it with:  tail -f {log}")
    raise SystemExit(0)

os.close(read_fd)
try:
    # New session: no controlling terminal, so tcsetattr in any descendant
    # returns ENOTTY instead of stopping the run, and closing the terminal
    # cannot deliver SIGHUP to it.
    os.setsid()
    os.dup2(os.open(os.devnull, os.O_RDONLY), 0)
    fd = os.open(log, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
    os.dup2(fd, 1)
    os.dup2(fd, 2)
    os.chdir(project)
    # READY: everything that can fail before exec has succeeded. Written
    # before execvp so a successful exec leaves exactly this byte, and a
    # death before this point leaves nothing.
    os.write(write_fd, b"\x01")
    os.execvp("bash", ["bash", script] + passthrough)
except BaseException as exc:
    detail = (
        f"auto-build: could not start the detached run: {exc}\n"
        f"  tried: bash {script} {' '.join(passthrough)}\n"
    )
    try:
        os.write(write_fd, detail.encode())
    except OSError:
        pass
    # Also to the log, for the case where the parent is already gone.
    try:
        sys.stderr.write(detail)
        sys.stderr.flush()
    except Exception:
        pass
    os._exit(127)
DETACH_PY
    exit $?
fi
LEDGER_DIR="$PROJECT_DIR/$AUTOBUILD_ROOT/$FEATURE_ID"
STATE="$LEDGER_DIR/state.json"
EVENTS="$LEDGER_DIR/events.jsonl"
SUMMARY_MD="$SPEC_DIR/automation-summary.md"
# Identity of THIS attempt, stamped into the ledger it creates. Ownership
# — not "was the directory there a moment ago" — is what authorises the
# fresh-ledger rollback to delete anything: two concurrent attempts can
# both observe an empty ledger dir, and the loser must never remove the
# winner's live state.
ATTEMPT_ID="$$-${RANDOM}${RANDOM}"

# The verifier gate's private process-group handoff directory. Cleared
# from the ENVIRONMENT first: an inherited value must never be treated as
# driver-owned, or an early failure would recursively delete a directory
# the host chose (round-15 finding 1). Ownership is claimed only after
# this driver's own mktemp -d succeeds.
unset VG_HANDOFF_DIR VG_HANDOFF_OWNED 2>/dev/null || true
VG_HANDOFF_DIR=""
VG_HANDOFF_OWNED=0

# C3 (#239 T6): the visual execution root and the run-scoped private
# request dir, deleted from EXIT and signal paths — so the same rule as
# the handoff dir: an INHERITED value must never be treated as
# driver-owned. Worktree ownership is tracked PER STAGE, because setup
# has two failure points (the driver creates the directory; `git
# worktree add` registers it) and collapsing them into one flag leaks
# the directory whenever registration fails.
unset VG_WT_DIR VG_WT_DIR_OWNED VG_WT_REGISTERED VG_VIS_PRIV VG_VIS_PRIV_OWNED 2>/dev/null || true
VG_WT_DIR=""
VG_WT_DIR_OWNED=0
VG_WT_REGISTERED=0
VG_VIS_PRIV=""
VG_VIS_PRIV_OWNED=0

# T4 defaults — set before preflight-result channel runs
SKIP_ADMISSION=false
HAS_COVERAGE_BLOCK=false
# C2 (#242, plan decision 3): the contract lifecycle keys on the
# verification-wide predicate — a coverage block OR a finalized
# verification.yaml. Either input triggers freeze/-block paths.
HAS_VERIFICATION_ARTIFACT=false
HAS_FROZEN_CONTRACT=false
PREFLIGHT_PATH=""
PREFLIGHT_RESULT_FILE=""
# The admitted coverage contract, pinned in process memory at the moment
# it is validated (import on fresh paths, prerequisite on resume). Gates
# read ONLY this — never the on-disk file, which project code can edit.
FROZEN_CONTRACT=""
PREFLIGHT_CONTRACT_VALIDATED=false
CLOCK_ORIGIN=""
ADMISSION_PASSED=false
ADMISSION_DURATION=0
TEMP_CONFIG=""

# ── Ledger helpers ────────────────────────────────────────────

now_iso() { date -u '+%Y-%m-%dT%H:%M:%SZ'; }
now_epoch() { date '+%s'; }

# Pre-ledger events are held until the ledger exists (FR-7c). Journalling
# early would either fail on the missing directory or create durable state
# that must survive a refused admission — breaking increment B's invariant.
PENDING_EVENTS=""

journal_or_hold() {
    # journal_or_hold <event> [detail]
    local event="$1" detail="${2:-}"
    if [[ -f "$STATE" ]]; then
        journal "$event" "$detail"
    else
        local line
        line=$(printf '{"ts":"%s","event":"%s","detail":%s}' \
            "$(now_iso)" "$event" "$(printf '%s' "$detail" | jq -Rs .)")
        PENDING_EVENTS+="$line"$'\n'
    fi
}

flush_pending_events() {
    # Called after ledger init succeeds. On refusal (no ledger), events
    # go to stderr and are discarded rather than creating durable state.
    if [[ -z "$PENDING_EVENTS" ]]; then return 0; fi
    if [[ -f "$STATE" ]]; then
        printf '%s' "$PENDING_EVENTS" >> "$EVENTS"
        PENDING_EVENTS=""
    else
        while IFS= read -r line; do
            [[ -z "$line" ]] && continue
            echo "[auto-build] pre-ledger event (no ledger): $line" >&2
        done <<< "$PENDING_EVENTS"
        PENDING_EVENTS=""
    fi
}

journal() {
    # journal <event> [detail]
    local event="$1" detail="${2:-}"
    [[ "$DRY_RUN" == "true" ]] && return 0
    printf '{"ts":"%s","event":"%s","detail":%s}\n' \
        "$(now_iso)" "$event" "$(printf '%s' "$detail" | jq -Rs .)" >> "$EVENTS"
}

state_set() {
    # state_set <jq-filter> [--arg k v ...]
    [[ "$DRY_RUN" == "true" ]] && return 0
    local filter="$1"; shift
    local tmp
    tmp=$(mktemp) || { echo "Error: mktemp failed in state_set" >&2; return 1; }
    if jq "$@" "$filter" "$STATE" > "$tmp"; then
        mv "$tmp" "$STATE"
    else
        rm -f "$tmp" 2>/dev/null || true
        echo "Error: jq filter failed in state_set: $filter" >&2
        return 1
    fi
}

state_get() {
    jq -r "$1" "$STATE" 2>/dev/null
}

set_status() {
    local status="$1"
    state_set '.status = $s | .updated = $t' --arg s "$status" --arg t "$(now_iso)"
    journal "status" "$status"
    echo "[auto-build] status: $status" >&2
}

# The HEAD a session starts from is persisted in the ledger before the
# session launches. A driver interrupted before it can record the session's
# commits leaves session_open_head behind; --resume reconciles it first.
session_open_head_clear() {
    [[ -f "${STATE:-}" ]] && state_set 'del(.session_open_head)' >/dev/null 2>&1 || true
}

# An uncommitted edit a session left in tasks.md is the session's, not the
# owner's: a resume message telling the owner to commit the dirty tree must
# not turn the session's cut line into an owner-stated cut. Restore it to HEAD.
session_discard_tasks_edits() {
    local rel="$SPEC_REL/tasks.md"
    [[ -n "$(git -C "$PROJECT_DIR" status --porcelain -- "$rel" 2>/dev/null)" ]] || return 0
    if git -C "$PROJECT_DIR" checkout HEAD -- "$rel" >/dev/null 2>&1; then
        echo "[auto-build] discarded uncommitted session changes to $rel before stopping" >&2
        journal "tasks_md_restored" "uncommitted session edits to $rel discarded before the stop, so they cannot be read as the owner's"
    else
        journal "artifact_error" "could not restore uncommitted $rel before stopping"
    fi
}

# The feature's spec.md, plan.md and automation.json, and every increment's
# s<N>-plan.md and s<N>-spec.md, are the owner's: the origin gate compares its
# alignment record with them, and automation.json carries the owner's
# review.allow_same_model exception (a build session must never grant itself
# the exception, #667). The driver starts every phase, and every recovery that
# sets the current phase, from a clean tree, so an uncommitted change to one
# of them when a session returns or at a stop is the session's (issue #629).
# It is put back as HEAD has it, after its diff is kept in the phase
# directory. A file HEAD does not have is left, and a change the session
# committed itself is the origin gate's to judge. An increment's
# s<N>-tasks.md is not put back: no gate dates it and the driver reads none.
SPEC_FILES_OWNED=(spec.md plan.md automation.json)

# spec_files_owned: the names, one per line, of the spec files put back:
# SPEC_FILES_OWNED, then the increment plans and specs HEAD has directly in
# the spec directory, so one a session deleted is listed too. The increment
# prefix is a lower-case s and digits only. The same rule is tested by
# increment_prefixes in scripts/validate-spec.sh and by the increment loop
# of scripts/check-origin-alignment.sh; the "Increment Artifacts" section of
# shared/skills/spec-workflow/SKILL.md states it. The "#629" section of
# tests/test-auto-build-loop.sh checks this function against the origin gate.
spec_files_owned() {
    local entry name tab=$'\t'
    printf '%s\n' "${SPEC_FILES_OWNED[@]}"
    while IFS= read -r -d '' entry; do
        # "<mode> <type> <object><tab><path>": file entries only.
        [[ "${entry%%"$tab"*}" == *" blob "* ]] || continue
        name="${entry##*/}"
        case "$name" in
            *-plan.md) [[ "${name%-plan.md}" =~ ^s[0-9]+$ ]] || continue ;;
            *-spec.md) [[ "${name%-spec.md}" =~ ^s[0-9]+$ ]] || continue ;;
            *) continue ;;
        esac
        echo "$name"
    done < <(git -C "$PROJECT_DIR" ls-tree -z HEAD -- "$SPEC_REL/" 2>/dev/null || true)
}

# discarded_path <rel> <extension>: prints the first free path of the form
# discarded-<file name>-<k>.<extension>, <k> from 1, in the current phase's
# directory. Non-zero when there is no such directory and none can be made.
discarded_path() {
    local dir base k=1
    [[ -n "${CURRENT_PHASE:-}" && -n "${LEDGER_DIR:-}" ]] || return 1
    dir="$LEDGER_DIR/phase-$CURRENT_PHASE"
    mkdir -p "$dir" 2>/dev/null || return 1
    base="$dir/discarded-${1##*/}"
    while [[ -e "$base-$k.$2" || -L "$base-$k.$2" ]]; do
        k=$((k + 1))
    done
    echo "$base-$k.$2"
}

# keep_discarded_diff <rel>: writes <rel>'s difference from HEAD as plain
# patch text to the path discarded_path gives for .diff, and prints that path
# relative to the project. The working tree's difference comes first; the index's follows, under a line of its own, when what is
# staged is neither HEAD's nor the working tree's. Non-zero, with nothing
# printed and no file left, when it cannot be written or would be empty; the
# caller puts the file back all the same.
keep_discarded_diff() {
    local rel="$1" out against=HEAD
    local gd=(git -C "$PROJECT_DIR" diff --no-color --no-ext-diff --no-textconv --text)
    out=$(discarded_path "$rel" diff) || return 1
    # A file taken out of the index (git rm --cached) counts as deleted for
    # `git diff HEAD`; compared with HEAD's blob, its content is shown.
    if [[ -f "$PROJECT_DIR/$rel" || -L "$PROJECT_DIR/$rel" ]] \
        && [[ -z "$(git -C "$PROJECT_DIR" ls-files -- "$rel" 2>/dev/null)" ]]; then
        against="HEAD:$rel"
    fi
    if ! {
        "${gd[@]}" "$against" -- "$rel" \
            && if ! "${gd[@]}" --quiet -- "$rel" && ! "${gd[@]}" --cached --quiet HEAD -- "$rel"; then
                echo "Staged, and not what the working tree held:" && "${gd[@]}" --cached HEAD -- "$rel"
            fi
    } 2>/dev/null > "$out" || [[ ! -s "$out" ]]; then
        rm -f "$out" 2>/dev/null
        return 1
    fi
    echo "${out#"$PROJECT_DIR"/}"
}

session_discard_spec_edits() {
    local f rel kept note dir moved blocked
    while IFS= read -r f; do
        rel="$SPEC_REL/$f"
        git -C "$PROJECT_DIR" cat-file -e "HEAD:$rel" 2>/dev/null || continue
        [[ -n "$(git -C "$PROJECT_DIR" status --porcelain -- "$rel" 2>/dev/null)" ]] || continue
        # A directory in the file's place is moved to the phase directory
        # first: the checkout would delete the files in it, and no diff holds
        # an untracked one.
        moved="" blocked=""
        if [[ -d "$PROJECT_DIR/$rel" && ! -L "$PROJECT_DIR/$rel" && -n "$(ls -A "$PROJECT_DIR/$rel" 2>/dev/null)" ]]; then
            if dir=$(discarded_path "$rel" dir) && mv "$PROJECT_DIR/$rel" "$dir" 2>/dev/null; then
                moved="; the directory found in its place was moved to ${dir#"$PROJECT_DIR"/}"
            else
                blocked=": the file is missing, a directory is in its place and could not be moved"
            fi
        fi
        kept=$(keep_discarded_diff "$rel") || kept=""
        if [[ -z "$blocked" ]] && git -C "$PROJECT_DIR" checkout HEAD -- "$rel" >/dev/null 2>&1; then
            note="the discarded change could not be kept"
            [[ -z "$kept" ]] || note="the discarded change is kept in $kept"
            note="$note$moved"
            echo "[auto-build] discarded a session's uncommitted edit to $rel: the spec files are the owner's; $note" >&2
            journal "session_spec_edit_discarded" "$rel: a session's uncommitted edit was put back as HEAD has it, so it cannot reach a driver commit; $note"
        else
            note="the change could not be kept"
            [[ -z "$kept" ]] || note="its diff is kept in $kept"
            note="could not put back a session's uncommitted edit to $rel$blocked; $note$moved"
            echo "[auto-build] ERROR: $note" >&2
            journal "artifact_error" "$note"
        fi
    done < <(spec_files_owned)
}

# On TERM/INT/HUP the foreground session process has exited by the time the
# shell runs this trap; record its commits and discard an uncommitted edit to
# tasks.md or to a spec file of spec_files_owned, so only a SIGKILL/crash
# leaves session_open_head behind.
signal_session_cleanup() {
    local _open=""
    if [[ -n "${RS_OPEN_HEAD:-}" ]]; then
        _open="$RS_OPEN_HEAD"
        RS_OPEN_HEAD=""
        record_session_commits "$_open" && session_open_head_clear
    fi
    if [[ -n "$_open" ]]; then
        session_discard_tasks_edits
        session_discard_spec_edits
    fi
    return 0
}

# ── Notification (FR-1, FR-2): pluggable, never blocking ─────

# Placeholder values never enter the command string: each {placeholder} is
# rewritten to a quoted env-var reference, so values containing spaces or
# quotes cannot split words or inject shell syntax.
notify() {
    # notify <reason> <summary>; sets NOTIFY_OK (true|false)
    local reason="$1" summary="$2"
    NOTIFY_OK=false
    local cmd="${CCT_AUTOBUILD_NOTIFY_CMD:-$(cfg '.notify.command' '')}"
    [[ -z "$cmd" ]] && return 0
    local rendered="$cmd"
    rendered="${rendered//\{feature_id\}/\"\$CCT_NOTIFY_FEATURE_ID\"}"
    rendered="${rendered//\{reason\}/\"\$CCT_NOTIFY_REASON\"}"
    rendered="${rendered//\{phase\}/\"\$CCT_NOTIFY_PHASE\"}"
    rendered="${rendered//\{status\}/\"\$CCT_NOTIFY_STATUS\"}"
    rendered="${rendered//\{summary\}/\"\$CCT_NOTIFY_SUMMARY\"}"
    if env CCT_NOTIFY_FEATURE_ID="$FEATURE_ID" \
           CCT_NOTIFY_REASON="$reason" \
           CCT_NOTIFY_PHASE="${CURRENT_PHASE:-0}" \
           CCT_NOTIFY_STATUS="$(state_get '.status' 2>/dev/null || echo preflight)" \
           CCT_NOTIFY_SUMMARY="$summary" \
           bash -c "$rendered" >/dev/null 2>&1; then
        NOTIFY_OK=true
        journal "notified" "$reason"
    else
        journal "notify_failed" "$reason"
    fi
    return 0
}

# ── Parking (FR-15): every breaker writes a record, no proceed path ──

# ── #191 (Increment A of #190): profile-aware breaker disposition ────────────
# Attended profiles keep park() byte-identically. Under `unattended`, every
# breaker resolves to a POLICY TERMINATION — bound, decide, and record;
# never a hung process. Recovery dispositions (adjudicate/swap) are
# increment D and unrequestable (schema-enforced); origin_gate can never be
# anything but terminate in ANY increment.
dispose() {
    # dispose <reason> <detail> [history-json]
    advisory_restore_review_artifact 2>/dev/null || true
    # #609: a session cut short by this stop may have committed: record it.
    if [[ -n "${RS_OPEN_HEAD:-}" ]]; then
        local _rs_open="$RS_OPEN_HEAD"
        RS_OPEN_HEAD=""
        record_session_commits "$_rs_open" && session_open_head_clear
    fi
    # The driver starts from a clean tree, so an uncommitted edit to
    # tasks.md or to a spec file of spec_files_owned at any phase park
    # (including after a review-fix session, past the build commit) is the
    # session's, not an owner fix to commit on resume.
    if [[ -n "${CURRENT_PHASE:-}" && -f "${STATE:-}" ]]; then
        session_discard_tasks_edits
        session_discard_spec_edits
    fi
    if [[ "${PROFILE:-advisory}" != "unattended" ]]; then
        park "$@"
    elif [[ "${TERMINATING:-0}" != "1" ]]; then
        terminate_policy "$@"
    else
        # A breaker firing INSIDE the termination path (best-effort
        # artifacts) must never change the terminal disposition — journal
        # it and return non-zero so the caller aborts its own step. It
        # must not park (exit 4 would contradict terminated_policy).
        journal "artifact_error" "$1 during termination: $2"
        return 1
    fi
}

# ── Run report (#570) ────────────────────────────────────────
# A report never changes a run: a failure is journaled, and both functions
# return 0. RUN_REPORT_NOTE names the ledger copy for the terminal line and
# the notification of a stop, and is empty when there is none.
RUN_REPORT_NOTE=""
write_run_report() {
    RUN_REPORT_NOTE=""
    [[ "$DRY_RUN" == "true" ]] && return 0
    declare -F rr_write >/dev/null || return 0
    local name="${LEDGER_DIR#"$PROJECT_DIR"/}"
    if rr_write "$LEDGER_DIR" "$name" "$SPEC_DIR"; then
        RUN_REPORT_NOTE=" — report: $name/run-report.md"
    else
        journal "artifact_error" "the run report could not be written to $name/run-report.md (the run is not affected)"
    fi
    return 0
}

# embed_run_report [landed] — the committed copy, in automation-summary.md.
# Only for a caller that commits the spec directory next: a park, a milestone
# pause and a resumable termination need the tree and the branch head as they
# are, or --resume refuses.
embed_run_report() {
    [[ "$DRY_RUN" == "true" ]] && return 0
    declare -F rr_render >/dev/null || return 0
    local tmp
    if tmp=$(mktemp) \
        && rr_render "$LEDGER_DIR" "${LEDGER_DIR#"$PROJECT_DIR"/}" "$SPEC_DIR" committed "${1:-}" > "$tmp" \
        && rr_embed "$SUMMARY_MD" "$tmp"; then
        :
    else
        journal "artifact_error" "the run report could not be added to ${SUMMARY_MD#"$PROJECT_DIR"/} (the run is not affected)"
    fi
    rm -f "${tmp:-}"
    return 0
}

# Generate the mandatory triage report (FR-5). Best-effort artifacts are
# attempted by the caller; this report itself is mandatory.
triage_report() {
    local reason="$1" detail="$2"
    local report="$LEDGER_DIR/triage-report.md"
    {
        echo "# Triage report — $FEATURE_ID (terminated_policy)"
        echo ""
        echo "- Reason: \`$reason\`"
        echo "- Detail: $detail"
        echo "- Phase: ${CURRENT_PHASE:-0} of ${MAX_PHASES:-?}"
        echo "- Status at termination: $(state_get '.status' 2>/dev/null || echo preflight)"
        echo "- Branch: ${BRANCH_NAME:-?} (base ${BRANCH_BASE:-?})"
        echo "- Cost: metered \$$(state_get '.totals.cost_usd' 2>/dev/null || echo 0), estimated \$$(state_get '.totals.cost_estimated_usd' 2>/dev/null || echo 0) (cap \$${CAP_COST:-?})"
        if [[ -n "${CAPS_DOWNGRADED_CAUSE:-}" ]]; then
            echo "- Capabilities: DOWNGRADED — $CAPS_DOWNGRADED_CAUSE (push/PR artifacts skipped)"
        fi
        if [[ -f "$SPEC_DIR/verification.yaml" ]]; then
            echo "- verification.yaml: $(awk '/^status:/ {print $2; exit}' "$SPEC_DIR/verification.yaml" 2>/dev/null || echo unknown), $(grep -cE '^FR-[0-9]+[a-z]?:' "$SPEC_DIR/verification.yaml" 2>/dev/null || echo 0) requirement(s) mapped"
        else
            echo "- verification.yaml: not present (attended run — admission applies only to profile: unattended)"
        fi
        echo ""
        echo "The system functioned correctly and deliberately stopped at a"
        echo "defined safety, quality, or budget boundary. Work is preserved."
        echo "Review the reason and this ledger, then resolve the boundary."
        case "$reason" in
            provider_unavailable|review_breaker|review_inconclusive|review_oversized|review_unmeasurable|review_independence)
                echo "This reason MAY be resumable at the review step (#190 D2), if the"
                echo "phase's build commit is still the branch head and the frozen base"
                echo "its ancestor: fix the provider, the breaker's cause, the diff limit,"
                echo "the diff measurement or the model independence setting outside the"
                echo "frozen contract and rerun with --resume; preflight (the reviewer"
                echo "probe included) runs again first, and --resume says why if it refuses."
                ;;
            *)
                echo "This reason ($reason) has no resume arm: a cap, an accounting, a"
                echo "runner or an origin termination needs a fresh run."
                ;;
        esac
        if [[ -d "$LEDGER_DIR/escalations" ]]; then
            echo ""
            echo "Escalation records: $LEDGER_DIR/escalations/"
        fi
        if _iso_active; then
            echo ""
            echo "Isolated run: the run's repository is the clone at $PROJECT_DIR."
            echo "Owner decisions (caps, review.allow_same_model, milestone sign-off, /review-decide, tags) belong in the clone; the owner checkout ($CCT_AUTO_BUILD_OWNER_DIR) is not read by this run."
            echo "Resume from the owner checkout: $(_iso_resume_cmd)"
        fi
    } > "$report" 2>/dev/null || echo "[auto-build] WARN: triage report write failed" >&2
}

# Whether --resume would continue this termination, by its own rule, kept
# with the termination: the branch state it depends on is not in the ledger.
TERMINATION_RESUMABLE=false
record_termination_resumable() {
    local tmp
    TERMINATION_RESUMABLE=false
    [[ "$LEDGER_PRIVATE_FALLBACK" != "true" ]] && terminated_resumable >/dev/null 2>&1 && TERMINATION_RESUMABLE=true
    if tmp=$(mktemp "$LEDGER_DIR/termination.json.XXXXXX") \
        && jq --argjson r "$TERMINATION_RESUMABLE" '.resumable = $r' "$LEDGER_DIR/termination.json" > "$tmp" \
        && mv "$tmp" "$LEDGER_DIR/termination.json"; then
        return 0
    fi
    rm -f "${tmp:-}"
    journal "artifact_error" "whether the termination can be resumed could not be recorded in termination.json"
    return 0
}

# Policy termination (FR-1/FR-3/FR-5): ledger outcome, triage report,
# best-effort commit/push (existing precheck-respecting paths, failures
# journaled, NEVER weakened), notify, exit 6. Distinct from park (exit 4,
# attended+resumable) and from failed (the control system itself broke).
terminate_policy() {
    # terminate_policy <reason> <detail> [history-json]
    local reason="$1" detail="$2" history="${3:-null}"
    TERMINATING=1
    # Terminal evidence (ledger, termination.json, triage report) is the
    # whole point of this path — never roll it back, even if a later step
    # here exits 1.
    disarm_ledger_rollback
    echo "[auto-build] TERMINATED (policy): $reason — $detail" >&2
    if [[ "$DRY_RUN" == "true" ]]; then exit 6; fi
    # Settle the destination before termination.json, the triage report and
    # the skeleton — all of them must land in the same place.
    resolve_evidence_destination
    if [[ ! -f "$STATE" ]]; then
        write_ledger_skeleton
    fi
    mkdir -p "$LEDGER_DIR"
    # A termination never destroys an earlier one: a run resumed after a
    # termination (#190 D2) that terminates again keeps the first record
    # under a dated name (unique_sibling: one second may hold two).
    if [[ -f "$LEDGER_DIR/termination.json" ]]; then
        local _prev_stamp _prev
        _prev_stamp=$(now_epoch)
        _prev=$(unique_sibling "$LEDGER_DIR/termination-$_prev_stamp.json")
        mv "$LEDGER_DIR/termination.json" "$_prev"
        [[ -f "$LEDGER_DIR/triage-report.md" ]] && \
            mv "$LEDGER_DIR/triage-report.md" "$(unique_sibling "$LEDGER_DIR/triage-report-$_prev_stamp.md")"
        journal "termination_kept" "the earlier termination is kept as $(basename "$_prev")"
    fi
    jq -n \
        --arg reason "$reason" --arg detail "$detail" \
        --arg phase "${CURRENT_PHASE:-0}" --arg created "$(now_iso)" \
        --argjson history "$history" \
        '{outcome: "terminated_policy", reason: $reason, detail: $detail,
          phase: ($phase | tonumber), created: $created, history: $history}' \
        > "$LEDGER_DIR/termination.json"
    state_set '.status = "terminated_policy" | .outcome = "terminated_policy"
               | .disposition_reason = $r | .updated = $t' \
        --arg r "$reason" --arg t "$(now_iso)"
    journal "terminated_policy" "$reason: $detail"
    triage_report "$reason" "$detail"
    record_termination_resumable
    # Best-effort artifacts (FR-5): commit + push via the existing
    # precheck-respecting paths. Every skip is journaled with its cause;
    # nothing here can re-enter dispose() (TERMINATING guards recursion).
    # Attempted ONLY when the driver owns the checkout — preflight
    # terminations can fire before the feature-branch checkout, and a
    # blanket commit there would sweep the operator's branch/worktree.
    local _cur
    _cur=$(git -C "$PROJECT_DIR" rev-parse --abbrev-ref HEAD 2>/dev/null || echo "")
    # #242 round-11 finding 2: a checkout the verifier gate found MUTATED
    # must never be swept up by the artifact commit — `git add -A` would
    # stage the app's or evaluator's writes and push them. The taint is
    # the whole point of the git_anomaly disposition.
    if [[ "${VG_TAINTED:-0}" == "1" ]]; then
        journal "artifact_skipped" "commit/push suppressed — the verifier gate found the checkout mutated (git_anomaly); the mutation must not be committed or pushed"
    elif [[ -n "${BRANCH_NAME:-}" && "$_cur" == "$BRANCH_NAME" ]]; then
        # Only the feature's spec directory (summary, collaboration
        # artifacts) is an artifact. Whatever else the aborted session
        # left in the tree stays uncommitted and is named here.
        local _left
        _left=$(git -C "$PROJECT_DIR" status --porcelain 2>/dev/null | grep -v '^?? \.cct/' | grep -vc "^.. ${SPEC_DIR#$PROJECT_DIR/}" || true)
        driver_commit "chore($FEATURE_ID): terminated_policy artifacts [auto-build]" "$SPEC_DIR" \
            || journal "artifact_skipped" "termination commit failed or had nothing to commit (journaled, not blocking)"
        # Asked again: that commit can have moved the head --resume needs.
        record_termination_resumable
        if [[ "$LEDGER_PRIVATE_FALLBACK" != "true" && "$TERMINATION_RESUMABLE" == "false" ]]; then
            embed_run_report
            driver_commit "docs($FEATURE_ID): run report [auto-build]" "$SPEC_DIR" \
                || journal "artifact_skipped" "the run report was not committed (journaled, not blocking)"
        fi
        if [[ "${_left:-0}" -gt 0 ]]; then
            journal "worktree_left_dirty" "$_left uncommitted change(s) from the aborted session left in the working tree, not committed — inspect before the next run (an ignored ledger does not justify committing other changes)"
        fi
        if [[ "${CAN_PUSH:-false}" == "true" ]]; then
            if ! push_branch soft; then
                journal "artifact_skipped" "termination push failed or refused by prechecks"
            fi
        else
            journal "artifact_skipped" "push not attempted (profile cannot push)"
        fi
    else
        journal "artifact_skipped" "commit/push not attempted (driver does not own branch '${_cur:-?}')"
    fi
    # No draft-PR attempt in increment A: a TERMINATING-safe PR path does
    # not exist yet (open_or_update_pr would re-enter dispose); the skip
    # is journaled per FR-5 rather than silently omitted.
    journal "artifact_skipped" "draft PR not attempted (no TERMINATING-safe PR path in #190 increment A)"
    write_run_report
    [[ -n "$RUN_REPORT_NOTE" ]] && echo "[auto-build] TERMINATED$RUN_REPORT_NOTE" >&2
    notify "$reason" "terminated_policy: $detail$RUN_REPORT_NOTE$(_iso_notify_note)"
    exit 6
}

# escalation_resumable <reason> <history-json> — is `--resume` a REAL
# option for this escalation? Kept aligned with the resume dispatcher
# (round-20 finding 1: resumability was special-cased for one reason
# while three others published resumable: true and advised a command
# that always refuses). Prints the reason-specific guidance on stdout
# when the answer is no.
escalation_resumable() {
    local reason="$1" history="${2:-null}"
    case "$reason" in
        cost_accounting_failed)
            echo "This run could not RECORD an invocation's cost, so its ledger understates real spend by an unknown amount"
            echo "--resume deliberately refuses here: resuming would silently forgive the unrecorded spend and enforce caps against a total that never moved"
            echo "Fix the underlying ledger/disk problem (permissions, free space, corrupted state.json)"
            echo "Reconcile the spend from your provider's own billing if you need the real number, then start a FRESH run: $(_iso_fresh_cmd)"
            return 1 ;;
        runner_error)
            echo "The review runner exited without producing a decision, so review state may be inconsistent"
            echo "--resume refuses here: there is no safe boundary to continue from"
            echo "Inspect the findings/decision evidence above, resolve the runner error"
            echo "Then start a FRESH run: $(_iso_fresh_cmd)"
            return 1 ;;
        build_session_timeout)
            echo "The build session exceeded its wall-clock bound and has no automatic recovery"
            echo "--resume refuses here: no resume arm exists for this reason"
            echo "Inspect the session transcript, address what made it hang (or raise build.max_turns / the session bound)"
            echo "Then start a FRESH run: $(_iso_fresh_cmd)"
            return 1 ;;
        provider_unavailable)
            # Ask JSON, not a stringified copy: `jq -r` renders both a
            # JSON null and the provider id "null" as the same shell text,
            # and an evaluator legitimately named "null" IS resolvable, so
            # the dispatcher can still fix it (round-21 finding 1).
            if jq -e 'type == "object" and .provider_scope == "evaluator" and .evaluator == null' \
                <<< "$history" >/dev/null 2>&1; then
                echo "This run's FROZEN contract requires runtime conformance but froze NO evaluator"
                echo "--resume refuses here: a frozen contract cannot gain an evaluator, so configuring one now cannot change this run"
                echo "Add verification.conformance (evaluator + timeout_sec) AND verification.app to automation.json"
                echo "Then start a FRESH run: $(_iso_fresh_cmd)"
                return 1
            fi
            ;;
    esac
    return 0
}

park() {
    # park <reason> <detail> [history-json]
    local reason="$1" detail="$2" history="${3:-null}"
    echo "[auto-build] PARK: $reason — $detail" >&2
    # A park is resumable evidence, not an ordinary refusal — the ledger
    # must survive even if this path itself fails out with exit 1.
    disarm_ledger_rollback
    if [[ "$DRY_RUN" == "true" ]]; then exit 4; fi
    # Settle the destination BEFORE the first write. The config snapshot
    # below is a write into the ledger like any other: deciding shared vs
    # private halfway through would drop it in a rival's directory and
    # leave this attempt's own bundle without it.
    resolve_evidence_destination
    # Preflight-time parks (origin gate, provider health) can fire before
    # init_ledger; a park without a ledger would be unresumable. Bootstrap
    # the full skeleton AND the config snapshot so --resume binds to the
    # admitted policy, not whatever the live file happens to contain later.
    if [[ ! -f "$STATE" ]]; then
        mkdir -p "$LEDGER_DIR"
        if [[ -n "${CONFIG_SNAPSHOT:-}" && -f "$CONFIG_SNAPSHOT" ]]; then
            if [[ ! -f "$LEDGER_DIR/config.snapshot.json" ]]; then
                cp "$CONFIG_SNAPSHOT" "$LEDGER_DIR/config.snapshot.json"
            fi
        fi
        write_ledger_skeleton
    fi
    # A review decision belongs to exactly one breaker instance. Any
    # decision.json still present when a NEW review breaker parks is stale
    # (e.g. left from an earlier retry) and must not auto-resolve this one.
    if [[ "$reason" == "review_breaker" ]]; then
        rm -f "$PROJECT_DIR/.cct/review/decision.json"
    fi
    mkdir -p "$LEDGER_DIR/escalations"
    local n=1
    while [[ -f "$LEDGER_DIR/escalations/esc-$n.json" ]]; do n=$((n + 1)); done
    local esc="$LEDGER_DIR/escalations/esc-$n.json"
    # Resumability is a property of WHERE the evidence landed AND of the
    # REASON. A private bundle is invisible to --resume (that command would
    # resume the rival canonical run instead), and some reasons refuse
    # resume by policy — printing "--resume" for those would hand the
    # operator a command that always fails (round-19 finding 1).
    local actions resumable=true why=""
    if [[ "$LEDGER_PRIVATE_FALLBACK" != "true" ]] && ! why=$(escalation_resumable "$reason" "$history"); then
        resumable=false
        actions=$(printf '%s\n' "$why" | jq -R -s 'split("\n") | map(select(length > 0))')
    fi
    if [[ "$LEDGER_PRIVATE_FALLBACK" == "true" ]]; then
        resumable=false
        actions=$(jq -n --arg dir "$LEDGER_DIR" --arg lock "$LEDGER_SHARED_LOCK" \
            '[("This run could not claim the ledger lock (" + $lock + "), so its evidence is in " + $dir + " — NOT the canonical ledger"),
              "Do NOT rerun with --resume: this bundle is invisible to it, and --resume would continue a different run",
              "Inspect the bundle, confirm no other auto-build run is active, remove the lock if it is stale",
              "Then start a FRESH run once the canonical ledger is clear"]')
    elif [[ -z "${actions:-}" ]]; then
        if _iso_active; then
            actions=$(jq -n --arg clone "$PROJECT_DIR" --arg owner "$CCT_AUTO_BUILD_OWNER_DIR" \
                --arg cmd "$(_iso_resume_cmd)" \
                '["Inspect the history refs above, resolve the blocker in the clone at " + $clone + " (owner decisions — caps, review.allow_same_model, milestone sign-off, /review-decide, tags — belong in the clone; the owner checkout " + $owner + " is not read by this run)",
                  ("Then resume: " + $cmd)]')
        else
            actions=$(jq -n --arg fid "$FEATURE_ID" \
                '["Inspect the history refs above, resolve the blocker (e.g. /review-decide, origin A/B/C, manual fix + commit)",
                  ("Then rerun: scripts/auto-build-loop.sh " + $fid + " --resume")]')
        fi
    fi
    jq -n \
        --arg id "esc-$n" --arg reason "$reason" --arg detail "$detail" \
        --arg phase "${CURRENT_PHASE:-0}" --arg status "$(state_get '.status' 2>/dev/null || echo preflight)" \
        --arg created "$(now_iso)" --argjson history "$history" \
        --argjson actions "$actions" \
        --argjson resumable "$resumable" \
        '{id: $id, reason: $reason, detail: $detail, phase: ($phase | tonumber),
          status_at_escalation: $status, created: $created, history: $history,
          resolved: false, notified: false, resumable: $resumable,
          human_actions: $actions}' > "$esc"
    if [[ -f "$STATE" ]]; then
        state_set '.status = "parked" | .escalations += [$e] | .updated = $t' \
            --arg e "esc-$n" --arg t "$(now_iso)"
        journal "parked" "$reason: $detail"
    fi
    write_run_report
    [[ -n "$RUN_REPORT_NOTE" ]] && echo "[auto-build] PARKED$RUN_REPORT_NOTE" >&2
    notify "$reason" "parked: $detail$RUN_REPORT_NOTE$(_iso_notify_note)"
    if [[ "$NOTIFY_OK" == "true" ]]; then
        local tmp
        tmp=$(mktemp)
        jq '.notified = true' "$esc" > "$tmp" && mv "$tmp" "$esc"
    fi
    # WIP-push-on-escalation (FR-8): pr/merge push the feature branch so the
    # parked state is inspectable remotely. Failure is journaled and NEVER
    # blocks the park (fail-closed). advisory parks locally only.
    if [[ "${CAN_PUSH:-false}" == "true" ]]; then
        local cur wip=false
        cur=$(git -C "$PROJECT_DIR" rev-parse --abbrev-ref HEAD 2>/dev/null || echo "")
        if [[ "$cur" == "$BRANCH_NAME" ]] && push_branch soft; then
            wip=true
        fi
        local tmp
        tmp=$(mktemp)
        jq --argjson w "$wip" '.wip_pushed = $w' "$esc" > "$tmp" && mv "$tmp" "$esc"
    fi
    exit 4
}

# ── Config ────────────────────────────────────────────────────

cfg() {
    # cfg <jq-path> <default>
    local val
    val=$(jq -r "$1 // empty" "$CONFIG_SNAPSHOT" 2>/dev/null)
    if [[ -z "$val" || "$val" == "null" ]]; then echo "$2"; else echo "$val"; fi
}

# merge.method is used as a `gh pr merge --<method>` flag, so it MUST be one of
# the three merge methods — never an arbitrary gh flag (e.g. --admin,
# --delete-branch) that would change the merge's safety semantics.
validate_merge_method() {
    case "$MERGE_METHOD" in
        squash|merge|rebase) ;;
        *)
            echo "Error: merge.method must be one of squash|merge|rebase (got '$MERGE_METHOD')." >&2
            exit 1 ;;
    esac
}

load_config() {
    if [[ ! -f "$CONFIG_PATH" ]]; then
        echo "Error: automation config not found: $CONFIG_PATH" >&2
        echo "Scaffold it with /auto-build or copy shared/templates/sdd/automation-template.json." >&2
        exit 1
    fi
    if ! jq empty "$CONFIG_PATH" 2>/dev/null; then
        echo "Error: automation config is not valid JSON: $CONFIG_PATH" >&2
        exit 1
    fi
    # FR-7a: take an IMMUTABLE snapshot of the config as it exists BEFORE
    # any git operation. preflight() checks out the feature branch, which
    # can change what's at CONFIG_PATH. A temp copy survives branch changes
    # and is the single source of truth for every downstream read — cfg(),
    # admission, the #191 validator. The freeze into the ledger is deferred
    # to init_ledger() (admission must pass first — FR-7a).
    # On resume, bind to the existing frozen snapshot and skip the temp copy.
    if [[ "$DRY_RUN" != "true" && -f "$LEDGER_DIR/config.snapshot.json" ]]; then
        CONFIG_SNAPSHOT="$LEDGER_DIR/config.snapshot.json"
    elif [[ "$DRY_RUN" != "true" ]]; then
        CONFIG_SNAPSHOT=$(mktemp) || { echo "Error: mktemp failed" >&2; exit 1; }
        if ! cp "$CONFIG_PATH" "$CONFIG_SNAPSHOT"; then
            rm -f "$CONFIG_SNAPSHOT" 2>/dev/null || true
            echo "Error: failed to snapshot config from $CONFIG_PATH" >&2
            exit 1
        fi
        TEMP_CONFIG="$CONFIG_SNAPSHOT"
    else
        CONFIG_SNAPSHOT="$CONFIG_PATH"
    fi

    PROFILE="${PROFILE_ARG:-${CCT_AUTOBUILD_PROFILE:-$(cfg '.profile' 'advisory')}}"
    BRANCH_NAME=$(cfg '.branch.name' "feature/$FEATURE_ID")
    BRANCH_BASE=$(cfg '.branch.base' 'master')
    BRANCH_REMOTE=$(cfg '.branch.remote' 'origin')
    MILESTONE_EVERY=$(cfg '.phases.milestone_every' '2')
    MAX_PHASES="${MAX_PHASES_ARG:-$(cfg '.phases.max_phases' '8')}"
    BUILD_MAX_TURNS=$(cfg '.build.max_turns' '80')
    SESSION_TIMEOUT=$(cfg '.build.session_timeout_sec' '1800')
    BUDGET_TOKENS=$(cfg '.build.budget_tokens' '0')
    MAX_FIX_SESSIONS=$(cfg '.build.max_fix_sessions_per_phase' '3')
    # #205: the review LOOP wall-clock (whole loop across rounds), default
    # 900s to preserve the runner's historical value. Distinct from
    # `.review.round_timeout_sec` and from the per-provider `timeout_sec` in
    # providers.toml, which bound a SINGLE reviewer invocation.
    # #227 D2: review.max_rounds shipped in the template but was NEVER read
    # — the gating loop always used the runner's built-in 5, so a user who
    # hit the breaker and raised it in automation.json got the identical
    # breaker with no explanation. Same class as loop_timeout_sec (#205).
    REVIEW_MAX_ROUNDS=$(cfg '.review.max_rounds' '5')
    if ! [[ "$REVIEW_MAX_ROUNDS" =~ ^[0-9]+$ ]] || [[ "$REVIEW_MAX_ROUNDS" -le 0 ]]; then
        echo "[auto-build] WARNING: review.max_rounds '$REVIEW_MAX_ROUNDS' is not a positive integer — using 5" >&2
        REVIEW_MAX_ROUNDS=5
    fi
    REVIEW_LOOP_TIMEOUT_SEC=$(cfg '.review.loop_timeout_sec' '900')
    # A non-numeric value would be evaluated as 0 by the runner's arithmetic
    # comparison, tripping the breaker on the first round of every run.
    if ! [[ "$REVIEW_LOOP_TIMEOUT_SEC" =~ ^[0-9]+$ ]] || [[ "$REVIEW_LOOP_TIMEOUT_SEC" -le 0 ]]; then
        echo "[auto-build] WARNING: review.loop_timeout_sec '$REVIEW_LOOP_TIMEOUT_SEC' is not a positive integer — using 900" >&2
        REVIEW_LOOP_TIMEOUT_SEC=900
    fi
    # #504: the review diff limit. CCT_REVIEW_DIFF_MAX_LINES wins, then
    # review.diff_max_lines from the snapshot (frozen at launch, so a resumed
    # run keeps it without the variable), then the runner's 500. The source
    # is kept for the review_inconclusive stop and its resume.
    REVIEW_DIFF_MAX_LINES=500
    REVIEW_DIFF_MAX_LINES_SOURCE="the default"
    local _diff_cfg
    _diff_cfg=$(cfg '.review.diff_max_lines' '')
    if [[ "$_diff_cfg" =~ ^[1-9][0-9]*$ ]]; then
        REVIEW_DIFF_MAX_LINES="$_diff_cfg"
        REVIEW_DIFF_MAX_LINES_SOURCE="from review.diff_max_lines in automation.json"
    elif [[ -n "$_diff_cfg" ]]; then
        echo "[auto-build] WARNING: review.diff_max_lines '$_diff_cfg' is not a positive integer — ignoring it" >&2
    fi
    if [[ "${CCT_REVIEW_DIFF_MAX_LINES:-}" =~ ^[1-9][0-9]*$ ]]; then
        REVIEW_DIFF_MAX_LINES="$CCT_REVIEW_DIFF_MAX_LINES"
        REVIEW_DIFF_MAX_LINES_SOURCE="from CCT_REVIEW_DIFF_MAX_LINES"
    elif [[ -n "${CCT_REVIEW_DIFF_MAX_LINES:-}" ]]; then
        echo "[auto-build] WARNING: CCT_REVIEW_DIFF_MAX_LINES '$CCT_REVIEW_DIFF_MAX_LINES' is not a positive integer — ignoring it" >&2
    fi
    TEST_CMD=$(cfg '.test.command' '')
    TEST_TIMEOUT=$(cfg '.test.timeout_sec' '1200')
    # T4: the verification.coverage block governs contract initialisation.
    # Detected from the EFFECTIVE config (snapshot on resume, live on fresh)
    # so resume path selection uses frozen state, not a live edit (FR-9e).
    HAS_COVERAGE_BLOCK=false
    if jq -e '.verification.coverage' "$CONFIG_SNAPSHOT" >/dev/null 2>&1; then
        HAS_COVERAGE_BLOCK=true
    fi
    # C2 (#242 plan decision 3): the SECOND lifecycle input — a FINALIZED
    # verification.yaml. A draft is not an input (admission refuses drafts;
    # an attended draft simply hasn't committed to anything yet). On
    # resume this live value is advisory only: compute_preflight_path
    # re-derives contract presence from frozen evidence (a mid-run
    # artifact edit moves nothing, the C1 discipline).
    HAS_VERIFICATION_ARTIFACT=false
    if [[ -f "$SPEC_DIR/verification.yaml" ]]; then
        # Round-2 finding 2: a missing parser helper must be an
        # INSTALLATION error, never "no artifact" — failing open here
        # would silently disable the whole verification lifecycle for a
        # run that shipped a finalized artifact.
        if ! command -v vc_parse_artifact >/dev/null 2>&1; then
            echo "Error: specs/$FEATURE_ID/verification.yaml exists but" >&2
            echo "scripts/lib/verification-common.sh is not loaded — the driver" >&2
            echo "cannot evaluate the verification lifecycle without its parser." >&2
            echo "This is an installation error; a finalized artifact must never" >&2
            echo "be silently ignored." >&2
            exit 1
        fi
        if [[ "$(vc_parse_artifact "$SPEC_DIR/verification.yaml" | awk -F'\t' '$1 == "STATUS" { print $2; exit }')" == "finalized" ]]; then
            HAS_VERIFICATION_ARTIFACT=true
        fi
    fi
    HAS_FROZEN_CONTRACT=$HAS_COVERAGE_BLOCK
    [[ "$HAS_VERIFICATION_ARTIFACT" == "true" ]] && HAS_FROZEN_CONTRACT=true
    CAP_WALL_CLOCK=$(cfg '.caps.wall_clock_sec' '14400')
    CAP_COST=$(cfg '.caps.cost_usd' '25')
    # #191 FR-7: estimate policy for unmetered driver-initiated invocations
    # (review rounds have no cost channel for free-text reviewers). Active
    # under `unattended` always (required — see preflight error below), and
    # for attended configs that opted in via an unattended.budget block.
    # v1 configs have no block → inactive → attended behavior unchanged.
    # NOT cfg(): its `// empty` fallback swallows an explicit `false`.
    ESTIMATE_UNMETERED=$(jq -r 'if .unattended.budget.estimate_unmetered == false then "false" else "true" end' \
        "$CONFIG_SNAPSHOT" 2>/dev/null || echo "true")
    ESTIMATE_PER_INV=$(cfg '.unattended.budget.estimate_usd_per_invocation' '2.0')
    ESTIMATES_ACTIVE=false
    if [[ "$PROFILE" == "unattended" ]]; then
        if [[ "$ESTIMATE_UNMETERED" != "true" ]]; then
            echo "Error: profile 'unattended' with unattended.budget.estimate_unmetered=false" >&2
            echo "is unmeterable-and-unestimable: review invocations have no cost channel and" >&2
            echo "could not debit caps.cost_usd (FR-7). Enable estimate_unmetered." >&2
            exit 1
        fi
        ESTIMATES_ACTIVE=true
    elif [[ "$(cfg '.unattended.budget != null' 'false')" == "true" && "$ESTIMATE_UNMETERED" == "true" ]]; then
        ESTIMATES_ACTIVE=true
    fi
    GATING_REVIEWER=$(jq -r '[.review.reviewers[]? | select(.gating == true)][0].provider // empty' "$CONFIG_SNAPSHOT")
    GATING_SCOPE=$(jq -r '[.review.reviewers[]? | select(.gating == true)][0].scope // "both"' "$CONFIG_SNAPSHOT")
    GATING_SPECIALIZATION=$(jq -r '[.review.reviewers[]? | select(.gating == true)][0].specialization // "general"' "$CONFIG_SNAPSHOT")
    GATING_COUNT=$(jq -r '[.review.reviewers[]? | select(.gating == true)] | length' "$CONFIG_SNAPSHOT")
    # Advisory (non-gating) panel reviewers as TSV rows: provider<TAB>scope<TAB>specialization.
    ADVISORY_REVIEWERS=$(jq -r '.review.reviewers[]? | select(.gating != true)
        | [.provider, (.scope // "both"), (.specialization // "general")] | @tsv' "$CONFIG_SNAPSHOT")

    # FR-1: single hard-coded profile ladder. advisory publishes nothing;
    # pr pushes + opens a PR (never merges); merge additionally arms a
    # GitHub-native gated auto-merge (never merges locally).
    case "$PROFILE" in
        advisory)   CAN_PUSH=false; CAN_OPEN_PR=false; CAN_MERGE=false ;;
        pr)         CAN_PUSH=true;  CAN_OPEN_PR=true;  CAN_MERGE=false ;;
        merge)      CAN_PUSH=true;  CAN_OPEN_PR=true;  CAN_MERGE=true  ;;
        unattended) CAN_PUSH=true;  CAN_OPEN_PR=true;  CAN_MERGE=true  ;;
        *)
            echo "Error: unknown profile '$PROFILE' (expected advisory|pr|merge|unattended)." >&2
            exit 1 ;;
    esac
    # merge-profile config (all fail-closed defaults). enabled is the final
    # switch; require_branch_protection guards merging into an unprotected base.
    MERGE_ENABLED=$(cfg '.merge.enabled' 'false')
    MERGE_REQUIRE_PROTECTION=$(cfg '.merge.require_branch_protection' 'true')
    MERGE_METHOD=$(cfg '.merge.method' 'squash')
    [[ "$CAN_MERGE" == "true" ]] && validate_merge_method
    # #575 FR-6/FR-7: the guidance inbox. Attended profiles read it unless
    # guidance.enabled is false; unattended only when it is true. NOT
    # cfg() for enabled: its `// empty` fallback swallows an explicit false.
    local _g_enabled
    _g_enabled=$(jq -r '.guidance.enabled | if . == null then "" else tostring end' "$CONFIG_SNAPSHOT" 2>/dev/null || true)
    GUIDANCE_MAX_NOTES=$(cfg '.guidance.max_notes_per_phase' "$RG_DEFAULT_MAX_NOTES")
    GUIDANCE_MAX_BYTES=$(cfg '.guidance.max_note_bytes' "$RG_DEFAULT_MAX_BYTES")
    GUIDANCE_ENABLED=true; GUIDANCE_OFF_WHY=""
    if [[ "$PROFILE" == "unattended" && "$_g_enabled" != "true" ]]; then
        GUIDANCE_ENABLED=false
        GUIDANCE_OFF_WHY="profile unattended reads the inbox only with guidance.enabled: true in automation.json"
    elif [[ "$_g_enabled" == "false" ]]; then
        GUIDANCE_ENABLED=false
        GUIDANCE_OFF_WHY="guidance.enabled is false in automation.json"
    fi
    if [[ -z "$TEST_CMD" ]]; then
        echo "Error: config test.command is required (the driver must be able to verify builds)." >&2
        exit 1
    fi
    # #191 FR-6: the dedicated automation-config validator gates every run
    # (v1 configs remain valid; violations are a config error, exit 1).
    # Fail-closed: a missing validator is an install error, never a bypass;
    # `bash` invocation is immune to a lost exec bit (repo convention).
    local _validator="$SCRIPT_DIR/validate-automation-config.sh"
    if [[ ! -f "$_validator" ]]; then
        echo "Error: $_validator is missing — the automation-config gate cannot run." >&2
        exit 1
    fi
    if ! bash "$_validator" "$CONFIG_SNAPSHOT" >/dev/null; then
        echo "Error: automation config failed validation (see violations above)." >&2
        exit 1
    fi
    # The validator checks the config FILE; the unattended contract must
    # hold for the EFFECTIVE profile too. --profile/CCT_AUTOBUILD_PROFILE
    # may downgrade to an attended profile, but can never upgrade INTO
    # unattended past the validator's schema/caps rules: unattended must
    # be declared in the config document itself.
    if [[ "$PROFILE" == "unattended" && "$(cfg '.profile' 'advisory')" != "unattended" ]]; then
        echo "Error: profile 'unattended' must be declared in the automation config" >&2
        echo "(schema_version 2, explicit caps, unattended block) — it cannot be" >&2
        echo "requested via --profile or CCT_AUTOBUILD_PROFILE." >&2
        exit 1
    fi
    # #193 (Increment B of #190): REAL admission control. An unattended
    # run must pass the machine-checkable §11 bar (finalized
    # verification.yaml, full FR coverage, sha binding, executable
    # verifiers, governance, green test.command) BEFORE anything runs.
    # A refusal is a preflight config error (exit 1): the run was never
    # admitted, so there is nothing to terminate. Admitted runs execute
    # unattended — the first increment where that happens. Dry runs skip
    # admission (zero side effects; admission executes test.command).
    # T4: admission moves to preflight_result_channel so its accounting
    # flows through the structured result channel (FR-9a). The terminal-ledger
    # early-exit check stays here — those resumes are decidable without
    # executing the project's test suite.
    SKIP_ADMISSION=false
    if [[ "$PROFILE" == "unattended" && "$DRY_RUN" != "true" ]]; then
        local _resume_status=""
        if [[ "$RESUME" == "true" && -f "$STATE" ]]; then
            _resume_status="$(jq -r '.status // empty' "$STATE" 2>/dev/null)"
        fi
        if [[ "$_resume_status" == "terminated_policy" || "$_resume_status" == "done" ]]; then
            echo "[auto-build] admission skipped: --resume on a terminal ledger (status: $_resume_status) — the resume dispatcher decides." >&2
            SKIP_ADMISSION=true
        fi
    fi
    if [[ -z "$GATING_REVIEWER" ]]; then
        echo "Error: config review.reviewers must contain at least one entry with gating=true." >&2
        exit 1
    fi
    # v1 (increment E): exactly one gating reviewer + N advisory reviewers.
    if [[ "${GATING_COUNT:-0}" -gt 1 ]]; then
        echo "Error: exactly one gating reviewer is supported ($GATING_COUNT found)." >&2
        echo "Mark the extras gating=false (advisory) — multiple gating reviewers are a later increment." >&2
        exit 1
    fi

    # T4: snapshot freeze moved to init_ledger so a refused admission leaves
    # no durable state (FR-7a). CONFIG_SNAPSHOT stays pointing at the live
    # file until admission passes; init_ledger copies it into the ledger.
}

# ── Preflight (FR-2, FR-2a) ──────────────────────────────────

# Governance prerequisites: is this feature allowed to run at all?
# Read-only by construction — no ledger, no worktree, no project code —
# so it is safe to run before every producer, and it MUST: the contract
# initialiser executes the project's own coverage command, and a run
# whose plan was never approved must be refused before that happens.
validate_governance_prerequisites() {
    if [[ ! -f "$SPEC_DIR/plan.md" ]]; then
        echo "Error: specs/$FEATURE_ID/plan.md not found." >&2; exit 1
    fi
    local status
    status=$(sed -n '/^---$/,/^---$/p' "$SPEC_DIR/plan.md" | grep '^status:' | head -1 | sed 's/^status: *//')
    if [[ "$status" != "approved" ]]; then
        echo "Error: plan.md status is '$status' — the Plan Approval Gate requires 'approved'." >&2
        exit 1
    fi
    if ! bash "$SCRIPT_DIR/validate-spec.sh" --feature-id "$FEATURE_ID" >/dev/null 2>&1; then
        echo "Error: validate-spec.sh failed for $FEATURE_ID." >&2
        exit 1
    fi
    if [[ -f "$SPEC_DIR/spec.md" ]] && grep -qE '\[NEEDS CLARIFICATION\]:|\[NEEDS CLARIFICATION:' "$SPEC_DIR/spec.md"; then
        echo "Error: spec.md has unresolved [NEEDS CLARIFICATION] markers." >&2
        exit 1
    fi
}

preflight() {
    # Tools
    if ! command -v git &>/dev/null; then
        echo "Error: git is required." >&2; exit 1
    fi
    if [[ "$BACKEND" == "pi" ]]; then
        if ! "$PI_BIN" version &>/dev/null; then
            echo "Error: pi-code not usable: $PI_BIN (override with CCT_PI_BIN)." >&2
            exit 1
        fi
    elif [[ "$BACKEND" == "codex" ]]; then
        # Preflight the backend that will actually RUN. Falling through to
        # the claude branch here would pass on a host with claude installed
        # and no codex, and fail on a host with codex and no claude — in
        # both cases reporting on a binary this run never invokes.
        # A routed llm profile runs codex-code --llm (#400 S10).
        if [[ -n "${CCT_ROUTING_LLM:-}" ]]; then
            if ! "$CODEX_CODE_BIN" --version &>/dev/null; then
                echo "Error: codex-code not usable: $CODEX_CODE_BIN (override with CCT_CODEX_CODE_BIN)." >&2
                exit 1
            fi
        elif ! "$CODEX_BIN" --version &>/dev/null; then
            echo "Error: codex not usable: $CODEX_BIN (override with CCT_CODEX_BIN)." >&2
            exit 1
        fi
    else
        local _claude_ver
        _claude_ver="$("$CLAUDE_BIN" --version 2>/dev/null)" || _claude_ver=""
        if [[ ! "$_claude_ver" =~ [0-9]+\.[0-9]+ ]]; then
            echo "Error: claude binary not usable: $CLAUDE_BIN (override with CCT_CLAUDE_BIN)." >&2
            echo "If this is an installed claude-code launcher, it may predate the headless" >&2
            echo "passthrough (#195) — re-run: bash adapters/claude-code/setup.sh --sync" >&2
            exit 1
        fi
    fi

    # gh preflight (FR-2a): required only when the profile can push / open PRs.
    if [[ "$CAN_PUSH" == "true" ]]; then
        local gh_fail_kind=""
        gh_fail_kind="$(gh_probe)"
        if [[ -n "$gh_fail_kind" ]]; then
            if [[ "$PROFILE" == "unattended" ]]; then
                # #191 FR-5: push/PR artifacts are BEST-EFFORT under
                # unattended — a missing/unauthenticated gh must never block
                # the terminate-only contract (exit 6 + mandatory
                # ledger/triage). Downgrade the capabilities and journal;
                # every later artifact skip is journaled with its cause too.
                local gh_cause="gh binary not usable: $GH_BIN (override with CCT_GH_BIN)"
                [[ "$gh_fail_kind" == "auth" ]] && gh_cause="'gh auth status' failed"
                CAN_PUSH=false; CAN_OPEN_PR=false; CAN_MERGE=false
                # #193 FR-7: the downgrade is LEDGER STATE, not just a
                # journal line — finalize and the summary must report the
                # effective downgraded-unattended state, never "advisory".
                CAPS_DOWNGRADED_CAUSE="$gh_cause"
                # Defer durable state to init_ledger(): on a fresh run this
                # event is held in PENDING_EVENTS and only persisted if
                # admission passes (FR-7a). On resume STATE already exists
                # legitimately, so journal_or_hold calls journal directly.
                journal_or_hold "capability_downgrade" "$gh_cause — push/PR artifacts will be skipped (best-effort, FR-5)"
                if [[ -f "$STATE" ]]; then
                    state_set '.capability_downgrade = $c' --arg c "$gh_cause"
                fi
                echo "[auto-build] WARN: $gh_cause — unattended run continues without push/PR artifacts." >&2
            elif [[ "$gh_fail_kind" == "binary" ]]; then
                echo "Error: gh binary not usable: $GH_BIN (override with CCT_GH_BIN) — required for profile '$PROFILE'." >&2
                exit 1
            else
                echo "Error: 'gh auth status' failed — authenticate gh before running profile '$PROFILE'." >&2
                exit 1
            fi
        elif [[ "$PROFILE" == "unattended" && -f "$STATE" ]]; then
            # gh recovered since a previously-downgraded run: clear the
            # stale cause so the ledger never contradicts the summary.
            state_set '.capability_downgrade = null'
        fi
    fi

    # CALLED AFTER THE gh PREFLIGHT, DELIBERATELY, and through the same
    # function the dry run uses. Under `unattended` an unusable or
    # unauthenticated gh DOWNGRADES CAN_OPEN_PR to false and the run
    # continues without push/PR artifacts by design (#191 FR-5, best-effort
    # publication protecting the terminate-only contract). Asked before that
    # downgrade, this refused runs that were never going to open a pull
    # request at all. The dry run must therefore apply the same downgrade
    # before asking, or the two paths would answer the same config
    # differently — which is the defect this check exists to prevent, one
    # level up.
    close_target_check "$CAN_OPEN_PR" || exit 1

    # Origin gate — exit >= 2 parks and is never auto-resolved.
    # Skip for unattended: the admission bar (validate-spec.sh --unattended)
    # covers origin alignment and refusing there (exit 1) is the unambiguous
    # signal — running it here first would trigger dispose/terminate before
    # admission can report its structured refusal.
    if [[ "$PROFILE" != "unattended" ]]; then
        local origin_exit=0
        bash "$SCRIPT_DIR/check-origin-alignment.sh" "$FEATURE_ID" >/dev/null 2>&1 || origin_exit=$?
        if [[ $origin_exit -ge 2 ]]; then
            dispose "origin_gate" "check-origin-alignment.sh exit $origin_exit at preflight" \
                "{\"origin_check_exit\": $origin_exit}"
        fi
    fi

    # ── Provider health (FR-2a) — runs AFTER admission so an inadmissible
    #    feature + unhealthy reviewer exits 1 (no ledger), not exit 6.
    #    Clean worktree runs AFTER provider health: a termination must never
    #    touch the worktree, and a dirty worktree should not block termination.
    local health_args=(--provider "$GATING_REVIEWER")
    [[ -n "${CCT_PROVIDER_PROFILE:-}" ]] && health_args=(--profile "$CCT_PROVIDER_PROFILE" "${health_args[@]}")
    if ! bash "$SCRIPT_DIR/providers-health.sh" "${health_args[@]}" >/dev/null 2>&1; then
        dispose "provider_unavailable" "gating reviewer '$GATING_REVIEWER' (or its fallback chain) failed healthcheck" "null"
    fi

    # Reviewer probe (auto-build-reviewer-probe): a healthcheck verifies
    # an install or a port; runs 1 and 3 of 2026-09-09 passed theirs and
    # lost the first round to a reviewer that could not answer. Under
    # unattended, one small request goes through the real review path
    # before anything is built, and must come back with a parseable
    # verdict. Debited as the invocation it is.
    if [[ "$PROFILE" == "unattended" && "$DRY_RUN" != "true" ]]; then
        reviewer_probe
    fi

    # Advisory panel reviewers (FR-5): health-check each; drop the unhealthy
    # ones (warn + journal). An advisory lens being down never blocks the run.
    if [[ -n "$ADVISORY_REVIEWERS" ]]; then
        local _kept="" _prov _scope _spec
        while IFS=$'\t' read -r _prov _scope _spec; do
            [[ -z "$_prov" ]] && continue
            local _ah=(--provider "$_prov")
            [[ -n "${CCT_PROVIDER_PROFILE:-}" ]] && _ah=(--profile "$CCT_PROVIDER_PROFILE" "${_ah[@]}")
            if bash "$SCRIPT_DIR/providers-health.sh" "${_ah[@]}" >/dev/null 2>&1; then
                _kept+=$(printf '%s\t%s\t%s' "$_prov" "$_scope" "$_spec")$'\n'
            else
                echo "[auto-build] advisory reviewer '$_prov' ($_spec) unhealthy — skipped for this run." >&2
                journal_or_hold "advisory_skipped" "$_prov ($_spec) failed healthcheck"
            fi
        done <<< "$ADVISORY_REVIEWERS"
        ADVISORY_REVIEWERS=$(printf '%s' "$_kept" | sed '/^[[:space:]]*$/d')
    fi

    # The driver's own ledger under .cct/ must never be staged or committed.
    # Refuse before any session or commit if .cct/ is tracked or not ignored
    # (issue #666): an unignored ledger would ride into `git add -A` and the
    # review would then refuse the dirty tree.
    local _cct_tracked
    _cct_tracked=$(git -C "$PROJECT_DIR" ls-files -- .cct 2>/dev/null | head -1 || true)
    if [[ -n "$_cct_tracked" ]]; then
        echo "Error: .cct/ is tracked in git ($_cct_tracked). The driver's ledger must stay out of commits: run 'git rm -r --cached .cct', add '.cct/' to .gitignore or .git/info/exclude, commit, then rerun." >&2
        exit 1
    fi
    if ! git -C "$PROJECT_DIR" check-ignore -q -- .cct/ 2>/dev/null; then
        echo "Error: .cct/ is not ignored. The driver's ledger lives there and must never be committed: add '.cct/' to .gitignore or .git/info/exclude, then rerun." >&2
        exit 1
    fi

    # Clean worktree — runs after provider health so a termination (exit 6)
    # never touches dirty files. For normal operation this gates the run
    # before the driver commits anything.
    if [[ -n "$(git -C "$PROJECT_DIR" status --porcelain 2>/dev/null | grep -v '^?? \.cct/')" ]]; then
        echo "Error: worktree is not clean. Commit or stash before starting the loop." >&2
        exit 1
    fi

    # Branch setup: resolve base → create/checkout feature branch → refuse master/main.
    # Runs after the termination path so a termination never mutates branches.
    if [[ "$DRY_RUN" == "true" ]]; then return 0; fi
    if ! git -C "$PROJECT_DIR" rev-parse --verify -q "$BRANCH_BASE" >/dev/null; then
        echo "Error: configured base branch/ref '$BRANCH_BASE' does not exist." >&2
        exit 1
    fi
    if git -C "$PROJECT_DIR" rev-parse --verify -q "$BRANCH_NAME" >/dev/null; then
        git -C "$PROJECT_DIR" checkout -q "$BRANCH_NAME"
    else
        git -C "$PROJECT_DIR" checkout -q -b "$BRANCH_NAME" "$BRANCH_BASE"
    fi
    local cur
    cur=$(git -C "$PROJECT_DIR" rev-parse --abbrev-ref HEAD)
    if [[ "$cur" == "master" || "$cur" == "main" ]]; then
        echo "Error: refusing to run build sessions or commit on '$cur'." >&2
        exit 1
    fi
}

# ── Preflight-result channel (T4, #222) ─────────────────────

# FR-7b0 / FR-7b: frozen-contract prerequisite. On resume with a frozen
# contract (coverage block OR verification artifact — C2 #242, plan
# decision 3) the existing frozen contract MUST be validated BEFORE any
# producer or dispatcher runs — including resume_parked which may execute
# test.command. Missing or corrupt → fail closed (exit 1). Called BEFORE
# resume dispatch, AFTER compute_preflight_path re-derives
# HAS_FROZEN_CONTRACT from frozen evidence.
validate_frozen_contract_prerequisite() {
    if [[ "$RESUME" != "true" || "$HAS_FROZEN_CONTRACT" != "true" ]]; then
        return 0
    fi
    local frozen="$LEDGER_DIR/frozen-contract.json"
    if [[ ! -f "$frozen" ]]; then
        echo "Error: the run froze a verification contract (coverage block or" >&2
        echo "finalized verification.yaml) but no frozen contract exists at" >&2
        echo "$frozen — the run cannot resume without its admitted policy (FR-7b)." >&2
        exit 1
    fi
    if ! jq empty "$frozen" 2>/dev/null; then
        echo "Error: frozen contract at $frozen is not valid JSON" >&2
        echo "— the run cannot resume with a corrupt contract (FR-7b)." >&2
        exit 1
    fi
    if ! validate_contract_json "$frozen"; then
        echo "Error: frozen contract at $frozen failed validation (FR-7b)." >&2
        exit 1
    fi
    echo "[auto-build] frozen contract validated: $frozen" >&2
    PREFLIGHT_CONTRACT_VALIDATED=true
    # The ledger's admitted contract is the AUTHORITY on resume — a
    # schema-valid file is not enough, because "valid but different"
    # (floor 80 quietly rewritten to a valid floor 1) passes every
    # structural check. The disk copy must be semantically identical to
    # what state.json recorded at admission, and the pin comes from the
    # ledger, never the file.
    local _admitted
    _admitted=$(jq -cS '.preflight.contract // empty' "$STATE" 2>/dev/null)
    if [[ -z "$_admitted" ]]; then
        echo "Error: the ledger carries no admitted contract (state.json" >&2
        echo ".preflight.contract) while a frozen contract file exists —" >&2
        echo "the ledger is inconsistent; refusing to resume (FR-4a)." >&2
        exit 1
    fi
    if [[ "$(jq -cS . "$frozen" 2>/dev/null)" != "$_admitted" ]]; then
        echo "Error: frozen contract at $frozen does not match the admitted" >&2
        echo "contract recorded in the ledger — it was modified between runs." >&2
        echo "Refusing to resume with a rewritten policy (FR-4a)." >&2
        exit 1
    fi
    # Pin from the ledger's copy — gates read memory, not disk.
    FROZEN_CONTRACT=$(jq -c '.preflight.contract' "$STATE")
}

# compute_preflight_path: determines the PATH discriminator from
# (mode, profile, block). The table in plan.md is normative.
# Sets global PREFLIGHT_PATH and CLOCK_ORIGIN.
compute_preflight_path() {
    local mode="$1" profile="$2" has_block="$3"  # mode: fresh|resume
    FROZEN_PROFILE=""

    # ── FR-9e: on resume, profile and block presence are properties of the
    #    ADMITTED run frozen in config.snapshot.json, NOT mutable state.json.
    #    Reading state.json live would let someone change profile from
    #    "unattended" to "advisory" (or delete preflight.contract) to skip
    #    admission while the frozen config remains unattended. ──
    if [[ "$mode" == "resume" && -f "$STATE" ]]; then
        local _snapshot_cfg="$LEDGER_DIR/config.snapshot.json"
        local _frozen_profile _frozen_block _state_profile _state_block
        local _have_snapshot=false
        # Derive profile and block presence from the FROZEN config snapshot.
        # It was copied into the ledger at admission time and is immutable.
        if [[ -f "$_snapshot_cfg" ]]; then
            _have_snapshot=true
            _frozen_profile=$(jq -r '.profile // empty' "$_snapshot_cfg" 2>/dev/null || echo "")
            # Legacy snapshots (v1, pre-#193) may omit profile — default to advisory.
            if [[ -z "$_frozen_profile" ]]; then
                _frozen_profile="advisory"
            fi
            _frozen_block=$(jq -e '.verification.coverage' "$_snapshot_cfg" >/dev/null 2>&1 && echo "true" || echo "false")
            # Cross-validate: if state.json disagrees, the ledger was tampered with.
            _state_profile=$(jq -r '.profile // empty' "$STATE" 2>/dev/null || echo "")
            _state_block=$(jq -r '.preflight.contract != null' "$STATE" 2>/dev/null || echo "false")
            if [[ -n "$_state_profile" && "$_state_profile" != "$_frozen_profile" ]]; then
                echo "Error: state.json profile '$_state_profile' conflicts with config.snapshot.json" >&2
                echo "profile '$_frozen_profile' — the ledger has been tampered with (FR-9e)." >&2
                exit 1
            fi
            # Block presence: state.json preflight.contract is additive (set
            # during import, absent on no-block runs). Only reject if snapshot
            # says "has block" but state says "no block" — someone deleted
            # preflight.contract to skip admission detection.
            if [[ "$_frozen_block" == "true" && "$_state_block" != "true" ]]; then
                echo "Error: config.snapshot.json has verification.coverage but state.json" >&2
                echo "has no preflight.contract — the ledger has been tampered with (FR-9e)." >&2
                exit 1
            fi
        else
            # Legacy resume: no config.snapshot.json (pre-Finding-4 fix).
            # Fall back to state.json with a warning.
            echo "[auto-build] WARNING: no config.snapshot.json in ledger — falling back to state.json" >&2
            echo "(this is a legacy parked run; future runs include the snapshot)." >&2
            _frozen_profile=$(jq -r '.profile // empty' "$STATE" 2>/dev/null || echo "advisory")
            _frozen_block=$(jq -r '.preflight.contract != null' "$STATE" 2>/dev/null || echo "false")
        fi
        # Reject CLI/env overrides that conflict with the admitted profile
        if [[ -n "${PROFILE_ARG:-}" && "$PROFILE_ARG" != "$_frozen_profile" ]]; then
            echo "Error: --profile $PROFILE_ARG conflicts with admitted profile '$_frozen_profile'" >&2
            echo "(FR-9e: a resumed run keeps the profile it was admitted with)." >&2
            exit 1
        fi
        # Reject env-var overrides that conflict
        if [[ -n "${CCT_AUTOBUILD_PROFILE:-}" && "$CCT_AUTOBUILD_PROFILE" != "$_frozen_profile" ]]; then
            echo "Error: CCT_AUTOBUILD_PROFILE=$CCT_AUTOBUILD_PROFILE conflicts with admitted profile '$_frozen_profile'" >&2
            echo "(FR-9e: a resumed run keeps the profile it was admitted with)." >&2
            exit 1
        fi
        profile="$_frozen_profile"
        FROZEN_PROFILE="$_frozen_profile"
        # RESET from frozen evidence — the passed-in value carries the LIVE
        # detection, and on resume live inputs (config edits, a
        # verification.yaml finalized mid-run) are not admitted facts. In
        # C1 the passed value equalled the snapshot anyway (the effective
        # config IS the snapshot on resume), so this reset changes nothing
        # for coverage; it exists so the C2 live-artifact input cannot
        # leak into resume path selection. Legacy ledgers (no snapshot)
        # keep the C1 fall-back semantics: the live value stands.
        if [[ "$_have_snapshot" == "true" ]]; then
            has_block=false
        fi
        if [[ "$_frozen_block" == "true" ]]; then
            has_block=true
        fi
        # C2 (#242 plan decision 3): on resume, contract presence is a
        # property of the ADMITTED run. The frozen evidence is the admitted
        # contract itself — state.preflight.contract or the ledger's
        # frozen-contract.json (either alone forces the -block path, and the
        # resume prerequisite then validates ledger consistency: a contract
        # file without an admitted record refuses). The LIVE specs tree is
        # deliberately not consulted: a verification.yaml finalized after
        # the run froze is a mid-run edit and moves nothing until the next
        # fresh run.
        if [[ "${_state_block:-}" == "true" || -f "$LEDGER_DIR/frozen-contract.json" ]]; then
            has_block=true
        fi
        # Rekey the global: prerequisites and gates must see the FROZEN
        # truth, not the live-input detection (which would refuse a
        # legitimately-noblock resume whose artifact appeared mid-run).
        if $has_block; then HAS_FROZEN_CONTRACT=true; else HAS_FROZEN_CONTRACT=false; fi
    fi

    local unattended=false
    [[ "$profile" == "unattended" ]] && unattended=true

    if [[ "$mode" == "fresh" ]]; then
        if $has_block; then
            if $unattended; then
                PREFLIGHT_PATH="fresh-unattended-block"
            else
                PREFLIGHT_PATH="fresh-attended-block"
            fi
        else
            if $unattended; then
                PREFLIGHT_PATH="fresh-unattended-noblock"
            else
                PREFLIGHT_PATH="fresh-attended-noblock"
            fi
        fi
    else  # resume
        if $has_block; then
            if $unattended; then
                PREFLIGHT_PATH="resume-unattended-block"
            else
                PREFLIGHT_PATH="resume-attended-block"
            fi
        else
            if $unattended; then
                PREFLIGHT_PATH="resume-unattended-noblock"
            else
                PREFLIGHT_PATH="resume-attended-noblock"
            fi
        fi
    fi

    # ── Clock origin (FR-9): per-path ──
    # ATTEMPT_START iff this path runs a pre-ledger producer;
    # else the existing `now` (keeps attended no-block byte-identical).
    case "$PREFLIGHT_PATH" in
        fresh-attended-block|fresh-unattended-noblock|fresh-unattended-block|resume-unattended-block|resume-unattended-noblock)
            CLOCK_ORIGIN="$ATTEMPT_START" ;;
        *)  CLOCK_ORIGIN="$(now_epoch)" ;;
    esac
}

# contract_initialiser: T5 (C1) + C2 (#242 FR-4) — freeze every
# verification dimension the run's inputs carry: `coverage` (flat C1
# fields, resolved preset + captured baseline), `verifiers` (every
# deterministic verifier of the finalized artifact), `conformance`
# (evaluator, app contract, resolved interface, criteria set — present
# iff the artifact derives the requirement). One contract object, one
# pin, the C1 tamper/resume rules unchanged.
contract_initialiser() {
    local path="$1"
    local contract="{}"

    # ── coverage (C1 — byte-compatible flat fields) ──
    if [[ "$HAS_COVERAGE_BLOCK" == "true" ]]; then
    local cov_cfg effective
    cov_cfg=$(jq '.verification.coverage' "$CONFIG_SNAPSHOT")
    effective=$(vp_resolve "$PROJECT_DIR" "$cov_cfg" "${TEST_TIMEOUT:-1200}") || {
        echo "Error: preset resolution failed" >&2; exit 1; }

    local command artifact parser timeout_sec baseline
    command=$(jq -r '.command' <<< "$effective")
    artifact=$(jq -r '.artifact' <<< "$effective")
    parser=$(jq -r '.parser' <<< "$effective")
    timeout_sec=$(jq -r '.timeout_sec' <<< "$effective")
    baseline=$(jq -r '.baseline' <<< "$effective")

    local captured_baseline=null
    if [[ "$baseline" == "admission" ]]; then
        local wt_dir
        wt_dir=$(mktemp -d)
        git -C "$PROJECT_DIR" worktree add --detach "$wt_dir" "$BRANCH_BASE" >/dev/null 2>&1 || {
            rm -rf "$wt_dir"; echo "Error: worktree add failed" >&2; exit 1; }
        local cov_rc=0
        captured_baseline=$(cp_collect "$wt_dir" "$effective" 2>&1) || cov_rc=$?
        if [[ $cov_rc -ne 0 ]]; then
            git -C "$PROJECT_DIR" worktree remove -f "$wt_dir" >/dev/null 2>&1 || rm -rf "$wt_dir"
            echo "Error: baseline coverage capture failed (exit $cov_rc)" >&2; exit 1
        fi
        git -C "$PROJECT_DIR" worktree remove -f "$wt_dir" >/dev/null 2>&1 || rm -rf "$wt_dir"
        # A brownfield contract promises no-regression enforcement for every
        # floored metric (FR-4) — a baseline that lacks one cannot keep that
        # promise, so it is inadmissible NOW, not silently ungoverned later.
        local _missing
        _missing=$(jq -r --argjson b "$captured_baseline" '
            [ (if (.min_line_pct != null)   and ($b.line_pct   == null) then "line"   else empty end),
              (if (.min_branch_pct != null) and ($b.branch_pct == null) then "branch" else empty end) ]
            | join(", ")' <<< "$effective")
        if [[ -n "$_missing" ]]; then
            echo "Error: baseline capture produced no $_missing metric, but a floor" >&2
            echo "governs it — a brownfield contract must carry a baseline for every" >&2
            echo "floored metric (FR-4). Fix the coverage tooling or drop the floor." >&2
            exit 1
        fi
    fi

    local floor_at
    floor_at=$(jq -r '.floor_enforced_at // "landing"' <<< "$effective")

    contract=$(jq -n --arg command "$command" --arg artifact "$artifact" --arg parser "$parser" \
       --argjson timeout_sec "$timeout_sec" --arg floor_enforced_at "$floor_at" \
       --argjson preset_id "$(jq '.preset_id' <<< "$effective")" \
       --argjson preset_sha256 "$(jq '.preset_sha256' <<< "$effective")" \
       --argjson baseline "$captured_baseline" --argjson effective "$effective" \
       '{command:$command,artifact:$artifact,parser:$parser,timeout_sec:$timeout_sec,floor_enforced_at:$floor_enforced_at,preset_id:$preset_id,preset_sha256:$preset_sha256,baseline:$baseline} + (if $effective.min_line_pct then {min_line_pct:$effective.min_line_pct} else {} end) + (if $effective.min_branch_pct then {min_branch_pct:$effective.min_branch_pct} else {} end) + (if $effective.max_regression_pct then {max_regression_pct:$effective.max_regression_pct} else {} end)')
    fi

    # ── C2 (#242 FR-4): verifiers + conformance — frozen ONLY from the
    #    validated capture (round-2 finding 1). Unattended: admission
    #    wrote the capture from the SAME parse it validated; freezing a
    #    re-read would let a file swapped after admission be frozen
    #    unvalidated. Attended: the same canonical
    #    validation-and-capture path runs here — coverage in both
    #    directions and every statement_sha recompute against spec.md,
    #    or the run refuses. ──
    if [[ "$HAS_VERIFICATION_ARTIFACT" == "true" ]]; then
        local _vcap
        if [[ "$path" == "fresh-unattended-block" ]]; then
            if [[ -s "${PREFLIGHT_RESULT_FILE:-}" ]] \
               && jq -e '.verification' "$PREFLIGHT_RESULT_FILE" >/dev/null 2>&1; then
                _vcap=$(jq '.verification' "$PREFLIGHT_RESULT_FILE")
            else
                echo "Error: unattended admission passed but wrote no verification" >&2
                echo "capture — refusing to freeze from an unvalidated re-read of" >&2
                echo "specs/$FEATURE_ID/verification.yaml (FR-4)." >&2
                exit 1
            fi
        else
            _vcap=$(vc_capture_validated "$SPEC_DIR/spec.md" "$SPEC_DIR/verification.yaml") || {
                echo "Error: specs/$FEATURE_ID/verification.yaml failed validation" >&2
                echo "against spec.md (see errors above) — an unvalidated artifact" >&2
                echo "must never be frozen (FR-4)." >&2
                exit 1
            }
        fi
        local _vset _cset
        _vset=$(jq '.verifiers' <<< "$_vcap")
        _cset=$(jq '.criteria' <<< "$_vcap")
        if [[ "$(jq 'length' <<< "$_vset")" -gt 0 ]]; then
            # Bounded by test.timeout_sec (the generic suite bound). The
            # plan's earlier verification.test.timeout_sec first source is
            # unreachable — config validation rejects verification.test by
            # name — so it was dropped rather than left inert (round-2
            # finding 4; plan.md corrected).
            local _vtimeout
            _vtimeout=$(jq -r '.test.timeout_sec // 1200' "$CONFIG_SNAPSHOT" 2>/dev/null)
            contract=$(jq --argjson set "$_vset" --argjson t "$_vtimeout" \
                '. + {verifiers: {timeout_sec: $t, set: $set}}' <<< "$contract")
        fi
        if [[ "$(jq 'length' <<< "$_cset")" -gt 0 ]]; then
            # evaluator/app/interface/timeout come from the conformance
            # block; ALL null when it is absent — attended runs surface a
            # missing evaluator at the GATE (FR-10, provider_unavailable),
            # and unattended runs cannot get here blockless (admission
            # refused). The frozen criteria keep the requirement
            # unskippable either way. interface resolves app.interface,
            # else ready.url (FR-6; config validation guarantees one
            # exists whenever the block is present).
            # C3 (#239 FR-10): the evaluator side only. The APP it
            # exercises is frozen ONCE at contract.app below, shared with
            # the visual harness — one lifecycle, one frozen copy.
            local _conf
            _conf=$(jq --argjson criteria "$_cset" '
                (.verification.conformance // null) as $c |
                {evaluator: ($c.evaluator // null),
                 timeout_sec: ($c.timeout_sec // null),
                 criteria: $criteria}' "$CONFIG_SNAPSHOT")
            contract=$(jq --argjson conf "$_conf" '. + {conformance: $conf}' <<< "$contract")
        fi

        # ── C3 (#239 FR-4/FR-12): the visual contract. Frozen from the
        #    SAME validated capture as the criteria above; the gate reads
        #    only this copy, so a post-initialisation config edit moves
        #    nothing. skip_is_failure defaults TRUE — a skipped visual
        #    check is a failure unless an operator explicitly froze the
        #    waiver. ──
        local _xset
        _xset=$(jq '.visual' <<< "$_vcap")
        if [[ "$(jq 'length' <<< "$_xset")" -gt 0 ]]; then
            local _vis
            _vis=$(jq --argjson criteria "$_xset" '
                (.verification.visual // null) as $v |
                {command: ($v.command // null),
                 artifact: ($v.artifact // null),
                 url: ($v.url // null),
                 timeout_sec: ($v.timeout_sec // null),
                 skip_is_failure: (if $v == null or ($v.skip_is_failure == null)
                                   then true else $v.skip_is_failure end),
                 criteria: $criteria}' "$CONFIG_SNAPSHOT")
            contract=$(jq --argjson vis "$_vis" '. + {visual: $vis}' <<< "$contract")
        fi
    fi

    # ── C3 (#239 FR-10): ONE application, frozen once, with its
    #    consumer-facing `interface` RESOLVED at freeze (app.interface,
    #    else ready.url — config validation guarantees one exists). Both
    #    the conformance evaluator and the visual harness read this same
    #    frozen copy; there is no second app object anywhere. Frozen iff
    #    a consumer is: an app with nothing to consume it would be a
    #    launch the gate never needed.
    if jq -e 'has("conformance") or has("visual")' <<< "$contract" >/dev/null 2>&1; then
        local _app
        _app=$(jq '(.verification.app // null) as $a |
                   if $a == null then null
                   else $a + {interface: ($a.interface // $a.ready.url // null)} end' \
               "$CONFIG_SNAPSHOT")
        contract=$(jq --argjson app "$_app" '. + {app: $app}' <<< "$contract")
    fi

    if [[ "$contract" == "{}" ]]; then
        echo "Error: contract initialisation produced an empty contract —" >&2
        echo "the finalized verification.yaml yielded no verifiers and no" >&2
        echo "coverage block is present. Regenerate the artifact." >&2
        exit 1
    fi

    # For unattended paths with existing admission section: merge contract in.
    # The transient .verification capture is consumed above and stripped
    # here — it never reaches import validation (the frozen contract IS
    # its durable form).
    if [[ "$path" == "fresh-unattended-block" && -s "$PREFLIGHT_RESULT_FILE" ]]; then
        local _tmp
        _tmp=$(mktemp)
        jq --argjson contract "$contract" '.contract = $contract | del(.verification)' \
           "$PREFLIGHT_RESULT_FILE" > "$_tmp" && mv "$_tmp" "$PREFLIGHT_RESULT_FILE"
    else
        jq -n --argjson contract "$contract" --arg path "$path" \
           '{schema_version:1,path:$path,contract:$contract}' \
           > "$PREFLIGHT_RESULT_FILE"
    fi
}

# preflight_result_channel: the T4 structured handoff.
# - Validates contract prerequisite (resume+block → load+validate frozen contract)
# - git worktree prune if any applicable producer will attempt isolation
# - Creates result file iff the path emits one
# - Runs producers in order (admission first on fresh-unattended-block, per FR-7a0)
# - Schema-validates returned file
# Returns 0; sets PREFLIGHT_RESULT_FILE (path to imported result, or empty).
preflight_result_channel() {
    local path="$1"

    # Dry runs have zero side effects (FR-1): no admission execution,
    # no worktree prune, no result file.
    [[ "$DRY_RUN" == "true" ]] && return 0

    # ── Result file: for unattended paths the admission gate already
    #    created it and write the admission section via --result-file.
    #    Clear it only for paths that emit no file at all. ──
    case "$path" in
        fresh-attended-block)
            if [[ -z "${PREFLIGHT_RESULT_FILE:-}" ]]; then
                PREFLIGHT_RESULT_FILE=$(mktemp) || {
                    echo "Error: mktemp failed — cannot create preflight result file" >&2
                    exit 1
                }
            fi
            ;;
        fresh-unattended-noblock|fresh-unattended-block|resume-unattended-block|resume-unattended-noblock)
            # Already created and written by the admission gate in the main flow.
            ;;
        *)  # fresh-attended-noblock, resume-attended-noblock, resume-attended-block
            PREFLIGHT_RESULT_FILE=""
            ;;
    esac

    # ── Run remaining producers (after admission) ──
    # The admission bar already ran in the main flow and wrote its result
    # via --result-file to validate-spec.sh. T5 will add the contract
    # initialiser here for fresh-attended-block and fresh-unattended-block.
    case "$path" in
        fresh-attended-block|fresh-unattended-block)
            # Contract already initialised in the main flow (step 5).
            ;;
    esac
}

# validate_preflight_result: enforce the schema's path-discriminator
# contract (oneOf branches). Returns 0 when the result is valid;
# non-zero with a diagnostic on stderr otherwise. The schema is the
# normative source — this is a bash implementation of its rules,
# not a general-purpose JSON Schema validator.
validate_preflight_result() {
    local result_file="$1" expected_path="$2"

    # 1. Must be valid JSON
    if ! jq -e '.' "$result_file" >/dev/null 2>&1; then
        echo "[auto-build] ERROR: preflight result is not valid JSON" >&2
        return 1
    fi

    # 2. Required top-level keys
    local _ver _path
    _ver=$(jq -r '.schema_version // empty' "$result_file")
    _path=$(jq -r '.path // empty' "$result_file")

    if [[ -z "$_ver" || -z "$_path" ]]; then
        echo "[auto-build] ERROR: preflight result missing required keys (schema_version, path)" >&2
        return 1
    fi

    if [[ "$_ver" != "1" ]]; then
        echo "[auto-build] ERROR: preflight result schema_version $_ver != 1 (only v1 is defined)" >&2
        return 1
    fi

    # 3. Path must match expected
    if [[ "$_path" != "$expected_path" ]]; then
        echo "[auto-build] ERROR: preflight result path '$_path' != expected '$expected_path'" >&2
        return 1
    fi

    # 4. Closed schema: no unknown top-level keys
    local _unknown
    _unknown=$(jq -r --argjson allowed '["schema_version","path","contract","admission"]' \
        '[keys[] | select(. as $k | $allowed | index($k) | not)] | join(", ")' \
        "$result_file")
    if [[ -n "$_unknown" ]]; then
        echo "[auto-build] ERROR: preflight result has unknown top-level keys: $_unknown" >&2
        return 1
    fi

    # 5. Per-path required / forbidden sections (oneOf branches)
    # 5. Per-path required / forbidden sections (oneOf branches)
    #    AND nested type validation — section presence alone is not enough;
    #    the contents must match the schema's type contract.
    case "$_path" in
        fresh-attended-block)
            if ! jq -e '.contract' "$result_file" >/dev/null 2>&1; then
                echo "[auto-build] ERROR: fresh-attended-block requires contract section" >&2
                return 1
            fi
            if jq -e '.admission' "$result_file" >/dev/null 2>&1; then
                echo "[auto-build] ERROR: fresh-attended-block forbids admission section" >&2
                return 1
            fi
            validate_contract_section "$result_file" || return 1
            ;;
        fresh-unattended-block)
            if ! jq -e '.contract' "$result_file" >/dev/null 2>&1; then
                echo "[auto-build] ERROR: fresh-unattended-block requires contract section" >&2
                return 1
            fi
            if ! jq -e '.admission' "$result_file" >/dev/null 2>&1; then
                echo "[auto-build] ERROR: fresh-unattended-block requires admission section" >&2
                return 1
            fi
            validate_contract_section "$result_file" || return 1
            validate_admission_section "$result_file" || return 1
            ;;
        fresh-unattended-noblock)
            if ! jq -e '.admission' "$result_file" >/dev/null 2>&1; then
                echo "[auto-build] ERROR: fresh-unattended-noblock requires admission section" >&2
                return 1
            fi
            if jq -e '.contract' "$result_file" >/dev/null 2>&1; then
                echo "[auto-build] ERROR: fresh-unattended-noblock forbids contract section" >&2
                return 1
            fi
            validate_admission_section "$result_file" || return 1
            ;;
        resume-unattended-block|resume-unattended-noblock)
            if ! jq -e '.admission' "$result_file" >/dev/null 2>&1; then
                echo "[auto-build] ERROR: $_path requires admission section" >&2
                return 1
            fi
            if jq -e '.contract' "$result_file" >/dev/null 2>&1; then
                echo "[auto-build] ERROR: $_path forbids contract section" >&2
                return 1
            fi
            validate_admission_section "$result_file" || return 1
            ;;
        *)
            echo "[auto-build] ERROR: preflight result has unknown path '$_path'" >&2
            return 1
            ;;
    esac

    return 0
}

# validate_contract_json: the single authoritative contract predicate.
# Called from the frozen-contract prerequisite (resume) and from
# validate_preflight_result (import). Validates EVERY rule the schema
# and FR-4b require: closed keys, required fields with type constraints,
# at least one floor, preset pairing, baseline/regression rules.
# Accepts a JSON file containing a contract object at the top level
# OR a preflight-result file (looks for .contract).
# Returns 0 when valid; non-zero with diagnostics on stderr otherwise.
validate_contract_json() {
    local file="$1" _errors=0 _ct

    # If the file has a .contract key, extract it; otherwise treat the
    # whole file as the contract object.
    if jq -e '.contract' "$file" >/dev/null 2>&1; then
        _ct=$(jq '.contract' "$file")
    else
        _ct=$(jq '.' "$file")
    fi

    # ── 1. Closed: no unknown keys ──
    local _unknown
    _unknown=$(jq -r --argjson allowed '["command","artifact","parser","timeout_sec","floor_enforced_at","preset_id","preset_sha256","baseline","min_line_pct","min_branch_pct","max_regression_pct","verifiers","conformance","app","visual"]' \
        '[keys[] | select(. as $k | $allowed | index($k) | not)] | join(", ")' <<< "$_ct")
    if [[ -n "$_unknown" ]]; then
        echo "[auto-build] ERROR: contract has unknown keys: $_unknown" >&2
        ((_errors++))
    fi

    # ── C2 (#242): the contract composes optional sections. The C1 flat
    #    coverage fields apply as a unit — ANY of them present means the
    #    coverage rules below all apply; NONE present requires at least
    #    one C2 section (a contract must commit to something). ──
    local _has_cov
    # C3 (#239): `app` and `visual` are contract sections in their own
    # right, not coverage fields. Omitting them here made a
    # conformance-only contract look like a coverage contract with no
    # floors — the C1 rules then demanded a floor that never existed.
    _has_cov=$(jq -r '[keys[] | select(. != "verifiers" and . != "conformance" and . != "app" and . != "visual")] | length > 0' <<< "$_ct")
    if [[ "$_has_cov" != "true" ]] \
       && ! jq -e 'has("verifiers") or has("conformance") or has("visual")' <<< "$_ct" >/dev/null 2>&1; then
        echo "[auto-build] ERROR: contract carries no section (coverage fields, verifiers, conformance, or visual)" >&2
        ((_errors++))
    fi

    # ── C2 verifiers section: closed {timeout_sec, set[]} ──
    if jq -e 'has("verifiers")' <<< "$_ct" >/dev/null 2>&1; then
        if ! jq -e '.verifiers | type == "object"
            and ([keys[] | select(. != "timeout_sec" and . != "set")] | length == 0)
            and (.timeout_sec | type == "number" and . > 0)
            and (.set | type == "array" and length > 0)
            and (.set | all(
                (type == "object")
                and ([keys[] | select(. != "fr" and . != "statement_sha" and . != "test" and . != "metric")] | length == 0)
                and (.fr | type == "string" and test("^FR-[0-9]+[a-z]?$"))
                and (.statement_sha | type == "string" and startswith("sha256:"))
                and (.test | type == "string" and length > 0)
                and (.metric | (type == "string") or (type == "null"))))' \
            <<< "$_ct" >/dev/null 2>&1; then
            echo "[auto-build] ERROR: contract.verifiers invalid — closed {timeout_sec > 0, set: non-empty [{fr, statement_sha, test, metric|null}]}" >&2
            ((_errors++))
        fi
    fi

    # ── C2 conformance section: closed {evaluator, app, interface,
    #    timeout_sec, criteria[]}. Either the evaluator side is fully
    #    configured (block present) or ALL of evaluator/app/interface/
    #    timeout_sec are null (attended blockless — the gate parks
    #    provider_unavailable); the criteria are frozen either way. ──
    if jq -e 'has("conformance")' <<< "$_ct" >/dev/null 2>&1; then
        if ! jq -e '.conformance | type == "object"
            and ([keys[] | select(. != "evaluator" and . != "timeout_sec" and . != "criteria")] | length == 0)
            and has("evaluator") and has("timeout_sec")
            and (.criteria | type == "array" and length > 0)
            and (.criteria | all(
                (type == "object")
                and ([keys[] | select(. != "fr" and . != "statement_sha" and . != "criterion")] | length == 0)
                and (.fr | type == "string" and test("^FR-[0-9]+[a-z]?$"))
                and (.statement_sha | type == "string" and startswith("sha256:"))
                and (.criterion | type == "string" and length > 0)))
            and (
                ((.evaluator == null) and (.timeout_sec == null))
                or
                ((.evaluator | type == "string" and length > 0)
                 and (.timeout_sec | type == "number" and . > 0 and . == floor))
            )' <<< "$_ct" >/dev/null 2>&1; then
            echo "[auto-build] ERROR: contract.conformance invalid — closed {evaluator, timeout_sec, criteria: non-empty [{fr, statement_sha, criterion}]}; evaluator/timeout_sec are both null (blockless attended) or both configured. The APP it exercises is contract.app since #239 C3 — one lifecycle, one frozen copy." >&2
            ((_errors++))
        fi
    fi

    # ── C3 (#239 FR-10): contract.app — ONE application for both runtime
    #    consumers, `interface` RESOLVED at freeze (app.interface, else
    #    ready.url). null only on the blockless attended path, where the
    #    gate parks provider_unavailable rather than launching. The KEY
    #    itself is REQUIRED whenever a runtime consumer is frozen: the
    #    gate keys the shared lifecycle on `.app != null`, so a
    #    configured consumer with no app key would silently bypass the
    #    lifecycle instead of failing loudly here. ──
    if jq -e '(has("conformance") or has("visual")) and (has("app") | not)' <<< "$_ct" >/dev/null 2>&1; then
        echo "[auto-build] ERROR: contract freezes a runtime consumer (conformance or visual) but carries NO app key — the shared lifecycle would be bypassed; freeze app (null only for the blockless attended park)" >&2
        ((_errors++))
    fi
    # VALUE-level coupling, not just key presence: app:null is legal ONLY
    # while every frozen runtime consumer is itself in its all-null
    # (blockless attended) form. A CONFIGURED consumer beside app:null is
    # a contract the gate would read as "skip the lifecycle" — a visual
    # command with no application to point a browser at, or an evaluator
    # with nothing to exercise. The constructor cannot produce this (the
    # config validator couples the blocks), so hitting it means tampered
    # or hand-built frozen state — exactly what this validator exists to
    # refuse.
    if jq -e '.app == null and (
                 (has("conformance") and .conformance.evaluator != null)
                 or (has("visual") and .visual.command != null)
              )' <<< "$_ct" >/dev/null 2>&1; then
        echo "[auto-build] ERROR: contract freezes a CONFIGURED runtime consumer beside app:null — the gate would skip launch/binding/readiness for a consumer that needs a running application; app:null is legal only when every frozen consumer is in its all-null blockless form" >&2
        ((_errors++))
    fi
    if jq -e 'has("app")' <<< "$_ct" >/dev/null 2>&1; then
        if ! jq -e '.app == null or (.app | type == "object"
            and ([keys[] | select(. != "command" and . != "ready" and . != "stop_timeout_sec" and . != "interface")] | length == 0)
            and (.command | type == "string" and length > 0)
            and (.stop_timeout_sec | type == "number" and . > 0 and . == floor)
            and (.interface | type == "string" and length > 0)
            and (.ready | type == "object"
                 and ([keys[] | select(. != "url" and . != "command" and . != "timeout_sec")] | length == 0)
                 and (.timeout_sec | type == "number" and . > 0 and . == floor)
                 and (((has("url")) and (has("command") | not)) or ((has("command")) and (has("url") | not)))))' \
            <<< "$_ct" >/dev/null 2>&1; then
            echo "[auto-build] ERROR: contract.app invalid — closed {command, ready, stop_timeout_sec, interface}; ready carries exactly ONE of url|command; every *_timeout_sec is a positive INTEGER; interface is RESOLVED at freeze" >&2
            ((_errors++))
        fi
    fi

    # ── C3 (#239 FR-4/FR-12): contract.visual. skip_is_failure is frozen
    #    as a BOOLEAN so the gate never decides a default at judgement
    #    time, and url is the frozen browser base (never derived). ──
    if jq -e 'has("visual")' <<< "$_ct" >/dev/null 2>&1; then
        if ! jq -e '.visual | type == "object"
            and ([keys[] | select(. != "command" and . != "artifact" and . != "url" and . != "timeout_sec" and . != "skip_is_failure" and . != "criteria")] | length == 0)
            and (
                ((.command == null) and (.artifact == null) and (.url == null) and (.timeout_sec == null))
                or
                ((.command | type == "string" and length > 0)
                 and (.artifact | type == "string" and length > 0)
                 and (.url | type == "string" and test("^https?://"))
                 and (.timeout_sec | type == "number" and . > 0 and . == floor))
            )
            and (.skip_is_failure | type == "boolean")
            and (.criteria | type == "array" and length > 0)
            and (.criteria | all(
                (type == "object")
                and ([keys[] | select(. != "fr" and . != "statement_sha" and . != "criterion")] | length == 0)
                and (.fr | type == "string" and test("^FR-[0-9]+[a-z]?$"))
                and (.statement_sha | type == "string" and startswith("sha256:"))
                and (.criterion | type == "string" and length > 0)))' \
            <<< "$_ct" >/dev/null 2>&1; then
            echo "[auto-build] ERROR: contract.visual invalid — closed {command, artifact, url, timeout_sec, skip_is_failure, criteria: non-empty [{fr, statement_sha, criterion}]}; command/artifact/url/timeout_sec are ALL null (a visual mapping with no verification.visual — the gate parks) or ALL configured; url http(s), timeout_sec a positive INTEGER, skip_is_failure a BOOLEAN frozen at initialisation" >&2
            ((_errors++))
        fi
    fi

    # ── C1 coverage rules — apply iff any coverage field is present ──
    if [[ "$_has_cov" != "true" ]]; then
        return $_errors
    fi

    # ── 2. Required fields with type constraints ──
    #    ALL required fields must be PRESENT (has()). Nullable fields
    #    (preset_id, preset_sha256, baseline) additionally accept null,
    #    but MISSING ≠ null — a missing required field means the
    #    contract was incompletely written, not that the operator chose
    #    "no preset" or "greenfield".
    if ! jq -e '
        (.command | type == "string" and length > 0) and
        (.artifact | type == "string" and length > 0) and
        ((.parser == "istanbul") or (.parser == "lcov")) and
        (.timeout_sec | type == "number" and . > 0) and
        ((.floor_enforced_at == "landing") or (.floor_enforced_at == "phase")) and
        has("preset_id") and (.preset_id | type == "string" or type == "null") and
        has("preset_sha256") and (.preset_sha256 | type == "string" or type == "null") and
        has("baseline")' <<< "$_ct" >/dev/null 2>&1; then
        echo "[auto-build] ERROR: contract missing or invalid required field" >&2
        echo "  command: non-empty string | artifact: non-empty string" >&2
        echo "  parser: istanbul|lcov | timeout_sec: positive number" >&2
        echo "  floor_enforced_at: landing|phase" >&2
        echo "  preset_id: string|null | preset_sha256: string|null" >&2
        echo "  baseline: null or {line_pct, branch_pct}" >&2
        ((_errors++))
    fi

    # ── 3. At least one floor (min_line_pct or min_branch_pct) ──
    if ! jq -e '(.min_line_pct or .min_branch_pct)' <<< "$_ct" >/dev/null 2>&1; then
        echo "[auto-build] ERROR: contract must set at least one floor (min_line_pct or min_branch_pct)" >&2
        ((_errors++))
    fi

    # ── 4. Floor range 0-100 ──
    for _f in min_line_pct min_branch_pct max_regression_pct; do
        if jq -e "has(\"$_f\")" <<< "$_ct" >/dev/null 2>&1; then
            if ! jq -e ".$_f | type == \"number\" and . >= 0 and . <= 100" <<< "$_ct" >/dev/null 2>&1; then
                echo "[auto-build] ERROR: contract.$_f must be a number 0-100" >&2
                ((_errors++))
            fi
        fi
    done

    # ── 5. Preset pairing: both string or both null ──
    if ! jq -e '((.preset_id | type == "string") and (.preset_sha256 | type == "string")) or
        ((.preset_id | type == "null") and (.preset_sha256 | type == "null"))' <<< "$_ct" >/dev/null 2>&1; then
        echo "[auto-build] ERROR: contract preset_id and preset_sha256 must both be string or both be null" >&2
        ((_errors++))
    fi

    # ── 6. Baseline: null OR object with at least one metric ──
    #    The schema requires .baseline to be present; it can be null (greenfield)
    #    or an object with line_pct and/or branch_pct (brownfield). An empty
    #    object ({}) is invalid. The baseline object is CLOSED — only line_pct
    #    and branch_pct are allowed. Missing baseline was already caught in step 2.
    if jq -e '.baseline | type == "null"' <<< "$_ct" >/dev/null 2>&1; then
        :  # greenfield — valid
    elif jq -e '.baseline | type == "object"' <<< "$_ct" >/dev/null 2>&1; then
        # Closed: no unknown keys inside baseline
        local _bl_unknown
        _bl_unknown=$(jq -r --argjson allowed '["line_pct","branch_pct"]' \
            '[.baseline | keys[] | select(. as $k | $allowed | index($k) | not)] | join(", ")' <<< "$_ct")
        if [[ -n "$_bl_unknown" ]]; then
            echo "[auto-build] ERROR: contract.baseline has unknown keys: $_bl_unknown" >&2
            ((_errors++))
        fi
        # At least one metric, ranges 0-100
        if ! jq -e '.baseline |
            ((.line_pct // .branch_pct) != null) and
            ((.line_pct | (type == "null") or (type == "number" and . >= 0 and . <= 100)) | .) and
            ((.branch_pct | (type == "null") or (type == "number" and . >= 0 and . <= 100)) | .)' <<< "$_ct" >/dev/null 2>&1; then
            echo "[auto-build] ERROR: contract.baseline must have at least one metric (line_pct or branch_pct, each 0-100)" >&2
            ((_errors++))
        fi
    else
        echo "[auto-build] ERROR: contract.baseline must be null or an object" >&2
        ((_errors++))
    fi

    # ── 7. Regression rules (business logic from FR-4b) ──
    #    Brownfield (baseline != null): max_regression_pct REQUIRED
    #    Greenfield (baseline == null): max_regression_pct FORBIDDEN
    if jq -e '.baseline | type == "null"' <<< "$_ct" >/dev/null 2>&1; then
        if jq -e 'has("max_regression_pct")' <<< "$_ct" >/dev/null 2>&1; then
            echo "[auto-build] ERROR: contract.max_regression_pct is forbidden when baseline is null (greenfield)" >&2
            ((_errors++))
        fi
    else
        if ! jq -e 'has("max_regression_pct")' <<< "$_ct" >/dev/null 2>&1; then
            echo "[auto-build] ERROR: contract.max_regression_pct is required when baseline is non-null (brownfield)" >&2
            ((_errors++))
        fi
        # Every floored metric needs a baseline value to regress FROM —
        # a null baseline for a governed metric would silently exempt it
        # from the no-regression promise (FR-4).
        if jq -e '(.baseline | type == "object") and
                  (((.min_line_pct != null)   and (.baseline.line_pct   == null)) or
                   ((.min_branch_pct != null) and (.baseline.branch_pct == null)))' \
                <<< "$_ct" >/dev/null 2>&1; then
            echo "[auto-build] ERROR: brownfield contract.baseline must carry a non-null value for every floored metric (FR-4)" >&2
            ((_errors++))
        fi
    fi

    return $_errors
}

# validate_contract_section: wrapper — calls validate_contract_json for
# a preflight-result file (which carries contract under .contract).
validate_contract_section() {
    validate_contract_json "$1"
}

# validate_admission_section: enforce nested type constraints on the
# admission section (called after confirming the section is present).
validate_admission_section() {
    local result_file="$1" _errors=0 _unknown
    # admission must be an object (not true/false/string)
    if ! jq -e '.admission | type == "object"' "$result_file" >/dev/null 2>&1; then
        echo "[auto-build] ERROR: admission must be an object (not a scalar)" >&2
        ((_errors++))
    fi
    # Closed: admission only allows "test_command"
    _unknown=$(jq -r --argjson allowed '["test_command"]' \
        '[.admission | keys[] | select(. as $k | $allowed | index($k) | not)] | join(", ")' "$result_file")
    if [[ -n "$_unknown" ]]; then
        echo "[auto-build] ERROR: admission has unknown keys: $_unknown" >&2
        ((_errors++))
    fi
    # test_command must be an object
    if ! jq -e '.admission.test_command | type == "object"' "$result_file" >/dev/null 2>&1; then
        echo "[auto-build] ERROR: admission.test_command must be an object" >&2
        ((_errors++))
    fi
    # Closed: test_command only allows "exit_code" and "duration_sec"
    _unknown=$(jq -r --argjson allowed '["exit_code","duration_sec"]' \
        '[.admission.test_command | keys[] | select(. as $k | $allowed | index($k) | not)] | join(", ")' "$result_file")
    if [[ -n "$_unknown" ]]; then
        echo "[auto-build] ERROR: admission.test_command has unknown keys: $_unknown" >&2
        ((_errors++))
    fi
    # exit_code: integer (not fractional — 1.5 is not a valid exit code)
    if ! jq -e '.admission.test_command.exit_code | type == "number" and . == (. | floor)' "$result_file" >/dev/null 2>&1; then
        echo "[auto-build] ERROR: admission.test_command.exit_code must be an integer" >&2
        ((_errors++))
    fi
    # duration_sec: number >= 0
    if ! jq -e '.admission.test_command.duration_sec | type == "number" and . >= 0' "$result_file" >/dev/null 2>&1; then
        echo "[auto-build] ERROR: admission.test_command.duration_sec must be a non-negative number" >&2
        ((_errors++))
    fi
    return $_errors
}

# import_preflight_result: schema-validate and import sections into
# the ledger. Called AFTER init_ledger so the ledger exists.
# Failures are FATAL (exit 1): a result that does not conform to its
# own schema means the channel was corrupted, and the run must stop.
import_preflight_result() {
    local result_file="$1"
    [[ -z "$result_file" || ! -f "$result_file" ]] && return 0

    local schema="$SCRIPT_DIR/../shared/schemas/preflight-result.schema.json"
    if [[ ! -f "$schema" ]]; then
        echo "[auto-build] ERROR: preflight-result schema missing at $schema — cannot import result." >&2
        exit 1
    fi

    # FR-1 (review): validate against the path-discriminator schema.
    # Failures are fatal — a corrupted or tampered result must not be
    # imported silently (the channel would fail open otherwise).
    validate_preflight_result "$result_file" "$PREFLIGHT_PATH" || exit 1

    # Import admission section (if present)
    if jq -e '.admission' "$result_file" >/dev/null 2>&1; then
        local _admission
        _admission=$(jq '.admission' "$result_file")
        if ! state_set '.preflight.admission = $a' --argjson a "$_admission"; then
            echo "[auto-build] ERROR: failed to write preflight.admission to state — result file preserved at $result_file" >&2
            exit 1
        fi
        journal "preflight_admission" "$(jq -c '.admission' "$result_file")"
    fi

    # Import contract section (if present)
    if jq -e '.contract' "$result_file" >/dev/null 2>&1; then
        local _contract _fc_tmp
        _contract=$(jq '.contract' "$result_file")
        if ! state_set '.preflight.contract = $c' --argjson c "$_contract"; then
            echo "[auto-build] ERROR: failed to write preflight.contract to state — result file preserved at $result_file" >&2
            exit 1
        fi
        # Write the frozen contract atomically for gates and resume to read.
        # A partial write (crash mid-append) would corrupt a gate's only source
        # of truth — use temp-write-plus-rename so the file is always complete.
        mkdir -p "$LEDGER_DIR"
        _fc_tmp=$(mktemp "$LEDGER_DIR/frozen-contract.XXXXXX") || {
            echo "Error: mktemp failed for frozen contract" >&2
            exit 1
        }
        if ! jq '.contract' "$result_file" > "$_fc_tmp"; then
            rm -f "$_fc_tmp" 2>/dev/null || true
            echo "[auto-build] ERROR: failed to write frozen contract" >&2
            exit 1
        fi
        if ! mv "$_fc_tmp" "$LEDGER_DIR/frozen-contract.json"; then
            rm -f "$_fc_tmp" 2>/dev/null || true
            echo "[auto-build] ERROR: failed to rename frozen contract into place" >&2
            exit 1
        fi
        journal "preflight_contract" "frozen contract written"
        # Pin the admitted contract in PROCESS MEMORY. Every gate reads
        # this copy, never the file — a build session that edits
        # frozen-contract.json on disk cannot move a floor or disable an
        # enforcement point mid-run (T6 review, finding 2).
        FROZEN_CONTRACT=$(jq -c . "$LEDGER_DIR/frozen-contract.json")
    fi

    rm -f "$result_file"
    echo "[auto-build] preflight result imported (path: $PREFLIGHT_PATH)" >&2
}

# gh_probe — can gh publish from here? Echoes "" (yes), "binary" or "auth".
# READ-ONLY: --version and auth status write nothing, so a dry run may ask
# the same question the real run asks, and get the same answer.
gh_probe() {
    if ! "$GH_BIN" --version >/dev/null 2>&1; then
        echo "binary"
    elif ! ( cd "$PROJECT_DIR" && "$GH_BIN" auth status ) >/dev/null 2>&1; then
        echo "auth"
    fi
}

# close_target_check <effective-can-open-pr> — the ONE decision, so the dry
# run and the real run cannot disagree about the same config.
#
# Takes the publish capability AFTER any gh downgrade has been applied: under
# `unattended` an unusable gh sets CAN_OPEN_PR=false and the run continues
# without PR artifacts by design (#191 FR-5), and a config that will never
# open a pull request must not be refused for lacking a close target.
#
# Prints its reason and returns: 0 nothing to refuse, 1 no target, 2 the
# target could not be read.
close_target_check() {
    local can_open_pr="$1" closes rc=0
    [[ "$can_open_pr" == "true" ]] || return 0
    closes=$(derive_close_ids) || rc=$?
    if [[ "$rc" -ne 0 ]]; then
        echo "Error: could not determine the PR close target — derive_close_ids exited $rc." >&2
        echo "This is a driver fault, not a configuration one: the close target was never read." >&2
        return 2
    fi
    if [[ -z "$closes" ]]; then
        echo "Error: profile '$PROFILE' opens a pull request, but no close target is configured." >&2
        echo "Set pr.closes in $CONFIG_PATH, or an 'issue:' in $SPEC_DIR/plan.md frontmatter." >&2
        echo "(Checked before the run, so it cannot build everything and then refuse to publish.)" >&2
        return 1
    fi
    return 0
}

# These three are defined HERE, above preflight, because preflight calls
# them. A bash function exists only once its definition has EXECUTED: left
# at its old position further down the file, the preflight call to
# derive_close_ids failed 'command not found' and the empty output read as
# "no close target" — a refusal for the wrong reason, indistinguishable
# from the right one.
derive_close_ids() {
    # Echo comma-separated issue numbers for the PR "Closes #N" marker.
    # Config pr.closes wins; else the spec's origin-frontmatter issue number.
    #
    # A READ FAILURE AND AN ABSENT TARGET ARE DIFFERENT ANSWERS, and this
    # function is the only place that can tell them apart. It used to
    # suppress jq's status, fall through to the plan, and end on a bare
    # `echo` — so it returned 0 no matter what broke, and the caller's
    # "driver fault" branch could never run. Nonzero here now means the
    # target could not be READ; empty-with-zero means there genuinely is
    # none.
    #
    # `pr.closes: "none"` is a target too: the PR closes no issue (an
    # origin issue that must stay open). It prints "none", which every
    # caller passes on as pre-pr-check's `--closes none`.
    local ids jq_rc=0
    ids=$(jq -r '(.pr.closes // []) | if type == "string" and . == "none" then "none" else map(tostring) | join(",") end' "$CONFIG_SNAPSHOT" 2>/dev/null) || jq_rc=$?
    if [[ "$jq_rc" -ne 0 ]]; then
        echo "derive_close_ids: jq could not read $CONFIG_SNAPSHOT (exit $jq_rc)" >&2
        return 2
    fi
    if [[ -n "$ids" && "$ids" != "null" ]]; then
        echo "$ids"; return 0
    fi
    local plan="$SPEC_DIR/plan.md"
    # Absent is a legitimate "no target". Present-but-unreadable is not: it
    # is a target this function was prevented from reading.
    if [[ -e "$plan" && ! -r "$plan" ]]; then
        echo "derive_close_ids: $plan exists but is not readable" >&2
        return 2
    fi
    local raw=""
    if [[ -r "$plan" ]]; then
        raw=$(sed -n '/^---$/,/^---$/p' "$plan" \
              | { grep -E '^[[:space:]]*issue:' || true; } \
              | head -1 | sed -E 's/^[[:space:]]*issue:[[:space:]]*//')
    fi
    raw="${raw##*#}"
    printf '%s' "$raw" | tr -cd '0-9'
    echo
}

# ── Worktree prune (T7 — FR-8) ───────────────────────────────

# prune_worktrees: reclaim stale worktree registrations left by a prior
# crash, immediately before THIS RUN creates a throwaway worktree — the
# honest FR-8 trigger. Non-fatal and journalled: a stale registration
# does not affect correctness, and killing a run over housekeeping is
# the worse trade.
prune_worktrees() {
    local out rc=0
    out=$(git -C "$PROJECT_DIR" worktree prune --expire=now 2>&1) || rc=$?
    # FR-8's failure-audit guarantee is unconditional: a nonzero exit with
    # NOTHING on stderr must still leave a journal trail, so a silent
    # failure gets a fallback detail naming the code.
    if [[ $rc -ne 0 && -z "$out" ]]; then
        out="git worktree prune failed (exit $rc)"
    fi
    if [[ -n "$out" ]]; then
        journal_or_hold "worktree_prune" "$out"
    fi
    return 0
}

# ── Coverage gate (T6 — FR-3, FR-4, FR-4a, FR-4b) ────────────

coverage_gate_verdict() {
    # coverage_gate_verdict <frozen-contract-json> <measured-json>
    # Pure policy arithmetic: prints the verdict detail; rc 1 on failure.
    # Governed metrics are exactly those with a configured floor (FR-4b),
    # checked independently; regression is percentage POINTS
    # (baseline − measured), never relative. A floor whose metric the
    # artifact lacks fails closed — absence is not compliance.
    local contract="$1" measured="$2" verdict
    verdict=$(jq -n -c --argjson c "$contract" --argjson m "$measured" '
        def r2: (. * 100 | round) / 100;
        def chk($name; $floor; $val; $base):
            if $floor == null then empty
            elif $val == null then
                {ok: false, detail: "\($name) floor \($floor)% is set but the artifact carries no \($name) metric — failing closed (FR-4b)"}
            elif $val < $floor then
                {ok: false, detail: "\($name) coverage \($val)% is below the floor \($floor)% (FR-3/FR-4)"}
            elif ($c.baseline != null) and ($base == null) then
                {ok: false, detail: "\($name) floor is set but the frozen baseline carries no \($name) metric — regression cannot be enforced, failing closed (FR-4)"}
            elif ($base != null) and ($c.max_regression_pct != null)
                 and (($base - $val) > $c.max_regression_pct) then
                {ok: false, detail: "\($name) coverage \($val)% regressed \(($base - $val) | r2) points from the frozen baseline \($base)% — beyond max_regression_pct \($c.max_regression_pct) (FR-4)"}
            else empty end;
        [ chk("line";   $c.min_line_pct;   $m.line_pct;   $c.baseline.line_pct),
          chk("branch"; $c.min_branch_pct; $m.branch_pct; $c.baseline.branch_pct) ]
        | if length > 0
          then {ok: false, detail: (map(.detail) | join("; "))}
          else {ok: true,
                detail: "line \($m.line_pct // "n/a")% branch \($m.branch_pct // "n/a")% within the frozen contract"}
          end') || return 1
    printf '%s' "$(jq -r '.detail' <<< "$verdict")"
    [[ "$(jq -r '.ok' <<< "$verdict")" == "true" ]]
}

coverage_gate() {
    # coverage_gate <point: phase|landing> [phase-num]
    # Enforcement at floor_enforced_at, reading ONLY the pinned in-memory
    # contract (FR-4a) — the live preset, automation.json, and even the
    # on-disk frozen file are never trusted here, so editing any of them
    # after admission moves nothing. Evidence is collected fresh via
    # cp_collect (FR-5a) in a DETACHED THROWAWAY WORKTREE at HEAD: the
    # coverage command is arbitrary project code running after review, and
    # in the live checkout its side effects would ride into the next
    # driver commit unreviewed. Failure disposes: park (attended) or
    # terminate_policy (unattended), naming the measured number and floor.
    [[ "$DRY_RUN" == "true" ]] && return 0
    [[ "$HAS_COVERAGE_BLOCK" == "true" ]] || return 0
    local point="$1" pn="${2:-}"
    # Every park from this gate records the HEAD it parked at: that commit
    # carries the last review PASS, and the resume arm requires a fresh
    # PASS for anything committed past it before the gate may rerun.
    local _cg_head _cg_hist
    _cg_head=$(git -C "$PROJECT_DIR" rev-parse HEAD 2>/dev/null || echo "")
    _cg_hist=$(jq -n --arg h "$_cg_head" '{parked_head: $h}')
    local where="landing"
    [[ -n "$pn" ]] && where="phase $pn"
    if [[ -z "$FROZEN_CONTRACT" ]]; then
        dispose "coverage_gate" "no pinned frozen contract in memory — the gate cannot enforce without its admitted policy (FR-4a)" "$_cg_hist"
        return 1
    fi
    # Tamper check: the on-disk copy exists for resume and for humans; if
    # it no longer matches what was admitted, something edited it mid-run
    # and the only safe disposition is to stop — not to pick either copy.
    local frozen="$LEDGER_DIR/frozen-contract.json"
    if [[ "$(jq -cS . "$frozen" 2>/dev/null)" != "$(jq -cS . <<< "$FROZEN_CONTRACT")" ]]; then
        dispose "coverage_gate" "frozen contract on disk no longer matches the admitted contract — tampered or corrupted mid-run (FR-4a)" "$_cg_hist"
        return 1
    fi
    local at
    at=$(jq -r '.floor_enforced_at // "landing"' <<< "$FROZEN_CONTRACT")
    case "$at" in
        phase|landing) ;;
        *)
            # An unknown point must dispose, never skip: "skip both gates"
            # is exactly what a tampered value would buy otherwise.
            dispose "coverage_gate" "unknown floor_enforced_at '$at' in the frozen contract — refusing to skip enforcement (FR-4b)" "$_cg_hist"
            return 1
            ;;
    esac
    [[ "$at" == "$point" ]] || return 0

    echo "[auto-build] coverage gate ($where): collecting fresh evidence per the frozen contract" >&2
    # Isolated evidence: detached worktree at HEAD, removed before any
    # driver commit can sweep what the command wrote. HEAD is also the
    # honest subject — it is what lands.
    # FR-8: this gate is about to create a throwaway worktree — reclaim
    # stale registrations first. T6 widened the trigger set beyond the
    # step-3 preflight matrix: attended greenfield-block and attended
    # resume paths reach here without any earlier producer worktree.
    prune_worktrees
    local wt_dir measured err rc=0
    wt_dir=$(mktemp -d)
    if ! git -C "$PROJECT_DIR" worktree add --detach "$wt_dir" HEAD >/dev/null 2>&1; then
        rm -rf "$wt_dir"
        dispose "coverage_gate" "could not create the throwaway worktree for evidence collection at $where" "$_cg_hist"
        return 1
    fi
    err=$(mktemp)
    measured=$(cp_collect "$wt_dir" "$FROZEN_CONTRACT" 2> "$err") || rc=$?
    git -C "$PROJECT_DIR" worktree remove -f "$wt_dir" >/dev/null 2>&1 || rm -rf "$wt_dir"
    if [[ $rc -ne 0 ]]; then
        local why
        why=$(tr '\n' ' ' < "$err"); rm -f "$err"
        dispose "coverage_gate" "coverage evidence collection failed at $where: $why" "$_cg_hist"
        return 1
    fi
    rm -f "$err"

    local detail
    if ! detail=$(coverage_gate_verdict "$FROZEN_CONTRACT" "$measured"); then
        dispose "coverage_gate" "$detail (at $where)" "$_cg_hist"
        return 1
    fi
    journal "coverage_gate" "$where: $detail"
    # The evidence run is separately bounded, but its time still belongs
    # to the run — recheck the global caps so a passing gate cannot carry
    # an over-cap run across the finish line (T6 review, finding 4).
    check_caps
    return 0
}

# ── C2 (#242) T5: the landing verifier gate ──────────────────
# The ONE normative sequence from specs/auto-build-conformance-evaluator
# /plan.md, decision 5. Runs AFTER the coverage gate and BEFORE
# finalize/push/PR.

# vg_toml_get <file> <section> <key> — the provider-profile reader (same
# minimal parser as scripts/providers-health.sh; the driver must not
# source a runner to read one field).
vg_toml_get() {
    local file="$1" section="$2" key="$3"
    [[ -f "$file" ]] || return 0
    awk -v section="$section" -v key="$key" '
        /^\[/ { current = $0; gsub(/[\[\] ]/, "", current) }
        current == section && $0 ~ "^" key " *=" {
            val = $0
            sub(/^[^=]*= */, "", val)
            gsub(/^"|"$/, "", val)
            print val
            exit
        }
    ' "$file"
}

# vg_dirty — the FULL porcelain status, untracked included, minus the
# driver's own ledger. FR-11: an untracked file left by the app or the
# evaluator would otherwise ride into driver_commit's `git add -A`.
vg_dirty() {
    git -C "$PROJECT_DIR" status --porcelain 2>/dev/null | grep -v '^?? \.cct/' || true
}

# vg_fenced_json <capture-file> — print the ONE fenced JSON block in the
# evaluator's stdout. Fails (non-zero) when there is none, more than one,
# or the block is never CLOSED (round-10 finding 4: an unterminated fence
# is truncated output, not a verdict).
vg_fenced_json() {
    local file="$1" count closed
    count=$(awk '/^[[:space:]]*```[[:space:]]*json[[:space:]]*$/ { n++ } END { print n + 0 }' "$file")
    [[ "$count" == "1" ]] || { echo "expected exactly one fenced json block, found $count" >&2; return 1; }
    closed=$(awk '
        /^[[:space:]]*```[[:space:]]*json[[:space:]]*$/ { inblock = 1; next }
        inblock && /^[[:space:]]*```[[:space:]]*$/ { closed = 1; inblock = 0; next }
        END { print closed + 0 }' "$file")
    [[ "$closed" == "1" ]] || { echo "the fenced json block is never closed" >&2; return 1; }
    awk '
        /^[[:space:]]*```[[:space:]]*json[[:space:]]*$/ { inblock = 1; next }
        inblock && /^[[:space:]]*```[[:space:]]*$/ { inblock = 0; next }
        inblock { print }
    ' "$file"
}

# vg_integrity_after <gate-head> — the FR-11 post-execution check. Runs
# after ANY arbitrary execution (deterministic verifiers, the app, the
# evaluator), not only the conformance path (round-10 finding 1: a
# deterministic verifier that edited a tracked file and exited 0 sailed
# past this and its mutation would ride into the summary commit).
# Prints the anomaly detail and returns 1 when the checkout moved.
vg_integrity_after() {
    local gate_head="$1" head_now dirty_now
    head_now=$(git -C "$PROJECT_DIR" rev-parse HEAD 2>/dev/null || echo "")
    dirty_now=$(vg_dirty)
    if [[ "$head_now" != "$gate_head" || -n "$dirty_now" ]]; then
        echo "the verifier gate mutated the checkout (HEAD ${gate_head:0:8} -> ${head_now:0:8}; changes: $(printf '%s' "$dirty_now" | tr '\n' ' ')) — a verifier, the app, or the evaluator wrote to the repository (FR-11)"
        return 1
    fi
    return 0
}

# vg_app_cleanup — EXIT/signal safety net: an interrupt between ca_start
# and the gate's own teardown must not leave the application group alive
# (round-10 finding 3).
VG_APP_PID=""
VG_TAINTED=0
# vg_criteria_mismatch <file> <want-json> <allowed-top-keys-json> <verdict-alternation>
# THE shared identity validator (#239 C3 T7), extracted from C2's inline
# jq so the conformance and visual verdicts cannot drift apart. Prints a
# named mismatch on stdout (empty = clean). The CLOSED shape comes
# first: identity comparison over a malformed document proves nothing
# (C2 round-10 finding 4). The verdict must be an EXACT identity
# multiset of the frozen criteria — missing, duplicated, altered, or
# invented entries are refused, and identity always comes from the
# FROZEN side. Parameters exist because the two call sites differ in
# exactly two ways: the visual document carries additional top-level
# fields, and its verdict vocabulary includes skip|unreached.
vg_criteria_mismatch() {
    local file="$1" want="$2" allowed="$3" verdicts="$4"
    jq -r --argjson want "$want" --argjson allowed "$allowed" --arg vre "^(${verdicts})$" '
        def bad_shape:
          (type != "object")
          or ((keys - $allowed) | length > 0)
          or (has("criteria") | not)
          or (.criteria | type != "array")
          or (.criteria | length == 0)
          or ([.criteria[] | select(
                 (type != "object")
                 or ((keys - ["fr","statement_sha","criterion","verdict","evidence"]) | length > 0)
                 or ((["fr","statement_sha","criterion","verdict","evidence"] - keys) | length > 0)
                 or (.fr | type != "string") or (.statement_sha | type != "string")
                 or (.criterion | type != "string")
                 or ((.verdict | type != "string") or ((.verdict | test($vre)) | not))
                 or (.evidence | type != "string") or ((.evidence | length) == 0))] | length > 0);
        if bad_shape then
          "the verdict document does not match the required closed shape (criteria: non-empty array of {fr, statement_sha, criterion, verdict: " + ($vre | ltrimstr("^(") | rtrimstr(")$")) + ", evidence: non-empty string})"
        else
          (.criteria | map({fr, statement_sha, criterion}) | sort) as $g
          | ($want | sort) as $w
          | if $w != $g then "the echoed criteria are not an exact match of the frozen set (missing, duplicated, altered, or invented entries)"
            else "" end
        end' "$file" 2>/dev/null || echo "the verdict could not be compared with the frozen criteria"
}

# vg_run_isolated <secs> <root> <cmd> <capture> <url> <request> — run the
# frozen visual command bounded, in the execution root, with C1's FULL
# environment discipline composed over ca_run_bounded's. ca_run_bounded
# strips only the handoff capability; C1's cp_run_bounded additionally
# REBINDS CCT_PROJECT_DIR and CCT_SPECS_DIR to the execution root and
# drops OLDPWD (bash 3.2 keeps its export attribute, so a child can read
# the launch directory out of its environ). Without that, harness code
# can follow an inherited path straight back into the canonical checkout
# or .cct. DEV_URL is the FROZEN browser base and CCT_VISUAL_REQUEST the
# driver's request document — the only two values handed over, and the
# cost channel deliberately NOT among them (#239 decision 8; T8).
vg_run_isolated() {
    local secs="$1" root="$2" cmd="$3" cap="$4" url="$5" req="$6"
    ca_run_bounded "$secs" \
        "cd $(printf '%q' "$root") && env -u OLDPWD -u CCT_REVIEW_COST_FILE \
         CCT_PROJECT_DIR=$(printf '%q' "$root") \
         CCT_SPECS_DIR=$(printf '%q' "$root/specs") \
         DEV_URL=$(printf '%q' "$url") \
         CCT_VISUAL_REQUEST=$(printf '%q' "$req") \
         $cmd" "$cap"
}

# vg_wt_cleanup — release the visual execution root and the private
# request dir, deleting ONLY what the ownership flags say this driver
# created (an inherited path is never touched). Handles partial setup:
# registered => `git worktree remove -f`, falling back to `rm -rf`
# FOLLOWED BY a checked `git worktree prune` (removing the directory
# alone leaves .git/worktrees/<name> registered — a stale registration
# is what prune_worktrees exists to clean up after a CRASH; this path
# must not manufacture one); created-but-unregistered => `rm -rf`;
# neither => nothing. An INCOMPLETE release keeps its flags set and
# returns 1, so the EXIT retry runs instead of treating a failed release
# as a finished one. Idempotent: flags are cleared per stage on success.
vg_wt_cleanup() {
    local rc=0
    if [[ -n "${VG_WT_DIR:-}" && "${VG_WT_DIR_OWNED:-0}" == "1" ]]; then
        if [[ "${VG_WT_REGISTERED:-0}" == "1" ]]; then
            if git -C "$PROJECT_DIR" worktree remove -f "$VG_WT_DIR" >/dev/null 2>&1; then
                VG_WT_REGISTERED=0; VG_WT_DIR_OWNED=0; VG_WT_DIR=""
            else
                rm -rf "$VG_WT_DIR" 2>/dev/null || true
                if [[ -e "$VG_WT_DIR" ]]; then
                    rc=1   # keep the flags: EXIT retries
                elif git -C "$PROJECT_DIR" worktree prune --expire=now >/dev/null 2>&1; then
                    VG_WT_REGISTERED=0; VG_WT_DIR_OWNED=0; VG_WT_DIR=""
                else
                    rc=1   # directory gone but the registration is not — retry the prune
                fi
            fi
        else
            rm -rf "$VG_WT_DIR" 2>/dev/null || true
            if [[ -e "$VG_WT_DIR" ]]; then rc=1; else VG_WT_DIR_OWNED=0; VG_WT_DIR=""; fi
        fi
    fi
    if [[ -n "${VG_VIS_PRIV:-}" && "${VG_VIS_PRIV_OWNED:-0}" == "1" ]]; then
        rm -rf "$VG_VIS_PRIV" 2>/dev/null || true
        if [[ -e "$VG_VIS_PRIV" ]]; then rc=1; else VG_VIS_PRIV_OWNED=0; VG_VIS_PRIV=""; fi
    fi
    return $rc
}

vg_app_cleanup() {
    [[ -n "${VG_APP_PID:-}" ]] || return 0
    # Clear the pid ONLY when the group is provably gone — otherwise the
    # EXIT path would have nothing left to retry and the failure would go
    # unreported (round-11 finding 3).
    if ca_stop "$VG_APP_PID" "${VG_APP_STOP_SEC:-10}" >/dev/null 2>&1; then
        VG_APP_PID=""
        return 0
    fi
    echo "[auto-build] WARNING: the conformance app group $VG_APP_PID survived TERM and KILL" >&2
    return 1
}

# Both groups the gate can own: the launched application AND whatever
# bounded command (verifier, probe, healthcheck, evaluator) is running
# right now — exiting from a handler skips ca_run_bounded's own cleanup.
vg_signal_cleanup() {
    if declare -f vg_wt_cleanup >/dev/null 2>&1; then vg_wt_cleanup >/dev/null 2>&1 || true; fi
    if declare -f ca_active_cleanup >/dev/null 2>&1; then ca_active_cleanup >/dev/null 2>&1 || true; fi
    if declare -f vg_app_cleanup >/dev/null 2>&1; then vg_app_cleanup >/dev/null 2>&1 || true; fi
    return 0
}

# vg_debit_conformance <cost-file> <label> — FR-8. One evaluator
# invocation debits the SAME caps as one reviewer invocation. The
# measured value comes EXCLUSIVELY from the adapter-written cost file,
# normalized exactly like scripts/review-round-runner.sh does (a cli
# provider may redirect a whole CLI result stream into it); the
# evaluator's own stdout is model-controlled text and is never a
# measurement channel. Missing, malformed, or negative -> unmetered, so
# the conservative estimate applies and cost can only be OVERstated.
vg_debit_conformance() {
    local cf="$1" label="$2" cost=""
    if [[ -f "$cf" ]]; then
        cost=$(jq -r -s 'map(if type == "array" then .[] else . end)
               | ([.[] | select(.type? == "result")] | last)
                 // (if (length == 1) and ((.[0] | type) == "object")
                        and ((.[0] | has("type")) | not)
                     then .[0] else {} end)
               | if (type == "object") and ((.total_cost_usd | type) == "number")
                  and (.total_cost_usd >= 0)
               then .total_cost_usd else empty end' "$cf" 2>/dev/null || true)
    fi
    # Straight into the shared accounting rule — no temp file to fail on
    # (round-16 finding 2: a failed shim silently dropped BOTH the
    # measurement and the estimate).
    debit_invocation_cost "$cost" "$label"
}

# vg_checkpoint — the mid-sequence integrity check, run after each
# stretch of ARBITRARY execution while the gate is still going. On
# SUCCESS it returns with every resource deliberately alive: the app must
# survive between the conformance and visual consumers, so a checkpoint
# that tore down would defeat the shared lifecycle. On FAILURE it
# delegates to vg_finish — the one path that releases resources and
# disposes — rather than returning and leaving a live app behind.
# Relies on bash dynamic scope for gate_head/hist from verifier_gate.
vg_checkpoint() {
    local anomaly
    if anomaly=$(vg_integrity_after "$gate_head"); then
        return 0
    fi
    vg_finish
    return 1
}

# vg_finish [reason] [detail] — THE single exit path for the verifier
# gate after any arbitrary execution (round-11 finding 1). It runs the
# checkout-integrity epilogue FIRST: a mutated checkout outranks every
# other verdict, taints the run so no artifact commit can sweep it up,
# and disposes git_anomaly. With no reason it simply reports success.
# Relies on bash dynamic scope for gate_head/hist from verifier_gate.
vg_finish() {
    local reason="${1:-}" detail="${2:-}" anomaly
    # The application NEVER outlives the gate, whichever exit is taken —
    # every path after ca_start funnels through here, so teardown belongs
    # here rather than in each branch (a request-publish failure used to
    # dispose with the app still running, and the survivor held the
    # gate's captured stdout open).
    # C3 (#239 T6): the execution root and the private request dir are
    # released FIRST — like the app, they must not outlive the gate on
    # any exit path, and a failed release is its own gate failure.
    if ! vg_wt_cleanup; then
        VG_TAINTED=1
        dispose "${VG_ACTIVE_BLOCK:-visual}_gate" "the visual execution root (or its git registration) could not be released — refusing to land or park with driver-created state left behind${reason:+ (the run was already failing: $reason — $detail)}" "$hist"
        return 1
    fi
    if [[ -n "${VG_APP_PID:-}" ]] && ! vg_app_cleanup; then
        VG_TAINTED=1
        # Name the block that was EXECUTING, not merely which blocks are
        # frozen: in a combined run a teardown failure during the visual
        # block labelled `conformance_gate` sends the operator to the
        # wrong place. Both reasons share the recovery arm, so the label
        # drives diagnosis — which is exactly why a wrong one is costly.
        dispose "${VG_ACTIVE_BLOCK:-conformance}_gate" "the application process group survived TERM and KILL — refusing to land or park with a stray process from the gate${reason:+ (the run was already failing: $reason — $detail)}" "$hist"
        return 1
    fi
    if ! anomaly=$(vg_integrity_after "$gate_head"); then
        VG_TAINTED=1
        state_set '.verifier_gate_tainted = true' 2>/dev/null || true
        local orig=""
        [[ -n "$reason" ]] && orig=" (the run was already failing: $reason — $detail)"
        dispose "git_anomaly" "${anomaly}${orig}" "$hist"
        return 1
    fi
    [[ -n "$reason" ]] || return 0
    dispose "$reason" "$detail" "$hist"
    return 1
}

verifier_gate() {
    [[ "$DRY_RUN" == "true" ]] && return 0
    [[ -n "$FROZEN_CONTRACT" ]] || return 0
    jq -e 'has("verifiers") or has("conformance") or has("visual")' <<< "$FROZEN_CONTRACT" >/dev/null 2>&1 || return 0

    local head hist
    head=$(git -C "$PROJECT_DIR" rev-parse HEAD 2>/dev/null || echo "")
    hist=$(jq -n --arg h "$head" '{parked_head: $h}')

    # C3 (#239 T7): the visual verdict's carry-outs — the critic's
    # summary/fixes for the failing-park message, and the invocation
    # waiver record for the evidence file. Initialised per gate run.
    local VG_VIS_SUMMARY="" VG_VIS_FIXES="" VG_VIS_WAIVER=""

    # C3 (#239 T5): which block a failure is ATTRIBUTED to. Before any
    # consumer begins it reflects what the contract HAS — conformance is
    # the first consumer when present, so a lifecycle failure in a
    # combined run is conformance's; a visual-only run has no conformance
    # to blame. Each consumer then claims it as it BEGINS, so a failure
    # during the visual block is never labelled conformance.
    if jq -e 'has("conformance")' <<< "$FROZEN_CONTRACT" >/dev/null 2>&1; then
        VG_ACTIVE_BLOCK="conformance"
    elif jq -e 'has("visual")' <<< "$FROZEN_CONTRACT" >/dev/null 2>&1; then
        VG_ACTIVE_BLOCK="visual"
    else
        # Verifier-only contracts have neither runtime consumer; their
        # failures keep C2's historical conformance_gate label.
        VG_ACTIVE_BLOCK="conformance"
    fi

    # 1. Tamper check — the whole pinned object (C1's rule, unchanged).
    local frozen="$LEDGER_DIR/frozen-contract.json"
    if [[ "$(jq -cS . "$frozen" 2>/dev/null)" != "$(jq -cS . <<< "$FROZEN_CONTRACT")" ]]; then
        dispose "conformance_gate" "frozen contract on disk no longer matches the admitted contract — tampered or corrupted mid-run (FR-4a)" "$hist"
        return 1
    fi

    # 2. Checkout integrity BEFORE — the gate must run on exactly what
    #    lands, and anything left behind must be attributable.
    local dirty
    dirty=$(vg_dirty)
    if [[ -n "$dirty" ]]; then
        dispose "conformance_gate" "the checkout is not clean before the verifier gate ($(printf '%s' "$dirty" | tr '\n' ' ')) — refusing to run verifiers over uncommitted state (FR-11)" "$hist"
        return 1
    fi
    local gate_head="$head"
    local cdir="$LEDGER_DIR/conformance"
    mkdir -p "$cdir"
    # Where the bounded-command runner registers its process group, so a
    # signal handler can reap it even when the runner is executing inside
    # a command substitution (round-12 finding 2).
    # The handoff record lives in a PRIVATE temp directory, never under
    # the project, and is NOT exported: the bounded commands are
    # untrusted project/provider code, and a record they could reach (or
    # even name) would let them steer a later cleanup (round-14 finding
    # 1). A subshell still inherits these as plain shell variables, which
    # is all the cleanup path needs.
    VG_HANDOFF_DIR=$(mktemp -d 2>/dev/null) || {
        dispose "conformance_gate" "cannot create the private process-group handoff directory — refusing to run bounded commands that a signal could not reap" "$hist"
        return 1
    }
    VG_HANDOFF_OWNED=1
    CA_ACTIVE_GROUP_FILE="$VG_HANDOFF_DIR/group"
    CA_OWNER_ID="$$"
    if ! : > "$CA_ACTIVE_GROUP_FILE" 2>/dev/null; then
        dispose "conformance_gate" "cannot initialise the process-group handoff record — refusing to run bounded commands that a signal could not reap" "$hist"
        return 1
    fi

    # ── Plan step 3 (#239 C3 T6): the EARLY canonical bundle check —
    #    BEFORE any project code runs and before any process is spawned.
    #    Step 2 just proved the canonical checkout clean and at the gate
    #    HEAD, so this is the cheapest possible refusal with the smallest
    #    blast radius: no teardown obligation is incurred to report it.
    #    The point-of-use check inside the visual block repeats this
    #    INSIDE the execution root; neither replaces the other — this one
    #    refuses cheaply, that one is what the invocation relies on.
    #    Attended runs are never admission-checked, so for them this IS
    #    the first time the requirement surfaces. ──
    if jq -e 'has("visual")' <<< "$FROZEN_CONTRACT" >/dev/null 2>&1; then
        local _ebv
        while IFS= read -r _ebv; do
            [[ -z "$_ebv" ]] && continue
            vg_finish "visual_gate" "the UI bundle is not real (checked against the canonical checkout, before anything ran): $_ebv"
            return 1
        done < <(vc_ui_bundle_violations "$PROJECT_DIR")
        local _ecomp
        for _ecomp in DESIGN.md package.json; do
            if ! cp_contained "$PROJECT_DIR" "$_ecomp" || [[ -L "$PROJECT_DIR/$_ecomp" || ! -f "$PROJECT_DIR/$_ecomp" ]]; then
                vg_finish "visual_gate" "$_ecomp does not resolve to a regular file inside the project (a tracked symlink out of the tree would defeat the isolation)"
                return 1
            fi
        done
        if ! cp_contained "$PROJECT_DIR" "harness" || [[ -L "$PROJECT_DIR/harness" || ! -d "$PROJECT_DIR/harness" ]]; then
            vg_finish "visual_gate" "harness/ does not resolve to a real directory inside the project"
            return 1
        fi
    fi

    # 3. EXECUTE every frozen deterministic verifier. Admission's
    #    resolution was the screen; this is the decision (FR-7) — a
    #    verifier is never inferred green from the generic test.command.
    local results='[]' vtimeout n=0
    vtimeout=$(jq -r '.verifiers.timeout_sec // empty' <<< "$FROZEN_CONTRACT")
    if [[ -n "$vtimeout" ]]; then
        local vfr vtest vsha vrc vlog
        while IFS=$'\t' read -r vfr vsha vtest; do
            [[ -z "$vfr" ]] && continue
            n=$((n + 1))
            vlog="$cdir/verifier-$n.log"
            vrc=0
            # The artifact's PATH form ("tests/run.sh") is what admission
            # resolves; as a bare command it would be "not found". Run an
            # executable project file through ./, anything else verbatim.
            local vexec="$vtest"
            if [[ -f "$PROJECT_DIR/$vtest" && -x "$PROJECT_DIR/$vtest" ]]; then
                vexec="./$vtest"
            fi
            ca_run_bounded "$vtimeout" "cd $(printf '%q' "$PROJECT_DIR") && $vexec" "$vlog" || vrc=$?
            local vgreen=false vdetail="exit $vrc"
            case "$vrc" in
                0)   vgreen=true; vdetail="exit 0" ;;
                124) vdetail="hit its ${vtimeout}s bound" ;;
                125) vdetail="could not be bounded or cleaned up" ;;
            esac
            results=$(jq --arg fr "$vfr" --arg sha "$vsha" --arg t "$vtest" \
                --argjson green "$vgreen" --arg d "$vdetail" --arg log "${vlog#$PROJECT_DIR/}" \
                '. + [{fr:$fr, kind:"deterministic", verifier:$t, statement_sha:$sha, green:$green, detail:$d, log:$log}]' \
                <<< "$results")
            echo "[auto-build] verifier gate: $vfr $vtest -> $vdetail" >&2
        done < <(jq -r '.verifiers.set[] | [.fr, .statement_sha, .test] | @tsv' <<< "$FROZEN_CONTRACT")
        # FR-11 after ARBITRARY execution — deterministic verifiers are
        # project code too. A CHECKPOINT since C3: same position, same
        # meaning, but it must not tear down, because the shared app
        # lifecycle below has to survive between consumers. Failure still
        # goes through vg_finish (inside vg_checkpoint), so there is one
        # cleanup-and-dispose path, not two.
        vg_checkpoint || return 1
    fi

    # ── Conformance (present iff the artifact derived the requirement) ──
    if jq -e 'has("conformance")' <<< "$FROZEN_CONTRACT" >/dev/null 2>&1; then
        local evaluator ctimeout criteria
        evaluator=$(jq -r '.conformance.evaluator // empty' <<< "$FROZEN_CONTRACT")
        ctimeout=$(jq -r '.conformance.timeout_sec // empty' <<< "$FROZEN_CONTRACT")
        criteria=$(jq -c '.conformance.criteria' <<< "$FROZEN_CONTRACT")

        # 4. Evaluator re-resolution: resolves, DECLARES
        #    conformance_command, and is healthy. Attended blockless runs
        #    reach here with a null evaluator — the requirement is frozen
        #    and unskippable, so it parks here rather than being ignored.
        local ptoml="${CCT_PROVIDER_PROFILE:-$(cct_home_path providers.toml)}"
        local ccmd chc
        if [[ -z "$evaluator" ]]; then
            hist=$(jq -n --argjson h "$hist" '$h + {provider_scope: "evaluator", evaluator: null}')
            vg_finish "provider_unavailable" "the frozen contract requires runtime conformance but carries NO evaluator (an attended run started without verification.conformance). The contract is frozen, so configuring one now cannot change this run: add verification.conformance and start a FRESH run."
            return 1
        fi
        if ! grep -o '^\[providers\.[^]]*' "$ptoml" 2>/dev/null | sed 's/^\[providers\.//' | grep -qxF "$evaluator"; then
            hist=$(jq -n --argjson h "$hist" --arg e "$evaluator" '$h + {provider_scope: "evaluator", evaluator: $e}')
            local pnote
            pnote=$(cct_home_unmigrated_note "$ptoml") || pnote=""
            vg_finish "provider_unavailable" "frozen evaluator '$evaluator' no longer resolves in $ptoml${pnote:+ ($pnote)}"
            return 1
        fi
        ccmd=$(vg_toml_get "$ptoml" "providers.$evaluator" "conformance_command")
        chc=$(vg_toml_get "$ptoml" "providers.$evaluator" "healthcheck")
        if [[ -z "$ccmd" || "$ccmd" != *"{review_request}"* ]]; then
            hist=$(jq -n --argjson h "$hist" --arg e "$evaluator" '$h + {provider_scope: "evaluator", evaluator: $e}')
            vg_finish "provider_unavailable" "frozen evaluator '$evaluator' no longer declares a usable conformance_command (missing, or without the {review_request} placeholder)"
            return 1
        fi
        # The healthcheck is operator-supplied code: bound it, or a
        # hanging check blocks an unattended run past every cap
        # (round-10 finding 5).
        if [[ -n "$chc" ]]; then
            local hrc=0
            ca_run_bounded 30 "$chc" || hrc=$?
            if [[ $hrc -ne 0 ]]; then
                local hwhy="exit $hrc"
                [[ $hrc -eq 124 ]] && hwhy="hung past its 30s bound"
                hist=$(jq -n --argjson h "$hist" --arg e "$evaluator" '$h + {provider_scope: "evaluator", evaluator: $e}')
                vg_finish "provider_unavailable" "frozen evaluator '$evaluator' failed its healthcheck at the gate ($hwhy)"
                return 1
            fi
        fi

    fi

    # ── 5+6. SHARED APPLICATION LIFECYCLE (#239 C3 FR-10). ONE launch,
    #    before the FIRST consumer, keyed on either runtime kind — there
    #    is no second start/stop anywhere, and the visual block consumes
    #    the same instance the evaluator did. contract.app carries its
    #    interface already RESOLVED at freeze. ──
    local app="" iface="" stop_sec=10 applog="$cdir/app.log" apid=""
    if jq -e '(has("conformance") or has("visual")) and .app != null' <<< "$FROZEN_CONTRACT" >/dev/null 2>&1; then
        app=$(jq -c '.app' <<< "$FROZEN_CONTRACT")
        iface=$(jq -r '.app.interface // empty' <<< "$FROZEN_CONTRACT")
        stop_sec=$(jq -r '.app.stop_timeout_sec // 10' <<< "$FROZEN_CONTRACT")
        # The visual browser base joins the binding proof: same origin is
        # not the same process, so a stale responder on the UI path must
        # not be attributable to this launch (#239 FR-12).
        local vurl; vurl=$(jq -r '.visual.url // empty' <<< "$FROZEN_CONTRACT")

        local bind_msg
        if ! bind_msg=$(ca_bind_preflight "$app" "$iface" "$vurl"); then
            vg_finish "${VG_ACTIVE_BLOCK:-conformance}_gate" "launch binding refused: $bind_msg"
            return 1
        fi
        apid=$(ca_start "$app" "$PROJECT_DIR" "$applog") || {
            vg_finish "${VG_ACTIVE_BLOCK:-conformance}_gate" "could not start the application under test (see ${applog#$PROJECT_DIR/})"
            return 1
        }
        # From here on the app group is the gate's responsibility on EVERY
        # exit path, including a signal (round-10 finding 3).
        VG_APP_PID="$apid"; VG_APP_STOP_SEC="$stop_sec"

        local ready_msg ready_rc=0 stop_rc=0
        ready_msg=$(ca_wait_ready "$app" "$apid" "$iface" "$vurl") || ready_rc=$?
        if [[ $ready_rc -ne 0 ]]; then
            ca_stop "$apid" "$stop_sec" >/dev/null 2>&1 || stop_rc=$?
            [[ $stop_rc -eq 0 ]] && VG_APP_PID=""
            if [[ $stop_rc -ne 0 ]]; then
                vg_finish "${VG_ACTIVE_BLOCK:-conformance}_gate" "the application never became usable ($ready_msg) AND its process group survived TERM and KILL — a stray process outlived the gate (see ${applog#$PROJECT_DIR/})"
            else
                vg_finish "${VG_ACTIVE_BLOCK:-conformance}_gate" "the application never became usable: $ready_msg (see ${applog#$PROJECT_DIR/})"
            fi
            return 1
        fi
    fi

    # ── The conformance consumer resumes here, against the shared app. ──
    if jq -e 'has("conformance")' <<< "$FROZEN_CONTRACT" >/dev/null 2>&1; then
        VG_ACTIVE_BLOCK="conformance"

        # 7. Author the request from the FROZEN contract, ensure the
        #    result path is absent, invoke through the provider's
        #    conformance_command, and require a NEWLY produced verdict.
        local req="$cdir/request.md" cap="$cdir/evaluator-stdout.log"
        local resfile="$cdir/result.json" costfile="$cdir/cost.json"
        # Freshness is only proven if the previous artefacts are PROVABLY
        # gone (round-12 finding 1: an unchecked rm in an unwritable
        # directory let a stale PASS outlive a run whose evaluator said
        # fail).
        rm -f "$resfile" "$cap" "$costfile" 2>/dev/null || true
        local _stale=""
        rm -f "$req" 2>/dev/null || true
        [[ -e "$req" ]] && _stale="${req#$PROJECT_DIR/}"
        [[ -e "$resfile" ]] && _stale="$_stale ${resfile#$PROJECT_DIR/}"
        [[ -e "$cap" ]] && _stale="$_stale ${cap#$PROJECT_DIR/}"
        [[ -e "$costfile" ]] && _stale="$_stale ${costfile#$PROJECT_DIR/}"
        if [[ -n "$_stale" ]]; then
            vg_finish "conformance_gate" "could not clear the previous evaluator artefacts ($_stale) — refusing to run with a stale verdict in place (FR-5)"
            return 1
        fi
        local reqtmp
        reqtmp=$(mktemp "$cdir/request.XXXXXX" 2>/dev/null) || {
            vg_finish "conformance_gate" "could not create the conformance request in ${cdir#$PROJECT_DIR/}"
            return 1
        }
        {
            echo "# Runtime Conformance Evaluation — $FEATURE_ID"
            echo ""
            echo "The application under test is RUNNING and reachable at: $iface"
            echo ""
            echo "Exercise the running application and decide each criterion below."
            echo "Do not review the diff; only observed behaviour counts."
            echo ""
            echo "## Criteria"
            echo ""
            echo '```json'
            jq -S '.' <<< "$criteria"
            echo '```'
            echo ""
            echo "## Required Output Format"
            echo ""
            echo "Emit EXACTLY ONE fenced json block, echoing every criterion"
            echo "unchanged and adding your verdict:"
            echo ""
            echo '```json'
            echo '{"criteria": [{"fr": "FR-N", "statement_sha": "sha256:...",'
            echo '  "criterion": "<verbatim>", "verdict": "pass"|"fail",'
            echo '  "evidence": "<what you observed>"}]}'
            echo '```'
            echo ""
            echo "Every frozen criterion must appear exactly once. A missing,"
            echo "duplicated, altered, or invented entry fails the gate."
        } > "$reqtmp" 2>/dev/null
        # Publish through a checked rename: an unchecked redirect that
        # failed would leave an OLD request in place, pointing the
        # evaluator at a previous run's interface while its criteria
        # still matched (round-13 finding 1).
        if [[ ! -s "$reqtmp" ]] || ! mv "$reqtmp" "$req"; then
            rm -f "$reqtmp" 2>/dev/null || true
            vg_finish "conformance_gate" "could not publish the conformance request at ${req#$PROJECT_DIR/} — the evaluator cannot be given THIS run's frozen criteria and interface"
            return 1
        fi
        local inv="${ccmd//\{review_request\}/$req}"
        local irc=0
        # EXPORTED for the duration of the invocation: the adapter writes
        # its measurement there, and a prefix assignment on a shell
        # FUNCTION does not reach the spawned child.
        export CCT_REVIEW_COST_FILE="$costfile"
        ca_run_bounded "$ctimeout" "cd $(printf '%q' "$PROJECT_DIR") && $inv" "$cap" || irc=$?
        unset CCT_REVIEW_COST_FILE
        # The invocation happened: account for it BEFORE any disposition,
        # so a failed or rejected evaluation still debits its cost.
        if ! vg_debit_conformance "$costfile" "conformance evaluator '$evaluator'"; then
            vg_finish "cost_accounting_failed" "the evaluator invocation could not be accounted for (the ledger refused the cost debit) — refusing to judge a run whose caps cannot be enforced"
            return 1
        fi
        # The app is NOT stopped here since C3: it is shared, and the
        # visual consumer runs next against the SAME instance. The single
        # stop happens after the last consumer; this is only the
        # integrity CHECKPOINT after arbitrary execution, which
        # deliberately leaves the app alive (failure delegates to
        # vg_finish, so a mutated checkout still tears everything down).
        vg_checkpoint || return 1

        # 11. The verdict must be an EXACT identity multiset of the frozen
        #     criteria, produced by THIS invocation.
        if [[ $irc -ne 0 ]]; then
            vg_finish "conformance_gate" "the evaluator invocation failed (status $irc — non-zero exit, its ${ctimeout}s bound, or an unreapable process; see ${cap#$PROJECT_DIR/})"
            return 1
        fi
        if [[ ! -f "$cap" ]]; then
            vg_finish "conformance_gate" "the evaluator produced no capture at ${cap#$PROJECT_DIR/} — its output could not be recorded, so no verdict can be read from it"
            return 1
        fi
        local block
        if ! block=$(vg_fenced_json "$cap" 2>/dev/null); then
            vg_finish "conformance_gate" "the evaluator produced no single fenced json verdict block (see ${cap#$PROJECT_DIR/})"
            return 1
        fi
        # Publish THIS invocation's verdict atomically: temp file, parse
        # check, rename — an unchecked write could leave an older result
        # in place for the comparison below to read.
        local restmp2
        restmp2=$(mktemp "$cdir/result.XXXXXX" 2>/dev/null) || {
            vg_finish "conformance_gate" "could not create the evaluator result file in ${cdir#$PROJECT_DIR/} — refusing to judge this run on an unwritable (or stale) verdict"
            return 1
        }
        if ! printf '%s\n' "$block" > "$restmp2" \
           || ! jq -e '.' "$restmp2" >/dev/null 2>&1 \
           || ! mv "$restmp2" "$resfile"; then
            rm -f "$restmp2" 2>/dev/null || true
            vg_finish "conformance_gate" "the evaluator's verdict block is not valid JSON, or could not be published to ${resfile#$PROJECT_DIR/}"
            return 1
        fi
        # The CLOSED shape comes first: identity comparison over a
        # malformed document proves nothing (round-10 finding 4 — an
        # object-valued `criteria`, boolean evidence, or extra fields
        # used to slip through as an empty mismatch).
        # C3 T7: the shared identity validator — one implementation for
        # both runtime verdicts, so conformance and visual identity
        # semantics cannot drift (the visual call site passes its wider
        # top-key set and verdict vocabulary).
        local mismatch
        mismatch=$(vg_criteria_mismatch "$resfile" "$criteria" '["criteria"]' 'pass|fail')
        if [[ -n "$mismatch" ]]; then
            vg_finish "conformance_gate" "evaluator verdict rejected: $mismatch (see ${resfile#$PROJECT_DIR/})"
            return 1
        fi
        results=$(jq --slurpfile r "$resfile" '
            . + [ $r[0].criteria[] | {fr, kind:"runtime_conformance", verifier:.criterion,
                                      statement_sha, green:(.verdict == "pass"),
                                      detail:.verdict, evidence:.evidence} ]' <<< "$results")
    fi


    # ── 10. VISUAL CONSUMER (#239 C3 T6) — the driver runs the harness
    #    itself, in an isolated execution root created LATE and validated
    #    at the point of use. T6 owns execution and evidence import; the
    #    verdict READING is T7's, so this increment fails closed at the
    #    end of the block rather than treating an unread artifact as
    #    green. ──
    if jq -e 'has("visual")' <<< "$FROZEN_CONTRACT" >/dev/null 2>&1; then
        VG_ACTIVE_BLOCK="visual"
        local vcmd vartifact vurl vtimeout
        vcmd=$(jq -r '.visual.command // empty' <<< "$FROZEN_CONTRACT")
        vartifact=$(jq -r '.visual.artifact // empty' <<< "$FROZEN_CONTRACT")
        vurl=$(jq -r '.visual.url // empty' <<< "$FROZEN_CONTRACT")
        vtimeout=$(jq -r '.visual.timeout_sec // empty' <<< "$FROZEN_CONTRACT")

        # Blockless attended: the criteria are frozen (unskippable) but
        # the command side is all-null — the config never carried
        # verification.visual. The mirror of C2's provider_unavailable.
        if [[ -z "$vcmd" ]]; then
            vg_finish "visual_gate" "the frozen contract requires visual verification but carries NO harness command (an attended run started without verification.visual). The contract is frozen, so configuring one now cannot change this run: add verification.visual (and verification.app) and start a FRESH run."
            return 1
        fi

        # a) The execution root — created NOW, after every other stretch
        #    of arbitrary execution (deterministic verifiers, evaluator),
        #    never earlier: a worktree created before them would stand
        #    registered and discoverable while project code ran, and
        #    could have its checked bundle replaced (plan decision 3/10).
        prune_worktrees
        VG_VIS_PRIV=$(mktemp -d 2>/dev/null) || {
            vg_finish "visual_gate" "could not create the private request directory"
            return 1
        }
        VG_VIS_PRIV_OWNED=1
        # The mktemp path ITSELF is the execution root: `git worktree
        # add` accepts an existing EMPTY directory (verified), so there
        # is no separate parent to own — an earlier cut parked the
        # worktree under a mktemp parent that no cleanup path knew
        # about, orphaning one temp directory per visual run (and on
        # add-failure too). No rmdir-then-add either: that would reopen
        # the name-without-ownership collision window this repo's
        # watchdog code already documents.
        VG_WT_DIR=$(mktemp -d 2>/dev/null) || {
            vg_finish "visual_gate" "could not create the visual execution root"
            return 1
        }
        VG_WT_DIR_OWNED=1   # the driver owns the path from here, registered or not
        if ! git -C "$PROJECT_DIR" worktree add --detach "$VG_WT_DIR" "$gate_head" >/dev/null 2>&1; then
            vg_finish "visual_gate" "could not create the visual execution worktree at $gate_head"
            return 1
        fi
        VG_WT_REGISTERED=1

        # b) Point-of-use revalidation: the worktree IS the gate HEAD,
        #    clean, and carries a REAL bundle. Bundle messages come from
        #    the same helper admission uses (attended runs are never
        #    admission-checked, so the requirement surfaces HERE), and
        #    every component must RESOLVE inside the root — a tracked
        #    symlink pointing at the canonical checkout would defeat the
        #    isolation while every path in the message still looked local.
        local _wt_head
        _wt_head=$(git -C "$VG_WT_DIR" rev-parse HEAD 2>/dev/null || echo "")
        if [[ "$_wt_head" != "$gate_head" ]]; then
            vg_finish "visual_gate" "the execution worktree is not at the gate HEAD ($_wt_head != $gate_head)"
            return 1
        fi
        if [[ -n "$(git -C "$VG_WT_DIR" status --porcelain 2>/dev/null)" ]]; then
            vg_finish "visual_gate" "the execution worktree is not clean at the point of use"
            return 1
        fi
        local _bv _bundle_bad=""
        while IFS= read -r _bv; do
            [[ -z "$_bv" ]] && continue
            _bundle_bad="$_bv"; break
        done < <(vc_ui_bundle_violations "$VG_WT_DIR")
        if [[ -n "$_bundle_bad" ]]; then
            vg_finish "visual_gate" "the UI bundle is not real at the point of use: $_bundle_bad"
            return 1
        fi
        local _comp
        for _comp in DESIGN.md package.json; do
            if ! cp_contained "$VG_WT_DIR" "$_comp" || [[ -L "$VG_WT_DIR/$_comp" || ! -f "$VG_WT_DIR/$_comp" ]]; then
                vg_finish "visual_gate" "$_comp does not resolve to a regular file inside the execution root (a tracked symlink out of the tree would defeat the isolation)"
                return 1
            fi
        done
        if ! cp_contained "$VG_WT_DIR" "harness" || [[ -L "$VG_WT_DIR/harness" || ! -d "$VG_WT_DIR/harness" ]]; then
            vg_finish "visual_gate" "harness/ does not resolve to a real directory inside the execution root"
            return 1
        fi

        # c) The request document — authored at the point of use (it
        #    names a path inside the worktree, so it cannot honestly be
        #    written before the worktree exists) and published through a
        #    checked rename. It lives in the PRIVATE dir: the ledger is
        #    the DESTINATION of evidence, never an input the harness sees.
        local vreq="$VG_VIS_PRIV/request.json" _reqtmp
        _reqtmp=$(mktemp "$VG_VIS_PRIV/request.XXXXXX" 2>/dev/null) || {
            vg_finish "visual_gate" "could not create the visual request document"
            return 1
        }
        if ! jq -n --argjson criteria "$(jq -c '.visual.criteria' <<< "$FROZEN_CONTRACT")" \
              --arg url "$vurl" --arg design "$VG_WT_DIR/DESIGN.md" \
              '{criteria: $criteria, url: $url, designMdPath: $design}' > "$_reqtmp" 2>/dev/null \
           || [[ ! -s "$_reqtmp" ]] || ! mv "$_reqtmp" "$vreq"; then
            rm -f "$_reqtmp" 2>/dev/null || true
            vg_finish "visual_gate" "could not publish the visual request — the harness cannot be given THIS run's frozen criteria"
            return 1
        fi

        # d) Artifact freshness: contained BEFORE deletion, CHECKED
        #    deletion (cp_collect's discipline — an unchecked rm in an
        #    unwritable directory lets a stale verdict outlive the run).
        if ! cp_contained "$VG_WT_DIR" "$vartifact"; then
            vg_finish "visual_gate" "the frozen artifact path '$vartifact' escapes the execution root"
            return 1
        fi
        rm -f "$VG_WT_DIR/$vartifact" 2>/dev/null || true
        if [[ -e "$VG_WT_DIR/$vartifact" ]]; then
            vg_finish "visual_gate" "could not clear the previous visual artifact — freshness cannot be established"
            return 1
        fi

        # e) Run. Bounded, isolated, transcript captured; the cost
        #    channel is NOT exported (decision 8 — T8 debits the
        #    unmetered path immediately after this call).
        local vdir="$LEDGER_DIR/visual" vcap
        mkdir -p "$vdir" 2>/dev/null || {
            vg_finish "visual_gate" "could not create the visual ledger directory"
            return 1
        }
        vcap="$VG_VIS_PRIV/harness-stdout.log"
        local vrc=0
        vg_run_isolated "$vtimeout" "$VG_WT_DIR" "$vcmd" "$vcap" "$vurl" "$vreq" || vrc=$?

        # ── COST DEBIT (#239 C3 T8) — the FIRST action after the
        #    harness returns, BEFORE containment/freshness/import: an
        #    invocation that happened must be accounted for even when
        #    its result is rejected, and a debit placed after those
        #    checks would silently un-meter every failing run — a
        #    harness could then escape charging by destroying or forging
        #    its own evidence. ALWAYS the unmetered path: the cost
        #    channel is never handed to the project's own mutable
        #    harness (vg_run_isolated unsets CCT_REVIEW_COST_FILE), so
        #    there is no measurement to trust — the conservative
        #    estimate applies when estimates are active, nothing when
        #    they are not, and the ledger write is CHECKED either way.
        if ! debit_invocation_cost "" "visual harness"; then
            vg_finish "cost_accounting_failed" "the visual invocation could not be accounted for (the ledger refused the cost debit) — refusing to judge a run whose caps cannot be enforced"
            return 1
        fi

        # f) Containment AGAIN (the command is arbitrary project code and
        #    can have replaced a safe ancestor with a symlink since (d) —
        #    checking once is a TOCTOU hole), then regular-file freshness.
        if ! cp_contained "$VG_WT_DIR" "$vartifact"; then
            vg_finish "visual_gate" "the artifact path escaped the execution root DURING the harness run"
            return 1
        fi

        # g) Regular-file freshness FIRST (the plan's step-10 order):
        #    with a TRACKED artifact path, the gate's own checked-delete
        #    shows as a tracked deletion — running the integrity pair
        #    first would blame the harness for the gate's own rm. A
        #    produce-nothing run must fail as "produced no artifact",
        #    not as a tampered bundle.
        if [[ ! -f "$VG_WT_DIR/$vartifact" || -L "$VG_WT_DIR/$vartifact" ]]; then
            vg_finish "visual_gate" "the harness produced no artifact at '$vartifact' (exit $vrc — a stale artifact never counts as this run's evidence; see visual/harness.log)"
            return 1
        fi

        # h) Post-run integrity of the EXECUTION ROOT (SC-25). BOTH
        #    checks, and the HEAD equality is not redundant: HEAD inside
        #    a detached worktree is mutable by the harness — edit a
        #    tracked file, commit it, and `diff --quiet HEAD --` is clean
        #    against the harness's OWN commit. C2's vg_integrity_after
        #    separates the same two checks.
        local _wt_head_now
        _wt_head_now=$(git -C "$VG_WT_DIR" rev-parse HEAD 2>/dev/null || echo "")
        if [[ "$_wt_head_now" != "$gate_head" ]]; then
            vg_finish "visual_gate" "the execution root's HEAD moved during the harness run ($_wt_head_now != $gate_head) — a committed tracked change cannot hide behind a clean diff"
            return 1
        fi
        if ! git -C "$VG_WT_DIR" diff --quiet HEAD -- 2>/dev/null; then
            vg_finish "visual_gate" "a TRACKED file in the execution root changed during the harness run — refusing to read evidence from a tampered bundle (untracked harness outputs are expected; tracked changes are not)"
            return 1
        fi

        # h) Import — a PUBLICATION, not a copy: destination proven
        #    absent, temp file in the same directory, validated, renamed.
        #    A failed import must never leave an earlier run's PASS in
        #    place to be read as this run's evidence (SC-15).
        local vledger_art="$vdir/critique-feedback.json" vledger_log="$vdir/harness.log"
        rm -f "$vledger_art" "$vledger_log" 2>/dev/null || true
        if [[ -e "$vledger_art" || -e "$vledger_log" ]]; then
            vg_finish "visual_gate" "could not clear the previous visual evidence from the ledger — a stale verdict must not survive into this run"
            return 1
        fi
        local _imp
        if [[ -f "$vcap" ]]; then
            _imp=$(mktemp "$vdir/log.XXXXXX" 2>/dev/null) && cp "$vcap" "$_imp" 2>/dev/null && mv "$_imp" "$vledger_log" || {
                rm -f "$_imp" 2>/dev/null || true
                vg_finish "visual_gate" "could not import the harness transcript into the ledger"
                return 1
            }
        fi
        _imp=$(mktemp "$vdir/art.XXXXXX" 2>/dev/null) || {
            vg_finish "visual_gate" "could not create the evidence import file"
            return 1
        }
        if ! cp "$VG_WT_DIR/$vartifact" "$_imp" 2>/dev/null \
           || ! jq -e . "$_imp" >/dev/null 2>&1 \
           || ! mv "$_imp" "$vledger_art"; then
            rm -f "$_imp" 2>/dev/null || true
            vg_finish "visual_gate" "the harness artifact could not be imported as valid JSON (exit $vrc; see visual/harness.log) — an unparseable verdict is a failure, not a verdict"
            return 1
        fi

        # i) Release the execution root — evidence is read from the
        #    LEDGER copy only, so nothing below needs the worktree.
        if ! vg_wt_cleanup; then
            vg_finish "visual_gate" "the visual execution root could not be released after evidence import"
            return 1
        fi

        # j) THE VERDICT (#239 C3 T7) — over the LEDGER COPY only; the
        #    worktree is already gone. The reading follows plan decision
        #    6's NORMATIVE order: shape -> mode/skipped normalization ->
        #    cross-field consistency -> passed/verdict agreement -> skip
        #    legality -> skip_is_failure policy -> identity -> verdicts.
        #    The order is load-bearing: a degraded artifact under the
        #    default policy must fail as a POLICY failure, not surface
        #    first as an identity or verdict problem.

        # 1. Closed shape, criteria items included. mode/skipped are
        #    optional IN THE SHAPE only so a transitional per-criterion
        #    artifact predating them reaches the degraded default at
        #    rule 2 — NOT compatibility with the pre-C3 harness, whose
        #    artifact carries no criteria at all and is refused here.
        local _vshape
        _vshape=$(jq -r '
            if type != "object" then "the artifact is not a JSON object"
            elif ([keys[] | select(. != "passed" and . != "mode" and . != "skipped" and . != "source"
                                   and . != "critiqueSummary" and . != "actionableFixes" and . != "criteria")]
                  | length) > 0 then
              "unknown top-level keys: " + ([keys[] | select(. != "passed" and . != "mode" and . != "skipped"
                and . != "source" and . != "critiqueSummary" and . != "actionableFixes" and . != "criteria")] | join(", "))
            elif (has("passed") | not) or (.passed | type) != "boolean" then "passed must be a boolean"
            elif (has("source") | not) or (.source | type) != "string" then "source must be a string"
            elif (has("critiqueSummary") | not) or (.critiqueSummary | type) != "string" then "critiqueSummary must be a string"
            elif (has("actionableFixes") | not) or (.actionableFixes | type) != "array"
                 or (.actionableFixes | map(type) | any(. != "string")) then "actionableFixes must be an array of strings"
            elif has("mode") and (.mode != "full" and .mode != "degraded") then "mode must be \"full\" or \"degraded\""
            elif has("skipped") and ((.skipped | type) != "array" or (.skipped | map(type) | any(. != "string"))) then "skipped must be an array of strings"
            elif (has("criteria") | not) or (.criteria | type) != "array" or (.criteria | length) == 0 then
              "criteria must be a non-empty array answering every frozen criterion (the pre-C3 global-only artifact is refused here)"
            elif ([.criteria[] | select(
                     (type != "object")
                     or ((keys - ["fr","statement_sha","criterion","verdict","evidence"]) | length > 0)
                     or ((["fr","statement_sha","criterion","verdict","evidence"] - keys) | length > 0)
                     or (.fr | type != "string") or (.statement_sha | type != "string")
                     or (.criterion | type != "string")
                     or ((.verdict != "pass") and (.verdict != "fail") and (.verdict != "skip") and (.verdict != "unreached"))
                     or (.evidence | type != "string") or ((.evidence | length) == 0))] | length) > 0 then
              "criteria entries must be closed {fr, statement_sha, criterion, verdict: pass|fail|skip|unreached, evidence: non-empty string}"
            else empty end' "$vledger_art" 2>/dev/null || echo "the artifact could not be read")
        if [[ -n "$_vshape" ]]; then
            vg_finish "visual_gate" "the visual artifact is malformed — $_vshape (exit $vrc; see visual/harness.log). A malformed artifact is a failure, not a verdict."
            return 1
        fi

        # 2. Effective mode + skipped normalization: absent mode =>
        #    degraded (an older harness cannot be assumed to have
        #    verified anything), absent skipped => [].
        local _vmode _vskipped _vmode_declared
        _vmode_declared=$(jq -r 'has("mode")' "$vledger_art")
        _vmode=$(jq -r '.mode // "degraded"' "$vledger_art")
        _vskipped=$(jq -c '.skipped // []' "$vledger_art")

        # 3. Cross-field consistency, BOTH directions: a full run may
        #    not admit skipped checks, and a declared-degraded run must
        #    name what degraded (the failure message has to be able to
        #    say what was skipped). The asymmetry is deliberate: an
        #    artifact with NO mode at all is defaulted, not rejected.
        if [[ "$_vmode" == "full" && "$(jq 'length' <<< "$_vskipped")" -gt 0 ]]; then
            vg_finish "visual_gate" "the artifact claims mode \"full\" while admitting skipped checks ($(jq -r 'join(", ")' <<< "$_vskipped")) — a full pass may not skip"
            return 1
        fi
        if [[ "$_vmode_declared" == "true" && "$_vmode" == "degraded" && "$(jq 'length' <<< "$_vskipped")" -eq 0 ]]; then
            vg_finish "visual_gate" "the artifact declares mode \"degraded\" without naming what was skipped — a harness that declares degradation must say what degraded"
            return 1
        fi

        # 4. passed must EQUAL "every criterion verdict is pass" — the
        #    summary is pinned to the detail, so the critic's boolean
        #    cannot overrule its own per-criterion answers.
        local _vagree
        _vagree=$(jq -r '(.passed == ([.criteria[].verdict] | all(. == "pass"))) | tostring' "$vledger_art")
        if [[ "$_vagree" != "true" ]]; then
            vg_finish "visual_gate" "the artifact's passed flag contradicts its criterion verdicts — the summary must equal \"every criterion is pass\""
            return 1
        fi

        # 5. skip legality: only a degraded run may answer skip.
        if [[ "$_vmode" == "full" ]] && jq -e '[.criteria[] | select(.verdict == "skip")] | length > 0' "$vledger_art" >/dev/null 2>&1; then
            vg_finish "visual_gate" "a \"skip\" verdict is only legal when the run is degraded — a full run answered criteria it claims not to have skipped"
            return 1
        fi

        # 6. skip_is_failure POLICY. The waiver predicate is exactly
        #    (effective mode != full) AND (frozen policy == false): a
        #    fully-run invocation under a false policy is an ORDINARY
        #    verified run, not a waived one.
        local _vskip_pol _vwaived=false
        _vskip_pol=$(jq -r '.visual.skip_is_failure' <<< "$FROZEN_CONTRACT")
        if [[ "$_vmode" != "full" ]]; then
            if [[ "$_vskip_pol" == "true" ]]; then
                local _vwhat
                if [[ "$_vmode_declared" == "true" ]]; then
                    _vwhat="skipped: $(jq -r 'join(", ")' <<< "$_vskipped")"
                else
                    _vwhat="the harness did not declare what it ran (no mode field)"
                fi
                vg_finish "visual_gate" "the visual pass did not fully run ($_vwhat) and skip_is_failure is true (the frozen default) — a skipped visual check is a failure, never a pass by absence. Run \`npm run harness:init\` to enable the full visual review, or freeze skip_is_failure: false to waive degraded runs explicitly."
                return 1
            fi
            _vwaived=true
        fi

        # 7. EXACT identity multiset of the frozen criteria — the shared
        #    validator C2's call site now also uses.
        local _vmis
        _vmis=$(vg_criteria_mismatch "$vledger_art" "$(jq -c '.visual.criteria' <<< "$FROZEN_CONTRACT")" \
            '["passed","mode","skipped","source","critiqueSummary","actionableFixes","criteria"]' \
            'pass|fail|skip|unreached') || true
        if [[ -n "$_vmis" ]]; then
            vg_finish "visual_gate" "visual verdict rejected: $_vmis (see visual/critique-feedback.json)"
            return 1
        fi

        # 8. Per-criterion verdicts join the evidence. skip is green
        #    ONLY under the waiver; unreached is ALWAYS red — it is how
        #    the harness answers criteria it aborted before judging, and
        #    no policy turns an abort into verification. A waived
        #    invocation marks EVERY visual entry waived, so a pass
        #    criterion from a degraded run is never indistinguishable
        #    from full verification.
        # FR-7: the consolidated evidence graph carries the critic's
        # summary and fixes WITH each visual entry — evidence that only
        # survives in the failure message vanishes from every landed run.
        results=$(jq --slurpfile r "$vledger_art" --argjson waived "$([[ "$_vwaived" == "true" ]] && echo true || echo false)" '
            ($r[0].critiqueSummary) as $sum | ($r[0].actionableFixes | join("; ")) as $fx |
            . + [ $r[0].criteria[] | {fr, kind:"visual", verifier:.criterion,
                    statement_sha,
                    green:(.verdict == "pass" or (.verdict == "skip" and $waived)),
                    detail:.verdict,
                    evidence:(.evidence + "; critique: " + $sum + (if $fx != "" then "; fixes: " + $fx else "" end))}
                  + (if $waived then {waived: true} else {} end) ]' <<< "$results")
        # The critic's summary and fixes travel to the step-13 failing
        # message (SC-6): a park must tell the operator what to fix.
        VG_VIS_SUMMARY=$(jq -r '.critiqueSummary' "$vledger_art")
        VG_VIS_FIXES=$(jq -r '[.actionableFixes[]] | join("; ")' "$vledger_art")

        # A NON-ZERO invocation is a visual-gate FAILURE (FR-5), read or
        # not: the full ordered reading ran first so this park carries
        # the critic's words, but no artifact content — however green —
        # converts a failed process into a landing. Without this, a
        # harness that writes an all-pass artifact and then exits 1 (or
        # times out after writing) would land on the artifact alone.
        if [[ "$vrc" -ne 0 ]]; then
            # SC-6: the park NAMES the affected FRs — the invocation
            # failure touches every frozen visual criterion, whatever
            # the critic said about each.
            local _vfrs
            _vfrs=$(jq -r '[.criteria[].fr] | unique | join(", ")' "$vledger_art")
            vg_finish "visual_gate" "the visual harness exited $vrc for ${_vfrs:-the frozen visual criteria} — a non-zero exit (or timeout) is a visual-gate failure even when the artifact reports a pass${VG_VIS_SUMMARY:+ — critic: $VG_VIS_SUMMARY}${VG_VIS_FIXES:+ (fixes: $VG_VIS_FIXES)} (see visual/harness.log)"
            return 1
        fi
        if [[ "$_vwaived" == "true" ]]; then
            VG_VIS_WAIVER=$(jq -nc --arg m "$_vmode" --argjson sk "$_vskipped" \
                '{mode: $m, skipped: $sk, waived_by_policy: true}')
            journal "visual_waiver" "degraded visual invocation ACCEPTED by frozen skip_is_failure:false (mode: $_vmode, skipped: $(jq -r 'join(", ") | if . == "" then "none named" else . end' <<< "$_vskipped")) — waived, not verified"
        fi
    fi

    # ── 11. SHARED APPLICATION LIFECYCLE DOWN — once, after the LAST
    #    consumer. A teardown that cannot be proven is itself a gate
    #    failure, never a swallowed error; vg_finish's EXIT-path cleanup
    #    is the retry, and clearing VG_APP_PID only on success keeps the
    #    two from double-stopping. ──
    if [[ -n "${VG_APP_PID:-}" ]]; then
        local _stop_rc=0
        ca_stop "$VG_APP_PID" "$stop_sec" || _stop_rc=$?
        [[ $_stop_rc -eq 0 ]] && VG_APP_PID=""
        if [[ $_stop_rc -ne 0 ]]; then
            vg_finish "${VG_ACTIVE_BLOCK:-conformance}_gate" "the application process group survived TERM and KILL — refusing to land with a stray process holding the gate's resources"
            return 1
        fi
    fi

    # ── 12. Checkout integrity AFTER, for EVERY path. Until C3 this was
    #    implicit: the app lived inside the conformance block, whose
    #    mid-sequence check always ran after it. Hoisting the lifecycle
    #    left a VISUAL-ONLY (or conformance-less) run with no integrity
    #    check between the app running and the verdict — an app that
    #    dirtied the checkout would have landed. The epilogue is now
    #    unconditional. ──
    vg_finish || return 1

    # 13. Evidence: FR -> per-verifier results. An FR is green iff ALL of
    #     its verifiers are green.
    # Written to a temp file, validated, then renamed into place. An
    # unchecked write could fail and leave an OLDER, green results file
    # for the reads below to consume — a failing gate reporting success
    # (round-10 finding 2).
    local resout="$LEDGER_DIR/verification-results.json" restmp
    restmp=$(mktemp "$LEDGER_DIR/verification-results.XXXXXX") || {
        vg_finish "conformance_gate" "could not create the evidence file — refusing to land without recorded verification results (FR-7)"
        return 1
    }
    if ! jq --argjson v "$results" --argjson waiver "${VG_VIS_WAIVER:-null}" -n '
        {schema_version: 1,
         frs: ([$v[] | .fr] | unique | map(. as $fr | {key: $fr, value: {
                 green: ([$v[] | select(.fr == $fr) | .green] | all),
                 verifiers: [$v[] | select(.fr == $fr)]}}) | from_entries),
         green: ([$v[] | .green] | all)}
        + (if $waiver != null then {visual: $waiver} else {} end)' > "$restmp" \
       || ! jq -e '.frs | type == "object"' "$restmp" >/dev/null 2>&1 \
       || ! mv "$restmp" "$resout"; then
        rm -f "$restmp" 2>/dev/null || true
        vg_finish "conformance_gate" "could not write the evidence file at ${resout#$PROJECT_DIR/} — refusing to land on unrecorded (or stale) verification results (FR-7)"
        return 1
    fi

    local failing
    failing=$(jq -r '[.frs | to_entries[] | select(.value.green | not)
                      | .key + " (" + ([.value.verifiers[] | select(.green | not) | .verifier] | join("; ")) + ")"] | join(", ")' \
              "$resout")
    if [[ -n "$failing" ]]; then
        # The label names the kind that FAILED, not the last block to
        # run. ANY failing visual verifier makes this a visual_gate
        # failure — a mixed failure is still a visual failure, and the
        # disposition must agree with the visual critique it attaches
        # (review round: an all-visual predicate mislabelled mixed
        # failures conformance_gate while carrying visual evidence).
        # Failures with no visual verifier keep C2's conformance_gate.
        # ONE predicate drives both the label and the critique text, so
        # the two cannot diverge.
        local _fail_reason="conformance_gate" _vfx=""
        if jq -e '[.frs | to_entries[] | .value.verifiers[] | select((.green | not) and .kind == "visual")] | length > 0' "$resout" >/dev/null 2>&1; then
            _fail_reason="visual_gate"
            # SC-6: a failing visual criterion must tell the operator
            # what to fix — the critic's own words, not just the FR list.
            [[ -n "${VG_VIS_SUMMARY:-}" ]] && _vfx=" — critic: ${VG_VIS_SUMMARY}"
            [[ -n "${VG_VIS_FIXES:-}" ]] && _vfx="$_vfx (fixes: ${VG_VIS_FIXES})"
        fi
        vg_finish "$_fail_reason" "verification failed: $failing${_vfx} (see .cct/auto-build/$FEATURE_ID/verification-results.json)"
        return 1
    fi
    journal "verifier_gate" "all mapped verifiers green ($(jq -r '.frs | length' "$resout") FR(s))"
    check_caps
    return 0
}

# ── Phase enumeration (FR-4) ─────────────────────────────────
# Emits lines "N<TAB>title<TAB>milestone_after(0|1)". Config override wins.

enumerate_phases() {
    local override
    override=$(jq -r '.phases.phases[]? | @text' "$CONFIG_SNAPSHOT" 2>/dev/null)
    if [[ -n "$override" ]]; then
        local i=0
        jq -r '.phases.phases[]' "$CONFIG_SNAPSHOT" | while IFS= read -r title; do
            i=$((i + 1))
            printf '%s\t%s\t0\n' "$i" "$title"
        done
        return 0
    fi
    if [[ ! -f "$SPEC_DIR/tasks.md" ]]; then
        echo "Error: specs/$FEATURE_ID/tasks.md not found and no phases override in config." >&2
        return 1
    fi
    awk '
        /^## US[0-9]+:/ {
            if (n > 0) printf "%d\t%s\t%d\n", n, title, milestone
            n += 1
            title = $0; sub(/^## /, "", title)
            milestone = 0
            next
        }
        /<!-- milestone -->/ { if (n > 0) milestone = 1 }
        END { if (n > 0) printf "%d\t%s\t%d\n", n, title, milestone }
    ' "$SPEC_DIR/tasks.md"
}

# ── Hill chart (#405) ─────────────────────────────────────────
#
# A pitch run (specs/pitches/<id>/ with a hill.json from /cycle-start)
# moves its scopes as phases start and land. The phase→scope mapping is
# a PLANNING FACT the SDD states explicitly: every phase names its
# scope(s) with (S<n>) tokens in its '## US<n>:' heading. The driver
# never infers one — a phase with no token, or naming a scope the chart
# does not have, is refused at preflight before anything is built, so
# the planner fixes tasks.md. A scope no phase names is allowed and is
# left untouched (its state is reported at the end for /cooldown).
#
# Transitions: a mapped scope moves uphill→downhill when its phase's
# build session starts (the change rides the phase's own build commit)
# and →done when the LAST phase that names it lands — after the review
# rounds, the phase gate and the coverage gate, where the ledger marks
# the phase done. The driver's gates are the verification; the scope
# executor's "a human marks done" rule applies to session-driven
# cycles. Never backwards, never re-stamped: a scope already at or past
# the target is left alone, note included.
hill_active() { [[ -n "$HILL_JSON" ]]; }

hill_scopes_of_title() {
    # <title> -> space-separated scope ids from (S1) / (S1, S2) / (S1)(S2)
    printf '%s' "$1" | grep -oE '\(S[0-9]+([ ,]+S[0-9]+)*\)' | grep -oE 'S[0-9]+' \
        | tr '\n' ' ' | sed 's/ $//'
}

hill_map() {
    # -> "<n>\t<scope ids>" per phase, from the enumerated PHASES.
    printf '%s\n' "$PHASES" | while IFS=$'\t' read -r n title _ms; do
        printf '%s\t%s\n' "$n" "$(hill_scopes_of_title "$title")"
    done
}

hill_scopes_of_phase() {  # <n> -> the mapped scope ids of phase n
    printf '%s\n' "$HILL_MAP" | awk -F'\t' -v n="$1" '$1 == n { print $2 }'
}

hill_preflight() {
    # Print the mapping, refuse on a gap. Runs right after phase
    # enumeration — before the dry run and before any ledger — so a dry
    # run predicts the refusal and a refusal leaves no durable state.
    hill_active || return 0
    local known gaps="" n scopes s
    if ! known=$(jq -r '.scopes[].id' "$HILL_JSON" 2>/dev/null); then
        echo "Error: $HILL_JSON is not a readable hill chart (see shared/templates/sdd/hill-chart.json)." >&2
        exit 1
    fi
    HILL_MAP=$(hill_map)
    while IFS=$'\t' read -r n scopes; do
        if [[ -z "$scopes" ]]; then
            echo "[auto-build] hill: phase $n -> (no scope)" >&2
            gaps="$gaps phase $n names no scope;"
            continue
        fi
        echo "[auto-build] hill: phase $n -> $scopes" >&2
        journal_or_hold "hill_map" "phase $n -> $scopes"
        for s in $scopes; do
            if ! grep -qx "$s" <<< "$known"; then
                echo "[auto-build] hill: phase $n -> $s not in hill.json" >&2
                gaps="$gaps phase $n names $s, which hill.json does not have;"
            fi
        done
    done <<< "$HILL_MAP"
    if [[ -n "$gaps" ]]; then
        echo "Error: hill chart mapping is incomplete —${gaps%;}." >&2
        echo "Every phase of a pitch run must name its scope(s) with an (S<n>) token in its '## US<n>:' heading in $SPEC_REL/tasks.md (or in the phases.phases override). Fix the plan, then rerun." >&2
        exit 1
    fi
    # The mapping is FROZEN by the run that started: a resumed run must
    # not credit a different scope than the phase was started against.
    # The ledger keeps the map the first attempt computed; a live map that
    # differs refuses (restore the headings, or start a new run).
    local frozen="$LEDGER_DIR/hill-map.tsv" drift=""
    if [[ -e "$frozen" ]] && ! hill_frozen_map_valid "$frozen"; then
        echo "Error: the frozen hill map ${frozen#"$PROJECT_DIR"/} is corrupt (not a regular file of 'phase<TAB>scopes' rows) — durable state cannot be trusted; inspect the ledger or start a new run." >&2
        exit 1
    fi
    # A ledger with no map is corrupted evidence ONLY once a phase has
    # started: the map is what those phases were started against. Before
    # any phase (a first write that failed and parked, a run that predates
    # hill tracking and never built) there is nothing to prove, and
    # hill_freeze_map writes the map on this attempt (review of PR #449).
    if [[ ! -e "$frozen" && "${RESUME:-false}" == "true" && -f "$STATE" ]] \
       && jq -e '(.phases // {}) | length > 0' "$STATE" >/dev/null 2>&1; then
        echo "Error: this run's ledger has no frozen hill map (${frozen#"$PROJECT_DIR"/}) but phases have already started (or the run predates hill tracking) — a resume cannot prove which scopes they were started against; start a new run." >&2
        exit 1
    fi
    if [[ -f "$frozen" ]]; then
        drift=$(awk -F'\t' 'NR==FNR { was[$1]=$2; next }
            { if (!($1 in was)) printf "phase %s is new (was absent); ", $1;
              else if (was[$1] != $2) printf "phase %s was \x27%s\x27, now \x27%s\x27; ", $1, was[$1], $2;
              seen[$1]=1 }
            END { for (k in was) if (!(k in seen)) printf "phase %s was \x27%s\x27, now absent; ", k, was[k] }' \
            "$frozen" <(printf '%s\n' "$HILL_MAP"))
        if [[ -n "$drift" ]]; then
            echo "Error: hill chart mapping changed since this run started (frozen in ${frozen#"$PROJECT_DIR"/}): ${drift% }" >&2
            echo "Restore the (S<n>) tokens in $SPEC_REL/tasks.md to the frozen mapping, or start a new run." >&2
            exit 1
        fi
    fi
}

hill_frozen_map_valid() {  # <path>: a regular file of non-empty 'phase<TAB>S.. S..' rows
    [[ -f "$1" && -s "$1" ]] || return 1
    ! grep -qvE $'^[0-9]+\tS[0-9]+( S[0-9]+)*$' "$1"
}

hill_freeze_map() {
    # Write the frozen map ONCE, checked and atomic (same-directory temp,
    # then rename). An existing map was validated at preflight and is
    # never rewritten — a resume must not truncate the evidence it relies
    # on. A failed first write is corrupted durable state: park.
    hill_active || return 0
    local frozen="$LEDGER_DIR/hill-map.tsv" tmp
    [[ -e "$frozen" ]] && return 0
    if ! tmp=$(mktemp "$LEDGER_DIR/.hill-map.XXXXXX") \
       || ! printf '%s\n' "$HILL_MAP" > "$tmp" \
       || ! hill_frozen_map_valid "$tmp" \
       || ! mv "$tmp" "$frozen"; then
        rm -f "${tmp:-}" 2>/dev/null
        dispose "hill_chart_error" "the frozen hill map could not be written to ${frozen#"$PROJECT_DIR"/}" \
            "$(jq -n --arg f "$frozen" --arg h "$(git -C "$PROJECT_DIR" rev-parse HEAD 2>/dev/null || echo "")" '{frozen_map: $f, parked_head: $h}')"
    fi
    journal "hill_map_frozen" "${frozen#"$PROJECT_DIR"/}"
}

hill_rank() { case "$1" in downhill) echo 1 ;; done) echo 2 ;; *) echo 0 ;; esac; }

hill_set() {
    # hill_set <scope> <status> <note> -> 0 wrote; 1 already at or past
    # the target (left alone); 2 write failed (journaled).
    local id="$1" target="$2" note="$3" cur matches tmp mode
    # Exactly one scope with that id, in a known status — a chart the
    # build changed under the driver (scope removed, status rewritten)
    # is a failure, never a silent no-op.
    matches=$(jq -r --arg id "$id" '[.scopes[]? | select(.id == $id)] | length' "$HILL_JSON" 2>/dev/null) || matches=""
    if [[ "$matches" != "1" ]]; then
        journal "hill_write_failed" "$id -> $target (scope matches: ${matches:-unreadable chart})"
        return 2
    fi
    cur=$(jq -r --arg id "$id" '.scopes[] | select(.id == $id) | .status' "$HILL_JSON" 2>/dev/null)
    case "$cur" in uphill|downhill|done|cut) ;; *)
        journal "hill_write_failed" "$id -> $target (current status '$cur' is not uphill|downhill|done|cut)"
        return 2 ;;
    esac
    # #609: a cut is the owner's; the driver never moves a cut scope.
    if [[ "$cur" == "cut" ]]; then
        journal "hill_scope_kept" "$id stays cut (the owner's cut; not moved to $target)"
        return 1
    fi
    [[ $(hill_rank "$cur") -ge $(hill_rank "$target") ]] && return 1
    tmp=$(mktemp "$(dirname "$HILL_JSON")/.hill.XXXXXX") || { journal "hill_write_failed" "$id -> $target (mktemp)"; return 2; }
    # mktemp creates 0600; the chart is a tracked file, keep its mode.
    # GNU stat first (`-c '%a'`); BSD stat rejects -c and falls through to
    # `-f '%Lp'`. The order matters: on GNU, `stat -f` is FILESYSTEM status
    # and succeeds with a multi-line report that chmod then rejects (the
    # Linux-only failure of PR #449's first CI run). Anything that is not
    # an octal mode falls back to 644.
    mode=$(stat -c '%a' "$HILL_JSON" 2>/dev/null || stat -f '%Lp' "$HILL_JSON" 2>/dev/null || echo 644)
    [[ "$mode" =~ ^[0-7]{3,4}$ ]] || mode=644
    # Every step checked: the rewrite, the written file (parses and holds
    # the scope at the target), the mode, the rename.
    if jq --arg id "$id" --arg st "$target" --arg note "$note" --arg ts "$(now_iso)" \
        '.updated_at = $ts
         | .scopes |= map(if .id == $id then .status = $st | .last_updated = $ts | .note = $note else . end)' \
        "$HILL_JSON" > "$tmp" \
       && jq -e --arg id "$id" --arg st "$target" '[.scopes[] | select(.id == $id and .status == $st)] | length == 1' "$tmp" >/dev/null 2>&1 \
       && chmod "$mode" "$tmp" \
       && mv "$tmp" "$HILL_JSON"; then
        journal "hill_scope" "$id -> $target ($note)"
        return 0
    fi
    rm -f "$tmp" 2>/dev/null
    journal "hill_write_failed" "$id -> $target"
    return 2
}

hill_write_failed() {  # <n> <scope> <status>: a chart that cannot be written parks the run
    # A commit failure self-heals (the written file rides a later commit,
    # D4); a WRITE failure leaves nothing to heal from, so the run stops.
    dispose "hill_chart_error" "phase $1: hill.json could not be written ($2 -> $3) — repair ${HILL_JSON#"$PROJECT_DIR"/} (restore it from git or re-add the scope), commit, then --resume" \
        "$(jq -n --arg f "$HILL_JSON" --arg h "$(git -C "$PROJECT_DIR" rev-parse HEAD 2>/dev/null || echo "")" '{hill_json: $f, parked_head: $h}')"
}

hill_phase_start() {  # <n>: mapped scopes uphill -> downhill
    hill_active || return 0
    local s rc
    for s in $(hill_scopes_of_phase "$1"); do
        rc=0; hill_set "$s" downhill "auto-build: phase $1 started" || rc=$?
        [[ $rc -ge 2 ]] && hill_write_failed "$1" "$s" downhill
    done
    return 0
}

hill_phase_landed() {
    # <n>: mapped scopes -> done unless a LATER phase not yet landed also
    # names them; then the chart's own scoped commit, retried once.
    # Earlier phases never hold a scope back: phases run in order, so an
    # earlier phase this ledger has not marked done was skipped by
    # --start-phase (built by another run). Waiting for it left a scope
    # at "phase N started" for good (wiki-studio cycle 14).
    hill_active || return 0
    local n="$1" sha s m scopes pending moved=0 rc
    sha=$(git -C "$PROJECT_DIR" rev-parse --short HEAD 2>/dev/null || echo "")
    # #609: a phase the task check flagged or stopped never marks its
    # scopes done, and neither does a later phase naming the same scope.
    if phase_task_held "$n"; then
        journal "hill_scope_held" "phase $n landed after its task check flagged it; its scopes ($(hill_scopes_of_phase "$n")) are not marked done — set them with /hill"
        return 0
    fi
    for s in $(hill_scopes_of_phase "$n"); do
        # Checked first, over every phase naming the scope, earlier or later,
        # and apart from the landing order below (which skips phases).
        if m=$(hill_scope_held_by "$s" "$n"); then
            journal "hill_scope_held" "$s is not marked done by phase $n: phase $m, which names it too, was flagged by its task check — set it with /hill"
            continue
        fi
        pending=0
        while IFS=$'\t' read -r m scopes; do
            [[ "$m" -gt "$n" ]] || continue
            [[ " $scopes " == *" $s "* ]] || continue
            [[ "$(state_get ".phases[\"$m\"].status // empty")" == "done" ]] || pending=1
        done <<< "$HILL_MAP"
        [[ $pending -eq 1 ]] && continue
        rc=0; hill_set "$s" done "auto-build: phase $n landed $sha" || rc=$?
        [[ $rc -eq 0 ]] && moved=1
        [[ $rc -ge 2 ]] && hill_write_failed "$n" "$s" done
    done
    [[ $moved -eq 1 ]] || return 0
    local rc=0
    driver_commit "docs($FEATURE_ID): phase $n hill chart [auto-build]" "$HILL_JSON" || rc=$?
    if [[ $rc -ge 2 ]]; then
        # One retry clears a transient index lock; a second failure is
        # journaled, not parked — the dirty hill.json rides the next build
        # commit or the final summary commit (both stage the spec dir).
        sleep "${CCT_HILL_COMMIT_RETRY_SEC:-2}"
        rc=0
        driver_commit "docs($FEATURE_ID): phase $n hill chart [auto-build]" "$HILL_JSON" || rc=$?
        if [[ $rc -ge 2 ]]; then
            journal "artifact_skipped" "phase $n hill chart not committed (git failure after one retry, journaled, not blocking)"
            return 0
        fi
        journal "hill_commit_retried" "phase $n hill chart committed on retry"
    fi
    [[ $rc -eq 0 && -n "$COMMIT_SHA" ]] && state_set '.phases[$p].commits += [$sha]' --arg p "$n" --arg sha "$COMMIT_SHA"
    return 0
}

hill_scope_held_by() {  # <scope> <n> -> the first other phase naming <scope> that its task check held
    local m scopes
    while IFS=$'\t' read -r m scopes; do
        [[ "$m" == "$2" ]] && continue
        [[ " $scopes " == *" $1 "* ]] || continue
        if phase_task_held "$m"; then
            printf '%s' "$m"
            return 0
        fi
    done <<< "$HILL_MAP"
    return 1
}

hill_summary() {  # -> "S1=done S2=uphill" from the chart
    jq -r '[.scopes[] | "\(.id)=\(.status)"] | join(" ")' "$HILL_JSON" 2>/dev/null
}

hill_final() {  # prints the summary line (for automation-summary.md) and journals it
    hill_active || return 0
    local line
    line=$(hill_summary)
    echo "Hill chart: $line"
    journal "hill_final" "$line"
}

# ── Ledger init (FR-3) ───────────────────────────────────────

# Atomic per-feature ledger lock: the mkdir, then its owner file created
# exclusively (sf_dir_lock), so of N contenders exactly one wins, which no
# amount of reading a mutable state.json can provide. The owner file
# decides, not the mkdir: uutils' mkdir tells two simultaneous callers both
# that it made the directory (#530). Every path that CREATES the ledger
# contends on it, and so does the rollback — otherwise "is this ledger
# mine?" and "delete it" are two steps a rival initialiser can slip
# between. Lives BESIDE the ledger dir, not inside it, so it never shows
# up in the rollback's own enumeration and never blocks its rmdir.
# Held across two millisecond-long critical sections only (create the
# ledger; undo it) — never across preflight — so a crash leaves at most a
# momentary stale lock.
LEDGER_LOCK_WAIT_SEC="${CCT_LEDGER_LOCK_WAIT_SEC:-10}"
LEDGER_LOCK_HELD=false
# The exact lock directory this attempt created, recorded at acquire time.
# Release targets this, never a re-derivation from LEDGER_DIR (which a
# private diversion mutates while the canonical lock is still held).
LEDGER_LOCK_HELD_PATH=""
# Set once this attempt has been diverted to its own evidence bundle
# because the shared ledger could not be claimed (see
# resolve_evidence_destination). LEDGER_SHARED_LOCK remembers the lock that
# blocked it, for the operator guidance written into the escalation.
LEDGER_PRIVATE_FALLBACK=false
LEDGER_SHARED_LOCK=""

ledger_lock_path() { printf '%s' "${LEDGER_DIR}.init.lock"; }

ledger_lock_acquire() {
    [[ "$DRY_RUN" == "true" ]] && return 0
    # Re-entrant within one attempt: the rollback runs inside init_ledger's
    # own exit path, and must not deadlock against itself.
    [[ "$LEDGER_LOCK_HELD" == "true" ]] && return 0
    local lock waited=0 rc
    lock=$(ledger_lock_path)
    mkdir -p "${LEDGER_DIR%/*}" 2>/dev/null || true
    # 0 held; 1 another attempt holds it; 2 this attempt could not record
    # itself as the owner, at once, since waiting cannot change that.
    while :; do
        rc=0
        sf_dir_lock "$lock" owner "$ATTEMPT_ID"$'\n' || rc=$?
        [[ "$rc" -eq 0 ]] && break
        [[ "$rc" -eq 2 ]] && return 2
        [[ $waited -ge $LEDGER_LOCK_WAIT_SEC ]] && return 1
        sleep 1
        waited=$((waited + 1))
    done
    LEDGER_LOCK_HELD=true
    # The lock's identity is fixed at the moment it is taken. Release must
    # target THIS path, never re-derive it from LEDGER_DIR — a private
    # diversion mutates LEDGER_DIR while the canonical lock is still held,
    # and a re-derived release would then "release" a lock that was never
    # taken and strand the one that was.
    LEDGER_LOCK_HELD_PATH="$lock"
    return 0
}

ledger_lock_release() {
    [[ "$LEDGER_LOCK_HELD" == "true" ]] || return 0
    local lock="$LEDGER_LOCK_HELD_PATH" owner
    # Only this attempt's own owner file is removed. Where mkdir is not
    # exclusive (#530), another attempt can create its owner file the moment
    # this one's is gone: the lock is then that attempt's, and this one is
    # released, never removing the other's file.
    owner=$(cat "$lock/owner" 2>/dev/null) || owner=""
    [[ "$owner" == "$ATTEMPT_ID" ]] && rm -f "$lock/owner" 2>/dev/null
    # rmdir is the whole verification: it fails if anything is left inside
    # (an owner file that would not delete) or if the directory itself
    # cannot go. Ownership is cleared ONLY on proven removal — reporting
    # "released" while the lock is still on disk would wedge every later
    # run behind a lock nobody believes they hold.
    # A directory already gone is released too: another attempt can remove
    # it once it is empty.
    if ! rmdir "$lock" 2>/dev/null && [[ -e "$lock" || -L "$lock" ]]; then
        owner=$(cat "$lock/owner" 2>/dev/null) || owner=""
        if [[ -z "$owner" || "$owner" == "$ATTEMPT_ID" ]]; then
            echo "[auto-build] ERROR: could not release the ledger lock — $lock" >&2
            echo "is still on disk and will block later runs. Remove it manually." >&2
            return 1
        fi
    fi
    LEDGER_LOCK_HELD=false
    LEDGER_LOCK_HELD_PATH=""
    return 0
}

# Decide WHERE this attempt may write its evidence — before a single byte
# of it is written. Either this attempt holds the lock and owns the shared
# ledger, or it does not and is diverted to a private bundle beside it.
# Every terminal path calls this first, so the config snapshot, the
# skeleton, the escalation and the triage report all land in one resolved
# destination instead of straddling both. Idempotent.
# May this attempt write the CANONICAL ledger? Two separate questions:
# is anyone else writing right now (the lock), and whose ledger is already
# there (the owner stamp). Holding the lock answers only the first.
ledger_is_ours() {
    [[ -f "$STATE" ]] || return 0            # nothing there — ours to create
    [[ "$RESUME" == "true" ]] && return 0    # deliberately continuing it
    local owner
    owner=$(jq -r '.attempt_id // empty' "$STATE" 2>/dev/null)
    [[ -n "$owner" && "$owner" == "$ATTEMPT_ID" ]]
}

resolve_evidence_destination() {
    [[ "$DRY_RUN" == "true" ]] && return 0
    [[ "$LEDGER_PRIVATE_FALLBACK" == "true" ]] && return 0
    [[ "$LEDGER_LOCK_HELD" == "true" ]] && return 0
    local why="" lrc=0
    LEDGER_SHARED_LOCK=$(ledger_lock_path)
    ledger_lock_acquire || lrc=$?
    if [[ "$lrc" -eq 0 ]]; then
        # Winning the lock only proves present exclusion. A fresh attempt
        # that finds a FOREIGN ledger under it is not entitled to park into
        # it, flip its status, or append to its escalations — that ledger
        # belongs to a run this one knows nothing about.
        ledger_is_ours && return 0
        why="the canonical ledger belongs to another attempt ($(jq -r '.attempt_id // "unknown"' "$STATE" 2>/dev/null))"
        ledger_lock_release || true
    elif [[ "$lrc" -eq 2 ]]; then
        why="this attempt could not record itself as the owner of the ledger lock $LEDGER_SHARED_LOCK${SF_ERR:+ ($SF_ERR)}"
    else
        why="the ledger lock $LEDGER_SHARED_LOCK was not free within ${LEDGER_LOCK_WAIT_SEC}s"
    fi
    # Either way the SHARED ledger is off limits, and "evidence first" is no
    # excuse for corrupting another attempt's run. The evidence is still
    # mandatory, so it goes to an attempt-private bundle beside the ledger —
    # a path no other attempt locks, enumerates, or rolls back.
    LEDGER_PRIVATE_FALLBACK=true
    LEDGER_DIR="${LEDGER_DIR}.attempt-${ATTEMPT_ID}"
    STATE="$LEDGER_DIR/state.json"
    EVENTS="$LEDGER_DIR/events.jsonl"
    echo "[auto-build] WARN: $why — refusing to write the shared ledger." >&2
    echo "This attempt's evidence goes to $LEDGER_DIR instead, and it is NOT" >&2
    echo "resumable: inspect it, resolve the concurrency, start fresh." >&2
    return 0
}

init_ledger() {
    [[ "$DRY_RUN" == "true" ]] && return 0
    # The "does a ledger already exist?" test and the creation that follows
    # it must be one indivisible step, or two attempts both observe an
    # absent state.json and both create one. Every creator contends here.
    local lrc=0
    ledger_lock_acquire || lrc=$?
    if [[ "$lrc" -eq 2 ]]; then
        echo "Error: this attempt could not record itself as the owner of the" >&2
        echo "ledger lock $(ledger_lock_path) for '$FEATURE_ID'." >&2
        [[ -n "${SF_ERR:-}" ]] && echo "$SF_ERR." >&2
        exit 1
    fi
    if [[ "$lrc" -ne 0 ]]; then
        echo "Error: another auto-build attempt holds the ledger lock for" >&2
        echo "'$FEATURE_ID' ($(ledger_lock_path)) and did not release it within" >&2
        echo "${LEDGER_LOCK_WAIT_SEC}s. If no other run is active the lock is stale —" >&2
        echo "remove that directory, then rerun." >&2
        exit 1
    fi
    mkdir -p "$LEDGER_DIR"
    if [[ -f "$STATE" && "$RESUME" != "true" ]]; then
        echo "Error: ledger already exists for '$FEATURE_ID' ($STATE)." >&2
        echo "Use --resume to continue, or remove the ledger dir to start over." >&2
        exit 1
    fi
    if [[ -f "$STATE" ]]; then ledger_lock_release; return 0; fi
    # T4: freeze the config snapshot HERE, after admission passes, so a
    # refused admission leaves no durable state (FR-7a). The immutable
    # temp snapshot was taken in load_config() before any branch change.
    # Use temp-write-plus-rename: a partial copy must not survive a crash.
    if [[ ! -f "$LEDGER_DIR/config.snapshot.json" ]]; then
        local _snap_tmp
        _snap_tmp=$(mktemp "$LEDGER_DIR/config.snapshot.XXXXXX") || {
            echo "Error: mktemp failed for config snapshot" >&2
            exit 1
        }
        if ! cp "$CONFIG_SNAPSHOT" "$_snap_tmp"; then
            rm -f "$_snap_tmp" 2>/dev/null || true
            echo "Error: failed to copy config snapshot to ledger" >&2
            exit 1
        fi
        if ! mv "$_snap_tmp" "$LEDGER_DIR/config.snapshot.json"; then
            rm -f "$_snap_tmp" 2>/dev/null || true
            echo "Error: failed to rename config snapshot into place" >&2
            exit 1
        fi
    fi
    # Clean up the temp config copy — the ledger now has the canonical copy.
    if [[ -n "${TEMP_CONFIG:-}" && -f "$TEMP_CONFIG" ]]; then
        rm -f "$TEMP_CONFIG"
        TEMP_CONFIG=""
    fi
    CONFIG_SNAPSHOT="$LEDGER_DIR/config.snapshot.json"
    write_ledger_skeleton
    # Released as soon as the ledger exists — holding it across preflight
    # would buy nothing. From here on state.json is present, so every
    # rival creator refuses inside this same lock; the rollback re-takes
    # it for its own check-and-delete.
    # A release failure is reported by ledger_lock_release itself and must
    # not fail the run — the ledger it guards is already written.
    ledger_lock_release || true
    return 0
}

write_ledger_skeleton() {
    # Safety net for any caller that did not resolve first; idempotent.
    resolve_evidence_destination
    # If the ledger was already initialised (e.g., admission passed and
    # init_ledger ran before a later termination), don't overwrite STATE.
    # The existing STATE carries admission accounting that must survive.
    if [[ -f "$STATE" ]]; then
        return 0
    fi
    mkdir -p "$LEDGER_DIR"
    local base_ref
    base_ref=$(git -C "$PROJECT_DIR" rev-parse HEAD)
    jq -n \
        --arg fid "$FEATURE_ID" --arg profile "$PROFILE" --arg branch "$BRANCH_NAME" \
        --arg base "$base_ref" --arg t "$(now_iso)" \
        --argjson max_phases "$MAX_PHASES" --argjson max_fix "$MAX_FIX_SESSIONS" \
        --argjson wall "$CAP_WALL_CLOCK" --argjson cost "$CAP_COST" \
        --argjson milestone_every "$MILESTONE_EVERY" --argjson started "${CLOCK_ORIGIN:-$(now_epoch)}" \
        --arg capdown "${CAPS_DOWNGRADED_CAUSE:-}" --arg attempt "$ATTEMPT_ID" \
        --arg rprof "${CCT_ROUTING_PROFILE:-}" --arg rback "${CCT_ROUTING_BACKEND:-}" \
        --arg rprov "${CCT_ROUTING_PROVIDER:-}" --arg rmodel "${CCT_ROUTING_MODEL:-}" \
        --arg rpool "${CCT_ROUTING_POOL:-}" --arg rtool "${CCT_ROUTING_TOOL_PROFILE:-}" \
        --arg start "${START_PHASE_ARG:-1}" \
        '{schema_version: 1, feature_id: $fid, profile: $profile,
          attempt_id: $attempt,
          status: "preflight", current_phase: 0,
          start_phase: ($start | tonumber? // 1),
          branch: $branch, branch_base_ref: $base,
          phases: {},
          caps: {max_phases: $max_phases, max_fix_sessions_per_phase: $max_fix,
                 max_wall_clock_sec: $wall, max_cost_usd: $cost},
          capability_downgrade: (if $capdown == "" then null else $capdown end),
          outcome: null, disposition_reason: null,
          totals: {cost_usd: 0, cost_estimated_usd: 0, started_epoch: $started},
          milestones: {every_n_phases: $milestone_every, last_paused_after_phase: 0},
          escalations: [], pr: {number: null, url: null}, updated: $t}
         | (if $rprof == "" then .
            else . + {routing_identity: {profile:$rprof, backend:$rback,
                        provider:$rprov, requested_model:$rmodel,
                        quota_pool:(if $rpool == "" then null else $rpool end),
                        tool_profile:(if $rtool == "" then null else $rtool end)}} end)' > "$STATE"
    # Flush any events held from before the ledger existed (FR-7c).
    # The skeleton creates STATE, so pending events can now be written
    # to events.jsonl — without this they'd be orphaned on terminate/park
    # paths that never reach the normal init_ledger → flush sequence.
    flush_pending_events
    journal "init" "profile=$PROFILE branch=$BRANCH_NAME base=$base_ref"
    # The lock, if this attempt took it, is released by whoever resolved
    # the destination — init_ledger explicitly, park/terminate at exit.
    return 0
}

# ── Fresh-ledger rollback (T5 review) ────────────────────────
# Coverage paths must freeze the contract and persist the ledger BEFORE
# preflight, so a policy termination inside preflight has somewhere to
# record its evidence. That ordering strands a ledger when preflight
# refuses ORDINARILY instead (exit 1 — dirty worktree, unapproved plan,
# base ref missing): the operator fixes the cause, reruns, and is met
# with "ledger already exists". The rollback is armed only for that
# pre-preflight window and removes only what the attempt itself created.
# park/terminate_policy disarm it first — their evidence must survive.
LEDGER_ROLLBACK_ARMED=false
LEDGER_ROLLBACK_PREEXISTING=""

arm_ledger_rollback() {
    [[ "$DRY_RUN" == "true" ]] && return 0
    # A ledger that predates this attempt is never ours to remove.
    [[ -f "$STATE" ]] && return 0
    LEDGER_ROLLBACK_PREEXISTING=$(ls -A "$LEDGER_DIR" 2>/dev/null)
    LEDGER_ROLLBACK_ARMED=true
}

disarm_ledger_rollback() { LEDGER_ROLLBACK_ARMED=false; }

rollback_fresh_ledger() {
    [[ "$LEDGER_ROLLBACK_ARMED" == "true" ]] || return 0
    LEDGER_ROLLBACK_ARMED=false
    # Reading the owner and deleting the files is ONE critical section:
    # a rival initialiser that publishes between the two would have its
    # ledger deleted by this attempt. The lock is what makes it one step;
    # the attempt id only says whose ledger it is. Without the lock this
    # attempt cannot prove exclusion, so it removes nothing.
    local _lock_mine=false
    if [[ "$LEDGER_LOCK_HELD" != "true" ]]; then
        ledger_lock_acquire || return 0
        _lock_mine=true
    fi
    # Ownership decides, never absence. Arming only records an intent —
    # by the time it fires, a concurrent attempt may have won the race
    # and published a live ledger here. Only the attempt whose id is
    # stamped in state.json may remove anything; without that proof this
    # attempt created no durable state worth undoing (and nothing is
    # blocking its retry), so it removes nothing.
    local owner=""
    [[ -f "$STATE" ]] && owner=$(jq -r '.attempt_id // empty' "$STATE" 2>/dev/null)
    if [[ -z "$owner" || "$owner" != "$ATTEMPT_ID" ]]; then
        [[ "$_lock_mine" == "true" ]] && ledger_lock_release
        return 0
    fi
    # Delete entry by entry, never recursively: anything that appeared
    # after arming but was not written by this attempt stays put.
    local entry
    while IFS= read -r entry; do
        [[ -z "$entry" ]] && continue
        grep -qxF "$entry" <<< "$LEDGER_ROLLBACK_PREEXISTING" && continue
        rm -f "${LEDGER_DIR:?}/$entry" 2>/dev/null || true
    done < <(ls -A "$LEDGER_DIR" 2>/dev/null)
    # Drop the directory only if this attempt left it empty. The lock is a
    # sibling, so it is not what keeps this from succeeding.
    rmdir "$LEDGER_DIR" 2>/dev/null || true
    [[ "$_lock_mine" == "true" ]] && ledger_lock_release
    return 0
}

# ── Reviewer probe (auto-build-reviewer-probe) ───────────────
# reviewer_probe: run the runner's --probe against the gating reviewer,
# keep its result in the ledger, debit it as one invocation, and dispose
# provider_unavailable when no parseable verdict came back.
reviewer_probe() {
    local out="$LEDGER_DIR/reviewer-probe.json" rc=0
    mkdir -p "$LEDGER_DIR"
    ( cd "$PROJECT_DIR" && bash "$SCRIPT_DIR/review-round-runner.sh" "$PROJECT_DIR" \
        --probe --peer "$GATING_REVIEWER" --subject "$SUBJECT_PROVIDER" --out "$out" ) >/dev/null 2>&1 || rc=$?
    local provider verdict seconds cost error
    provider=$(jq -r '.provider // empty' "$out" 2>/dev/null || true)
    verdict=$(jq -r '.verdict // empty' "$out" 2>/dev/null || true)
    seconds=$(jq -r '.duration_sec // 0' "$out" 2>/dev/null || echo 0)
    cost=$(jq -r '.invocation_cost_usd // empty' "$out" 2>/dev/null || true)
    error=$(jq -r '.error // empty' "$out" 2>/dev/null || true)
    if [[ -n "$provider" ]]; then
        # The probe ran a provider: an invocation, metered or estimated.
        # A debit that cannot be persisted is journaled by the rule.
        debit_invocation_cost "$cost" "reviewer probe ($provider)" || true
    fi
    if [[ $rc -eq 0 && -n "$verdict" ]]; then
        journal "reviewer_probe" "gating reviewer '$provider' answered $verdict in ${seconds}s"
        return 0
    fi
    local detail
    if [[ $rc -eq 2 ]]; then
        detail="gating reviewer '$GATING_REVIEWER': ${error:-no provider in the chain passed its healthcheck} (probe)"
    else
        detail="gating reviewer '${provider:-$GATING_REVIEWER}' answered the readiness probe with no parseable verdict (exit $rc: ${error:-unknown})"
    fi
    dispose "provider_unavailable" "$detail" '{"probe_file": "reviewer-probe.json"}'
}

# ── Caps (FR-6) ──────────────────────────────────────────────

# ── Review-cost accounting (#191 FR-7) ───────────────────────
# One runner execution == one reviewer invocation. A measured cost (the
# runner's invocation_cost_usd) debits totals.cost_usd; an unmetered
# invocation debits the conservative per-invocation estimate into
# totals.cost_estimated_usd — SAME cap, flagged estimated in the journal.
# A runner that died before writing this round's findings file is still
# debited as one unmetered invocation (conservative overstatement).
# debit_invocation_cost <cost-or-empty> <label> — THE accounting rule.
# A non-empty cost is a measurement; anything else is unmetered and
# debits the conservative estimate when estimates are active. The ledger
# write is CHECKED: an unwritable or invalid ledger must not be reported
# as a successful debit, or check_caps would enforce against a total
# that never moved (round-16 finding 1). Returns non-zero when the debit
# could not be persisted.
debit_invocation_cost() {
    local cost="$1" label="$2"
    if [[ -n "$cost" ]]; then
        if ! state_set '.totals.cost_usd += ($c | tonumber)' --arg c "$cost"; then
            journal "cost_debit_failed" "$label: \$$cost (measured) could not be recorded — caps cannot be enforced against it"
            return 1
        fi
        journal "cost_review" "$label: \$$cost (measured)"
        return 0
    fi
    [[ "${ESTIMATES_ACTIVE:-false}" == "true" ]] || return 0
    if ! state_set '.totals.cost_estimated_usd = ((.totals.cost_estimated_usd // 0) + ($c | tonumber))' \
        --arg c "$ESTIMATE_PER_INV"; then
        journal "cost_debit_failed" "$label: \$$ESTIMATE_PER_INV (estimated) could not be recorded — caps cannot be enforced against it"
        return 1
    fi
    journal "cost_review" "$label: \$$ESTIMATE_PER_INV (estimated: true — unmetered invocation)"
    return 0
}

debit_review_costs() {
    # debit_review_costs <findings-file-or-empty> <label>
    # Defense-in-depth: only a NON-NEGATIVE number is a measurement — a
    # negative "cost" would credit the budget and walk the run back under
    # its cap. Anything else counts as unmetered (estimate path).
    local f="$1" label="$2" cost=""
    [[ -n "$f" && -f "$f" ]] && cost=$(jq -r \
        'if ((.invocation_cost_usd | type) == "number") and (.invocation_cost_usd >= 0)
         then .invocation_cost_usd else empty end' "$f" 2>/dev/null)
    debit_invocation_cost "$cost" "$label"
}

# #201 Gap 3: caps are frozen in config.snapshot.json at launch, so editing
# automation.json mid-run had no effect — a user watching spend climb could
# not raise the cap PROACTIVELY, they had to let the run park first. Caps are
# the human's control knob, and the cap_exceeded resume path already re-reads
# them from live config, so we extend that to each phase gate.
#
# NOT for `unattended`: #193 binds an unattended run to the config it was
# ADMITTED against, and an unaudited mid-run policy change from an external
# edit would break that binding. Unattended runs keep the frozen snapshot and
# must park/terminate to change a cap.
refresh_live_caps() {
    [[ "${PROFILE:-advisory}" == "unattended" ]] && return 0
    [[ -f "$CONFIG_PATH" ]] || return 0
    local live_cost
    live_cost=$(jq -r '.caps.cost_usd // empty' "$CONFIG_PATH" 2>/dev/null || true)
    [[ -n "$live_cost" ]] || return 0
    # Only a positive number is a cap; anything else is ignored rather than
    # silently zeroing the budget.
    awk -v v="$live_cost" 'BEGIN { exit !(v + 0 > 0) }' || return 0
    [[ "$live_cost" == "$CAP_COST" ]] && return 0
    local tmp
    tmp=$(mktemp)
    if jq --argjson c "$live_cost" '.caps.cost_usd = $c' "$CONFIG_SNAPSHOT" > "$tmp" 2>/dev/null; then
        mv "$tmp" "$CONFIG_SNAPSHOT"
        journal "cap_updated" "cost cap \$$CAP_COST -> \$$live_cost (live config)"
        echo "[auto-build] cost cap updated from live config: \$$CAP_COST -> \$$live_cost" >&2
        CAP_COST="$live_cost"
        state_set '.caps.max_cost_usd = ($c | tonumber)' --arg c "$CAP_COST"
        # A cap can be lowered as well as raised — winding a run down is a
        # legitimate operator action. But a safety cap that is accepted and
        # not enforced is worse than one that cannot move: without this the
        # phase gate would commit, report spend OVER the new cap, and let the
        # run finish `done`. Re-check immediately so a lower cap parks here,
        # before publish/finalize. For a raise this is a no-op unless spend
        # is over the new value too, which also deserves a park.
        check_caps
    else
        rm -f "$tmp"
    fi
}

# #201 Gap 2: spend was visible only in the dry-run preamble, the final
# summary, and the cap_exceeded park detail — so a run in flight said nothing
# about money while a single phase could cost $4.24 against a $25 default.
report_phase_spend() {
    local n="$1" spent est total remaining
    spent=$(state_get '.totals.cost_usd')
    est=$(state_get '.totals.cost_estimated_usd // 0')
    total=$(awk -v s="$spent" -v e="$est" 'BEGIN { printf "%.2f", s + e }')
    remaining=$(awk -v t="$total" -v c="$CAP_COST" 'BEGIN { printf "%.2f", (c - t > 0 ? c - t : 0) }')
    # Format the cap like the other two figures; a raw "$25 cap" next to
    # "$4.24 spent" contradicted the documented line.
    local cap_fmt
    cap_fmt=$(awk -v c="$CAP_COST" 'BEGIN { printf "%.2f", c }')
    local line="[auto-build] phase $n complete — \$$total spent of \$$cap_fmt cap (\$$remaining left"
    if awk -v e="$est" 'BEGIN { exit !(e > 0) }'; then
        line="$line; \$$est of the spend is estimated"
    fi
    echo "$line)" >&2
}

check_caps() {
    local spent est elapsed
    spent=$(state_get '.totals.cost_usd')
    est=$(state_get '.totals.cost_estimated_usd // 0')
    # Cap check on the COMBINED total (FR-7): metered + estimated debit the
    # same budget. est is 0 for configs without estimates — the detail
    # string then matches the pre-#191 format byte-identically.
    if awk -v s="$spent" -v e="$est" -v c="$CAP_COST" 'BEGIN { exit !((s + e) >= c) }'; then
        local detail="cost cap: spent \$$spent of \$$CAP_COST"
        if awk -v e="$est" 'BEGIN { exit !(e > 0) }'; then
            detail="cost cap: spent \$$spent metered + \$$est estimated of \$$CAP_COST"
        fi
        dispose "cap_exceeded" "$detail" "null"
    fi
    elapsed=$(( $(now_epoch) - $(state_get '.totals.started_epoch') ))
    if [[ $elapsed -ge $CAP_WALL_CLOCK ]]; then
        dispose "cap_exceeded" "wall-clock cap: ${elapsed}s of ${CAP_WALL_CLOCK}s" "null"
    fi
}

# ── Headless sessions (FR-5, FR-6) ───────────────────────────

# #197: backend result files come in THREE shapes — the current claude
# CLI's `-p --output-format json --verbose` emits a JSON ARRAY of messages
# ([{type:"system",subtype:"init"}, ..., {type:"result",
# subtype:"success", total_cost_usd, session_id}]); pi's `--mode json`
# emits JSON LINES with the result envelope last (documented in
# adapters/pi/docs/headless-harness.md); older CLIs, and the current one
# without --verbose, emit the single result object. Slurp-normalize ALL
# of them to the result object before extracting — reading .subtype on the raw stream yielded "unknown" (or
# a multi-line string for NDJSON) and parked every successful phase,
# cost read 0 (caps never accrued), and session_id read empty (breaking
# --resume chaining). The `.[-1]` fallback (no explicit type=="result"
# element) is #197's own proposal, kept deliberately: it only matters
# for a result envelope missing its `type` field, and every real
# non-result tail element lacks subtype:"success" so it still parks.
# Codex is a FOURTH shape and needs its own normalizer. `codex exec
# --json` emits thread.started / item.* / turn.completed and NEVER a
# claude/pi-style `result` envelope, so session_result_obj's `.[-1]`
# fallback returns the turn.completed event: subtype "unknown",
# session_id null, cost 0 — which parks every SUCCESSFUL codex phase.
# Derived from the recorded transcript at
# scripts/benchmark_runner/tests/fixtures/codex/transcript-success.jsonl,
# not from an assumed contract.
#   session_id ← thread.started.thread_id
#   subtype    ← success only when the turn actually completed and no
#                error/turn.failed event appeared (fail closed)
#   cost       ← codex reports TOKEN USAGE, never USD, so cost is left
#                EMPTY and the caller debits it as an unmetered
#                invocation rather than fabricating $0. See the caller
#                for the ESTIMATES_ACTIVE condition that bounds it.
codex_result_obj() {
    # codex_result_obj <result-file> [process-exit-code]
    # Success requires ALL of: the process exited 0, a turn completed, no
    # error event, and a thread identity. A non-zero exit with a
    # turn.completed in stdout is still a FAILURE — the process status is
    # authoritative — and a completed turn with no thread.started yields
    # a null session id, which cannot be called success either.
    local rc="${2:-0}"
    jq -c -s --argjson rc "${rc:-0}" '
        (map(select(.type? == "thread.started")) | last) as $t
      | (map(select(.type? == "turn.completed")) | last) as $done
      | (map(select(.type? == "turn.failed" or .type? == "error")) | length) as $errs
      | (($rc == 0) and ($errs == 0) and ($done != null)
         and ($t.thread_id != null)) as $ok
      | {type: "result",
         subtype: (if $ok then "success" else "error" end),
         session_id: ($t.thread_id // null),
         usage: ($done.usage // null)}' "$1" 2>/dev/null || echo '{}'
}

session_result_obj() {
    # session_result_obj <result-file> — the result object on stdout ('{}' if none)
    jq -c -s 'map(if type == "array" then .[] else . end)
              | ([.[] | select(.type? == "result")] | last) // (.[-1] // {})' \
        "$1" 2>/dev/null || echo '{}'
}

# From this version a resumed `claude -p` reports the session's whole total,
# the spend before the resume included; an earlier one reports the resumed
# part alone (code.claude.com/docs/en/agent-sdk/cost-tracking).
CLAUDE_RESUMED_TOTAL_SINCE="2.1.277"

# debit_claude_session <result-file> <result-object> [resumed-session-id]
# Debits what the session's total adds to what was already debited for it.
# The version in the init message decides, because the amounts cannot: a
# resumed part alone can cost more than all before it. Nothing is subtracted
# when the version is older or absent, when the session began under such a
# version (it saved no total to include), or when the total is below what was
# debited, so spend can only be overstated. SESSION_EARLIER_USD is the part
# that was already debited; publish_routed_usage subtracts it too.
debit_claude_session() {
    local result_file="$1" result_obj="$2" resume_id="${3:-}" cost whole
    SESSION_EARLIER_USD=0
    cost=$(printf '%s' "$result_obj" | jq -r '.total_cost_usd // empty' 2>/dev/null || true)
    [[ -n "$cost" ]] || return 0
    whole=$(jq -r -s --arg since "$CLAUDE_RESUMED_TOTAL_SINCE" '
        def version: split(".") | map(tonumber);
        map(if type == "array" then .[] else . end)
        | [.[] | objects | select(.type == "system" and .subtype == "init")
               | .claude_code_version | strings] | last // ""
        | test("^[0-9]+\\.[0-9]+\\.[0-9]+$") and version >= ($since | version)' \
        "$result_file" 2>/dev/null || echo false)
    if [[ "$whole" == "true" && -n "$resume_id" ]]; then
        SESSION_EARLIER_USD=$(jq -r --arg id "$resume_id" --arg c "$cost" \
            '(.session_costs[$id] // 0) | if . <= ($c | tonumber) then . else 0 end' "$STATE" 2>/dev/null || echo 0)
    fi
    # One write, so a restarted driver never finds one without the other.
    state_set '.totals.cost_usd += (($c | tonumber) - ($e | tonumber))
               | if $whole == "true" and $id != "" then .session_costs[$id] = ($c | tonumber) else . end' \
        --arg c "$cost" --arg e "$SESSION_EARLIER_USD" --arg whole "$whole" --arg id "$SESSION_ID"
}

# session_models_json <result-file>: JSON array of the actual model(s) the
# session's result reports (Claude modelUsage canonicalModel or key; a string
# model/canonical_model field if a backend supplies one). Empty when the
# backend does not report a model — never invented from the requested model.
session_models_json() {
    session_result_obj "${1:-}" | jq -c '
      (.modelUsage // null) as $mu
      | ((if ($mu | type) == "object"
           then [$mu | to_entries[] | (.value.canonicalModel? // .key)]
           else [] end)
         + (if (.model? | type) == "string" then [.model] else [] end)
         + (if (.canonical_model? | type) == "string" then [.canonical_model] else [] end))
      | map(select(type == "string" and length > 0))
      | unique' 2>/dev/null || echo '[]'
}

# record_session_model <result-file>: ledger the model(s) one builder session
# reported. A phase stays "reported" only while every session reported a model;
# any unreported session makes the phase "unverified" (never guess).
record_session_model() {
    local result_file="${1:-}" rel cp models status models_csv
    cp="${CURRENT_PHASE:-}"
    [[ "$cp" =~ ^[0-9]+$ ]] || return 0
    rel="${result_file#"$PROJECT_DIR"/}"
    models=$(session_models_json "$result_file" 2>/dev/null || echo '[]')
    [[ -n "$models" ]] || models='[]'
    if [[ "$models" != "[]" ]]; then
        status="reported"
        models_csv=$(jq -r 'join(",")' <<< "$models" 2>/dev/null || true)
    else
        status="unverified"
        models='[]'
        models_csv=""
    fi
    state_set '
      .builder_sessions = (((.builder_sessions // []) + [{phase: ($p|tonumber), result: $r, provider: $sp, model: (if $m=="" then null else $m end), models: $ms, model_status: $st}]))
      | .phases[$p].builder_models = ((((.phases[$p].builder_models // []) + $ms) | unique))
      | .phases[$p].builder_unverified_sessions = ((.phases[$p].builder_unverified_sessions // 0) + (if $st == "reported" then 0 else 1 end))
      | .phases[$p].builder_model_status = (if (.phases[$p].builder_unverified_sessions // 0) > 0 then "unverified" elif ((.phases[$p].builder_models // []) | length) > 0 then "reported" else "unverified" end)
      | .phases[$p].builder_model = (if .phases[$p].builder_model_status == "reported" then ((.phases[$p].builder_models // []) | join(",")) else null end)
    ' --arg p "$cp" --arg r "$rel" --arg sp "$SUBJECT_PROVIDER" --arg m "$models_csv" --argjson ms "$models" --arg st "$status" || true
}

# backfill_phase_builder_model <phase>: a run parked before provenance was
# recorded has no phase fields; read any build/fix result files it kept, so an
# old parked run gets the models its sessions actually reported (or unverified).
backfill_phase_builder_model() {
    local n="$1" f fm any=0 all_reported=true models='[]' status
    [[ -n "$(state_get ".phases[\"$n\"].builder_model_status // empty" 2>/dev/null)" ]] && return 0
    for f in "$LEDGER_DIR/phase-$n"/build-result-*.json "$LEDGER_DIR/phase-$n"/fix-result-*.json; do
        [[ -f "$f" ]] || continue
        any=1
        fm=$(session_models_json "$f" 2>/dev/null || echo '[]')
        if [[ "$fm" == "[]" || -z "$fm" ]]; then
            all_reported=false
        else
            models=$(jq -cn --argjson a "$models" --argjson b "$fm" '$a + $b | unique' 2>/dev/null || echo "$models")
        fi
    done
    if [[ $any -eq 1 && "$all_reported" == "true" && "$models" != "[]" ]]; then
        status="reported"
    else
        status="unverified"
    fi
    state_set '.phases[$p].builder_models = $ms
               | .phases[$p].builder_unverified_sessions = (if $st == "reported" then 0 else 1 end)
               | .phases[$p].builder_model_status = $st
               | .phases[$p].builder_model = (if $st == "reported" then ($ms | join(",")) else null end)' \
        --arg p "$n" --argjson ms "$models" --arg st "$status" || true
}

# sync_review_state_provenance <phase>: keep the review loop's state bound to
# the phase's recorded builder model(s) and the frozen config's owner
# exception (empty/null when none).
sync_review_state_provenance() {
    local n="$1" rs="$PROJECT_DIR/.cct/review/state.json" model status reason tmp
    [[ -f "$rs" ]] || return 0
    backfill_phase_builder_model "$n"
    model=$(state_get ".phases[\"$n\"].builder_model // empty" 2>/dev/null || true)
    status=$(state_get ".phases[\"$n\"].builder_model_status // \"unverified\"" 2>/dev/null || echo unverified)
    reason=$(jq -r '.review.allow_same_model.reason // empty' "$CONFIG_SNAPSHOT" 2>/dev/null || true)
    reason=$(printf '%s' "$reason" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')
    tmp=$(mktemp) || return 0
    if jq --arg m "$model" --arg s "$status" --arg r "$reason" '
        .subject_model = (if $m == "" then null else $m end)
        | .subject_model_status = $s
        | .same_model_exception_reason = (if $r == "" then null else $r end)
      ' "$rs" > "$tmp" 2>/dev/null; then
        mv "$tmp" "$rs"
    else
        rm -f "$tmp" 2>/dev/null || true
    fi
}

# Sets SESSION_SUBTYPE and SESSION_ID globals (NOT command substitution:
# park() must be able to exit the whole driver, not a $(...) subshell).
run_claude_session() {
    # run_claude_session <prompt-file> <result-file> [resume-session-id]
    local prompt_file="$1" result_file="$2" resume_id="${3:-}"
    check_caps
    # The prompt goes in on stdin, never argv: a fix prompt carrying a large
    # findings file exceeds ARG_MAX and env fails E2BIG (exit 126) before the
    # session starts. `claude -p` with no positional prompt reads stdin.
    # --verbose: without it the CLI prints the result object alone, and
    # session_cutoff_guard's rate_limit_event is only in the array form.
    local args=(-p --output-format json --verbose --permission-mode acceptEdits --max-turns "$BUILD_MAX_TURNS")
    [[ -n "$resume_id" ]] && args=(--resume "$resume_id" "${args[@]}")
    # A routed llm profile (S10): the launcher resolves, gates and stamps
    # the session; a resume of it keeps the target its stamp names.
    [[ -n "${CCT_ROUTING_LLM:-}" ]] && args=(--llm "$CCT_ROUTING_LLM" "${args[@]}")
    ( cd "$PROJECT_DIR" && env CCT_PEER_REVIEW_ENABLED=false CCT_AUTO_BUILD=1 \
        "$CLAUDE_BIN" "${args[@]}" < "$prompt_file" > "$result_file" 2> "$result_file.stderr" )
    local rc=$?
    if [[ $rc -ne 0 && ! -s "$result_file" ]]; then
        dispose "build_session_error" "claude exited $rc with no result JSON (see $result_file.stderr)" \
            "$(jq -n --arg f "$result_file.stderr" '{stderr: $f}')"
    fi
    local result_obj
    result_obj=$(session_result_obj "$result_file")
    SESSION_SUBTYPE=$(printf '%s' "$result_obj" | jq -r '.subtype // "unknown"' 2>/dev/null || echo "unknown")
    SESSION_ID=$(printf '%s' "$result_obj" | jq -r '.session_id // empty' 2>/dev/null || true)
    debit_claude_session "$result_file" "$result_obj" "$resume_id"
}

run_pi_session() {
    # run_pi_session <prompt-file> <result-file> [resume-session-id]  (T10.3)
    # Same contract as the claude backend: writes a JSON result the driver reads
    # (.total_cost_usd/.subtype/.session_id). C-5: a hard wall-clock timeout +
    # a token budget passed to the runtime bound the session.
    local prompt_file="$1" result_file="$2" resume_id="${3:-}"
    check_caps
    # Prompt on stdin, never argv — same ARG_MAX / E2BIG exposure as the claude
    # backend. `pi -p` with no positional message reads stdin; verified against
    # the real pi CLI, which echoes the piped text back as the user message.
    local pi_args=(--mode json -p)
    if [[ -n "${CCT_ROUTING_LLM:-}" ]]; then
        # A routed llm profile (S10): pi-code --llm resumes a session by
        # its id with --session (it refuses --resume, the picker, beside
        # --llm).
        pi_args=(--llm "$CCT_ROUTING_LLM" "${pi_args[@]}")
        [[ -n "$resume_id" ]] && pi_args+=(--session "$resume_id")
    elif [[ -n "$resume_id" ]]; then
        pi_args+=(--resume "$resume_id")
    fi
    local runner=(env CCT_PEER_REVIEW_ENABLED=false CCT_AUTO_BUILD=1 \
        CCT_BUDGET_TOKENS="$BUDGET_TOKENS" "$PI_BIN" "${pi_args[@]}")
    local rc=0
    if command -v timeout &>/dev/null && [[ "${SESSION_TIMEOUT:-0}" -gt 0 ]]; then
        ( cd "$PROJECT_DIR" && timeout "$SESSION_TIMEOUT" "${runner[@]}" \
            < "$prompt_file" > "$result_file" 2> "$result_file.stderr" ) || rc=$?
    else
        ( cd "$PROJECT_DIR" && "${runner[@]}" \
            < "$prompt_file" > "$result_file" 2> "$result_file.stderr" ) || rc=$?
    fi
    if [[ $rc -eq 124 ]]; then
        dispose "build_session_timeout" "pi session exceeded ${SESSION_TIMEOUT}s (C-5 budget)" \
            "$(jq -n --arg f "$result_file.stderr" --argjson t "$SESSION_TIMEOUT" '{stderr: $f, timeout_sec: $t}')"
    fi
    if [[ $rc -ne 0 && ! -s "$result_file" ]]; then
        dispose "build_session_error" "pi-code exited $rc with no result JSON (see $result_file.stderr)" \
            "$(jq -n --arg f "$result_file.stderr" '{stderr: $f}')"
    fi
    local cost result_obj
    result_obj=$(session_result_obj "$result_file")
    cost=$(printf '%s' "$result_obj" | jq -r '.total_cost_usd // 0' 2>/dev/null || echo 0)
    state_set '.totals.cost_usd = (.totals.cost_usd + ($c | tonumber))' --arg c "${cost:-0}"
    SESSION_SUBTYPE=$(printf '%s' "$result_obj" | jq -r '.subtype // "unknown"' 2>/dev/null || echo "unknown")
    SESSION_ID=$(printf '%s' "$result_obj" | jq -r '.session_id // empty' 2>/dev/null || true)
}

run_codex_session() {
    # run_codex_session <prompt-file> <result-file> [resume-session-id]
    # Same driver contract as the claude/pi backends: leaves a JSON result the
    # driver reads (.total_cost_usd/.subtype/.session_id). Invocation matches
    # the proven benchmark backend (scripts/benchmark_runner/backends/codex.py):
    # `codex exec --json --sandbox workspace-write --skip-git-repo-check -`,
    # prompt on stdin via the trailing `-`. codex exec is inherently
    # non-interactive; there is NO --ask-for-approval flag on exec.
    local prompt_file="$1" result_file="$2" resume_id="${3:-}"
    check_caps
    # codex exec has NO session-resume flag. A resume id therefore cannot
    # be honoured: it is journaled and ignored rather than silently
    # dropped into an unsupported argument. (In practice this is
    # unreachable — the driver only resumes on error_max_turns, which
    # codex_result_obj never emits — but an unreachable silent drop is
    # still worth refusing out loud.)
    [[ -n "$resume_id" ]] && printf 'codex: --resume is unsupported by codex exec; starting a fresh session (id %s ignored)\n' \
        "$resume_id" >&2
    local cx_args=(exec --json --sandbox workspace-write --skip-git-repo-check)
    # The ROUTED model must reach the harness. CCT_ROUTING_MODEL is what
    # the router selected for this profile; CCT_CODEX_MODEL is the
    # operator's direct override. Ignoring the routed value would run a
    # different model than the routing ledger records.
    #
    # LIMITATION, stated rather than implied: this closes the REQUESTED
    # half only. No codex event carries a model field, so the effective
    # model cannot be verified from the transcript the way it can for
    # backends that report one — `effective_model` stays null for codex
    # attempts, and G1-style telemetry completeness treats null as
    # UNVERIFIED, never as "equal to requested".
    # The ROUTED model wins whenever routing selected one. An inherited
    # CCT_CODEX_MODEL must not silently execute a different model than
    # the routing ledger records; the direct override applies only when
    # routing did not select (non-routing runs).
    local cx_model="${CCT_ROUTING_MODEL:-${CCT_CODEX_MODEL:-}}"
    local cx_bin=("$CODEX_BIN")
    if [[ -n "${CCT_ROUTING_LLM:-}" ]]; then
        # A routed llm profile (S10): codex-code --llm sets the model and
        # the provider from the catalog, and refuses --model and -c
        # model_provider beside it.
        cx_bin=("$CODEX_CODE_BIN" --llm "$CCT_ROUTING_LLM")
        cx_model=""
    fi
    [[ -n "$cx_model" ]] && cx_args+=(--model "$cx_model")
    # Bind the routed PROVIDER too. Without this codex resolves
    # model_provider from its own config, so a profile recorded as one
    # provider could execute another — a false audit trail. `-c
    # key=value` verified against codex-cli 0.147.0.
    [[ -n "${CCT_ROUTING_PROVIDER:-}" && -z "${CCT_ROUTING_LLM:-}" ]] && \
        cx_args+=(-c "model_provider=$CCT_ROUTING_PROVIDER")
    cx_args+=(-)
    local runner=(env CCT_PEER_REVIEW_ENABLED=false CCT_AUTO_BUILD=1 \
        "${cx_bin[@]}" "${cx_args[@]}")
    local rc=0
    if command -v timeout &>/dev/null && [[ "${SESSION_TIMEOUT:-0}" -gt 0 ]]; then
        ( cd "$PROJECT_DIR" && timeout "$SESSION_TIMEOUT" "${runner[@]}" \
            < "$prompt_file" > "$result_file" 2> "$result_file.stderr" ) || rc=$?
    else
        ( cd "$PROJECT_DIR" && "${runner[@]}" \
            < "$prompt_file" > "$result_file" 2> "$result_file.stderr" ) || rc=$?
    fi
    if [[ $rc -eq 124 ]]; then
        dispose "build_session_timeout" "codex session exceeded ${SESSION_TIMEOUT}s (C-5 budget)" \
            "$(jq -n --arg f "$result_file.stderr" --argjson t "$SESSION_TIMEOUT" '{stderr: $f, timeout_sec: $t}')"
    fi
    if [[ $rc -ne 0 && ! -s "$result_file" ]]; then
        dispose "build_session_error" "codex exited $rc with no result JSON (see $result_file.stderr)" \
            "$(jq -n --arg f "$result_file.stderr" '{stderr: $f}')"
    fi
    local result_obj
    result_obj=$(codex_result_obj "$result_file" "$rc")
    # Codex never reports USD. An empty cost is the ACCOUNTING signal for
    # an unmetered invocation. NOTE the true extent: debit_invocation_cost
    # charges the conservative estimate ONLY when ESTIMATES_ACTIVE is set
    # (profile `unattended`, or a config declaring unattended.budget with
    # estimate_unmetered not false). Outside those, a codex session
    # accrues NOTHING against the cap — neither metered nor estimated —
    # while claude and pi on the same run debit measured cost. Deliberate:
    # fabricating $0 would silently stop the cap accruing for every
    # profile, and a token->USD table would put per-model pricing in the
    # routing engine that #109's non-goals forbid. Recorded as a named
    # deviation in specs/routing-codex-backend/plan.md.
    if ! debit_invocation_cost "" "codex session"; then
        dispose "cost_accounting_failed" \
            "a codex session's cost could not be recorded in the ledger — refusing to continue with caps that cannot be enforced" \
            "null"
    fi
    SESSION_SUBTYPE=$(printf '%s' "$result_obj" | jq -r '.subtype // "unknown"' 2>/dev/null || echo "unknown")
    SESSION_ID=$(printf '%s' "$result_obj" | jq -r '.session_id // empty' 2>/dev/null || true)
}

# publish_routed_usage <result-file> — the AUTHORITATIVE usage aggregate
# for a routed run (#273, increment G of #109).
#
# The routing supervisor's main path wraps this driver, so what it
# captures is this script's console output — a log, not a backend result
# stream. Scraping that for accounting would either find nothing or, far
# worse, match accounting-shaped log text. So the driver publishes what
# it authoritatively parsed, and the supervisor joins it.
#
# Emitted ONLY when the supervisor asks. One canonical record per
# invocation, ALWAYS — including EXPLICIT ABSENCE when the envelope
# carries no accounting. Publishing silence matters: a missing record
# would let a partial sum look like a complete run total.
publish_routed_usage() {
    local result_file="$1"
    # The channel is captured PRIVATELY at driver start (see
    # ROUTED_USAGE_OUT below) and the exported variable is unset before
    # any backend launches, so a child process can neither see nor
    # forge the driver-owned artifact.
    [[ -n "${ROUTED_USAGE_OUT:-}" ]] || return 0
    # shellcheck source=/dev/null
    source "$SCRIPT_DIR/lib/routing-usage.sh" 2>/dev/null || {
        err "routed usage: cannot load the usage reader"; return 1; }
    local ev toks cost rec
    # BACKEND-SPECIFIC selection through the SHARED reader — not a
    # second generic parser. A generic result/turn.completed selector
    # silently dropped pi, whose authoritative event is `usage`.
    ev=$(ru_authoritative_event "$result_file" "$BACKEND")
    toks='{}'; cost='{}'
    if [[ -n "$ev" ]]; then
        toks=$(ru_extract_tokens "$result_file" "$BACKEND")
        local c; c=$(ru_reported_cost "$result_file" "$BACKEND")
        # The supervisor adds the records up: a resumed session's record
        # carries only what the resume added.
        [[ -n "$c" && "${SESSION_EARLIER_USD:-0}" != 0 ]] \
            && c=$(jq -n --arg c "$c" --arg e "$SESSION_EARLIER_USD" '($c | tonumber) - ($e | tonumber)')
        [[ -n "$c" ]] && cost=$(jq -nc --arg c "$c" '{total_cost_usd:($c|tonumber)}')
    fi
    # ONE canonical record per invocation, ALWAYS — including explicit
    # absence. A missing record would let a partial sum look complete,
    # so silence is published rather than omitted.
    rec=$(jq -nc --arg backend "$BACKEND" --argjson t "$toks" --argjson c "$cost" '
        {type:"cct.routed_usage", backend:$backend}
        + (if ($t | type) == "object" and ($t.status? == "reported")
           then ([ {key:"input_tokens", value:$t.input},
                   {key:"output_tokens", value:$t.output},
                   {key:"cache_read_input_tokens", value:$t.cache_read},
                   {key:"cache_creation_input_tokens", value:$t.cache_write} ]
                 | map(select(.value != null)) | from_entries)
           else {} end)
        + $c') || { err "routed usage: could not compose the record"; return 1; }
    # A requested channel that cannot be written is an ACCOUNTING
    # FAILURE, not backend silence — the two must stay distinguishable.
    if ! printf '%s\n' "$rec" >> "$ROUTED_USAGE_OUT"; then
        err "routed usage: could not write '$ROUTED_USAGE_OUT' — refusing to let a write failure look like absent accounting"
        return 1
    fi
}

# session_cutoff_guard <result-file> — a `success` subtype alone is not a
# completed session (#586). Two recorded results carried it while the
# account's usage limit had stopped the work:
#   - an error result: `is_error: true` with `api_error_status: 429` and
#     the text "You've hit your 5-hour limit", one turn, nothing changed;
#   - a session the harness cut short mid-phase: `is_error: false`, a
#     `rate_limit_event` in its stream saying the limit was reached
#     (`rateLimitGraceActive: true`), and a result that opens "Your usage
#     limit was reached, so phase 5 is only partly done".
# The first went on to an empty commit (git_anomaly); the second was
# committed and reviewed as the phase. Both stop here instead, as
# build_session_error: the reason for a session that ended without
# finishing.
#   An error result is never complete, whatever it says.
#   A non-error result is stopped on the harness's own event alone: the
#   limit was reached (a grace allowance running, or the request
#   rejected) with no extra usage to carry on. With it, nothing is cut
#   off: `overageStatus` reads allowed beside the grace flag, and
#   `isUsingOverage` is true beside `rejected`. The session's text
#   decides nothing. The harness asks a session in
#   its grace allowance to say the limit was reached whether it finished
#   or not, so the words cannot tell the two apart; and the supervisor's
#   pattern, written for process output, would stop a healthy phase whose
#   summary reads "1429 tests pass". A session that finished inside the
#   allowance is stopped with the rest: the next one would normally meet
#   the limit.
# The pattern only names an error result a usage limit. Both limit
# details say "usage limit", so cooldown-supervisor.sh classifies an
# attended park as one. A codex stream carries neither the field nor the
# event, so the guard does nothing there; codex_result_obj already fails
# closed on an error event.
HTTP_TOO_MANY_REQUESTS=429
session_cutoff_guard() {
    local result_file="$1"
    [[ "${SESSION_SUBTYPE:-}" == "success" ]] || return 0
    local obj is_error text first api_status="" what
    obj=$(session_result_obj "$result_file")
    is_error=$(jq -r '.is_error? == true' <<< "$obj" 2>/dev/null || echo false)
    text=$(jq -r '.result? | strings' <<< "$obj" 2>/dev/null || true)
    first="${text%%$'\n'*}"
    if [[ "$is_error" == "true" ]]; then
        api_status=$(jq -r '.api_error_status? // empty' <<< "$obj" 2>/dev/null || true)
        what="ended with an error result and did not complete"
        if [[ "$api_status" == "$HTTP_TOO_MANY_REQUESTS" ]] \
           || grep -qiE "$CCT_SUPERVISOR_DEFAULT_USAGE_PATTERN" <<< "$text"; then
            what="ended on a usage limit and did not complete"
        fi
    elif jq -e -s 'map(if type == "array" then .[] else . end)
                   | any(.[]; .type? == "rate_limit_event"
                              and (.rate_limit_info
                                   | (.rateLimitGraceActive? == true
                                      and (.overageStatus? | . != "allowed" and . != "allowed_warning"))
                                     or (.status? == "rejected" and .isUsingOverage? != true)))' \
             "$result_file" >/dev/null 2>&1; then
        what="hit the usage limit before it ended, so its result is not taken as finished work"
    else
        return 0
    fi
    dispose "build_session_error" \
        "the session $what (phase ${CURRENT_PHASE:-0}): \"$first\" — its result reads subtype=success, is_error=$is_error${api_status:+, api_error_status=$api_status} (see $result_file)" \
        "$(jq -n --arg f "$result_file" '{result_file: $f}')"
}

run_session() {
    # Scheduler invocation contract: dispatch to the configured agent backend.
    # #609: HEAD before and after the session; a commit the session made
    # itself (whatever its subject) is recorded as the session's, so its
    # cut lines and task-row edits never count as the owner's.
    # A session that ends in a dispose (an error result, a usage limit)
    # never returns here: dispose records from RS_OPEN_HEAD before it stops.
    RS_OPEN_HEAD=$(git -C "$PROJECT_DIR" rev-parse -q --verify HEAD 2>/dev/null || true)
    if [[ -z "$RS_OPEN_HEAD" || ! -f "${STATE:-}" ]] \
        || ! state_set '.session_open_head = $h' --arg h "$RS_OPEN_HEAD" \
        || [[ "$(state_get '.session_open_head // empty' 2>/dev/null)" != "$RS_OPEN_HEAD" ]]; then
        echo "[auto-build] ERROR: could not persist the session's starting HEAD in the ledger — refusing to launch the session." >&2
        RS_OPEN_HEAD=""
        dispose "git_anomaly" "could not persist the session's starting HEAD in the ledger — refusing to launch the session" "null"
        return 1
    fi
    case "$BACKEND" in
        pi)    run_pi_session "$@" ;;
        codex) run_codex_session "$@" ;;
        *)     run_claude_session "$@" ;;
    esac
    # Record the model(s) the session actually reported (or unverified) for
    # the phase's review provenance.
    record_session_model "${2:-}"
    # Issue #629: before anything the session wrote is tested, committed or
    # reviewed. tasks.md is left alone here; it is discarded only at a stop.
    # Only build, test-fix and review-fix sessions come through here; the
    # review runner is invoked directly.
    session_discard_spec_edits
    [[ -z "$GUIDANCE_GIVEN" ]] || guidance_declined "$GUIDANCE_GIVEN" "${2:-}"
    local _rs_head0="$RS_OPEN_HEAD"
    RS_OPEN_HEAD=""
    if record_session_commits "$_rs_head0"; then
        session_open_head_clear
    else
        session_discard_tasks_edits
        dispose "git_anomaly" "the session's commits could not be recorded durably — refusing to continue without session attribution" "null"
    fi
    # ONE publication point for every backend, so the routed aggregate
    # cannot drift between dispatch branches.
    #
    # A failure here is DISPOSED, not returned: this script does not run
    # under `set -e` and none of run_session's callers check its status,
    # so merely returning non-zero would let a successful session
    # continue with its accounting evidence silently missing — the exact
    # shape of hole increment G exists to close.
    if ! publish_routed_usage "${2:-}"; then
        dispose "cost_accounting_failed" \
            "the routed usage evidence for this session could not be published — refusing to continue with accounting that cannot be reconstructed" \
            "null"
    fi
    # After the debit and the publication: a cut-off session is still an
    # invocation that was paid for and must be accounted (#586).
    session_cutoff_guard "${2:-}"
}

# session_commits_log: where the session-owned commits are recorded for the
# repository, beyond the per-run ledger. The ledger's directory is archived
# between runs; a fresh ledger on the same branch must still read a commit a
# session made itself as the session's, never as the owner's.
session_commits_log() {
    local gd
    gd=$(git -C "$PROJECT_DIR" rev-parse --git-common-dir 2>/dev/null) || gd=""
    if [[ -n "$gd" ]]; then
        case "$gd" in /*) ;; *) gd="$PROJECT_DIR/$gd" ;; esac
    else
        gd="$PROJECT_DIR/${AUTOBUILD_ROOT:-.cct/auto-build}"
    fi
    printf '%s' "$gd/auto-build-session-commits"
}

# A second durable location, outside the git directory and outside the run
# ledger: a temporary write failure in the git dir must not lose the
# attribution (a fresh ledger on the branch still finds it).
session_commits_fallback() {
    printf '%s' "$PROJECT_DIR/.cct/auto-build-session-commits"
}

# reconcile_open_session_head: a session_started HEAD that an interruption
# (SIGTERM, crash) left in the ledger is turned into recorded session
# commits before any owner/session decision is read on --resume.
reconcile_open_session_head() {
    local open cur
    [[ -f "${STATE:-}" ]] || return 0
    open=$(jq -r '.session_open_head // empty' "$STATE" 2>/dev/null || true)
    [[ -n "$open" ]] || return 0
    cur=$(git -C "$PROJECT_DIR" rev-parse -q --verify HEAD 2>/dev/null || true)
    if [[ -n "$cur" && "$cur" != "$open" ]]; then
        if ! record_session_commits "$open"; then
            refuse_resume "the interrupted session's commits ($open) could not be recorded — fix the repository or ledger write problem, then --resume"
        fi
        local _c
        while IFS= read -r _c; do
            [[ -n "$_c" ]] || continue
            echo "[auto-build] reconcile: attributing $(git -C "$PROJECT_DIR" show -s --format='%h %s' "$_c" 2>/dev/null || echo "$_c") to the interrupted session" >&2
        done <<< "$(git -C "$PROJECT_DIR" rev-list --reverse "$open..$cur" 2>/dev/null || true)"
        echo "[auto-build] if the owner made one of those commits, restore its cut line or task-row change in a new commit, then run --resume again" >&2
        journal "session_reconciled" "commits made before an interrupted driver (${open:0:12}..${cur:0:12}) recorded as the session's"
    fi
    session_open_head_clear
}

# reconcile_prior_open_heads: bound a prior (live or archived) ledger's pending
# session_open_head to HEAD once, at the start of this run. The commits open..HEAD
# are written to the durable session-commits log (and this ledger's
# session_commits); the prior ledger's open head is marked reconciled so later
# owner commits are not attributed to the interrupted session.
reconcile_prior_open_heads() {
    local _st _open _cur _tmp
    [[ -f "${STATE:-}" ]] || return 0
    _cur=$(git -C "$PROJECT_DIR" rev-parse -q --verify HEAD 2>/dev/null || true)
    [[ -n "$_cur" ]] || return 0
    while IFS= read -r _st; do
        [[ -n "$_st" ]] || continue
        _open=$(jq -r '.session_open_head // empty' "$_st" 2>/dev/null || true)
        [[ -n "$_open" ]] || continue
        git -C "$PROJECT_DIR" merge-base --is-ancestor "$_open" "$_cur" 2>/dev/null || continue
        if [[ "$_open" != "$_cur" ]]; then
            if ! record_session_commits "$_open"; then
                echo "[auto-build] ERROR: could not record pending session commits from $_st ($_open..$_cur) — refusing to continue" >&2
                exit 1
            fi
            journal "session_reconciled_prior" "pending session commits from $_st (${_open:0:12}..${_cur:0:12}) recorded as the session's"
        fi
        _tmp=$(mktemp) || { echo "[auto-build] ERROR: mktemp failed marking $_st reconciled" >&2; exit 1; }
        if ! jq --arg h "$_open" '.session_open_head_reconciled = $h | del(.session_open_head)' "$_st" > "$_tmp" \
            || ! mv "$_tmp" "$_st"; then
            rm -f "$_tmp" 2>/dev/null || true
            echo "[auto-build] ERROR: could not mark $_st's pending session head as reconciled — refusing to continue" >&2
            exit 1
        fi
    done <<< "$(prior_ledger_states)"
}

record_session_commits() {  # <HEAD before the session>: the commits a session made, into the ledger
    local before="$1" after commits scl wrote=0 _c
    after=$(git -C "$PROJECT_DIR" rev-parse -q --verify HEAD 2>/dev/null || true)
    [[ -n "$before" && -n "$after" && "$before" != "$after" && -f "${STATE:-}" ]] || return 0
    if ! git -C "$PROJECT_DIR" merge-base --is-ancestor "$before" "$after" 2>/dev/null; then
        journal "session_rewrote_history" "a session moved HEAD from ${before:0:12} to ${after:0:12}, which does not descend from it"
    fi
    commits=$(git -C "$PROJECT_DIR" rev-list "$before..$after" 2>/dev/null || true)
    [[ -n "$commits" ]] || return 0
    state_set '.session_commits = ((.session_commits // []) + ($c | split("\n") | map(select(length > 0))) | unique)' \
        --arg c "$commits"
    scl=$(session_commits_log)
    if mkdir -p "${scl%/*}" 2>/dev/null && printf '%s\n' "$commits" >> "$scl"; then
        wrote=1
    else
        # Only when the Git directory write failed: the project-local
        # fallback (kept out of phase commits), then git notes inside the
        # repository if that path is blocked too.
        scl=$(session_commits_fallback)
        if mkdir -p "${scl%/*}" 2>/dev/null && printf '%s\n' "$commits" >> "$scl"; then
            wrote=1
        else
            wrote=1
            while IFS= read -r _c; do
                [[ -n "$_c" ]] || continue
                if ! git -C "$PROJECT_DIR" notes --ref=auto-build-session-commits add -f -m "session commit" "$_c" >/dev/null 2>&1; then wrote=0; fi
            done <<< "$commits"
            [[ "$wrote" -eq 1 ]] && journal "session_commits_notes" "the session's commits are recorded as git notes (both session-commits logs could not be written)"
        fi
    fi
    if [[ "$wrote" -ne 1 ]]; then
        journal "session_commits_unrecorded" "could not record the session's commits in $(session_commits_log), $(session_commits_fallback) or git notes; a fresh ledger on this branch would read them as the owner's"
        return 1
    fi
    journal "session_commits" "a session committed $(printf '%s\n' "$commits" | wc -l | tr -d ' ') commit(s) itself ($(printf '%s' "$commits" | head -c 12)...); recorded as the session's"
}

# ── Guidance inbox (#575) ────────────────────────────────────
# Notes wait in <ledger>/inbox/. They are taken in at one point only:
# immediately before a phase's build prompt is composed. The phase's
# sessions and reviewers get them as advice; no gate reads them.
#
# A session can write to the inbox too, and so can the tests and reviewers
# the driver runs. The driver cannot tell who wrote a note, only whether it
# was there while no driver ran: GUIDANCE_BEFORE is the inbox as this driver
# found it, less what had arrived while an earlier one was running. A note
# not in it is recorded with during_run: true and marked in the block. It
# is held in memory, where a session cannot change it.

GUIDANCE_GIVEN=""
GUIDANCE_BEFORE=""

# guidance_watch_start: before anything of the run executes. On a resume, a
# stop that recorded nothing (a killed driver) leaves every note marked.
guidance_watch_start() {
    [[ "$DRY_RUN" != "true" && "$GUIDANCE_ENABLED" == "true" ]] || return 0
    local arrived='[]'
    if [[ "$RESUME" == "true" ]]; then
        arrived=$(jq -c '.guidance.arrived_during_run // "unknown"' "$STATE" 2>/dev/null) || arrived='"unknown"'
    fi
    GUIDANCE_BEFORE=$(rg_listing "$LEDGER_DIR" | jq -c --argjson a "$arrived" \
        'if ($a | type) == "array" then . - $a else [] end' 2>/dev/null) || GUIDANCE_BEFORE=""
    [[ -n "$GUIDANCE_BEFORE" ]] || GUIDANCE_BEFORE='[]'
}

# guidance_watch_open: while the driver runs, the ledger says that what has
# arrived is unknown, so a killed driver cannot leave a stale answer.
guidance_watch_open() {
    [[ -n "$GUIDANCE_BEFORE" ]] || return 0
    state_set '.guidance = ((.guidance // {}) + {arrived_during_run: null})' \
        || journal "artifact_error" "could not mark the inbox as watched in state.json"
}

# guidance_watch_stop: at every exit, the notes still in the inbox that
# arrived while this driver ran. Only into this attempt's own ledger.
guidance_watch_stop() {
    [[ -n "$GUIDANCE_BEFORE" && -f "${STATE:-}" ]] && ledger_is_ours || return 0
    local arrived
    arrived=$(rg_listing "$LEDGER_DIR" | jq -c --argjson b "$GUIDANCE_BEFORE" '. - $b' 2>/dev/null) || return 0
    [[ -n "$arrived" && "$arrived" != "$(jq -c '.guidance.arrived_during_run' "$STATE" 2>/dev/null)" ]] || return 0
    state_set '.guidance = ((.guidance // {}) + {arrived_during_run: $a})' --argjson a "$arrived" \
        || journal "artifact_error" "could not record which inbox notes arrived while the run was going"
}

# guidance_intake <n>: FR-5 to FR-11. Never stops the run.
guidance_intake() {
    local n="$1" kind names count
    kind=$(rg_inbox_kind "$LEDGER_DIR")
    case "$kind" in
        missing) return 0 ;;
        directory) ;;
        *) journal "guidance_ignored" "phase $n: the inbox is $( [[ "$kind" == symlink ]] && echo "a symlink" || echo "not a directory"); not followed and not read"
           return 0 ;;
    esac
    names=$(rg_pending "$LEDGER_DIR")
    [[ -n "$names" ]] || return 0
    if [[ "$GUIDANCE_ENABLED" != "true" ]]; then
        count=$(printf '%s\n' "$names" | wc -l | tr -d ' ')
        journal "guidance_ignored" "phase $n: $count note(s) in the inbox not read: $GUIDANCE_OFF_WHY"
        echo "[auto-build] guidance: $count note(s) in the inbox not read ($GUIDANCE_OFF_WHY)" >&2
        return 0
    fi
    local inbox gdir rdir k accepted name p reason sha copy tmp bytes dup during
    inbox=$(rg_inbox "$LEDGER_DIR")
    gdir="$LEDGER_DIR/$RG_NOTES_DIR"; rdir="$LEDGER_DIR/$RG_REJECTED_DIR"
    if ! mkdir -p "$rdir"; then
        journal "artifact_error" "phase $n: could not create $rdir; the inbox is left as it is"
        return 0
    fi
    k=$(state_get '[(.guidance.notes // [])[].id, (.guidance.rejected // [])[].id] | (max // 0) + 1')
    accepted=$(jq --argjson n "$n" '[(.guidance.notes // [])[] | select(.phase == $n)] | length' "$STATE" 2>/dev/null)
    [[ "$k" =~ ^[0-9]+$ ]] || k=1
    [[ "$accepted" =~ ^[0-9]+$ ]] || accepted=0
    while IFS= read -r name; do
        [[ -n "$name" ]] || continue
        p="$inbox/$name"
        reason=$(rg_refusal "$p" "$GUIDANCE_MAX_BYTES")
        sha=""
        if [[ -z "$reason" ]]; then
            sha=$(rg_sha256 "$p") || { journal "artifact_error" "phase $n: could not hash inbox entry $name; left in the inbox"; continue; }
            # A note recorded for this phase but not removed (a stop between
            # the two). The same note left for a later phase is a new note.
            dup=$(jq -r --argjson n "$n" --arg nm "$name" --arg s "$sha" \
                'first((.guidance.notes // [])[] | select(.phase == $n and .name == $nm and .sha256 == $s) | .id) // empty' "$STATE" 2>/dev/null)
            if [[ -n "$dup" ]]; then
                if rm -f "$p"; then
                    journal "guidance_duplicate" "guidance $dup phase $n: inbox entry $name is this note, already recorded; removed from the inbox"
                else
                    journal "artifact_error" "phase $n: could not remove inbox entry $name, already recorded"
                fi
                continue
            fi
            [[ "$accepted" -ge "$GUIDANCE_MAX_NOTES" ]] && reason="past max_notes_per_phase ($GUIDANCE_MAX_NOTES)"
        elif [[ -f "$p" && ! -L "$p" ]]; then
            sha=$(rg_sha256 "$p" 2>/dev/null || true)
        fi
        if [[ -n "$reason" ]]; then
            if ! mv "$p" "$rdir/$k"; then
                journal "artifact_error" "phase $n: could not move refused inbox entry $name; left in the inbox"
                continue
            fi
            if ! state_set '.guidance.rejected = ((.guidance.rejected // []) + [{id: ($k | tonumber), phase: ($n | tonumber), name: $nm, reason: $r, sha256: (if $s == "" then null else $s end)}])' \
                --arg k "$k" --arg n "$n" --arg nm "$name" --arg r "$reason" --arg s "$sha"; then
                journal "artifact_error" "phase $n: refused inbox entry $name moved to $rdir/$k but not recorded"
                continue
            fi
            journal "guidance_rejected" "guidance $k phase $n: $name refused: $reason${sha:+ (sha256 $sha)}"
            echo "[auto-build] guidance: refused inbox entry $name ($reason)" >&2
            k=$((k + 1))
            continue
        fi
        copy="$gdir/$k$RG_NOTE_SUFFIX"; tmp="$gdir/.$k$RG_NOTE_SUFFIX.tmp"
        if ! { cp "$p" "$tmp" && mv "$tmp" "$copy"; }; then
            rm -f "$tmp" 2>/dev/null
            journal "artifact_error" "phase $n: could not copy inbox note $name into the ledger; left in the inbox"
            continue
        fi
        sha=$(rg_sha256 "$copy") || { rm -f "$copy" 2>/dev/null || true; journal "artifact_error" "phase $n: could not hash $copy; $name left in the inbox"; continue; }
        bytes=$(wc -c < "$copy" | tr -d ' ')
        during=$(jq -n --argjson b "$GUIDANCE_BEFORE" --arg nm "$name" --arg s "$sha" '$b | index({name: $nm, sha256: $s}) == null' 2>/dev/null)
        [[ "$during" == "false" ]] || during=true
        if ! state_set '.guidance.notes = ((.guidance.notes // []) + [{id: ($k | tonumber), phase: ($n | tonumber), file: $f, sha256: $s, bytes: ($b | tonumber), name: $nm, received: $t, during_run: $d}])' \
            --arg k "$k" --arg n "$n" --arg f "$RG_NOTES_DIR/$k$RG_NOTE_SUFFIX" --arg s "$sha" \
            --arg b "$bytes" --arg nm "$name" --arg t "$(now_iso)" --argjson d "$during"; then
            rm -f "$copy" 2>/dev/null || true
            journal "artifact_error" "phase $n: inbox note $name copied but not recorded; left in the inbox"
            continue
        fi
        journal "guidance_received" "guidance $k phase $n: sha256 $sha$( [[ "$during" == "true" ]] && echo "; arrived while the run was going, so a session may have written it")"
        echo "[auto-build] guidance: note $k received for phase $n" >&2
        accepted=$((accepted + 1)); k=$((k + 1))
        # Only an inbox file that still equals the copy is removed; one
        # changed since is taken as a new note at the next intake.
        if [[ -f "$p" && ! -L "$p" ]] && cmp -s "$p" "$copy"; then
            rm -f "$p" || journal "artifact_error" "phase $n: could not remove inbox note $name after recording it"
        fi
    done <<< "$names"
    return 0
}

# guidance_block <n> session|review: the phase's block (FR-14), or nothing.
# A caller that gives a session the block sets GUIDANCE_GIVEN to the phase,
# so run_session reads the session's declined lines (FR-16).
guidance_block() {
    local n="$1" mode="$2" errf out k
    [[ -f "${STATE:-}" ]] || return 0
    errf=$(mktemp) || return 0
    out=$(rg_block "$LEDGER_DIR" "$n" "$mode" 2> "$errf")
    while IFS=$'\t' read -r _ k; do
        [[ -n "$k" ]] || continue
        # The run report (scripts/lib/run-report.sh) reads the Withheld line
        # from this detail's "guidance <k> phase <n>:" prefix; keep the two in step.
        journal "guidance_mismatch" "guidance $k phase $n: the ledger copy no longer matches its recorded SHA-256; withheld from the $mode"
        echo "[auto-build] guidance: note $k withheld (its ledger copy changed)" >&2
    done < <(grep '^mismatch	' "$errf")
    rm -f "$errf"
    [[ -n "$out" ]] || return 0
    printf '%s\n' "$out"
}

# session_final_text <result-file>: the session's final message.
session_final_text() {
    if [[ "$BACKEND" == "codex" ]]; then
        jq -r -s '[.[] | select(.type? == "item.completed") | .item
                   | select(.type? == "agent_message") | .text // empty] | last // empty' "$1" 2>/dev/null || true
    else
        session_result_obj "$1" | jq -r '.result? | strings' 2>/dev/null || true
    fi
}

# guidance_declined <n> <result-file>: FR-16, the session's own statement. A
# line behind "> " is a quoted note, not a statement.
guidance_declined() {
    local n="$1" f="$2" line
    [[ -s "$f" ]] || return 0
    while IFS= read -r line; do
        [[ -n "$line" ]] || continue
        line=$(sed -E "s/^[[:space:]*_\`-]*//" <<< "$line" | cut -c1-500)
        state_set '.guidance.declined = ((.guidance.declined // []) + [{phase: ($n | tonumber), line: $l, result: $r, at: $t}])' \
            --arg n "$n" --arg l "$line" --arg r "${f##*/}" --arg t "$(now_iso)" \
            || journal "artifact_error" "phase $n: a declined guidance line could not be recorded"
        journal "guidance_declined" "phase $n: $line"
    done < <(session_final_text "$f" | grep -E "^[[:space:]*_\`-]*${RG_DECLINED_MARKER}" || true)
}

# spec_files_rule [review-fix]: the build, test-fix and review-fix prompts'
# rule on the spec files (issue #629). The driver discards an uncommitted
# session edit to any of them (session_discard_spec_edits).
spec_files_rule() {
    echo "- Do NOT edit this feature's $SPEC_REL/spec.md, $SPEC_REL/plan.md or"
    echo "  $SPEC_REL/automation.json, or an increment's s<N>-plan.md or s<N>-spec.md in"
    echo "  $SPEC_REL/; the driver"
    if [[ "${1:-}" == "review-fix" ]]; then
        echo "  discards such an edit. If one of them is wrong, or a finding asks for a change"
        echo "  to it, say so in your final message and dispose the finding 'deferred' with"
        echo "  what should change, so the owner can decide."
    else
        echo "  discards such an edit. If one of them is wrong, say so in your final message"
        echo "  so the owner can decide."
    fi
}

compose_build_prompt() {
    # compose_build_prompt <phase-num> <phase-title> <out-file>
    local n="$1" title="$2" out="$3" cuts gblock
    cuts=$(phase_cut_tasks "$n" | paste -sd, - | sed 's/,/, /g')
    gblock=$(guidance_block "$n" session)
    GUIDANCE_GIVEN=""; [[ -z "$gblock" ]] || GUIDANCE_GIVEN="$n"
    {
        echo "# Auto-build phase $n: $title"
        echo
        echo "You are one phase of an unattended build loop for feature '$FEATURE_ID'."
        echo "Work ONLY on this phase. The driver owns all git operations."
        echo
        echo "## Hard rules"
        echo "- Do NOT run git commit, git push, or change branches; the driver commits."
        echo "- Do NOT edit files under specs/ except artifacts this phase explicitly owns."
        spec_files_rule
        echo "- Write nothing outside this repository."
        echo "- Build EVERY task of this phase's group below. A cut, scope drop or deferral"
        echo "  named in the spec, the pitch or tasks.md (a circuit-breaker cut, a 'drop X if"
        echo "  Y' trigger) is the owner's decision alone. Never take one on your own reading"
        echo "  of its trigger, and never report the phase done under a cut the owner has not"
        echo "  stated. The owner states a cut with a '<!-- cut: tasks N,M (...) -->' line in"
        echo "  tasks.md; do not write one. Owner-stated cuts in force for this phase: tasks ${cuts:-none}."
        echo "- If you believe a task cannot or should not be built, do not skip it silently and"
        echo "  do not call the phase done: end your final message with one line that starts"
        echo "  '$PHASE_INCOMPLETE_MARKER' and names the task numbers and the reason. The driver"
        echo "  then stops the phase for the owner instead of landing it."
        echo "- When the phase's tasks are done and its checkpoint criteria hold, finish."
        echo
        echo "## This phase's tasks (from specs/$FEATURE_ID/tasks.md)"
        phase_group_text "$n" < "$SPEC_DIR/tasks.md"
        echo
        if [[ -n "$gblock" ]]; then
            printf '%s\n' "$gblock"
            echo
        fi
        if [[ -f "$SPEC_DIR/spec.md" ]]; then
            echo "## Spec (requirements + constraints)"
            cat "$SPEC_DIR/spec.md"
        fi
    } > "$out"
}

# ── Phase task check (#609) ──────────────────────────────────
# wiki-studio cycle 15 (2026-12-16): a phase-4 build session took one of
# the pitch's owner-only cuts on its own reading of the trigger, built a
# one-line doc change and reported the phase done "under cut 2". The
# tests passed (nothing new), the reviewer passed the small diff, and the
# hill chart marked the scope done. A cut is the owner's decision alone:
# the build prompt says so, a session names a task it will not build
# with PHASE_INCOMPLETE_MARKER, and after the phase commit, before any
# review, the driver compares the files the phase changed with the
# File(s) column of its task rows. The owner states a cut in tasks.md:
#   <!-- cut: tasks 19,20,22 (owner, 2026-12-16) -->
# A cut line counts when tasks.md had it when the phase started, or when
# a commit after the phase's build commit added it (the owner's
# recovery); one the build session wrote itself does not.
PHASE_INCOMPLETE_MARKER="AUTO-BUILD-INCOMPLETE:"

tasks_md_at() {  # <ref>: tasks.md as committed at <ref> (nothing when absent)
    git -C "$PROJECT_DIR" show "$1:$SPEC_REL/tasks.md" 2>/dev/null || true
}

phase_group_text() {  # <n>; tasks.md on stdin -> its '## US<n>:' group
    awk -v want="## US$1:" '
        $0 ~ "^## US[0-9]+:" { on = (index($0, want) == 1) }
        on { print }'
}

cut_tasks_in() {  # tasks.md on stdin -> the task numbers of its cut lines (lexical order)
    # The list is numbers and N-M ranges separated by commas or spaces;
    # anything else ends it. A short read is fail-closed: a task it misses
    # stays required, and the refusal names that task's files.
    local item a b
    { grep -oE '<!--[[:space:]]*cut:[[:space:]]*tasks?[[:space:]]+[0-9][0-9, -]*' || true; } \
        | sed -E 's/.*tasks?[[:space:]]+//' | tr ', ' '\n\n' \
        | while IFS= read -r item; do
            if [[ "$item" =~ ^([0-9]+)-([0-9]+)$ ]]; then
                a=$((10#${BASH_REMATCH[1]})); b=$((10#${BASH_REMATCH[2]}))
                (( b - a <= 1000 )) || continue
                while (( a <= b )); do echo "$a"; a=$((a + 1)); done
            elif [[ "$item" =~ ^[0-9]+$ ]]; then
                echo "$((10#$item))"
            fi
        done | sort -u
}

phase_history_base() {  # -> where the feature branch left its base branch (else the run's base)
    local hb="" ref
    for ref in "${BRANCH_BASE:-}" "origin/${BRANCH_BASE:-}"; do
        [[ -n "${BRANCH_BASE:-}" ]] || break
        hb=$(git -C "$PROJECT_DIR" merge-base HEAD "$ref" 2>/dev/null) && [[ -n "$hb" ]] && break
        hb=""
    done
    [[ -n "$hb" ]] || hb=$(state_get '.branch_base_ref // empty' 2>/dev/null)
    printf '%s' "$hb"
}

# prior_ledger_states: the state files of other ledgers beside this one and
# in the archive (.cct/auto-build-archive/<name>, where a finished ledger
# is moved). A session commit whose durable write failed is still recorded
# in the prior run's ledger; a fresh run reads it there so the commit is
# never mistaken for the owner's.
prior_ledger_states() {
    local root="${PROJECT_DIR}/${AUTOBUILD_ROOT:-.cct/auto-build}" f
    for f in "$root"/*/state.json "${root%/*}/auto-build-archive"/*/state.json; do
        [[ -f "$f" ]] || continue
        [[ -n "${STATE:-}" && "$f" == "$STATE" ]] && continue
        printf '%s\n' "$f"
    done
}

is_session_commit() {  # <sha> <subject>: a driver commit, or one made while a session ran
    # Every driver commit's subject has "[auto-build]" (it commits the
    # sessions' work); a commit a session made itself is recorded from HEAD
    # before and after each session in the ledger's session_commits and in
    # the repository's session-commits log, so a fresh ledger on this branch
    # still knows it. When the durable writes failed, the prior run's ledger
    # (live or archived) is the record that still holds it.
    [[ "$2" == *"[auto-build]"* ]] && return 0
    [[ -f "${STATE:-}" ]] && jq -e --arg c "$1" '(.session_commits // []) | index($c) != null' "$STATE" >/dev/null 2>&1 && return 0
    local scl _st
    while IFS= read -r _st; do
        if grep -qF -- "\"$1\"" "$_st" 2>/dev/null \
            && jq -e --arg c "$1" '(.session_commits // []) | index($c) != null' "$_st" >/dev/null 2>&1; then
            return 0
        fi
    done <<< "$(prior_ledger_states)"
    for scl in "$(session_commits_log)" "$(session_commits_fallback)"; do
        [[ -f "$scl" ]] && grep -qxF -- "$1" "$scl" && return 0
    done
    git -C "$PROJECT_DIR" notes --ref=auto-build-session-commits show "$1" >/dev/null 2>&1
}

owner_task_commits() {  # -> oldest first, the owner's commits since the history base that change tasks.md
    local hb c subj
    hb=$(phase_history_base)
    [[ -n "$hb" ]] || return 0
    git -C "$PROJECT_DIR" log --reverse --no-merges --format='%H%x09%s' "$hb..HEAD" -- "$SPEC_REL/tasks.md" 2>/dev/null \
        | while IFS=$'\t' read -r c subj; do
            is_session_commit "$c" "$subj" || echo "$c"
        done
}

phase_cut_tasks() {  # <n> -> the owner-stated cut task numbers that count for phase n
    # Live reading (the build prompt, the task check, the owner's resume):
    # the cut lines tasks.md had where the feature branch left its base,
    # then each owner commit since, oldest first: the cut lines it removed
    # come off, the ones it added go on. Lines in a session's commits (the
    # driver's [auto-build] commits carry the sessions' work) never count,
    # whichever run wrote them. The reviewer and the summary read the set
    # frozen at the check or the resume (accepted_cuts).
    local hb c cuts removed added
    hb=$(phase_history_base)
    cuts=$(tasks_md_at "${hb:-HEAD}" | cut_tasks_in)
    while IFS= read -r c; do
        [[ -n "$c" ]] || continue
        removed=$(git -C "$PROJECT_DIR" show -U0 --format= "$c" -- "$SPEC_REL/tasks.md" 2>/dev/null \
            | { grep -E '^-' || true; } | { grep -vE '^---' || true; } | sed 's/^-//' | cut_tasks_in)
        added=$(git -C "$PROJECT_DIR" show -U0 --format= "$c" -- "$SPEC_REL/tasks.md" 2>/dev/null \
            | { grep -E '^\+' || true; } | { grep -vE '^\+\+\+' || true; } | sed 's/^+//' | cut_tasks_in)
        cuts=$( { comm -23 <(printf '%s\n' "$cuts" | sed '/^$/d' | sort -u) <(printf '%s\n' "$removed" | sed '/^$/d' | sort -u)
                  printf '%s\n' "$added"; } | sed '/^$/d' | sort -u)
    done <<< "$(owner_task_commits)"
    printf '%s\n' "$cuts" | sed '/^$/d' | sort -nu
}

phase_owner_rows() {  # <n> -> "<task><TAB><File(s) cell>": the rows as the owner wrote them
    # The group's rows where the feature branch left its base, overlaid by
    # each owner commit since: a row it added or changed takes its new
    # cell, a row it removed goes. A session's edit to a row never counts;
    # an owner's correction of a path does, on the check and on --resume.
    # An owner commit that deletes tasks.md leaves the rows as they were.
    local n="$1" hb c rows before after
    hb=$(phase_history_base)
    rows=$(tasks_md_at "${hb:-HEAD}" | phase_task_rows "$n")
    while IFS= read -r c; do
        [[ -n "$c" ]] || continue
        before=$(tasks_md_at "$c^" | phase_task_rows "$n")
        after=$(tasks_md_at "$c" | phase_task_rows "$n")
        rows=$(awk -F'\t' '
            FILENAME == ARGV[1] { if ($1 != "") cur[$1] = $2; next }
            FILENAME == ARGV[2] { if ($1 != "") was[$1] = $2; next }
            { if ($1 != "") now[$1] = $2 }
            END {
                for (k in was) if (!(k in now)) delete cur[k]
                for (k in now) if (!(k in was) || was[k] != now[k]) cur[k] = now[k]
                for (k in cur) printf "%s\t%s\n", k, cur[k]
            }' <(printf '%s\n' "$rows") <(printf '%s\n' "$before") <(printf '%s\n' "$after") | sort -n)
    done <<< "$(owner_task_commits)"
    printf '%s\n' "$rows" | sed '/^$/d'
}

phase_accepted_cuts() {  # <n> -> the cut set frozen for phase n ("2, 5"), else the live reading
    if [[ "$(state_get ".phases[\"$1\"] | has(\"accepted_cuts\")" 2>/dev/null)" == "true" ]]; then
        state_get ".phases[\"$1\"].accepted_cuts | map(tostring) | join(\", \")"
        return 0
    fi
    phase_cut_tasks "$1" | paste -sd, - | sed 's/,/, /g'
}

freeze_accepted_cuts() {  # <n>: record the cut set that counts now
    state_set '.phases[$p].accepted_cuts = ($c | split("\n") | map(select(length > 0) | tonumber))' \
        --arg p "$1" --arg c "$(phase_cut_tasks "$1")"
}

phase_task_rows() {  # <n>; tasks.md on stdin -> "<task><TAB><File(s) cell>" per task row
    # Only tables whose header has a File(s) column. The column is counted
    # from the right, so a pipe inside the Task text does not shift it.
    phase_group_text "$1" | awk '
        function trim(s) { gsub(/^[ \t]+|[ \t]+$/, "", s); return s }
        /^## / && !/^## US[0-9]+:/ { exit }
        !/^[ \t]*\|/ { hdr = 0; fcol = 0; next }
        {
            line = $0; gsub(/\\\|/, "", line)
            k = split(line, c, "|")
            if (!hdr) {
                hdr = 1; fcol = 0
                for (i = 2; i < k; i++) if (tolower(trim(c[i])) ~ /^file/) fcol = k - i
                next
            }
            if (trim(line) ~ /^[|: -]+$/) next
            id = trim(c[2])
            if (fcol == 0 || id !~ /^[0-9]+$/ || k - fcol <= 2) next
            print id "\t" trim(c[k - fcol])
        }'
}

task_cell_files() {
    # <cell> -> one entry per line: the backticked path-like tokens, else the
    # comma-separated items. In a backticked cell a token is kept when it
    # contains "/", looks like a file (a dot plus an extension), or is a bare
    # sibling right after a full path in the same list; flags/prose like
    # "`--json`" in a parenthetical are dropped. In an unbackticked cell a
    # trailing parenthetical is stripped from each item. A bare name after a
    # full path is that path's sibling: printed as "<dir>/<name><TAB><name>",
    # and a changed file with that basename anywhere also satisfies it
    # (wiki-studio cycle 16, US4).
    local cell="$1" item dir="" rest before tok bt='`' ntok outside plain_list=0
    local sep_re='^[[:space:],;]*$' name_re='^[A-Za-z0-9_.*?][A-Za-z0-9_.*?+-]*$'
    local file_re='^([^-[:space:]][^[:space:]]*)?\.[A-Za-z0-9][A-Za-z0-9._-]*$'
    if [[ "$cell" == *'`'* ]]; then
        rest="$cell"; dir=""
        ntok=$(grep -oE '`[^`]+`' <<< "$cell" 2>/dev/null | wc -l | tr -d ' ')
        outside=$(printf '%s' "$cell" | sed -E 's/`[^`]*`//g')
        [[ "$outside" =~ $sep_re ]] && plain_list=1
        while [[ "$rest" =~ ^([^$bt]*)${bt}([^$bt]*)${bt}(.*)$ ]]; do
            before="${BASH_REMATCH[1]}"
            tok="${BASH_REMATCH[2]}"
            rest="${BASH_REMATCH[3]}"
            tok=$(printf '%s' "$tok" | sed -E 's/^[[:space:]]+//; s/[[:space:]]+$//; s#^\./##')
            [[ -n "$tok" ]] || continue
            case "$tok" in -|—|–|n/a|N/A|none|None) continue ;; esac
            [[ "$tok" =~ [[:space:]] ]] && continue
            if [[ "$tok" == */* ]]; then
                dir="${tok%/*}"
                printf '%s\n' "$tok"
                continue
            fi
            if [[ "$tok" =~ $file_re ]]; then
                if [[ -n "$dir" ]]; then printf '%s/%s\t%s\n' "$dir" "$tok" "$tok"; else printf '%s\n' "$tok"; fi
                continue
            fi
            if [[ "$tok" =~ $name_re ]] && { [[ "$ntok" -eq 1 ]] || [[ "$plain_list" -eq 1 ]]; }; then
                if [[ -n "$dir" ]]; then printf '%s/%s\t%s\n' "$dir" "$tok" "$tok"; else printf '%s\n' "$tok"; fi
                continue
            fi
            if [[ -n "$dir" ]] && [[ "$before" =~ $sep_re ]] && [[ "$tok" =~ $name_re ]]; then
                printf '%s/%s\t%s\n' "$dir" "$tok" "$tok"
            fi
        done
        return 0
    fi
    while IFS= read -r item; do
        item=$(printf '%s' "$item" | sed -E 's/^[[:space:]]+//; s/[[:space:]]+$//; s#^\./##; s/[[:space:]]*\([^)]*\)$//; s/[[:space:]]+$//; s#^\./##')
        [[ -n "$item" ]] || continue
        case "$item" in -|—|–|n/a|N/A|none|None) continue ;; esac
        [[ "$item" =~ [[:space:]] ]] && continue
        if [[ "$item" == */* ]]; then
            dir="${item%/*}"
            printf '%s\n' "$item"
        elif [[ -n "$dir" ]]; then
            printf '%s/%s\t%s\n' "$dir" "$item" "$item"
        else
            printf '%s\n' "$item"
        fi
    done <<< "$(tr ',' '\n' <<< "$cell")"
}

changed_names() {  # <git diff|show|diff-tree> <its arguments> -> the changed paths as they are, one per line
    # Without -z git quotes a name that has a non-ASCII character, a quote or
    # a backslash, and the quoted name matches no task row.
    local cmd="$1"; shift
    git -C "$PROJECT_DIR" "$cmd" --name-only --no-renames -z "$@" 2>/dev/null | LC_ALL=C tr '\0' '\n'
}

path_touched() {  # <entry> <changed paths, one per line> [basename]: a file, a directory or a glob
    local e="${1%/}" bn="${3:-}" p
    while IFS= read -r p; do
        [[ -n "$p" ]] || continue
        if [[ "$e" == *'*'* ]]; then
            # shellcheck disable=SC2053  # the entry is a glob on purpose
            [[ "$p" == $e ]] && return 0
        elif [[ "$p" == "$e" || "$p" == "$e"/* ]]; then
            return 0
        elif [[ -n "$bn" && "${p##*/}" == "$bn" ]]; then
            return 0
        fi
    done <<< "$2"
    return 1
}

phase_task_gaps() {
    # <n> <base_ref> -> "skip<TAB><why>" when there is nothing to compare,
    # else "gap<TAB><task><TAB><file>" per named file the phase never touched.
    # <base_ref> is the phase's phase_base_ref (HEAD when the phase first
    # started); the comparison runs to HEAD, so the owner's commits after
    # the build commit count. Never pass the build commit as the base.
    # An earlier attempt at the same phase on this branch (a run restarted
    # with --start-phase on a fresh ledger: its build commit is
    # "feat(<id>): phase <n> — ... [auto-build]") counts too: the files it
    # changed are done (wiki-studio cycles 14 and 15), as long as they still
    # differ from the history base at HEAD: an attempt the owner reverted
    # counts for nothing. A third argument leaves the earlier attempts out
    # (issue #629: work committed by hand): "since-base" counts only what
    # changed since <base_ref>; "by-hand"
    # counts of that only the files some commit by hand changed.
    local n="$1" base="$2" only="${3:-}" rows changed cuts id cell f bn any=0 hb c subj live
    rows=$(phase_owner_rows "$n")
    if [[ -z "$rows" ]]; then
        printf 'skip\tthe US%s group of %s has no task table with a File(s) column\n' "$n" "$SPEC_REL/tasks.md"
        return 0
    fi
    changed=$(changed_names diff "$base" HEAD || true)
    if [[ "$only" == "by-hand" ]]; then
        changed=$(LC_ALL=C comm -12 <(printf '%s\n' "$changed" | LC_ALL=C sort -u) <(files_by_hand_since "$base" | LC_ALL=C sort -u))
    fi
    hb=""
    [[ -n "$only" ]] || hb=$(phase_history_base)
    if [[ -n "$hb" ]]; then
        live=$(changed_names diff "$hb" HEAD || true)
        while IFS=$'\t' read -r c subj; do
            [[ "$subj" == "feat($FEATURE_ID): phase $n "*"[auto-build]"* ]] || continue
            while IFS= read -r f; do
                [[ -n "$f" ]] || continue
                grep -qxF -- "$f" <<< "$live" || continue
                # The file must still differ from the tree the earlier
                # attempt started from: a revert to a pre-phase placeholder
                # (which may itself differ from the branch's history base)
                # is not implementation.
                [[ -n "$(git -C "$PROJECT_DIR" diff --name-only --no-renames "$c^" HEAD -- "$f" 2>/dev/null)" ]] \
                    && changed="$changed"$'\n'"$f"
            done < <(changed_names diff "$c^" "$c" || true)
        done < <(git -C "$PROJECT_DIR" log --format='%H%x09%s' "$hb..$base" 2>/dev/null || true)
    fi
    cuts=" $(phase_cut_tasks "$n" | tr '\n' ' ') "
    while IFS=$'\t' read -r id cell; do
        [[ "$cuts" == *" $id "* ]] && continue
        while IFS=$'\t' read -r f bn; do
            [[ -n "$f" ]] || continue
            any=1
            path_touched "$f" "$changed" "$bn" || printf 'gap\t%s\t%s\n' "$id" "${bn:-$f}"
        done <<< "$(task_cell_files "$cell")"
    done <<< "$rows"
    [[ $any -eq 1 ]] || printf 'skip\tno task of the US%s group left after the owner-stated cuts names a file\n' "$n"
    return 0
}

session_incomplete_note() {  # <result-file>... -> the session's first $PHASE_INCOMPLETE_MARKER line
    local f text line
    for f in "$@"; do
        [[ -s "$f" ]] || continue
        text=$(session_final_text "$f")
        line=$(grep -m1 -E "^[[:space:]>*_\`-]*${PHASE_INCOMPLETE_MARKER}" <<< "$text" || true)
        if [[ -n "$line" ]]; then
            printf '%s' "$(sed -E "s/^[[:space:]>*_\`-]*//" <<< "$line" | cut -c1-500)"
            return 0
        fi
        # Only a line that starts with the marker stops the phase (a session
        # quoting or negating it mid-sentence must not end a correct run);
        # one found mid-line is made visible instead.
        if [[ "$text" == *"$PHASE_INCOMPLETE_MARKER"* ]]; then
            echo "[auto-build] note: $f mentions $PHASE_INCOMPLETE_MARKER mid-line only; not read as the session's stop line" >&2
            journal "task_marker_midline" "$f mentions $PHASE_INCOMPLETE_MARKER mid-line only; not read as the session's stop line"
        fi
    done
    return 1
}

phase_task_held() {  # <n>: the task check stopped or flagged phase n, so its scopes are not marked done
    case "$(state_get ".phases[\"$1\"].task_check // empty" 2>/dev/null)" in
        noted|owner_resolved) return 0 ;;
    esac
    return 1
}

phase_task_check() {
    # phase_task_check <n> <base_ref>: once per phase, after the phase
    # commit and before review. Under advisory a gap is recorded, shown to
    # the reviewer and in the summary; under pr, merge and unattended it
    # disposes incomplete_phase (fail-closed).
    local n="$1" base="$2" pd="$LEDGER_DIR/phase-$1" note out gaps list detail
    [[ -z "$(state_get ".phases[\"$n\"].task_check // empty")" ]] || return 0
    freeze_accepted_cuts "$n"
    # A cut line that names no task is read as no cut: say so.
    local unparsed
    unparsed=$(tasks_md_at HEAD | { grep -E '<!--[[:space:]]*cut:' || true; } | while IFS= read -r line; do
        [[ -n "$(cut_tasks_in <<< "$line")" ]] || printf '%s\n' "$line"; done)
    if [[ -n "$unparsed" ]]; then
        echo "[auto-build] phase $n: a cut line in $SPEC_REL/tasks.md names no task and cuts nothing: $(head -1 <<< "$unparsed" | cut -c1-200)" >&2
        journal "cut_line_unparsed" "phase $n: $(head -1 <<< "$unparsed" | cut -c1-200) (write '<!-- cut: tasks N,M (owner, YYYY-MM-DD) -->')"
    fi
    note=$(session_incomplete_note "$pd/build-result-1.json" "$pd/build-result-2.json") || note=""
    out=$(phase_task_gaps "$n" "$base")
    gaps=$(printf '%s\n' "$out" | awk -F'\t' '$1 == "gap" { printf "task %s: %s\n", $2, $3 }')
    if [[ "$out" == skip* ]]; then
        echo "[auto-build] phase $n: task check skipped — ${out#skip$'\t'}" >&2
        journal "task_check_skipped" "phase $n: ${out#skip$'\t'}"
    fi
    if [[ -z "$gaps" && -z "$note" ]]; then
        if [[ "$out" == skip* ]]; then
            state_set '.phases[$p].task_check = "skipped"' --arg p "$n"
        else
            state_set '.phases[$p].task_check = "passed"' --arg p "$n"
            journal "task_check_passed" "phase $n: every file its task rows name was changed"
        fi
        return 0
    fi
    list=$(printf '%s' "$gaps" | paste -sd ';' - | sed 's/;/; /g')
    detail="phase $n does not build its whole task group"
    [[ -n "$note" ]] && detail="$detail; the build session said: $note"
    [[ -n "$gaps" ]] && detail="$detail; files its task rows name that the phase never changed: $list"
    state_set '.phases[$p].task_gaps = {untouched: ($g | split("\n") | map(select(length > 0))), session_note: $s}' \
        --arg p "$n" --arg g "$gaps" --arg s "$note"
    if [[ "$PROFILE" == "advisory" ]]; then
        state_set '.phases[$p].task_check = "noted"' --arg p "$n"
        echo "[auto-build] phase $n: INCOMPLETE — $detail (advisory: the reviewer is told, the hill chart scope is held)" >&2
        journal "task_check_noted" "$detail"
        return 0
    fi
    dispose "incomplete_phase" \
        "$detail. A cut is the owner's decision alone: build the missing tasks and commit, or state the cut in $SPEC_REL/tasks.md with a line '<!-- cut: tasks N,M (owner, YYYY-MM-DD) -->' and commit; then --resume (attended profiles)" \
        "$(jq -n --arg g "$gaps" --arg s "$note" --arg h "$(git -C "$PROJECT_DIR" rev-parse HEAD 2>/dev/null || echo "")" \
            '{untouched: ($g | split("\n") | map(select(length > 0))), session_note: $s, parked_head: $h}')"
}

phase_task_line() {  # <n> -> the summary line for phase n's task check
    case "$(state_get ".phases[\"$1\"].task_check // empty" 2>/dev/null)" in
        passed) echo "Tasks: every file the task rows name was changed." ;;
        skipped) echo "Tasks: not checked (the task rows name no files)." ;;
        noted) echo "Tasks: INCOMPLETE — $(state_get ".phases[\"$1\"].task_gaps | ([.session_note // empty | select(length > 0)] + (.untouched // [])) | join(\"; \")"); the reviewer was told and the hill chart scope is held." ;;
        owner_resolved)
            local said
            said=$(state_get ".phases[\"$1\"].task_gaps.session_note // empty")
            echo "Tasks: stopped as incomplete_phase and resumed by the owner (owner-stated cuts: $(phase_accepted_cuts "$1" | grep . || echo none)${said:+; the build session had said: $said}); the hill chart scope is held." ;;
    esac
}

# ── Work committed by hand (issue #629) ──────────────────────
# A phase stopped before its phase commit, and a person (or another agent)
# who committed the work on the run's branch: the driver knows who
# committed, not who wrote the content, so a commit by hand may hold a
# session's uncommitted work too.

commits_since() {  # <base> <hand|session> [pathspec...] -> oldest first, the commits after <base> that are not a merge
    # "session": the driver's or a session's (is_session_commit).
    local base="$1" want="$2" who c subj
    shift 2
    [[ -n "$base" ]] || return 0
    git -C "$PROJECT_DIR" log --reverse --no-merges --format='%H%x09%s' "$base..HEAD" -- "${@:-.}" 2>/dev/null \
        | while IFS=$'\t' read -r c subj; do
            [[ -n "$c" ]] || continue
            who=hand
            ! is_session_commit "$c" "$subj" || who=session
            [[ "$who" != "$want" ]] || echo "$c"
        done
}

hand_commits_since() {  # <base> -> oldest first, the commits by hand after <base>
    # Changing a path outside the spec directory: a cut line alone is not.
    commits_since "$1" hand . ":(exclude)$SPEC_REL"
}

files_by_hand_since() {  # <base> -> the files that commits neither the driver nor a session made changed after <base>
    # The spec directory included: a task row can name a file there.
    local c
    commits_since "$1" hand | while IFS= read -r c; do
        changed_names show --format= "$c"
    done
}

hand_commit_list() {  # <commits, one per line> -> "abc123def456, 0123456789ab"
    printf '%s\n' "$1" | sed '/^$/d' | cut -c1-12 | paste -sd, - | sed 's/,/, /g'
}

hand_range_merges() {  # <base> -> the merge commits after <base>
    git -C "$PROJECT_DIR" rev-list --merges "$1..HEAD" 2>/dev/null
}

hand_commit_names() {  # <base> <commits> -> " (<list>)"; nothing when a merge lies after <base>, or <base> is not in HEAD's history
    # Either brings in other people's commits: none can be named as made here.
    [[ -n "$(hand_range_merges "$1")" ]] || phase_start_lost "$1" || printf ' (%s)' "$(hand_commit_list "$2")"
}

phase_start_lost() {  # <base>: rc 0 when <base> is not an ancestor of HEAD
    ! git -C "$PROJECT_DIR" merge-base --is-ancestor "$1" HEAD 2>/dev/null
}

lost_start_problem() {  # <base> -> why, and the way on, when phase_start_lost (rc 0), else nothing (rc 1)
    # The phase start is not moved to the new history: the review's range
    # hangs on it. The branch's reflog names its last commit with the phase
    # start in it and no merge between: a merge would stop the run again.
    local base="$1" c old="" found push=""
    phase_start_lost "$base" || return 1
    while IFS= read -r c; do
        git -C "$PROJECT_DIR" merge-base --is-ancestor "$base" "$c" 2>/dev/null || continue
        [[ -z "$(git -C "$PROJECT_DIR" rev-list --merges "$base..$c" 2>/dev/null)" ]] || continue
        old="${c:0:12}"
        break
    done < <(git -C "$PROJECT_DIR" log -g --format=%H "refs/heads/$BRANCH_NAME" -- 2>/dev/null || true)
    found="the branch's last commit that has the phase start, with no merge between"
    if [[ -z "$old" ]]; then
        old="<commit>"
        found="$found, which 'git reflog' shows; ${base:0:12} itself when nothing was committed after it"
    fi
    [[ "${CAN_PUSH:-false}" != "true" ]] \
        || push=" If the rewritten branch is already pushed, force-push the old history yourself before (4): the driver never force-pushes."
    printf '%s' "the phase start ${base:0:12} is not an ancestor of HEAD: $BRANCH_NAME was rebased, amended or reset after the phase started, and the phase's review starts from that commit. To go on, put the old history back: (1) 'git branch <name>' keeps the rewritten branch; (2) 'git checkout -B $BRANCH_NAME $old' ($found); (3) 'git cherry-pick' each commit of this phase that only the rewritten branch has, not its copies of commits the old history already has; (4) --resume (attended profiles). Work amended into a commit whose subject has [auto-build] needs 'git cherry-pick -n' and a commit under your own subject in (3): that subject never counts as by hand.$push"
}

hand_range_problem() {  # <base> -> why <base>..HEAD cannot be the phase's work (rc 0), else nothing (rc 1)
    local base="$1" merges
    ! lost_start_problem "$base" || return 0
    merges=$(hand_range_merges "$base")
    if [[ -n "$merges" ]]; then
        printf 'a merge commit lies between the phase start %s and HEAD (%s), so the phase'"'"'s commits cannot be told from the merged ones' \
            "${base:0:12}" "$(hand_commit_list "$merges")"
        return 0
    fi
    if git -C "$PROJECT_DIR" diff --quiet "$base" HEAD -- . ":(exclude)$SPEC_REL" 2>/dev/null; then
        printf 'the tree outside %s is the same at the phase start %s and at HEAD' "$SPEC_REL" "${base:0:12}"
        return 0
    fi
    return 1
}

gap_lines() {  # phase_task_gaps on stdin -> "task <id>: <file>" per gap
    awk -F'\t' '$1 == "gap" { printf "task %s: %s\n", $2, $3 }'
}

gaps_only_in() {  # <gap lines> <other gap lines> -> those only in the first, on one line
    comm -23 <(printf '%s\n' "$1" | sort -u) <(printf '%s\n' "$2" | sort -u) | sed '/^$/d' | paste -sd ';' - | sed 's/;/; /g'
}

hand_work_gaps() {  # <n> <base> -> why the commits since <base> are not the phase's whole work (rc 0), else nothing (rc 1)
    local out gaps unchanged session_only why=""
    out=$(phase_task_gaps "$1" "$2" by-hand)
    if [[ "$out" == skip* ]]; then
        printf 'whether they are the whole phase cannot be told: %s' "${out#skip$'\t'}"
        return 0
    fi
    gaps=$(gap_lines <<< "$out")
    [[ -n "$gaps" ]] || return 1
    unchanged=$(phase_task_gaps "$1" "$2" since-base | gap_lines)
    session_only=$(gaps_only_in "$gaps" "$unchanged")
    [[ -z "$unchanged" ]] || why="files its task rows name are unchanged since the phase start: $(gaps_only_in "$unchanged" "")"
    [[ -z "$session_only" ]] || why="${why:+$why; }files its task rows name were changed since the phase start only by commits a session made: $session_only"
    printf '%s' "$why"
    return 0
}

# hand_commit_problem <base> <HEAD when the attempt's build session started>:
# why the commits by hand cannot be the commit of a phase whose build session
# left nothing to commit (rc 0, with the way on), else nothing (rc 1).
hand_commit_problem() {
    local base="$1" started="$2" head why
    # First, also when HEAD moved: with the phase start gone, a commit on top
    # of HEAD helps nothing.
    ! lost_start_problem "$base" || return 0
    head=$(git -C "$PROJECT_DIR" rev-parse HEAD 2>/dev/null || true)
    if [[ "$head" != "$started" ]]; then
        printf 'HEAD moved from %s to %s while this attempt ran. Look at what was committed; to change it, commit on top of it. Then --resume: the review covers every commit since the phase start' \
            "${started:0:12}" "${head:0:12}"
        return 0
    fi
    if why=$(hand_range_problem "$base"); then
        printf '%s' "$why"
        [[ "$why" != "a merge commit"* ]] \
            || printf '. Take the merge out of %s (keep the phase'"'"'s own commits), then --resume; when the branch is already pushed (profiles pr and merge), that needs your own force push before --resume, because the driver never force-pushes' "$BRANCH_NAME"
        return 0
    fi
    return 1
}

record_hand_work() {  # <n> <commits by hand, one per line> <how>: HEAD becomes the phase's commit
    local n="$1" hand="$2" how="$3" head own
    head=$(git -C "$PROJECT_DIR" rev-parse HEAD)
    own=$(commits_since "$(state_get ".phases[\"$n\"].phase_base_ref // empty")" session)
    [[ -z "$own" ]] || how="$how; also in it, made by a session or the driver: $(hand_commit_list "$own")"
    state_set '.phases[$p].build_commit = $h
               | .phases[$p].hand_commits = ($hc | split("\n") | map(select(length > 0)))
               | .phases[$p].commits = (((.phases[$p].commits // []) + .phases[$p].hand_commits
                                         | map(select(. != $h))
                                         | reduce .[] as $c ([]; if any(.[]; . == $c) then . else . + [$c] end))
                                        + [$h])' \
        --arg p "$n" --arg h "$head" --arg hc "$hand"
    journal "hand_work_taken" "phase $n: the commits by hand $(printf '%s\n' "$hand" | sed '/^$/d' | paste -sd, - | sed 's/,/, /g') are taken as the phase's work, HEAD $head as its commit; $how"
    echo "[auto-build] phase $n: work committed by hand ($(hand_commit_list "$hand")) taken as the phase's work, HEAD ${head:0:12} as its commit; $how" >&2
}

# resume_hand_work <n> <escalation id> [log of a green run]: on --resume of a
# stop before the phase commit, the work committed by hand is the phase's
# when it is the whole phase and the tests pass (FR-5): HEAD is recorded as
# the phase's commit, so run_phase skips the build session and goes on to the
# task check and a review from the phase start. Otherwise it says why and the
# build session runs as before; failing tests refuse the resume.
resume_hand_work() {
    local n="$1" esc="$2" glog="${3:-}" base hand why note log
    [[ -z "$(state_get ".phases[\"$n\"].build_commit // empty" 2>/dev/null)" ]] || return 0
    base=$(state_get ".phases[\"$n\"].phase_base_ref // empty" 2>/dev/null)
    [[ -n "$base" && "$base" != "null" ]] || return 0
    hand=$(hand_commits_since "$base")
    if [[ -z "$hand" ]]; then
        ! why=$(lost_start_problem "$base") \
            || echo "[auto-build] phase $n: the phase's build session runs again, and the run stops again when it changes nothing: $why" >&2
        return 0
    fi
    if why=$(hand_range_problem "$base") || why=$(hand_work_gaps "$n" "$base"); then
        echo "[auto-build] phase $n: the work committed by hand$(hand_commit_names "$base" "$hand") is not taken as the phase's, so the phase's build session runs again: $why" >&2
        ! phase_start_lost "$base" \
            || echo "[auto-build] phase $n: put the old history back only if the run stops because that session changes nothing; when it builds the rest, the phase is complete on the rewritten branch" >&2
        journal "hand_work_not_taken" "phase $n: $why"
        return 0
    fi
    if [[ -z "$glog" ]]; then
        glog=$(mktemp)
        run_tests "$glog" || refuse_resume "test.command failing on the work committed by hand (log: $glog) — fix, commit, then --resume"
    fi
    note=$(session_incomplete_note "$LEDGER_DIR/phase-$n/build-result-1.json" "$LEDGER_DIR/phase-$n/build-result-2.json") || note=""
    if [[ -n "$note" ]]; then
        # The owner's resume is the decision on what the session said, as
        # when the phase commit exists.
        state_set '.phases[$p].task_check = "owner_resolved"
                   | .phases[$p].task_gaps = ((.phases[$p].task_gaps // {untouched: []}) | .session_note = $s)' \
            --arg p "$n" --arg s "$note"
        freeze_accepted_cuts "$n"
    fi
    mkdir -p "$LEDGER_DIR/phase-$n"
    log=$(unique_sibling "$LEDGER_DIR/phase-$n/test-by-hand-$esc.log")
    cp "$glog" "$log" 2>/dev/null || log="$glog"
    state_set '.phases[$p].test_rc = 0 | .phases[$p].test_log = $log' --arg p "$n" --arg log "$log"
    journal "phase_tests" "phase $n after work committed by hand rc=0 (log: $log)"
    record_hand_work "$n" "$hand" "no build session runs; the review covers every commit since the phase start ${base:0:12}"
}

# ── What a run lands was reviewed (issue #629) ───────────────
# A phase's review starts at the phase start. Two things can lie before it
# that no review covered: an earlier attempt at the same phase (a rerun on a
# fresh ledger), and changes made on the branch after this run's last review.
# The review then starts before them. What changes after the last phase's
# review is reviewed before the run lands, and a completed phase is skipped
# only while the branch still has its commits.

last_done_phase() {  # -> "<phase><TAB><commit>": the completed phase that finished last, and the commit it was reviewed at
    [[ -f "${STATE:-}" ]] || return 0
    jq -r '[.phases // {} | to_entries[] | select(.value.status == "done" and ((.value.last_reviewed_ref // "") != ""))]
           | sort_by([(.value.finished.epoch // 0), (.key | tonumber)]) | last // empty
           | "\(.key)\t\(.value.last_reviewed_ref)"' "$STATE" 2>/dev/null || true
}

reviewed_head() {  # -> the commit the run's last review ended at
    # A ledger from before the field, or a commit this repository does not
    # have (a diff from it would be empty): the last completed phase's.
    local r
    r=$(state_get '.reviewed_head // empty' 2>/dev/null)
    [[ -n "$r" ]] && git -C "$PROJECT_DIR" cat-file -e "$r^{commit}" 2>/dev/null || r=$(last_done_phase | cut -f2)
    printf '%s' "$r"
}

changed_since_review() {  # <reviewed commit> <commit>: rc 0 when the tree outside the spec directory differs, or cannot be compared
    ! git -C "$PROJECT_DIR" diff --quiet "$1" "$2" -- . ":(exclude)$SPEC_REL" 2>/dev/null
}

earlier_attempt_start() {  # <n> <base> -> the parent of the first phase commit, before <base>, of an attempt at phase n that no review record of the phase follows
    local n="$1" base="$2" hb c subj first=""
    hb=$(phase_history_base)
    [[ -n "$hb" ]] || return 0
    while IFS=$'\t' read -r c subj; do
        if [[ "$subj" == "feat($FEATURE_ID): phase $n "*"[auto-build]"* ]]; then
            [[ -n "$first" ]] || first="$c"
        elif [[ "$subj" == "docs($FEATURE_ID): phase $n review artifact [auto-build]"* ]]; then
            first=""
        fi
    done < <(git -C "$PROJECT_DIR" log --reverse --format='%H%x09%s' "$hb..$base" 2>/dev/null || true)
    [[ -z "$first" ]] || git -C "$PROJECT_DIR" rev-parse -q --verify "$first^" 2>/dev/null || true
}

phase_review_start() {  # <n> <base>: records where the phase's review starts, once (.phases[n].review_base_ref)
    local n="$1" base="$2" attempt last start why=""
    [[ -z "$(state_get ".phases[\"$n\"].review_base_ref // empty")" ]] || return 0
    attempt=$(earlier_attempt_start "$n" "$base")
    last=$(reviewed_head)
    [[ -z "$last" ]] || changed_since_review "$last" "$base" || last=""
    start="$base"
    if [[ -n "$attempt" ]]; then
        start="$attempt"
        why="an earlier attempt at this phase is on $BRANCH_NAME before the phase start, and no review record of the phase follows it"
    fi
    if [[ -n "$last" ]] && { [[ -z "$attempt" ]] || git -C "$PROJECT_DIR" merge-base --is-ancestor "$last" "$attempt" 2>/dev/null; }; then
        start="$last"
        why="the tree outside $SPEC_REL changed after the run's last review, at ${last:0:12}, and before this phase started"
    fi
    [[ "$start" != "$base" ]] || why=""
    state_set '.phases[$p].review_base_ref = $r | if $w == "" then . else .phases[$p].review_base_why = $w end' \
        --arg p "$n" --arg r "$start" --arg w "$why"
    [[ -n "$why" ]] || return 0
    journal "review_start_moved" "phase $n: the review starts at $start, before the phase start $base: $why"
    echo "[auto-build] phase $n: the review starts at ${start:0:12}, before the phase start ${base:0:12}: $why" >&2
}

branch_tip_with() {  # <commit> -> the branch's last commit, by its reflog, that has <commit> in its history; else nothing
    local c
    while IFS= read -r c; do
        git -C "$PROJECT_DIR" merge-base --is-ancestor "$1" "$c" 2>/dev/null || continue
        printf '%s' "$c"
        return 0
    done < <(git -C "$PROJECT_DIR" log -g --format=%H "refs/heads/$BRANCH_NAME" -- 2>/dev/null || true)
}

# done_phase_problem: why a phase the ledger has as done cannot be skipped
# (rc 0, with the way on), else nothing (rc 1). Each commit between the
# phase's start and the commit it was reviewed at must be in the history of
# the run's branch, or the branch must have a commit with the same change
# (git cherry: a rebase or a cherry-pick that changes nothing keeps it).
done_phase_problem() {
    local k ref base missing old found tip push=""
    tip="refs/heads/$BRANCH_NAME"
    git -C "$PROJECT_DIR" rev-parse -q --verify "$tip^{commit}" >/dev/null 2>&1 || tip=HEAD
    [[ "${CAN_PUSH:-false}" != "true" ]] \
        || push=" If the branch as it is now is already pushed, force-push the old history yourself before (4): the driver never force-pushes."
    while IFS=$'\t' read -r k ref base; do
        [[ -n "$k" && "$ref" != "-" ]] || continue
        if ! git -C "$PROJECT_DIR" cat-file -e "$ref^{commit}" 2>/dev/null; then
            printf '%s' "phase $k is done in this run's ledger, but this repository does not have ${ref:0:12}, the commit the phase was reviewed at, so the driver cannot tell whether $BRANCH_NAME still has the phase's work. Bring that commit back with a fetch from a repository that has it, then --resume"
            return 0
        fi
        git -C "$PROJECT_DIR" merge-base --is-ancestor "$ref" "$tip" 2>/dev/null && continue
        if [[ "$base" != "-" ]] && git -C "$PROJECT_DIR" cat-file -e "$base^{commit}" 2>/dev/null; then
            missing=$(git -C "$PROJECT_DIR" cherry "$tip" "$ref" "$base" 2>/dev/null | sed -n 's/^+ //p') || missing="$ref"
        else
            missing=$(git -C "$PROJECT_DIR" cherry "$tip" "$ref" 2>/dev/null | sed -n 's/^+ //p') || missing="$ref"
        fi
        [[ -n "$missing" ]] || continue
        old=$(branch_tip_with "$ref")
        found="the branch's last commit that has ${ref:0:12}, where phase $k was reviewed"
        [[ -n "$old" ]] || { old="$ref"; found="where phase $k was reviewed"; }
        printf '%s' "phase $k is done in this run's ledger, but $BRANCH_NAME has neither its commits $(hand_commit_list "$missing") nor commits that make the same changes, as after a reset, or a rebase or an amend that changed them. To go on, put the old history back: (1) 'git branch <name>' keeps the branch as it is now; (2) 'git checkout -B $BRANCH_NAME ${old:0:12}' ($found); (3) 'git cherry-pick' each commit that only the kept branch has and that you still want, not its copies of commits the old history already has; (4) --resume (attended profiles). Work amended into one of the phase's commits needs 'git cherry-pick -n' and a commit of its own in (3).$push"
        return 0
    done < <(jq -r '.phases // {} | to_entries[] | select(.value.status == "done")
                    | [.key, (.value.last_reviewed_ref // (.value.commits // [] | last) // .value.build_commit // "-"), (.value.phase_base_ref // "-")] | @tsv' "$STATE" 2>/dev/null | sort -n)
    return 1
}

# review_since_last_review: before the run lands, what changed outside the
# spec directory since the run's last review gets its own review.
REVIEW_NOTE=""
review_since_last_review() {
    local k last cur dir rec said _lr_rc=0
    last=$(reviewed_head)
    k=$(last_done_phase | cut -f1)
    [[ -n "$last" && -n "$k" ]] || return 0
    cur=$(git -C "$PROJECT_DIR" rev-parse HEAD)
    changed_since_review "$last" "$cur" || return 0
    CURRENT_PHASE="$k"
    dir="$LEDGER_DIR/phase-$k/landing-review-${last:0:12}"
    # A review of this range that ended, but whose entry was not committed
    # (a git failure, a crash), is kept beside the one that runs now.
    [[ ! -d "$dir/review" ]] || mv "$dir/review" "$(unique_sibling "$dir/review-earlier")" \
        || dispose "git_anomaly" "the earlier landing review could not be set aside: ${dir#"$PROJECT_DIR"/}" \
            "$(jq -n --arg h "$cur" '{parked_head: $h}')"
    echo "[auto-build] landing: the tree outside $SPEC_REL changed after the run's last review (${last:0:12}); reviewing ${last:0:12}..${cur:0:12} before the run lands" >&2
    journal "landing_review" "the tree outside $SPEC_REL changed after the run's last review; reviewing $last..$cur before the run lands"
    set_status "in-review"
    REVIEW_NOTE="This review is of what changed on $BRANCH_NAME after the run's last review, not of phase $k: the phase's own work was reviewed before. Any task group given here is context only: do not report a task as not built."
    run_review_loop "$k" "$last" "$dir"
    REVIEW_NOTE=""
    cur=$(git -C "$PROJECT_DIR" rev-parse HEAD)  # the review's own fix commits are in its range
    if [[ "$(jq -r '.bypass // false' "$dir/review/loop-summary.json" 2>/dev/null)" == "true" ]]; then
        said="accepted by a person through /review-decide approve; the reviewer's findings are in ${dir#"$PROJECT_DIR"/}/review"
    else
        rec="$SPEC_DIR/collaboration/build-review-landing-${last:0:12}.md"
        # The directory run_review_loop has the runner write to: the spec
        # directory's build-review.md is an earlier review when that is elsewhere.
        ( cd "$PROJECT_DIR" && cp "${CCT_REVIEW_COLLAB_DIR:-$SPEC_DIR/collaboration}/build-review.md" "$rec" ) \
            || dispose "git_anomaly" "the landing review could not be copied to ${rec#"$PROJECT_DIR"/} — refusing to land without its record" \
                "$(jq -n --arg h "$cur" '{parked_head: $h}')"
        said="reviewed to PASS before the run landed (see ${rec#"$PROJECT_DIR"/})"
    fi
    {
        echo ""
        echo "### Changes after the last phase's review ($(now_iso))"
        echo "What changed on $BRANCH_NAME between ${last:0:12}, the run's last review, and ${cur:0:12} was $said."
    } >> "$SUMMARY_MD"
    driver_commit "docs($FEATURE_ID): landing review artifact [auto-build]" "$SPEC_DIR" || _lr_rc=$?
    if [[ $_lr_rc -ge 2 ]]; then
        dispose "git_anomaly" "the landing review artifact could not be committed (git failure — see stderr above)" \
            "$(jq -n --arg h "$(git -C "$PROJECT_DIR" rev-parse HEAD 2>/dev/null || echo "")" '{parked_head: $h}')"
    fi
    reviewed_head_set
    journal "landing_reviewed" "$last..$cur: $said"
    echo "[auto-build] landing: ${last:0:12}..${cur:0:12} was $said" >&2
}

reviewed_head_set() {  # [<commit>] the run's last review now ends at HEAD
    # With <commit>, only what came after it was reviewed: when the tree
    # changed between the last review and <commit> (a commit by hand at a stop
    # between a phase's review and its end), the last review stays, and the
    # next one starts there.
    local last
    if [[ -n "${1:-}" ]]; then
        last=$(state_get '.reviewed_head // empty' 2>/dev/null)
        [[ -z "$last" ]] || ! changed_since_review "$last" "$1" || return 0
    fi
    state_set '.reviewed_head = $sha' --arg sha "$(git -C "$PROJECT_DIR" rev-parse HEAD)"
}

review_start_note() {  # <n> <review's base> -> a paragraph for the reviewer when the review is not of the phase's own range
    # A recovery review of the phase starts elsewhere and gets none.
    local why
    if [[ -n "${REVIEW_NOTE:-}" ]]; then
        echo "$REVIEW_NOTE"
        return 0
    fi
    why=$(state_get ".phases[\"$1\"] | select(.review_base_ref == \"$2\") | .review_base_why // empty" 2>/dev/null)
    [[ -n "$why" ]] || return 0
    echo "The diff of this review starts before the phase's start, because $why. Review all of it."
}

write_review_context() {  # <n> <review's base> -> path of the phase's review context (nothing when there is no task group, no guidance and no note)
    local n="$1" base group cuts f gblock note
    note=$(review_start_note "$n" "$2")
    base=$(state_get ".phases[\"$n\"].phase_base_ref // empty" 2>/dev/null)
    group=$(tasks_md_at "${base:-HEAD}" | phase_group_text "$n")
    gblock=$(guidance_block "$n" review)
    [[ -n "$group" || -n "$gblock" || -n "$note" ]] || return 0
    f="$LEDGER_DIR/phase-$n/review-context.md"
    mkdir -p "$LEDGER_DIR/phase-$n"
    if [[ -z "$group" ]]; then
        {
            [[ -z "$note" ]] || printf '%s\n' "$note"
            [[ -z "$note" || -z "$gblock" ]] || echo
            [[ -z "$gblock" ]] || printf '%s\n' "$gblock"
        } > "$f" || return 0
        printf '%s' "$f"
        return 0
    fi
    cuts=$(phase_accepted_cuts "$n")
    {
        [[ -z "$note" ]] || printf '%s\n\n' "$note"
        echo "The phase's task group, as $SPEC_REL/tasks.md had it when the phase started:"
        echo
        printf '%s\n' "$group"
        echo
        echo "Owner-stated cuts the driver accepts for this phase: tasks ${cuts:-none}."
        # The rows as the owner's commits give them (the reading the task
        # check uses), where they differ from the table above: an owner's
        # path correction after the phase started.
        local corrections
        corrections=$(awk -F'\t' '
            FILENAME == ARGV[1] { if ($1 != "") was[$1] = $2; next }
            { if ($1 != "") now[$1] = $2 }
            END {
                for (k in now)
                    if (!(k in was)) printf "%s\t- task %s: File(s) %s (a row the owner added)\n", k, k, now[k]
                    else if (was[k] != now[k]) printf "%s\t- task %s: File(s) now %s (the table above has %s)\n", k, k, now[k], was[k]
                for (k in was) if (!(k in now)) printf "%s\t- task %s: removed by the owner\n", k, k
            }' <(tasks_md_at "${base:-HEAD}" | phase_task_rows "$n") <(phase_owner_rows "$n") | sort -n | cut -f2-)
        if [[ -n "$corrections" ]]; then
            echo
            echo "The task rows as the owner's commits now give them differ from the table above; judge the diff against these:"
            printf '%s\n' "$corrections"
        fi
        if [[ "$(state_get ".phases[\"$n\"].task_check // empty")" == "noted" ]]; then
            echo
            echo "The driver's task check found this phase incomplete:"
            state_get ".phases[\"$n\"].task_gaps | ([.session_note // empty | select(length > 0)] + (.untouched // [])) | .[] | \"- \" + ."
        elif [[ "$(state_get ".phases[\"$n\"].task_check // empty")" == "owner_resolved" ]]; then
            local said
            said=$(state_get ".phases[\"$n\"].task_gaps.session_note // empty")
            echo
            echo "The driver's task check stopped this phase; the owner resumed it.${said:+ The build session had said: $said}"
        fi
        if [[ -n "$gblock" ]]; then
            echo
            printf '%s\n' "$gblock"
        fi
    } > "$f" || return 0
    printf '%s' "$f"
}

# ── Tests + fix sessions (FR-7) ──────────────────────────────

run_tests() {
    # run_tests <log-file>; returns test exit code
    local log="$1" rc=0
    if command -v timeout &>/dev/null; then
        ( cd "$PROJECT_DIR" && timeout "$TEST_TIMEOUT" bash -c "$TEST_CMD" ) > "$log" 2>&1 || rc=$?
    else
        ( cd "$PROJECT_DIR" && bash -c "$TEST_CMD" ) > "$log" 2>&1 || rc=$?
    fi
    return $rc
}

# compose_test_fix_prompt <phase> <failing-log> <out-file>: the one prompt of
# a test-fix session, after the build and after a review fix (issue #629).
compose_test_fix_prompt() {
    local n="$1" tlog="$2" out="$3" gblock
    gblock=$(guidance_block "$n" session)
    GUIDANCE_GIVEN=""; [[ -z "$gblock" ]] || GUIDANCE_GIVEN="$n"
    {
        echo "# Auto-build fix session: make the test command pass (phase $n)"
        echo
        echo "Hard rules: no git commit/push; fix only what the failures require."
        spec_files_rule
        echo
        echo "## Failing command"
        echo '```'
        echo "$TEST_CMD"
        echo '```'
        echo "## Output (tail)"
        echo '```'
        tail -100 "$tlog"
        echo '```'
        if [[ -n "$gblock" ]]; then
            echo
            printf '%s\n' "$gblock"
        fi
    } > "$out"
}

# ── Landing test gate (#403) ─────────────────────────────────
# The wiki-studio 0.8.0 run (2026-10-27) landed with phase-4 and phase-5
# test logs ending in "FAIL Required test coverage of 92% not reached"
# and no test-failure event between `testing` and `phase_commit`. Whatever
# the phase loop saw, `landed` was set without test.command passing on
# the head that was pushed. The landing runs test.command once more on
# the final head and refuses to land on a non-zero exit, with the exit
# code in the ledger either way.
landing_test_gate() {
    [[ -n "$TEST_CMD" ]] || return 0
    local log="$LEDGER_DIR/landing-test.log" rc=0
    set_status "testing"
    run_tests "$log" || rc=$?
    state_set '.landing.test_rc = ($rc | tonumber) | .landing.test_log = $log' \
        --arg rc "$rc" --arg log "$log"
    journal "landing_tests" "final head rc=$rc (log: $log)"
    if [[ $rc -ne 0 ]]; then
        # parked_head binds the recovery: the test_failure resume arm
        # reviews any commit past it before resolving, exactly as for a
        # coverage park. Without the key the arm treats this as a legacy
        # pre-review park and a manual "fix" lands with no review.
        dispose "test_failure" \
            "test.command failed on the final head at landing (rc $rc, log: $log) — the run does not land" \
            "$(jq -n --arg log "$log" --arg rc "$rc" \
                  --arg h "$(git -C "$PROJECT_DIR" rev-parse HEAD 2>/dev/null || echo "")" \
                  '{last_log: $log, landing_rc: ($rc | tonumber), parked_head: $h}')"
    fi
}

# ── Per-phase review record (#404) ───────────────────────────
# The runner writes ONE collaboration/build-review.md per feature and
# every phase rewrites it, so the record of a phase accepted on a human
# bypass survived only in commit history (wiki-studio 0.8.1; restored by
# hand after the external reviewer held the PR). Each phase keeps its own
# copy. build-review.md stays as the latest: the stop hook and
# verify_pass_gate read it. The ledger names the copy it wrote
# (.phases[n].review_record).
#
# Was this record of phase <n> written by THIS run? The ledger names it,
# or, for a ledger from before the field, this run committed it after
# its base or has it uncommitted (preflight starts on a clean worktree).
phase_review_record_owned() {
    local n="$1" file="$2" rel base
    rel="${file#"$PROJECT_DIR"/}"
    [[ "$(state_get ".phases[\"$n\"].review_record // empty")" == "$rel" ]] && return 0
    base=$(state_get '.branch_base_ref // empty')
    [[ -n "$base" ]] || return 1
    [[ -n "$(git -C "$PROJECT_DIR" log --format=%H -1 "$base..HEAD" -- "$rel" 2>/dev/null)" ]] && return 0
    [[ -n "$(git -C "$PROJECT_DIR" status --porcelain -- "$rel" 2>/dev/null)" ]]
}

# The two parts that the records of a review a person accepted share.
review_record_front_matter() {  # <phase> <archived review directory>
    local sf="$2/loop-summary.json"
    echo "---"
    echo "feature_id: $FEATURE_ID"
    echo "phase: $1"
    echo "status: $(jq -r 'if .bypass == true then "bypassed" else (.verdict // "unknown") end' "$sf")"
    echo "verdict: $(jq -r '.verdict // "unknown"' "$sf")"
    echo "bypass: $(jq -r '.bypass // false' "$sf")"
    echo "bypass_approved: $(state_get ".phases[\"$1\"].bypass_approved // empty")"
    echo "subject_model: $(jq -r '.subject_model // empty' "$sf")"
    echo "subject_model_status: $(jq -r '.subject_model_status // "unverified"' "$sf")"
    echo "peer_model: $(jq -r '.peer_model // empty' "$sf")"
    echo "peer_model_status: $(jq -r '.peer_model_status // "unverified"' "$sf")"
    echo "independence: $(jq -r '.independence // "unknown"' "$sf")"
    echo "independence_reason: $(jq -r '.independence_reason // empty' "$sf")"
    echo "same_model_exception_reason: $(jq -r '.same_model_exception_reason // empty' "$sf")"
    echo "---"
}
review_record_findings() {  # <findings file, or empty when there is none>
    if [[ -n "$1" ]]; then
        echo "## Findings ($(basename "$1"))"
        echo
        jq -r '.findings[]? | "- [\(.severity)] \(.id): \(.description) (file: \(.file))"' "$1"
    else
        echo "No findings file was written before the breaker tripped."
    fi
}

# review_record_advisory_section <loop-summary.json>
# The advisory panel's section for a review record, on stdout; nothing when
# the summary has no advisory block (#670). Advisory findings are recorded
# separately from the gating findings and never change the gating verdict.
review_record_advisory_section() {
    local sf="$1"
    [[ -f "$sf" ]] || return 0
    jq -e '.advisory != null' "$sf" >/dev/null 2>&1 || return 0
    local revs n
    revs=$(jq -r '[.advisory.reviewers[]? | if type == "object" then (.provider // "?") else tostring end] | join(", ")' "$sf" 2>/dev/null || true)
    n=$(jq -r '[.advisory.findings[]?] | length' "$sf" 2>/dev/null || echo 0)
    echo "## Advisory findings (non-gating)"
    echo
    if [[ "${n:-0}" -eq 0 ]]; then
        echo "Advisory reviewer(s) ${revs:-none}: no findings. Advisory findings do not change the gating verdict."
    else
        echo "Advisory reviewer(s) ${revs:-none}: $n finding(s). Advisory findings do not change the gating verdict."
        echo
        jq -r '.advisory.findings[]? | "- [\(.severity // "advisory")] \(.id // "no-id"): \(.description // "") (file: \(.file // ""); reviewer: \(.reviewer // "?"), specialization: \(.specialization // "general"))"' "$sf"
    fi
}

# compose_recovery_review_record <phase> <review ledger directory> <from> <to>:
# the record of a recovery review a person accepted, on stdout. No
# build-review.md is about it: the runner writes one only on PASS.
compose_recovery_review_record() {
    local n="$1" rdir="$2/review" range="${3:0:12}..${4:0:12}"
    review_record_front_matter "$n" "$rdir"
    echo
    echo "# Review record — what was committed at a stop in phase $n, $range"
    echo
    echo "This review is of what was committed at the stop, not of the phase's own"
    echo "work. It was not reviewed to PASS; it was accepted by a person through"
    echo "/review-decide approve. The review's state is in the run ledger,"
    echo "\`${rdir#"$PROJECT_DIR"/}\`."
    echo
    review_record_findings "$(ls "$rdir"/findings-round-*.json 2>/dev/null | sort -V | tail -1)"
}

archive_phase_review_artifact() {
    # archive_phase_review_artifact <phase> <pass|bypass>
    local n="$1" mode="${2:-pass}" src="$SPEC_DIR/collaboration/build-review.md"
    local dst="$SPEC_DIR/collaboration/build-review-phase-$n.md"
    local rdir="$LEDGER_DIR/phase-$n/review" rec k=1
    mkdir -p "$SPEC_DIR/collaboration" || { journal "phase_review_archive_failed" "phase $n: could not create $SPEC_DIR/collaboration"; return 1; }
    # Written once per run. A later recovery review (coverage or artifact
    # recovery) rewrites build-review.md for the delta it reviewed; the
    # phase's own record stays and the summary line keeps naming it.
    rec=$(state_get ".phases[\"$n\"].review_record // empty")
    [[ -n "$rec" && -e "$PROJECT_DIR/$rec" ]] && dst="$PROJECT_DIR/$rec"
    if [[ -e "$dst" ]] && phase_review_record_owned "$n" "$dst"; then
        state_set '.phases[$p].review_record = $r' --arg p "$n" --arg r "${dst#"$PROJECT_DIR"/}"
        journal "phase_review_record_kept" "phase $n: $(basename "$dst") exists — not overwritten"
        return 0
    fi
    # An earlier run's record of this phase (wiki-studio cycle 15: a
    # second run started mid-plan on a fresh ledger kept run 1's file and
    # its summary named it, #610). Both are kept: this run's review goes
    # to the next free rerun file.
    if [[ -e "$dst" ]]; then
        while [[ -e "$SPEC_DIR/collaboration/build-review-phase-$n-rerun-$k.md" ]]; do k=$((k + 1)); done
        journal "phase_review_rerun" "phase $n: $(basename "$dst") is an earlier run's record — kept; this run's is build-review-phase-$n-rerun-$k.md"
        dst="$SPEC_DIR/collaboration/build-review-phase-$n-rerun-$k.md"
    fi
    if [[ "$mode" == "pass" && -f "$src" ]]; then
        if ! cp "$src" "$dst"; then
            rm -f "$dst" 2>/dev/null
            journal "phase_review_archive_failed" "phase $n: could not copy the review to $dst"
            return 1
        fi
        state_set '.phases[$p].review_record = $r' --arg p "$n" --arg r "${dst#"$PROJECT_DIR"/}"
        return 0
    fi
    # A bypass composes its record from the archived review state, ALWAYS:
    # the runner writes build-review.md only on PASS and nothing removes it
    # between phases, so whatever build-review.md holds at a bypass is an
    # earlier phase's PASS (wiki-studio 0.8.1 phase 2 took phase 1's). The
    # same composition covers a PASS whose runner wrote no artifact.
    if [[ ! -f "$rdir/loop-summary.json" ]]; then
        journal "phase_review_archive_failed" "phase $n: no archived loop-summary.json to compose a review record from"
        return 1
    fi
    local findings adv_section
    findings=$(ls "$rdir"/findings-round-*.json 2>/dev/null | sort | tail -1)
    adv_section=$(review_record_advisory_section "$rdir/loop-summary.json")
    if ! {
        review_record_front_matter "$n" "$rdir"
        echo
        echo "# Review record — phase $n"
        echo
        echo "Composed by auto-build-loop from the archived review state; the"
        echo "runner wrote no build-review.md before the breaker tripped."
        echo
        review_record_findings "$findings"
        if [[ -n "$adv_section" ]]; then
            echo
            printf '%s\n' "$adv_section"
        fi
    } > "$dst"; then
        rm -f "$dst" 2>/dev/null
        journal "phase_review_archive_failed" "phase $n: could not write the composed review record to $dst"
        return 1
    fi
    state_set '.phases[$p].review_record = $r' --arg p "$n" --arg r "${dst#"$PROJECT_DIR"/}"
}

# complete_phase_review_archive <phase>: an archive interrupted after the
# review dir was moved into the ledger (a failed write parked the run) is
# finished here before the phase gate reports the review. An archive that
# already recorded its file is left as it is; with no review summary there
# is nothing pending.
complete_phase_review_archive() {
    local n="$1" rec rdir summary mode
    rdir="$LEDGER_DIR/phase-$n/review"
    rec=$(state_get ".phases[\"$n\"].review_record // empty")
    [[ -n "$rec" && -f "$PROJECT_DIR/$rec" ]] && return 0
    summary="$rdir/loop-summary.json"
    [[ -f "$summary" ]] || return 0
    mode=pass
    if [[ "$(jq -r '.bypass // false' "$summary" 2>/dev/null)" == "true" ]]; then mode=bypass; fi
    archive_phase_review_artifact "$n" "$mode"
}

# The phase's review record, relative to the project: the one the ledger
# names, else (an older ledger) the per-phase file or build-review.md. A
# record the ledger names that is missing is an error (rc 1): never
# resolved back to an older review.
phase_review_record_rel() {
    local n="$1" rec
    rec=$(state_get ".phases[\"$n\"].review_record // empty")
    if [[ -n "$rec" ]]; then
        if [[ -f "$PROJECT_DIR/$rec" ]]; then
            echo "$rec"
        else
            echo "phase $n: the review record '$rec' named by the ledger is missing" >&2
            return 1
        fi
    elif [[ -f "$SPEC_DIR/collaboration/build-review-phase-$n.md" ]]; then
        echo "$SPEC_REL/collaboration/build-review-phase-$n.md"
    else
        echo "$SPEC_REL/collaboration/build-review.md"
    fi
}

review_bypassed() {  # <ledger directory of a review loop>: rc 0 when a person accepted that review
    [[ "$(jq -r '.bypass // false' "$1/review/loop-summary.json" 2>/dev/null)" == "true" ]]
}

# What the summary and the PR body say about a phase's review. A phase
# whose archived loop-summary.json carries bypass=true was NOT reviewed
# to PASS; it was accepted by a human, and the line says so. The ledger's
# bypass_approved does not tell: an approval of a later review filed under
# the phase (a recovery's, or the one before landing) sets it too.
phase_review_line() {
    local n="$1"
    local artifact earlier=""
    artifact=$(phase_review_record_rel "$n") || return 1
    # A rerun record says where the earlier run's review of the phase is.
    [[ "$artifact" == *"/build-review-phase-$n-rerun-"* ]] \
        && earlier="; an earlier run's review of this phase is kept in $SPEC_REL/collaboration/build-review-phase-$n.md"
    if review_bypassed "$LEDGER_DIR/phase-$n"; then
        local esc when
        esc=$(state_get ".phases[\"$n\"].bypass_approved // empty")
        when=$(jq -r '.resolved_at // empty' "$LEDGER_DIR/escalations/${esc:-none}.json" 2>/dev/null)
        echo "Review: bypassed — human approval via /review-decide approve (escalation ${esc:-unknown}${when:+, resolved $when}); the reviewer's findings are in $artifact$earlier."
        return 0
    fi
    echo "Review: PASS (see $artifact$earlier)."
}

# ── Driver-owned commits (FR-8) ──────────────────────────────

# Sets COMMIT_SHA global; returns 1 on empty diff. Not command substitution
# so the master/main refusal can park the whole driver.
driver_commit() {
    # driver_commit <message> [path…]
    # rc 0: committed. rc 1: nothing to commit (an explicit no-diff — the
    # only failure a caller may tolerate silently). rc 2: a git operation
    # FAILED — previously indistinguishable from rc 1, so a failed commit
    # could "return success" off the trailing rev-parse and leave the tree
    # dirty behind a caller that believed it committed.
    #
    # With paths, ONLY those paths are staged. Artifact commits (the
    # review artifact, the summary, the termination record) pass the
    # spec directory: run 6 (2026-09-12) terminated during a fix session
    # and the "terminated_policy artifacts" commit, staging everything,
    # published 185 lines of the session's unfinished edits. A build or
    # fix commit passes no paths and stages the session's work as before.
    local msg="$1" cur
    shift
    COMMIT_SHA=""
    cur=$(git -C "$PROJECT_DIR" rev-parse --abbrev-ref HEAD)
    if [[ "$cur" == "master" || "$cur" == "main" ]]; then
        # Under TERMINATING dispose returns instead of exiting — the
        # return below keeps the refusal effective in that path too.
        dispose "git_anomaly" "refusing to commit on '$cur'" "null"
        return 2
    fi
    if [[ $# -gt 0 ]]; then
        # Scoped to the paths at every step — the add, the no-diff check
        # AND the commit itself. A plain `git commit` commits the whole
        # index, so anything a session had already staged outside the
        # paths would ride along (review of PR #341); `git commit -- paths`
        # commits only those paths and leaves other staged changes staged.
        local _p _rel _existing=()
        for _p in "$@"; do
            _rel="${_p#"$PROJECT_DIR"/}"; _rel="${_rel#./}"
            case "$_rel" in
                .cct|.cct/*) continue ;;
            esac
            [[ -e "$_p" ]] && _existing+=("$_p")
        done
        [[ ${#_existing[@]} -gt 0 ]] || return 1
        if ! git -C "$PROJECT_DIR" add -- "${_existing[@]}"; then
            echo "[auto-build] ERROR: git add failed — tree left as-is" >&2
            return 2
        fi
        if git -C "$PROJECT_DIR" diff --cached --quiet -- "${_existing[@]}"; then
            return 1
        fi
        if ! git -C "$PROJECT_DIR" commit -q -m "$msg" -- "${_existing[@]}"; then
            echo "[auto-build] ERROR: git commit failed — tree left staged" >&2
            return 2
        fi
        COMMIT_SHA=$(git -C "$PROJECT_DIR" rev-parse HEAD)
        return 0
    fi
    if ! git -C "$PROJECT_DIR" add -A; then
        echo "[auto-build] ERROR: git add failed — tree left as-is" >&2
        return 2
    fi
    # The driver's own ledger under .cct/ is never part of a build or fix
    # commit (issue #666), ignored or not; the project-local fallback
    # session-commits log sits there too (it can sit outside what .gitignore
    # covers).
    if ! git -C "$PROJECT_DIR" reset -q -- .cct/; then
        echo "[auto-build] ERROR: could not unstage .cct/ — tree left staged" >&2
        return 2
    fi
    if git -C "$PROJECT_DIR" diff --cached --quiet; then
        return 1
    fi
    if ! git -C "$PROJECT_DIR" commit -q -m "$msg"; then
        echo "[auto-build] ERROR: git commit failed — tree left staged" >&2
        return 2
    fi
    COMMIT_SHA=$(git -C "$PROJECT_DIR" rev-parse HEAD)
    return 0
}

# ── Branch push (FR-2, pr/merge only) ────────────────────────

push_way_on() {  # <remote>/<branch> -> the way on when it holds commits HEAD does not have, else nothing
    # The remote-tracking ref, as the last push or fetch left it: a rejected
    # push does not move it, so the owner fetches before looking. Its commits
    # may be the branch's history before a rewrite or someone else's work.
    git -C "$PROJECT_DIR" rev-parse -q --verify "refs/remotes/$1" >/dev/null 2>&1 || return 0
    ! git -C "$PROJECT_DIR" merge-base --is-ancestor "refs/remotes/$1" HEAD 2>/dev/null || return 0
    printf '%s' ": $1 has commits that $BRANCH_NAME does not. Either $BRANCH_NAME was rewritten (rebased, amended or reset) after it was pushed, or someone else pushed. See what the remote has now: 'git fetch $BRANCH_REMOTE', then 'git log $BRANCH_NAME..$1'. Check that $BRANCH_NAME has every phase this run completed: an older history of it may not. When it does, and nothing the remote has is still needed, force-push $BRANCH_NAME yourself, with a lease so that a newer push is not overwritten (the driver never force-pushes), then --resume (attended profiles)"
}

# Plain push only — the driver never force-pushes (no force or lease flags
# anywhere). Hard-refuses to push the base branch or master/main. In normal
# flow a refusal or push failure is fatal; WIP-push-on-escalation passes
# mode=soft to get a return code instead of aborting the park.
push_branch() {
    # push_branch [soft]; mode=soft returns non-zero instead of exiting/parking
    local mode="${1:-hard}"
    local branch="$BRANCH_NAME"
    if [[ "$branch" == "master" || "$branch" == "main" || "$branch" == "$BRANCH_BASE" ]]; then
        if [[ "$mode" == "soft" ]]; then
            echo "[auto-build] refusing WIP-push: '$branch' is master/main or the base branch" >&2
            return 1
        fi
        echo "Error: refusing to push '$branch' (master/main or the base branch)." >&2
        exit 1
    fi
    if git -C "$PROJECT_DIR" push -u "$BRANCH_REMOTE" "$branch" >/dev/null 2>&1; then
        journal "pushed" "$BRANCH_REMOTE/$branch"
        return 0
    fi
    if [[ "$mode" == "soft" ]]; then
        journal "wip_push_failed" "$BRANCH_REMOTE/$branch"
        return 1
    fi
    dispose "git_anomaly" "git push to $BRANCH_REMOTE/$branch failed$(push_way_on "$BRANCH_REMOTE/$branch")" "null"
    return 1
}

# ── Review integration (FR-9..FR-12) ─────────────────────────

init_review_state() {
    # init_review_state <phase-base-ref> <phase-num>
    # The state names the run it belongs to (the ledger's attempt_id),
    # the phase and the phase base, so a later run can tell its own
    # parked review from a leftover (see review_state_is_ours).
    local base_ref="$1" phase_num="${2:-0}" attempt smodel sstatus exreason
    attempt=$(jq -r '.attempt_id // empty' "$STATE" 2>/dev/null || true)
    backfill_phase_builder_model "$phase_num"
    smodel=$(state_get ".phases[\"$phase_num\"].builder_model // empty" 2>/dev/null || true)
    sstatus=$(state_get ".phases[\"$phase_num\"].builder_model_status // \"unverified\"" 2>/dev/null || echo unverified)
    exreason=$(jq -r '.review.allow_same_model.reason // empty' "$CONFIG_SNAPSHOT" 2>/dev/null || true)
    exreason=$(printf '%s' "$exreason" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')
    mkdir -p "$PROJECT_DIR/.cct/review"
    jq -n \
        --arg fid "$FEATURE_ID" --arg peer "$GATING_REVIEWER" --arg tref "$BRANCH_NAME" \
        --arg scope "$GATING_SCOPE" --arg spec "$GATING_SPECIALIZATION" \
        --arg subj "$SUBJECT_PROVIDER" --argjson start "$(now_epoch)" \
        --arg attempt "$attempt" --argjson pn "$phase_num" --arg pb "$base_ref" \
        --arg sm "$smodel" --arg sst "$sstatus" --arg ex "$exreason" \
        '{current_round: 0, attempt: 1, loop_start: $start, feature_id: $fid,
          phase: "build", subject_provider: $subj, peer_provider: $peer,
          subject_model: (if $sm == "" then null else $sm end), subject_model_status: $sst,
          same_model_exception_reason: (if $ex == "" then null else $ex end), round_models: {},
          review_scope: $scope, review_specialization: $spec,
          target_ref: $tref, last_verdict: null, findings: {},
          run_attempt: $attempt, phase_num: $pn, phase_base: $pb}' \
        > "$PROJECT_DIR/.cct/review/state.json"
}

review_state_is_ours() {
    # review_state_is_ours <state-file> <phase-num> <phase-base-ref>
    # True only when the state was written by THIS ledger attempt for
    # THIS phase on THIS base. Run 2 of #190 (2026-09-09) inherited run
    # 1's state because the guard was "does the file exist": the
    # runner's breaker measured its wall clock from the old loop_start
    # and tripped before any reviewer was called. A state without a
    # run_attempt (pre-fix driver) is a leftover too.
    local file="$1" phase_num="$2" base_ref="$3" mine
    mine=$(jq -r '.attempt_id // empty' "$STATE" 2>/dev/null || true)
    [[ -n "$mine" ]] || return 1
    jq -e --arg fid "$FEATURE_ID" --arg tref "$BRANCH_NAME" --arg attempt "$mine" \
        --argjson pn "$phase_num" --arg pb "$base_ref" \
        '.feature_id == $fid and .target_ref == $tref and .run_attempt == $attempt
         and .phase_num == $pn and .phase_base == $pb' "$file" >/dev/null 2>&1
}

compose_fix_prompt() {
    # compose_fix_prompt <findings-file> <round> <out-file> [advisory-findings-file] [phase]
    local findings="$1" round="$2" out="$3" advisory="${4:-}" phase="${5:-}" gblock=""
    GUIDANCE_GIVEN=""
    [[ -z "$phase" ]] || gblock=$(guidance_block "$phase" session)
    [[ -z "$gblock" ]] || GUIDANCE_GIVEN="$phase"
    # Fail closed: an unparseable findings artifact must refuse the fix session,
    # never fall back to the raw file — that would resend the very transcript
    # this strip exists to keep off the prompt.
    local trimmed
    trimmed=$(jq 'del(.raw_output)' "$findings") || return 1
    {
        echo "# Auto-build fix session: address review round $round findings"
        echo
        echo "You are fixing peer-review findings inside an unattended build loop."
        echo
        echo "## Hard rules"
        echo "- Do NOT run git commit or push; the driver commits."
        echo "- Fix every 'blocking' finding, or mark a disposition below."
        echo "- Write .cct/review/resolution-round-$round.json listing each finding id"
        echo "  with a disposition: fixed | disputed | deferred | not-applicable and a"
        echo "  short rationale. Leave commit_ref fields empty — the driver fills them."
        echo "- A finding with test_claim.disputed = true names a test the runner RAN;"
        echo "  it passed (exit 0; see test_claim.command). It does not block. Do not"
        echo "  change code to satisfy it — dispose it 'disputed' citing that run,"
        echo "  unless you find a real defect behind the claim."
        echo "- test_claim.outcome = inconclusive means the runner could NOT check the"
        echo "  claim (see output_tail). It is no evidence that the test fails: run the"
        echo "  test yourself, as the project runs it, before you change code for it."
        spec_files_rule review-fix
        echo "- The driver runs the project's test command after this session. A change to"
        echo "  the tests must also update every place the project pins their number or"
        echo "  lists them."
        echo
        echo "## Findings (JSON)"
        # raw_output — the reviewer's full transcript, routinely >1MB — is already
        # stripped above; the fixer needs only the structured findings (a few KB).
        printf '%s\n' "$trimmed"
        if [[ -n "$advisory" && -f "$advisory" ]] \
           && [[ "$(jq 'length' "$advisory" 2>/dev/null || echo 0)" -gt 0 ]]; then
            echo
            echo "## Advisory findings (non-gating panel reviewers)"
            echo "Address these where reasonable — they DO NOT block PASS. Each is tagged"
            echo "with its reviewer and specialization."
            cat "$advisory"
        fi
        if [[ -n "$gblock" ]]; then
            echo
            printf '%s\n' "$gblock"
        fi
    } > "$out"
}

# fix_dispositions_without_change <findings-file> <resolution-file>
# A review-fix session that changed nothing is still a completed session
# when its resolution file disposes of every blocking finding of the round
# as disputed, deferred or not-applicable, and calls none fixed (a fixed
# finding with no change is a false claim). Prints the reason either way;
# 0 when the next round may review the same head with these dispositions.
fix_dispositions_without_change() {
    local findings="$1" resolution="$2" verdict
    if [[ ! -f "$resolution" ]]; then
        echo "no dispositions written to ${resolution#"$PROJECT_DIR"/}"
        return 1
    fi
    if ! verdict=$(jq -r --slurpfile f "$findings" '
            [(.resolutions // .dispositions // [])[]? | {id: ((.finding_id // .id // "") | tostring),
                                                         d: ((.disposition // "") | tostring | ascii_downcase)}] as $r
            | [$f[0].findings[]? | select(.severity == "blocking") | (.id | tostring)] as $blocking
            | [$r[] | select(.d == "fixed") | .id] as $fixed
            | [$blocking[] as $b | select([$r[] | select(.id == $b and (.d == "disputed" or .d == "deferred" or .d == "not-applicable"))] | length == 0) | $b] as $open
            | if ($r | length) == 0 then "no dispositions in the resolution file"
              elif ($fixed | length) > 0 then "the dispositions call \($fixed | join(", ")) fixed, but nothing changed"
              elif ($open | length) > 0 then "no disputed, deferred or not-applicable disposition for blocking finding(s) \($open | join(", "))"
              else "ok:" + ([$r[].d] | group_by(.) | map("\(length) \(.[0])") | join(", ")) end' \
            "$resolution" 2>/dev/null); then
        echo "the resolution file ${resolution#"$PROJECT_DIR"/} is not readable JSON"
        return 1
    fi
    if [[ "$verdict" == ok:* ]]; then
        echo "${verdict#ok:}"
        return 0
    fi
    echo "$verdict"
    return 1
}

# run_advisory_pass <phase-num> <base_ref> <round> <phase_dir> <out-advisory-json>
# Runs each healthy advisory (non-gating) reviewer against the phase diff in an
# ISOLATED review dir (CCT_REVIEW_DIR/COLLAB_DIR overrides) so the canonical
# .cct/review/ gating state is never touched. Writes a combined, tagged
# findings array to <out-advisory-json> and archives each run under
# phase-N/review-advisory/<provider>/. Verdicts are ignored (advisory only).
run_advisory_pass() {
    local n="$1" base_ref="$2" round="$3" phase_dir="$4" out="$5"
    echo '[]' > "$out"
    [[ -z "$ADVISORY_REVIEWERS" ]] && return 0
    local _prov _scope _spec
    while IFS=$'\t' read -r _prov _scope _spec; do
        [[ -z "$_prov" ]] && continue
        local scratch="$PROJECT_DIR/.cct/review-advisory/$_prov"
        rm -rf "$scratch"; mkdir -p "$scratch/collab"
        backfill_phase_builder_model "$n"
        local _asm _asst _aex
        _asm=$(state_get ".phases[\"$n\"].builder_model // empty" 2>/dev/null || true)
        _asst=$(state_get ".phases[\"$n\"].builder_model_status // \"unverified\"" 2>/dev/null || echo unverified)
        _aex=$(jq -r '.review.allow_same_model.reason // empty' "$CONFIG_SNAPSHOT" 2>/dev/null || true)
        _aex=$(printf '%s' "$_aex" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')
        jq -n --arg fid "$FEATURE_ID" --arg peer "$_prov" --arg scope "$_scope" \
            --arg spec "$_spec" --arg tref "$BRANCH_NAME" --arg subj "$SUBJECT_PROVIDER" --argjson start "$(now_epoch)" \
            --argjson pn "$n" --arg sm "$_asm" --arg sst "$_asst" --arg ex "$_aex" \
            '{current_round: 0, attempt: 1, loop_start: $start, feature_id: $fid,
              phase: "build", subject_provider: $subj, peer_provider: $peer,
              phase_num: $pn, run_attempt: 1,
              subject_model: (if $sm=="" then null else $sm end), subject_model_status: $sst,
              same_model_exception_reason: (if $ex=="" then null else $ex end), round_models: {},
              review_scope: $scope, review_specialization: $spec,
              target_ref: $tref, last_verdict: null, findings: {}}' \
            > "$scratch/state.json"
        # CCT_REVIEW_ADVISORY: no round-time fallback for a lens (#190 D1)
        # — this pass debits ONE invocation and files findings under $_prov.
        local _arc_rc=0
        ( cd "$PROJECT_DIR" && CCT_REVIEW_DIR="$scratch" CCT_REVIEW_COLLAB_DIR="$scratch/collab" \
            CCT_REVIEW_BASE_REF="$base_ref" CCT_REVIEW_MAX_ROUNDS=1 CCT_REVIEW_ADVISORY=true \
            CCT_REVIEW_DIFF_MAX_LINES="$REVIEW_DIFF_MAX_LINES" \
            CCT_REVIEW_PHASE_CONTEXT="$(write_review_context "$n" "$base_ref")" \
            bash "$SCRIPT_DIR/review-round-runner.sh" "$PROJECT_DIR" ) >/dev/null 2>&1 || _arc_rc=$?
        local frf
        frf=$(ls "$scratch"/findings-round-*.json 2>/dev/null | sort -V | tail -1)
        # An independence refusal before any invocation debited nothing.
        if [[ "$_arc_rc" -eq 6 && -z "$frf" ]]; then
            journal "advisory_independence_refused" "$_prov ($_spec) phase $n round $round: no invocation ran"
            rm -rf "$scratch"
            continue
        fi
        # Each advisory pass is one reviewer invocation in a fresh scratch
        # dir; debit it (measured or estimated) like a gating round (FR-7).
        if ! debit_review_costs "$frf" "advisory review $_prov phase $n round $round"; then
            dispose "cost_accounting_failed" "an advisory review's cost could not be recorded in the ledger ($_prov phase $n round $round) — refusing to continue with caps that cannot be enforced" "null"
            return 1
        fi
        if [[ -n "$frf" && -f "$frf" ]]; then
            local tagged tmp
            tagged=$(jq --arg prov "$_prov" --arg spec "$_spec" \
                '[(.findings // [])[] | . + {advisory: true, reviewer: $prov, specialization: $spec}]' "$frf" 2>/dev/null || echo '[]')
            tmp=$(mktemp)
            jq --argjson add "$tagged" '. + $add' "$out" > "$tmp" && mv "$tmp" "$out"
        fi
        mkdir -p "$phase_dir/review-advisory"
        rm -rf "$phase_dir/review-advisory/$_prov"
        mv "$scratch" "$phase_dir/review-advisory/$_prov" 2>/dev/null || true
        journal "advisory_reviewed" "$_prov ($_spec) phase $n round $round"
    done <<< "$ADVISORY_REVIEWERS"
    return 0
}

# advisory_hold_review_artifact / advisory_restore_review_artifact
# On a PASS (#670) the gating runner has already written the untracked
# build-review.md. The advisory runner refuses a dirty worktree, so the
# driver holds that artifact inside the ignored .cct/ area while the
# advisory panel runs, and restores it afterwards (or on any stop, from
# dispose()/exit_cleanup). The advisory reviewer therefore sees the same
# clean tree the gating runner did and no gating artifact.
ADVISORY_HELD_ARTIFACT=""
ADVISORY_HOLD_PATH=""
advisory_hold_review_artifact() {
    local src="$SPEC_DIR/collaboration/build-review.md"
    [[ -f "$src" ]] || return 0
    mkdir -p "$PROJECT_DIR/.cct/review-advisory" || return 1
    local hold="$PROJECT_DIR/.cct/review-advisory/.held-build-review.md"
    mv "$src" "$hold" || return 1
    ADVISORY_HELD_ARTIFACT="$src"
    ADVISORY_HOLD_PATH="$hold"
    return 0
}
advisory_restore_review_artifact() {
    [[ -n "${ADVISORY_HELD_ARTIFACT:-}" ]] || return 0
    if [[ -f "$ADVISORY_HOLD_PATH" ]]; then
        mkdir -p "$(dirname "$ADVISORY_HELD_ARTIFACT")" 2>/dev/null || true
        mv "$ADVISORY_HOLD_PATH" "$ADVISORY_HELD_ARTIFACT" 2>/dev/null || true
    fi
    ADVISORY_HELD_ARTIFACT=""
    ADVISORY_HOLD_PATH=""
    return 0
}

# record_pass_advisory <phase> <round> <advisory-findings-json>
# On a gating PASS (#670): record the advisory panel's findings in the review
# summary under its own `advisory` block — separate from the gating findings,
# verdict and state — and append the advisory section to the PASS review
# artifact. The gating verdict is never changed by advisory findings.
record_pass_advisory() {
    local n="$1" round="$2" advf="$3"
    local summary="$PROJECT_DIR/.cct/review/loop-summary.json"
    [[ -f "$summary" ]] || return 1
    local revs af tmp
    revs=$(printf '%s\n' "$ADVISORY_REVIEWERS" | jq -R -s '
        split("\n") | map(select(length > 0) | split("\t")
            | {provider: .[0], scope: (.[1] // "both"), specialization: (.[2] // "general")})') || return 1
    af=$(jq -c 'if type == "array" then . else [] end' "$advf" 2>/dev/null) || af='[]'
    tmp=$(mktemp) || return 1
    if ! jq --argjson revs "$revs" --argjson af "$af" --argjson round "$round" \
            '.advisory = {round: $round, reviewers: $revs, findings: $af}' "$summary" > "$tmp" \
        || ! mv "$tmp" "$summary"; then
        rm -f "$tmp"
        return 1
    fi
    local section
    section=$(review_record_advisory_section "$summary")
    if [[ -n "$section" && -f "$SPEC_DIR/collaboration/build-review.md" ]]; then
        printf '\n%s\n' "$section" >> "$SPEC_DIR/collaboration/build-review.md" || return 1
    fi
    return 0
}

verify_pass_gate() {
    # FR-11: independent driver verification after runner exit 0.
    local summary="$PROJECT_DIR/.cct/review/loop-summary.json"
    [[ -f "$summary" ]] || dispose "review_breaker" "runner exited 0 but loop-summary.json is missing" "null"
    local verdict bypass blocking artifact
    verdict=$(jq -r '.verdict // empty' "$summary")
    bypass=$(jq -r '.bypass // false' "$summary")
    if [[ "$verdict" != "PASS" || "$bypass" == "true" ]]; then
        dispose "review_breaker" "hard gate: verdict='$verdict' bypass='$bypass' (expected PASS without bypass)" "null"
    fi
    artifact="$SPEC_DIR/collaboration/build-review.md"
    if [[ -f "$artifact" ]]; then
        blocking=$(sed -n '/^---$/,/^---$/p' "$artifact" | grep '^blocking_findings_open:' | sed 's/^blocking_findings_open: *//')
        if [[ -n "$blocking" && "$blocking" != "0" ]]; then
            dispose "review_breaker" "hard gate: blocking_findings_open=$blocking in build-review.md" "null"
        fi
    fi
}

# review_rounds_json: for each round of the live review loop, its blocking
# findings, how many are new and how many repeated (issue #629). A finding is
# repeated when an earlier round had a finding with the same file, category
# and location: the runner's repeat key (compute_repeat_key), compared here
# from the findings files, because state.json keeps one key per finding id
# (its wording) and a later round's place overwrites an earlier one's. Prints
# a JSON list, or null when the state, a round's findings file or a finding's
# repeat key is missing or unreadable, or a findings file is not exactly one
# JSON object: an empty file would vanish from the rounds read below and
# renumber the ones after it.
# Read only: it never decides a stop.
review_rounds_json() {
    local rd="$PROJECT_DIR/.cct/review" max f k out files=()
    [[ -f "$rd/state.json" ]] || { echo null; return 0; }
    max=$(jq -r '.current_round // 0' "$rd/state.json" 2>/dev/null) || max=""
    [[ "$max" =~ ^[0-9]+$ ]] || { echo null; return 0; }
    for f in "$rd"/findings-round-*.json; do
        [[ -e "$f" ]] || continue
        k=${f##*/findings-round-}; k=${k%.json}
        if [[ "$k" =~ ^[0-9]+$ ]] && (( k > max )); then max=$k; fi
    done
    for ((k = 1; k <= max; k++)); do
        jq -e -s 'length == 1 and (.[0] | type) == "object"' "$rd/findings-round-$k.json" >/dev/null 2>&1 \
            || { echo null; return 0; }
        files+=("$rd/findings-round-$k.json")
    done
    [[ ${#files[@]} -gt 0 ]] || { echo '[]'; return 0; }
    out=$(jq -c -n --slurpfile st "$rd/state.json" '
        def place: [.file // "", .category // "", (.line_hint // "" | ascii_downcase | gsub(" +"; " "))];
        ($st[0].findings // {}) as $acc
        | [inputs] as $files
        | if ($files | all(((.findings // []) | type) == "array")) | not then null
          else (reduce range(0; $files | length) as $i ({seen: [], out: [], bad: false};
                . as $s
                | ($files[$i].findings // []) as $fs
                | ($fs | map(place)) as $ks
                | if ($fs | any(($acc[(.id // "" | tostring)].repeat_key? // null) == null)) then .bad = true
                  else ([range(0; $fs | length) | select($fs[.].severity == "blocking") | $ks[.]]) as $bk
                  | .out += [{round: ($i + 1), blocking: ($bk | length),
                              new: ([$bk[] | . as $k | select(any($s.seen[]; . == $k) | not)] | length),
                              repeated: ([$bk[] | . as $k | select(any($s.seen[]; . == $k))] | length)}]
                  | .seen += $ks
                  end)
               | if .bad then null else .out end)
          end' "${files[@]}" 2>/dev/null) || out=""
    printf '%s\n' "${out:-null}"
}

# review_rounds_clause <review-rounds-json>: the clause the stop's detail
# carries, so the terminal line, the run report and the notification show it.
review_rounds_clause() {
    local rr="$1"
    if [[ "$rr" == "null" || -z "$rr" ]]; then
        echo "; the new and repeated blocking findings of each round could not be computed (the review state, a findings file or a finding's repeat key is missing or unreadable)"
    elif [[ "$(jq 'length' <<< "$rr" 2>/dev/null)" == "0" ]]; then
        echo "; no review round has a findings file"
    else
        jq -r '"; blocking findings by round: " + (map("round \(.round): \(.blocking) (\(.new) new, \(.repeated) repeated)") | join("; "))' <<< "$rr"
    fi
}

# review_diff_line_count <base_ref>: lines in the diff the review runner
# counts (`git diff <base> | wc -l`), or empty when git cannot produce it
# (issue #669).
review_diff_line_count() {
    local base="$1" n
    n=$(set -o pipefail; git -C "$PROJECT_DIR" diff "$base" 2>/dev/null | wc -l | tr -d ' ') || return 1
    [[ "$n" =~ ^[0-9]+$ ]] || return 1
    printf '%s' "$n"
}

run_review_loop() {
    # run_review_loop <phase-num> <phase-base-ref> <phase-dir>
    local n="$1" base_ref="$2" phase_dir="$3"

    # Human-approved bypass (FR-5): accepted once, only for the phase whose
    # parked escalation was approved via /review-decide. Any other bypass
    # (different phase, stale approval, hand-written summary) still parks.
    local summary="$PROJECT_DIR/.cct/review/loop-summary.json"
    if [[ -f "$summary" ]]; then
        local byp appr verdict
        byp=$(jq -r '.bypass // false' "$summary")
        verdict=$(jq -r '.verdict // empty' "$summary")
        appr=$(state_get ".phases[\"$n\"].bypass_approved // empty")
        if [[ "$byp" == "true" ]]; then
            if [[ -n "$appr" && "$appr" != "null" ]]; then
                mkdir -p "$phase_dir"
                mv "$PROJECT_DIR/.cct/review" "$phase_dir/review"
                archive_phase_review_artifact "$n" bypass \
                    || dispose "git_anomaly" "phase $n review record could not be archived — refusing to continue without this run's record" \
                        "$(jq -n --arg h "$(git -C "$PROJECT_DIR" rev-parse HEAD 2>/dev/null || echo "")" '{parked_head: $h}')"
                journal "review_bypass_accepted" "phase $n via $appr"
                return 0
            fi
            dispose "review_breaker" "bypass present without a phase-scoped human approval (phase $n)" "null"
        fi
    fi

    # Live parked/interrupted review state is reused as-is: a /review-decide
    # retry relies on the existing attempt counter and monotonic round
    # numbering (FR-4). Fresh phases start a fresh loop. Reuse is bound to
    # THIS attempt, phase and base — a leftover from another run (or an
    # older driver) is set aside, never inherited.
    local _rs="$PROJECT_DIR/.cct/review/state.json"
    if [[ -f "$_rs" ]] && ! review_state_is_ours "$_rs" "$n" "$base_ref"; then
        local _stale="$PROJECT_DIR/.cct/review-stale-$(now_epoch)"
        mv "$PROJECT_DIR/.cct/review" "$_stale"
        journal "review_state_reset" "leftover review state (feature $(jq -r '.feature_id // "?"' "$_stale/state.json" 2>/dev/null), branch $(jq -r '.target_ref // "?"' "$_stale/state.json" 2>/dev/null), attempt $(jq -r '.run_attempt // "none"' "$_stale/state.json" 2>/dev/null)) set aside at ${_stale#$PROJECT_DIR/}; phase $n starts a fresh loop"
    fi
    if [[ ! -f "$_rs" ]]; then
        init_review_state "$base_ref" "$n"
    fi
    local fix_count=0
    while true; do
        sync_review_state_provenance "$n"
        # #669/#676: measure before a reviewer is invoked. An unmeasurable
        # diff would reach the runner as "(no diff available)" or an empty
        # diff and could pass; a diff over the limit would be silently
        # truncated. Stop before the review in both cases.
        local _ov_lines
        if ! _ov_lines=$(review_diff_line_count "$base_ref"); then
            dispose "review_unmeasurable" \
                "phase $n diff against ${base_ref:-unknown} could not be measured, so the review was not started — the runner would see an empty diff or \"(no diff available)\" and could pass. Check the phase base ref and the repository state, then --resume" \
                "$(jq -n --arg b "$base_ref" '{base_ref: $b}')"
        fi
        if (( _ov_lines > REVIEW_DIFF_MAX_LINES )); then
            dispose "review_oversized" \
                "phase $n diff against $base_ref has $_ov_lines lines, over the review limit of $REVIEW_DIFF_MAX_LINES lines ($REVIEW_DIFF_MAX_LINES_SOURCE). The review was not started, so the reviewer is not shown a truncated diff. To go on: split the task group into smaller phases (see $SPEC_REL/tasks.md) and start a new run, or raise the limit for this run with CCT_REVIEW_DIFF_MAX_LINES=<lines> on --resume (review.diff_max_lines in automation.json applies to a new run; this run keeps the limit it started with), then --resume" \
                "$(jq -n --arg b "$base_ref" --argjson l "$_ov_lines" --argjson lim "$REVIEW_DIFF_MAX_LINES" --arg src "$REVIEW_DIFF_MAX_LINES_SOURCE" '{base_ref: $b, diff_lines: $l, diff_limit: $lim, diff_limit_source: $src}')"
        fi
        # #503: the session before this round (the build session, or the
        # previous round's fix) started under the cap but may have crossed
        # it. Park before a review spends more.
        check_caps
        local rc=0
        # Track the newest findings file across the runner call so this
        # round's cost is debited exactly once — a runner that died before
        # writing one is debited as an unmetered invocation (FR-7).
        local pre_frf post_frf
        pre_frf=$(ls "$PROJECT_DIR"/.cct/review/findings-round-*.json 2>/dev/null | sort -V | tail -1)
        # #205: the whole-loop wall-clock is configured here, in
        # automation.json, not only via a bare env var. `review.round_timeout_sec`
        # is a DIFFERENT knob (see the config docs) and its presence made users
        # believe they had already configured this one.
        ( cd "$PROJECT_DIR" && CCT_REVIEW_BASE_REF="$base_ref" \
            CCT_REVIEW_TIMEOUT_SEC="${CCT_REVIEW_TIMEOUT_SEC:-$REVIEW_LOOP_TIMEOUT_SEC}" \
            CCT_REVIEW_MAX_ROUNDS="${CCT_REVIEW_MAX_ROUNDS:-$REVIEW_MAX_ROUNDS}" \
            CCT_REVIEW_DIFF_MAX_LINES="$REVIEW_DIFF_MAX_LINES" \
            CCT_REVIEW_PHASE_CONTEXT="$(write_review_context "$n" "$base_ref")" \
            CCT_REVIEW_COLLAB_DIR="${CCT_REVIEW_COLLAB_DIR:-$SPEC_DIR/collaboration}" \
            bash "$SCRIPT_DIR/review-round-runner.sh" "$PROJECT_DIR" ) >&2 || rc=$?
        local round
        round=$(jq -r '.current_round // 0' "$PROJECT_DIR/.cct/review/state.json" 2>/dev/null || echo 0)
        post_frf=$(ls "$PROJECT_DIR"/.cct/review/findings-round-*.json 2>/dev/null | sort -V | tail -1)
        [[ "$post_frf" == "$pre_frf" ]] && post_frf=""
        # rc=2 is a breaker the runner trips BEFORE invoking any reviewer
        # (max rounds / timeout / stale findings / providers down) — there
        # is no invocation to debit, measured or estimated.
        #
        # rc=3 (#204) is a provider failure: the reviewer process ran but
        # never produced a review. It is still the invocation it was —
        # the second real unattended run of 2026-09-10 lost a round to a
        # reviewer that generated 30k characters of reasoning and no
        # answer, and the ledger showed nothing for it. So it is debited
        # by the one rule: measured when the adapter reported a cost,
        # else the conservative estimate (owner's decision, 2026-09-10;
        # an earlier exception for usage-error exits is gone).
        # A debit the ledger REFUSES must stop the run: continuing would
        # process a verdict (and possibly land) against a cost total that
        # never moved, so check_caps would enforce nothing (round-17
        # finding 1).
        local _debit_rc=0
        if [[ $rc -ne 2 ]] && ! { [[ $rc -eq 6 && -z "${post_frf:-}" ]]; }; then
            debit_review_costs "$post_frf" "gating review phase $n round $round" || _debit_rc=$?
            # #190 D1: the runner fell back once to the next healthy
            # reviewer after the configured one produced no review. Two
            # invocations, two debits; the switch is a policy decision
            # the ledger names — which provider gated this round is never
            # implicit.
            if [[ $_debit_rc -eq 0 && -n "${post_frf:-}" ]] && jq -e '.fallback' "$post_frf" >/dev/null 2>&1; then
                local _fb_from _fb_err _fb_cost _fb_to
                _fb_from=$(jq -r '.fallback.from // "?"' "$post_frf")
                _fb_err=$(jq -r '.fallback.error // "no review"' "$post_frf")
                _fb_to=$(jq -r '.reviewer_provider // "?"' "$post_frf")
                _fb_cost=$(jq -r 'if ((.fallback.invocation_cost_usd | type) == "number") and (.fallback.invocation_cost_usd >= 0)
                                  then .fallback.invocation_cost_usd else empty end' "$post_frf" 2>/dev/null)
                debit_invocation_cost "$_fb_cost" "gating review phase $n round $round, failed invocation of '$_fb_from'" || _debit_rc=$?
                journal "reviewer_fallback" "phase $n round $round: '$_fb_from' produced no review ($_fb_err) — the same request went to '$_fb_to', which gated the round"
            fi
        fi
        if [[ $_debit_rc -ne 0 ]]; then
            dispose "cost_accounting_failed" "the gating review's cost could not be recorded in the ledger (phase $n round $round) — refusing to continue with caps that cannot be enforced" "null"
            return 1
        fi
        case $rc in
            3)
                # #204: the reviewer never ran. This is infrastructure,
                # not review feedback — do NOT spawn a fix session, do not
                # burn a round, and name the real cause. Previously this
                # arrived as rc=1 (FAIL), which drove fix sessions against
                # zero findings and eventually parked as git_anomaly
                # because those sessions had nothing to change.
                local _perr _pexit
                _perr=$(jq -r '.provider_error.message // "unknown error"' "$post_frf" 2>/dev/null || echo "unknown error")
                _pexit=$(jq -r '.provider_error.exit_code // "?"' "$post_frf" 2>/dev/null || echo "?")
                dispose "provider_unavailable" \
                    "reviewer '$(jq -r '.reviewer_provider // "?"' "$post_frf" 2>/dev/null || echo "?")' failed (exit $_pexit) in phase $n round $round: $_perr" \
                    "$(jq -n --arg f "${post_frf:-}" '{findings_file: $f}')"
                ;;
            4)
                # #229: derive the attempted round from the newest findings
                # file (post_frf) rather than stale state.json.  The runner
                # writes findings before state, so post_frf proves which
                # round was in progress when the crash occurred.
                local _crash_round="$round"
                if [[ -n "${post_frf:-}" ]]; then
                    _crash_round=$(echo "$post_frf" | sed -n 's/.*findings-round-\([0-9]*\)\.json/\1/p')
                    [[ -n "$_crash_round" ]] || _crash_round="$round"
                fi
                dispose "runner_error" \
                    "review runner crashed (RUNNER_ERROR) in phase $n — this is a script error, not a review verdict. Findings may have been written for round $_crash_round while state.json lagged. --resume is intentionally refused for runner crashes; resolve the cause and start a fresh attended run." \
                    "$(jq -n --arg f "${post_frf:-}" --arg r "$_crash_round" '{findings_file: $f, crashed_before_round: ($r | tonumber)}')"
                ;;
            0)
                verify_pass_gate
                # #670: advisory reviewers also review a first-round (or
                # any) gating PASS. Their findings are recorded separately
                # and never change the gating verdict.
                if [[ -n "$ADVISORY_REVIEWERS" ]]; then
                    local _pass_advf="$phase_dir/advisory-findings-$round.json" _adv_rc=0
                    advisory_hold_review_artifact \
                        || dispose "review_breaker" "phase $n: the PASS review artifact could not be held for the advisory pass" "null"
                    run_advisory_pass "$n" "$base_ref" "$round" "$phase_dir" "$_pass_advf" || _adv_rc=$?
                    advisory_restore_review_artifact
                    [[ $_adv_rc -eq 0 ]] || return $_adv_rc
                    record_pass_advisory "$n" "$round" "$_pass_advf" \
                        || dispose "review_breaker" "phase $n: advisory findings could not be recorded in the review record" "null"
                fi
                mkdir -p "$phase_dir"
                mv "$PROJECT_DIR/.cct/review" "$phase_dir/review"
                archive_phase_review_artifact "$n" pass \
                    || dispose "git_anomaly" "phase $n review record could not be archived — refusing to continue without this run's record" \
                        "$(jq -n --arg h "$(git -C "$PROJECT_DIR" rev-parse HEAD 2>/dev/null || echo "")" '{parked_head: $h}')"
                journal "review_pass" "phase $n after $round round(s)"
                return 0
                ;;
            1)
                fix_count=$((fix_count + 1))
                if [[ $fix_count -gt $MAX_FIX_SESSIONS ]]; then
                    # Driver-level breaker: write breaker-tripped.json so the
                    # /review-decide channel works exactly as for runner
                    # breakers (it refuses to run without a breaker file).
                    jq -n --arg r "$round" --arg t "$(now_iso)" \
                        '{breaker_type: "driver_fix_sessions_exhausted",
                          rounds_completed: ($r | tonumber), tripped_at: $t}' \
                        > "$PROJECT_DIR/.cct/review/breaker-tripped.json"
                    local _rr
                    _rr=$(review_rounds_json)
                    dispose "review_breaker" "max fix sessions ($MAX_FIX_SESSIONS) exhausted in phase $n$(review_rounds_clause "$_rr")" \
                        "$(jq -n --arg f "$phase_dir" --arg fixes "$fix_count" --argjson rr "$_rr" \
                            '{findings_dir: $f, fix_sessions: ($fixes | tonumber), review_rounds: $rr}')"
                fi
                local findings="$PROJECT_DIR/.cct/review/findings-round-$round.json"
                # #209: never compose a fix prompt from an unusable findings
                # file. A truncated or empty artifact yields a fix session with
                # NOTHING to fix, which changes no code and then parks as
                # git_anomaly — pointing at git instead of at the destroyed
                # review. Same phantom-findings shape as #204, different cause.
                if [[ ! -s "$findings" ]] || ! jq -e 'type == "object"' "$findings" >/dev/null 2>&1; then
                    dispose "review_breaker" \
                        "findings file for phase $n round $round is missing, empty or not valid JSON ($findings) — refusing to run a fix session with no findings" \
                        "$(jq -n --arg f "$findings" '{findings_file: $f}')"
                fi
                # Run 6 (2026-09-12): the reviewer answered INCONCLUSIVE —
                # "could not judge" (it had been shown a truncated diff) —
                # with ten findings and no blocking one; the driver ran a
                # fix session over notes, which spent more than the build
                # and hit its turn cap. "Could not judge" is not review
                # feedback: with no blocking finding there is nothing to
                # fix, and the round stops for review recovery — never a
                # fix session, never a PASS. (INCONCLUSIVE WITH blocking
                # findings still has something to fix and keeps this arm.)
                local _rv_verdict _rv_blocking
                _rv_verdict=$(jq -r '.verdict // ""' "$findings" 2>/dev/null || echo "")
                _rv_blocking=$(jq -r '[.findings[]? | select(.severity == "blocking")] | length' "$findings" 2>/dev/null || echo 0)
                if [[ "$_rv_verdict" == "INCONCLUSIVE" && "${_rv_blocking:-0}" -eq 0 ]]; then
                    local _rv_prov _rv_n _rv_lines _rv_size
                    _rv_prov=$(jq -r '.reviewer_provider // "?"' "$findings" 2>/dev/null || echo "?")
                    _rv_n=$(jq -r '.findings | length' "$findings" 2>/dev/null || echo 0)
                    # #504: the diff's size against the limit the runner
                    # applied, counted the way the runner truncates. A diff
                    # that cannot be taken is said so, never counted as 0.
                    _rv_lines=$(set -o pipefail; git -C "$PROJECT_DIR" diff "$base_ref" 2>/dev/null | wc -l | tr -d ' ') || _rv_lines=""
                    if [[ -z "$_rv_lines" ]]; then
                        _rv_size="The diff against $base_ref could not be measured; the limit was $REVIEW_DIFF_MAX_LINES lines ($REVIEW_DIFF_MAX_LINES_SOURCE)"
                    elif [[ "$_rv_lines" -gt "$REVIEW_DIFF_MAX_LINES" ]]; then
                        _rv_size="The diff had $_rv_lines lines against a limit of $REVIEW_DIFF_MAX_LINES ($REVIEW_DIFF_MAX_LINES_SOURCE), so the reviewer saw only the first $REVIEW_DIFF_MAX_LINES"
                    else
                        _rv_size="The diff had $_rv_lines lines against a limit of $REVIEW_DIFF_MAX_LINES ($REVIEW_DIFF_MAX_LINES_SOURCE), so the reviewer saw all of it"
                    fi
                    dispose "review_inconclusive" \
                        "reviewer '$_rv_prov' could not judge phase $n round $round (INCONCLUSIVE, $_rv_n finding(s), none blocking). $_rv_size. Fix what kept it from judging, then rerun the review: the limit (resume with CCT_REVIEW_DIFF_MAX_LINES set; this run keeps the review.diff_max_lines it started with), the provider, or the request. No fix session is run on a verdict that judged nothing" \
                        "$(jq -n --arg f "$findings" --arg p "$_rv_prov" '{findings_file: $f, reviewer: $p}')"
                fi
                set_status "addressing-findings"
                local fixp="$phase_dir/fix-prompt-$fix_count.md"
                local fixr="$phase_dir/fix-result-$fix_count.json"
                mkdir -p "$phase_dir"
                # Panel (E): gather advisory findings for this diff and fold
                # them into the fix prompt. Advisory reviewers never block.
                local advf="$phase_dir/advisory-findings-$round.json"
                run_advisory_pass "$n" "$base_ref" "$round" "$phase_dir" "$advf"
                compose_fix_prompt "$findings" "$round" "$fixp" "$advf" "$n" \
                    || dispose "build_session_error" "findings artifact is not valid JSON, refusing to compose a fix prompt from it (phase $n round $round, file: $findings)" "null"
                run_session "$fixp" "$fixr"
                [[ "$SESSION_SUBTYPE" == "success" ]] || dispose "build_session_error" "fix session subtype=$SESSION_SUBTYPE (phase $n round $round)" "null"
                # Issue #629: a failure gets one test-fix session, which is
                # not a review-fix session against MAX_FIX_SESSIONS; its work
                # goes into the same fix commit. phase_tests and the phase's
                # test_rc/test_log stay the test gate after the build.
                local tlog="$phase_dir/test-fix-$fix_count.log" _rt_rc=0
                run_tests "$tlog" || _rt_rc=$?
                journal "review_fix_tests" "phase $n round $round attempt 1 rc=$_rt_rc (log: $tlog)"
                if [[ $_rt_rc -ne 0 ]]; then
                    local tfixp="$phase_dir/fix-prompt-review-tests-$round.md"
                    compose_test_fix_prompt "$n" "$tlog" "$tfixp"
                    state_set '.phases[$p].fix_sessions += 1' --arg p "$n"
                    run_session "$tfixp" "$phase_dir/fix-result-review-tests-$round.json"
                    [[ "$SESSION_SUBTYPE" == "success" ]] || dispose "build_session_error" "test-fix session after the review fix subtype=$SESSION_SUBTYPE (phase $n round $round)" "null"
                    tlog="$phase_dir/test-fix-review-tests-$round.log"
                    _rt_rc=0; run_tests "$tlog" || _rt_rc=$?
                    journal "review_fix_tests" "phase $n round $round attempt 2 rc=$_rt_rc (log: $tlog)"
                    [[ $_rt_rc -eq 0 ]] || dispose "test_failure" \
                        "tests failed after review fix (phase $n round $round, log: $tlog) and after one test-fix session" \
                        "$(jq -n --arg log "$tlog" '{last_log: $log, test_fix_sessions: 1}')"
                fi
                local _fx_rc=0 _fx_why
                driver_commit "fix($FEATURE_ID): address review round $round findings [auto-build]" || _fx_rc=$?
                if [[ $_fx_rc -eq 1 ]]; then
                    # Nothing to commit. A session that disposed of every
                    # blocking finding without calling one fixed did its
                    # work (a false finding needs no change, wiki-studio
                    # cycle 14): the next round reads its dispositions.
                    # Anything else is still an empty fix.
                    if _fx_why=$(fix_dispositions_without_change "$findings" "$PROJECT_DIR/.cct/review/resolution-round-$round.json"); then
                        journal "fix_no_change" "phase $n: the fix session for round $round changed nothing and disposed of every blocking finding ($_fx_why) — the next round reviews the same head with its dispositions"
                        # No commit, so no commit_ref to inject below.
                        set_status "in-review"
                        continue
                    fi
                    dispose "git_anomaly" "fix session for round $round produced no changes ($_fx_why)" "null"
                elif [[ $_fx_rc -ne 0 ]]; then
                    dispose "git_anomaly" "fix session for round $round produced no changes" "null"
                fi
                local sha="$COMMIT_SHA"
                # Inject commit_ref into every 'fixed' disposition (FR-10).
                local resolution="$PROJECT_DIR/.cct/review/resolution-round-$round.json"
                if [[ -f "$resolution" ]]; then
                    local tmp
                    tmp=$(mktemp)
                    jq --arg sha "$sha" \
                        '(.. | objects | select(.disposition? == "fixed")) |= (.commit_ref = $sha)' \
                        "$resolution" > "$tmp" && mv "$tmp" "$resolution"
                fi
                state_set '.phases[$p].commits += [$sha]' --arg p "$n" --arg sha "$sha"
                set_status "in-review"
                ;;
            2)
                local btype="unknown"
                [[ -f "$PROJECT_DIR/.cct/review/breaker-tripped.json" ]] && \
                    # #205: two producers, two key names — the runner writes
                    # `breaker`, this driver writes `breaker_type`. Reading only
                    # the latter reported EVERY runner breaker as 'unknown',
                    # so the park told the user a breaker fired but not which,
                    # while the file plainly said "timeout". Read either.
                    btype=$(jq -r '.breaker_type // .breaker // "unknown"' "$PROJECT_DIR/.cct/review/breaker-tripped.json")
                # Live .cct/review/ state is intentionally left in place:
                # /review-decide operates on it after parking (FR-4).
                local _rr
                _rr=$(review_rounds_json)
                dispose "review_breaker" "circuit breaker '$btype' in phase $n round $round$(review_rounds_clause "$_rr")" \
                    "$(jq -n --arg b "$PROJECT_DIR/.cct/review/breaker-tripped.json" \
                        --argjson findings "$(ls "$PROJECT_DIR"/.cct/review/findings-round-*.json 2>/dev/null | jq -Rs 'split("\n") | map(select(. != ""))')" \
                        --arg fixes "$fix_count" --argjson rr "$_rr" \
                        '{breaker_file: $b, findings_files: $findings, fix_sessions: ($fixes | tonumber), review_rounds: $rr}')"
                ;;
            5)
                # The runner refused before invoking any reviewer (e.g. the
                # working tree has uncommitted changes): that is not a review
                # verdict and has no findings file. Park with the reviewed
                # HEAD so a resume after a clean tree — or a commit, reviewed
                # as a delta — can continue (issue #666).
                dispose "git_anomaly" \
                    "review runner refused before reviewing phase $n: the working tree is not clean (see the runner output above). Commit or stash changes outside .cct/, then --resume" \
                    "$(jq -n --arg h "$(git -C "$PROJECT_DIR" rev-parse HEAD 2>/dev/null || echo "")" '{parked_head: $h}')"
                ;;
            6)
                # The reviewer model is the same as the builder model, or the
                # difference could not be established (issue #667). No verdict
                # is accepted; the runner records the models and detail.
                local _ir="$PROJECT_DIR/.cct/review/independence-refusal.json"
                local _idetail=""
                [[ -s "$_ir" ]] && _idetail=$(jq -r '.detail // empty' "$_ir" 2>/dev/null || true)
                [[ -n "$_idetail" ]] || _idetail="reviewer independence refused before reviewing phase $n: builder and reviewer models are the same or could not be established different (see .cct/review/independence-refusal.json)"
                dispose "review_independence" "$_idetail" "$(jq -n --arg f "$_ir" '{independence_refusal: $f}')"
                ;;
            *)
                # #233 (review round 2): an exit this arm catches (126/127
                # exec failures fire before the runner's remap trap installs)
                # means the runner NEVER EXECUTED — infrastructure, not a
                # review verdict, so it must not be eligible for
                # /review-decide approve. Same classification and evidence
                # shape as rc=4 (#231's runner_error taxonomy).
                dispose "runner_error" \
                    "review runner exited $rc without executing (phase $n) — infrastructure failure, not a review verdict. --resume is intentionally refused for runner crashes; resolve the cause and start a fresh attended run." \
                    "$(jq -n --arg f "${post_frf:-}" --arg r "$round" '{findings_file: $f, crashed_before_round: ($r | tonumber)}')"
                ;;
        esac
    done
}

# ── Milestones (FR-14) ───────────────────────────────────────

milestone_pause() {
    local n="$1" title="$2"
    {
        echo ""
        echo "## Milestone checkpoint — after phase $n ($title)"
        echo ""
        echo "Paused $(now_iso) for batched manual testing + retro."
        echo ""
        echo "- [ ] Manual testing of phases up to $n complete"
        echo "- [ ] Retro notes recorded"
        echo ""
        if _iso_active; then
            echo "To resume: append a line 'approved-by: <name> <date>' below (in the clone at $PROJECT_DIR), then run:"
            echo '`'"$(_iso_resume_cmd)"'`'
        else
            echo "To resume: append a line 'approved-by: <name> <date>' below, then run:"
            echo '`'"scripts/auto-build-loop.sh $FEATURE_ID --resume"'`'
        fi
        echo ""
        echo "<!-- checkpoint-after-phase: $n -->"
    } >> "$SUMMARY_MD"
    state_set '.milestones.last_paused_after_phase = ($n | tonumber)' --arg n "$n"
    set_status "milestone-paused"
    journal "milestone" "paused after phase $n"
    write_run_report
    if _iso_active; then
        notify "milestone" "paused after phase $n ($title) — sign off in $SUMMARY_MD (the clone at $PROJECT_DIR), then resume: $(_iso_resume_cmd)$RUN_REPORT_NOTE"
        echo "[auto-build] Milestone reached after phase $n. Sign off in $SUMMARY_MD (in the clone), then resume: $(_iso_resume_cmd).$RUN_REPORT_NOTE" >&2
    else
        notify "milestone" "paused after phase $n ($title) — sign off in specs/$FEATURE_ID/automation-summary.md, then --resume$RUN_REPORT_NOTE"
        echo "[auto-build] Milestone reached after phase $n. Sign off in $SUMMARY_MD, then --resume.$RUN_REPORT_NOTE" >&2
    fi
    exit 3
}

milestone_signoff_ok() {
    # The newest checkpoint block must be followed by an approved-by line.
    local last_cp
    last_cp=$(grep -n 'checkpoint-after-phase:' "$SUMMARY_MD" 2>/dev/null | tail -1 | cut -d: -f1)
    [[ -z "$last_cp" ]] && return 0
    tail -n +"$last_cp" "$SUMMARY_MD" | grep -q '^approved-by:'
}

# ── Origin re-check + artifact commit (FR-13) ────────────────

phase_gate() {
    local n="$1" title="$2"
    local origin_exit=0
    bash "$SCRIPT_DIR/check-origin-alignment.sh" "$FEATURE_ID" >/dev/null 2>&1 || origin_exit=$?
    if [[ $origin_exit -ge 2 ]]; then
        dispose "origin_gate" "check-origin-alignment.sh exit $origin_exit after phase $n" \
            "{\"origin_check_exit\": $origin_exit}"
    fi
    complete_phase_review_archive "$n" \
        || dispose "git_anomaly" "phase $n review record could not be archived — refusing to pass the gate without this run's record" \
             "$(jq -n --arg h "$(git -C "$PROJECT_DIR" rev-parse HEAD 2>/dev/null || echo "")" '{parked_head: $h}')"
    local review_line _rl_rc=0
    review_line=$(phase_review_line "$n") || _rl_rc=$?
    if [[ $_rl_rc -ne 0 ]]; then
        dispose "git_anomaly" "phase $n review record is missing — refusing to report an older review as this run's" \
            "$(jq -n --arg h "$(git -C "$PROJECT_DIR" rev-parse HEAD 2>/dev/null || echo "")" '{parked_head: $h}')"
    fi
    {
        echo ""
        echo "### Phase $n complete — $title ($(now_iso))"
        echo "$review_line"
        phase_task_line "$n"
        local _rs_why
        _rs_why=$(state_get ".phases[\"$n\"].review_base_why // empty" 2>/dev/null)
        [[ -z "$_rs_why" ]] || echo "Review range: from $(state_get ".phases[\"$n\"].review_base_ref | .[0:12]"), before the phase start, because $_rs_why."
        local _hand_list
        _hand_list=$(state_get ".phases[\"$n\"].hand_commits // [] | map(.[0:12]) | join(\", \")" 2>/dev/null)
        [[ -z "$_hand_list" ]] || echo "Commits by hand: $_hand_list (reviewed as part of the phase)."
        [[ "$(state_get ".phases[\"$n\"].hand_commits_merged // empty" 2>/dev/null)" != "true" ]] \
            || echo "Commits by hand: not listed, because a merge since the phase start, or a rewritten branch history, keeps them from being told apart from other commits (all reviewed as part of the phase)."
    } >> "$SUMMARY_MD"
    # rc 1 (no diff) is tolerable on an idempotent re-entry; rc 2 is a real
    # git failure and the review artifact is REQUIRED — a run that pushes
    # and lands without it has lost its audit trail. Park, don't proceed.
    local _pg_rc=0
    driver_commit "docs($FEATURE_ID): phase $n review artifact [auto-build]" "$SPEC_DIR" || _pg_rc=$?
    if [[ $_pg_rc -ge 2 ]]; then
        dispose "git_anomaly" "phase $n review artifact could not be committed (git failure — see stderr above)" \
            "$(jq -n --arg h "$(git -C "$PROJECT_DIR" rev-parse HEAD 2>/dev/null || echo "")" '{parked_head: $h}')"
    fi
    [[ -n "$COMMIT_SHA" ]] && state_set '.phases[$p].commits += [$sha]' --arg p "$n" --arg sha "$COMMIT_SHA"
}

# ── Phase execution (FR-5..FR-13) ────────────────────────────

phase_already_done() {
    [[ "$(state_get ".phases[\"$1\"].status")" == "done" ]]
}

run_phase() {
    local n="$1" title="$2" milestone_after="$3"
    CURRENT_PHASE="$n"
    local phase_dir="$LEDGER_DIR/phase-$n"
    mkdir -p "$phase_dir"

    # Resume idempotency: skip completed side effects.
    if phase_already_done "$n"; then
        echo "[auto-build] phase $n already done — skipping (resume)" >&2
        return 0
    fi

    # A phase parked AT THE COVERAGE GATE re-enters with everything up to
    # the phase gate already committed and reviewed. Re-running the body
    # would execute a build session over the human's recovery commit
    # WITHOUT review and append a duplicate completion artifact — jump
    # straight back to the gate instead (the recovery delta got its own
    # review in resume_parked's coverage_gate arm).
    if [[ "$(state_get ".phases[\"$n\"].status // empty" 2>/dev/null)" == "coverage-gate" ]]; then
        echo "[auto-build] phase $n: resuming at the coverage gate (build+review already complete)" >&2
    else

    # The phase diff boundary is fixed the FIRST time this phase starts. On
    # resume (e.g. crash after the phase commit, before review) the persisted
    # base ref MUST be reused — recomputing from HEAD would review an empty
    # or partial diff.
    local base_ref
    base_ref=$(state_get ".phases[\"$n\"].phase_base_ref // empty")
    if [[ -z "$base_ref" || "$base_ref" == "null" ]]; then
        base_ref=$(git -C "$PROJECT_DIR" rev-parse HEAD)
    fi

    state_set '.current_phase = ($n | tonumber) |
               .phases[$n] = (.phases[$n] // {title: $title, status: "building",
                              phase_base_ref: $base, commits: [], fix_sessions: 0,
                              started: {epoch: ($now | tonumber), cost_usd: .totals.cost_usd,
                                        cost_estimated_usd: (.totals.cost_estimated_usd // 0)}})' \
        --arg n "$n" --arg title "$title" --arg base "$base_ref" --arg now "$(now_epoch)"
    phase_review_start "$n" "$base_ref"
    set_status "building"

    # Build session — skip if this phase's build commit already exists (resume).
    local build_commit
    build_commit=$(state_get ".phases[\"$n\"].build_commit // empty")
    if [[ -z "$build_commit" ]]; then
        local prompt="$phase_dir/build-prompt.md" result="$phase_dir/build-result-1.json"
        # Result files belong to the attempt that wrote them: a retry must
        # not read an earlier attempt's result-2.json (its marker would stop
        # a phase the owner already resolved).
        rm -f "$phase_dir/build-result-1.json" "$phase_dir/build-result-2.json"
        hill_phase_start "$n"
        guidance_intake "$n"
        compose_build_prompt "$n" "$title" "$prompt"
        local attempt_head
        attempt_head=$(git -C "$PROJECT_DIR" rev-parse HEAD)
        run_session "$prompt" "$result"
        if [[ "$SESSION_SUBTYPE" == "error_max_turns" ]]; then
            journal "max_turns_continuation" "phase $n session $SESSION_ID"
            run_session "$prompt" "$phase_dir/build-result-2.json" "$SESSION_ID"
        fi
        if [[ "$SESSION_SUBTYPE" != "success" ]]; then
            dispose "build_session_error" "build session subtype=$SESSION_SUBTYPE (phase $n)" \
                "$(jq -n --arg f "$phase_dir" '{results_dir: $f}')"
        fi

        # Tests with bounded fix sessions
        set_status "testing"
        local attempt=0 tlog rc
        while true; do
            tlog="$phase_dir/test-$((attempt + 1)).log"
            rc=0; run_tests "$tlog" || rc=$?
            # #403: the exit code is evidence. A run landed with phase test
            # logs ending in a coverage FAIL and nothing in the ledger said
            # what the driver had seen; every attempt's rc is recorded.
            state_set '.phases[$p].test_rc = ($rc | tonumber) | .phases[$p].test_log = $log' \
                --arg p "$n" --arg rc "$rc" --arg log "$tlog"
            journal "phase_tests" "phase $n attempt $((attempt + 1)) rc=$rc (log: $tlog)"
            [[ $rc -eq 0 ]] && break
            # Issue #629: a build session that said it could not do a task,
            # and tests that fail after it, stop the phase before any
            # test-fix session is paid for (read once, after the first run).
            local _fail_note
            if [[ $attempt -eq 0 ]] \
                && _fail_note=$(session_incomplete_note "$phase_dir/build-result-1.json" "$phase_dir/build-result-2.json"); then
                dispose "incomplete_phase" \
                    "phase $n: the build session said: $_fail_note; test.command then failed (rc $rc, log: $tlog), so no test-fix session was run. The session's work is uncommitted in the working tree. A cut is the owner's decision alone: finish the work, or state the cut in $SPEC_REL/tasks.md with a line '<!-- cut: tasks N,M (owner, YYYY-MM-DD) -->', commit it all on $BRANCH_NAME, then --resume (attended profiles); or remove what stopped the session, discard the uncommitted work, then --resume to run the phase's build session again" \
                    "$(jq -n --arg s "$_fail_note" --arg log "$tlog" --arg rc "$rc" \
                        '{untouched: [], session_note: $s, last_log: $log, test_rc: ($rc | tonumber), fix_sessions: 0}')"
            fi
            attempt=$((attempt + 1))
            if [[ $attempt -gt $MAX_FIX_SESSIONS ]]; then
                dispose "test_failure" "tests still failing after $MAX_FIX_SESSIONS fix sessions (phase $n, log: $tlog)" \
                    "$(jq -n --arg log "$tlog" --arg fixes "$((attempt - 1))" \
                        '{last_log: $log, fix_sessions: ($fixes | tonumber)}')"
            fi
            local fixp="$phase_dir/fix-prompt-tests-$attempt.md"
            compose_test_fix_prompt "$n" "$tlog" "$fixp"
            state_set '.phases[$p].fix_sessions += 1' --arg p "$n"
            run_session "$fixp" "$phase_dir/fix-result-tests-$attempt.json"
            [[ "$SESSION_SUBTYPE" == "success" ]] || dispose "build_session_error" "test-fix session subtype=$SESSION_SUBTYPE (phase $n)" "null"
        done

        # Driver-owned phase commit
        set_status "committing"
        local _pc_rc=0 _hand
        driver_commit "feat($FEATURE_ID): phase $n — $title [auto-build]" || _pc_rc=$?
        if [[ $_pc_rc -ne 0 ]]; then
            # #609: a session that said it would not build its tasks and
            # changed nothing is an incomplete phase, not a git problem.
            local _no_build_note
            if _no_build_note=$(session_incomplete_note "$phase_dir/build-result-1.json" "$phase_dir/build-result-2.json"); then
                dispose "incomplete_phase" \
                    "phase $n changed nothing; the build session said: $_no_build_note. A cut is the owner's decision alone: state it in $SPEC_REL/tasks.md with a line '<!-- cut: tasks N,M (owner, YYYY-MM-DD) -->' and commit, or resolve what the session named; then --resume (attended profiles) runs the phase's build session again" \
                    "$(jq -n --arg s "$_no_build_note" '{untouched: [], session_note: $s}')"
            fi
            # Issue #629: nothing left to commit, but commits by hand since
            # the phase start: they are the phase's commit, and the task
            # check judges them. A git failure (rc 2) is never replaced.
            local _ga_detail="phase $n build session produced no changes" _ga_why
            _hand=""
            [[ $_pc_rc -eq 1 ]] && _hand=$(hand_commits_since "$base_ref")
            if [[ -n "$_hand" ]]; then
                if _ga_why=$(hand_commit_problem "$base_ref" "$attempt_head"); then
                    dispose "git_anomaly" "$_ga_detail; the commits by hand since the phase start$(hand_commit_names "$base_ref" "$_hand") are not taken as its work: $_ga_why" "null"
                fi
                record_hand_work "$n" "$_hand" "the build session changed nothing, so they are the phase's commit; the review covers every commit since the phase start ${base_ref:0:12}"
            else
                if [[ $_pc_rc -eq 1 ]] && _ga_why=$(lost_start_problem "$base_ref"); then
                    _ga_detail="$_ga_detail; $_ga_why"
                fi
                dispose "git_anomaly" "$_ga_detail" "null"
            fi
        else
            state_set '.phases[$p].build_commit = $sha | .phases[$p].commits += [$sha]' \
                --arg p "$n" --arg sha "$COMMIT_SHA"
            # Commits by hand before the build session's own (FR-15).
            _hand=$(hand_commits_since "$base_ref")
            if [[ -n "$_hand" ]] && { phase_start_lost "$base_ref" || [[ -n "$(hand_range_merges "$base_ref")" ]]; }; then
                state_set '.phases[$p].hand_commits_merged = true' --arg p "$n"
                journal "phase_commit" "phase $n: $COMMIT_SHA (a merge since the phase start, or a rewritten branch history, keeps the commits by hand from being told apart from other commits; the review covers them all)"
            elif [[ -n "$_hand" ]]; then
                state_set '.phases[$p].hand_commits = ($hc | split("\n") | map(select(length > 0)))' \
                    --arg p "$n" --arg hc "$_hand"
                journal "phase_commit" "phase $n: $COMMIT_SHA (after the commits by hand $(hand_commit_list "$_hand"), which the review covers too)"
            else
                journal "phase_commit" "phase $n: $COMMIT_SHA"
            fi
        fi
    else
        echo "[auto-build] phase $n build commit exists ($build_commit) — resuming at review" >&2
    fi

    # #609: the phase against its task group, before any review is paid for.
    phase_task_check "$n" "$base_ref"

    # Review rounds over the whole phase diff
    set_status "in-review"
    if [[ ! -d "$LEDGER_DIR/phase-$n/review" ]]; then
        local review_base
        review_base=$(state_get ".phases[\"$n\"].review_base_ref // empty")
        run_review_loop "$n" "${review_base:-$base_ref}" "$phase_dir"
        reviewed_head_set
    fi

    # Phase gate: origin re-check + artifact commit
    set_status "phase-gate"
    refresh_live_caps
    # #503: check spend here whether or not the live cap changed. The phase's
    # last review or fix can cross the cap with no later session to catch it,
    # and in the last phase the run would otherwise finish, and publish, over
    # its cap. The coverage gate re-checks only when a coverage block exists.
    check_caps
    phase_gate "$n" "$title"
    # Sub-phase progress marker: from here only the coverage gate remains.
    # A gate park resumes HERE, not at the build session (see above).
    state_set '.phases[$p].status = "coverage-gate"' --arg p "$n"

    fi  # end of the pre-gate phase body

    # Coverage gate (T6): the phase-scoped enforcement point. Runs AFTER
    # the phase commit (the gate measures HEAD in a throwaway worktree, so
    # the phase's own work must be committed) but BEFORE the phase is
    # marked done — a parked gate must leave the phase incomplete, or
    # --resume would skip straight past the very enforcement that parked.
    coverage_gate phase "$n"

    # Hill chart BEFORE the durable phase-done transition: a chart write
    # that parks leaves the phase at coverage-gate, so --resume re-enters
    # here (after the repair commit's own review) and lands it; a phase
    # marked done first could never be reached again.
    hill_phase_landed "$n"

    state_set '.phases[$p].status = "done" | .phases[$p].last_reviewed_ref = $sha
               | .phases[$p].finished = {epoch: ($now | tonumber), cost_usd: .totals.cost_usd,
                                         cost_estimated_usd: (.totals.cost_estimated_usd // 0)}' \
        --arg p "$n" --arg sha "$(git -C "$PROJECT_DIR" rev-parse HEAD)" --arg now "$(now_epoch)"
    reviewed_head_set HEAD
    journal "phase_done" "phase $n"
    report_phase_spend "$n"

    # Publish the branch after each phase (pr/merge) so progress — including
    # milestone pauses — is inspectable remotely. advisory never pushes.
    if [[ "$CAN_PUSH" == "true" ]]; then
        set_status "pushing"
        push_branch
    fi

    # Milestone boundary?
    local every paused_after
    every=$(state_get '.milestones.every_n_phases')
    paused_after=$(state_get '.milestones.last_paused_after_phase')
    if [[ "$milestone_after" == "1" ]] || { [[ "$every" -gt 0 ]] && [[ $((n % every)) -eq 0 ]] && [[ "$n" -gt "$paused_after" ]]; }; then
        milestone_pause "$n" "$title"
    fi
}

# T4b (FR-9b): reset_run_clocks accepts an explicit timestamp so resume paths
# that run pre-ledger producers can pass ATTEMPT_START rather than now — keeping
# admission time inside the wall-clock cap. Callers that run no producer pass
# now and keep their pre-change behaviour byte-identical.
reset_run_clocks() {
    local ts="${1:-$(now_epoch)}"
    state_set '.totals.started_epoch = ($now | tonumber)' --arg now "$ts"
    journal "driver_clock_reset" "driver wall-clock cap restarted on resume (parked/paused time not counted)"

    local _rs="$PROJECT_DIR/.cct/review/state.json"
    if [[ -f "$_rs" ]]; then
        local _tmp
        _tmp=$(mktemp)
        if jq --argjson now "$(now_epoch)" '.loop_start = $now' "$_rs" > "$_tmp" 2>/dev/null; then
            mv "$_tmp" "$_rs"
            journal "review_clock_reset" "review loop wall-clock restarted on resume (parked/paused time not counted)"
        else
            rm -f "$_tmp"
            journal "artifact_error" "could not reset review loop_start in $_rs"
        fi
    fi
}

# ── Main ─────────────────────────────────────────────────────

# Install EXIT trap BEFORE load_config — a failure inside load_config
# (missing test.command, bad config) may leave TEMP_CONFIG behind.
exit_cleanup() {
    local rc=$?
    advisory_restore_review_artifact 2>/dev/null || true
    # #242 FR-6: an application launched by the verifier gate must never
    # outlive the driver — including when the driver is interrupted
    # mid-gate (round-10 finding 3).
    if declare -f ca_active_cleanup >/dev/null 2>&1; then ca_active_cleanup; fi
    if declare -f vg_app_cleanup >/dev/null 2>&1; then vg_app_cleanup; fi
    # Only ever remove a directory THIS driver created.
    if [[ "${VG_HANDOFF_OWNED:-0}" == "1" && -n "${VG_HANDOFF_DIR:-}" && -d "${VG_HANDOFF_DIR:-}" ]]; then
        rm -rf "$VG_HANDOFF_DIR" 2>/dev/null || true
        VG_HANDOFF_OWNED=0
    fi
    [[ -n "${TEMP_CONFIG:-}" && -f "$TEMP_CONFIG" ]] && rm -f "$TEMP_CONFIG" 2>/dev/null
    rm -f "${PREFLIGHT_RESULT_FILE:-}" 2>/dev/null
    # Ordinary refusal (exit 1) while the rollback is armed: undo the
    # pre-preflight ledger so a corrected rerun is not blocked by it.
    [[ $rc -eq 1 ]] && rollback_fresh_ledger
    guidance_watch_stop
    # Never strand the lock: an exit while holding it (init_ledger's own
    # "ledger already exists" refusal reaches here still holding it) would
    # otherwise wedge every later run behind a stale lock.
    ledger_lock_release
    # Every isolated stop names the clone and the exact resume command
    # (#671 Part A): owner decisions after a stop must reach the clone.
    if [[ $rc -ne 0 ]]; then _isolation_stop_hint; fi
    return $rc
}
trap exit_cleanup EXIT
# A default SIGTERM/SIGINT/SIGHUP kills the shell WITHOUT running the EXIT
# trap, so an interrupted run would leak the conformance app's process
# group (round-11 finding 3, caught by a real signal regression). These
# handlers reap it and then exit, which lets the EXIT trap run the rest of
# the cleanup normally.
trap 'vg_signal_cleanup; signal_session_cleanup; exit 143' TERM
trap 'vg_signal_cleanup; signal_session_cleanup; exit 130' INT
trap 'vg_signal_cleanup; signal_session_cleanup; exit 129' HUP

load_config
true  # load_config done — all config values derived from the frozen snapshot
guidance_watch_start

PHASES=$(enumerate_phases) || exit 1
PHASE_COUNT=$(printf '%s\n' "$PHASES" | grep -c .)
if [[ "$PHASE_COUNT" -eq 0 ]]; then
    echo "Error: no phases found (no '## US<n>:' groups in tasks.md and no config override)." >&2
    exit 1
fi
hill_preflight

# The phase the loop starts at: --start-phase when given; on --resume the
# start the run was given (the ledger keeps it), or, for a ledger from
# before it did, the lowest phase the ledger records; otherwise 1. A
# plain --resume of a run started mid-plan went back to phase 1
# (wiki-studio, 2026-11-23; #610). Phases done in the ledger are skipped
# either way.
resolve_start_phase() {
    local stored=""
    if [[ -n "$START_PHASE_ARG" ]]; then
        echo "$START_PHASE_ARG"
        return 0
    fi
    if [[ "$RESUME" == "true" && -f "$STATE" ]]; then
        stored=$(state_get '.start_phase // ([.phases // {} | keys[] | tonumber?] | min) // empty')
    fi
    if [[ "$stored" =~ ^[0-9]+$ ]]; then echo "$stored"; else echo 1; fi
}

if [[ "$DRY_RUN" == "true" ]]; then
    echo "auto-build-loop DRY RUN — $FEATURE_ID (profile: $PROFILE)"
    echo "Branch: $BRANCH_NAME (base: $BRANCH_BASE) | reviewer: $GATING_REVIEWER"
    echo "Caps: phases<=$MAX_PHASES fix/phase<=$MAX_FIX_SESSIONS wall<=${CAP_WALL_CLOCK}s cost<=\$$CAP_COST"
    echo ""
    echo "Planned sequence:"
    # The same order of checks as the phase loop: before the start phase,
    # past the cap (the run parks there), done in the ledger (resume). A
    # dry run that listed every phase and "finalizing" whatever the start
    # and the cap predicted a run that would not happen (#610).
    DRY_START=$(resolve_start_phase)
    DRY_CAP_STOP=""
    while IFS=$'\t' read -r n title ms; do
        [[ -n "$n" ]] || continue
        if [[ "$n" -lt "$DRY_START" ]]; then
            echo "  phase $n: skipped (before start phase $DRY_START)"
            continue
        fi
        if [[ "$n" -gt "$MAX_PHASES" ]]; then
            DRY_CAP_STOP="max_phases cap ($MAX_PHASES) reached before phase $n"
            break
        fi
        if [[ "$RESUME" == "true" && -f "$STATE" && "$(state_get ".phases[\"$n\"].status")" == "done" ]]; then
            echo "  phase $n: skipped (done in the ledger)"
            continue
        fi
        echo "  phase $n: building -> testing -> committing -> in-review -> phase-gate"
        echo "           ($title)"
        if [[ "$ms" == "1" ]] || { [[ "$MILESTONE_EVERY" -gt 0 ]] && [[ $((n % MILESTONE_EVERY)) -eq 0 ]]; }; then
            echo "  milestone-paused (exit 3) — human sign-off required"
        fi
    done <<< "$PHASES"
    # A DRY RUN MUST PREDICT THE REAL RUN. preflight() is never called here,
    # so the publish capability is recomputed the same way it would be there:
    # probe gh (read-only), apply the #191 FR-5 downgrade for `unattended`,
    # then ask the SAME close_target_check with the SAME exit code. Warning
    # instead would let a dry run exit 0 on a config the real run refuses —
    # a false green for anything gating on it.
    DRY_CAN_OPEN_PR="$CAN_OPEN_PR"
    DRY_GH="$(gh_probe)"
    DRY_GH_FATAL=false
    if [[ -n "$DRY_GH" && "$CAN_PUSH" == "true" ]]; then
        if [[ "$PROFILE" == "unattended" ]]; then
            DRY_CAN_OPEN_PR=false
        else
            # For pr/merge an unusable gh is FATAL in preflight, not a
            # downgrade. The dry run refuses for it too: reporting a refusal
            # and then exiting 0 is the same false green as warning about a
            # missing close target and exiting 0.
            DRY_GH_FATAL=true
        fi
    fi
    if [[ "$DRY_GH_FATAL" == "true" ]]; then
        echo "  finalizing -> REFUSED: profile '$PROFILE' requires gh, and gh is not usable here ($DRY_GH)"
    elif [[ -n "$DRY_CAP_STOP" && "$PROFILE" == "unattended" ]]; then
        echo "  terminated_policy: cap_exceeded — $DRY_CAP_STOP (exit 6)"
    elif [[ -n "$DRY_CAP_STOP" ]]; then
        echo "  parked: cap_exceeded — $DRY_CAP_STOP (exit 4)"
    elif [[ "$DRY_CAN_OPEN_PR" == "true" ]]; then
        echo "  finalizing -> done ($PROFILE: push + PR per profile)"
    elif [[ -n "$DRY_GH" && "$PROFILE" == "unattended" ]]; then
        echo "  finalizing -> done (unattended: gh unusable ($DRY_GH) — nothing pushed, FR-5)"
    else
        echo "  finalizing -> done ($PROFILE: nothing pushed)"
    fi
    if [[ "$DRY_GH_FATAL" == "true" ]]; then
        echo "Error: gh is not usable ($DRY_GH) — required for profile '$PROFILE'." >&2
        exit 1
    fi
    # EXIT 1 FROM BOTH CALLERS. close_target_check distinguishes "no target"
    # (1) from "target unreadable" (2) in its RETURN so each caller can say
    # which happened, but the driver's documented preflight failure is exit 1
    # and exit >= 2 already means parked elsewhere. The distinction lives in
    # the message, not the status, or the same config would leave a dry run
    # with 2 and a real run with 1.
    close_target_check "$DRY_CAN_OPEN_PR" || exit 1
    exit 0
fi

# ── Parked-run resume (FR-4..FR-7): artifact-based, no bypass flags ──

resolve_escalation() {
    # resolve_escalation <esc-file> <note> [person]
    # `person` when a /review-decide decision resolves it; otherwise the
    # driver saw the cause gone on --resume.
    # Atomic and CHECKED: the drain loop's progress guarantee rests on this
    # rewrite actually landing — a silent failure would hand the same
    # escalation back to the next scan, repeating its arm's side effects
    # (reviewer invocations, commits) without bound. Temp-write in the SAME
    # directory so the mv is a rename, then verify the record says resolved.
    local esc_file="$1" note="$2" by="${3:-driver}" tmp
    if ! tmp=$(mktemp "${esc_file}.XXXXXX"); then
        echo "[auto-build] ERROR: cannot create a temp file beside $esc_file" >&2
        return 1
    fi
    if ! jq --arg t "$(now_iso)" --arg note "$note" --arg by "$by" \
        '.resolved = true | .resolved_at = $t | .resolution = $note | .resolved_by = $by' "$esc_file" > "$tmp"; then
        rm -f "$tmp" 2>/dev/null || true
        echo "[auto-build] ERROR: could not rewrite $esc_file as resolved" >&2
        return 1
    fi
    if ! mv "$tmp" "$esc_file"; then
        rm -f "$tmp" 2>/dev/null || true
        echo "[auto-build] ERROR: could not move the resolved record into place at $esc_file" >&2
        return 1
    fi
    if [[ "$(jq -r '.resolved' "$esc_file" 2>/dev/null)" != "true" ]]; then
        echo "[auto-build] ERROR: $esc_file still reads resolved=false after the rewrite" >&2
        return 1
    fi
    # Deliberately NOT set_status "resumed" here: this resolves ONE record,
    # and the run's status may only say resumed once the whole escalation
    # stack is drained — a crash between a nested child's resolution and
    # the parent's rescan would otherwise leave status=resumed over an
    # unresolved parent, and the next --resume would skip it entirely.
    # resume_parked publishes the status after its drain loop empties.
    journal "resumed" "$note"
    notify "resumed" "$note"
    return 0
}

refuse_resume() {
    echo "Error: cannot resume — $1" >&2
    exit 1
}

# ── #190 D2: resume a terminated run at the review step ───────
# Three of five real unattended runs ended terminated_policy at the
# first review round with a green build commit on the branch, and the
# recovery that landed run 5 was a review-only round run by hand over
# that commit. terminated_resumable says whether the driver may do the
# same: the reason is one where the fix is outside the frozen contract
# (a provider, a breaker), the history does not refuse (a contract
# that froze no evaluator cannot gain one), the phase's last commit is
# still the branch head (nothing was rebuilt or rebased under the
# contract), and the frozen base is still that commit's ancestor.
# Admission — the probe included — runs again before anything is paid
# for. A cap, an accounting, a runner or an origin termination needs a
# fresh run, as before.
terminated_resumable() {
    local reason history phase last_commit head base
    reason=$(state_get '.disposition_reason // empty')
    case "$reason" in
        provider_unavailable|review_breaker|review_inconclusive|review_oversized|review_unmeasurable|review_independence) ;;
        *)
            echo "termination reason '${reason:-unknown}' has no resume arm (a cap, an accounting, a runner or an origin termination needs a fresh run: $(_iso_fresh_cmd))"
            return 1 ;;
    esac
    if [[ ! -f "$LEDGER_DIR/termination.json" ]]; then
        echo "the ledger has no termination.json to resume from; start a fresh run"
        return 1
    fi
    history=$(jq -c '.history // null' "$LEDGER_DIR/termination.json" 2>/dev/null || echo null)
    local why
    if ! why=$(escalation_resumable "$reason" "$history"); then
        printf '%s\n' "$why"
        return 1
    fi
    phase=$(state_get '.current_phase // 0')
    last_commit=$(state_get ".phases[\"$phase\"].commits[-1] // empty")
    if [[ -z "$last_commit" ]]; then
        echo "phase $phase has no build commit to resume from; start a fresh run"
        return 1
    fi
    # Both sides canonical full SHAs: the ledger's value and the branch
    # ref resolved by the same git (DeepSeek's review of D2).
    last_commit=$(git -C "$PROJECT_DIR" rev-parse --verify -q "${last_commit}^{commit}" 2>/dev/null || echo "")
    head=$(git -C "$PROJECT_DIR" rev-parse --verify -q "refs/heads/$BRANCH_NAME" 2>/dev/null || echo "")
    if [[ -z "$last_commit" || -z "$head" || "$head" != "$last_commit" ]]; then
        echo "branch '$BRANCH_NAME' is at ${head:0:12} but phase $phase's last commit is ${last_commit:0:12}; the frozen contract no longer describes the head — start a fresh run"
        return 1
    fi
    base=$(state_get '.branch_base_ref // empty')
    if [[ -z "$base" ]]; then
        echo "the ledger records no frozen base (branch_base_ref), so the contract cannot be checked against the head; start a fresh run"
        return 1
    fi
    if ! git -C "$PROJECT_DIR" merge-base --is-ancestor "$base" "$head" 2>/dev/null; then
        echo "the frozen base ${base:0:12} is no longer an ancestor of the branch head; start a fresh run"
        return 1
    fi
    return 0
}

# unique_sibling <path> — <path> itself, or <path>-<n> when it exists
# (a second resume within the same second must not collide).
unique_sibling() {
    local want="$1" n=1
    while [[ -e "$want" ]]; do want="$1-$n"; n=$((n + 1)); done
    printf '%s' "$want"
}

# resume_terminated — the ledger keeps every artifact of the
# termination under a dated name; the outcome is reopened; the review
# loop of the phase starts fresh (its state belonged to the failed
# round); run_phase then resumes at review because the build commit
# exists. Journaled as `resumed`, so the Runs tab lists the decision.
resume_terminated() {
    # Called after preflight: step 0 decided, and branch binding,
    # prerequisites and every preflight gate have passed since. The
    # decision is re-checked here so the ledger is never reopened on a
    # stale one. This is the FIRST write; a refusal anywhere earlier
    # left the termination untouched.
    local why
    if ! why=$(terminated_resumable); then
        refuse_resume "the run stopped being resumable between admission and dispatch: $why"
    fi
    local reason stamp term triage
    reason=$(state_get '.disposition_reason // empty')
    if [[ "$reason" == "review_independence" ]]; then
        local _ri_tmp
        _ri_tmp=$(mktemp)
        jq --slurpfile live "$CONFIG_PATH" \
            '.review.allow_same_model = (($live[0].review // {}).allow_same_model // null)' \
            "$CONFIG_SNAPSHOT" > "$_ri_tmp" && mv "$_ri_tmp" "$CONFIG_SNAPSHOT"
    fi
    stamp=$(now_epoch)
    term=$(unique_sibling "$LEDGER_DIR/termination-$stamp.json")
    mv "$LEDGER_DIR/termination.json" "$term"
    if [[ -f "$LEDGER_DIR/triage-report.md" ]]; then
        triage=$(unique_sibling "$LEDGER_DIR/triage-report-$stamp.md")
        mv "$LEDGER_DIR/triage-report.md" "$triage"
    fi
    if [[ -d "$PROJECT_DIR/.cct/review" ]]; then
        local _stale
        _stale=$(unique_sibling "$PROJECT_DIR/.cct/review-stale-$stamp")
        mv "$PROJECT_DIR/.cct/review" "$_stale"
        journal "review_state_reset" "review state of the terminated round set aside at ${_stale#$PROJECT_DIR/}; the review step starts a fresh loop"
    fi
    # "resumed" is the driver's in-progress status for a continued run
    # (the same value the milestone resume uses); the review step that
    # follows writes terminated_policy again if it must.
    state_set '.outcome = null | .disposition_reason = null | .updated = $t' --arg t "$(now_iso)"
    set_status "resumed"
    journal "resumed" "after terminated_policy ($reason): the phase's build commit is the branch head and admission passed again — the review step runs again (#190 D2); the termination is kept as $(basename "$term")"
    echo "[auto-build] resuming at the review step after terminated_policy ($reason)" >&2
}

# commit_parked_review_record <phase>: an origin_gate stop after a phase's
# review had finished leaves that phase's review record uncommitted, and the
# clean-worktree check refused every --resume (issue #629). The resume
# commits the file the ledger names and collaboration/build-review.md, and
# nothing else, on the run's own branch only. Nothing pending commits
# nothing; another branch or a git failure refuses the resume with the stop
# unresolved. So does a ledger that names anything but a review record of
# this phase in collaboration/, or one reached through a symbolic link: the
# commit must never take a file of the owner's. The driver writes the path
# relative to the project; an absolute one inside it is put in that form.
commit_parked_review_record() {
    local n="$1" named rec cur rc=0 collab="$SPEC_REL/collaboration"
    named=$(state_get ".phases[\"$n\"].review_record // empty")
    [[ -n "$named" ]] || return 0
    rec="${named#"$PROJECT_DIR"/}"
    if [[ "${rec%/*}" != "$collab" || -L "$PROJECT_DIR/$collab" || -L "$PROJECT_DIR/$rec" ]] \
        || [[ "${rec##*/}" != "build-review-phase-$n.md" && "${rec##*/}" != "build-review-phase-$n-rerun-"*.md ]]; then
        refuse_resume "the ledger names '$named' as phase $n's review record, which is not a review record of that phase in $collab/ (or is a symbolic link), so nothing was committed — the origin_gate stop stays unresolved; correct .phases[\"$n\"].review_record in $STATE, then --resume"
    fi
    [[ "$rec" == "$named" ]] || state_set '.phases[$p].review_record = $r' --arg p "$n" --arg r "$rec"
    cur=$(git -C "$PROJECT_DIR" rev-parse --abbrev-ref HEAD 2>/dev/null || true)
    [[ "$cur" == "$BRANCH_NAME" ]] || refuse_resume "not on the run's branch $BRANCH_NAME (HEAD: ${cur:-unknown}), so phase $n's review record $rec cannot be committed — the origin_gate stop stays unresolved; check out $BRANCH_NAME, then --resume"
    driver_commit "docs($FEATURE_ID): phase $n review record [auto-build]" \
        "$PROJECT_DIR/$rec" "$SPEC_DIR/collaboration/build-review.md" || rc=$?
    case $rc in
        0)
            state_set '.phases[$p].commits += [$sha]' --arg p "$n" --arg sha "$COMMIT_SHA"
            # The line names what the commit holds, read from it: the named
            # record may have been missing, or build-review.md.
            local held="" path absent="" found=0
            while IFS= read -r path; do
                [[ -n "$path" ]] || continue
                held="${held:+$held and }$path"
                [[ "$path" == "$rec" ]] && found=1
            done < <(changed_names diff-tree --no-commit-id -r "$COMMIT_SHA")
            [[ $found -eq 1 || -e "$PROJECT_DIR/$rec" ]] \
                || absent="; the named record $rec was not there to commit"
            [[ -n "$held" ]] || held="(the commit's paths could not be read)"
            journal "review_record_committed" "phase $n: $held committed ($COMMIT_SHA) on the resume after origin_gate$absent"
            echo "[auto-build] committed phase $n's review files left by the origin_gate stop: $held ($COMMIT_SHA)$absent" >&2
            ;;
        # Nothing to commit: the record is already committed. Another dirty
        # path is refused later by the clean-worktree check, not here.
        1) ;;
        *) refuse_resume "could not commit phase $n's review record $rec (git failure) — the origin_gate stop stays unresolved; fix the repository state, then --resume" ;;
    esac
}

# Decisions are single-use: consumed (archived to the escalation dir) the
# moment they resolve a breaker, so a later breaker can never reuse one.
consume_review_decision() {
    # consume_review_decision <esc-id>
    local esc_id="$1" dec="$PROJECT_DIR/.cct/review/decision.json"
    mv "$dec" "$LEDGER_DIR/escalations/decision-$esc_id.json" 2>/dev/null || rm -f "$dec"
}

# Restart BOTH wall-clock guards after a successful resume (#205, #210).
#
# Parking and milestone pauses exist to invite human intervention, and every
# reason for one needs work measured in tens of minutes: fixing provider
# config, resolving an origin divergence, reviewing a milestone. Billing that
# turnaround against a run budget killed real runs — one died at "17886s of
# 14400s" having done ~25 minutes of actual work, and a stale review clock
# tripped its breaker before a single round could run.
#
# ONE implementation, called from EVERY successful resume path:
#   - resume_parked()          (status: parked)
#   - the milestone-paused arm (status: milestone-paused)
# The milestone path was the hole left by #210's first cut: it bypasses
# resume_parked() entirely, so a human signing off a milestone slowly could
# still have the next phase's first check_caps() trip on a stale clock.
# Keeping the reset in a helper is what stops the two paths — and the two
# guards — drifting apart again.
# escalations_scan: print the newest UNRESOLVED escalation file (empty if
# none). Durable state must fail CLOSED: a record that cannot be parsed as
# an object with a boolean .resolved is corruption, not resolution — and a
# GAP in the sequence (esc-2 missing while esc-3 exists) hides everything
# above it from the sequential scan. Both refuse (rc 1) rather than let a
# damaged nested record silently bypass a live coverage parent.
escalations_scan() {
    local i=1 esc newest=""
    while [[ -f "$LEDGER_DIR/escalations/esc-$i.json" ]]; do
        esc="$LEDGER_DIR/escalations/esc-$i.json"
        case "$(jq -r 'if type == "object" and (.resolved | type == "boolean")
                       then (.resolved | tostring) else "invalid" end' "$esc" 2>/dev/null)" in
            true)  ;;
            false) newest="$esc" ;;
            *)
                echo "[auto-build] ERROR: escalation record $esc is unreadable or lacks a boolean .resolved — refusing to treat corruption as resolution" >&2
                return 1
                ;;
        esac
        i=$((i + 1))
    done
    local top=$((i - 1)) f n
    for f in "$LEDGER_DIR/escalations"/esc-*.json; do
        [[ -e "$f" ]] || continue
        n=$(basename "$f" .json); n=${n#esc-}
        [[ "$n" =~ ^[0-9]+$ ]] || continue
        if (( n > top )); then
            echo "[auto-build] ERROR: escalation records are gapped — esc-$((top + 1)) is missing while esc-$n exists; the sequence cannot be trusted" >&2
            return 1
        fi
    done
    printf '%s' "$newest"
    return 0
}

resume_parked() {
    # Drain EVERY unresolved escalation, newest first; resolution is
    # derived from human-produced artifacts only. Falls through on
    # success. Draining matters because an escalation can NEST: a breaker
    # raised inside a coverage recovery review (review_breaker,
    # provider_unavailable, …) parks with a newer escalation while the
    # coverage escalation is still unresolved. Resolving only the newest
    # and falling through would skip the parent's recovery review
    # entirely — the loop re-scans instead, so the parent coverage arm
    # (recovery review included) re-runs before execution continues.
    local _drained=0
    while :; do
    local esc_file
    esc_file=$(escalations_scan) \
        || refuse_resume "escalation records are corrupt or gapped — inspect $LEDGER_DIR/escalations/ (nothing was auto-resolved)"
    if [[ -z "$esc_file" ]]; then
        [[ $_drained -gt 0 ]] && break
        refuse_resume "run is parked but no unresolved escalation record found; inspect $LEDGER_DIR/escalations/"
    fi
    _drained=$((_drained + 1))
    local reason phase
    reason=$(jq -r '.reason' "$esc_file")
    phase=$(jq -r '.phase' "$esc_file")

    case "$reason" in
        review_breaker)
            local dec="$PROJECT_DIR/.cct/review/decision.json"
            local btf="$PROJECT_DIR/.cct/review/breaker-tripped.json"
            # #233: a crash (or any dispose that never reached a breaker
            # writer) parks review_breaker with NEITHER artifact. The old
            # refusal sent the human to /review-decide, which then said
            # "nothing to decide" — a deadlock. Name the actual state and
            # the actual ways out.
            if [[ ! -f "$dec" && ! -f "$btf" ]]; then
                local _rb_detail
                _rb_detail=$(jq -r '.detail // ""' "$esc_file")
                if [[ "$_rb_detail" =~ review\ runner\ exited\ [0-9]+ ]]; then
                    refuse_resume "this review_breaker is a runner-crash park ('$_rb_detail') with no breaker artifact — review state may be inconsistent. Start a fresh attended run (safest), or run /review-decide retry: it reconstructs the breaker context from this escalation, resets the review loop clock, and bumps the attempt"
                fi
                refuse_resume "review breaker pending but .cct/review/breaker-tripped.json is missing — run /review-decide approve|reject|retry; it reconstructs the breaker context from the unresolved escalation and records the provenance"
            fi
            [[ -f "$dec" ]] || refuse_resume "review breaker pending — run /review-decide approve|reject|retry in a copilot session first"
            # #233 (review round 2): a RECONSTRUCTED decision must be bound
            # to the escalation this resume is resolving — with two parked
            # features, a decision reconstructed from one could otherwise
            # resolve the other.
            local _dec_prov
            _dec_prov=$(jq -r '.reconstructed_from // empty' "$dec" 2>/dev/null)
            if [[ -n "$_dec_prov" ]]; then
                if [[ "$(basename "$_dec_prov")" != "$(basename "$esc_file")" ]] \
                   || [[ "$_dec_prov" != *"/$FEATURE_ID/"* ]]; then
                    refuse_resume "decision.json was reconstructed from '$_dec_prov' but this resume is resolving '$esc_file' (feature $FEATURE_ID) — mismatched provenance. Remove .cct/review/decision.json and rerun /review-decide for this feature"
                fi
            fi
            local decision
            decision=$(jq -r '.decision // empty' "$dec")
            case "$decision" in
                approve)
                    [[ "$(jq -r '.bypass // false' "$PROJECT_DIR/.cct/review/loop-summary.json" 2>/dev/null)" == "true" ]] \
                        || refuse_resume "decision is approve but no bypass loop-summary.json exists; rerun /review-decide approve"
                    # Single-use, phase-scoped approval (FR-5). The approval
                    # mark and the escalation resolution are ONE logical
                    # transaction: run_review_loop grants a bypass off a
                    # nonempty bypass_approved alone, so a failed resolution
                    # must not strand the mark — that would authorize a
                    # bypass whose escalation still reads unresolved. Both
                    # durable writes succeed before the single-use decision
                    # is consumed; on failure the mark is compensated away
                    # and the decision survives for a retry.
                    state_set '.phases[$p].bypass_approved = $e' \
                        --arg p "$phase" --arg e "$(basename "$esc_file" .json)" \
                        || refuse_resume "could not record the phase-scoped approval in state.json — the decision was NOT consumed; fix the ledger and rerun --resume"
                    if ! resolve_escalation "$esc_file" "review breaker approved for phase $phase (human bypass)" person; then
                        state_set '.phases[$p].bypass_approved = null' --arg p "$phase" \
                            || echo "[auto-build] ERROR: could not roll back .phases[$phase].bypass_approved — clear it manually before resuming" >&2
                        refuse_resume "review breaker approved, but the escalation could not be marked resolved — the approval was rolled back and the decision was NOT consumed; fix $LEDGER_DIR/escalations/ and rerun --resume"
                    fi
                    consume_review_decision "$(basename "$esc_file" .json)"
                    ;;
                reject)
                    # Resolution FIRST, and checked: this arm exits before
                    # the drain's progress verification, so an unchecked
                    # failure here would consume the human's decision and
                    # report a clean abort while the escalation stays
                    # unresolved. On failure the decision is deliberately
                    # NOT consumed — the reject is retryable as-is.
                    resolve_escalation "$esc_file" "review breaker rejected by human — run aborted" person \
                        || refuse_resume "review breaker rejected, but the escalation could not be marked resolved — the decision was NOT consumed; fix $LEDGER_DIR/escalations/ and rerun --resume"
                    consume_review_decision "$(basename "$esc_file" .json)"
                    set_status "aborted"
                    write_run_report
                    echo "[auto-build] Review REJECTED via /review-decide. Run aborted; branch and ledger left for inspection.$RUN_REPORT_NOTE" >&2
                    exit 0
                    ;;
                retry)
                    # Runner retry semantics live in .cct/review/state.json
                    # (attempt incremented, loop_start reset by /review-decide);
                    # run_review_loop reuses that state without re-init.
                    # Resolution BEFORE consumption, checked (same as reject).
                    resolve_escalation "$esc_file" "review breaker retry approved (phase $phase)" person \
                        || refuse_resume "review breaker retry approved, but the escalation could not be marked resolved — the decision was NOT consumed; fix $LEDGER_DIR/escalations/ and rerun --resume"
                    consume_review_decision "$(basename "$esc_file" .json)"
                    ;;
                *) refuse_resume "unrecognized decision '$decision' in .cct/review/decision.json" ;;
            esac
            ;;
        origin_gate)
            local oe=0
            bash "$SCRIPT_DIR/check-origin-alignment.sh" "$FEATURE_ID" >/dev/null 2>&1 || oe=$?
            [[ $oe -le 1 ]] || refuse_resume "origin still misaligned (exit $oe) — produce a fresh aligned origin-alignment record or commit origin-divergence.md (rescope/restart/document-divergence is your call, never the driver's)"
            commit_parked_review_record "$phase"
            resolve_escalation "$esc_file" "origin gate cleared (exit $oe)"
            ;;
        provider_unavailable)
            # #242 FR-9: a conformance-scoped park is about the frozen
            # EVALUATOR, not the gating reviewer. Re-check exactly the
            # contract that parked it (round-10 finding 6) — resolution,
            # the conformance_command capability, and health.
            local pu_scope pu_eval
            pu_scope=$(jq -r '.history.provider_scope // "reviewer"' "$esc_file" 2>/dev/null || echo "reviewer")
            if [[ "$pu_scope" == "evaluator" ]]; then
                pu_eval=$(jq -r '.history.evaluator // empty' "$esc_file" 2>/dev/null || echo "")
                [[ -n "$pu_eval" ]] || refuse_resume "this run's frozen contract requires runtime conformance but froze NO evaluator — a frozen contract cannot gain one; add verification.conformance and start a fresh run"
                local pu_toml="${CCT_PROVIDER_PROFILE:-$(cct_home_path providers.toml)}" pu_note
                if pu_note=$(cct_home_unmigrated_note "$pu_toml"); then refuse_resume "$pu_note"; fi
                grep -o '^\[providers\.[^]]*' "$pu_toml" 2>/dev/null | sed 's/^\[providers\.//' | grep -qxF "$pu_eval" \
                    || refuse_resume "frozen evaluator '$pu_eval' still does not resolve in $pu_toml — configure that exact provider, then --resume"
                local pu_cmd pu_hc
                pu_cmd=$(vg_toml_get "$pu_toml" "providers.$pu_eval" "conformance_command")
                pu_hc=$(vg_toml_get "$pu_toml" "providers.$pu_eval" "healthcheck")
                [[ -n "$pu_cmd" && "$pu_cmd" == *"{review_request}"* ]] \
                    || refuse_resume "frozen evaluator '$pu_eval' still declares no usable conformance_command (with the {review_request} placeholder) — reviewer health is not conformance capability"
                if [[ -n "$pu_hc" ]]; then
                    local pu_rc=0
                    ca_run_bounded 30 "$pu_hc" || pu_rc=$?
                    [[ $pu_rc -eq 0 ]] || refuse_resume "frozen evaluator '$pu_eval' still fails its healthcheck (status $pu_rc) — fix the provider service, then --resume"
                fi
                resolve_escalation "$esc_file" "frozen evaluator '$pu_eval' resolves, declares conformance_command, and is healthy again"
            else
                local health_args=(--provider "$GATING_REVIEWER")
                [[ -n "${CCT_PROVIDER_PROFILE:-}" ]] && health_args=(--profile "$CCT_PROVIDER_PROFILE" "${health_args[@]}")
                local hnote
                if hnote=$(cct_home_unmigrated_note "${CCT_PROVIDER_PROFILE:-$(cct_home_path providers.toml)}"); then refuse_resume "$hnote"; fi
                bash "$SCRIPT_DIR/providers-health.sh" "${health_args[@]}" >/dev/null 2>&1 \
                    || refuse_resume "gating reviewer chain still unhealthy — fix providers.toml or the provider service, then --resume"
                resolve_escalation "$esc_file" "reviewer chain healthy again"
            fi
            ;;
        review_unmeasurable)
            # The phase diff could not be measured, so no reviewer ran
            # (#676). Resume only once the diff can be measured; the review
            # loop re-measures and continues (or stops as review_oversized).
            local ru_base ru_lines
            ru_base=$(jq -r '.history.base_ref // empty' "$esc_file" 2>/dev/null)
            [[ -n "$ru_base" ]] || ru_base=$(state_get ".phases[\"$phase\"].review_base_ref // .phases[\"$phase\"].phase_base_ref // empty")
            if ! ru_lines=$(review_diff_line_count "$ru_base"); then
                refuse_resume "the phase $phase diff against '${ru_base:-unknown}' still could not be measured — check the phase base ref and the repository state, then --resume"
            fi
            resolve_escalation "$esc_file" "review diff measurable: $ru_lines lines"
            ;;
        review_oversized)
            # The phase diff was over the review limit, so no reviewer ran
            # (#669). Resume only once the diff fits the limit in force at
            # this resume (CCT_REVIEW_DIFF_MAX_LINES on the command, or the
            # frozen config); the review loop re-measures and continues.
            local ro_base ro_lines=""
            ro_base=$(state_get ".phases[\"$phase\"].review_base_ref // .phases[\"$phase\"].phase_base_ref // empty")
            ro_lines=$(review_diff_line_count "$ro_base") || ro_lines=""
            if [[ -z "$ro_lines" ]]; then
                refuse_resume "the phase $phase diff against '${ro_base:-unknown}' could not be measured; fix the repository state, then --resume"
            fi
            if (( ro_lines > REVIEW_DIFF_MAX_LINES )); then
                refuse_resume "the phase $phase diff is still $ro_lines lines against the review limit of $REVIEW_DIFF_MAX_LINES lines ($REVIEW_DIFF_MAX_LINES_SOURCE) — split the task group into smaller phases or raise the limit with CCT_REVIEW_DIFF_MAX_LINES=<lines> on this --resume command (review.diff_max_lines in automation.json applies to a new run), then --resume"
            fi
            resolve_escalation "$esc_file" "review diff fits the limit: $ro_lines lines <= $REVIEW_DIFF_MAX_LINES ($REVIEW_DIFF_MAX_LINES_SOURCE)"
            ;;
        review_independence)
            # Refresh only the owner's independence exception from the live
            # automation.json; providers.toml is read fresh by the runner, and
            # the rest of the frozen review contract stays frozen. If models
            # are still not independent (or R3), the review step stops again.
            local tmp
            tmp=$(mktemp)
            jq --slurpfile live "$CONFIG_PATH" \
                '.review.allow_same_model = (($live[0].review // {}).allow_same_model // null)' \
                "$CONFIG_SNAPSHOT" > "$tmp" && mv "$tmp" "$CONFIG_SNAPSHOT"
            resolve_escalation "$esc_file" "review independence settings refreshed from automation.json (providers.toml read fresh); the review runs again"
            ;;
        review_inconclusive)
            # The reviewer could not judge (run 6: a truncated diff). The
            # operator fixes the cause outside the run — the diff limit,
            # the provider — and resumes; the phase's build commit exists,
            # so run_phase resumes at review with a fresh loop (the
            # INCONCLUSIVE round's state is set aside, never continued).
            local ri_args=(--provider "$GATING_REVIEWER")
            [[ -n "${CCT_PROVIDER_PROFILE:-}" ]] && ri_args=(--profile "$CCT_PROVIDER_PROFILE" "${ri_args[@]}")
            bash "$SCRIPT_DIR/providers-health.sh" "${ri_args[@]}" >/dev/null 2>&1 \
                || refuse_resume "gating reviewer chain unhealthy — fix providers.toml or the provider service, then --resume"
            if [[ -d "$PROJECT_DIR/.cct/review" ]]; then
                local _ri_stale
                _ri_stale=$(unique_sibling "$PROJECT_DIR/.cct/review-stale-$(now_epoch)")
                mv "$PROJECT_DIR/.cct/review" "$_ri_stale"
                journal "review_state_reset" "review state of the inconclusive round set aside at ${_ri_stale#$PROJECT_DIR/}; the review runs again"
            fi
            resolve_escalation "$esc_file" "reviewer chain healthy; the review runs again over the same build commit (diff limit: $REVIEW_DIFF_MAX_LINES lines, $REVIEW_DIFF_MAX_LINES_SOURCE)"
            ;;
        runner_error)
            # A runner crash can leave findings newer than state.json. Do not
            # resume from that ambiguous boundary; surface the evidence saved
            # by run_review_loop instead of falling through to the generic
            # unknown-reason refusal.
            local crash_round crash_findings
            crash_round=$(jq -r '.history.crashed_before_round // "?"' "$esc_file" 2>/dev/null || echo "?")
            crash_findings=$(jq -r '.history.findings_file // empty' "$esc_file" 2>/dev/null || echo "")
            refuse_resume "runner crash is not resumable because review state may be inconsistent (attempted round $crash_round; findings: ${crash_findings:-none}). Resolve the runner error and start a fresh attended run"
            ;;
        coverage_gate|conformance_gate|hill_chart_error)
            # Human raised the coverage, fixed the tooling, fixed the app,
            # or repaired the hill chart (#242: one arm, several reason
            # labels — the recovery contract is identical and the parked
            # step re-runs on the resumed path). The gate itself re-runs on
            # the resumed path — landing parks re-reach the landing gate,
            # phase parks re-enter at the gate; a hill_chart_error park
            # (#405) re-enters at the coverage gate and the chart write runs
            # again, skipping scopes it had already moved.
            [[ -z "$(git -C "$PROJECT_DIR" status --porcelain | grep -v '^?? \.cct/')" ]] \
                || refuse_resume "worktree is dirty — commit your fix first, then --resume"
            # Review binds to COMMITS, not phases. The park recorded the
            # HEAD carrying the last PASS; anything committed past it —
            # the coverage fix, or whatever rode along with it — needs its
            # own PASS before the gate may rerun, or the recovery arm
            # becomes a lane for unreviewed code to land.
            local cg_parked cg_cur
            cg_parked=$(jq -r '.history.parked_head // empty' "$esc_file")
            [[ -n "$cg_parked" ]] || refuse_resume "escalation lacks parked_head — cannot bind the recovery to the reviewed commit; start a fresh run"
            cg_cur=$(git -C "$PROJECT_DIR" rev-parse HEAD)
            if [[ "$cg_cur" != "$cg_parked" ]]; then
                echo "[auto-build] coverage recovery: reviewing delta ${cg_parked:0:8}..${cg_cur:0:8} before the gate reruns" >&2
                # This review runs BEFORE run_phase assigns CURRENT_PHASE:
                # a breaker inside it would otherwise park stamped phase 0,
                # and a /review-decide approve would store its bypass under
                # the wrong phase — rejected as mis-scoped on re-entry.
                CURRENT_PHASE="$phase"
                run_review_loop "$phase" "$cg_parked" \
                    "$LEDGER_DIR/phase-$phase/coverage-recovery-$(basename "$esc_file" .json)"
                # The PASS rewrote the tracked review artifact
                # (collaboration/build-review.md). The normal phase path
                # commits it in phase_gate; this path owns that duty
                # itself, or the clean-worktree preflight right after
                # resume refuses a run whose escalation is already
                # resolved — a wedged ledger. rc 1 means "nothing changed"
                # (a byte-identical artifact) and may continue; a real git
                # failure (rc >= 2) must leave the escalation unresolved.
                local _cg_commit_rc=0
                driver_commit "docs($FEATURE_ID): coverage recovery review artifact [auto-build]" "$SPEC_DIR" || _cg_commit_rc=$?
                if [[ $_cg_commit_rc -ge 2 ]]; then
                    refuse_resume "could not commit the recovery review artifact (git failure) — the coverage escalation stays unresolved; fix the repository state, then --resume"
                fi
                journal "coverage_recovery_reviewed" "delta ${cg_parked:0:8}..${cg_cur:0:8} passed review"
                reviewed_head_set "$cg_parked"
            fi
            resolve_escalation "$esc_file" "coverage gate retry after manual fix (phase $phase)"
            ;;
        test_failure|build_session_error|git_anomaly)
            [[ -z "$(git -C "$PROJECT_DIR" status --porcelain | grep -v '^?? \.cct/')" ]] \
                || refuse_resume "worktree is dirty — commit your manual fix first, then --resume"
            local probe_log
            probe_log=$(mktemp)
            run_tests "$probe_log" || refuse_resume "test.command still failing (log: $probe_log) — fix, commit, then --resume"
            # Artifact-commit parks (phase review artifact, automation
            # summary) fire AFTER review, and on resume the phase re-run
            # skips both build and review — so the manual recovery commit
            # is otherwise a lane for unreviewed code. When the park
            # recorded the reviewed HEAD, a moved HEAD gets its own PASS
            # before anything reruns — the same commit-bound invariant as
            # coverage recovery. Legacy git_anomaly parks (no parked_head)
            # fire pre-review and keep their existing semantics.
            # Missing KEY = a legacy pre-review park (old semantics apply).
            # Present-but-empty VALUE = a review-bound park whose HEAD
            # capture failed — that must fail CLOSED, not degrade into the
            # legacy arm: git failure is exactly git_anomaly's domain.
            local ga_parked ga_cur
            if jq -e '.history | type == "object" and has("parked_head")' "$esc_file" >/dev/null 2>&1; then
                ga_parked=$(jq -r '.history.parked_head' "$esc_file")
                [[ -n "$ga_parked" && "$ga_parked" != "null" ]] \
                    || refuse_resume "this review-bound git_anomaly park has no valid parked_head — the recovery cannot be bound to the reviewed commit; start a fresh run"
            else
                ga_parked=""
            fi
            if [[ -n "$ga_parked" ]]; then
                ga_cur=$(git -C "$PROJECT_DIR" rev-parse HEAD)
                if [[ "$ga_cur" != "$ga_parked" ]]; then
                    # A review archive that failed after the phase review passed
                    # is still pending: build-review.md holds the original
                    # full-phase review. Archive it before the recovery review
                    # rewrites build-review.md for its delta, or the phase
                    # record would become the delta review.
                    complete_phase_review_archive "$phase" \
                        || refuse_resume "phase $phase has a pending review archive that could not be completed — the phase review record is not archived; fix the repository state, then --resume"
                    local _ga_arch_rc=0
                    driver_commit "docs($FEATURE_ID): phase $phase review record [auto-build]" "$SPEC_DIR" || _ga_arch_rc=$?
                    if [[ $_ga_arch_rc -ge 2 ]]; then
                        refuse_resume "could not commit the archived phase review record (git failure) — the escalation stays unresolved; fix the repository state, then --resume"
                    fi
                    echo "[auto-build] artifact recovery: reviewing delta ${ga_parked:0:8}..${ga_cur:0:8} before the parked step reruns" >&2
                    CURRENT_PHASE="$phase"
                    local _ga_esc _ga_attempt _ga_delta _ga_dir _ga_said="passed review"
                    _ga_esc=$(basename "$esc_file" .json)
                    _ga_attempt=$(state_get '.attempt_id // empty' 2>/dev/null || true)
                    _ga_attempt=${_ga_attempt:-$ATTEMPT_ID}
                    _ga_delta="$SPEC_DIR/collaboration/build-review-phase-$phase-artifact-recovery-$_ga_attempt-$_ga_esc.md"
                    _ga_dir="$LEDGER_DIR/phase-$phase/artifact-recovery-$_ga_esc"
                    # A review of this stop that ended, but whose record was
                    # not committed, is kept beside the one that runs now: the
                    # record is made from the review that ends here.
                    [[ ! -d "$_ga_dir/review" ]] || mv "$_ga_dir/review" "$(unique_sibling "$_ga_dir/review-earlier")" \
                        || refuse_resume "could not set aside the earlier artifact-recovery review in ${_ga_dir#"$PROJECT_DIR"/} — the escalation stays unresolved; fix the repository state, then --resume"
                    run_review_loop "$phase" "$ga_parked" "$_ga_dir"
                    if review_bypassed "$_ga_dir"; then
                        _ga_said="was accepted by a person through /review-decide approve, not reviewed to PASS"
                        compose_recovery_review_record "$phase" "$_ga_dir" "$ga_parked" "$ga_cur" > "$_ga_delta" || {
                            rm -f "$_ga_delta"
                            refuse_resume "could not write the artifact-recovery review record to ${_ga_delta#"$PROJECT_DIR"/} — the escalation stays unresolved; fix the repository state, then --resume"
                        }
                        journal "artifact_recovery_archived" "phase $phase: record of the accepted delta review composed at ${_ga_delta#"$PROJECT_DIR"/}"
                    elif ( cd "$PROJECT_DIR" && [[ -f "${CCT_REVIEW_COLLAB_DIR:-$SPEC_DIR/collaboration}/build-review.md" ]] ); then
                        # The directory run_review_loop has the runner write
                        # to, as for the landing review's record.
                        ( cd "$PROJECT_DIR" && cp "${CCT_REVIEW_COLLAB_DIR:-$SPEC_DIR/collaboration}/build-review.md" "$_ga_delta" ) \
                            || refuse_resume "could not archive the artifact-recovery review to ${_ga_delta#"$PROJECT_DIR"/} — the escalation stays unresolved; fix the repository state, then --resume"
                        journal "artifact_recovery_archived" "phase $phase: delta review archived at ${_ga_delta#"$PROJECT_DIR"/}"
                    fi
                    local _ga_commit_rc=0
                    driver_commit "docs($FEATURE_ID): artifact recovery review artifact [auto-build]" "$SPEC_DIR" || _ga_commit_rc=$?
                    if [[ $_ga_commit_rc -ge 2 ]]; then
                        refuse_resume "could not commit the artifact-recovery review (git failure) — the escalation stays unresolved; fix the repository state, then --resume"
                    fi
                    journal "artifact_recovery_reviewed" "delta ${ga_parked:0:8}..${ga_cur:0:8} $_ga_said"
                    reviewed_head_set "$ga_parked"
                fi
            fi
            # Issue #629: a stop before the phase commit, and the phase's
            # work committed by hand: the phase goes on from that commit
            # (recorded before the stop is resolved). A build session that
            # did not finish runs again.
            [[ "$reason" == "build_session_error" ]] \
                || resume_hand_work "$phase" "$(basename "$esc_file" .json)" "$probe_log"
            resolve_escalation "$esc_file" "$reason cleared: tests green after manual fix"
            ;;
        incomplete_phase)
            # #609: the owner either built the missing tasks or stated the
            # cut in tasks.md, and committed. With the session's work
            # committed, the file half of the check runs again against the
            # cut lines that count (the owner's resume is the decision on
            # anything the session said); the phase then resumes at its
            # review, which covers the owner's commits too. With no phase
            # commit, the work committed by hand is taken when it is the
            # whole phase (issue #629); otherwise the phase's build session
            # runs again.
            [[ -z "$(git -C "$PROJECT_DIR" status --porcelain | grep -v '^?? \.cct/')" ]] \
                || refuse_resume "worktree is dirty — commit the missing tasks or the owner's cut line first, then --resume"
            if [[ -n "$(state_get ".phases[\"$phase\"].build_commit // empty")" ]]; then
                local ip_log ip_gaps ip_base
                ip_log=$(mktemp)
                run_tests "$ip_log" || refuse_resume "test.command failing (log: $ip_log) — fix, commit, then --resume"
                ip_base=$(state_get ".phases[\"$phase\"].phase_base_ref // empty")
                # The live reading of rows and cuts; freeze_accepted_cuts below
                # records the same cut set for the reviewer and the summary.
                ip_gaps=$(phase_task_gaps "$phase" "$ip_base" | awk -F'\t' '$1 == "gap" { printf "task %s: %s; ", $2, $3 }')
                local ip_said
                ip_said=$(state_get ".phases[\"$phase\"].task_gaps.session_note // empty")
                [[ -z "$ip_gaps" ]] \
                    || refuse_resume "phase $phase still leaves files its task rows name unchanged (${ip_gaps%; }) — build them and commit, or state the owner's cut in $SPEC_REL/tasks.md ('<!-- cut: tasks N,M (owner, YYYY-MM-DD) -->') and commit, then --resume${ip_said:+. The build session had also said: $ip_said}"
                state_set '.phases[$p].task_check = "owner_resolved"' --arg p "$phase"
            else
                resume_hand_work "$phase" "$(basename "$esc_file" .json)"
            fi
            # Frozen on every resume (the check freezes again after a rerun
            # build session; DeepSeek round 3).
            freeze_accepted_cuts "$phase"
            resolve_escalation "$esc_file" "incomplete_phase resolved by the owner (phase $phase; owner-stated cuts: $(phase_cut_tasks "$phase" | paste -sd, - | grep . || echo none))"
            ;;
        cost_accounting_failed)
            # An invocation happened and its cost could NOT be written to
            # the ledger, so recorded spend understates real spend by an
            # unknown amount. cap_exceeded's arm would compare that
            # understated total against a cap and clear itself instantly
            # (round-18 finding 1) — the unpaid invocation would simply
            # disappear. There is no safe automatic recovery: the ledger
            # is the only record, and it refused the write.
            refuse_resume "this run's ledger could not record an invocation's cost, so recorded spend understates real spend and caps cannot be enforced on it. Fix the ledger/disk problem and start a FRESH run (a resumed run would silently forgive the unrecorded spend)"
            ;;
        cap_exceeded)
            # Re-read caps (and phase cap) from the live config into the
            # frozen snapshot; the wall-clock guard restarts on human resume.
            local tmp
            tmp=$(mktemp)
            jq --slurpfile live "$CONFIG_PATH" \
                '.caps = ($live[0].caps // .caps) |
                 .phases.max_phases = ($live[0].phases.max_phases // .phases.max_phases)' \
                "$CONFIG_SNAPSHOT" > "$tmp" && mv "$tmp" "$CONFIG_SNAPSHOT"
            CAP_WALL_CLOCK=$(cfg '.caps.wall_clock_sec' '14400')
            CAP_COST=$(cfg '.caps.cost_usd' '25')
            MAX_PHASES="${MAX_PHASES_ARG:-$(cfg '.phases.max_phases' '8')}"
            state_set '.caps.max_cost_usd = ($c | tonumber) | .caps.max_wall_clock_sec = ($w | tonumber) | .caps.max_phases = ($m | tonumber) | .totals.started_epoch = ($now | tonumber)' \
                --arg c "$CAP_COST" --arg w "$CAP_WALL_CLOCK" --arg m "$MAX_PHASES" --arg now "$(now_epoch)"
            local spent
            spent=$(state_get '.totals.cost_usd')
            if awk -v s="$spent" -v c="$CAP_COST" 'BEGIN { exit !(s >= c) }'; then
                refuse_resume "cost cap still exceeded (spent \$$spent, cap \$$CAP_COST) — raise caps.cost_usd in $CONFIG_PATH, then --resume"
            fi
            # A cap_exceeded stop between a passed phase review and the
            # phase gate leaves that review's record uncommitted; commit it
            # here so the clean-worktree preflight does not refuse the
            # resume (issue #629, with #666).
            commit_parked_review_record "$phase"
            resolve_escalation "$esc_file" "caps refreshed from config (cost \$$CAP_COST, wall ${CAP_WALL_CLOCK}s, phases $MAX_PHASES)"
            ;;
        pr_config)
            # Human added pr.closes (or an origin issue) — refresh the frozen
            # snapshot's pr block from the live config, then re-derive.
            local tmp
            tmp=$(mktemp)
            jq --slurpfile live "$CONFIG_PATH" '.pr = ($live[0].pr // .pr)' \
                "$CONFIG_SNAPSHOT" > "$tmp" && mv "$tmp" "$CONFIG_SNAPSHOT"
            local ids
            ids=$(derive_close_ids)
            [[ -n "$ids" ]] || refuse_resume "still no PR close target — set pr.closes in $CONFIG_PATH (and commit it) or add an origin issue to plan.md, then --resume"
            resolve_escalation "$esc_file" "PR close target available ($ids) — retrying PR step"
            ;;
        pr_precheck|pr_error)
            # The PR mechanics re-run at finalize; resolving lets the run reach
            # it again and re-gate (a still-broken state re-parks with fresh
            # diagnostics — fail-closed).
            resolve_escalation "$esc_file" "$reason cleared — retrying PR step at finalize"
            ;;
        merge_blocked)
            # Human enabled branch protection (or flipped merge.*) — refresh the
            # snapshot's merge block from live config, then let finalize re-arm.
            # A still-unprotected base re-parks (fail-closed).
            local tmp
            tmp=$(mktemp)
            jq --slurpfile live "$CONFIG_PATH" '.merge = ($live[0].merge // .merge)' \
                "$CONFIG_SNAPSHOT" > "$tmp" && mv "$tmp" "$CONFIG_SNAPSHOT"
            MERGE_ENABLED=$(cfg '.merge.enabled' 'false')
            MERGE_REQUIRE_PROTECTION=$(cfg '.merge.require_branch_protection' 'true')
            MERGE_METHOD=$(cfg '.merge.method' 'squash')
            validate_merge_method
            resolve_escalation "$esc_file" "merge gate resolved — retrying auto-merge at finalize"
            ;;
        *)
            refuse_resume "no automatic resolution for reason '$reason' — inspect $esc_file"
            ;;
    esac
    # Verified progress: every arm that reaches here believes it resolved
    # this escalation — prove the record agrees before rescanning, or the
    # next iteration selects the SAME one and repeats its side effects
    # (reviewer invocations, artifact commits) without bound.
    if [[ "$(jq -r '.resolved' "$esc_file" 2>/dev/null)" != "true" ]]; then
        refuse_resume "escalation $(basename "$esc_file" .json) was processed but could not be marked resolved — refusing rather than repeating its side effects; fix $LEDGER_DIR/escalations/ and rerun --resume"
    fi
    done  # drain loop — re-scan for older unresolved escalations

    # The stack is EMPTY — only now may the run's status say resumed.
    # Until this point it stays parked, so an interrupted drain re-enters
    # this dispatcher on the next --resume instead of walking past the
    # still-unresolved parent.
    set_status "resumed"

    # #205: restart the review LOOP wall-clock on a successful resume.
    #
    # `loop_start` was set once when review state was initialised and then
    # carried verbatim through every round, so the 900s guard counted the
    # time the run sat PARKED waiting for a human. Parking exists to invite
    # human intervention, and every park reason (provider_unavailable,
    # test_failure, origin_gate, git_anomaly, cap_exceeded) needs an action
    # that realistically takes longer than 15 minutes — so resuming from any
    # of them tripped the breaker INSTANTLY, before a single round ran, and
    # the human had to run /review-decide retry purely to clear a timer that
    # had measured their own thinking time.
    #
    # Every arm that reaches here resolved its escalation; refuse_resume
    # exits, so falling through means the resume genuinely succeeded.
    # Clock reset is handled by the single reset_run_clocks in the main
    # flow after resume dispatch, using the per-path CLOCK_ORIGIN.
}

# ── PR create / idempotent update (FR-3..FR-7, pr profile) ──


compose_pr_body() {
    # compose_pr_body <out-file> <closes-csv>
    local out="$1" closes="$2" id
    {
        echo "## Autonomous build — $FEATURE_ID"
        echo
        # #471: GitHub links a closing keyword only from the PR body and
        # commit messages, never the title; one line per close target.
        if [[ "$closes" == "none" ]]; then
            echo "This PR closes no issue (\`pr.closes: \"none\"\`)."
        else
            for id in ${closes//,/ }; do
                echo "Closes #$id"
            done
        fi
        echo
        echo "Built by \`scripts/auto-build-loop.sh\` under the \`$PROFILE\` profile."
        # #404: a bypassed phase is reported as bypassed, never folded
        # into "reviewed to PASS".
        # Counted from the ledger: DONE_COUNT is this run's phases, and a
        # --start-phase run would otherwise go negative.
        local bypassed="" reviewed completed p rec later="" d
        for p in $(jq -r '[.phases | to_entries[] | select(.value.status == "done") | .key] | sort_by(tonumber) | .[]' "$STATE" 2>/dev/null); do
            if review_bypassed "$LEDGER_DIR/phase-$p"; then bypassed="$bypassed$p"$'\n'; fi
        done
        completed=$(jq -r '[.phases[] | select(.status == "done")] | length' "$STATE" 2>/dev/null)
        [[ "$completed" =~ ^[0-9]+$ ]] || completed="$DONE_COUNT"
        reviewed=$(( completed - $(printf '%s\n' "$bypassed" | grep -c .) ))
        (( reviewed < 0 )) && reviewed=0
        if [[ -z "$bypassed" ]]; then
            echo "Branch \`$BRANCH_NAME\` — $completed phase(s) completed, each reviewed"
            echo "to PASS by the gating reviewer before the driver committed it."
        else
            echo "Branch \`$BRANCH_NAME\` — $completed phase(s) completed: $reviewed reviewed to PASS"
            echo "by the gating reviewer; the rest accepted on a human-approved bypass"
            echo "(\`/review-decide approve\`), each with its own record:"
            for p in $bypassed; do
                rec=$(phase_review_record_rel "$p") || return 1
                echo "- phase $p: bypassed (escalation $(state_get ".phases[\"$p\"].bypass_approved")) — \`$rec\`"
            done
        fi
        # The reviews filed under a phase that are not the phase's own.
        for d in "$LEDGER_DIR"/phase-*/*/; do
            d="${d%/}"
            review_bypassed "$d" || continue
            p="${d%/*}"; p="${p##*/phase-}"
            case "${d##*/}" in
                landing-review-*) rec="what changed after the last phase's review, from \`${d##*-}\`" ;;
                *) rec="what was committed at a stop in phase $p" ;;
            esac
            later="$later- $rec; the findings are in the run ledger, \`phase-$p/${d##*/}/review\`"$'\n'
        done
        if [[ -n "$later" ]]; then
            echo
            echo "Not reviewed to PASS, but accepted by a person (\`/review-decide approve\`):"
            printf '%s' "$later"
        fi
        echo
        echo "- Automation summary: \`specs/$FEATURE_ID/automation-summary.md\`"
        echo "- Review artifacts: \`specs/$FEATURE_ID/collaboration/\`"
        echo
        echo "The driver never merges; a human reviews and merges this PR."
        echo
        echo "🤖 Generated by auto-build-loop"
    } > "$out"
}

open_or_update_pr() {
    # Sets PR_NUMBER, PR_URL, PR_ACTION (opened|updated). pr create runs at
    # most once across a create->kill->resume cycle (idempotency via ledger
    # then remote lookup). Only an OPEN PR is ever updated (#427): the
    # wiki-studio 0.9.0 run wrote its body onto a PR a human had closed
    # during the park, journaled pr_updated and landed with no open PR.
    local body="$LEDGER_DIR/pr-body.md"

    # Close target and title are needed on both paths: a PR the driver
    # adopts gets the same body, title marker and audit as one it creates,
    # so a hand-opened PR does not keep GitHub's default title.
    local closes first_close title
    closes=$(derive_close_ids)
    if [[ -z "$closes" ]]; then
        dispose "pr_config" "no PR close target — set pr.closes in $CONFIG_PATH or an origin issue in plan.md frontmatter" "null"
    fi
    compose_pr_body "$body" "$closes" \
        || dispose "git_anomaly" "PR body could not name every bypassed phase's review record — refusing to open or update the PR" "null"
    first_close="${closes%%,*}"
    title=$(cfg '.pr.title' "feat($FEATURE_ID): autonomous build")
    [[ "$closes" == "none" ]] || title="$title (Closes #$first_close)"

    PR_NUMBER=$(state_get '.pr.number')
    PR_URL=$(state_get '.pr.url')
    if [[ -n "$PR_NUMBER" && "$PR_NUMBER" != "null" ]]; then
        # The ledger's PR may have been closed or merged by hand while the
        # run was parked. Read its state; never edit a PR that is not open.
        local pr_state
        pr_state=$( ( cd "$PROJECT_DIR" && "$GH_BIN" pr view "$PR_NUMBER" --json state ) 2>/dev/null \
            | jq -r '.state // empty' 2>/dev/null || true )
        case "$pr_state" in
            OPEN) ;;
            MERGED)
                dispose "pr_error" "PR #$PR_NUMBER recorded in the ledger is already merged — nothing to open or update" "null" ;;
            "")
                dispose "pr_error" "could not read the state of PR #$PR_NUMBER (gh pr view failed) — refusing to edit or duplicate it" "null" ;;
            *)
                journal "pr_stale" "#$PR_NUMBER is $pr_state, not open — opening a new PR"
                PR_NUMBER=""; PR_URL="" ;;
        esac
    fi
    if [[ -z "$PR_NUMBER" || "$PR_NUMBER" == "null" ]]; then
        # Remote lookup, OPEN only: `gh pr view <branch>` also returns a
        # closed or merged PR for that head, which is what #427 bit on.
        local listed
        listed=$( ( cd "$PROJECT_DIR" && "$GH_BIN" pr list --head "$BRANCH_NAME" --state open --json number,url ) 2>/dev/null \
            | jq -c '.[0] // empty' 2>/dev/null || true )
        if [[ -n "$listed" ]]; then
            PR_NUMBER=$(printf '%s' "$listed" | jq -r '.number // empty' 2>/dev/null)
            PR_URL=$(printf '%s' "$listed" | jq -r '.url // empty' 2>/dev/null)
        fi
    fi

    # The close-keyword + body/title audit runs before an update as before
    # a create: an adopted PR's branch and body are audited the same way.
    if ! ( cd "$PROJECT_DIR" && bash "$SCRIPT_DIR/pre-pr-check.sh" \
            --closes "$closes" --title "$title" --body-file "$body" --base "$BRANCH_BASE" ) \
            >"$LEDGER_DIR/pre-pr-check.log" 2>&1; then
        dispose "pr_precheck" "pre-pr-check.sh failed (see $LEDGER_DIR/pre-pr-check.log)" \
            "$(jq -n --arg f "$LEDGER_DIR/pre-pr-check.log" '{precheck_log: $f}')"
    fi

    if [[ -n "$PR_NUMBER" && "$PR_NUMBER" != "null" ]]; then
        ( cd "$PROJECT_DIR" && "$GH_BIN" pr edit "$PR_NUMBER" --title "$title" --body-file "$body" ) >/dev/null 2>&1 \
            || dispose "pr_error" "gh pr edit #$PR_NUMBER failed" "null"
        PR_ACTION="updated"
        state_set '.pr.number = ($n | tonumber) | .pr.url = $u' --arg n "$PR_NUMBER" --arg u "$PR_URL"
        journal "pr_updated" "#$PR_NUMBER"
        verify_closing_issues "$closes"
        return 0
    fi

    # No open PR — create exactly once.
    local out
    out=$( ( cd "$PROJECT_DIR" && "$GH_BIN" pr create --base "$BRANCH_BASE" \
             --title "$title" --body-file "$body" ) 2>&1 ) \
        || dispose "pr_error" "gh pr create failed: $out" "null"
    PR_URL=$(printf '%s' "$out" | grep -oE 'https://[^[:space:]]*/pull/[0-9]+' | head -1)
    PR_NUMBER="${PR_URL##*/}"
    if [[ -z "$PR_NUMBER" ]]; then
        dispose "pr_error" "could not parse PR number from gh output: $out" "null"
    fi
    PR_ACTION="opened"
    state_set '.pr.number = ($n | tonumber) | .pr.url = $u' --arg n "$PR_NUMBER" --arg u "$PR_URL"
    journal "pr_opened" "#$PR_NUMBER $PR_URL"
    verify_closing_issues "$closes"
}

# GitHub can take a moment to link the closing keywords of a body it was
# just given; the read is retried before the run parks (#471).
PR_CLOSES_READ_ATTEMPTS=3

verify_closing_issues() {
    # verify_closing_issues <closes-csv> (#471): read the issues GitHub
    # actually linked to PR_NUMBER as closing, and park pr_error unless they
    # are exactly the close targets from derive_close_ids (pr.closes, else
    # the plan's origin issue): a PR that merges without closing its issue,
    # or closes another, is not a finished PR. The PR is already in the
    # ledger, so --resume adopts and re-edits it, then checks again.
    # "none" (pr.closes: "none") expects GitHub to link no issue at all.
    local want got="" out default attempt read_ok=0
    if [[ "$1" == "none" ]]; then
        want=""
    else
        want=$(printf '%s\n' ${1//,/ } | sort -nu | paste -sd, -)
    fi

    # GitHub links closing keywords only for a PR into the default branch.
    # Into any other base there is nothing to check: warn and go on. An
    # unreadable default branch is not a reason to skip the check.
    default=$( ( cd "$PROJECT_DIR" && "$GH_BIN" repo view --json defaultBranchRef ) 2>/dev/null \
        | jq -r '.defaultBranchRef.name // empty' 2>/dev/null || true )
    if [[ -z "$want" && -n "$default" && "$default" != "$BRANCH_BASE" ]]; then
        # Nothing should be linked, and off the default branch nothing is;
        # journaled, so the unread check is on record.
        journal "pr_closes_not_linked" "#$PR_NUMBER targets $BRANCH_BASE, not the default branch $default: GitHub links no closing issue there, as pr.closes: none asks"
        return 0
    fi
    if [[ -n "$default" && "$default" != "$BRANCH_BASE" ]]; then
        echo "[auto-build] WARNING: PR #$PR_NUMBER targets '$BRANCH_BASE', not the default branch '$default'; GitHub links closing keywords only on the default branch, so merging it will not close #${want//,/, #}" >&2
        journal "pr_closes_not_linked" "#$PR_NUMBER targets $BRANCH_BASE, not the default branch $default: merging it will not close #${want//,/, #}"
        return 0
    fi

    for (( attempt = 1; attempt <= PR_CLOSES_READ_ATTEMPTS; attempt++ )); do
        if (( attempt > 1 )); then
            sleep "${CCT_PR_CLOSES_RETRY_SEC:-2}"
        fi
        read_ok=0
        if out=$( ( cd "$PROJECT_DIR" && "$GH_BIN" pr view "$PR_NUMBER" --json closingIssuesReferences ) 2>/dev/null ) \
           && got=$(printf '%s' "$out" | jq -er '[.closingIssuesReferences[].number] | unique | map(tostring) | join(",")' 2>/dev/null); then
            read_ok=1
            if [[ "$got" == "$want" ]]; then
                if [[ -z "$want" ]]; then
                    journal "pr_closes_verified" "#$PR_NUMBER closes no issue (pr.closes: none)"
                else
                    journal "pr_closes_verified" "#$PR_NUMBER closes #${want//,/, #}"
                fi
                return 0
            fi
        fi
    done

    if (( read_ok == 0 )); then
        dispose "pr_error" "could not read the closing issues of PR #$PR_NUMBER after $PR_CLOSES_READ_ATTEMPTS attempts (gh pr view failed) — cannot confirm $(if [[ -z "$want" ]]; then echo "merging it closes no issue"; else echo "merging it closes #${want//,/, #}"; fi)" "null"
        return 1
    fi
    dispose "pr_error" "PR #$PR_NUMBER links closing issue(s) [${got:-none}] but its close targets are [${want:-none}] — merging it would not close exactly those. GitHub links closing keywords only from the body and commit messages; fix the PR's body or linked issues, then --resume" \
        "$(jq -n --arg got "$got" --arg want "$want" '{closing_issues_linked: $got, closing_issues_expected: $want}')"
    return 1
}

# arm_auto_merge (FR-2..FR-5, merge profile): arm GitHub-native gated
# auto-merge on the open PR. No-op when merge.enabled != true (behaves as pr).
# Fail-closed: a required-but-missing branch protection or a gh failure parks
# (merge_blocked). Idempotent — never re-arms an already-armed PR. The driver
# never merges locally; GitHub performs the merge when the branch-protection
# required checks pass. Sets MERGE_ARMED.
arm_auto_merge() {
    MERGE_ARMED=false
    if [[ "$MERGE_ENABLED" != "true" ]]; then
        state_set '.pr.auto_merge_armed = false'
        journal "merge_skipped" "merge.enabled=false — PR left open, not merged"
        return 0
    fi
    # Idempotency: ledger, then the remote (auto-merge already requested).
    if [[ "$(state_get '.pr.auto_merge_armed' 2>/dev/null)" == "true" ]]; then
        MERGE_ARMED=true; return 0
    fi
    local amr
    amr=$( ( cd "$PROJECT_DIR" && "$GH_BIN" pr view "$PR_NUMBER" --json autoMergeRequest -q '.autoMergeRequest' ) 2>/dev/null || echo "" )
    if [[ -n "$amr" && "$amr" != "null" ]]; then
        state_set '.pr.auto_merge_armed = true | .pr.merge_method = $m' --arg m "$MERGE_METHOD"
        journal "merge_already_armed" "#$PR_NUMBER"
        MERGE_ARMED=true; return 0
    fi
    # Branch-protection gate (fail-closed).
    if [[ "$MERGE_REQUIRE_PROTECTION" == "true" ]]; then
        if ! ( cd "$PROJECT_DIR" && "$GH_BIN" api "repos/{owner}/{repo}/branches/$BRANCH_BASE/protection" ) >/dev/null 2>&1; then
            dispose "merge_blocked" "base branch '$BRANCH_BASE' is not protected but merge.require_branch_protection=true" "null"
        fi
    fi
    # Arm GitHub-native auto-merge — GitHub merges when required checks pass.
    if ! ( cd "$PROJECT_DIR" && "$GH_BIN" pr merge "$PR_NUMBER" --auto --"$MERGE_METHOD" ) >/dev/null 2>&1; then
        dispose "merge_blocked" "gh pr merge --auto --$MERGE_METHOD failed for #$PR_NUMBER (auto-merge unavailable? check repo/branch-protection settings)" "null"
    fi
    state_set '.pr.auto_merge_armed = true | .pr.merge_method = $m' --arg m "$MERGE_METHOD"
    journal "merge_armed" "#$PR_NUMBER --auto --$MERGE_METHOD"
    MERGE_ARMED=true
    return 0
}

# ── T4: preflight-result channel (#222) ──────────────────────
# Centralized sequence: authority → prerequisites → prune → admission →
# resume dispatch → preflight → result import. Every step is ordered
# so no check is bypassed and no code executes before it should.
ATTEMPT_START=$(now_epoch)
CLOCK_ORIGIN="$(now_epoch)"
PREFLIGHT_PATH=""
PREFLIGHT_RESULT_FILE=""
PREFLIGHT_CONTRACT_VALIDATED=false
ADMISSION_PASSED=false
ADMISSION_DURATION=0
_mode="fresh"
[[ "$RESUME" == "true" ]] && _mode="resume"
compute_preflight_path "$_mode" "$PROFILE" "$HAS_FROZEN_CONTRACT"

# FR-9e: on resume the frozen config is authoritative — apply its
# profile to the globals that resume dispatch and downstream use (PROFILE,
# CAN_*). Without this, CCT_AUTOBUILD_PROFILE=advisory could make a
# frozen unattended resume execute with advisory disposition semantics.
if [[ -n "${FROZEN_PROFILE:-}" && "$FROZEN_PROFILE" != "$PROFILE" ]]; then
    PROFILE="$FROZEN_PROFILE"
    case "$PROFILE" in
        advisory)   CAN_PUSH=false; CAN_OPEN_PR=false; CAN_MERGE=false ;;
        pr)         CAN_PUSH=true;  CAN_OPEN_PR=true;  CAN_MERGE=false ;;
        merge)      CAN_PUSH=true;  CAN_OPEN_PR=true;  CAN_MERGE=true  ;;
        unattended) CAN_PUSH=true;  CAN_OPEN_PR=true;  CAN_MERGE=true  ;;
    esac
fi

# ── 0. Terminal resume short-circuit: a run that is already done or
#    terminated_policy is decidable without branch binding, prerequisites,
#    or admission. Short-circuit BEFORE any of those checks so a user
#    resuming a completed run from another branch sees the terminal
#    message, not a branch-mismatch error. ──
if [[ "$RESUME" == "true" && -f "$STATE" ]]; then
    _t4_term_status=$(jq -r '.status // empty' "$STATE" 2>/dev/null)
    case "$_t4_term_status" in
        done)
            echo "Run already complete for '$FEATURE_ID'." >&2
            exit 0
            ;;
        terminated_policy)
            # #190 D2: resumable at the review step when the reason,
            # the history and the branch head allow it (see
            # terminated_resumable); admission runs again below.
            if ! _t4_why=$(terminated_resumable); then
                echo "Error: this run ended terminated_policy and cannot resume:" >&2
                echo "$_t4_why" >&2
                echo "Review $LEDGER_DIR/triage-report.md, resolve the boundary, then" >&2
                echo "start a fresh run." >&2
                exit 1
            fi
            echo "[auto-build] terminated_policy run is resumable at the review step — re-admitting" >&2
            ;;
    esac
fi

# ── 1. Branch binding: admission must validate the same ref the run
#    executes. If the target branch exists, HEAD must match it. If the
#    target does not exist, HEAD must match the base ref it will be
#    created from. ──
if [[ "$DRY_RUN" != "true" ]]; then
    _t4_head=$(git -C "$PROJECT_DIR" rev-parse --abbrev-ref HEAD 2>/dev/null)
    if git -C "$PROJECT_DIR" rev-parse --verify -q "$BRANCH_NAME" >/dev/null 2>&1; then
        if [[ -n "$_t4_head" && "$_t4_head" != "$BRANCH_NAME" ]]; then
            echo "Error: current branch '$_t4_head' does not match configured" >&2
            echo "branch.name '$BRANCH_NAME'. Checkout '$BRANCH_NAME' first," >&2
            echo "then rerun — admission must validate the executed branch." >&2
            exit 1
        fi
    else
        # Target branch does not exist yet — HEAD must equal the base ref
        # that branch setup will create from.
        _t4_head_sha=$(git -C "$PROJECT_DIR" rev-parse HEAD 2>/dev/null)
        _t4_base_sha=$(git -C "$PROJECT_DIR" rev-parse "$BRANCH_BASE" 2>/dev/null)
        if [[ "$_t4_head_sha" != "$_t4_base_sha" ]]; then
            echo "Error: current HEAD ($_t4_head) does not match configured" >&2
            echo "branch.base '$BRANCH_BASE' — the target branch '$BRANCH_NAME'" >&2
            echo "will be created from '$BRANCH_BASE'. Checkout '$BRANCH_BASE'" >&2
            echo "first, then rerun." >&2
            exit 1
        fi
    fi
fi

# ── 2. Prerequisites — run BEFORE admission so nothing executes
#    project code for a run that should be refused. That includes the
#    governance gates (plan approval, spec validity, clarifications):
#    the T5 contract initialiser at step 5 runs the project's coverage
#    command, so approval must be settled before it, not inside
#    preflight() afterwards. ──

validate_governance_prerequisites
validate_frozen_contract_prerequisite
if [[ "$RESUME" == "true" && ! -f "$STATE" ]]; then
    echo "Error: --resume but no ledger at $STATE." >&2
    exit 1
fi
# Issue #629: a completed phase is skipped only while the branch has it.
# Before admission (which runs test.command) and before anything is written
# to the ledger; a run that is done exited at step 0.
if [[ "$RESUME" == "true" ]] && _dp_why=$(done_phase_problem); then
    refuse_resume "$_dp_why"
fi
# A start without --resume never runs over a ledger that exists: init_ledger
# refuses it, but the attended path reaches init_ledger only when there is
# no ledger, so the refusal is made here, before anything runs.
if [[ "$RESUME" != "true" && "$DRY_RUN" != "true" && -f "$STATE" ]]; then
    echo "Error: ledger already exists for '$FEATURE_ID' ($STATE)." >&2
    echo "Use --resume to continue, or remove the ledger dir to start over." >&2
    exit 1
fi

# ── 3. Worktree prune — runs BEFORE admission (which may create a
#    throwaway worktree) so a stale registration from a prior crash
#    is reclaimed first. ──
_t4_prune=false
case "${PREFLIGHT_PATH:-}" in
    fresh-unattended-noblock|fresh-unattended-block|resume-unattended-block|resume-unattended-noblock)
        if [[ "${CCT_ADMISSION_TEST_IN_PLACE:-}" != "1" ]]; then
            _t4_prune=true
        fi
        ;;
    fresh-attended-block)
        if [[ "$(cfg '.verification.coverage.baseline' 'none')" == "admission" ]]; then
            _t4_prune=true
        fi
        ;;
esac
if $_t4_prune; then
    prune_worktrees
fi

# ── 4. Admission gate (FR-7a0): run BEFORE resume dispatch so an
#    inadmissible feature refuses (exit 1, no ledger) before any
#    project code executes. The driver passes --result-file so
#    validate-spec.sh writes the structured admission result. ──
if [[ "$PROFILE" == "unattended" && "${SKIP_ADMISSION:-false}" != "true" ]]; then
    case "${PREFLIGHT_PATH:-}" in
        fresh-unattended-noblock|fresh-unattended-block|resume-unattended-block|resume-unattended-noblock)
            PREFLIGHT_RESULT_FILE=$(mktemp) || { echo "Error: mktemp failed" >&2; exit 1; }
            echo "[auto-build] unattended admission: validate-spec.sh --unattended --feature-id $FEATURE_ID --config $CONFIG_SNAPSHOT" >&2
            _t4_adm_start=$(now_epoch)
            if ! bash "$SCRIPT_DIR/validate-spec.sh" --unattended \
                --feature-id "$FEATURE_ID" --config "$CONFIG_SNAPSHOT" \
                --result-file "$PREFLIGHT_RESULT_FILE" \
                --result-path "$PREFLIGHT_PATH" >&2; then
                echo "Error: unattended admission REFUSED — the run was not admitted (#190 §11;" >&2
                echo "see the failing checks above). Fix the artifact/governance and rerun." >&2
                rm -f "$PREFLIGHT_RESULT_FILE" 2>/dev/null || true
                PREFLIGHT_RESULT_FILE=""
                flush_pending_events  # prune diagnostics → stderr, no ledger
                exit 1
            fi
            ADMISSION_DURATION=$(( $(now_epoch) - _t4_adm_start ))
            ADMISSION_PASSED=true
            echo "[auto-build] unattended admission PASSED — run admitted." >&2
            ;;
    esac
fi

# ── 5. Contract initialisation (T5): for fresh coverage paths, freeze
#    the contract NOW before preflight can dispose/terminate. The result
#    file may already carry admission (unattended) or be empty (attended);
#    contract_initialiser handles both. ──
case "${PREFLIGHT_PATH:-}" in
    fresh-attended-block|fresh-unattended-block)
        # Create the result file if not already present (attended paths
        # have no prior admission section)
        if [[ -z "${PREFLIGHT_RESULT_FILE:-}" ]]; then
            PREFLIGHT_RESULT_FILE=$(mktemp) || { echo "Error: mktemp failed" >&2; exit 1; }
        fi
        contract_initialiser "$PREFLIGHT_PATH" || {
            echo "Error: contract initialisation failed" >&2; exit 1; }
        ;;
esac

# ── 6. Ledger init + import: persist the combined result (admission +
#    contract) NOW, before preflight can dispose/terminate. ──
#    This ledger predates preflight's ordinary refusal gates, so arm the
#    rollback first: an exit-1 refusal below must leave no durable state
#    (a policy termination disarms it and keeps everything).
if [[ -n "${PREFLIGHT_RESULT_FILE:-}" ]]; then
    arm_ledger_rollback
    init_ledger
    import_preflight_result "$PREFLIGHT_RESULT_FILE"
    flush_pending_events
fi

# ── 7. Resume dispatch — admission has passed, prerequisites are
#    satisfied, ledger exists with admission evidence. Clock reset
#    happens ONCE here, using the per-path CLOCK_ORIGIN. ──
if [[ "$RESUME" == "true" ]]; then
    guidance_watch_open
    reconcile_prior_open_heads
    reconcile_open_session_head
    RESUME_STATUS=$(state_get '.status')
    case "$RESUME_STATUS" in
        milestone-paused)
            if ! milestone_signoff_ok; then
                echo "Error: cannot resume — the latest milestone checkpoint in $SUMMARY_MD" >&2
                echo "has no 'approved-by:' line. Add the sign-off, then rerun with --resume." >&2
                exit 1
            fi
            # A pause is where the owner amends plan.md or spec.md, which
            # leaves the origin-alignment record stale (wiki-studio cycle
            # 15). Check it before anything runs and refuse with the
            # record named; the run stays milestone-paused and the same
            # --resume goes on once the record is fresh. Never resolved
            # here: rescope/restart/divergence is the owner's call.
            _ms_origin_exit=0
            _ms_origin_out=$(bash "$SCRIPT_DIR/check-origin-alignment.sh" "$FEATURE_ID" 2>&1) || _ms_origin_exit=$?
            if [[ $_ms_origin_exit -ge 2 ]]; then
                echo "Error: cannot resume after the milestone pause — the origin-alignment gate fails (check-origin-alignment.sh exit $_ms_origin_exit):" >&2
                printf '%s\n' "$_ms_origin_out" >&2
                echo "An edit to plan.md or spec.md at the pause makes the record stale. Run /origin-check $FEATURE_ID" >&2
                echo "to write a fresh origin-alignment record (or commit origin-divergence.md), commit it, then" >&2
                echo "rerun --resume. The run is still milestone-paused; nothing was started." >&2
                exit 1
            fi
            SUMMARY_REL="${SUMMARY_MD#$PROJECT_DIR/}"
            DIRTY_FILES=$(git -C "$PROJECT_DIR" status --porcelain | grep -v '^?? \.cct/' | awk '{print $2}')
            if [[ "$DIRTY_FILES" == "$SUMMARY_REL" ]]; then
                git -C "$PROJECT_DIR" add "$SUMMARY_REL"
                git -C "$PROJECT_DIR" commit -q -m "docs($FEATURE_ID): milestone sign-off [auto-build]" -- "$SUMMARY_REL"
            fi
            journal "resumed" "after milestone sign-off"
            ;;
        parked)
            resume_parked
            ;;
        terminated_policy)
            # Step 0 decided this run is resumable (#190 D2). Nothing is
            # changed here: preflight still has refusal gates (the clean
            # worktree, for one) and a refusal must leave the termination
            # exactly as it was — the ledger is mutated after preflight.
            RESUME_TERMINATED=true
            ;;
        done)
            echo "Run already complete for '$FEATURE_ID'." >&2
            exit 0
            ;;
        *)
            # Belt for an INTERRUPTED drain: a crash after a nested
            # escalation resolved but before the parent rescanned can
            # leave a nonterminal status over unresolved records. The
            # records, not the status, are the truth — route back through
            # the dispatcher so the parent's arm (recovery review
            # included) runs before anything else does.
            # Fail CLOSED on unreadable durable state: a parse failure here
            # must never read as "zero unresolved".
            if ! _t4_newest=$(escalations_scan); then
                echo "Error: escalation records are corrupt or gapped — inspect" >&2
                echo "$LEDGER_DIR/escalations/ before resuming." >&2
                exit 1
            fi
            if [[ -n "$_t4_newest" ]]; then
                echo "[auto-build] interrupted escalation drain detected (status '$RESUME_STATUS'," >&2
                echo "unresolved record: $(basename "$_t4_newest")) — re-entering the dispatcher." >&2
                resume_parked
            fi
            ;;
    esac
    # Single clock reset after successful resume dispatch — admission
    # time is inside the budget (CLOCK_ORIGIN is ATTEMPT_START for
    # unattended paths, now for attended).
    reset_run_clocks "$CLOCK_ORIGIN"
fi

preflight

# Every ordinary refusal gate has passed — the ledger is now the run's
# durable record and must survive whatever happens next.
disarm_ledger_rollback

# #190 D2: only now — past every refusal — is a resumed termination
# reopened. A refusal in preflight (a dirty worktree) leaves
# termination.json, the status and the unchanged-head guard in force
# for the next attempt (review of PR #340).
if [[ "${RESUME_TERMINATED:-false}" == "true" ]]; then
    resume_terminated
fi

preflight_result_channel "$PREFLIGHT_PATH"

# Deferred ledger init + import for paths that had no pre-ledger
# producer (attended no-block). For unattended paths the early init
# at step 5 already ran — STATE exists so init_ledger is a no-op.
if [[ ! -f "$STATE" ]]; then
    init_ledger
fi
import_preflight_result "$PREFLIGHT_RESULT_FILE"
flush_pending_events
reconcile_prior_open_heads
# #575 FR-6: whether this run reads the guidance inbox, at every start and resume.
state_set '.guidance = ((.guidance // {}) + {enabled: ($e == "true")})' --arg e "$GUIDANCE_ENABLED" \
    || journal "artifact_error" "could not record guidance.enabled in state.json"
guidance_watch_open

MAX=$((MAX_PHASES))
DONE_COUNT=0
printf '%s\n' "$PHASES" > "$LEDGER_DIR/phases.tsv"
hill_freeze_map
START_AT=$(resolve_start_phase)
# An explicit --start-phase on resume replaces the stored one, so a later
# plain --resume continues from it.
if [[ -n "$START_PHASE_ARG" && "$(state_get '.start_phase // empty')" != "$START_AT" ]]; then
    state_set '.start_phase = ($s | tonumber)' --arg s "$START_AT"
    journal "start_phase" "phase $START_AT (--start-phase)"
fi

while IFS=$'\t' read -r n title ms; do
    [[ "$n" -lt "$START_AT" ]] && continue
    if [[ "$n" -gt "$MAX" ]]; then
        dispose "cap_exceeded" "max_phases cap ($MAX) reached before phase $n" "null"
    fi
    run_phase "$n" "$title" "$ms"
    DONE_COUNT=$((DONE_COUNT + 1))
done < "$LEDGER_DIR/phases.tsv"

# Issue #629: what changed since the run's last review is reviewed first.
review_since_last_review

# As at the phase gate (#503): a review since the last gate, this one or a
# resume's recovery review, can have crossed a cap. It is not repeated when
# the run is resumed, because the ledger has where it ended.
refresh_live_caps
check_caps

# Landing test gate (#403): test.command must pass on the final head
# before anything is finalized, pushed or opened as a PR.
landing_test_gate

# Coverage gate (T6): the landing enforcement point (the default). Runs
# BEFORE finalizing/push/PR so a failing floor blocks the landing, not
# merely annotates it.
coverage_gate landing

# The landing verifier gate (#242 T5): every mapped verifier must be
# green — deterministic ones EXECUTED here, conformance criteria decided
# by the evaluator against the running app — before anything is
# finalized, pushed, or opened as a PR.
verifier_gate

set_status "finalizing"
{
    echo ""
    echo "## Run complete ($(now_iso))"
    # Capability is not action: `unattended` CAN merge, and whether it
    # WILL is merge.enabled. Run 4 of #190 (2026-09-09) shipped a
    # summary reading "Profile: merge … gated auto-merge" for an
    # unattended run with merge.enabled=false. The profile is named as
    # run, the merge decision from the config; the Outcome line below
    # is appended after the PR/merge step from what actually happened.
    # This sentence is written BEFORE the push, PR and merge steps, so it
    # states intent; "armed" is reserved for the Outcome line, appended
    # after arm_auto_merge succeeded (a run that parks on branch
    # protection never reaches it, and its summary must not claim it).
    if [[ "$CAN_MERGE" == "true" && "$MERGE_ENABLED" == "true" ]]; then
        echo "Profile: $PROFILE — will push branch $BRANCH_NAME, open a PR and request gated auto-merge (merge.enabled=true; requires branch protection; GitHub merges when required checks pass; the driver never merges locally). The Outcome line below records what happened."
    elif [[ "$CAN_MERGE" == "true" ]]; then
        echo "Profile: $PROFILE — will push branch $BRANCH_NAME and open a PR; merge skipped (merge.enabled=false) — a human reviews and merges. The Outcome line below records what happened."
    elif [[ "$CAN_OPEN_PR" == "true" ]]; then
        echo "Profile: $PROFILE — branch $BRANCH_NAME pushed to $BRANCH_REMOTE; a pull request tracks the work (the driver never merges)."
    elif [[ -n "${CAPS_DOWNGRADED_CAUSE:-}" ]]; then
        # #193 FR-7: honest verdicts — a downgraded run reports its
        # EFFECTIVE state, never a profile it was not running.
        echo "Profile: $PROFILE (capabilities downgraded: $CAPS_DOWNGRADED_CAUSE) — nothing was pushed. Branch: $BRANCH_NAME."
    else
        echo "Profile: advisory — nothing was pushed. Branch: $BRANCH_NAME."
    fi
    echo "Review artifacts: $SPEC_REL/collaboration/."
    hill_final
} >> "$SUMMARY_MD"
# A profile that opens no PR has nothing after this commit that can stop it.
if [[ "$CAN_OPEN_PR" == "true" ]]; then embed_run_report; else embed_run_report landed; fi
# rc 1 (no diff) is fine; rc 2 (git failure) must not let the run push and
# report done with its required summary artifact uncommitted.
_fin_rc=0
driver_commit "docs($FEATURE_ID): automation summary [auto-build]" "$SPEC_DIR" || _fin_rc=$?
if [[ $_fin_rc -ge 2 ]]; then
    dispose "git_anomaly" "automation summary could not be committed (git failure) — refusing to finalize over it" \
        "$(jq -n --arg h "$(git -C "$PROJECT_DIR" rev-parse HEAD 2>/dev/null || echo "")" '{parked_head: $h}')"
fi

FINAL_MSG="run complete: $DONE_COUNT phase(s) on $BRANCH_NAME"
if [[ "$CAN_OPEN_PR" == "true" ]]; then
    push_branch
    open_or_update_pr
    FINAL_MSG="$FINAL_MSG — PR #$PR_NUMBER $PR_ACTION: $PR_URL"
    if [[ "$CAN_MERGE" == "true" ]]; then
        arm_auto_merge
        if [[ "$MERGE_ARMED" == "true" ]]; then
            FINAL_MSG="$FINAL_MSG (auto-merge armed: --$MERGE_METHOD, merges when required checks pass)"
        else
            FINAL_MSG="$FINAL_MSG (merge.enabled=false — PR open, not merged)"
        fi
    fi
    # The Outcome line is what actually happened, written after it did:
    # the PR and whether auto-merge was armed, from the ledger. Its
    # commit and push are best-effort and journaled (the PR already
    # tracks the branch; a failure here changes nothing above).
    {
        echo ""
        echo "Outcome: PR #$PR_NUMBER $PR_ACTION ($PR_URL); merge: $(
            if [[ "$CAN_MERGE" != "true" ]]; then echo "not in this profile ($PROFILE)"
            elif [[ "$MERGE_ARMED" == "true" ]]; then echo "auto-merge armed (--$MERGE_METHOD)"
            else echo "skipped (merge.enabled=false)"; fi)."
    } >> "$SUMMARY_MD"
    embed_run_report landed
    _out_rc=0
    driver_commit "docs($FEATURE_ID): automation outcome [auto-build]" "$SPEC_DIR" || _out_rc=$?
    if [[ $_out_rc -ge 2 ]]; then
        journal "artifact_skipped" "outcome line not committed (git failure, journaled, not blocking)"
    elif [[ $_out_rc -eq 0 ]] && ! push_branch soft; then
        journal "artifact_skipped" "outcome line committed but not pushed (journaled, not blocking)"
    fi
elif [[ -n "${CAPS_DOWNGRADED_CAUSE:-}" ]]; then
    FINAL_MSG="$FINAL_MSG ($PROFILE, capabilities downgraded: $CAPS_DOWNGRADED_CAUSE — nothing pushed)"
else
    FINAL_MSG="$FINAL_MSG (advisory — nothing pushed)"
fi
set_status "done"
state_set '.outcome = "landed"'
write_run_report
notify "done" "$FINAL_MSG$RUN_REPORT_NOTE"
echo "[auto-build] DONE — $FINAL_MSG.$RUN_REPORT_NOTE" >&2
exit 0
