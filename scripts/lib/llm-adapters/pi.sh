#!/usr/bin/env bash
# pi.sh — how a catalog binding becomes a Pi launch (#400 FR-22, D11; slice
# S7, #562). Sourced after llm-catalog.sh, with a parsed and VALID catalog.
#
# The owner ruled on 2026-12-01 (origin/2026-12-01-s7-rulings.md) that the
# target is supplied by a one-launch extension: `pi -e <runtime>/llm/
# provider.js --provider cct-<binding> --model <remote>`, the extension
# registering cct-<binding> from CCT_PI_PROVIDER, a JSON of names and a URL.
# The user's agent directory is used as it is; nothing is written to it.
#
# The credential: Pi reads the key from `apiKey`, here "$<credential_env>",
# so the user's own variable is named, never copied. Pi sends it as
# x-api-key on anthropic-messages and as a Bearer token on the OpenAI
# protocols (the S7 capture): a Bearer endpoint on anthropic-messages gets
# `authHeader: true`, which adds the Bearer header beside x-api-key, and an
# x-api-key endpoint on an OpenAI protocol is unsupported. Pi runs no model
# without a key, so an endpoint that takes none gets a placeholder.
#
# The clear-list (FR-30, the owner's ruling D-S4-env): with the provider
# registered this way no ambient credential reaches the endpoint, but on the
# OpenAI protocols Pi sends OPENAI_ORG_ID as `OpenAI-Organization` and
# OPENAI_PROJECT_ID as `OpenAI-Project`, which choose the account a request
# is billed to (the S7 capture): those two are removed there.
#
# bash 3.2 compatible, safe under `set -e` and `set -u`.

LLM_PI_HARNESS="pi"
LLM_PI_EXECUTABLE="pi"
LLM_PI_PROVIDER_PREFIX="cct-"
LLM_PI_VAR_PROVIDER="CCT_PI_PROVIDER"
# Under the Pi runtime's directory (adapters/pi/runtime, installed by
# adapters/pi/setup.sh): the provider a launch registers, and the probe's
# guard.
LLM_PI_EXTENSION_REL="llm/provider.js"
LLM_PI_GUARD_REL="llm/guard.js"
LLM_PI_NONE_KEY="cct-no-credential"
LLM_PI_CLEAR_OPENAI="OPENAI_ORG_ID OPENAI_PROJECT_ID"
# The arguments a user may not pass beside --llm: each one would change the
# provider, model or credential the extension selects.
LLM_PI_CONFLICTS="--provider --model --models --api-key"

_llm_pi_api() {  # <catalog protocol> -> Pi's api, or nothing
    case "$1" in
        anthropic-messages) echo "anthropic-messages" ;;
        openai-responses)   echo "openai-responses" ;;
        openai-chat)        echo "openai-completions" ;;
    esac
}

