#!/usr/bin/env bash
set -euo pipefail

# review-round-runner.sh — Execute one review round
#
# Reads state.json, creates a snapshot sandbox, spawns the reviewer,
# parses structured findings, writes findings-round-N.json, updates
# state.json, and returns the verdict.
#
# Usage: review-round-runner.sh <project-dir>
# Exit:  0 = PASS, 1 = FAIL/INVALID, 2 = BREAKER_TRIPPED,
#        3 = PROVIDER_ERROR (the reviewer never ran — #204)
#        4 = RUNNER_ERROR (script crash — #229)
#        5 = REFUSED (a precondition failed before any reviewer ran, e.g.
#            uncommitted changes — not a review verdict)
#        6 = INDEPENDENCE_REFUSED (builder and reviewer model are the same,
#            or their difference cannot be established; no verdict accepted)
#
# Requires: jq, shasum or sha256sum
# Env:      CCT_PROVIDER_PROFILE (optional, default ~/.cct/providers.toml)
#           CCT_REVIEW_MAX_ROUNDS (optional, default 5)
#           CCT_REVIEW_TIMEOUT_SEC (optional, default 900)
#           CCT_REVIEW_STALE_THRESHOLD (optional, default 2)

# ── Guards ────────────────────────────────────────────────────

if [[ $# -lt 1 ]]; then
    echo "Usage: review-round-runner.sh <project-dir> [--probe --peer NAME [--subject NAME] --out FILE]" >&2
    exit 1
fi

# --probe (auto-build-reviewer-probe): one small request through the
# same provider resolution, adapter command, sandbox environment,
# timeout and verdict parser a round uses, requiring a parseable
# verdict. Readiness, not review quality. Touches no review state.
PROBE=false
PROBE_PEER=""
PROBE_SUBJECT="claude"
PROBE_OUT=""
_rr_project_arg="$1"
shift
while [[ $# -gt 0 ]]; do
    case "$1" in
        --probe)   PROBE=true; shift ;;
        --peer)    PROBE_PEER="${2:?--peer requires a provider name}"; shift 2 ;;
        --subject) PROBE_SUBJECT="${2:?--subject requires a provider name}"; shift 2 ;;
        --out)     PROBE_OUT="${2:?--out requires a file path}"; shift 2 ;;
        *)
            echo "Error: unknown argument: $1" >&2
            exit 1
            ;;
    esac
done
set -- "$_rr_project_arg"

# #229: the EXIT trap (line ~335) remaps unexpected exit codes (> 4)
# to code 4 (RUNNER_ERROR) so the driver has a defined arm for script
# crashes.  PREV_DISP (below) is null-tolerant to fix the specific
# crash site (.resolutions[] on a dispositions-only file).
PROJECT_DIR="$(cd "$1" && pwd)"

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

# Review state dir — overridable so a caller (e.g. the auto-build driver
# running an advisory panel reviewer) can run a review in isolation, without
# touching the canonical .cct/review/ state the gating loop depends on. The
# default is unchanged.
REVIEW_DIR="${CCT_REVIEW_DIR:-$PROJECT_DIR/.cct/review}"

# Out-of-band actual-model channel: provider adapters write the model the
# endpoint reported here (never parsed from reviewer text, like the cost file).
export CCT_REVIEW_MODEL_FILE="$REVIEW_DIR/invocation-model.json"

# A CLI provider that answers with Claude Code's JSON result
# (claude -p --output-format json) is unwrapped: the review text is its
# .result and its .modelUsage/.model is the reported reviewer model (#667).
# Plain-text CLI output is left alone (and has no reported model).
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

# The probe touches no review state, so it needs no state dir.
if [[ ! -d "$REVIEW_DIR" && "$PROBE" != "true" ]]; then
    echo "Error: No review state dir at $REVIEW_DIR" >&2
    exit 1
fi

if ! command -v jq &>/dev/null; then
    echo "Error: jq is required but not installed." >&2
    exit 1
fi

# ── Configuration ─────────────────────────────────────────────

STATE_FILE="$REVIEW_DIR/state.json"
PROFILE="${CCT_PROVIDER_PROFILE:-$(cct_home_path providers.toml)}"
MAX_ROUNDS="${CCT_REVIEW_MAX_ROUNDS:-5}"
TIMEOUT_SEC="${CCT_REVIEW_TIMEOUT_SEC:-900}"
STALE_THRESHOLD="${CCT_REVIEW_STALE_THRESHOLD:-2}"
BASE_REF="${CCT_REVIEW_BASE_REF:-HEAD~1}"
DIFF_MAX_LINES="${CCT_REVIEW_DIFF_MAX_LINES:-500}"

if [[ ! -f "$PROFILE" ]]; then
    if HOME_NOTE="$(cct_home_unmigrated_note "$PROFILE")"; then echo "Error: $HOME_NOTE" >&2; exit 1; fi
    echo "Error: Provider profile not found: $PROFILE" >&2
    exit 1
fi

# ── TOML helpers ──────────────────────────────────────────────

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

toml_get_array() {
    local file="$1" section="$2" key="$3"
    local raw
    raw=$(toml_get "$file" "$section" "$key")
    if [[ -z "$raw" ]]; then return; fi
    echo "$raw" | tr -d '[]' | tr ',' '\n' | sed 's/^ *"//;s/" *$//'
}

# ── Load provider config ─────────────────────────────────────

load_provider_config() {
    local name="$1"
    local section="providers.$name"

    PROVIDER_TYPE=$(toml_get "$PROFILE" "$section" "type")
    COMMAND_TEMPLATE=$(toml_get "$PROFILE" "$section" "command")
    PROVIDER_TIMEOUT=$(toml_get "$PROFILE" "$section" "timeout_sec")
    HEALTHCHECK=$(toml_get "$PROFILE" "$section" "healthcheck")
    PROVIDER_MODEL=$(toml_get "$PROFILE" "$section" "model")
    PROVIDER_BASE_URL=$(toml_get "$PROFILE" "$section" "base_url")
    PROVIDER_API_KEY_ENV=$(toml_get "$PROFILE" "$section" "api_key_env")
    PROVIDER_MAX_TOKENS=$(toml_get "$PROFILE" "$section" "max_tokens")
    PROVIDER_TEMPERATURE=$(toml_get "$PROFILE" "$section" "temperature")
    PROVIDER_HOST=$(toml_get "$PROFILE" "$section" "host")
    # disable_thinking = true → the adapter asks a reasoning model for
    # an answer, not a hidden monologue (#190 run 3).
    PROVIDER_DISABLE_THINKING=$(toml_get "$PROFILE" "$section" "disable_thinking")
    # price_usd_per_mtok_input / _output: with both set, the adapter
    # prices the response's usage and the round is MEASURED (a
    # conservative calculated cost at peak cache-miss rates) instead of
    # debited at the driver's flat estimate.
    PROVIDER_PRICE_INPUT=$(toml_get "$PROFILE" "$section" "price_usd_per_mtok_input")
    PROVIDER_PRICE_OUTPUT=$(toml_get "$PROFILE" "$section" "price_usd_per_mtok_output")

    if [[ -z "$PROVIDER_TYPE" ]]; then PROVIDER_TYPE="cli"; fi
    PROVIDER_TIMEOUT="${PROVIDER_TIMEOUT:-300}"

    case "$PROVIDER_TYPE" in
        cli|custom)
            [[ -z "$COMMAND_TEMPLATE" ]] && { echo "Error: No command for $PROVIDER_TYPE provider '$name'" >&2; return 1; }
            ;;
        openai-compatible)
            [[ -z "$PROVIDER_BASE_URL" ]] && { echo "Error: No base_url for provider '$name'" >&2; return 1; }
            [[ -z "$PROVIDER_MODEL" ]] && { echo "Error: No model for provider '$name'" >&2; return 1; }
            ;;
        ollama)
            [[ -z "$PROVIDER_MODEL" ]] && { echo "Error: No model for provider '$name'" >&2; return 1; }
            ;;
    esac
    return 0
}

run_healthcheck() {
    local hc="$1"
    if [[ -z "$hc" ]]; then return 0; fi
    bash -c "$hc" &>/dev/null
}

# resolve_fallback_provider <subject> — walk the subject's fallback
# chain; the first provider that loads and passes its healthcheck
# becomes PEER_PROVIDER (return 0). Nothing healthy: return 1 with
# PEER_PROVIDER unchanged.
resolve_fallback_provider() {
    # resolve_fallback_provider <subject> [skip] — `skip` is the provider
    # that just failed a round; it is never its own fallback.
    local subject="$1" skip="${2:-}" chain fallback
    chain=$(toml_get_array "$PROFILE" "defaults" "fallback_chain.$subject")
    [[ -z "$chain" ]] && return 1
    while IFS= read -r fallback; do
        [[ -z "$fallback" ]] && continue
        if [[ "$fallback" == "$subject" ]]; then
            echo "Skipping '$fallback' (same as subject provider)." >&2
            continue
        fi
        if [[ -n "$skip" && "$fallback" == "$skip" ]]; then
            echo "Skipping '$fallback' (the provider that just failed)." >&2
            continue
        fi
        if load_provider_config "$fallback" && run_healthcheck "$HEALTHCHECK"; then
            echo "Using fallback provider '$fallback'." >&2
            PEER_PROVIDER="$fallback"
            return 0
        fi
    done <<< "$chain"
    return 1
}

provider_fingerprint() {
    local input="$PROVIDER_TYPE:${COMMAND_TEMPLATE:-}:${PROVIDER_BASE_URL:-}:${PROVIDER_MODEL:-}"
    if command -v shasum &>/dev/null; then
        echo "$input" | shasum -a 256 | cut -d' ' -f1
    elif command -v sha256sum &>/dev/null; then
        echo "$input" | sha256sum | cut -d' ' -f1
    else
        echo "unknown"
    fi
}

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
ADAPTER_DIR="$SCRIPT_DIR/provider-adapters"

build_provider_cmd() {
    case "$PROVIDER_TYPE" in
        cli|custom)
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
            [[ "${PROVIDER_DISABLE_THINKING:-}" == "true" ]] && cmd="$cmd --no-thinking"
            if [[ -n "${PROVIDER_PRICE_INPUT:-}" || -n "${PROVIDER_PRICE_OUTPUT:-}" ]]; then
                cmd="$cmd --price-input '${PROVIDER_PRICE_INPUT:-}' --price-output '${PROVIDER_PRICE_OUTPUT:-}'"
            fi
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

# The reviewer runs inside the sandbox directory with a read-only env
# marker. SSH_AUTH_SOCK and GPG_AGENT_INFO are unset to prevent commit
# signing. Shared by a round and by the probe.
SANDBOX_ENV="env -u SSH_AUTH_SOCK -u GPG_AGENT_INFO CCT_READ_ONLY=true"
TIMEOUT_CMD=""
if command -v timeout &>/dev/null; then
    TIMEOUT_CMD="timeout"
elif command -v gtimeout &>/dev/null; then
    TIMEOUT_CMD="gtimeout"
fi

# The output-format text every request carries. The verdict shape is
# described in prose and never instantiated, so a provider that echoes
# the request cannot forge a verdict (see lib/review-verdict.sh).
required_output_format() {
    cat << 'FMT_EOF'
## Required Output Format

You MUST structure your response with these exact sections.

### Summary
2-3 sentences summarizing the review.

### Findings
For each finding, use this exact format (one per line):
FINDING|<severity>|<category>|<file>|<line_hint>|<description>|<suggested_fix>

Where:
- severity: blocking, warning, or note
- category: correctness, security, style, performance, design, testing, documentation
- file: path relative to project root
- line_hint: semantic anchor (e.g., "near variable expansion in query function")
- description: clear description of the issue
- suggested_fix: actionable fix suggestion

### Verdict
End your response with a heading line consisting of three hash marks, a
space, and the word Verdict — nothing else on that line. On the next line
write exactly one bare word and nothing else: PASS, FAIL, or
INCONCLUSIVE. A response with no such section is treated as INCONCLUSIVE,
which fails the gate.
FMT_EOF
}

# read_invocation_cost <cost-file> — the ONE reading of the adapter's
# out-of-band cost file, for a round and for the probe: the result
# element of a slurped CLI stream, or the purpose-written single
# {"total_cost_usd": N} object; only a non-negative number is a
# measurement, anything else is unmetered (empty). See the round's
# comment block for why no tail fallback exists here.
read_invocation_cost() {
    jq -r -s 'map(if type == "array" then .[] else . end)
           | ([.[] | select(.type? == "result")] | last)
             // (if (length == 1) and ((.[0] | type) == "object")
                    and ((.[0] | has("type")) | not)
                 then .[0] else {} end)
           | if (type == "object") and ((.total_cost_usd | type) == "number")
              and (.total_cost_usd >= 0)
           then .total_cost_usd else empty end' "$1" 2>/dev/null || true
}

