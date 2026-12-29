#!/usr/bin/env bash
set -euo pipefail

# peer-review-on-stop.sh — Stop hook for peer review validation
#
# Validates that the review loop completed before the session ends.
# Does NOT initiate review — that is driven by the agent via /review-submit.
#
# Behavior:
#   - Build phase: blocks stop if loop-summary.json is missing or verdict
#     is not PASS/bypass. Exit 2 = blocked.
#   - Plan phase: exempt — plan review is advisory, never blocks stop.
#   - Auto-build run state: ignored — a .cct/review/state.json written by
#     the auto-build driver (run_attempt set, and its ledger parked or
#     active) belongs to that run, not to this session; the hook exits 0 and
#     never advises /review-submit, which would change the parked run's state.
#   - Peer review disabled: no-op (exit 0).
#
# Guards:
#   - stop_hook_active (infinite-loop prevention)
#   - CCT_PEER_REVIEW_ENABLED must be "true"
#   - CCT_PEER_BYPASS=true skips validation (logged)

# --- jq guard ---
if ! command -v jq &>/dev/null; then
    exit 0
fi

# --- Read event JSON from stdin ---
INPUT=$(cat)

# --- Infinite-loop guard ---
STOP_HOOK_ACTIVE=$(echo "$INPUT" | jq -r '.stop_hook_active // false' 2>/dev/null) || exit 0
if [[ "$STOP_HOOK_ACTIVE" == "true" ]]; then
    exit 0
fi

# --- Peer review enabled? ---
if [[ "${CCT_PEER_REVIEW_ENABLED:-false}" != "true" ]]; then
    exit 0
fi

# --- Resolve project directory ---
PROJECT_DIR="${CLAUDE_PROJECT_DIR:-.}"
REVIEW_DIR="$PROJECT_DIR/.cct/review"
SUMMARY="$REVIEW_DIR/loop-summary.json"

# --- Bypass check ---
if [[ "${CCT_PEER_BYPASS:-false}" == "true" ]]; then
    echo "Warning: Peer review bypassed (CCT_PEER_BYPASS=true). CI will reject bypass artifacts." >&2
    exit 0
fi

# --- Determine phase ---
STATE_FILE="$REVIEW_DIR/state.json"
PHASE=""
if [[ -f "$STATE_FILE" ]]; then
    PHASE=$(jq -r '.phase // empty' "$STATE_FILE" 2>/dev/null) || true
fi

# --- Plan phase: exempt (advisory review never blocks stop) ---
if [[ "$PHASE" == "plan" ]]; then
    exit 0
fi

# --- Auto-build run state is not this session's review ---
# The auto-build driver writes .cct/review/state.json with run_attempt and its
# own ledger under .cct/auto-build/<feature_id>/state.json. While that ledger
# is parked or active, the review state belongs to that run: an interactive
# session in the same checkout must not be blocked on it, and must not be told
# to run /review-submit (which would change the parked run's state). Leave the
# state untouched and exit 0.
if [[ -f "$STATE_FILE" ]]; then
    AR_FID=$(jq -r '.feature_id // empty' "$STATE_FILE" 2>/dev/null) || AR_FID=""
    AR_ATTEMPT=$(jq -r '.run_attempt // empty' "$STATE_FILE" 2>/dev/null) || AR_ATTEMPT=""
    if [[ -n "$AR_ATTEMPT" && -n "$AR_FID" && "$AR_FID" =~ ^[A-Za-z0-9._-]+$ ]]; then
        AR_LEDGER="$PROJECT_DIR/.cct/auto-build/$AR_FID/state.json"
        if [[ -f "$AR_LEDGER" ]]; then
            AR_STATUS=$(jq -r '.status // empty' "$AR_LEDGER" 2>/dev/null) || AR_STATUS=""
            AR_LEDGER_ATTEMPT=$(jq -r '.attempt_id // empty' "$AR_LEDGER" 2>/dev/null) || AR_LEDGER_ATTEMPT=""
            AR_STATE_OWNED=false
            case "$AR_STATUS" in
                parked|milestone-paused|building|testing|committing|in-review|addressing-findings|phase-gate|finalizing|pushing|resumed|preflight)
                    AR_STATE_OWNED=true ;;
            esac
            if [[ "$AR_STATE_OWNED" == "true" ]] \
               && { [[ -z "$AR_LEDGER_ATTEMPT" ]] || [[ "$AR_LEDGER_ATTEMPT" == "$AR_ATTEMPT" ]]; }; then
                echo "Note: .cct/review/state.json belongs to auto-build run '$AR_FID' (status: $AR_STATUS); leaving it untouched." >&2
                exit 0
            fi
        fi
    fi
fi

# --- No review state: review was never started ---
# The stop hook validates review completion, but cannot enforce review initiation.
# Enforcement of "must run /review-submit" comes from the agent manifests and
# /phase-complete (which checks loop-summary.json before proceeding).
if [[ ! -d "$REVIEW_DIR" || ! -f "$STATE_FILE" ]]; then
    echo "Warning: Peer review is enabled but no review state found. Review was never started." >&2
    echo "If this is a Build session, run /review-submit before /phase-complete." >&2
    exit 0
fi

# --- Build phase: validate loop-summary.json ---
if [[ ! -f "$SUMMARY" ]]; then
    echo "Error: Peer review required but loop-summary.json not found." >&2
    echo "Run /review-submit to complete the review loop before ending the session." >&2
    exit 2
fi

VERDICT=$(jq -r '.verdict // empty' "$SUMMARY" 2>/dev/null) || true
BYPASS=$(jq -r '.bypass // false' "$SUMMARY" 2>/dev/null) || true

if [[ "$VERDICT" == "PASS" || "$BYPASS" == "true" ]]; then
    exit 0
fi

echo "Error: Peer review verdict is '$VERDICT' (not PASS) and no approved bypass." >&2
echo "Run /review-submit to continue the review loop, or /review-decide approve to bypass." >&2
exit 2
