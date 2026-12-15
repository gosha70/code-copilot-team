#!/usr/bin/env bash
# cct-canary.sh — the canary primitives two probes share (#400 FR-15,
# D6): the routing probe (routing-probe.sh) and the LLM catalog's probe
# (llm-probe.sh). Each probe keeps its own accounting, verdicts and
# state; only these are common.
#
#   cn_nonce <seed>              20 hex characters of the seed's SHA-256
#   cn_prompt <tools:0|1> <reply> [<command>]
#                                the canary prompt: run <command> with the
#                                Bash tool (when tools is 1), then reply
#                                with <reply>
#   cn_tool_ran <file> <marker>  0 when the marker file holds the marker
#   cn_guard_settings <command> <message>
#                                Claude Code's --settings JSON for a hook
#                                that lets <command> through the Bash tool
#                                and blocks every other tool call
#   cn_hooks_off                 CN_HOOKS_OFF: what turns that hook off
#   cn_refused_option <status> <stdout-file> <stderr-file> <option>
#                                0 when the harness refused <option>
#                                before it wrote a record
#   cn_json_records <file>       the backend's JSON records, one per line
#   cn_result_text <file>        only the reply the backend wrote
#   cn_scrub <file> <secret> <name>
#                                replaces the secret's value in the file
#                                with [REDACTED:<name>]
#   rr_classify                  the failure classifier, routing-result.sh
#
# bash 3.2; jq only.

# shellcheck source=/dev/null
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/routing-result.sh"

CN_MARKER="CCT_PROBE_OK"
CN_TOOL_MARKER="CCT_TOOL_OK"

cn_nonce() {
    printf '%s' "$1" \
        | { command -v shasum >/dev/null 2>&1 && shasum -a 256 || sha256sum; } \
        | cut -c1-20
}

cn_prompt() {
    if [[ "$1" == "1" ]]; then
        printf 'Health canary. Do BOTH, nothing else:\n1. Run this exact shell command with your Bash tool: %s\n2. Then reply with %s\n' "$3" "$2"
    else
        printf 'Health canary. Reply with %s\n' "$2"
    fi
}

cn_tool_ran() {
    [[ -s "$1" ]] && grep -q "$2" "$1" 2>/dev/null
}