# ── Probe (auto-build-reviewer-probe) ────────────────────────
# run_probe: the real path — provider resolution with the subject's
# fallback chain, the adapter command, the sandbox environment, the
# provider's timeout, the shared verdict parser — over a fixed one-line
# diff. Exit 0 = a verdict was parsed; 2 = nothing in the chain passed
# its healthcheck; 3 = a provider ran and no verdict could be parsed.
run_probe() {
    local requested="$PROBE_PEER" subject="$PROBE_SUBJECT" out="$PROBE_OUT"
    if [[ -z "$requested" || -z "$out" ]]; then
        echo "Error: --probe needs --peer NAME and --out FILE" >&2
        exit 1
    fi
    PEER_PROVIDER="$requested"
    local resolved=true
    if ! load_provider_config "$PEER_PROVIDER"; then
        resolved=false
    elif ! run_healthcheck "$HEALTHCHECK"; then
        echo "Healthcheck failed for '$PEER_PROVIDER', trying fallback chain..." >&2
        resolve_fallback_provider "$subject" || resolved=false
    fi
    if [[ "$resolved" != "true" ]]; then
        jq -n --arg req "$requested" \
            '{probe: true, requested_provider: $req, provider: null, provider_type: null,
              fingerprint: null, exit_code: null, verdict: null, parseable: false,
              duration_sec: 0, invocation_cost_usd: null,
              error: ("no provider in the chain for " + $req + " passed its healthcheck"),
              output_tail: ""}' > "$out"
        echo "Probe: no provider available for '$requested'." >&2
        exit 2
    fi
    local fingerprint
    fingerprint=$(provider_fingerprint)

    REVIEW_REQUEST=$(mktemp)
    {
        cat << 'PROBE_EOF'
# Reviewer Readiness Probe

This is not a review of real work. Before an unattended auto-build run
starts, the driver checks that this reviewer can answer a review request
in the required format. Review the one-line change below and answer in
the format described. Any verdict is acceptable; the format is what is
being checked.

## Changes to Review

```diff
--- a/README.md
+++ b/README.md
@@ -1 +1 @@
-# Demo
+# Demo project
```

PROBE_EOF
        required_output_format
    } > "$REVIEW_REQUEST"

    local cmd sandbox output="" rc=0 started ended cost_file cost="" verdict error="" tail
    cmd=$(build_provider_cmd) || { rm -f "$REVIEW_REQUEST"; exit 1; }
    sandbox=$(mktemp -d)
    cost_file="$sandbox/invocation-cost.json"
    export CCT_REVIEW_COST_FILE="$cost_file"
    # The probe runs without a review state dir: keep its model channel
    # beside its cost file in the sandbox (#667).
    CCT_REVIEW_MODEL_FILE="$sandbox/invocation-model.json"
    export CCT_REVIEW_MODEL_FILE
    started=$(date +%s)
    if [[ -n "$TIMEOUT_CMD" ]]; then
        output=$(cd "$sandbox" && $TIMEOUT_CMD "$PROVIDER_TIMEOUT" $SANDBOX_ENV bash -c "$cmd" 2>&1) || rc=$?
    else
        output=$(cd "$sandbox" && $SANDBOX_ENV bash -c "$cmd" 2>&1) || rc=$?
    fi
    ended=$(date +%s)
    rm -f "$REVIEW_REQUEST"
    if [[ -f "$cost_file" ]]; then
        cost=$(read_invocation_cost "$cost_file")
    fi
    REVIEW_OUTPUT="$output"
    unwrap_provider_output
    output="$REVIEW_OUTPUT"
    rm -rf "$sandbox"
    verdict=$(rv_extract_verdict "$output")
    if [[ $rc -eq 124 || $rc -eq 143 ]]; then
        error="timed out after ${PROVIDER_TIMEOUT}s"
    elif [[ -z "$verdict" ]]; then
        error="no parseable verdict in the reviewer's answer (exit $rc)"
    fi
    tail=$(printf '%s' "$output" | tail -c 400)
    jq -n --arg req "$requested" --arg prov "$PEER_PROVIDER" --arg type "$PROVIDER_TYPE" \
        --arg fp "$fingerprint" --argjson rc "$rc" --arg verdict "$verdict" \
        --argjson dur "$((ended - started))" --arg cost "$cost" --arg err "$error" --arg tail "$tail" \
        '{probe: true, requested_provider: $req, provider: $prov, provider_type: $type,
          fingerprint: $fp, exit_code: $rc,
          verdict: (if $verdict == "" then null else $verdict end),
          parseable: ($verdict != ""), duration_sec: $dur,
          invocation_cost_usd: (if $cost == "" then null else ($cost | tonumber) end),
          error: (if $err == "" then null else $err end), output_tail: $tail}' > "$out"
    if [[ -n "$verdict" ]]; then
        echo "Probe: '$PEER_PROVIDER' answered $verdict in $((ended - started))s." >&2
        exit 0
    fi
    echo "Probe: '$PEER_PROVIDER' gave no parseable verdict — $error" >&2
    exit 3
}

if [[ "$PROBE" == "true" ]]; then
    run_probe
fi

# ── Load or initialize state ─────────────────────────────────

if [[ -f "$STATE_FILE" ]]; then
    CURRENT_ROUND=$(jq -r '.current_round // 0' "$STATE_FILE")
    ATTEMPT=$(jq -r '.attempt // 1' "$STATE_FILE")
    LOOP_START=$(jq -r '.loop_start // 0' "$STATE_FILE")
    if [[ "$LOOP_START" == "0" || -z "$LOOP_START" ]]; then
        LOOP_START=$(date +%s)
    fi
    FEATURE_ID=$(jq -r '.feature_id // empty' "$STATE_FILE")
    PHASE=$(jq -r '.phase // empty' "$STATE_FILE")
    SUBJECT_PROVIDER=$(jq -r '.subject_provider // empty' "$STATE_FILE")
    PEER_PROVIDER=$(jq -r '.peer_provider // empty' "$STATE_FILE")
    REVIEW_SCOPE=$(jq -r '.review_scope // "both"' "$STATE_FILE")
    REVIEW_SPECIALIZATION=$(jq -r '.review_specialization // empty' "$STATE_FILE")
    TARGET_REF=$(jq -r '.target_ref // empty' "$STATE_FILE")
    PHASE_NUM=$(jq -r '.phase_num // empty' "$STATE_FILE" 2>/dev/null || true)
    STATE_HAS_RUN_ATTEMPT=$(jq -r 'if has("run_attempt") then "true" else "false" end' "$STATE_FILE" 2>/dev/null || echo false)
    if [[ "$STATE_HAS_RUN_ATTEMPT" == "true" ]]; then
        # Auto-build state: the driver recorded the builder model from the
        # session's own result (never a self-report).
        SUBJECT_MODEL=$(jq -r '.subject_model // empty' "$STATE_FILE" 2>/dev/null || true)
        SUBJECT_MODEL_STATUS=$(jq -r '.subject_model_status // "unverified"' "$STATE_FILE" 2>/dev/null || echo unverified)
    else
        # Interactive state (/review-submit): a session's self-written model
        # is not proof (#667). Read it from the session transcript via
        # session_id; otherwise record it as unverified.
        INTERACTIVE_SESSION_ID=$(jq -r '.session_id // empty' "$STATE_FILE" 2>/dev/null || true)
        SUBJECT_MODEL=$(rv_session_transcript_model "$INTERACTIVE_SESSION_ID" 2>/dev/null || true)
        if [[ -n "$SUBJECT_MODEL" ]]; then
            SUBJECT_MODEL_STATUS="reported"
        else
            SUBJECT_MODEL=""
            SUBJECT_MODEL_STATUS="unverified"
        fi
    fi
    STATE_HAS_EXCEPTION=$(jq -r 'has("same_model_exception_reason")' "$STATE_FILE" 2>/dev/null || echo false)
    SAME_MODEL_EXCEPTION_REASON=$(jq -r '.same_model_exception_reason // empty' "$STATE_FILE" 2>/dev/null || true)
else
    echo "Error: state.json not found. Create it via /review-submit." >&2
    exit 1
fi
# A Shape-Up pitch keeps its SDD artifacts under specs/pitches/<id>/
# (#405); resolve a bare id the way the driver and the spec gates do.
SPEC_SUBDIR="specs/${FEATURE_ID:-}"
if [[ -n "${FEATURE_ID:-}" && ! -d "$PROJECT_DIR/specs/$FEATURE_ID" && -d "$PROJECT_DIR/specs/pitches/$FEATURE_ID" ]]; then
    SPEC_SUBDIR="specs/pitches/$FEATURE_ID"
fi

# Interactive states do not always carry the frozen exception field: read
# the owner's declaration from the feature's automation.json when the state
# lacks the key. An auto-build state always has the key (empty when absent),
# so a frozen run never picks up a live edit.
if [[ "${STATE_HAS_EXCEPTION:-false}" != "true" ]]; then
    AUTO_CFG="$PROJECT_DIR/$SPEC_SUBDIR/automation.json"
    if [[ -f "$AUTO_CFG" ]]; then
        SAME_MODEL_EXCEPTION_REASON=$(jq -r '.review.allow_same_model.reason // empty' "$AUTO_CFG" 2>/dev/null || true)
    fi
