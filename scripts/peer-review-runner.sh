#!/usr/bin/env bash
set -euo pipefail

# Shared verdict parser (#200) — one implementation for both runners.
RV_LIB_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ ! -f "$RV_LIB_DIR/lib/review-verdict.sh" ]]; then
    echo "Error: missing $RV_LIB_DIR/lib/review-verdict.sh (verdict parser)" >&2
    exit 1
fi
# shellcheck source=lib/review-verdict.sh
source "$RV_LIB_DIR/lib/review-verdict.sh"
if [[ ! -f "$RV_LIB_DIR/lib/cct-home.sh" ]]; then
    echo "Error: missing $RV_LIB_DIR/lib/cct-home.sh (the CCT home resolver, #411)" >&2
    exit 1
fi
# shellcheck source=lib/cct-home.sh
source "$RV_LIB_DIR/lib/cct-home.sh"

# peer-review-runner.sh — Executes peer provider review and writes collaboration artifact
#
# Reads the pending marker JSON, resolves the peer provider from the global
# profile (~/.cct/providers.toml), executes the provider's
# review command, and writes the collaboration artifact under specs/.
#
# Usage: peer-review-runner.sh <pending-marker-path>
# Exit:  0 = success, 1 = failure
#
# The marker is always deleted after processing (success or fail).

# ── Guards ────────────────────────────────────────────────────

