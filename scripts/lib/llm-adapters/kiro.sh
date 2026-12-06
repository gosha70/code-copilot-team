#!/usr/bin/env bash
# kiro.sh — how a catalog binding becomes a Kiro launch (#400 FR-23, D12;
# slice S8, #566). Sourced after llm-catalog.sh, with a parsed and VALID
# catalog.
#
# Kiro serves its own models under its own login, so a binding names a
# managed provider's llm and a launch passes `--model <llm.model>` to
# `kiro-cli chat`, and nothing else (FR-23). No endpoint, base URL, header
# or credential is passed or read: the plan sets and removes no variable
# (a headless run's KIRO_API_KEY, when the user has one, stays theirs). A
# Kiro binding that reaches an endpoint is unsupported, as the rule table's
# kiro row says (managed only). The model ids are Kiro's own, as `kiro-cli
# chat --list-models` lists them (the S8 capture, section 1).
#
# bash 3.2 compatible, safe under `set -e` and `set -u`.

LLM_KR_HARNESS="kiro"
LLM_KR_EXECUTABLE="kiro-cli"
# The subcommand that starts a session, and takes --model (the S8 capture).
LLM_KR_SUBCOMMAND="chat"
# The arguments a user may not pass beside --llm: each would change the
# model the target selects.
LLM_KR_CONFLICTS="--model"

# llm_kr_plan <binding-id>
# Sets:
#   LLM_KR_STATE      unverified | unsupported
#   LLM_KR_REASON     why it is not launchable
#   LLM_KR_MODEL      the model id Kiro is given
#   LLM_KR_ASSIGN     what the plan sets: nothing
#   LLM_KR_CLEAR      what the plan removes: nothing
#   LLM_KR_LABEL      "<provider> · <model> · Kiro's own login" for a notice
#   LLM_KR_ARGV_SHOWN the arguments after kiro-cli, as JSON
# Always returns 0; the state says whether to launch.
llm_kr_plan() {
    local b="bindings.$1" l lp pname pkind e
    LLM_KR_STATE="unverified" LLM_KR_REASON="" LLM_KR_ASSIGN="" LLM_KR_CLEAR="" LLM_KR_ARGV_SHOWN="[]"
    l=$(lc_get "$b" llm) || l=""
    LLM_KR_MODEL=$(lc_get "llms.$l" model) || LLM_KR_MODEL=""
    lp=$(lc_get "llms.$l" provider) || lp=""
    pkind=$(lc_get "providers.$lp" kind) || pkind=""
    pname=$(lc_get "providers.$lp" display_name) || pname="$lp"
    LLM_KR_LABEL="$pname · $LLM_KR_MODEL · Kiro's own login"
    if [[ "$pkind" != "managed" ]]; then
        e=$(lc_get "$b" endpoint) || e=""
        LLM_KR_STATE="unsupported"
        LLM_KR_REASON="$LLM_KR_HARNESS reaches no endpoint: it serves its own models under its own login, so a binding names a managed provider's llm${e:+ (this one names endpoint '$e')}"
        return 0
    fi
    LLM_KR_ARGV_SHOWN=$({ printf '%s\n' "$LLM_KR_SUBCOMMAND"; _llm_kr_args; } | jq -R . | jq -sc .)
    return 0
}

_llm_kr_args() {  # the arguments the launch puts right after `kiro-cli chat`, one per line
    printf '%s\n' --model "$LLM_KR_MODEL"
}

# llm_kr_argv: LLM_KR_ARGV, the arguments to put right after `kiro-cli
# chat`.
llm_kr_argv() {
    local a
    LLM_KR_ARGV=()
    while IFS= read -r a; do LLM_KR_ARGV+=("$a"); done <<< "$(_llm_kr_args)"
}

# llm_kr_conflict <arg>...: LLM_KR_CONFLICT names the first user argument
# that would change the model the target selects (LLM_KR_CONFLICTS, as
# `--x v` or `--x=v`); empty when none does. Nothing after -- is an
# option. Returns 1 on a conflict.
llm_kr_conflict() {
    local a o
    LLM_KR_CONFLICT=""
    for a in "$@"; do
        [[ "$a" == "--" ]] && return 0
        for o in $LLM_KR_CONFLICTS; do
            if [[ "$a" == "$o" || "$a" == "$o="* ]]; then LLM_KR_CONFLICT="$a"; return 1; fi
        done
    done
    return 0
}
