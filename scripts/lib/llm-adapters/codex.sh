#!/usr/bin/env bash
# codex.sh — how a catalog binding becomes a Codex launch (#400 FR-21,
# D10; slice S6, #559). Sourced after llm-catalog.sh, with a parsed and
# VALID catalog.
#
# Codex reads its provider from configuration, so a launch is a set of
# command-line overrides (D10): `-m <remote model>`, `-c
# model_provider=cct-<binding>`, and the `model_providers.cct-<binding>`
# table: a display name, the endpoint's base URL, `env_key`, the NAME of
# the variable that holds the credential, and `wire_api = "responses"`, the
# only value Codex 0.147.0 takes (S0's capture, section 2). Names and URLs,
# never a secret, and nothing written to disk. They go right after `codex`,
# ahead of the user's own arguments, subcommand included, which the S6
# capture shows Codex honours for `exec` and `exec resume`. A binding's
# `reasoning_effort` adds `-c model_reasoning_effort=<value>`.
#
# Codex sends the credential as a Bearer token read from the variable
# `env_key` names, so the user's own variable is named, never copied; an
# endpoint that takes no credential gets no `env_key`. An x-api-key
# endpoint is unsupported: Codex's capture shows only the Bearer form.
#
# The plan holds names and non-secret literals only. An endpoint whose URL
# comes from `base_url_env` is read by llm_cx_argv alone, in the process
# about to exec codex. The owner's ruling D-S4-env clears only what
# evidence shows can alter the selected target, and the captures show one
# variable that does: with no `env_key`, Codex sends CODEX_API_KEY to the
# endpoint as its Bearer token (S6's capture, section 13), so a binding with
# no credential clears it. With `env_key`, the named variable is sent and
# CODEX_API_KEY is not; OPENAI_API_KEY and OPENAI_BASE_URL never reach the
# endpoint while the overlay is in place (S0's capture, section 7; S6's,
# section 13).
#
# Codex drops every -c given before a subcommand when a -c follows it (S6's
# capture, section 15), so the overlay, which goes before the subcommand,
# holds only while no -c comes after it: codex-code refuses one there.
#
# A launch that starts a session names its provider cct-<binding>-<launch
# id> (llm_cx_launch_provider; the owner's ruling of 2026-12-03): Codex
# records the provider id in the session file (codex-provider-id-capture.md),
# so the session is that launch's, whenever its first message comes.
#
# bash 3.2 compatible, safe under `set -e` and `set -u`.

LLM_CX_HARNESS="codex"
LLM_CX_EXECUTABLE="codex"
LLM_CX_PROTOCOL="openai-responses"
LLM_CX_WIRE_API="responses"
LLM_CX_PROVIDER_PREFIX="cct-"
# The configuration keys a user argument may not set beside --llm: each one
# would change the provider or model the overlay selects.
LLM_CX_OVERLAY_KEYS="model model_provider model_providers"
# The credential Codex sends when a provider names none (above).
LLM_CX_VAR_API_KEY="CODEX_API_KEY"