if [[ $# -lt 1 ]]; then
    echo "Usage: peer-review-runner.sh <pending-marker-path>" >&2
    exit 1
fi

MARKER_PATH="$1"

if [[ ! -f "$MARKER_PATH" ]]; then
    echo "Error: Marker file not found: $MARKER_PATH" >&2
    exit 1
fi

if ! command -v jq &>/dev/null; then
    echo "Error: jq is required but not installed." >&2
    exit 1
fi

# ── Configuration ─────────────────────────────────────────────

PROFILE="${CCT_PROVIDER_PROFILE:-$(cct_home_path providers.toml)}"

if [[ ! -f "$PROFILE" ]]; then
    if HOME_NOTE="$(cct_home_unmigrated_note "$PROFILE")"; then echo "Error: $HOME_NOTE" >&2; exit 1; fi
    echo "Error: Provider profile not found: $PROFILE" >&2
    echo "Run setup.sh to create the default profile." >&2
    exit 1
fi

# ── Parse marker ──────────────────────────────────────────────

FEATURE_ID=$(jq -r '.feature_id // empty' "$MARKER_PATH")
PHASE=$(jq -r '.phase // empty' "$MARKER_PATH")
TARGET_REF=$(jq -r '.target_ref // empty' "$MARKER_PATH")
SUBJECT_PROVIDER=$(jq -r '.subject_provider // empty' "$MARKER_PATH")
PEER_PROVIDER=$(jq -r '.peer_provider // empty' "$MARKER_PATH")
REVIEW_SCOPE=$(jq -r '.review_scope // "both"' "$MARKER_PATH")
SUBJECT_MODEL=$(jq -r '.subject_model // empty' "$MARKER_PATH" 2>/dev/null || true)
SUBJECT_MODEL_STATUS=$(jq -r '.subject_model_status // "unverified"' "$MARKER_PATH" 2>/dev/null || echo unverified)
PHASE_NUM=$(jq -r '.phase_num // empty' "$MARKER_PATH" 2>/dev/null || true)
# A marker that names a Claude session has its builder model read from the
# session transcript, not trusted from the marker text (#667).
MARKER_SESSION_ID=$(jq -r '.session_id // empty' "$MARKER_PATH" 2>/dev/null || true)
if [[ -n "$MARKER_SESSION_ID" ]]; then
    SUBJECT_MODEL=$(rv_session_transcript_model "$MARKER_SESSION_ID" 2>/dev/null || true)
    if [[ -n "$SUBJECT_MODEL" ]]; then
        SUBJECT_MODEL_STATUS="reported"
    else
        SUBJECT_MODEL=""; SUBJECT_MODEL_STATUS="unverified"
    fi
fi

for field in FEATURE_ID PHASE TARGET_REF SUBJECT_PROVIDER; do
    if [[ -z "${!field}" ]]; then
        echo "Error: Missing required field '$field' in marker." >&2
        rm -f "$MARKER_PATH"
        exit 1
    fi
done

# ── TOML helpers ──────────────────────────────────────────────
# Simple line-based parser for flat TOML with [section] headers.

toml_get() {
    local file="$1" section="$2" key="$3"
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

# Parse a TOML array value like ["a", "b", "c"] into newline-separated items.
toml_get_array() {
    local file="$1" section="$2" key="$3"
    local raw
    raw=$(toml_get "$file" "$section" "$key")
    if [[ -z "$raw" ]]; then return; fi
    # Strip brackets, split on comma, trim quotes and whitespace
    echo "$raw" | tr -d '[]' | tr ',' '\n' | sed 's/^ *"//;s/" *$//'
}

# ── Resolve peer provider ────────────────────────────────────

if [[ -z "$PEER_PROVIDER" ]]; then
    PEER_PROVIDER=$(toml_get "$PROFILE" "defaults" "peer_for.$SUBJECT_PROVIDER")
    if [[ -z "$PEER_PROVIDER" ]]; then
        echo "Error: No default peer configured for '$SUBJECT_PROVIDER' in $PROFILE" >&2
        rm -f "$MARKER_PATH"
        exit 1
    fi
fi

# Validate provider identity: subject != peer
if [[ "$SUBJECT_PROVIDER" == "$PEER_PROVIDER" ]]; then
    echo "Error: Subject and peer provider are the same ('$PEER_PROVIDER'). Cross-provider review requires different providers." >&2
    rm -f "$MARKER_PATH"
    exit 1
fi

# ── Load provider config ─────────────────────────────────────

# Loads config for a given provider name into PROVIDER_* variables.
# Returns 0 on success, 1 if the provider section is missing.
load_provider_config() {
    local name="$1"
    local section="providers.$name"

    PROVIDER_TYPE=$(toml_get "$PROFILE" "$section" "type")
    COMMAND_TEMPLATE=$(toml_get "$PROFILE" "$section" "command")
    TIMEOUT_SEC=$(toml_get "$PROFILE" "$section" "timeout_sec")
    HEALTHCHECK=$(toml_get "$PROFILE" "$section" "healthcheck")
    PROVIDER_MODEL=$(toml_get "$PROFILE" "$section" "model")

    # Type-specific fields
    PROVIDER_BASE_URL=$(toml_get "$PROFILE" "$section" "base_url")
    PROVIDER_API_KEY_ENV=$(toml_get "$PROFILE" "$section" "api_key_env")
    PROVIDER_MAX_TOKENS=$(toml_get "$PROFILE" "$section" "max_tokens")
    PROVIDER_TEMPERATURE=$(toml_get "$PROFILE" "$section" "temperature")
    PROVIDER_HOST=$(toml_get "$PROFILE" "$section" "host")

    # Infer type from legacy fields if not set
    if [[ -z "$PROVIDER_TYPE" ]]; then
        PROVIDER_TYPE="cli"
    fi

    # For cli and custom types, command is required
    if [[ "$PROVIDER_TYPE" == "cli" || "$PROVIDER_TYPE" == "custom" ]]; then
        if [[ -z "$COMMAND_TEMPLATE" ]]; then
            echo "Error: No command template found for $PROVIDER_TYPE provider '$name' in $PROFILE" >&2
            return 1
        fi
    fi

    # For openai-compatible, base_url and model are required
    if [[ "$PROVIDER_TYPE" == "openai-compatible" ]]; then
        if [[ -z "$PROVIDER_BASE_URL" ]]; then
            echo "Error: No base_url found for openai-compatible provider '$name' in $PROFILE" >&2
            return 1
        fi
        if [[ -z "$PROVIDER_MODEL" ]]; then
            echo "Error: No model found for openai-compatible provider '$name' in $PROFILE" >&2
            return 1
        fi
    fi

    # For ollama, model is required
    if [[ "$PROVIDER_TYPE" == "ollama" ]]; then
        if [[ -z "$PROVIDER_MODEL" ]]; then
            echo "Error: No model found for ollama provider '$name' in $PROFILE" >&2
            return 1
        fi
    fi

    TIMEOUT_SEC="${TIMEOUT_SEC:-300}"
    return 0
}

load_provider_config "$PEER_PROVIDER" || {
    rm -f "$MARKER_PATH"
    exit 1
}

# ── Healthcheck with fallback chain ──────────────────────────

run_healthcheck() {
    local hc="$1"
    if [[ -z "$hc" ]]; then return 0; fi
    bash -c "$hc" &>/dev/null
}

if ! run_healthcheck "$HEALTHCHECK"; then
    echo "Healthcheck failed for primary provider '$PEER_PROVIDER', trying fallback chain..." >&2

    FALLBACK_CHAIN=$(toml_get_array "$PROFILE" "defaults" "fallback_chain.$SUBJECT_PROVIDER")
    FALLBACK_FOUND=false

    if [[ -n "$FALLBACK_CHAIN" ]]; then
        while IFS= read -r fallback; do
            [[ -z "$fallback" ]] && continue
            # Skip fallback candidates that would produce self-review
            if [[ "$fallback" == "$SUBJECT_PROVIDER" ]]; then
                echo "Skipping fallback '$fallback' (same as subject provider)." >&2
                continue
            fi
            echo "Trying fallback provider '$fallback'..." >&2

            if load_provider_config "$fallback" && run_healthcheck "$HEALTHCHECK"; then
                echo "Fallback provider '$fallback' is healthy, using it." >&2
                PEER_PROVIDER="$fallback"
                FALLBACK_FOUND=true
                break
            else
                echo "Fallback provider '$fallback' failed healthcheck, skipping." >&2
            fi
        done <<< "$FALLBACK_CHAIN"
    fi

    if [[ "$FALLBACK_FOUND" != "true" ]]; then
        echo "Error: All providers failed healthcheck (primary '$PEER_PROVIDER' + fallback chain)." >&2
        rm -f "$MARKER_PATH"
        exit 1
    fi
fi

# ── Compute runner fingerprint ────────────────────────────────
# Computed after fallback resolution so it reflects the actual provider used.

FINGERPRINT_INPUT="$PROVIDER_TYPE:${COMMAND_TEMPLATE:-}:${PROVIDER_BASE_URL:-}:${PROVIDER_MODEL:-}"
if command -v shasum &>/dev/null; then
    RUNNER_FINGERPRINT=$(echo "$FINGERPRINT_INPUT" | shasum -a 256 | cut -d' ' -f1)
elif command -v sha256sum &>/dev/null; then
    RUNNER_FINGERPRINT=$(echo "$FINGERPRINT_INPUT" | sha256sum | cut -d' ' -f1)
else
    RUNNER_FINGERPRINT="unknown"
fi

# ── Prepare review request ────────────────────────────────────

# Marker lives at <project>/.cct/review/pending.json — go up 3 levels
MARKER_ABS=$(cd "$(dirname "$MARKER_PATH")" && pwd)/$(basename "$MARKER_PATH")
PROJECT_DIR=$(dirname "$(dirname "$(dirname "$MARKER_ABS")")")

# The three levels are a CONTRACT, so the runner checks them instead of
# trusting them. A marker at /tmp/pending.json derives PROJECT_DIR=/ and the
# run then dies on `mkdir: //specs: Read-only file system` — after the marker
# has been consumed and with no artifact written. Measured, before this
# guard existed. Refuse up front and leave the marker alone, so moving it is
# all the caller has to do.
if [[ "$(basename "$(dirname "$MARKER_ABS")")" != "review" ||
      "$(basename "$(dirname "$(dirname "$MARKER_ABS")")")" != ".cct" ]]; then
    echo "Error: marker must live at <project>/.cct/review/<name>.json;" >&2
    echo "       got $MARKER_ABS" >&2
    echo "       The project directory is derived from that path (three levels" >&2
    echo "       up), and specs/ and the review artifact are written under it." >&2
    echo "       The marker was left in place — move it and re-run." >&2
    exit 1
fi

# Owner exception and R3 status for model independence (issue #667).
SAME_MODEL_EXCEPTION_REASON=""
AUTO_CFG="$PROJECT_DIR/specs/$FEATURE_ID/automation.json"
[[ -f "$AUTO_CFG" ]] || AUTO_CFG="$PROJECT_DIR/specs/pitches/$FEATURE_ID/automation.json"
if [[ -f "$AUTO_CFG" ]]; then
    SAME_MODEL_EXCEPTION_REASON=$(jq -r '.review.allow_same_model.reason // empty' "$AUTO_CFG" 2>/dev/null || true)
fi
SAME_MODEL_EXCEPTION_REASON=$(printf '%s' "$SAME_MODEL_EXCEPTION_REASON" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')

# Positional phase-to-group mapping, same as the driver's enumerate_phases;
# a config override or a missing group is "unknown" and refuses the exception.
PHASE_R3_STATE=$(rv_phase_r3_state "$PROJECT_DIR" "$FEATURE_ID" "$PHASE_NUM")
PHASE_R3=false
[[ "$PHASE_R3_STATE" == "r3" ]] && PHASE_R3=true
PEER_MODEL=""
PEER_MODEL_STATUS="unverified"
INDEPENDENCE=""
INDEPENDENCE_REASON=""
INDEPENDENCE_DETAIL=""
resolve_reviewer_model() {
    PEER_MODEL=""; PEER_MODEL_STATUS="unverified"
    if [[ -f "$CCT_REVIEW_MODEL_FILE" ]]; then
        local m
        m=$(jq -r '.model // empty' "$CCT_REVIEW_MODEL_FILE" 2>/dev/null | tr -d '\r\n' || true)
        m=$(printf '%s' "$m" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')
        if [[ -n "$m" ]]; then
            PEER_MODEL="$m"; PEER_MODEL_STATUS="reported"; return 0
        fi
    fi
    if [[ -n "${PROVIDER_MODEL:-}" ]]; then
        PEER_MODEL="$PROVIDER_MODEL"; PEER_MODEL_STATUS="configured"
    fi
}
# check_independence pre|post: before invocation a configured model may
# refuse an obvious same-model reviewer early; after the review only a model
# the provider/adapter actually reported counts as established (#667).
check_independence() {
    local mode="${1:-post}"
    local sm="${SUBJECT_MODEL:-}" ss="${SUBJECT_MODEL_STATUS:-unverified}"
    local pm="${PEER_MODEL:-}" ps="${PEER_MODEL_STATUS:-unverified}"
    INDEPENDENCE=""; INDEPENDENCE_REASON=""; INDEPENDENCE_DETAIL=""
    local b_ok=false r_ok=false
    [[ -n "$sm" && "$ss" == "reported" ]] && b_ok=true
    if [[ "$mode" == "pre" ]]; then
        [[ -n "$pm" && ( "$ps" == "reported" || "$ps" == "configured" ) ]] && r_ok=true
    else
        [[ -n "$pm" && "$ps" == "reported" ]] && r_ok=true
    fi
    if [[ "$b_ok" == "true" && "$r_ok" == "true" ]]; then
        if rv_models_may_be_same "$sm" "$pm"; then
            INDEPENDENCE_REASON="same_model"
            INDEPENDENCE_DETAIL="reviewer model '$pm' is the same model as the builder model '$sm' — same-model review is refused"
        else
            [[ "$mode" == "post" ]] && INDEPENDENCE="independent"
            return 0
        fi
    elif [[ "$mode" == "pre" && "$b_ok" == "true" ]]; then
        return 0
    else
        INDEPENDENCE_REASON="unverified_model"
        if [[ "$mode" == "post" && "$ps" == "configured" ]]; then
            INDEPENDENCE_DETAIL="reviewer independence cannot be established: builder model '${sm:-unverified}' ($ss), reviewer model '$pm' (configured, not reported — counts as unverified)"
        else
            INDEPENDENCE_DETAIL="reviewer independence cannot be established: builder model '${sm:-unverified}' ($ss), reviewer model '${pm:-unverified}' ($ps)"
        fi
    fi
    if [[ -n "$SAME_MODEL_EXCEPTION_REASON" ]]; then
        if [[ "${PHASE_R3:-false}" == "true" ]]; then
            INDEPENDENCE_DETAIL="$INDEPENDENCE_DETAIL; an independence exception is never allowed for an R3 phase"
            return 1
        fi
        if [[ "${PHASE_R3_STATE:-unknown}" != "safe" ]]; then
            INDEPENDENCE_DETAIL="$INDEPENDENCE_DETAIL; an independence exception is not allowed because the phase's task group cannot be mapped for the R3 check"
            return 1
        fi
        INDEPENDENCE="exception"
        return 0
    fi
    return 1
}

# CLI providers that emit Claude Code's JSON result report their actual
# model; unwrap .result for parsing and record the model (#667).
unwrap_provider_output() {
    local unwrapped dm
    unwrapped=$(rv_unwrap_cli_json "${REVIEW_OUTPUT:-}") || return 0
    [[ -n "$unwrapped" ]] || return 0
    REVIEW_OUTPUT=$(jq -r '.text' <<< "$unwrapped")
    dm=$(jq -r '.models | join(",")' <<< "$unwrapped" 2>/dev/null || true)
    if [[ -n "$dm" && -n "${CCT_REVIEW_MODEL_FILE:-}" ]]; then
        jq -n --arg m "$dm" --arg req "${PROVIDER_MODEL:-}" \
            '{model: $m, requested_model: $req}' > "$CCT_REVIEW_MODEL_FILE" 2>/dev/null || true
    fi
}

CCT_REVIEW_MODEL_FILE=$(mktemp)
export CCT_REVIEW_MODEL_FILE
REVIEW_REQUEST=$(mktemp)
trap 'rm -f "$REVIEW_REQUEST"; rm -f "$MARKER_PATH"; rm -f "$CCT_REVIEW_MODEL_FILE"' EXIT

cat > "$REVIEW_REQUEST" << REVIEW_EOF
# Peer Review Request

Feature: $FEATURE_ID
Phase: $PHASE
Scope: $REVIEW_SCOPE
Target ref: $TARGET_REF
Subject provider: $SUBJECT_PROVIDER

## Review Instructions

Review the changes for this feature. Focus on:
$(if [[ "$REVIEW_SCOPE" == "code" ]]; then
    echo "- Code correctness, edge cases, error handling"
    echo "- Security vulnerabilities"
    echo "- Performance issues"
elif [[ "$REVIEW_SCOPE" == "design" ]]; then
    echo "- Architecture decisions and trade-offs"
    echo "- API design and interface contracts"
    echo "- Scalability and maintainability"
else
    echo "- Code correctness, edge cases, error handling"
    echo "- Architecture decisions and trade-offs"
    echo "- Security vulnerabilities"
    echo "- API design and interface contracts"
fi)

## Artifacts to Review

$(if [[ -d "$PROJECT_DIR/specs/$FEATURE_ID" ]]; then
    find "$PROJECT_DIR/specs/$FEATURE_ID" -name '*.md' -not -path '*/collaboration/*' | sort | while read -r f; do
        echo "- ${f#$PROJECT_DIR/}"
    done
else
    echo "- No spec artifacts found at specs/$FEATURE_ID/"
fi)

## Output Format

Provide your review as markdown with:
1. A 2-3 sentence summary
2. Blocking findings (must fix before proceeding)
3. Advisory findings (suggestions for improvement)
4. A verdict, as the LAST section of your response. Write a heading line
   consisting of three hash marks, a space, and the word Verdict — nothing
   else on that line. On the next line write exactly one bare word and
   nothing else: PASS, FAIL, or INCONCLUSIVE. No punctuation, no
   explanation on that line, and never the word on the heading line
   itself.

A response with no such section is treated as INCONCLUSIVE, which fails
the gate. (This instruction deliberately describes the shape rather than
showing a filled-in example: providers echo their prompt into the same
captured stream, so any example here would be indistinguishable from a
real verdict.)
REVIEW_EOF

# ── Execute provider command ──────────────────────────────────

# Resolve the adapter script directory relative to this script
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ADAPTER_DIR="$SCRIPT_DIR/provider-adapters"

# Build the provider command based on type
build_provider_cmd() {
    case "$PROVIDER_TYPE" in
        cli|custom)
            # Execute command template directly (legacy behavior)
            local cmd="$COMMAND_TEMPLATE"
            cmd="${cmd//\{review_request\}/$REVIEW_REQUEST}"
            cmd="${cmd//\{model\}/${PROVIDER_MODEL:-}}"
            rv_cli_claude_json_cmd "$cmd"
            echo
            ;;
        openai-compatible)
            local cmd="'$ADAPTER_DIR/openai-compatible.sh'"
            cmd="$cmd --base-url '$PROVIDER_BASE_URL'"
            cmd="$cmd --model '$PROVIDER_MODEL'"
            cmd="$cmd --input '$REVIEW_REQUEST'"
            [[ -n "${PROVIDER_API_KEY_ENV:-}" ]] && cmd="$cmd --api-key-env '$PROVIDER_API_KEY_ENV'"
            [[ -n "${PROVIDER_MAX_TOKENS:-}" ]] && cmd="$cmd --max-tokens '$PROVIDER_MAX_TOKENS'"
            [[ -n "${PROVIDER_TEMPERATURE:-}" ]] && cmd="$cmd --temperature '$PROVIDER_TEMPERATURE'"
            echo "$cmd"
            ;;
        ollama)
            local cmd="'$ADAPTER_DIR/ollama.sh'"
            cmd="$cmd --model '$PROVIDER_MODEL'"
            cmd="$cmd --input '$REVIEW_REQUEST'"
            [[ -n "${PROVIDER_HOST:-}" ]] && cmd="$cmd --host '$PROVIDER_HOST'"
            echo "$cmd"
            ;;
        *)
            echo "Error: Unknown provider type '$PROVIDER_TYPE'" >&2
            return 1
            ;;
    esac
}

RESOLVED_CMD=$(build_provider_cmd) || {
    rm -f "$MARKER_PATH"
    exit 1
}

# Independence on the resolved models before any reviewer runs (issue #667).
rm -f "$CCT_REVIEW_MODEL_FILE"
resolve_reviewer_model
if ! check_independence pre; then
    echo "Error: $INDEPENDENCE_DETAIL" >&2
    rm -f "$MARKER_PATH"
    exit 1
fi

# Detect timeout command
TIMEOUT_CMD=""
if command -v timeout &>/dev/null; then
    TIMEOUT_CMD="timeout"
elif command -v gtimeout &>/dev/null; then
    TIMEOUT_CMD="gtimeout"
fi

echo "Running peer review via '$PEER_PROVIDER' (type: $PROVIDER_TYPE)..." >&2

# THE PROVIDER RUNS IN THE MARKER'S PROJECT, not in whatever directory the
# caller happened to be in. Without the cd, a runner invoked from elsewhere
# reviewed that other checkout while writing its artifact into the marker's
# project — measured: `provider ran in: …/elsewhere`, `artifact landed:
# …/proj/specs/demo/collaboration`. Every provider command is built from
# absolute paths, so the cd changes nothing else.
if [[ -n "$TIMEOUT_CMD" ]]; then
    REVIEW_OUTPUT=$(cd "$PROJECT_DIR" && $TIMEOUT_CMD "$TIMEOUT_SEC" bash -c "$RESOLVED_CMD" 2>&1) && REVIEW_EXIT=0 || REVIEW_EXIT=$?
else
    REVIEW_OUTPUT=$(cd "$PROJECT_DIR" && bash -c "$RESOLVED_CMD" 2>&1) && REVIEW_EXIT=0 || REVIEW_EXIT=$?
fi

# Check for timeout
if [[ $REVIEW_EXIT -eq 124 || $REVIEW_EXIT -eq 143 ]]; then
    echo "Error: Provider '$PEER_PROVIDER' timed out after ${TIMEOUT_SEC}s." >&2
    exit 1
fi

# Unwrap Claude CLI JSON output (reported model + review text), then
# re-check independence on the model actually reported only (#667).
unwrap_provider_output
resolve_reviewer_model
if ! check_independence post; then
    echo "Error: $INDEPENDENCE_DETAIL" >&2
    rm -f "$MARKER_PATH"
    exit 1
fi

# ── Determine artifact path and mode ──────────────────────────

if [[ "$PHASE" == "plan" ]]; then
    ARTIFACT_NAME="plan-consult.md"
    MODE="consult"
else
    ARTIFACT_NAME="build-review.md"
    MODE="review"
fi

COLLAB_DIR="$PROJECT_DIR/specs/$FEATURE_ID/collaboration"
mkdir -p "$COLLAB_DIR"
ARTIFACT_PATH="$COLLAB_DIR/$ARTIFACT_NAME"

# ── Parse verdict from review output ──────────────────────────

# Extract the verdict (#200) — the SAME parser as review-round-runner.sh,
# from scripts/lib/review-verdict.sh. This previously matched the bare
# word PASS anywhere in the output, and this runner's request contains
# "a verdict: PASS, FAIL, or INCONCLUSIVE", so any prompt-echoing provider
# verdicted PASS unconditionally — on an artifact the auto-build driver
# hard-gates on. Two copies of this logic is what let the two runners
# drift apart in the first place; there is now one.
VERDICT=$(rv_extract_verdict "$REVIEW_OUTPUT")
VERDICT="${VERDICT:-INCONCLUSIVE}"

# Count blocking findings (lines starting with "- " under a "Blocking" header)
BLOCKING_COUNT=0
if echo "$REVIEW_OUTPUT" | grep -qi "blocking"; then
    BLOCKING_COUNT=$(echo "$REVIEW_OUTPUT" | awk '/[Bb]locking/{found=1; next} /^$|^#/{found=0} found && /^- /{count++} END{print count+0}')
fi

# If provider failed, force FAIL verdict
if [[ $REVIEW_EXIT -ne 0 ]]; then
    VERDICT="FAIL"
fi

# ── Write collaboration artifact ──────────────────────────────

TODAY=$(date +%Y-%m-%d)

cat > "$ARTIFACT_PATH" << ARTIFACT_EOF
---
feature_id: $FEATURE_ID
date: $TODAY
status: final
phase: $PHASE
mode: $MODE
subject_provider: $SUBJECT_PROVIDER
peer_provider: $PEER_PROVIDER
peer_profile: $PEER_PROVIDER
subject_model: ${SUBJECT_MODEL:-}
subject_model_status: ${SUBJECT_MODEL_STATUS:-unverified}
peer_model: ${PEER_MODEL:-}
peer_model_status: ${PEER_MODEL_STATUS:-unverified}
independence: ${INDEPENDENCE:-independent}
independence_reason: ${INDEPENDENCE_REASON:-}
same_model_exception_reason: ${SAME_MODEL_EXCEPTION_REASON:-}
runner_fingerprint: $RUNNER_FINGERPRINT
verdict: $VERDICT
blocking_findings_open: $BLOCKING_COUNT
target_ref: $TARGET_REF
---

# Peer Review: $FEATURE_ID — $(echo "$PHASE" | awk '{print toupper(substr($0,1,1)) substr($0,2)}') Phase

**Reviewer**: $PEER_PROVIDER
**Builder model**: ${SUBJECT_MODEL:-not recorded} (${SUBJECT_MODEL_STATUS:-unverified})
**Reviewer model**: ${PEER_MODEL:-not recorded} (${PEER_MODEL_STATUS:-unverified})
**Independence**: ${INDEPENDENCE:-independent}${INDEPENDENCE_REASON:+ (${INDEPENDENCE_REASON})}$(if [[ "${INDEPENDENCE:-}" == "exception" ]]; then printf '\n**Independence exception**: %s (declared by the owner in automation.json)' "${SAME_MODEL_EXCEPTION_REASON}"; fi)
**Scope**: $REVIEW_SCOPE

$REVIEW_OUTPUT
ARTIFACT_EOF

echo "Artifact written to $ARTIFACT_PATH" >&2
echo "Verdict: $VERDICT (blocking findings: $BLOCKING_COUNT)" >&2

# Marker is cleaned up by the EXIT trap

if [[ "$VERDICT" == "FAIL" || $REVIEW_EXIT -ne 0 ]]; then
    exit 1
fi

exit 0