# llm_pi_plan <binding-id>
# Sets:
#   LLM_PI_STATE      unverified | unsupported | unavailable
#   LLM_PI_REASON     why it is not launchable
#   LLM_PI_PROVIDER   the registered provider's id, cct-<binding>
#   LLM_PI_MODEL      the remote model
#   LLM_PI_API        Pi's api for the endpoint's protocol
#   LLM_PI_URL_FROM   lit:<url> or env:<NAME> (base_url_env)
#   LLM_PI_KEY        "$<credential_env>", or the placeholder
#   LLM_PI_AUTH_HEADER  true for a Bearer endpoint on anthropic-messages
#   LLM_PI_THINKING   the binding's thinking, or empty
#   LLM_PI_MAX_TOKENS the binding's max_output_tokens, or empty
#   LLM_PI_REASONING  the llm's reasoning: true or false
#   LLM_PI_INPUT      the llm's input, as a JSON array, or empty
#   LLM_PI_CONTEXT    the llm's context_window, or empty
#   LLM_PI_ASSIGN     what the plan sets: CCT_PI_PROVIDER, and the
#                     credential the launch reads (NAME<US>env<US>NAME)
#   LLM_PI_CLEAR      the NAMES the launch removes
#   LLM_PI_LABEL      "<provider> · <model> · <origin>" for a notice
#   LLM_PI_ARGV_SHOWN the arguments after pi, as JSON
# Always returns 0; the state says whether to launch.
llm_pi_plan() {
    local b="bindings.$1" l e="" lp pname pkind ep mode="" header="" proto cred="" name origin="" v
    LLM_PI_STATE="unverified"
    LLM_PI_REASON=""
    LLM_PI_PROVIDER="${LLM_PI_PROVIDER_PREFIX}$1"
    LLM_PI_API="" LLM_PI_URL_FROM="" LLM_PI_KEY="" LLM_PI_AUTH_HEADER=false
    LLM_PI_ASSIGN="${LLM_PI_VAR_PROVIDER}${CT_US}set${CT_US}${LLM_PI_VAR_PROVIDER}"$'\n'
    LLM_PI_CLEAR="" LLM_PI_LABEL="" LLM_PI_ARGV_SHOWN="[]"

    l=$(lc_get "$b" llm) || l=""
    LLM_PI_MODEL=$(lc_get "llms.$l" model) || LLM_PI_MODEL=""
    lp=$(lc_get "llms.$l" provider) || lp=""
    pkind=$(lc_get "providers.$lp" kind) || pkind=""
    pname=$(lc_get "providers.$lp" display_name) || pname="$lp"
    LLM_PI_THINKING=$(lc_get "$b" thinking) || LLM_PI_THINKING=""
    LLM_PI_MAX_TOKENS=$(lc_get "$b" max_output_tokens) || LLM_PI_MAX_TOKENS=""
    v=$(lc_get "llms.$l" reasoning) || v=""
    if [[ "$v" == "true" ]]; then LLM_PI_REASONING=true; else LLM_PI_REASONING=false; fi
    LLM_PI_CONTEXT=$(lc_get "llms.$l" context_window) || LLM_PI_CONTEXT=""
    LLM_PI_INPUT=""
    if lc_get "llms.$l" input >/dev/null 2>&1; then
        LLM_PI_INPUT=$(lc_array_elems "llms.$l" input | jq -R . | jq -sc .)
    fi

    if [[ "$pkind" == "managed" ]]; then
        LLM_PI_STATE="unsupported"
        LLM_PI_REASON="$LLM_PI_HARNESS takes no managed provider: a binding reaches an endpoint (the rule table's pi row)"
        LLM_PI_LABEL="$pname · $LLM_PI_MODEL · Pi's own login"
        return 0
    fi
    e=$(lc_get "$b" endpoint) || e=""
    proto=$(lc_get "endpoints.$e" protocol) || proto=""
    header=$(lc_get "endpoints.$e" auth_header) || header=""
    ep=$(lc_get "endpoints.$e" provider) || ep=""
    mode=$(lc_get "providers.$ep" credential_mode) || mode=""
    cred=$(lc_get "providers.$ep" credential_env) || cred=""
    LLM_PI_API=$(_llm_pi_api "$proto")

    if lc_endpoint_url "$e"; then
        origin=$(rt_sanitize_origin "$LC_URL")
        if name=$(lc_get "endpoints.$e" base_url_env); then LLM_PI_URL_FROM="env:$name"; else LLM_PI_URL_FROM="lit:$LC_URL"; fi
    else
        LLM_PI_STATE="unavailable"
        LLM_PI_REASON="$LC_URL_ERR"
    fi
    LLM_PI_LABEL="$pname · $LLM_PI_MODEL · ${origin:-endpoint $e}"

    case "$header" in
        bearer|x-api-key)
            LLM_PI_KEY="\$$cred"
            LLM_PI_ASSIGN="${LLM_PI_ASSIGN}${cred}${CT_US}env${CT_US}${cred}"$'\n'
            if [[ "$header" == "bearer" && "$LLM_PI_API" == "anthropic-messages" ]]; then LLM_PI_AUTH_HEADER=true; fi
            if [[ "$header" == "x-api-key" && "$LLM_PI_API" != "anthropic-messages" ]]; then
                LLM_PI_STATE="unsupported"
                LLM_PI_REASON="endpoint '$e' takes its credential as x-api-key; $LLM_PI_HARNESS sends a Bearer token on $proto"
            fi ;;
        *) LLM_PI_KEY="$LLM_PI_NONE_KEY" ;;
    esac
    case "$LLM_PI_API" in openai-*) LLM_PI_CLEAR="$LLM_PI_CLEAR_OPENAI" ;; esac
    if [[ "$mode" == "env" && "$LLM_PI_STATE" == "unverified" ]]; then
        # Checked before the indirect expansion, which evaluates a subscript.
        if [[ ! "$cred" =~ $LC_ENV_NAME_RE ]]; then
            LLM_PI_STATE="unavailable"
            LLM_PI_REASON="provider '$ep' names no credential variable"
        elif [[ -z "${!cred:-}" ]]; then
            LLM_PI_STATE="unavailable"
            LLM_PI_REASON="credential variable $cred is not set"
        fi
    fi
    # The protocol decides last, so its reason is the one reported.
    if [[ -z "$LLM_PI_API" ]]; then
        LLM_PI_STATE="unsupported"
        LLM_PI_REASON="endpoint '$e' speaks $proto, which $LLM_PI_HARNESS does not"
    fi
    LLM_PI_ARGV_SHOWN=$(_llm_pi_args "<runtime>" | jq -R . | jq -sc .)
    return 0
}