# llm_cx_plan <binding-id>
# Sets:
#   LLM_CX_STATE     unverified | unsupported | unavailable
#   LLM_CX_REASON    why it is not launchable
#   LLM_CX_BINDING   the binding
#   LLM_CX_PROVIDER  the overlay's provider id, cct-<binding> (a launch
#                    that starts a session sets its own, below)
#   LLM_CX_MODEL     the remote model
#   LLM_CX_URL_FROM  lit:<url> or env:<NAME> (base_url_env)
#   LLM_CX_ENV_KEY   the credential's variable NAME, or empty
#   LLM_CX_EFFORT    the binding's reasoning_effort, or empty
#   LLM_CX_ASSIGN    NAME<US>env<US>NAME for the credential the launch
#                    reads (the plan's env_names), else empty
#   LLM_CX_CLEAR     the NAMES the launch removes: CODEX_API_KEY for a
#                    binding with no credential (see above), else none
#   LLM_CX_LABEL     "<provider> · <model> · <origin>" for a notice
#   LLM_CX_ARGV_SHOWN  the overlay as JSON, with the URL shown by its origin
# Always returns 0; the state says whether to launch.
llm_cx_plan() {
    local b="bindings.$1" l e="" lp pname pkind ep mode="" header="" proto cred="" name origin="" url_shown=""
    LLM_CX_STATE="unverified"
    LLM_CX_REASON=""
    LLM_CX_BINDING="$1"
    LLM_CX_PROVIDER="${LLM_CX_PROVIDER_PREFIX}$1"
    LLM_CX_URL_FROM=""
    LLM_CX_ENV_KEY=""
    LLM_CX_ASSIGN=""
    LLM_CX_CLEAR=""
    LLM_CX_LABEL=""
    LLM_CX_ARGV_SHOWN="[]"

    l=$(lc_get "$b" llm) || l=""
    LLM_CX_MODEL=$(lc_get "llms.$l" model) || LLM_CX_MODEL=""
    lp=$(lc_get "llms.$l" provider) || lp=""
    pkind=$(lc_get "providers.$lp" kind) || pkind=""
    pname=$(lc_get "providers.$lp" display_name) || pname="$lp"
    LLM_CX_EFFORT=$(lc_get "$b" reasoning_effort) || LLM_CX_EFFORT=""

    if [[ "$pkind" == "managed" ]]; then
        LLM_CX_STATE="unsupported"
        LLM_CX_REASON="$LLM_CX_HARNESS takes no managed provider: a binding reaches an endpoint (the rule table's codex row)"
        LLM_CX_LABEL="$pname · $LLM_CX_MODEL · Codex's own login"
        return 0
    fi
    e=$(lc_get "$b" endpoint) || e=""
    proto=$(lc_get "endpoints.$e" protocol) || proto=""
    header=$(lc_get "endpoints.$e" auth_header) || header=""
    ep=$(lc_get "endpoints.$e" provider) || ep=""
    mode=$(lc_get "providers.$ep" credential_mode) || mode=""
    cred=$(lc_get "providers.$ep" credential_env) || cred=""

    if lc_endpoint_url "$e"; then
        origin=$(rt_sanitize_origin "$LC_URL")
        if name=$(lc_get "endpoints.$e" base_url_env); then LLM_CX_URL_FROM="env:$name"; else LLM_CX_URL_FROM="lit:$LC_URL"; fi
        url_shown="$origin"
        if [[ "${LC_URL%/}" != "$origin" ]]; then url_shown="$origin/…"; fi
    else
        LLM_CX_STATE="unavailable"
        LLM_CX_REASON="$LC_URL_ERR"
    fi
    LLM_CX_LABEL="$pname · $LLM_CX_MODEL · ${origin:-endpoint $e}"

    case "$header" in
        bearer)
            LLM_CX_ENV_KEY="$cred"
            LLM_CX_ASSIGN="${cred}${CT_US}env${CT_US}${cred}"$'\n' ;;
        x-api-key)
            LLM_CX_STATE="unsupported"
            LLM_CX_REASON="endpoint '$e' takes its credential as x-api-key; $LLM_CX_HARNESS sends a Bearer token" ;;
        *) LLM_CX_CLEAR="$LLM_CX_VAR_API_KEY" ;;
    esac
    if [[ "$mode" == "env" && "$LLM_CX_STATE" == "unverified" ]]; then
        # Checked before the indirect expansion, which evaluates a subscript.
        if [[ ! "$cred" =~ $LC_ENV_NAME_RE ]]; then
            LLM_CX_STATE="unavailable"
            LLM_CX_REASON="provider '$ep' names no credential variable"
        elif [[ -z "${!cred:-}" ]]; then
            LLM_CX_STATE="unavailable"
            LLM_CX_REASON="credential variable $cred is not set"
        fi
    fi
    # The protocol decides last, so its reason is the one reported.
    if [[ "$proto" != "$LLM_CX_PROTOCOL" ]]; then
        LLM_CX_STATE="unsupported"
        LLM_CX_REASON="endpoint '$e' speaks $proto, $LLM_CX_HARNESS speaks $LLM_CX_PROTOCOL"
    fi
    LLM_CX_ARGV_SHOWN=$(_llm_cx_argv_json "$url_shown")
    return 0
}

_llm_cx_toml_str() {  # <text> -> a TOML basic string
    local s="${1//\\/\\\\}"
    s="${s//\"/\\\"}"
    printf '"%s"' "$s"
}