# The guard both probes give Claude Code (#547, #549). The endpoint answers
# as the model, and could ask for more than the canary's command; the
# user's own permission rules still apply, and one that allows all of Bash
# would let it through. A PreToolUse hook passed with --settings runs before
# every tool call whatever those rules allow: it lets <command> through and
# blocks everything else. Only an exit of 2 blocks a call, and a hook that
# fails any other way lets it through: so the command is inline, with no
# file to go missing, reads the call with jq by an absolute path (the hook
# runs in the probe's directory), and every way but a match exits 2.
cn_guard_settings() {  # <command> <message>: the --settings JSON
    local jq_bin
    jq_bin=$(command -v jq) || jq_bin=""
    case "$jq_bin" in ""|/*) ;; *) jq_bin="$PWD/$jq_bin" ;; esac
    jq -nc --arg c "if $(cn_shq "$jq_bin") -e --arg c $(cn_shq "$1") $(cn_shq '.tool_name == "Bash" and .tool_input.command == $c') >/dev/null 2>&1; then exit 0; fi; echo $(cn_shq "$2") >&2; exit 2" \
        '{hooks: {PreToolUse: [{matcher: "*", hooks: [{type: "command", command: $c}]}]}}'
}

# Variables that turn Claude Code's hooks off, from a settings file's env
# block or the environment, as the real binary was seen to.
CN_HOOKS_OFF_VARS="CLAUDE_CODE_SIMPLE CLAUDE_CODE_SAFE_MODE"

# cn_hooks_off: CN_HOOKS_OFF says what turns Claude Code's hooks off, and the
# guard with them: the user's settings file setting disableAllHooks, or one
# of CN_HOOKS_OFF_VARS in its env block or in this environment, less the
# names in $1, which the run removes from its environment. Empty when
# none does. Managed settings are not read. A probe's directory holds no
# project settings, so the user's file is the one.
cn_hooks_off() {
    local f="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/settings.json" v val removed=" ${1:-} "
    CN_HOOKS_OFF=""
    if [[ -f "$f" ]]; then
        if [[ "$(jq -r '.disableAllHooks // false' "$f" 2>/dev/null)" == "true" ]]; then
            CN_HOOKS_OFF="$f sets disableAllHooks"
        fi
        for v in $CN_HOOKS_OFF_VARS; do
            val=$(jq -r --arg v "$v" '.env[$v]? // empty | tostring' "$f" 2>/dev/null)
            if cn_truthy "$val"; then CN_HOOKS_OFF="${CN_HOOKS_OFF:+$CN_HOOKS_OFF; }$f sets $v in its env block"; fi
        done
    fi
    for v in $CN_HOOKS_OFF_VARS; do
        [[ "$removed" == *" $v "* ]] && continue
        if cn_truthy "${!v:-}"; then CN_HOOKS_OFF="${CN_HOOKS_OFF:+$CN_HOOKS_OFF; }$v is set in this environment"; fi
    done
    return 0
}

# cn_refused_option <status> <stdout-file> <stderr-file> <option>: 0 when the
# harness refused <option>: it failed, not cut off (124, 125 or 137, the
# bounded runner's), before it wrote a record, and its stderr names the
# option, whatever the words or the exit status. A run that wrote a record
# had taken its options. Both probes drop the turn limit on this (#556,
# #549).
cn_refused_option() {
    [[ "$1" -ne 0 ]] || return 1
    case "$1" in 124|125|137) return 1 ;; esac
    grep -qF -e "$4" "$3" 2>/dev/null || return 1
    [[ "$(cn_json_records "$2" | grep -c .)" -eq 0 ]]
}

cn_truthy() {  # <value>: set, and none of 0, false, no or off
    local l
    l=$(printf '%s' "$1" | tr '[:upper:]' '[:lower:]')
    [[ -n "$l" && "$l" != "0" && "$l" != "false" && "$l" != "no" && "$l" != "off" ]]
}

cn_shq() {  # <text>, quoted for sh
    local q="'" e="'\\''"   # through variables: bash 3.2 keeps backslashes in a literal replacement
    printf "'%s'" "${1//$q/$e}"
}

# Read the backend's JSON/JSONL records without letting one diagnostic
# line invalidate every structured record around it. First accept a
# wholly valid JSON stream (including pretty-printed JSON); otherwise
# fall back to independently parsing complete JSON lines and ignore
# non-JSON notices. Consumers still apply their own closed shapes.
cn_json_records() {
    local records
    if records=$(jq -c . "$1" 2>/dev/null); then
        printf '%s\n' "$records"
    else
        jq -Rc 'fromjson?' "$1" 2>/dev/null || true
    fi
}

# Parse only a backend-authored response field. The prompt itself also
# appears in several CLI transcript shapes; grepping the merged stream
# lets a backend that merely echoes its input manufacture health. The
# accepted shapes mirror the repo's headless-session contract: a result
# object's `result`, or the last assistant text message. A raw line or a
# user/prompt event is never positive evidence.
cn_result_text() {
    cn_json_records "$1" | jq -r -s '
      map(if type == "array" then .[] else . end) as $docs
      | ([ $docs[] | select(type == "object" and .type? == "result"
                            and ((.result? | type) == "string"))
           | .result ] | last)
        // ([ $docs[] | select(type == "object" and .type? == "assistant")
              | if ((.message?.content? | type) == "array") then
                  [ .message.content[]
                    | select(type == "object" and .type? == "text"
                             and ((.text? | type) == "string"))
                    | .text ] | join("")
                elif ((.message? | type) == "string") then .message
                elif ((.content? | type) == "string") then .content
                else empty end ] | last)
        // (if ($docs | length) == 1
               and (($docs[0] | type) == "object")
               and (($docs[0].result? | type) == "string")
            then $docs[0].result else empty end)
        // empty
      | gsub("^\\s+|\\s+$"; "")' 2>/dev/null || true
}

# Scrub BEFORE anything persists or is classified. An empty secret
# changes nothing.
cn_scrub() {
    local content
    [[ -n "$2" ]] || return 0
    content="$(cat "$1" 2>/dev/null)"
    printf '%s\n' "${content//"$2"/[REDACTED:$3]}" > "$1"
}