_llm_pi_args() {  # <runtime dir>: the arguments after pi, one per line
    printf '%s\n' -e "$1/$LLM_PI_EXTENSION_REL" --provider "$LLM_PI_PROVIDER" --model "$LLM_PI_MODEL"
    if [[ -n "$LLM_PI_THINKING" ]]; then printf '%s\n' --thinking "$LLM_PI_THINKING"; fi
}

# _llm_pi_provider_json <base url>: what CCT_PI_PROVIDER carries.
_llm_pi_provider_json() {
    jq -nc --arg id "$LLM_PI_PROVIDER" --arg u "$1" --arg api "$LLM_PI_API" --arg key "$LLM_PI_KEY" \
        --argjson ah "$LLM_PI_AUTH_HEADER" --arg m "$LLM_PI_MODEL" --arg mt "$LLM_PI_MAX_TOKENS" \
        --argjson r "$LLM_PI_REASONING" --arg in "${LLM_PI_INPUT:-}" --arg cw "$LLM_PI_CONTEXT" '
        {id: $id, baseUrl: $u, api: $api, apiKey: $key, model: $m, reasoning: $r}
        + (if $ah then {authHeader: true} else {} end)
        + (if $mt != "" then {maxTokens: ($mt | tonumber)} else {} end)
        + (if $cw != "" then {contextWindow: ($cw | tonumber)} else {} end)
        + (if $in != "" then {input: ($in | fromjson)} else {} end)'
}

# llm_pi_argv <runtime dir>: LLM_PI_ARGV, the arguments to put right after
# `pi`, and LLM_PI_PROVIDER_JSON, with the base URL read now (a base_url_env
# is read here, in the process about to exec pi). Returns 1, with
# LLM_PI_REASON, when that URL is unusable.
llm_pi_argv() {
    local url="" a
    LLM_PI_ARGV=() LLM_PI_PROVIDER_JSON=""
    case "$LLM_PI_URL_FROM" in
        lit:*) url="${LLM_PI_URL_FROM#lit:}" ;;
        env:*)
            a="${LLM_PI_URL_FROM#env:}"
            if [[ ! "$a" =~ $LC_ENV_NAME_RE || -z "${!a:-}" ]]; then
                LLM_PI_REASON="base_url_env $a is not set"
                return 1
            fi
            url="${!a}" ;;
        *) LLM_PI_REASON="the plan has no base URL"; return 1 ;;
    esac
    while IFS= read -r a; do LLM_PI_ARGV+=("$a"); done <<< "$(_llm_pi_args "$1")"
    LLM_PI_PROVIDER_JSON=$(_llm_pi_provider_json "${url%/}")
    return 0
}

# llm_pi_apply: in the process about to exec pi, set CCT_PI_PROVIDER and
# remove the variables the plan clears.
llm_pi_apply() {
    local name
    export "$LLM_PI_VAR_PROVIDER=$LLM_PI_PROVIDER_JSON"
    for name in $LLM_PI_CLEAR; do unset "$name"; done
}

# llm_pi_conflict <arg>...: LLM_PI_CONFLICT names the first user argument
# that would change the provider, model or credential the extension selects
# (LLM_PI_CONFLICTS, as `--x v` or `--x=v`); empty when none does. Nothing
# after -- is an option. Returns 1 on a conflict.
llm_pi_conflict() {
    local a o
    LLM_PI_CONFLICT=""
    for a in "$@"; do
        [[ "$a" == "--" ]] && return 0
        for o in $LLM_PI_CONFLICTS; do
            if [[ "$a" == "$o" || "$a" == "$o="* ]]; then LLM_PI_CONFLICT="$a"; return 1; fi
        done
    done
    return 0
}