_llm_cx_overlay() {  # <base url>: the overlay, one argument per line
    local p="$LLM_CX_PROVIDER"
    printf '%s\n' -m "$LLM_CX_MODEL" -c "model_provider=$p" \
        -c "model_providers.$p.name=$(_llm_cx_toml_str "cct $p")" \
        -c "model_providers.$p.base_url=$(_llm_cx_toml_str "$1")"
    if [[ -n "$LLM_CX_ENV_KEY" ]]; then printf '%s\n' -c "model_providers.$p.env_key=$(_llm_cx_toml_str "$LLM_CX_ENV_KEY")"; fi
    printf '%s\n' -c "model_providers.$p.wire_api=$(_llm_cx_toml_str "$LLM_CX_WIRE_API")"
    if [[ -n "$LLM_CX_EFFORT" ]]; then printf '%s\n' -c "model_reasoning_effort=$(_llm_cx_toml_str "$LLM_CX_EFFORT")"; fi
}

_llm_cx_argv_json() {  # <base url as shown> -> the overlay as a JSON array
    _llm_cx_overlay "$1" | jq -R . | jq -sc .
}

# llm_cx_launch_provider <launch-id>: the provider id of a launch that
# starts a session, cct-<binding>-<launch id>, in LLM_CX_PROVIDER, for the
# llm_cx_argv that follows. A resume keeps cct-<binding>: it starts no
# session, and Codex resumes on either id (codex-provider-id-capture.md).
llm_cx_launch_provider() {
    LLM_CX_PROVIDER="${LLM_CX_PROVIDER_PREFIX}${LLM_CX_BINDING}-$1"
}

# llm_cx_argv: LLM_CX_ARGV, the overlay to put right after `codex`, with
# the base URL read now (a base_url_env is read here, in the process about
# to exec codex). Returns 1, with LLM_CX_REASON, when that URL is unusable.
llm_cx_argv() {
    local url="" a
    LLM_CX_ARGV=()
    case "$LLM_CX_URL_FROM" in
        lit:*) url="${LLM_CX_URL_FROM#lit:}" ;;
        env:*)
            a="${LLM_CX_URL_FROM#env:}"
            if [[ ! "$a" =~ $LC_ENV_NAME_RE || -z "${!a:-}" ]]; then
                LLM_CX_REASON="base_url_env $a is not set"
                return 1
            fi
            url="${!a}" ;;
        *) LLM_CX_REASON="the plan has no base URL"; return 1 ;;
    esac
    while IFS= read -r a; do LLM_CX_ARGV+=("$a"); done <<< "$(_llm_cx_overlay "$url")"
    return 0
}

# llm_cx_apply: in the process about to exec codex, remove the variables
# the plan clears (LLM_CX_CLEAR).
llm_cx_apply() {
    local name
    for name in $LLM_CX_CLEAR; do unset "$name"; done
}

# llm_cx_overlay_conflict <arg>...: LLM_CX_CONFLICT names the first user
# argument that would change the provider or model the overlay selects: -m
# or --model (an explicit model wins over the overlay's), --oss and
# --local-provider (an explicit provider wins over a -c one), --remote (the
# session runs on another app server, with its own configuration), or a
# -c/--config of LLM_CX_OVERLAY_KEYS, in any of the forms Codex reads (-c
# k=v, -ck=v, -c=k=v, --config k=v, --config=k=v). Nothing after -- is an
# option. Empty when none does; returns 1 on a conflict.
llm_cx_overlay_conflict() {
    local a next=""
    LLM_CX_CONFLICT=""
    for a in "$@"; do
        if [[ -n "$next" ]]; then
            if _llm_cx_overlay_key "$a"; then LLM_CX_CONFLICT="$next $a"; return 1; fi
            next=""
            continue
        fi
        case "$a" in
            --) return 0 ;;
            -m|--model|--oss|--local-provider|--remote|--model=*|--local-provider=*|--remote=*|-m?*)
                LLM_CX_CONFLICT="$a"; return 1 ;;
            -c|--config) next="$a" ;;
            --config=*) if _llm_cx_overlay_key "${a#--config=}"; then LLM_CX_CONFLICT="$a"; return 1; fi ;;
            -c?*) a="${a#-c}"; if _llm_cx_overlay_key "${a#=}"; then LLM_CX_CONFLICT="-c$a"; return 1; fi ;;
        esac
    done
    return 0
}

_llm_cx_overlay_key() {  # <key=value>: 0 when the key is one the overlay sets
    local key="${1%%=*}" k
    key="${key// /}"
    for k in $LLM_CX_OVERLAY_KEYS; do
        if [[ "$key" == "$k" || "$key" == "$k."* ]]; then return 0; fi
    done
    return 1
}