fi
SAME_MODEL_EXCEPTION_REASON=$(printf '%s' "${SAME_MODEL_EXCEPTION_REASON:-}" | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')
# Phase-to-group mapping follows the driver's enumerate_phases (positional
# '## US<n>:' groups); a config override or a missing group is "unknown" and
# the owner exception is refused there (#667 review).
PHASE_R3_STATE=$(rv_phase_r3_state "$PROJECT_DIR" "$FEATURE_ID" "$PHASE_NUM")
PHASE_R3=false
[[ "$PHASE_R3_STATE" == "r3" ]] && PHASE_R3=true
PEER_MODEL=""
PEER_MODEL_STATUS="unverified"
PEER_MODEL_CONFIGURED=""
INDEPENDENCE=""
INDEPENDENCE_REASON=""
INDEPENDENCE_DETAIL=""
INDEPENDENCE_REFUSAL=""
resolve_reviewer_model() {
    PEER_MODEL=""
    PEER_MODEL_STATUS="unverified"
    PEER_MODEL_CONFIGURED="${PROVIDER_MODEL:-}"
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
# check_independence pre|post. Before invocation a configured model may be
# used to refuse an obvious same-model reviewer early; after the review only
# a model the provider/adapter actually reported counts as established — a
# configured model or a CLI that reports none counts as unverified (#667).
check_independence() {
    local mode="${1:-post}"
    local sm="${SUBJECT_MODEL:-}" ss="${SUBJECT_MODEL_STATUS:-unverified}"
    local pm="${PEER_MODEL:-}" ps="${PEER_MODEL_STATUS:-unverified}"
    INDEPENDENCE=""
    INDEPENDENCE_REASON=""
    INDEPENDENCE_DETAIL=""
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
        # The reviewer's actual model is only known after it runs (adapter
        # report / CLI JSON); the post-invocation check decides.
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
write_independence_refusal() {
    local r="${1:-0}" path="$REVIEW_DIR/independence-refusal.json"
    mkdir -p "$REVIEW_DIR" 2>/dev/null || true
    jq -n --argjson round "$r" --arg detail "$INDEPENDENCE_DETAIL" --arg reason "$INDEPENDENCE_REASON" \
        --arg sp "${SUBJECT_PROVIDER:-}" --arg sm "${SUBJECT_MODEL:-}" --arg sst "${SUBJECT_MODEL_STATUS:-unverified}" \
        --arg pp "${PEER_PROVIDER:-}" --arg pm "${PEER_MODEL:-}" --arg pst "${PEER_MODEL_STATUS:-unverified}" \
        --arg r3 "${PHASE_R3:-false}" --arg ex "${SAME_MODEL_EXCEPTION_REASON:-}" \
        '{round:$round, detail:$detail, reason:$reason,
          subject_provider:$sp, subject_model:(if $sm=="" then null else $sm end), subject_model_status:$sst,
          reviewer_provider:$pp, reviewer_model:(if $pm=="" then null else $pm end), reviewer_model_status:$pst,
          r3_phase:($r3=="true"), same_model_exception_reason:(if $ex=="" then null else $ex end)}' \
        > "$path" 2>/dev/null || true
}

NEXT_ROUND=$((CURRENT_ROUND + 1))

# #227 D1: the ceiling counts rounds IN THIS ATTEMPT, not cumulatively.
# Round numbering is deliberately monotonic (a breaker after round 5 is
# followed by round 6, not 1), so a fixed cumulative ceiling made
# `/review-decide retry` structurally impossible to satisfy: NEXT_ROUND was
# already > MAX_ROUNDS before the reviewer was ever invoked, and the breaker
# re-tripped immediately. Monotonic numbering and a per-attempt budget are
# both preserved by remembering where the current attempt began.
#
# Self-maintaining on purpose: /review-decide increments `attempt`, and the
# runner notices the change here. Requiring the command to also write
# attempt_start_round would put a safety invariant in a model's hands.
ATTEMPT_START_ROUND=$(jq -r '.attempt_start_round // 0' "$STATE_FILE" 2>/dev/null)
LAST_ATTEMPT=$(jq -r '.last_attempt // empty' "$STATE_FILE" 2>/dev/null)
ATTEMPT_CHANGED=false
# Reset ONLY when the attempt is KNOWN to have changed. A state written
# before this field existed has no last_attempt, and treating that as "a new
# attempt starts here" would silently forgive an already-exhausted budget on
# the first run after upgrade — the anchor stays 0, i.e. the old cumulative
# behaviour, until a real retry moves it.
if [[ -n "$LAST_ATTEMPT" && "$LAST_ATTEMPT" != "$ATTEMPT" ]]; then
    ATTEMPT_CHANGED=true
    ATTEMPT_START_ROUND="$CURRENT_ROUND"
elif [[ -z "$LAST_ATTEMPT" ]] && [[ "$ATTEMPT" -gt 1 ]]; then
    # The breaker exits BEFORE state is rewritten, so the run that tripped it
    # never persisted last_attempt — and the retry that follows would look
    # like legacy state. `attempt` only advances via /review-decide retry, so
    # attempt > 1 with no anchor IS a retry, and it gets a fresh budget.
    ATTEMPT_CHANGED=true
    ATTEMPT_START_ROUND="$CURRENT_ROUND"
fi
ROUNDS_THIS_ATTEMPT=$((NEXT_ROUND - ATTEMPT_START_ROUND))

# ── Dirty worktree check ─────────────────────────────────────

if [[ -n "$(git -C "$PROJECT_DIR" status --porcelain 2>/dev/null | grep -Ev '^.. \.cct/')" ]]; then
    echo '{"error": "uncommitted_changes", "message": "commit or stash before submitting for review"}' >&2
    exit 5
fi

# ── Circuit breakers (build phase only) ──────────────────────
# Plan-phase review is advisory and single-round — no breakers apply.

if [[ "$PHASE" != "plan" ]]; then

    # Round limit — per attempt (#227 D1)
    if [[ "$ROUNDS_THIS_ATTEMPT" -gt "$MAX_ROUNDS" ]]; then
        cat > "$REVIEW_DIR/breaker-tripped.json" << BREAKER_EOF
{
  "breaker": "max_rounds",
  "rounds_completed": $CURRENT_ROUND,
  "rounds_this_attempt": $((CURRENT_ROUND - ATTEMPT_START_ROUND)),
  "attempt_start_round": $ATTEMPT_START_ROUND,
  "max_rounds": $MAX_ROUNDS,
  "attempt": $ATTEMPT,
  "action": "Run /review-decide approve|reject|retry — retry starts a fresh round budget for the next attempt"
}
BREAKER_EOF
        echo "Circuit breaker: max rounds ($MAX_ROUNDS) reached after $((CURRENT_ROUND - ATTEMPT_START_ROUND)) round(s) in attempt $ATTEMPT (round $CURRENT_ROUND overall)." >&2
        exit 2
    fi

    # Wall-clock timeout
    NOW=$(date +%s)
    if [[ -n "$LOOP_START" ]]; then
        ELAPSED=$((NOW - LOOP_START))
        if [[ "$ELAPSED" -ge "$TIMEOUT_SEC" ]]; then
            cat > "$REVIEW_DIR/breaker-tripped.json" << BREAKER_EOF
{
  "breaker": "timeout",
  "rounds_completed": $CURRENT_ROUND,
  "elapsed_sec": $ELAPSED,
  "timeout_sec": $TIMEOUT_SEC,
  "attempt": $ATTEMPT,
  "action": "Run /review-decide approve|reject|retry"
}
BREAKER_EOF
            echo "Circuit breaker: wall-clock timeout (${TIMEOUT_SEC}s) after ${ELAPSED}s." >&2
            exit 2
        fi
    fi

    # Stale findings
    if [[ "$ATTEMPT_CHANGED" != "true" && "$CURRENT_ROUND" -ge 2 && -f "$STATE_FILE" ]]; then
        # Buckets first (#227 D3): per-id staleness misses a reviewer that
        # rewords, because every restatement arrives with a fresh id.
        STALE_IDS=$(jq -r --argjson threshold "$STALE_THRESHOLD" '
            ((.findings // {}) + (.repeats // {})) | to_entries[] |
            select(.value.consecutive_fixed >= $threshold) |
            .key
        ' "$STATE_FILE" 2>/dev/null)

        if [[ -n "$STALE_IDS" ]]; then
            STALE_DETAILS=$(jq --argjson threshold "$STALE_THRESHOLD" '
                [((.findings // {}) + (.repeats // {})) | to_entries[] |
                 select(.value.consecutive_fixed >= $threshold) |
                 {id: .key,
                  description: (.value.description // ("recurring \(.value.category) finding in \(.value.file) — reworded each round")),
                  rounds_seen: .value.rounds_seen,
                  consecutive_fixed: .value.consecutive_fixed}]
            ' "$STATE_FILE" 2>/dev/null)

            cat > "$REVIEW_DIR/breaker-tripped.json" << BREAKER_EOF
{
  "breaker": "stale_findings",
  "rounds_completed": $CURRENT_ROUND,
  "stale_threshold": $STALE_THRESHOLD,
  "stale_findings": $STALE_DETAILS,
  "attempt": $ATTEMPT,
  "action": "Run /review-decide approve|reject|retry"
}
BREAKER_EOF
            echo "Circuit breaker: stale findings detected (threshold: $STALE_THRESHOLD consecutive rounds with 'fixed' disposition)." >&2
            exit 2
        fi
    fi

fi  # end build-phase-only breakers

# Resolve provider with fallback
load_provider_config "$PEER_PROVIDER" || exit 1

if ! run_healthcheck "$HEALTHCHECK"; then
    echo "Healthcheck failed for '$PEER_PROVIDER', trying fallback chain..." >&2
    FALLBACK_FOUND=false
    if resolve_fallback_provider "$SUBJECT_PROVIDER"; then
        FALLBACK_FOUND=true
    fi

    if [[ "$FALLBACK_FOUND" != "true" ]]; then
        if [[ "$PHASE" == "plan" ]]; then
            # Plan phase: advisory — log failure and exit without breaker
            echo "Error: All providers unavailable (plan review skipped)." >&2
            exit 1
        fi
        cat > "$REVIEW_DIR/breaker-tripped.json" << BREAKER_EOF
{
  "breaker": "provider_unavailable",
  "rounds_completed": $CURRENT_ROUND,
  "primary_provider": "$PEER_PROVIDER",
  "attempt": $ATTEMPT,
  "action": "Run /review-decide approve|reject|retry"
}
BREAKER_EOF
        echo "Circuit breaker: all providers unavailable." >&2
        exit 2
    fi
fi

# Independence is checked on the resolved models before any reviewer runs:
# the builder model recorded by the driver/session and the reviewer model the
# provider profile / adapter reports. A collision or an unverified model is
# refused unless the owner declared review.allow_same_model.reason (never R3).
resolve_reviewer_model
if ! check_independence pre; then
    write_independence_refusal "$NEXT_ROUND"
    echo "Error: $INDEPENDENCE_DETAIL" >&2
    exit 6
fi

# Compute fingerprint after provider resolution
RUNNER_FINGERPRINT=$(provider_fingerprint)

# ── Create snapshot sandbox ──────────────────────────────────

# Snapshot SETUP failures are infrastructure, never a verdict: under raw
# `set -e` a failed mktemp/mkdir exited 1, which the driver reads as
# FAIL/INVALID review content. Guard both to RUNNER_ERROR (code 4).
#
# A snapshot step that fails leaves its message in SNAPSHOT_ERROR_FILE. One
# left by an earlier round goes first, so the file never describes a
# snapshot other than the last one.
SNAPSHOT_ERROR_FILE="$REVIEW_DIR/snapshot-error.txt"
SNAPSHOT_ERROR_LINES=20
rm -f "$SNAPSHOT_ERROR_FILE" 2>/dev/null || true
if ! SNAPSHOT_DIR=$(mktemp -d 2>/dev/null) || [[ -z "$SNAPSHOT_DIR" || ! -d "$SNAPSHOT_DIR" ]]; then
    echo "[review-runner] FATAL: could not create the snapshot directory -- RUNNER_ERROR (code 4)" >&2
    exit 4
fi
trap '_rr_rc=$?; chmod -R u+w "$SNAPSHOT_DIR" 2>/dev/null || true; rm -rf "$SNAPSHOT_DIR" 2>/dev/null || true
if [[ $_rr_rc -gt 6 ]]; then
    echo "[review-runner] FATAL: unexpected exit $_rr_rc -- RUNNER_ERROR (code 4)" >&2
    exit 4
fi
exit $_rr_rc' EXIT

# Record pre-review state for post-review validation
PRE_REVIEW_HEAD=$(git -C "$PROJECT_DIR" rev-parse HEAD 2>/dev/null || echo "none")
PRE_REVIEW_STATUS=$(git -C "$PROJECT_DIR" status --porcelain 2>/dev/null || echo "")

# Copy working tree to snapshot (reviewer runs here, not in real repo).
# tar, not cp -R: a project can legitimately carry read-only directories
# (a stale worktree registration, a read-only vendor tree), and cp -R
# recreates the directory read-only FIRST and then cannot write its
# children — under `set -e` that aborted the runner with exit 1 before
# any review round, indistinguishable from a FAIL verdict. tar defers
# directory modes until extraction ends. .git is excluded at the source
# so reviewer git commands act on nothing; a snapshot that cannot be
# built at all is RUNNER_ERROR, never a verdict.
#
# WHAT is copied: the files git knows about (plus untracked files that
# are not ignored, though the dirty-tree refusal above means a review
# never sees any) — never what .gitignore excludes. The first real
# unattended run (#190, 2026-09-09) copied 32 GB of a gitignored
# benchmark-runs folder, node_modules and a venv for 73 minutes before
# the reviewer was even invoked, against a 90-minute cap; the reviewer
# needs the project's sources, not its build products. A tracked file
# deleted from the working tree is skipped (it has no content to
# review), never a failure.
#
# HOW: three steps (list the files, write the archive to a file, read that
# file), each finished before the next starts, so each step's exit status is
# its own. With a pipe between the two tar processes, a reader that stops at
# the archive's end while the writer still has padding to send gives the
# writer a broken pipe, and the snapshot fails although every file arrived.
# That was reproduced only with a stand-in tar; no stop seen in a real run
# has been traced to it. A step that exits non-zero always fails the
# snapshot: nothing here decides that a reported failure did not matter.
# Each step's stderr is held in a variable, not in a file: a full disk
# under the snapshot would lose the very text that says so.
if ! mkdir -p "$SNAPSHOT_DIR/workspace" 2>/dev/null; then
    echo "[review-runner] FATAL: could not create the snapshot workspace -- RUNNER_ERROR (code 4)" >&2
    exit 4
fi
_rr_snapshot_list() {
    # NUL-separated, existing, non-.git paths: tracked + untracked-unignored.
    # A name that cannot be written ends the list with an error: a short
    # list would be a snapshot that lacks files.
    git -C "$PROJECT_DIR" ls-files -z --cached --others --exclude-standard \
        | while IFS= read -r -d '' _p; do
            [[ "$_p" == .git || "$_p" == .git/* ]] && continue
            [[ -e "$PROJECT_DIR/$_p" || -L "$PROJECT_DIR/$_p" ]] || continue
            printf '%s\0' "$_p" || exit 1
        done
}
# Reports the failed step $1 with its exit status $2 and the end of its
# stderr $3, on stderr and in SNAPSHOT_ERROR_FILE, and exits 4.
# Nothing in here may end the script with another code (`set -e`).
_rr_snapshot_fail() {
    local step="$1" status="$2" err="$3" text
    text="[review-runner] FATAL: could not snapshot the project: $step (exit $status) -- RUNNER_ERROR (code 4)"
    if [[ -n "$err" ]]; then
        # A file name in the output can hold any byte: LC_ALL=C because it
        # need not be valid UTF-8, and control characters other than newline
        # and tab are dropped, so none reaches a terminal. A pipe and no
        # here-string, which needs a temporary file.
        text="$text
[review-runner] error output of $step (the last $SNAPSHOT_ERROR_LINES lines):
$(printf '%s\n' "$err" | tail -n "$SNAPSHOT_ERROR_LINES" \
    | LC_ALL=C tr -d '\000-\010\013-\037\177' | LC_ALL=C sed 's/^/[review-runner] /' || true)"
    else
        text="$text
[review-runner] $step wrote no error output"
    fi
    printf '%s\n' "$text" >&2 || true
    { printf '%s\n' "$text" > "$SNAPSHOT_ERROR_FILE"; } 2>/dev/null || true
    exit 4
}
_rr_file_list="$SNAPSHOT_DIR/files.list"
_rr_archive="$SNAPSHOT_DIR/project.tar"
if git -C "$PROJECT_DIR" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    # The braces let a list file that cannot be opened report it as well.
    _rr_step_err=$({ _rr_snapshot_list > "$_rr_file_list"; } 2>&1) \
        || _rr_snapshot_fail "listing the files" "$?" "$_rr_step_err"
    _rr_step_err=$(tar -C "$PROJECT_DIR" --null -T "$_rr_file_list" -cf "$_rr_archive" 2>&1) \
        || _rr_snapshot_fail "writing the archive" "$?" "$_rr_step_err"
else
    # Not a repository: there are no ignore rules to honour, so the
    # whole tree is the project (the pre-#190 behaviour).
    _rr_step_err=$(tar -C "$PROJECT_DIR" --exclude './.git' --exclude './.git/*' -cf "$_rr_archive" . 2>&1) \
        || _rr_snapshot_fail "writing the archive" "$?" "$_rr_step_err"
fi
_rr_step_err=$(tar -C "$SNAPSHOT_DIR/workspace" -xf "$_rr_archive" 2>&1) \
    || _rr_snapshot_fail "reading the archive" "$?" "$_rr_step_err"
# The reviewer must find nothing beside its workspace.
if ! rm -f "$_rr_file_list" "$_rr_archive" 2>/dev/null; then
    echo "[review-runner] FATAL: could not remove the snapshot's working files -- RUNNER_ERROR (code 4)" >&2
    exit 4
fi
if [[ -e "$SNAPSHOT_DIR/workspace/.git" ]]; then
    echo "[review-runner] FATAL: the snapshot still carries a .git copy -- RUNNER_ERROR (code 4)" >&2
    exit 4
fi
SANDBOX_DIR="$SNAPSHOT_DIR/workspace"

# ── Build review request ─────────────────────────────────────

REVIEW_REQUEST=$(mktemp)

# Include prior findings context if this is a subsequent round
PRIOR_CONTEXT=""
if [[ "$CURRENT_ROUND" -gt 0 ]]; then
    PREV_FINDINGS="$REVIEW_DIR/findings-round-${CURRENT_ROUND}.json"
    PREV_RESOLUTION="$REVIEW_DIR/resolution-round-${CURRENT_ROUND}.json"
    if [[ -f "$PREV_FINDINGS" ]]; then
        PRIOR_CONTEXT="## Prior Round Findings (Round $CURRENT_ROUND)

$(jq -r '.findings[] | "- [\(.severity)] \(.id): \(.description) (file: \(.file))" + (if .test_claim.disputed == true then " — DISPUTED: \(.test_claim.reference) passed (exit 0) when the runner ran it" else "" end)' "$PREV_FINDINGS" 2>/dev/null || echo "(could not parse prior findings)")
"
    fi
    if [[ -f "$PREV_RESOLUTION" ]]; then
        PRIOR_CONTEXT="$PRIOR_CONTEXT
## Builder Resolutions (Round $CURRENT_ROUND)

$(jq -r '(.resolutions // .dispositions // [])[]? | "- \(.finding_id // .id // "?"): \(.disposition // "")\((.detail // .rationale // "") | if . != "" then " — " + . else "" end)"' "$PREV_RESOLUTION" 2>/dev/null || echo "(could not parse prior resolutions)")
"
    fi
fi

# #609: the auto-build driver passes the phase's task group, so a diff
# can be judged against what the phase was meant to build, not only
# against itself (a one-line diff over a six-task group passed review).
PHASE_CONTEXT=""
if [[ -n "${CCT_REVIEW_PHASE_CONTEXT:-}" && -f "$CCT_REVIEW_PHASE_CONTEXT" ]]; then
    PHASE_CONTEXT="## What This Phase Was Meant to Build

$(cat "$CCT_REVIEW_PHASE_CONTEXT")

Judge the diff against every task of this group. A task the diff does not build (skipped, stubbed, or deferred under a cut, a scope drop or a trigger the builder judged met) is a blocking finding, unless the driver lists it above as an owner-stated cut. A cut, scope drop or deferral is the owner's decision alone: a builder's statement that one applies is not one, and neither is a cut line in tasks.md that the driver does not list.
"
fi

cat > "$REVIEW_REQUEST" << REVIEW_EOF
# Peer Review Request — Round $NEXT_ROUND

Feature: $FEATURE_ID
Phase: $PHASE$(if [[ -n "${CCT_ROUTING_PROFILE:-}" ]]; then printf '\nBuilder identity: profile %s (%s/%s/%s) — routed by #109 increment B' "$CCT_ROUTING_PROFILE" "${CCT_ROUTING_BACKEND:-?}" "${CCT_ROUTING_PROVIDER:-?}" "${CCT_ROUTING_MODEL:-?}"; fi)
Scope: $REVIEW_SCOPE$(if [[ -n "${REVIEW_SPECIALIZATION:-}" && "$REVIEW_SPECIALIZATION" != "general" ]]; then echo " | Specialization: $REVIEW_SPECIALIZATION"; fi)
Target ref: $TARGET_REF
Round: $NEXT_ROUND

## Review Instructions

You are a code reviewer.$(if [[ -n "${REVIEW_SPECIALIZATION:-}" && "$REVIEW_SPECIALIZATION" != "general" ]]; then echo " You are the $REVIEW_SPECIALIZATION specialist on a review panel — review primarily through the $REVIEW_SPECIALIZATION lens."; fi) Review the changes and produce structured findings.
$(if [[ "$REVIEW_SCOPE" == "code" ]]; then
    echo "Focus on: code correctness, edge cases, error handling, security vulnerabilities, performance."
elif [[ "$REVIEW_SCOPE" == "design" ]]; then
    echo "Focus on: architecture decisions, API design, interface contracts, scalability, maintainability."
else
    echo "Focus on: code correctness, architecture decisions, security, API design, error handling."
fi)

${PRIOR_CONTEXT}${PHASE_CONTEXT}
## Recent Commits

$(git -C "$PROJECT_DIR" log --oneline -10 2>/dev/null || echo "(no git history)")

## Changes to Review

$(git -C "$PROJECT_DIR" diff "$BASE_REF" --stat 2>/dev/null || echo "(no diff available)")

### Diff

\`\`\`diff
$(git -C "$PROJECT_DIR" diff "$BASE_REF" 2>/dev/null | head -"$DIFF_MAX_LINES" || echo "(no diff available)")
\`\`\`

$(if [[ $(git -C "$PROJECT_DIR" diff "$BASE_REF" 2>/dev/null | wc -l) -gt "$DIFF_MAX_LINES" ]]; then
    echo "*Diff truncated at $DIFF_MAX_LINES lines. Full diff available in the working tree.*"
fi)

## Spec Artifacts

$(if [[ -d "$SANDBOX_DIR/$SPEC_SUBDIR" ]]; then
    find "$SANDBOX_DIR/$SPEC_SUBDIR" -name '*.md' -not -path '*/collaboration/*' | sort | while read -r f; do
        echo "- ${f#$SANDBOX_DIR/}"
    done
else
    echo "- No spec artifacts found at $SPEC_SUBDIR/"
fi)

$(required_output_format)
REVIEW_EOF

# ── Execute provider ─────────────────────────────────────────

RESOLVED_CMD=$(build_provider_cmd) || exit 1

echo "Running review round $NEXT_ROUND via '$PEER_PROVIDER' (type: $PROVIDER_TYPE)..." >&2

# ── #193: out-of-band cost channel (A-precondition 1) ────────
# Measured cost arrives ONLY via this file, written by the provider
# ADAPTER process (operator-configured code) — never parsed out of the
# reviewer's text, which is model-controlled and was demonstrably
# forgeable. Fresh per invocation; deleted before the provider runs.
export CCT_REVIEW_COST_FILE="$REVIEW_DIR/invocation-cost.json"

# invoke_reviewer — one invocation of the resolved provider over the
# round's request: sets REVIEW_OUTPUT and REVIEW_EXIT.
invoke_reviewer() {
    rm -f "$CCT_REVIEW_COST_FILE" "$CCT_REVIEW_MODEL_FILE"
    if [[ -n "$TIMEOUT_CMD" ]]; then
        REVIEW_OUTPUT=$(cd "$SANDBOX_DIR" && $TIMEOUT_CMD "$PROVIDER_TIMEOUT" $SANDBOX_ENV bash -c "$RESOLVED_CMD" 2>&1) && REVIEW_EXIT=0 || REVIEW_EXIT=$?
    else
        REVIEW_OUTPUT=$(cd "$SANDBOX_DIR" && $SANDBOX_ENV bash -c "$RESOLVED_CMD" 2>&1) && REVIEW_EXIT=0 || REVIEW_EXIT=$?
    fi
    unwrap_provider_output
}

# provider_failure_message — why a non-zero invocation produced no
# review: the timeout, else the first non-blank output line, else
# "no output". `|| true` is load-bearing under pipefail (#204): a
# provider that fails with NO output makes grep exit 1.
provider_failure_message() {
    if [[ $REVIEW_EXIT -eq 124 || $REVIEW_EXIT -eq 143 ]]; then
        echo "timed out after ${PROVIDER_TIMEOUT}s"
        return 0
    fi
    local first
    first=$(printf '%s' "$REVIEW_OUTPUT" | grep -v '^[[:space:]]*$' | head -1 | cut -c1-500 || true)
    echo "${first:-no output}"
}

invoke_reviewer

# ── Reviewer fallback at round time (#190 increment D1) ─────
# Three of five real unattended runs (2026-09-09/10) ended here: the
# provider passed its healthcheck and the probe, then ran on the real
# request and produced NO review (a broken CLI, a reasoning model with
# no content left). The fallback chain was consulted only at
# healthcheck time, so a healthy fallback sat unused. Now: when the
# provider ran and produced no review, the SAME request is sent once to
# the next healthy provider in the subject's chain. Bounded to one
# fallback per round, only when there is no verdict at all (a PASS or
# FAIL from the first provider is final), never the failed provider
# itself. Both invocations are recorded — the findings name the
# provider that answered and the one that failed — and the driver
# debits both. If the fallback fails too, the round ends exactly as
# before (exit 3, provider_unavailable) with both errors in the detail.
# Gating rounds only. An advisory lens (CCT_REVIEW_ADVISORY=true from the
# driver's run_advisory_pass) or a plan-phase consult gates nothing:
# the driver debits it as one invocation and files its findings under
# the provider it configured, so a fallback there would be an extra,
# unaccounted review under the wrong name (review of PR #339).
FALLBACK_FROM=""
FALLBACK_ERROR=""
FALLBACK_COST=""
FALLBACK_ELIGIBLE=true
[[ "${CCT_REVIEW_ADVISORY:-false}" == "true" || "$PHASE" == "plan" ]] && FALLBACK_ELIGIBLE=false
if [[ $REVIEW_EXIT -ne 0 && "$FALLBACK_ELIGIBLE" == "true" ]]; then
    _failed_provider="$PEER_PROVIDER"
    _failed_error=$(provider_failure_message)
    _failed_cost=""
    # Read NOW: invoke_reviewer clears the cost file at its start, so a
    # read placed after the fallback invocation would lose this one.
    [[ -f "$CCT_REVIEW_COST_FILE" ]] && _failed_cost=$(read_invocation_cost "$CCT_REVIEW_COST_FILE")
    echo "Provider '$_failed_provider' produced no review (exit $REVIEW_EXIT): $_failed_error — trying the fallback chain for one more attempt..." >&2
    if resolve_fallback_provider "$SUBJECT_PROVIDER" "$_failed_provider"; then
        rm -f "$CCT_REVIEW_MODEL_FILE"
        resolve_reviewer_model
        if ! check_independence pre; then
            write_independence_refusal "$NEXT_ROUND"
            echo "Error: $INDEPENDENCE_DETAIL" >&2
            # The failed invocation may have a measured cost; record it in the
            # normal findings artifact shape so the driver debits it before the
            # independence stop, then exit 6 without invoking the fallback.
            _rf_cost="${_failed_cost:-}"
            [[ -n "$_rf_cost" ]] || { [[ -f "$CCT_REVIEW_COST_FILE" ]] && _rf_cost=$(read_invocation_cost "$CCT_REVIEW_COST_FILE"); }
            jq -n --argjson round "$NEXT_ROUND" --arg provider "$PEER_PROVIDER" \
                --arg cost "$_rf_cost" --arg sm "${SUBJECT_MODEL:-}" --arg sst "${SUBJECT_MODEL_STATUS:-unverified}" \
                --arg pm "${PEER_MODEL:-}" --arg pst "${PEER_MODEL_STATUS:-unverified}" \
                --arg ind "refused" --arg ir "${INDEPENDENCE_REASON:-}" --arg ex "${SAME_MODEL_EXCEPTION_REASON:-}" \
                '{round:$round, verdict:"INDEPENDENCE_REFUSED", reviewer_provider:$provider,
                  subject_model:(if $sm=="" then null else $sm end), subject_model_status:$sst,
                  reviewer_model:(if $pm=="" then null else $pm end), reviewer_model_status:$pst,
                  independence:$ind, independence_reason:(if $ir=="" then null else $ir end),
                  same_model_exception_reason:(if $ex=="" then null else $ex end),
                  invocation_cost_usd:(if ($cost|length)>0 then ($cost|tonumber) else null end),
                  findings:[], raw_output:""}' > "$REVIEW_DIR/findings-round-${NEXT_ROUND}.json" 2>/dev/null || true
            rm -f "$CCT_REVIEW_COST_FILE" "$CCT_REVIEW_MODEL_FILE" "$REVIEW_REQUEST"
            exit 6
        fi
        FALLBACK_FROM="$_failed_provider"
        FALLBACK_ERROR="$_failed_error"
        FALLBACK_COST="$_failed_cost"
        RESOLVED_CMD=$(build_provider_cmd) || exit 1
        RUNNER_FINGERPRINT=$(provider_fingerprint)
        echo "Running review round $NEXT_ROUND again via fallback '$PEER_PROVIDER' (type: $PROVIDER_TYPE)..." >&2
        invoke_reviewer
    else
        echo "No healthy fallback for '$_failed_provider'; the round ends as a provider failure." >&2
    fi
fi

rm -f "$REVIEW_REQUEST"

# #204: a timed-out reviewer produced no review — a provider failure, not
# review feedback. It must NOT exit here: the driver's provider_unavailable
# arm reads the provider, exit code and message out of
# findings-round-N.json, so exiting before that artifact exists degraded
# the park message to "reviewer '?' failed (exit ?) ... unknown error".
# Record the cause and fall through to the normal write path, which ends
# in exit 3.
PROVIDER_ERROR=""
if [[ $REVIEW_EXIT -eq 124 || $REVIEW_EXIT -eq 143 ]]; then
    PROVIDER_ERROR="timed out after ${PROVIDER_TIMEOUT}s"
    echo "Error: Provider '$PEER_PROVIDER' timed out after ${PROVIDER_TIMEOUT}s." >&2
fi

# ── Post-review validation ───────────────────────────────────

POST_REVIEW_HEAD=$(git -C "$PROJECT_DIR" rev-parse HEAD 2>/dev/null || echo "none")
POST_REVIEW_STATUS=$(git -C "$PROJECT_DIR" status --porcelain 2>/dev/null || echo "")

ROUND_VALID=true
if [[ "$PRE_REVIEW_HEAD" != "$POST_REVIEW_HEAD" ]]; then
    echo "INVALID: git HEAD changed during review ($PRE_REVIEW_HEAD → $POST_REVIEW_HEAD)." >&2
    ROUND_VALID=false
fi
if [[ "$PRE_REVIEW_STATUS" != "$POST_REVIEW_STATUS" ]]; then
    echo "INVALID: working tree changed during review." >&2
    ROUND_VALID=false
fi

# ── Parse findings ───────────────────────────────────────────

compute_repeat_key() {
    # #227 D3: finding ids hash the DESCRIPTION, so a reviewer that rewords
    # the same defect produces a fresh id every round, consecutive_fixed
    # never increments, and the stale-finding breaker never fires — the loop
    # reads N "new" findings instead of one stuck reviewer. The repeat key
    # deliberately ignores prose: same file + same category + same
    # location (= normalised line_hint) is the same recurring complaint for
    # staleness purposes, however it is phrased.  The line_hint
    # discriminates between two different correctness defects in one file
    # (e.g. "near the retry helper" vs "in the main loop") — without it
    # they'd share a bucket and an unrelated fix could trip the breaker.
    local file="$1" category="$2" line_hint="$3"
    # Normalize line_hint: lowercase, collapse whitespace.
    local norm_hint
    norm_hint=$(printf '%s' "${line_hint:-}" | tr '[:upper:]' '[:lower:]' | tr -s ' ')
    local input="${file}|${category}|${norm_hint}"
    local hash
    if command -v shasum &>/dev/null; then
        hash=$(printf '%s' "$input" | shasum -a 256 | cut -c1-8)
    elif command -v sha256sum &>/dev/null; then
        hash=$(printf '%s' "$input" | sha256sum | cut -c1-8)
    else
        hash="00000000"
    fi
    echo "r-${hash}"
}

compute_finding_id() {
    local file="$1" category="$2" description="$3"
    # Normalize: lowercase, collapse whitespace, strip line number refs
    local normalized
    normalized=$(echo "$description" | tr '[:upper:]' '[:lower:]' | tr -s ' ' | sed 's/line [0-9]*//g; s/  */ /g')
    local input="${file}|${category}|${normalized}"
    local hash
    if command -v shasum &>/dev/null; then
        hash=$(printf '%s' "$input" | shasum -a 256 | cut -c1-8)
    elif command -v sha256sum &>/dev/null; then
        hash=$(printf '%s' "$input" | sha256sum | cut -c1-8)
    else
        hash="00000000"
    fi
    echo "f-${hash}"
}

# Extract verdict (#200) — see scripts/lib/review-verdict.sh for why a
# verdict must be a bare word on its own line under a bare heading, and
# why the request above deliberately describes that shape instead of
# showing it. Position-based rules are unsound here: the capture merges
# stderr, so an echoed request can land after the answer as easily as
# before it. Empty means no parseable verdict — fail closed, never PASS.
VERDICT=$(rv_extract_verdict "$REVIEW_OUTPUT")
VERDICT="${VERDICT:-INCONCLUSIVE}"

# If round is invalid, discard findings
if [[ "$ROUND_VALID" != "true" ]]; then
    VERDICT="INVALID"
fi

# #204: a non-zero provider exit means the reviewer NEVER RAN — an
# infrastructure failure, not a judgement about the code. Mapping it onto
# FAIL laundered it into the content vocabulary, and the driver could not
# tell "reviewer is broken" from "your code has problems": it spawned fix
# sessions against ZERO findings, made unplanned commits, burned rounds
# and money, then parked as a misleading git_anomaly. The verdict stays
# INCONCLUSIVE (fail-closed — never a pass) and the round exits 3, which
# the driver parks as provider_unavailable.
if [[ $REVIEW_EXIT -ne 0 ]]; then
    VERDICT="INCONCLUSIVE"
    if [[ -z "$PROVIDER_ERROR" ]]; then
        # `|| true` is load-bearing: under `set -o pipefail` a provider
        # that fails with NO output makes grep exit 1, the whole pipeline
        # exit 1, and `set -e` abort the runner right here — before the
        # findings artifact is written and before the exit-3 path is
        # reached. The driver then saw the old rc=1 and treated a silent
        # infrastructure failure as review feedback, which is the very
        # bug class #204 is about. The `:-no output` fallback below is
        # only reachable because of this.
        PROVIDER_ERROR=$(printf '%s' "$REVIEW_OUTPUT" | grep -v '^[[:space:]]*$' | head -1 | cut -c1-500 || true)
        PROVIDER_ERROR="${PROVIDER_ERROR:-no output}"
    fi
    if [[ -n "$FALLBACK_FROM" ]]; then
        PROVIDER_ERROR="$PROVIDER_ERROR (after '$FALLBACK_FROM' failed first: $FALLBACK_ERROR)"
    fi
fi

# ── #193 FR-6: per-invocation cost, out-of-band only ─────────
# Measured cost is read EXCLUSIVELY from CCT_REVIEW_COST_FILE, written
# by the provider adapter (see provider-adapters/; cli commands may opt
# in via the exported env var). The increment-A in-band final-line
# envelope acceptance is REMOVED: the reviewer's text is model-
# controlled and can never be a measurement channel — a forged
# "measured $0" would suppress the conservative estimate, and a forged
# negative would credit the budget. Anything missing/invalid/negative
# counts as unmetered, which can only OVERSTATE cost (the driver debits
# its conservative estimate). Accumulated across rounds in state.json;
# surfaced per-round in findings-round-N.json (invocation_cost_usd).
INVOCATION_COST=""
if [[ -f "$CCT_REVIEW_COST_FILE" ]]; then
    # #197 (same bug class as the driver): a cli provider may redirect a
    # whole CLI result — claude's ARRAY or pi's JSON-LINES stream — into
    # the cost file. Slurp-normalize to the result element first, exactly
    # like the driver's session_result_obj(); `-s` is what guarantees a
    # SINGLE value out. Per-document evaluation could emit one line per
    # cost-bearing document, and a multi-line INVOCATION_COST is not a
    # clean degrade to "unmetered": `$c | tonumber` below then fails
    # (COST_STATE blanks) and, worse, the same tonumber inside the
    # findings-round-N.json heredoc writes a 1-byte blank file that still
    # satisfies downstream `-f` checks.
    #
    # No tail fallback here — deliberately NOT the driver's shape. The
    # driver's `.[-1]` fails CLOSED (a type-less tail element lacks
    # subtype:"success", so it parks); the same fallback here would fail
    # OPEN, promoting some non-result element's total_cost_usd to a
    # "measurement" — and per the trust-boundary note above, a bogus
    # measurement is precisely what suppresses the driver's conservative
    # estimate. The single-document fallback below is NOT that: it is the
    # canonical cost file itself, the purpose-written {"total_cost_usd":N}
    # object, which after slurping is a 1-element array. `type` is the
    # discriminator: every CLI stream element carries one, the canonical
    # file carries none — so a lone `{"type":"assistant",...}` element is
    # NOT promoted. Anything else with no result element resolves to {}
    # → unmetered.
    INVOCATION_COST=$(read_invocation_cost "$CCT_REVIEW_COST_FILE")
    rm -f "$CCT_REVIEW_COST_FILE"
fi
COST_STATE=$(jq -c '.cost // {measured_usd: 0, invocations: 0, unmetered_invocations: 0}' \
    "$STATE_FILE" 2>/dev/null || echo '{"measured_usd":0,"invocations":0,"unmetered_invocations":0}')
COST_STATE=$(echo "$COST_STATE" | jq --arg c "${INVOCATION_COST:-}" \
    '.invocations += 1
     | if ($c | length) > 0 then .measured_usd += ($c | tonumber)
       else .unmetered_invocations += 1 end')
# A fallback means the round had two invocations: the failed one counts too.
if [[ -n "$FALLBACK_FROM" ]]; then
    COST_STATE=$(echo "$COST_STATE" | jq --arg c "${FALLBACK_COST:-}" \
        '.invocations += 1
         | if ($c | length) > 0 then .measured_usd += ($c | tonumber)
           else .unmetered_invocations += 1 end')
fi

# Re-check independence on the model the adapter/provider reported for the
# invocation. After the review only a reported model counts: a configured
# profile model (or a CLI that reports none) is unverified (#667).
resolve_reviewer_model
if ! check_independence post; then
    write_independence_refusal "$NEXT_ROUND"
    INDEPENDENCE_REFUSAL=1
    INDEPENDENCE="refused"
fi

# Parse FINDING| lines into JSON
FINDINGS_JSON="[]"
if [[ "$ROUND_VALID" == "true" ]]; then
    SEEN_FINDING_IDS=""
    while IFS='|' read -r _ severity category file line_hint description suggested_fix; do
        [[ -z "$severity" ]] && continue
        severity=$(echo "$severity" | tr -d ' ' | tr '[:upper:]' '[:lower:]')
        category=$(echo "$category" | tr -d ' ' | tr '[:upper:]' '[:lower:]')
        file=$(echo "$file" | tr -d ' ')

        # #200: the request documents the line format with literal
        # placeholders (FINDING|<severity>|<category>|...). A provider that
        # echoes its prompt feeds that line straight back, and it parsed as
        # a finding with severity "<severity>" — recurring every round with
        # a stable id, so it also polluted the stale-findings breaker.
        # Match the placeholder shape ONLY: an allow-list of severities
        # would silently drop a real finding whose severity is misspelled,
        # which fails in a worse direction for a review gate.
        if [[ "$severity" == "<"*">" ]]; then
            continue
        fi

        FINDING_ID=$(compute_finding_id "$file" "$category" "$description")

        # #200: a prompt-echoing provider emits each real finding twice
        # (its own output plus the echoed copy). Same id, so record once —
        # otherwise duplicates inflate BLOCKING_COUNT and the findings file.
        case " $SEEN_FINDING_IDS " in
            *" $FINDING_ID "*) continue ;;
        esac
        SEEN_FINDING_IDS="$SEEN_FINDING_IDS $FINDING_ID"

        # Check first_seen from state
        FIRST_SEEN=$NEXT_ROUND
        if [[ -f "$STATE_FILE" ]]; then
            EXISTING_FIRST=$(jq -r --arg id "$FINDING_ID" '.findings[$id].first_seen_round // empty' "$STATE_FILE" 2>/dev/null)
            if [[ -n "$EXISTING_FIRST" ]]; then
                FIRST_SEEN=$EXISTING_FIRST
            fi
        fi

        FINDINGS_JSON=$(echo "$FINDINGS_JSON" | jq \
            --arg id "$FINDING_ID" \
            --arg sev "$severity" \
            --arg cat "$category" \
            --arg file "$file" \
            --arg hint "$line_hint" \
            --arg desc "$description" \
            --arg fix "$suggested_fix" \
            --argjson fsr "$FIRST_SEEN" \
            '. + [{id: $id, severity: $sev, category: $cat, file: $file,
                    line_hint: $hint, description: $desc, suggested_fix: $fix,
                    first_seen_round: $fsr, disposition: null}]')
    done < <(echo "$REVIEW_OUTPUT" | grep '^FINDING|')
fi

# ── Test-claim check (#406) ──────────────────────────────────
# A blocking finding that names a test as failing is checked by RUNNING
# that test before it counts. wiki-studio 0.8.1 phase 2 parked on a
# reviewer's claim that a page test failed against memkernel 0.6.0; the
# test passed (6 passed) and the human bypass cost 45 minutes. A test
# that passes marks the finding `test_claim.disputed = true`: it stays in
# the record with the evidence but does not block. A test that fails, or
# that could not be run, leaves the finding blocking; `test_claim.outcome`
# keeps the two apart, because "No module named pytest" also exits 1 and
# says nothing about the claim. A reference that is not a test file under
# the project leaves the finding exactly as the reviewer wrote it.
# CCT_REVIEW_CHECK_TEST_CLAIMS=false turns the check off.
claim_python() {
    # claim_python <dir of the test, relative to PROJECT_DIR>
    # Prints a python that has pytest: the nearest .venv or venv between the
    # test and the project's root, else python3. Prints nothing if none has it.
    local dir="$1" env
    while :; do
        for env in .venv venv; do
            [[ "$dir" == "." ]] || env="$dir/$env"
            env="$PROJECT_DIR/$env/bin/python"
            if [[ -x "$env" ]] && "$env" -c 'import pytest' >/dev/null 2>&1; then
                printf '%s' "$env"
                return 0
            fi
        done
        [[ "$dir" != "." ]] || break
        dir=$(dirname "$dir")
    done
    if python3 -c 'import pytest' >/dev/null 2>&1; then
        printf 'python3'
    fi
}

claim_pytest_dir() {
    # claim_pytest_dir <dir of the test, relative to PROJECT_DIR>
    # Prints the nearest directory with a pytest or Python project file, else ".".
    local dir="$1" name
    while [[ "$dir" != "." ]]; do
        for name in pytest.ini pyproject.toml tox.ini setup.cfg; do
            if [[ -f "$PROJECT_DIR/$dir/$name" ]]; then
                printf '%s' "$dir"
                return 0
            fi
        done
        dir=$(dirname "$dir")
    done
    printf '.'
}

check_test_claim() {
    # check_test_claim <file> <line_hint> <description>
    # Prints {reference, command, directory, exit_code, outcome, disputed,
    # output_tail} or nothing. outcome: passed, failed, or inconclusive when
    # the run says nothing about the claim (no runner, a collection or usage
    # error, no test found, a timeout).
    local text="$1 $2 $3" ref="" cmd=() kind="other"
    # Only a finding that CLAIMS a failure is checked. "tests/x.sh lacks a
    # case for Y" names a test and claims nothing a run could contradict;
    # neither does "has no error handling" — "error" counts only as a
    # verb or an outcome ("errors out", "raises an error").
    printf '%s' "$text" | grep -qiE '\b(fail(s|ed|ing|ure)?|broken|red|regress(es|ed|ion)?|errors? out|errored|(raises|throws|hits) (an? )?(error|exception)|does not pass|doesn.t pass|no longer pass(es)?)\b' \
        || return 0
    # A pytest node id first: path.py::name (brackets allowed for parametrized ids).
    ref=$(printf '%s' "$text" | grep -oE '[A-Za-z0-9_./-]+\.py::[][A-Za-z0-9_:.-]+' | head -1 || true)
    if [[ -n "$ref" ]]; then
        kind="pytest"
    else
        ref=$(printf '%s' "$text" | grep -oE '[A-Za-z0-9_./-]*(test[A-Za-z0-9_-]*\.(py|sh|mjs)|[A-Za-z0-9_-]+\.(test|spec)\.(mjs|js))' | head -1 || true)
        [[ -n "$ref" ]] || return 0
        case "$ref" in
            *.py) kind="pytest" ;;
            *.sh) cmd=(bash "$ref") ;;
            *)    cmd=(node --test "$ref") ;;
        esac
    fi
    local path="${ref%%::*}"
    # Inside the project only: no absolute paths, no parent escapes. And
    # only a TEST file: under a test(s)/ directory, or named test_*, *_test
    # or *.test/*.spec — never any script that happens to start with "test".
    case "$path" in /*|*..*) return 0 ;; esac
    case "/$path" in
        */tests/*|*/test/*|*/test_*|*_test.*|*.test.*|*.spec.*) ;;
        *) return 0 ;;
    esac
    [[ -f "$PROJECT_DIR/$path" ]] || return 0
    local dirs="." dir python="" rc=0 out="" outcome="inconclusive"
    if [[ "$kind" == "pytest" ]]; then
        dir=$(dirname "$path")
        python=$(claim_python "$dir")
        if [[ -z "$python" ]]; then
            jq -n --arg ref "$ref" \
                '{reference: $ref, command: null, directory: null, exit_code: null,
                  outcome: "inconclusive", disputed: false,
                  output_tail: "not run: neither python3 nor a .venv or venv of the project has pytest"}'
            return 0
        fi
        # Where the test's own project is, then the root: a test may need
        # either as its working directory. The first run that passes decides.
        dirs=$(claim_pytest_dir "$dir")
        [[ "$dirs" == "." ]] || dirs="$dirs"$'\n'"."
    fi
    local best=""
    while IFS= read -r dir; do
        [[ "$kind" != "pytest" ]] \
            || cmd=("$python" -m pytest -q -p no:cacheprovider "$([[ "$dir" == "." ]] && printf '%s' "$ref" || printf '%s' "${ref#"$dir"/}")")
        rc=0
        if command -v timeout >/dev/null 2>&1; then
            out=$(cd "$PROJECT_DIR/$dir" && timeout "${CCT_REVIEW_CLAIM_TIMEOUT_SEC:-120}" "${cmd[@]}" 2>&1 </dev/null) || rc=$?
        else
            out=$(cd "$PROJECT_DIR/$dir" && "${cmd[@]}" 2>&1 </dev/null) || rc=$?
        fi
        # pytest: 1 is "tests ran and some failed"; 2 to 5 ran no test to the
        # end. Everywhere: 124 is the timeout, 126 and 127 a missing command.
        case "$kind:$rc" in
            *:0) outcome="passed" ;;
            *:124|*:126|*:127) outcome="inconclusive" ;;
            pytest:1) outcome="failed" ;;
            pytest:*) outcome="inconclusive" ;;
            *) outcome="failed" ;;
        esac
        # A failure is kept over a later run that shows nothing.
        if [[ -z "$best" || "$outcome" == "passed" \
              || ( "$outcome" == "failed" && "$(jq -r '.outcome' <<<"$best")" == "inconclusive" ) ]]; then
            best=$(jq -n --arg ref "$ref" --arg cmd "${cmd[*]}" --arg dir "$dir" --argjson rc "$rc" \
                --arg outcome "$outcome" --arg tail "$(printf '%s' "$out" | tail -5)" \
                '{reference: $ref, command: $cmd, directory: $dir, exit_code: $rc,
                  outcome: $outcome, disputed: ($outcome == "passed"), output_tail: $tail}')
        fi
        [[ "$outcome" != "passed" ]] || break
    done <<<"$dirs"
    printf '%s\n' "$best"
}

VERDICT_OVERRIDE=""
if [[ "${CCT_REVIEW_CHECK_TEST_CLAIMS:-true}" != "false" && "$FINDINGS_JSON" != "[]" ]]; then
    CHECKED_JSON="[]"
    while IFS= read -r _finding; do
        [[ -n "$_finding" ]] || continue
        _claim=""
        if [[ "$(jq -r '.severity' <<<"$_finding")" == "blocking" ]]; then
            _claim=$(check_test_claim "$(jq -r '.file' <<<"$_finding")" \
                                      "$(jq -r '.line_hint' <<<"$_finding")" \
                                      "$(jq -r '.description' <<<"$_finding")")
        fi
        if [[ -n "$_claim" ]]; then
            _finding=$(jq --argjson c "$_claim" '. + {test_claim: $c}' <<<"$_finding")
            if [[ "$(jq -r '.disputed' <<<"$_claim")" == "true" ]]; then
                echo "[review-round-runner] finding $(jq -r '.id' <<<"$_finding") claims $(jq -r '.reference' <<<"$_claim") fails; it passed when run — marked disputed, not blocking (#406)" >&2
            elif [[ "$(jq -r '.outcome' <<<"$_claim")" == "inconclusive" ]]; then
                echo "[review-round-runner] finding $(jq -r '.id' <<<"$_finding") claims $(jq -r '.reference' <<<"$_claim") fails; the runner could not check it (exit $(jq -r '.exit_code // "none"' <<<"$_claim")) — it still blocks, unconfirmed" >&2
            fi
        fi
        CHECKED_JSON=$(jq --argjson f "$_finding" '. + [$f]' <<<"$CHECKED_JSON")
    done < <(jq -c '.[]' <<<"$FINDINGS_JSON")
    FINDINGS_JSON="$CHECKED_JSON"
fi

BLOCKING_COUNT=$(echo "$FINDINGS_JSON" | jq '[.[] | select(.severity == "blocking" and ((.test_claim.disputed // false) | not))] | length')
DISPUTED_COUNT=$(echo "$FINDINGS_JSON" | jq '[.[] | select(.test_claim.disputed == true)] | length')

# If there are blocking findings and verdict was PASS, override to FAIL
if [[ "$BLOCKING_COUNT" -gt 0 && "$VERDICT" == "PASS" ]]; then
    VERDICT="FAIL"
fi
# A FAIL that rested only on disputed test claims has no open blocking
# finding; it is recorded as PASS with the evidence beside it (#406).
if [[ "$VERDICT" == "FAIL" && "$BLOCKING_COUNT" -eq 0 && "$DISPUTED_COUNT" -gt 0 ]]; then
    echo "[review-round-runner] verdict FAIL rested on $DISPUTED_COUNT disputed test claim(s) and nothing else — recorded as PASS (#406)" >&2
    VERDICT_OVERRIDE="disputed_test_claims"
    VERDICT="PASS"
fi

if [[ -n "${INDEPENDENCE_REFUSAL:-}" ]]; then
    VERDICT="INDEPENDENCE_REFUSED"
    FINDINGS_JSON="[]"
    BLOCKING_COUNT=0
    DISPUTED_COUNT=0
fi

# ── Write findings-round-N.json ──────────────────────────────

FINDINGS_FILE="$REVIEW_DIR/findings-round-${NEXT_ROUND}.json"

# #209: the reviewer's ENTIRE raw output used to travel as `--arg raw_output`,
# i.e. on the argv list. A verbose reviewer (codex echoes the prompt plus its
# reasoning, and we capture with 2>&1) blows past ARG_MAX, jq dies with
# "Argument list too long" — and because the call sat inside a heredoc command
# substitution, its exit status was discarded and the findings file was written
# as an EMPTY 1-byte file. The console still said "findings written" and
# "Verdict: FAIL (blocking: 2)", so a real review with blocking findings was
# destroyed silently and the fix session was then composed from nothing.
#
# Two changes, both required: pass the output by FILE (--rawfile, no argv
# limit), and write jq's output straight to the target while checking its exit
# status, so a failure is loud instead of leaving a plausible-looking artifact.
RAW_TMP="$REVIEW_DIR/.raw-output-${NEXT_ROUND}.txt"
printf '%s' "$REVIEW_OUTPUT" > "$RAW_TMP"
FINDINGS_TMP="$REVIEW_DIR/.findings-round-${NEXT_ROUND}.tmp"
if ! jq -n \
    --argjson round "$NEXT_ROUND" \
    --arg verdict "$VERDICT" \
    --arg provider "$PEER_PROVIDER" \
    --argjson findings "$FINDINGS_JSON" \
    --rawfile raw_output "$RAW_TMP" \
    --arg cost "${INVOCATION_COST:-}" \
    --arg perr "${PROVIDER_ERROR:-}" \
    --argjson pexit "${REVIEW_EXIT:-0}" \
    --arg fb_from "${FALLBACK_FROM:-}" --arg fb_err "${FALLBACK_ERROR:-}" --arg fb_cost "${FALLBACK_COST:-}" \
    --arg vo "${VERDICT_OVERRIDE:-}" \
    --arg sm "${SUBJECT_MODEL:-}" --arg sst "${SUBJECT_MODEL_STATUS:-unverified}" \
    --arg pm "${PEER_MODEL:-}" --arg pst "${PEER_MODEL_STATUS:-unverified}" \
    --arg ind "${INDEPENDENCE:-independent}" --arg ir "${INDEPENDENCE_REASON:-}" \
    --arg ex "${SAME_MODEL_EXCEPTION_REASON:-}" \
    '{round: $round, verdict: $verdict, reviewer_provider: $provider,
      invocation_cost_usd: (if ($cost | length) > 0 then ($cost | tonumber) else null end),
      subject_model: (if $sm=="" then null else $sm end), subject_model_status: $sst,
      reviewer_model: (if $pm=="" then null else $pm end), reviewer_model_status: $pst,
      independence: $ind, independence_reason: (if $ir=="" then null else $ir end),
      same_model_exception_reason: (if $ex=="" then null else $ex end),
      findings: $findings, raw_output: $raw_output}
     + (if ($vo | length) > 0 then {verdict_override: $vo} else {} end)
     + (if ($perr | length) > 0
        then {provider_error: {exit_code: $pexit, message: $perr}}
        else {} end)
     + (if ($fb_from | length) > 0
        then {fallback: {from: $fb_from, error: $fb_err,
                         invocation_cost_usd: (if ($fb_cost | length) > 0 then ($fb_cost | tonumber) else null end)}}
        else {} end)' > "$FINDINGS_TMP"; then
    rm -f "$RAW_TMP" "$FINDINGS_TMP"
    echo "Error: failed to write $FINDINGS_FILE (jq error). The review round's" >&2
    echo "findings were NOT persisted; refusing to leave an empty artifact." >&2
    exit 1
fi
# Only publish a file that parses — an unreadable findings file must never
# reach the driver looking like a legitimate empty review.
if ! jq -e 'type == "object"' "$FINDINGS_TMP" >/dev/null 2>&1; then
    rm -f "$RAW_TMP" "$FINDINGS_TMP"
    echo "Error: $FINDINGS_FILE would not be valid JSON — refusing to write it." >&2
    exit 1
fi
mv "$FINDINGS_TMP" "$FINDINGS_FILE"
rm -f "$RAW_TMP"

echo "Round $NEXT_ROUND findings written to $FINDINGS_FILE" >&2
echo "Verdict: $VERDICT (blocking: $BLOCKING_COUNT)" >&2
if [[ -n "${INDEPENDENCE_REFUSAL:-}" ]]; then
    echo "Error: $INDEPENDENCE_DETAIL" >&2
    exit 6
fi

# ── Update state.json ────────────────────────────────────────

# Merge findings into accumulated state
ACCUMULATED=$(jq '.findings // {}' "$STATE_FILE" 2>/dev/null || echo '{}')
# #227 D3: buckets survive rewording; PRIOR_* are the pre-round values, so
# "was this bucket marked fixed last round?" can be answered by mapping the
# previous resolution's finding ids through the findings they belonged to.
PRIOR_FINDINGS="$ACCUMULATED"
REPEATS=$(jq '.repeats // {}' "$STATE_FILE" 2>/dev/null || echo '{}')
# A human retry starts a new attempt. Keep the prior findings and round
# history for auditability, but do not let stale-finding counters or the
# previous attempt's resolutions trip the new attempt before its reviewer
# runs. This mirrors the per-attempt max-round reset above.
if [[ "$ATTEMPT_CHANGED" == "true" ]]; then
    ACCUMULATED=$(echo "$ACCUMULATED" | jq 'with_entries(.value.consecutive_fixed = 0)')
    REPEATS=$(echo "$REPEATS" | jq 'with_entries(.value.consecutive_fixed = 0)')
fi
PREV_FIXED_KEYS='[]'
PREV_RESOLUTION_FILE="$REVIEW_DIR/resolution-round-${CURRENT_ROUND}.json"
if [[ "$ATTEMPT_CHANGED" != "true" && -f "$PREV_RESOLUTION_FILE" ]]; then
    PREV_FIXED_KEYS=$(jq -c --argjson prior "$PRIOR_FINDINGS" --argjson last_round "$CURRENT_ROUND" '
        # Resolution lookup: finding_id → disposition (this round only)
        ([(.resolutions // .dispositions // [])[]?
          | {key: (.finding_id // .id), value: .disposition}]
          | from_entries) as $resolutions
        |
        # A bucket is only "previously fixed" when EVERY finding that
        # belonged to it IN THE MOST RECENT COMPLETED ROUND was resolved
        # as "fixed".  One fixed sibling and one rejected sibling used
        # to mark the whole bucket fixed — the rejected one would
        # naturally reappear and the counter advanced as though a fix
        # had failed.  Filtering to last_round avoids also counting
        # findings from earlier rounds whose resolutions are not in
        # this resolution file.
        [$prior | to_entries
          | map(select(.value.repeat_key != null
                       and (.value.rounds_seen | index($last_round))))
          | group_by(.value.repeat_key)[]
          | select([.[].key | $resolutions[.]] | all(. == "fixed"))
          | .[0].value.repeat_key
        ] | unique
    ' "$PREV_RESOLUTION_FILE" 2>/dev/null || echo '[]')
    [[ -n "$PREV_FIXED_KEYS" ]] || PREV_FIXED_KEYS='[]'
fi

# Collect unique repeat keys seen this round so bucket-level staleness
# advances at most ONCE per round (two findings sharing a file+category
# used to increment the same bucket twice — each bump brings it one step
# closer to threshold 2, so a round with two correctness findings in the
# same file tripped the stale-finding breaker after one recurrence).
THIS_ROUND_KEY_MAP='{}'

# Update accumulated findings with this round's data.
# #229: jq calls remain unguarded here (fallback values corrupt
# accumulated state).  The EXIT trap remaps undocumented codes to 4.
for FINDING_ID in $(echo "$FINDINGS_JSON" | jq -r '.[].id'); do
    FINDING_DATA=$(echo "$FINDINGS_JSON" | jq --arg id "$FINDING_ID" '.[] | select(.id == $id)')
    DESCRIPTION=$(echo "$FINDING_DATA" | jq -r '.description')
    FIRST_SEEN=$(echo "$FINDING_DATA" | jq -r '.first_seen_round')

    # Get existing rounds_seen array or start fresh
    EXISTING_ROUNDS=$(echo "$ACCUMULATED" | jq -r --arg id "$FINDING_ID" '.[$id].rounds_seen // []')
    UPDATED_ROUNDS=$(echo "$EXISTING_ROUNDS" | jq --argjson r "$NEXT_ROUND" '. + [$r] | unique')

    # Track consecutive_fixed from prior resolutions
    CONSEC_FIXED=0
    if [[ -f "$STATE_FILE" ]]; then
        CONSEC_FIXED=$(echo "$ACCUMULATED" | jq -r --arg id "$FINDING_ID" '.[$id].consecutive_fixed // 0')
        # Check if last round's resolution was "fixed".
        # #229: null-tolerant — reads .resolutions, .dispositions,
        # or neither without crashing ([]? handles non-arrays).
        PREV_RESOLUTION="$REVIEW_DIR/resolution-round-${CURRENT_ROUND}.json"
        if [[ "$ATTEMPT_CHANGED" != "true" && -f "$PREV_RESOLUTION" ]]; then
            PREV_DISP=$(jq -r --arg id "$FINDING_ID" '(.resolutions // .dispositions // [])[]? | select((.finding_id // .id) == $id) | .disposition // ""' "$PREV_RESOLUTION" 2>/dev/null || echo "")
            if [[ "$PREV_DISP" == "fixed" ]]; then
                CONSEC_FIXED=$((CONSEC_FIXED + 1))
            else
                CONSEC_FIXED=0
            fi
        fi
    fi

    # The bucket this finding belongs to, regardless of how it is worded.
    F_FILE=$(echo "$FINDING_DATA" | jq -r '.file // ""')
    F_CAT=$(echo "$FINDING_DATA" | jq -r '.category // ""')
    F_LINE_HINT=$(echo "$FINDING_DATA" | jq -r '.line_hint // ""')
    REPEAT_KEY=$(compute_repeat_key "$F_FILE" "$F_CAT" "$F_LINE_HINT")

    ACCUMULATED=$(echo "$ACCUMULATED" | jq \
        --arg id "$FINDING_ID" \
        --arg desc "$DESCRIPTION" \
        --arg rkey "$REPEAT_KEY" \
        --argjson fsr "$FIRST_SEEN" \
        --argjson rounds "$UPDATED_ROUNDS" \
        --argjson cf "$CONSEC_FIXED" \
        '.[$id] = {description: $desc, repeat_key: $rkey, first_seen_round: $fsr, rounds_seen: $rounds, consecutive_fixed: $cf}')

    # Remember this repeat key for the post-loop bucket update so we
    # advance staleness at most once per round per key.
    THIS_ROUND_KEY_MAP=$(echo "$THIS_ROUND_KEY_MAP" | jq \
        --arg k "$REPEAT_KEY" --arg f "$F_FILE" --arg c "$F_CAT" \
        '.[$k] = {file: $f, category: $c}')
done

# ── Bucket-level staleness (once per unique key per round) ─────
# Each repeat key gets exactly one increment (or reset) regardless
# of how many findings mapped to it this round.  Two findings that
# share a file+category and were both marked fixed last round now
# advance consecutive_fixed by 1, not 2.
for REPEAT_KEY in $(echo "$THIS_ROUND_KEY_MAP" | jq -r 'keys[]'); do
    F_FILE=$(echo "$THIS_ROUND_KEY_MAP" | jq -r --arg k "$REPEAT_KEY" '.[$k].file')
    F_CAT=$(echo "$THIS_ROUND_KEY_MAP" | jq -r --arg k "$REPEAT_KEY" '.[$k].category')
    BUCKET_CF=$(echo "$REPEATS" | jq -r --arg k "$REPEAT_KEY" '.[$k].consecutive_fixed // 0')
    if [[ "$(echo "$PREV_FIXED_KEYS" | jq -r --arg k "$REPEAT_KEY" 'index($k) != null')" == "true" ]]; then
        BUCKET_CF=$((BUCKET_CF + 1))
    elif [[ -f "$PREV_RESOLUTION_FILE" ]]; then
        BUCKET_CF=0
    fi
    REPEATS=$(echo "$REPEATS" | jq \
        --arg k "$REPEAT_KEY" --arg f "$F_FILE" --arg c "$F_CAT" \
        --argjson r "$NEXT_ROUND" --argjson cf "$BUCKET_CF" '
        .[$k] = { file: $f, category: $c,
                  rounds_seen: (((.[$k].rounds_seen // []) + [$r]) | unique),
                  consecutive_fixed: $cf }')
done

# Per-round provenance: keep earlier rounds and add this one.
PREV_ROUND_MODELS=$(jq -c '.round_models // {}' "$STATE_FILE" 2>/dev/null || echo '{}')
ROUND_MODELS=$(jq -c --arg r "$NEXT_ROUND" --arg pp "${PEER_PROVIDER:-}" \
    --arg pm "${PEER_MODEL:-}" --arg ps "${PEER_MODEL_STATUS:-unverified}" \
    --arg ind "${INDEPENDENCE:-}" --arg ir "${INDEPENDENCE_REASON:-}" --arg ex "${SAME_MODEL_EXCEPTION_REASON:-}" \
    '. + {($r): {reviewer_provider:$pp,
                  reviewer_model:(if $pm=="" then null else $pm end),
                  reviewer_model_status:$ps,
                  independence:$ind,
                  independence_reason:(if $ir=="" then null else $ir end),
                  same_model_exception_reason:(if $ex=="" then null else $ex end)}}' \
    <<< "${PREV_ROUND_MODELS:-{\}}" 2>/dev/null || echo '{}')

# #229: generate and validate the replacement before publishing it. A jq
# failure must leave the previous state intact and exit through RUNNER_ERROR.
_state_tmp="${STATE_FILE}.tmp.$$"
# The driver binds the state to its run (run_attempt, phase_num,
# phase_base — #190 run 2): those keys ride through every rewrite, or
# the driver's own parked review would read as another run's leftover.
# session_id rides through too: interactive rounds keep reading the
# builder model from the session transcript (#667).
_state_identity=$(jq -c '{run_attempt, phase_num, phase_base, session_id} | with_entries(select(.value != null))' \
    "$STATE_FILE" 2>/dev/null || echo '{}')
if ! jq -n \
    --argjson identity "${_state_identity:-{\}}" \
    --argjson round "$NEXT_ROUND" \
    --argjson attempt "$ATTEMPT" \
    --argjson loop_start "$LOOP_START" \
    --arg feature_id "$FEATURE_ID" \
    --arg phase "$PHASE" \
    --arg subject_provider "$SUBJECT_PROVIDER" \
    --arg peer_provider "$PEER_PROVIDER" \
    --arg review_scope "$REVIEW_SCOPE" \
    --arg review_specialization "$REVIEW_SPECIALIZATION" \
    --arg target_ref "$TARGET_REF" \
    --arg last_verdict "$VERDICT" \
    --argjson findings "$ACCUMULATED" \
    --argjson cost "$COST_STATE" \
    --argjson attempt_start_round "$ATTEMPT_START_ROUND" \
    --argjson repeats "$REPEATS" \
    --arg sm "${SUBJECT_MODEL:-}" --arg sst "${SUBJECT_MODEL_STATUS:-unverified}" \
    --arg pm "${PEER_MODEL:-}" --arg pst "${PEER_MODEL_STATUS:-unverified}" \
    --arg ind "${INDEPENDENCE:-independent}" --arg ir "${INDEPENDENCE_REASON:-}" \
    --arg ex "${SAME_MODEL_EXCEPTION_REASON:-}" --argjson round_models "${ROUND_MODELS:-{\}}" \
    '{current_round: $round, attempt: $attempt, loop_start: $loop_start,
      attempt_start_round: $attempt_start_round, last_attempt: $attempt,
      feature_id: $feature_id, phase: $phase,
      subject_provider: $subject_provider, peer_provider: $peer_provider,
      subject_model: (if $sm=="" then null else $sm end), subject_model_status: $sst,
      peer_model: (if $pm=="" then null else $pm end), peer_model_status: $pst,
      independence: $ind, independence_reason: (if $ir=="" then null else $ir end),
      same_model_exception_reason: (if $ex=="" then null else $ex end),
      round_models: $round_models,
      review_scope: $review_scope, review_specialization: $review_specialization,
      target_ref: $target_ref,
      last_verdict: $last_verdict, findings: $findings, repeats: $repeats,
      cost: $cost} + $identity' \
    > "$_state_tmp"; then
    rm -f "$_state_tmp"
    echo "[review-runner] FATAL: could not generate state.json" >&2
    exit 4
fi
if ! jq -e . "$_state_tmp" >/dev/null 2>&1; then
    rm -f "$_state_tmp"
    echo "[review-runner] FATAL: generated state.json is not valid JSON" >&2
    exit 4
fi
mv "$_state_tmp" "$STATE_FILE"

# ── Write loop-summary.json on PASS ──────────────────────────

if [[ "$VERDICT" == "PASS" ]]; then
    TODAY=$(date +%Y-%m-%d)
    jq -n \
        --arg feature_id "$FEATURE_ID" \
        --arg date "$TODAY" \
        --arg phase "$PHASE" \
        --arg verdict "PASS" \
        --argjson rounds_completed "$NEXT_ROUND" \
        --argjson attempt "$ATTEMPT" \
        --arg subject_provider "$SUBJECT_PROVIDER" \
        --arg peer_provider "$PEER_PROVIDER" \
        --arg runner_fingerprint "$RUNNER_FINGERPRINT" \
        --argjson bypass false \
        --arg target_ref "$TARGET_REF" \
        --arg sm "${SUBJECT_MODEL:-}" --arg sst "${SUBJECT_MODEL_STATUS:-unverified}" \
        --arg pm "${PEER_MODEL:-}" --arg pst "${PEER_MODEL_STATUS:-unverified}" \
        --arg ind "${INDEPENDENCE:-independent}" --arg ir "${INDEPENDENCE_REASON:-}" \
        --arg ex "${SAME_MODEL_EXCEPTION_REASON:-}" --argjson round_models "${ROUND_MODELS:-{\}}" \
        --argjson findings "$ACCUMULATED" \
        --argjson cost "$COST_STATE" \
        '{feature_id: $feature_id, date: $date, phase: $phase, verdict: $verdict,
          rounds_completed: $rounds_completed, attempt_count: $attempt,
          subject_provider: $subject_provider, peer_provider: $peer_provider,
          subject_model: (if $sm=="" then null else $sm end), subject_model_status: $sst,
          peer_model: (if $pm=="" then null else $pm end), peer_model_status: $pst,
          independence: $ind, independence_reason: (if $ir=="" then null else $ir end),
          same_model_exception_reason: (if $ex=="" then null else $ex end),
          round_models: $round_models,
          runner_fingerprint: $runner_fingerprint, bypass: $bypass,
          target_ref: $target_ref, findings: $findings, cost: $cost}' \
        > "$REVIEW_DIR/loop-summary.json"

    # Write collaboration artifact
    if [[ "$PHASE" == "plan" ]]; then
        ARTIFACT_NAME="plan-consult.md"
        MODE="consult"
    else
        ARTIFACT_NAME="build-review.md"
        MODE="review"
    fi

    COLLAB_DIR="${CCT_REVIEW_COLLAB_DIR:-$PROJECT_DIR/$SPEC_SUBDIR/collaboration}"
    mkdir -p "$COLLAB_DIR"
    cat > "$COLLAB_DIR/$ARTIFACT_NAME" << ARTIFACT_EOF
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
rounds_completed: $NEXT_ROUND
attempt_count: $ATTEMPT
bypass: false
---

# Peer Review: $FEATURE_ID — $(echo "$PHASE" | awk '{print toupper(substr($0,1,1)) substr($0,2)}') Phase

**Reviewer**: $PEER_PROVIDER
**Builder model**: ${SUBJECT_MODEL:-not recorded} (${SUBJECT_MODEL_STATUS:-unverified})
**Reviewer model**: ${PEER_MODEL:-not recorded} (${PEER_MODEL_STATUS:-unverified})
**Independence**: ${INDEPENDENCE:-independent}${INDEPENDENCE_REASON:+ (${INDEPENDENCE_REASON})}$(if [[ "${INDEPENDENCE:-}" == "exception" ]]; then printf '\n**Independence exception**: %s (declared by the owner in automation.json)' "${SAME_MODEL_EXCEPTION_REASON}"; fi)
**Scope**: $REVIEW_SCOPE
**Rounds**: $NEXT_ROUND
**Verdict**: $VERDICT

## Summary

$(echo "$REVIEW_OUTPUT" | awk '/^### Summary/{found=1; next} /^### /{found=0} found{print}')

## Findings

$(echo "$FINDINGS_JSON" | jq -r '.[] | "- [\(.severity)] \(.id): \(.description) (\(.file))"')
ARTIFACT_EOF

    echo "PASS — loop-summary.json and collaboration artifact written." >&2
    exit 0
fi

# ── Plan phase: write artifact on any verdict (advisory) ─────

if [[ "$PHASE" == "plan" ]]; then
    TODAY=$(date +%Y-%m-%d)
    jq -n \
        --arg feature_id "$FEATURE_ID" \
        --arg date "$TODAY" \
        --arg phase "$PHASE" \
        --arg verdict "$VERDICT" \
        --argjson rounds_completed "$NEXT_ROUND" \
        --argjson attempt "$ATTEMPT" \
        --arg subject_provider "$SUBJECT_PROVIDER" \
        --arg peer_provider "$PEER_PROVIDER" \
        --arg runner_fingerprint "$RUNNER_FINGERPRINT" \
        --argjson bypass false \
        --arg target_ref "$TARGET_REF" \
        --arg sm "${SUBJECT_MODEL:-}" --arg sst "${SUBJECT_MODEL_STATUS:-unverified}" \
        --arg pm "${PEER_MODEL:-}" --arg pst "${PEER_MODEL_STATUS:-unverified}" \
        --arg ind "${INDEPENDENCE:-independent}" --arg ir "${INDEPENDENCE_REASON:-}" \
        --arg ex "${SAME_MODEL_EXCEPTION_REASON:-}" --argjson round_models "${ROUND_MODELS:-{\}}" \
        --argjson findings "$ACCUMULATED" \
        --argjson cost "$COST_STATE" \
        '{feature_id: $feature_id, date: $date, phase: $phase, verdict: $verdict,
          rounds_completed: $rounds_completed, attempt_count: $attempt,
          subject_provider: $subject_provider, peer_provider: $peer_provider,
          subject_model: (if $sm=="" then null else $sm end), subject_model_status: $sst,
          peer_model: (if $pm=="" then null else $pm end), peer_model_status: $pst,
          independence: $ind, independence_reason: (if $ir=="" then null else $ir end),
          same_model_exception_reason: (if $ex=="" then null else $ex end),
          round_models: $round_models,
          runner_fingerprint: $runner_fingerprint, bypass: $bypass,
          target_ref: $target_ref, findings: $findings, cost: $cost}' \
        > "$REVIEW_DIR/loop-summary.json"

    COLLAB_DIR="${CCT_REVIEW_COLLAB_DIR:-$PROJECT_DIR/$SPEC_SUBDIR/collaboration}"
    mkdir -p "$COLLAB_DIR"
    cat > "$COLLAB_DIR/plan-consult.md" << ARTIFACT_EOF
---
feature_id: $FEATURE_ID
date: $TODAY
status: final
phase: $PHASE
mode: consult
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
rounds_completed: $NEXT_ROUND
attempt_count: $ATTEMPT
bypass: false
---

# Peer Review: $FEATURE_ID — Plan Phase (Advisory)

**Reviewer**: $PEER_PROVIDER
**Builder model**: ${SUBJECT_MODEL:-not recorded} (${SUBJECT_MODEL_STATUS:-unverified})
**Reviewer model**: ${PEER_MODEL:-not recorded} (${PEER_MODEL_STATUS:-unverified})
**Independence**: ${INDEPENDENCE:-independent}${INDEPENDENCE_REASON:+ (${INDEPENDENCE_REASON})}$(if [[ "${INDEPENDENCE:-}" == "exception" ]]; then printf '\n**Independence exception**: %s (declared by the owner in automation.json)' "${SAME_MODEL_EXCEPTION_REASON}"; fi)
**Scope**: $REVIEW_SCOPE
**Verdict**: $VERDICT (advisory — does not gate Build)

## Summary

$(echo "$REVIEW_OUTPUT" | awk '/^### Summary/{found=1; next} /^### /{found=0} found{print}')

## Findings

$(echo "$FINDINGS_JSON" | jq -r '.[] | "- [\(.severity)] \(.id): \(.description) (\(.file))"')
ARTIFACT_EOF

    echo "Plan review complete ($VERDICT, advisory) — plan-consult.md written." >&2
    exit 0
fi

# #204: the reviewer never ran — infrastructure failure, not a verdict on
# the code. Exit 3 so the driver parks as provider_unavailable instead of
# spawning fix sessions against zero findings.
if [[ -n "${PROVIDER_ERROR:-}" ]]; then
    echo "Provider '$PEER_PROVIDER' failed (exit $REVIEW_EXIT): $PROVIDER_ERROR" >&2
    exit 3
fi

# FAIL or INVALID (build phase)
exit 1
