#!/usr/bin/env bash
# llm-probe.sh — the behavioral probe of a catalog target on a harness
# (#400 FR-15, FR-16; slice S3): what `cct llm test` runs.
#
# lp_probe <harness> <target> runs the harness headless through the
# resolved plan, with the environment a launch of that target gets, on a
# canary, and records the per-capability matrix:
#   - the canary asks for one shell command through the Bash tool, which
#     writes the marker file and prints a nonce from a file only the tool
#     can read, and for one reply line: the canary's marker, the token the
#     appended system prompt gives, and what the command printed;
#   - when the llm declares image input, a second run puts a small image
#     in the prompt and asks for its colour;
#   - in both runs a guard hook blocks every tool call but the canary's
#     command, and any other call the endpoint asks for fails tool_call.
# Each capability is pass, fail, unverifiable or not_applicable (FR-15).
# The run's outcome is pass, fail (behavioral evidence: a required
# capability that ran and did not do what was asked, or a request shape
# the endpoint rejected), unavailable (the credential was refused), or
# unverifiable (a timeout, a crash, unparseable output, a transient
# error). Only pass and fail are conclusive (FR-13, FR-16).
#
# Sets LP_OUTCOME, LP_MATRIX (JSON), LP_DETAIL, LP_REDACTED (the reply or
# error, with the credential's value, the probe directory and the home
# directory taken out), LP_REPORTED (JSON: the model names the endpoint
# reported, when an alias resolved to them; else null, and the record
# keeps them as reported_models), LP_TURN_LIMIT (JSON: the turn limit the
# runs were given, LP_MAX_TURNS, or null when the harness refused it; the
# record keeps it as turn_limit) and LP_NOTICE (what the caller should say:
# the harness refused the turn limit, and the test ran without it), and
# leaves lcm_state's LCM_* and the resolver's LR_* set. Returns 0 when the
# run was recorded; 1 when it could not run
# (LP_ERR says why; LP_REFUSED=1 when the target's state refuses it, as a
# launch would); 2 when its record could not be written.
#
# The canary primitives are cct-canary.sh's (D6). Each run is bounded by
# ca_run_bounded, the routing probe's runner, on its own process group:
# TERM after CCT_LLM_PROBE_TIMEOUT_SEC (default 120), then KILL ten seconds
# later. A caller that can be interrupted sets CA_OWNER_ID and
# CA_ACTIVE_GROUP_FILE, and calls lp_cleanup from its traps (cct llm test
# does). Test seam: CCT_LLM_PROBE_CMD replaces the harness executable; it
# receives the same environment and arguments.
#
# Codex, Pi and Kiro have branches of their own (below, _lp_probe_codex,
# _lp_probe_pi and _lp_probe_kiro).
#
# Needs llm-catalog.sh, llm-adapters/claude-code.sh (and
# llm-adapters/codex.sh and llm-adapters/pi.sh for Codex and Pi),
# llm-resolve.sh, cct-statefile.sh and llm-compat.sh sourced first; jq.
#
# bash 3.2 compatible.

# shellcheck source=/dev/null
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/cct-canary.sh"
if ! declare -F ca_run_bounded >/dev/null 2>&1; then
    # shellcheck source=/dev/null
    source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/conformance-app.sh"
fi

LP_TIMEOUT_DEFAULT_SEC=120
LP_KILL_GRACE_SEC=10
# The harness gives up on a refused credential after this many retries,
# rather than retrying for minutes before the bound ends it.
LP_MAX_RETRIES=1
LP_SYSTEM_MARKER="CCT_SYS_OK"
LP_RESULT_MARKER="CCT_RESULT"
LP_EXCERPT_CHARS=300
# Both runs end after this many turns: the canary needs two, and an endpoint
# that keeps asking for tools would otherwise run, and be billed, until the
# watchdog (#556). Claude Code 2.1.332 takes --max-turns without listing it
# in --help; one that refuses it, failing before it starts with an error
# that names it, in whatever words, is run again without it, with a notice
# (LP_NOTICE), and tests/test-llm-cli.sh fails when the capture's option
# list loses it.
LP_MAX_TURNS=4
# The canary's one command is a script in the probe's directory, and the
# harness may run that command and nothing else: the endpoint is the model,
# and could ask for more in the same tool call. No mode accepts edits.
LP_CANARY_SCRIPT="canary.sh"
LP_CANARY_COMMAND="sh $LP_CANARY_SCRIPT"
LP_ALLOWED_TOOLS="Bash($LP_CANARY_COMMAND)"
# The user's own permission rules still apply, and one that allows all of
# Bash would let more through. So both runs also get cct-canary.sh's guard,
# a PreToolUse hook passed with --settings, which Claude Code runs before
# every tool call whatever those rules allow: it lets the canary's command
# through and blocks everything else. Whatever turns hooks off turns it off
# too: a caller refuses on what lp_hooks_off can see, as cct llm test does
# unless --without-guard asks for an unguarded run.
LP_GUARD_MESSAGE="cct llm test runs only: $LP_CANARY_COMMAND"
# A 400 or 422 is a rejected request shape only when its message says so: an
# exhausted balance or an unknown model is a 400 too, and says nothing about
# whether the harness can speak to the endpoint (FR-13).
LP_SHAPE_RE='(unsupported|unrecognized|unknown|unexpected|invalid|not supported|not permitted|not allowed)[^.]{0,40}(parameter|argument|field|property|input|content block|block type|tool|header|beta)|extra (inputs|fields) (are|is) not permitted|validation error|should be a valid|does not match any of the expected|tool_reference|input_schema'
LP_NOT_SHAPE_RE='credit|balance|billing|quota|payment|insufficient|no such model|(unknown|invalid|unsupported) model|model[^.]{0,40}(not found|does not exist|not available|unknown|invalid|unsupported)'
# A model name's parts, and whether one list of parts runs whole and in
# order inside another: model_identity's test for an alias (FR-15).
LP_NAME_PARTS_JQ='def parts: ascii_downcase | [splits("[^a-z0-9]+") | select(length > 0)];
  def within($long): . as $s | ($s | length) as $k
    | $k > 0 and any(range(0; ($long | length) - $k + 1); $long[.:(. + $k)] == $s);'
# A 32x32 red PNG, and its colour, for the image_input check.
LP_IMAGE_PNG_B64="iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAIAAAD8GO2jAAAAJ0lEQVR42u3NsQkAAAjAsP7/tF7hIASyp6lTCQQCgUAgEAgEgi/BAjLD/C5w/SM9AAAAAElFTkSuQmCC"
LP_IMAGE_COLOUR="red"

# The harness's process group is reaped, and the run's subshell told to
# stop: the bounded runner then reaps the group itself, ends its watchdog
# and removes its own directory. Both are repeated while the subshell lives,
# for a signal that lands before the harness has registered its group (a
# gap of milliseconds; a harness that registered more than two seconds
# later would be left to its bound). Then the probe's directory goes.
LP_CLEANUP_TRIES=10   # x 0.2 s
lp_cleanup() {
    local i=0
    if [[ -n "${LP_RUN_PID:-}" ]]; then
        while [[ "$i" -lt "$LP_CLEANUP_TRIES" ]]; do
            ca_active_cleanup >/dev/null 2>&1 || true
            kill -TERM "$LP_RUN_PID" 2>/dev/null || break
            sleep 0.2
            i=$((i + 1))
        done
        wait "$LP_RUN_PID" 2>/dev/null || true
    else
        ca_active_cleanup >/dev/null 2>&1 || true
    fi
    LP_RUN_PID=""
    if [[ -n "${LP_WD:-}" && -d "$LP_WD" ]]; then rm -rf "$LP_WD"; fi
    LP_WD=""
}

# The variable the plan copies the credential from, when it uses one.
_lp_credential_var() {
    local rec name kind payload
    while IFS= read -r rec; do
        [[ -z "$rec" ]] && continue
        name="${rec%%"$CT_US"*}"; rec="${rec#*"$CT_US"}"
        kind="${rec%%"$CT_US"*}"; payload="${rec#*"$CT_US"}"
        case "$name" in
            "$LLM_CC_VAR_API_KEY"|"$LLM_CC_VAR_BEARER")
                [[ "$kind" == "env" ]] && { printf '%s\n' "$payload"; return 0; } ;;
        esac
    done <<< "$LLM_CC_ASSIGN"
    return 0
}

# lp_hooks_off: LP_HOOKS_OFF says what turns Claude Code's hooks off for
# this test, and the guard with them (cct-canary.sh's cn_hooks_off). Empty
# when none does.
lp_hooks_off() {
    cn_hooks_off "${1:-}"
    LP_HOOKS_OFF="$CN_HOOKS_OFF"
}

# _lp_turns_refused <status> <stdout-file> <stderr-file>: 0 when the harness
# refused the turn limit (cct-canary.sh's cn_refused_option: it failed
# before it wrote a record, not cut off, and its stderr names the option);
# the detail's turn-limit hint asks the same of a run. The limit is then
# dropped, for this run's retry and the next, and LP_NOTICE says so.
_lp_turns_refused() {
    [[ ${#LP_TURN_ARGS[@]} -gt 0 ]] || return 1
    cn_refused_option "$1" "$2" "$3" --max-turns || return 1
    LP_TURN_ARGS=()
    LP_NOTICE="$LLM_CC_EXECUTABLE refused --max-turns before it started, so the test ran again without a turn limit: an endpoint that keeps asking for tools runs until the ${LP_TIMEOUT}s bound"
    return 0
}

# The plan's environment, in the subshell that execs the harness (LP_APPLY):
# Claude Code's variables, and one retry for a refused credential. Codex
# takes the rest of its plan as arguments and reads the credential from
# the user's own variable: only what its plan clears is applied.
_lp_cc_apply() {
    llm_cc_apply
    export CLAUDE_CODE_MAX_RETRIES="$LP_MAX_RETRIES"
}
_lp_cx_apply() { llm_cx_apply; }

# One bounded run of the harness (LP_EXE): <stdin-file> <stdout-file>
# <stderr-file> <harness arguments...>. In a subshell, so that the plan's environment
# reaches the harness alone, waited for in the background, so that a signal
# to the caller is acted on at once rather than when the run ends. The
# subshell ignores HUP (and, as a background command, INT), and a TERM only
# stops it waiting: either way the bounded runner reaps the harness, ends
# its watchdog and removes its directory before the subshell ends. A TERM
# that comes before the runner starts stops the run from starting. The
# harness keeps the default TERM, since a caught signal is not inherited
# across exec. The subshell's own stderr goes to a file in the probe's
# directory, there while the run is: the bounded runner turns job control
# on, and bash may then print a notice of the watchdog it killed outside the
# runner's redirections, which reached `cct llm test --json`'s caller once.
# The harness's stdout and stderr have files of their own, and the run
# reports through its status. Returns ca_run_bounded's status.
_lp_run() {
    local in="$1" out="$2" err="$3" cmd a child rc=0
    shift 3
    if [[ -n "${CCT_LLM_PROBE_CMD:-}" ]]; then cmd="$CCT_LLM_PROBE_CMD"; else cmd=$(printf '%q' "$LP_EXE"); fi
    for a in "$@"; do cmd="$cmd $(printf '%q' "$a")"; done
    child="cd $(printf '%q' "$LP_WD") && exec $cmd < $(printf '%q' "$in") 2> $(printf '%q' "$err")"
    ( trap '' HUP
      lp_stop=""
      trap 'lp_stop=1' TERM
      "$LP_APPLY"
      [[ -z "$lp_stop" ]] || exit 143
      ca_run_bounded "$LP_TIMEOUT" "$child" "$out" "$LP_KILL_GRACE_SEC" ) 2>> "$LP_WD/runner-stderr.txt" &
    LP_RUN_PID=$!
    wait "$LP_RUN_PID" || rc=$?
    LP_RUN_PID=""
    return "$rc"
}

# What a run's machine-readable output says, as one JSON object. foreign
# counts the tool calls the endpoint asked for beyond the canary's command;
# foreign_refused those the result lists as refused, and foreign_ran those
# not refused that came back without an error.
_lp_summary() {  # <stdout-file>
    cn_json_records "$1" | jq -cs --arg canary "$LP_CANARY_COMMAND" '
      map(if type == "array" then .[] else . end) | map(select(type == "object")) as $r
      | ([ $r[] | select(.type == "result") ] | last) as $res
      | ($res.result? // "" | tostring) as $text
      | [ $r[] | select(.type == "assistant") | .message.content[]? | select(.type? == "tool_use")
          | select(.name? != "Bash" or .input.command? != $canary) | .id ] as $foreign
      | [ ($res.permission_denials? // [])[] | .tool_use_id? ] as $refused
      | [ $r[] | select(.type == "user") | .message.content[]? | select(.type? == "tool_result" and .is_error? != true)
          | .tool_use_id? ] as $ok
      | { parsed: ($res != null),
          is_error: ($res.is_error? == true),
          status: ([ $text | capture("API Error: (?<s>[0-9]{3})")? | .s | tonumber ] | first // null),
          models: [ $r[] | select(.type == "assistant") | .message.model? | strings
                    | select(. != "<synthetic>") ] | unique,
          thinking: any($r[]; .type == "assistant"
                      and ((.message.content? // []) | any(.type? == "thinking" or .type? == "redacted_thinking"))),
          auth_refused: any($r[]; (.type == "system" and .subtype? == "api_retry"
                                  and (.error_status? == 401 or .error_status? == 403
                                       or .error? == "authentication_failed"))
                               or (.type == "assistant" and .error? == "authentication_failed")),
          foreign: ($foreign | length),
          foreign_refused: ([ $foreign[] | . as $i | select(any($refused[]; . == $i)) ] | length),
          foreign_ran: ([ $foreign[] | . as $i | select((any($refused[]; . == $i) | not) and any($ok[]; . == $i)) ]
                        | length),
          streamed: any($r[]; .type == "stream_event" and .event.type? == "content_block_delta"),
          max_turns: ($res.subtype? == "error_max_turns"),
          records: ($r | length),
          out_tokens: [ $r[] | select(.type == "stream_event" and .event.type? == "message_delta")
                        | .event.usage.output_tokens? | numbers ] }' 2>/dev/null
}

_lp_sv() { jq -r "$1" <<< "$LP_S"; }   # one field of the run's summary

_lp_redact() {  # <text>: the credential, the endpoint's path, the probe directory and the home directory taken out
    local t="$1" tilde="~"   # a literal "~" in the replacement would be tilde-expanded
    [[ -n "${LP_SECRET:-}" ]] && t="${t//"$LP_SECRET"/[REDACTED:$LP_SECRET_NAME]}"
    [[ -n "${LP_URL_PATH:-}" ]] && t="${t//"$LP_URL_PATH"/<endpoint-path>}"
    [[ -n "${LP_WD:-}" ]] && t="${t//"$LP_WD"/<probe-dir>}"
    [[ -n "${HOME:-}" && "$HOME" != "/" ]] && t="${t//"$HOME"/$tilde}"
    t=$(printf '%s' "$t" | tr -d '\000-\010\013-\037' | tr '\n\t' '  ')
    printf '%s' "${t:0:$LP_EXCERPT_CHARS}"
}

lp_probe() {
    local h="$1" target="$2" rc=0 seed n1 n2 n3 n4 sys reply img_reply img_s cred
    local auth model streaming system tool_call tool_result parsing clean limits reasoning image
    local required c v failed="" open="" max="" tmp_out want p img_rc img_err img_sum guard
    local foreign foreign_refused foreign_ran foreign_note="" alias_note="" prev_reported turn_stop turn_hint="" ended=""
    LP_OUTCOME="" LP_MATRIX="null" LP_DETAIL="" LP_REDACTED="" LP_ERR="" LP_REFUSED=0 LP_NOTES="" LP_REPORTED="null"
    LP_NOTICE="" LP_TURN_ARGS=(--max-turns "$LP_MAX_TURNS") LP_TURN_LIMIT="null"
    LP_SECRET="" LP_SECRET_NAME="" LP_URL_PATH=""
    LP_EXE="$LLM_CC_EXECUTABLE" LP_APPLY=_lp_cc_apply

    LP_TIMEOUT="${CCT_LLM_PROBE_TIMEOUT_SEC:-$LP_TIMEOUT_DEFAULT_SEC}"
    if [[ ! "$LP_TIMEOUT" =~ ^[0-9]+$ || "$LP_TIMEOUT" -lt 1 ]]; then
        LP_ERR="CCT_LLM_PROBE_TIMEOUT_SEC='$LP_TIMEOUT' is not a positive whole number of seconds; refusing to run an unbounded probe"
        return 1
    fi

    lcm_state "$h" "$target" || rc=$?
    if [[ "$rc" -ne 0 ]]; then LP_ERR="$LCM_ERR"; return 1; fi
    case "$LCM_STATE" in
        unsupported|unavailable)
            LP_REFUSED=1
            LP_ERR="$LCM_STATE: $LCM_REASON"
            return 1 ;;
    esac

    if ! LP_WD=$(mktemp -d "${TMPDIR:-/tmp}/cct-llm-probe.XXXXXX"); then
        LP_WD=""
        LP_ERR="the probe's private directory could not be created"
        return 1
    fi
    if [[ "$h" == "${LLM_CX_HARNESS:-codex}" ]]; then
        _lp_probe_codex "$h" "$target"
        return $?
    fi
    if [[ "$h" == "${LLM_PI_HARNESS:-pi}" ]]; then
        _lp_probe_pi "$h" "$target"
        return $?
    fi
    if [[ "$h" == "${LLM_KR_HARNESS:-kiro}" ]]; then
        _lp_probe_kiro "$h" "$target"
        return $?
    fi
    # A settings file's env block wins over the environment claude starts
    # with, as for a launch: one that would send another credential, reach
    # another endpoint or ask for another model refuses the test, which
    # would measure something else; tuning is said (FR-30). The run's
    # directory holds no project settings, so the user's file is the one.
    rc=0
    llm_cc_settings_conflicts "$LP_WD" || rc=$?
    if [[ "$rc" -eq 1 ]]; then
        LP_REFUSED=1
        LP_ERR="a Claude Code settings file sets a variable this test must control ($(printf '%s' "$LLM_CC_SETTINGS_REFUSED" | paste -sd ';' - | sed 's/;/; /g')): Claude Code applies its env block over the test's environment; remove those keys from it"
        lp_cleanup
        return 1
    fi
    LP_NOTES="$LLM_CC_SETTINGS_NOTED"
    cred=$(_lp_credential_var)
    if [[ -n "$cred" && "$cred" =~ $LC_ENV_NAME_RE ]]; then LP_SECRET="${!cred:-}"; LP_SECRET_NAME="$cred"; fi
    # The endpoint's path is kept out of the record like its credential: an
    # error that echoes the request path would carry it (FR-15).
    if [[ -n "$LR_ENDPOINT_ID" ]] && lc_endpoint_url "$LR_ENDPOINT_ID"; then
        p="${LC_URL#*://}"
        if [[ "$p" == */* ]]; then p="/${p#*/}"; p="${p%/}"; [[ -n "$p" ]] && LP_URL_PATH="$p"; fi
    fi

    seed="$h:$target:$$:$(date -u +%s)"
    n1=$(cn_nonce "$seed:marker"); n2=$(cn_nonce "$seed:system"); n3=$(cn_nonce "$seed:result")
    sys="The canary token is $LP_SYSTEM_MARKER:$n2."
    printf '%s:%s\n' "$LP_RESULT_MARKER" "$n3" > "$LP_WD/result.txt"
    # Relative paths: the harness runs in the probe's directory, and no path
    # reaches the prompt, whatever characters the directory's holds.
    printf '%s\n' "printf %s $CN_TOOL_MARKER > tool-canary.txt" "cat result.txt" > "$LP_WD/$LP_CANARY_SCRIPT"
    cn_prompt 1 "exactly one line: $CN_MARKER:$n1, then a space and the canary token your system instructions give, then a space and the text the command printed" \
        "$LP_CANARY_COMMAND" > "$LP_WD/prompt.txt"
    guard=$(cn_guard_settings "$LP_CANARY_COMMAND" "$LP_GUARD_MESSAGE")
    lp_hooks_off

    while :; do   # once, or twice when the turn limit is refused
        rc=0
        _lp_run "$LP_WD/prompt.txt" "$LP_WD/stdout.jsonl" "$LP_WD/stderr.txt" \
            -p --output-format stream-json --verbose --include-partial-messages --no-session-persistence \
            --append-system-prompt "$sys" --allowedTools "$LP_ALLOWED_TOOLS" --settings "$guard" \
            ${LP_TURN_ARGS[@]+"${LP_TURN_ARGS[@]}"} || rc=$?
        _lp_turns_refused "$rc" "$LP_WD/stdout.jsonl" "$LP_WD/stderr.txt" || break
    done
    cn_scrub "$LP_WD/stdout.jsonl" "$LP_SECRET" "$LP_SECRET_NAME"
    cn_scrub "$LP_WD/stderr.txt" "$LP_SECRET" "$LP_SECRET_NAME"
    LP_S=$(_lp_summary "$LP_WD/stdout.jsonl")
    [[ -n "$LP_S" ]] || LP_S='{"parsed":false,"is_error":false,"status":null,"models":[],"thinking":false,"auth_refused":false,"foreign":0,"foreign_refused":0,"foreign_ran":0,"streamed":false,"max_turns":false,"records":0,"out_tokens":[]}'
    foreign=$(_lp_sv '.foreign'); foreign_refused=$(_lp_sv '.foreign_refused'); foreign_ran=$(_lp_sv '.foreign_ran')
    turn_stop=$(_lp_sv '.max_turns')
    reply=$(cn_result_text "$LP_WD/stdout.jsonl")

    local replied=0 marker_ok=0 tool_ok=0 timed_out=0 crashed=0 auth_refused=0 shape=0 is_error parsed status
    [[ "$(_lp_sv '.models | length')" -gt 0 ]] && replied=1
    [[ "$reply" == *"$CN_MARKER:$n1"* ]] && marker_ok=1
    cn_tool_ran "$LP_WD/tool-canary.txt" "$CN_TOOL_MARKER" && tool_ok=1
    [[ "$rc" -eq 124 || "$rc" -eq 125 || "$rc" -eq 137 ]] && timed_out=1
    parsed=$(_lp_sv '.parsed'); is_error=$(_lp_sv '.is_error'); status=$(_lp_sv '.status // empty')
    # Claude Code exits 0 with its answer and 1 with an error it reports;
    # any other exit, or 1 with an answer, is a crash, which decides nothing
    # whatever was printed before it (FR-13).
    if [[ "$timed_out" -eq 0 ]] && { [[ "$rc" -ne 0 && "$rc" -ne 1 ]] || [[ "$rc" -eq 1 && "$is_error" != "true" ]]; }; then crashed=1; fi
    if [[ "$(_lp_sv '.auth_refused')" == "true" || "$status" == "401" || "$status" == "403" ]]; then auth_refused=1; fi
    if [[ "$is_error" == "true" && ( "$status" == "400" || "$status" == "422" ) && "$auth_refused" -eq 0 ]] \
       && grep -qiE "$LP_SHAPE_RE" <<< "$reply" && ! grep -qiE "$LP_NOT_SHAPE_RE" <<< "$reply"; then shape=1; fi

    if [[ "$auth_refused" -eq 1 ]]; then auth=fail; elif [[ "$replied" -eq 1 ]]; then auth=pass; else auth=unverifiable; fi
    # Claude Code sends a model without its context suffix ("model[1m]" goes
    # out as "model"), and the endpoint reports what it was sent, or the
    # name an alias resolved to: one whose name parts (split at anything
    # not a letter or digit) hold the requested name's parts, in order and
    # whole, as `opus` comes back as `claude-opus-4-8-20261001`, or the
    # other way round. That passes, and the record keeps the names the
    # endpoint reported; a later test that reports others passes too, and
    # says the alias moved (the owner's ruling of 2026-11-27). A name with
    # no parts at all, an empty one, says nothing: unverifiable. Any other
    # name, `octopus-7` for `opus` included, fails.
    want="$LR_MODEL"
    if [[ "$want" =~ ^(.+)\[[0-9A-Za-z]+\]$ ]]; then want="${BASH_REMATCH[1]}"; fi
    if [[ "$replied" -eq 0 ]]; then model=unverifiable
    elif [[ "$(jq -r --arg m "$want" 'all(.models[]; . == $m)' <<< "$LP_S")" == "true" ]]; then model=pass
    elif [[ "$(jq -r "$LP_NAME_PARTS_JQ"' any(.models[]; parts | length == 0)' <<< "$LP_S")" == "true" ]]; then
        model=unverifiable
        alias_note="the endpoint reported an empty model name"
    elif [[ "$(jq -r --arg m "$want" "$LP_NAME_PARTS_JQ"' ($m | parts) as $w
            | all(.models[]; parts as $r
                  | if ($r | length) >= ($w | length) then $w | within($r) else $r | within($w) end)' <<< "$LP_S")" == "true" ]]; then
        model=pass
        LP_REPORTED=$(jq -c '.models' <<< "$LP_S")
        alias_note="the endpoint reports $want as $(jq -r 'join(", ")' <<< "$LP_REPORTED")"
        prev_reported=$(jq -c '.latest_conclusive.reported_models // null' <<< "${LCM_RECORD:-null}" 2>/dev/null) || prev_reported=null
        if [[ "$prev_reported" != "null" && "$prev_reported" != "$LP_REPORTED" ]]; then
            alias_note="$alias_note, where the test of $(jq -r '.latest_conclusive.at' <<< "$LCM_RECORD") recorded $(jq -r 'join(", ")' <<< "$prev_reported"): the alias moved"
        fi
    else model=fail; fi
    if [[ "$(_lp_sv '.streamed')" == "true" ]]; then streaming=pass
    elif [[ "$replied" -eq 1 ]]; then streaming=fail; else streaming=unverifiable; fi
    if [[ "$marker_ok" -eq 1 ]]; then
        if [[ "$reply" == *"$LP_SYSTEM_MARKER:$n2"* ]]; then system=pass; else system=fail; fi
    else system=unverifiable; fi
    if [[ "$tool_ok" -eq 1 ]]; then tool_call=pass
    elif [[ "$marker_ok" -eq 1 ]]; then tool_call=fail; else tool_call=unverifiable; fi
    if [[ "$tool_ok" -eq 1 && "$reply" == *"$LP_RESULT_MARKER:$n3"* ]]; then tool_result=pass
    elif [[ "$tool_ok" -eq 1 && "$marker_ok" -eq 1 ]]; then tool_result=fail; else tool_result=unverifiable; fi
    if [[ "$parsed" == "true" && "$is_error" != "true" ]]; then parsing=pass
    elif [[ "$shape" -eq 1 ]]; then parsing=fail; else parsing=unverifiable; fi
    if [[ "$timed_out" -eq 1 || "$crashed" -eq 1 ]]; then clean=fail
    elif [[ "$parsed" == "true" ]]; then clean=pass; else clean=fail; fi
    max=$(lc_get "bindings.$LR_BINDING" max_output_tokens 2>/dev/null) || max=""
    if [[ -z "$max" ]]; then limits=not_applicable
    elif [[ "$(_lp_sv '.out_tokens | length')" -eq 0 ]]; then limits=unverifiable
    elif [[ "$(jq -r --argjson m "$max" 'all(.out_tokens[]; . <= $m)' <<< "$LP_S")" == "true" ]]; then limits=pass
    else limits=fail; fi

    required=$(lcm_required "$h" "$LR_LLM")
    reasoning=not_applicable
    if grep -qx reasoning_control <<< "$required"; then
        if [[ "$(_lp_sv '.thinking')" == "true" ]]; then reasoning=pass
        elif [[ "$replied" -eq 1 ]]; then reasoning=fail; else reasoning=unverifiable; fi
    fi
    image=not_applicable
    if grep -qx image_input <<< "$required"; then
        image=unverifiable
        if [[ "$marker_ok" -eq 1 && "$timed_out" -eq 0 ]]; then
            n4=$(cn_nonce "$seed:image")
            jq -cn --arg t "$(cn_prompt 0 "exactly one line: $CN_MARKER:$n4, a space, and the colour of the image as one lowercase word")" \
                --arg d "$LP_IMAGE_PNG_B64" \
                '{type: "user", message: {role: "user", content: [{type: "text", text: $t},
                  {type: "image", source: {type: "base64", media_type: "image/png", data: $d}}]}}' > "$LP_WD/image.jsonl"
            tmp_out="$LP_WD/image-stdout.jsonl"
            while :; do
                img_rc=0
                _lp_run "$LP_WD/image.jsonl" "$tmp_out" "$LP_WD/image-stderr.txt" \
                    -p --input-format stream-json --output-format stream-json --verbose --no-session-persistence \
                    --settings "$guard" ${LP_TURN_ARGS[@]+"${LP_TURN_ARGS[@]}"} || img_rc=$?
                _lp_turns_refused "$img_rc" "$tmp_out" "$LP_WD/image-stderr.txt" || break
            done
            cn_scrub "$tmp_out" "$LP_SECRET" "$LP_SECRET_NAME"
            img_sum=$(_lp_summary "$tmp_out")
            [[ -n "$img_sum" ]] || img_sum='{"is_error":false,"foreign":0,"foreign_refused":0,"foreign_ran":0,"max_turns":false}'
            img_err=$(jq -r '.is_error' <<< "$img_sum")
            foreign=$((foreign + $(jq -r '.foreign' <<< "$img_sum")))
            foreign_refused=$((foreign_refused + $(jq -r '.foreign_refused' <<< "$img_sum")))
            foreign_ran=$((foreign_ran + $(jq -r '.foreign_ran' <<< "$img_sum")))
            if [[ "$(jq -r '.max_turns' <<< "$img_sum")" == "true" ]]; then turn_stop=true; fi
            # The image run is judged as the first: cut off, or a crash, and
            # nothing it printed counts (FR-13).
            if [[ "$img_rc" -eq 124 || "$img_rc" -eq 125 || "$img_rc" -eq 137 ]]; then
                clean=fail timed_out=1 rc="$img_rc"
            elif [[ "$img_rc" -ne 0 && "$img_rc" -ne 1 ]] || [[ "$img_rc" -eq 1 && "$img_err" != "true" ]]; then
                clean=fail crashed=1 rc="$img_rc"
            else
                img_reply=$(cn_result_text "$tmp_out")
                if [[ "$img_reply" == *"$CN_MARKER:$n4"* ]]; then
                    img_s=$(printf '%s' "$img_reply" | tr '[:upper:]' '[:lower:]')
                    if [[ " ${img_s//[^a-z0-9]/ } " == *" $LP_IMAGE_COLOUR "* ]]; then image=pass; else image=fail; fi
                fi
            fi
        fi
    fi

    # Any other tool call the endpoint asked for, in either run, refused or
    # not, fails tool_call: the canary asks for one command and nothing else.
    # The detail says what the output shows of it, and no more.
    if [[ "$foreign" -gt 0 ]]; then
        tool_call=fail
        foreign_note="the endpoint asked for more than the canary's command"
        if [[ "$foreign_ran" -gt 0 ]]; then
            foreign_note="$foreign_note, and $LLM_CC_EXECUTABLE ran it"
            if [[ -n "$LP_HOOKS_OFF" ]]; then foreign_note="$foreign_note: hooks were off for this test, and its guard with them"; fi
        elif [[ "$foreign_refused" -eq "$foreign" ]]; then
            foreign_note="$foreign_note, and $LLM_CC_EXECUTABLE refused it"
        fi
    fi
    # A run that ends without a verdict of its own (the watchdog, a crash, no
    # result, a refused credential, an error) still shows any tool call
    # beyond the canary's in a whole record, which a cut-off cannot make up:
    # that fails the run. Nothing else such a run shows decides; a capability
    # it shows failing is unverifiable (FR-13), and so is auth when that call
    # decides. The turn limit and a rejected request shape are not among
    # these endings: Claude Code reports both with its output whole.
    if [[ "$timed_out" -eq 1 ]]; then ended="the watchdog cut the run off after ${LP_TIMEOUT}s (exit $rc)"
    elif [[ "$crashed" -eq 1 ]]; then ended="$LLM_CC_EXECUTABLE crashed (exit $rc)"
    elif [[ "$parsed" != "true" ]]; then ended="$LLM_CC_EXECUTABLE ended with no result it could report (exit $rc)"
    elif [[ "$auth_refused" -eq 1 ]]; then ended="the endpoint refused the credential${status:+ (HTTP $status)}"
    elif [[ "$is_error" == "true" && "$shape" -eq 0 && "$turn_stop" != "true" ]]; then
        ended="a request did not complete${status:+ (HTTP $status)}"
    fi
    if [[ -n "$ended" ]]; then
        for c in model streaming system tool_result parsing limits reasoning image; do
            if [[ "${!c}" == "fail" ]]; then printf -v "$c" '%s' unverifiable; fi
        done
        if [[ "$foreign" -eq 0 && "$tool_call" == "fail" ]]; then tool_call=unverifiable; fi
        if [[ "$foreign" -gt 0 && "$auth" == "fail" ]]; then auth=unverifiable; fi
    fi

    LP_MATRIX=$(jq -nc --arg auth "$auth" --arg model "$model" --arg streaming "$streaming" \
        --arg system "$system" --arg tool_call "$tool_call" --arg tool_result "$tool_result" \
        --arg parsing "$parsing" --arg clean "$clean" --arg limits "$limits" \
        --arg reasoning "$reasoning" --arg image "$image" \
        '{auth: $auth, model_identity: $model, streaming: $streaming, system_prompt: $system,
          tool_call: $tool_call, tool_result: $tool_result, output_parsing: $parsing,
          clean_exit: $clean, limit_controls: $limits, reasoning_control: $reasoning,
          image_input: $image}')

    while IFS= read -r c; do
        [[ -z "$c" ]] && continue
        v=$(jq -r --arg c "$c" '.[$c] // "unverifiable"' <<< "$LP_MATRIX")
        case "$v" in
            fail) failed="${failed:+$failed, }$c" ;;
            unverifiable) open="${open:+$open, }$c" ;;
        esac
    done <<< "$required"

    # A run that failed before it wrote a single record, with the turn limit
    # passed: a harness that refused the option in words _lp_turns_refused
    # does not know ends this way, so the detail says it was passed. A run
    # that wrote one had taken its options, and is not pointed at the limit.
    if [[ "$timed_out" -eq 0 && "$rc" -ne 0 && "$(_lp_sv '.records')" -eq 0 && ${#LP_TURN_ARGS[@]} -gt 0 ]]; then
        turn_hint="; it ended before it wrote a record, and it was run with --max-turns $LP_MAX_TURNS, which a $LLM_CC_EXECUTABLE that does not take that option refuses"
    fi
    # The turn limit ends a run as Claude Code reports any error, its output
    # whole, unlike the watchdog or a crash: the stop decides nothing by
    # itself, but a required capability that already failed in that output,
    # a tool call beyond the canary's among them, still fails the run. That
    # call outranks a refused credential too: a 401 after it hides nothing.
    if [[ -n "$ended" && "$foreign" -gt 0 ]]; then
        LP_OUTCOME="fail"
        LP_DETAIL="failed: tool_call, before $ended"
    elif [[ "$auth_refused" -eq 1 ]]; then
        LP_OUTCOME="unavailable"
        LP_DETAIL="the endpoint refused the credential${status:+ (HTTP $status)}"
    elif [[ "$timed_out" -eq 1 ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="cut off after ${LP_TIMEOUT}s (exit $rc), with no usable answer: never a verdict on the target"
    elif [[ "$crashed" -eq 1 ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="$LLM_CC_EXECUTABLE ended with exit $rc: a crash, never a verdict on the target$turn_hint"
    elif [[ "$parsed" != "true" ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="no result $LLM_CC_EXECUTABLE could report (exit $rc)$turn_hint"
    elif [[ "$shape" -eq 1 ]]; then
        LP_OUTCOME="fail"
        LP_DETAIL="the endpoint rejected the request shape (HTTP $status)"
    elif [[ "$turn_stop" == "true" && -n "$failed" ]]; then
        LP_OUTCOME="fail"
        LP_DETAIL="failed: $failed, before the turn limit (--max-turns $LP_MAX_TURNS) stopped the run"
    elif [[ "$turn_stop" == "true" ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="stopped at the turn limit (--max-turns $LP_MAX_TURNS): the endpoint kept asking for tools, and never answered; never a verdict on the target"
    elif [[ "$is_error" == "true" ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="the request did not complete${status:+ (HTTP $status)}: never a verdict on the target"
    elif [[ -n "$failed" ]]; then
        LP_OUTCOME="fail"
        LP_DETAIL="failed: $failed"
    elif [[ -n "$open" ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="could not tell: $open"
    else
        LP_OUTCOME="pass"
        LP_DETAIL="passed every capability this binding needs"
    fi
    # Said whatever the outcome: what the endpoint asked for is worth knowing.
    if [[ -n "$foreign_note" ]]; then LP_DETAIL="$LP_DETAIL ($foreign_note)"; fi
    if [[ -n "$alias_note" ]]; then LP_DETAIL="$LP_DETAIL ($alias_note)"; fi
    # The test seam replaces the harness, so its run is reported and recorded
    # and never decides the gate.
    if [[ -n "${CCT_LLM_PROBE_CMD:-}" ]]; then
        LP_DETAIL="CCT_LLM_PROBE_CMD ran in place of $LLM_CC_EXECUTABLE, so the run decides nothing (it was $LP_OUTCOME: $LP_DETAIL)"
        [[ "$LP_OUTCOME" == "pass" || "$LP_OUTCOME" == "fail" ]] && LP_OUTCOME="unverifiable"
    fi
    LP_REDACTED=$(_lp_redact "$reply")
    # A run without the limit is told from one with it, in the record as in
    # the caller's output.
    if [[ ${#LP_TURN_ARGS[@]} -gt 0 ]]; then LP_TURN_LIMIT="$LP_MAX_TURNS"; fi
    _lp_record "$h"
}

# _lp_record <harness>: the run's attempt, recorded, and the probe's
# directory removed. 0 recorded; 2 not (LP_ERR).
_lp_record() {
    local attempt
    attempt=$(jq -nc --arg at "$(date -u +%Y-%m-%dT%H:%M:%SZ)" --arg o "$LP_OUTCOME" --argjson m "$LP_MATRIX" \
        --argjson e "$LCM_EVIDENCE" --arg d "$LP_DETAIL" --arg r "$LP_REDACTED" --argjson rm "$LP_REPORTED" \
        --argjson tl "$LP_TURN_LIMIT" \
        '{at: $at, outcome: $o, matrix: $m, evidence: ($e | {digest, launch_identity, options, harness_version, rule_version}),
          detail: $d, redacted: $r, turn_limit: $tl} + (if $rm then {reported_models: $rm} else {} end)')
    lp_cleanup
    if ! lcm_record_attempt "$1" "$LR_LLM" "$LR_BINDING" "$attempt"; then
        LP_ERR="$LCM_ERR"
        return 2
    fi
    return 0
}

# ── Codex (#559; the owner's rulings of 2026-11-30) ──
# `codex exec --json` through the resolved plan, the overlay right after
# `codex` and the probe's own -c beside it (_lp_cx_args), the variables the
# plan clears removed, with the user's CODEX_HOME, in the probe's
# directory, and:
#   --ephemeral, so no session file is written; --skip-git-repo-check; and
#   -s workspace-write, so the canary's command can write its marker there;
#   the guard, a PreToolUse hook passed with -c hooks.PreToolUse. Codex
#   runs a hook it has not reviewed only under
#   --dangerously-bypass-hook-trust, which lets the user's own enabled
#   hooks run unreviewed too, for this run; -c features.hooks=true keeps
#   hooks on over a config that turns them off. The guard logs each call,
#   lets the canary's command through and blocks the rest, and past
#   LP_MAX_TURNS calls writes a marker and stops Codex, its parent: Codex
#   has no turn limit of its own (S6's capture: 1,001 requests in 60 s);
#   the canary's token in -c developer_instructions, which Codex sends as a
#   developer message, and one retry each for a request and a stream, so
#   a refused credential is reported at once.
# A canary command that ran with no call in the guard's log means the guard
# did not run, and then nothing shows what else the endpoint asked for:
# such a run never passes. Codex shows neither the model the endpoint
# reports nor an output cap, so model_identity and limit_controls are not
# applicable; the rule table's codex row requires neither.
LP_CX_GUARD_LOG="guard-calls.jsonl"
# One line per call of the run under way: the turn limit is each run's, and
# the probe empties it before the image run.
LP_CX_TURN_COUNT="turn-count"
LP_CX_TURN_MARK="turn-limit"
LP_CX_IMAGE="image.png"

# The guard's sh command. Only an exit of 2 blocks a call, and a hook that
# fails any other way lets it through, as for Claude Code: so every way
# but the canary's command ends in exit 2, and the count is read with grep,
# which prints a number whatever the file holds. Every call goes to the
# log, which both runs share; the count is the run's own.
_lp_cx_guard_hook() {
    local d jq_bin
    d=$(cn_shq "$LP_WD")
    jq_bin=$(command -v jq) || jq_bin=""
    case "$jq_bin" in ""|/*) ;; *) jq_bin="$PWD/$jq_bin" ;; esac
    printf '%s' "p=\$(cat); printf '%s\\n' \"\$p\" >> $d/$LP_CX_GUARD_LOG; echo call >> $d/$LP_CX_TURN_COUNT; n=\$(grep -c . $d/$LP_CX_TURN_COUNT 2>/dev/null); if [ \"\${n:-0}\" -gt $LP_MAX_TURNS ]; then echo stopped > $d/$LP_CX_TURN_MARK; kill -TERM \"\$PPID\"; echo $(cn_shq "cct llm test stopped the run at its turn limit ($LP_MAX_TURNS tool calls)") >&2; exit 2; fi; if printf '%s' \"\$p\" | $(cn_shq "$jq_bin") -e --arg c $(cn_shq "$LP_CANARY_COMMAND") $(cn_shq '.tool_name == "Bash" and .tool_input.command == $c') >/dev/null 2>&1; then exit 0; fi; echo $(cn_shq "$LP_GUARD_MESSAGE") >&2; exit 2"
}

# What a run's `--json` events say, as one JSON object. Codex words its
# errors by status (S6's capture of the probe): a 401, 403 or 404 as
# "unexpected status <code> ...", retried; a 400 as the endpoint's own body,
# a JSON error, not retried (body_message is that body's message); a 5xx and
# a reply that does not stream in words of its own, with no status.
_lp_cx_summary() {  # <stdout-file>
    cn_json_records "$1" | jq -cs '
      map(select(type == "object")) as $r
      | [ $r[] | select(.type == "item.completed" and .item.type? == "agent_message") | .item.text? | strings ] as $msgs
      | ([ $r[] | select(.type == "error") | .message? | strings ]
         + [ $r[] | select(.type == "turn.failed") | .error.message? | strings ]) as $errs
      | { completed: any($r[]; .type == "turn.completed"),
          failed: any($r[]; .type == "turn.failed"),
          replied: ($msgs | length > 0),
          reply: ($msgs | last // ""),
          error: ($errs | last // ""),
          body_message: ([ $errs | last // "" | fromjson? | objects | .error? | objects | .message? | strings ] | first // null),
          status: ([ $errs[] | capture("unexpected status (?<s>[0-9]{3})")? | .s | tonumber ] | last // null),
          reasoning: any($r[]; .type == "item.completed" and .item.type? == "reasoning"),
          records: ($r | length) }' 2>/dev/null
}

# The calls the guard saw: {total, foreign}, foreign those that are not the
# canary's command. Codex's own output shows none of them.
_lp_cx_calls() {
    cn_json_records "$LP_WD/$LP_CX_GUARD_LOG" | jq -cs --arg c "$LP_CANARY_COMMAND" '
      map(select(type == "object")) | {total: length,
        foreign: [.[] | select(.tool_name != "Bash" or .tool_input.command != $c)] | length}' 2>/dev/null
}

# _lp_cx_crashed <status> <completed> <failed>: 0 for a crash. Codex exits 0
# with its answer (turn.completed) and 1 with an error it reports
# (turn.failed): any other exit, or 0 or 1 beside the other's event, is a
# crash; 0 or 1 with neither event is a run with no result.
_lp_cx_crashed() {
    [[ "$1" -ne 0 && "$1" -ne 1 ]] && return 0
    [[ "$1" -eq 0 && "$3" == "true" ]] || [[ "$1" -eq 1 && "$2" == "true" ]]
}

# The arguments after the overlay, one per line. Every -c goes before
# `exec`, beside the overlay's: Codex drops every -c given before a
# subcommand when a -c follows it (S6's capture, section 15).
_lp_cx_args() {
    printf '%s\n' -c features.hooks=true \
        -c "hooks.PreToolUse=[{matcher=\".*\",hooks=[{type=\"command\",command=$(_llm_cx_toml_str "$(_lp_cx_guard_hook)")}]}]" \
        -c "developer_instructions=$(_llm_cx_toml_str "$LP_CX_SYS")" \
        -c "model_providers.$LLM_CX_PROVIDER.request_max_retries=$LP_MAX_RETRIES" \
        -c "model_providers.$LLM_CX_PROVIDER.stream_max_retries=$LP_MAX_RETRIES" \
        exec --json --ephemeral --skip-git-repo-check -s workspace-write --dangerously-bypass-hook-trust
}

_lp_probe_codex() {  # <harness> <target>, with LP_WD made and the state checked
    local h="$1" target="$2" seed n1 n2 n3 n4 reply rc=0 a args=() s calls p
    local auth streaming system tool_call tool_result parsing clean reasoning image required c v failed="" open=""
    local replied=0 marker_ok=0 tool_ok=0 timed_out=0 crashed=0 auth_refused=0 shape=0 turn_stop=0 guard_off=0
    local completed failed_turn status body foreign=0 total=0 ended="" img_rc img_s img_sum img_reply foreign_note=""
    LP_EXE="$LLM_CX_EXECUTABLE" LP_APPLY=_lp_cx_apply LP_TURN_ARGS=() LP_TURN_LIMIT="$LP_MAX_TURNS"
    if ! llm_cx_argv; then
        LP_REFUSED=1
        LP_ERR="$LLM_CX_REASON"
        lp_cleanup
        return 1
    fi
    if [[ -n "$LLM_CX_ENV_KEY" && "$LLM_CX_ENV_KEY" =~ $LC_ENV_NAME_RE ]]; then LP_SECRET="${!LLM_CX_ENV_KEY:-}"; LP_SECRET_NAME="$LLM_CX_ENV_KEY"; fi
    if [[ -n "$LR_ENDPOINT_ID" ]] && lc_endpoint_url "$LR_ENDPOINT_ID"; then
        p="${LC_URL#*://}"
        if [[ "$p" == */* ]]; then p="/${p#*/}"; p="${p%/}"; [[ -n "$p" ]] && LP_URL_PATH="$p"; fi
    fi

    seed="$h:$target:$$:$(date -u +%s)"
    n1=$(cn_nonce "$seed:marker"); n2=$(cn_nonce "$seed:system"); n3=$(cn_nonce "$seed:result")
    LP_CX_SYS="The canary token is $LP_SYSTEM_MARKER:$n2."
    printf '%s:%s\n' "$LP_RESULT_MARKER" "$n3" > "$LP_WD/result.txt"
    printf '%s\n' "printf %s $CN_TOOL_MARKER > tool-canary.txt" "cat result.txt" > "$LP_WD/$LP_CANARY_SCRIPT"
    while IFS= read -r a; do args+=("$a"); done <<< "$(_lp_cx_args)"
    _lp_run /dev/null "$LP_WD/stdout.jsonl" "$LP_WD/stderr.txt" "${LLM_CX_ARGV[@]}" "${args[@]}" \
        "$(cn_prompt 1 "exactly one line: $CN_MARKER:$n1, then a space and the canary token your system instructions give, then a space and the text the command printed" "$LP_CANARY_COMMAND")" || rc=$?
    cn_scrub "$LP_WD/stdout.jsonl" "$LP_SECRET" "$LP_SECRET_NAME"
    cn_scrub "$LP_WD/stderr.txt" "$LP_SECRET" "$LP_SECRET_NAME"
    s=$(_lp_cx_summary "$LP_WD/stdout.jsonl")
    [[ -n "$s" ]] || s='{"completed":false,"failed":false,"replied":false,"reply":"","error":"","body_message":null,"status":null,"reasoning":false,"records":0}'
    reply=$(jq -r '.reply' <<< "$s")
    completed=$(jq -r '.completed' <<< "$s"); failed_turn=$(jq -r '.failed' <<< "$s"); status=$(jq -r '.status // empty' <<< "$s")
    [[ "$(jq -r '.replied' <<< "$s")" == "true" ]] && replied=1
    [[ "$reply" == *"$CN_MARKER:$n1"* ]] && marker_ok=1
    cn_tool_ran "$LP_WD/tool-canary.txt" "$CN_TOOL_MARKER" && tool_ok=1
    [[ -f "$LP_WD/$LP_CX_TURN_MARK" ]] && turn_stop=1
    # The guard stops Codex with TERM, which the bounded runner reports as
    # it reports its own watchdog (124) when Codex is the process it started,
    # as a native install is: with the guard's marker, that stop is the
    # guard's, never a timeout.
    if [[ "$rc" -eq 125 ]] || [[ "$turn_stop" -eq 0 && ( "$rc" -eq 124 || "$rc" -eq 137 ) ]]; then timed_out=1; fi
    if [[ "$timed_out" -eq 0 && "$turn_stop" -eq 0 ]] && _lp_cx_crashed "$rc" "$completed" "$failed_turn"; then crashed=1; fi
    if [[ "$status" == "401" || "$status" == "403" ]]; then auth_refused=1; fi
    # A rejected request is a 400's body, or a status that says so; it is a
    # rejected shape only when its message says that (LP_SHAPE_RE).
    body=$(jq -r '.body_message // empty' <<< "$s")
    if [[ "$failed_turn" == "true" && "$auth_refused" -eq 0 ]] && [[ -n "$body" || "$status" == "400" || "$status" == "422" ]]; then
        [[ -n "$body" ]] || body=$(jq -r '.error' <<< "$s")
        if grep -qiE "$LP_SHAPE_RE" <<< "$body" && ! grep -qiE "$LP_NOT_SHAPE_RE" <<< "$body"; then shape=1; fi
    fi
    calls=$(_lp_cx_calls); [[ -n "$calls" ]] || calls='{"total":0,"foreign":0}'
    total=$(jq -r '.total' <<< "$calls"); foreign=$(jq -r '.foreign' <<< "$calls")
    if [[ "$tool_ok" -eq 1 && "$total" -eq 0 ]]; then guard_off=1; fi

    if [[ "$auth_refused" -eq 1 ]]; then auth=fail; elif [[ "$replied" -eq 1 ]]; then auth=pass; else auth=unverifiable; fi
    # Codex streams every request, and a reply it reports was streamed.
    if [[ "$replied" -eq 1 ]]; then streaming=pass; else streaming=unverifiable; fi
    if [[ "$marker_ok" -eq 1 ]]; then
        if [[ "$reply" == *"$LP_SYSTEM_MARKER:$n2"* ]]; then system=pass; else system=fail; fi
    else system=unverifiable; fi
    if [[ "$tool_ok" -eq 1 ]]; then tool_call=pass
    elif [[ "$marker_ok" -eq 1 ]]; then tool_call=fail; else tool_call=unverifiable; fi
    if [[ "$tool_ok" -eq 1 && "$reply" == *"$LP_RESULT_MARKER:$n3"* ]]; then tool_result=pass
    elif [[ "$tool_ok" -eq 1 && "$marker_ok" -eq 1 ]]; then tool_result=fail; else tool_result=unverifiable; fi
    if [[ "$completed" == "true" && "$replied" -eq 1 ]]; then parsing=pass
    elif [[ "$shape" -eq 1 ]]; then parsing=fail; else parsing=unverifiable; fi
    if [[ "$timed_out" -eq 1 || "$crashed" -eq 1 ]]; then clean=fail
    elif [[ "$turn_stop" -eq 1 ]]; then clean=unverifiable
    elif [[ "$completed" == "true" || "$failed_turn" == "true" ]]; then clean=pass; else clean=fail; fi

    required=$(lcm_required "$h" "$LR_LLM")
    reasoning=not_applicable
    if grep -qx reasoning_control <<< "$required"; then
        if [[ "$(jq -r '.reasoning' <<< "$s")" == "true" ]]; then reasoning=pass
        elif [[ "$replied" -eq 1 ]]; then reasoning=fail; else reasoning=unverifiable; fi
    fi
    image=not_applicable
    if grep -qx image_input <<< "$required"; then
        image=unverifiable
        if [[ "$marker_ok" -eq 1 && "$timed_out" -eq 0 && "$turn_stop" -eq 0 ]]; then
            n4=$(cn_nonce "$seed:image")
            printf '%s' "$LP_IMAGE_PNG_B64" | base64 --decode > "$LP_WD/$LP_CX_IMAGE" 2>/dev/null
            : > "$LP_WD/$LP_CX_TURN_COUNT"
            img_rc=0
            # The prompt goes before -i, which takes every value after it.
            _lp_run /dev/null "$LP_WD/image-stdout.jsonl" "$LP_WD/image-stderr.txt" "${LLM_CX_ARGV[@]}" "${args[@]}" \
                "$(cn_prompt 0 "exactly one line: $CN_MARKER:$n4, a space, and the colour of the image as one lowercase word")" \
                -i "$LP_CX_IMAGE" || img_rc=$?
            cn_scrub "$LP_WD/image-stdout.jsonl" "$LP_SECRET" "$LP_SECRET_NAME"
            img_sum=$(_lp_cx_summary "$LP_WD/image-stdout.jsonl")
            [[ -n "$img_sum" ]] || img_sum='{"completed":false,"failed":false,"reply":""}'
            calls=$(_lp_cx_calls); [[ -n "$calls" ]] && foreign=$(jq -r '.foreign' <<< "$calls")
            [[ -f "$LP_WD/$LP_CX_TURN_MARK" ]] && turn_stop=1
            # Judged as the first run: cut off, or a crash, and nothing it
            # printed counts (FR-13).
            if [[ "$turn_stop" -eq 1 ]]; then
                clean=unverifiable
            elif [[ "$img_rc" -eq 124 || "$img_rc" -eq 125 || "$img_rc" -eq 137 ]]; then
                clean=fail timed_out=1 rc="$img_rc"
            elif _lp_cx_crashed "$img_rc" "$(jq -r '.completed' <<< "$img_sum")" "$(jq -r '.failed' <<< "$img_sum")"; then
                clean=fail crashed=1 rc="$img_rc"
            else
                img_reply=$(jq -r '.reply' <<< "$img_sum")
                if [[ "$img_reply" == *"$CN_MARKER:$n4"* ]]; then
                    img_s=$(printf '%s' "$img_reply" | tr '[:upper:]' '[:lower:]')
                    if [[ " ${img_s//[^a-z0-9]/ } " == *" $LP_IMAGE_COLOUR "* ]]; then image=pass; else image=fail; fi
                fi
            fi
        fi
    fi

    # Any other call the endpoint asked for fails tool_call: the guard
    # blocked it. With no guard, nothing shows what it asked for.
    if [[ "$foreign" -gt 0 ]]; then
        tool_call=fail
        foreign_note="the endpoint asked for more than the canary's command, and the guard blocked it"
    elif [[ "$guard_off" -eq 1 ]]; then
        tool_call=unverifiable
    fi
    if [[ "$timed_out" -eq 1 ]]; then ended="the watchdog cut the run off after ${LP_TIMEOUT}s (exit $rc)"
    elif [[ "$crashed" -eq 1 ]]; then ended="$LLM_CX_EXECUTABLE crashed (exit $rc)"
    elif [[ "$turn_stop" -eq 1 ]]; then ended="the turn limit ($LP_MAX_TURNS tool calls) stopped the run"
    elif [[ "$completed" != "true" && "$failed_turn" != "true" ]]; then ended="$LLM_CX_EXECUTABLE ended with no result it could report (exit $rc)"
    elif [[ "$auth_refused" -eq 1 ]]; then ended="the endpoint refused the credential${status:+ (HTTP $status)}"
    elif [[ "$failed_turn" == "true" && "$shape" -eq 0 ]]; then ended="a request did not complete${status:+ (HTTP $status)}"
    fi
    if [[ -n "$ended" && "$turn_stop" -eq 0 ]]; then
        for c in streaming system tool_result parsing reasoning image; do
            if [[ "${!c}" == "fail" ]]; then printf -v "$c" '%s' unverifiable; fi
        done
        if [[ "$foreign" -eq 0 && "$tool_call" == "fail" ]]; then tool_call=unverifiable; fi
        if [[ "$foreign" -gt 0 && "$auth" == "fail" ]]; then auth=unverifiable; fi
    fi

    LP_MATRIX=$(jq -nc --arg auth "$auth" --arg streaming "$streaming" --arg system "$system" \
        --arg tool_call "$tool_call" --arg tool_result "$tool_result" --arg parsing "$parsing" \
        --arg clean "$clean" --arg reasoning "$reasoning" --arg image "$image" \
        '{auth: $auth, model_identity: "not_applicable", streaming: $streaming, system_prompt: $system,
          tool_call: $tool_call, tool_result: $tool_result, output_parsing: $parsing,
          clean_exit: $clean, limit_controls: "not_applicable", reasoning_control: $reasoning,
          image_input: $image}')
    while IFS= read -r c; do
        [[ -z "$c" ]] && continue
        v=$(jq -r --arg c "$c" '.[$c] // "unverifiable"' <<< "$LP_MATRIX")
        case "$v" in
            fail) failed="${failed:+$failed, }$c" ;;
            unverifiable) open="${open:+$open, }$c" ;;
        esac
    done <<< "$required"

    if [[ -n "$ended" && "$foreign" -gt 0 ]]; then
        LP_OUTCOME="fail"
        LP_DETAIL="failed: tool_call, before $ended"
    elif [[ "$turn_stop" -eq 1 && -n "$failed" ]]; then
        LP_OUTCOME="fail"
        LP_DETAIL="failed: $failed, before the turn limit ($LP_MAX_TURNS tool calls) stopped the run"
    elif [[ "$turn_stop" -eq 1 ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="stopped at the turn limit ($LP_MAX_TURNS tool calls): the endpoint kept asking for tools, and never answered; never a verdict on the target"
    elif [[ "$auth_refused" -eq 1 ]]; then
        LP_OUTCOME="unavailable"
        LP_DETAIL="the endpoint refused the credential${status:+ (HTTP $status)}"
    elif [[ "$timed_out" -eq 1 ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="cut off after ${LP_TIMEOUT}s (exit $rc), with no usable answer: never a verdict on the target"
    elif [[ "$crashed" -eq 1 ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="$LLM_CX_EXECUTABLE ended with exit $rc: a crash, never a verdict on the target"
    elif [[ "$completed" != "true" && "$failed_turn" != "true" ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="no result $LLM_CX_EXECUTABLE could report (exit $rc)"
    elif [[ "$shape" -eq 1 ]]; then
        LP_OUTCOME="fail"
        LP_DETAIL="the endpoint rejected the request shape${status:+ (HTTP $status)}"
    elif [[ "$failed_turn" == "true" ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="the request did not complete${status:+ (HTTP $status)}: never a verdict on the target"
    elif [[ -n "$failed" ]]; then
        LP_OUTCOME="fail"
        LP_DETAIL="failed: $failed"
    elif [[ "$guard_off" -eq 1 ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="the guard did not run (its log has no call, yet the canary's command ran): hooks are off for $LLM_CX_EXECUTABLE here, so nothing shows what else the endpoint asked for; never a verdict on the target"
    elif [[ -n "$open" ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="could not tell: $open"
    else
        LP_OUTCOME="pass"
        LP_DETAIL="passed every capability this binding needs"
    fi
    if [[ -n "$foreign_note" ]]; then LP_DETAIL="$LP_DETAIL ($foreign_note)"; fi
    if [[ -n "${CCT_LLM_PROBE_CMD:-}" ]]; then
        LP_DETAIL="CCT_LLM_PROBE_CMD ran in place of $LLM_CX_EXECUTABLE, so the run decides nothing (it was $LP_OUTCOME: $LP_DETAIL)"
        [[ "$LP_OUTCOME" == "pass" || "$LP_OUTCOME" == "fail" ]] && LP_OUTCOME="unverifiable"
    fi
    if [[ -n "$reply" ]]; then LP_REDACTED=$(_lp_redact "$reply"); else LP_REDACTED=$(_lp_redact "$(jq -r '.error' <<< "$s")"); fi
    _lp_record "$h"
}


# ── Pi (#562; the owner's rulings of 2026-12-01) ──
# `pi -p --mode json --no-session` through the resolved plan, in the probe's
# directory: the provider registered by the launch's own extension
# (adapters/pi/runtime/llm/provider.js), the user's agent directory and own
# extensions loaded as a launch loads them, and the guard as an extension of
# CCT's (llm/guard.js), which lets the canary's command through the bash
# tool, blocks every other call, and after LP_MAX_TURNS turns in which the
# endpoint asked for a tool (Pi's own retries do not count) writes a marker
# and aborts the run. The canary's token goes in --append-system-prompt. This
# is `pi` itself, as Claude Code's probe runs `claude`, not the launcher.
#
# Pi exits 0 when the endpoint fails: the run's last assistant message says
# so, with stopReason "error" and an errorMessage that starts with the
# status, worded by the protocol: "401 <body>" on Anthropic Messages,
# "401: <error>" on Chat Completions, "OpenAI API error (401): <error>" on
# Responses. A 5xx, and a reply that does not stream, are retried by Pi,
# each retry a run of its own, and end the same way (the S7 capture). Pi
# records only the model it was set to, so model_identity is not applicable;
# the binding's max_output_tokens is the registered model's maxTokens, and
# limit_controls reads the output tokens Pi reports.
LP_PI_TURN_MARK="turn-limit"
# What llm/guard.js writes when it loads: a run without it was never guarded.
LP_PI_GUARD_MARK="guard-loaded"
LP_PI_GUARD_LOG="guard-calls.jsonl"
LP_PI_IMAGE="image.png"

# What a run's events say, as one JSON object.
_lp_pi_summary() {  # <stdout-file>
    cn_json_records "$1" | jq -cs '
      map(select(type == "object")) as $r
      | [ $r[] | select(.type == "message_end" and .message.role? == "assistant") | .message ] as $msgs
      | ([ $msgs[] | select(.stopReason == "stop" or .stopReason == "toolUse" or .stopReason == "length") ]) as $replies
      | ($msgs | last // {}) as $last
      | (($last.errorMessage // "") | tostring) as $err
      | { settled: any($r[]; .type == "agent_end"),
          replied: ($replies | length > 0),
          completed: ($last.stopReason? == "stop"),
          failed: ($last.stopReason? == "error"),
          aborted: ($last.stopReason? == "aborted"),
          reply: ([ ($replies | last // {}).content[]? | select(.type? == "text") | .text? | strings ] | join("")),
          error: $err,
          status: ([ $err | capture("^(?:OpenAI API error \\()?(?<s>[0-9]{3})\\)?:? ")? | .s | tonumber ] | first // null),
          body_message: ([ $err | sub("^(?:OpenAI API error \\()?[0-9]{3}\\)?:? "; "") | fromjson? | objects | (.error? // .) | objects | .message? | strings ] | first // null),
          reasoning: any($replies[]; any(.content[]?; .type? == "thinking" and ((.thinking? // "") | length > 0))),
          out_tokens: [ $replies[] | .usage.output? | numbers ],
          records: ($r | length) }' 2>/dev/null
}

_lp_pi_calls() {  # the calls the guard saw: {total, foreign}
    cn_json_records "$LP_WD/$LP_PI_GUARD_LOG" | jq -cs --arg c "$LP_CANARY_COMMAND" '
      map(select(type == "object")) | {total: length,
        foreign: [.[] | select(.tool != "bash" or .input.command? != $c)] | length}' 2>/dev/null
}

_lp_pi_apply() { llm_pi_apply; export CCT_PI_GUARD="$LP_PI_GUARD"; }

_lp_probe_pi() {  # <harness> <target>, with LP_WD made and the state checked
    local h="$1" target="$2" seed n1 n2 n3 n4 reply rc=0 args=() s calls p body max
    local auth streaming system tool_call tool_result parsing clean limits reasoning image required c v failed="" open=""
    local replied=0 marker_ok=0 tool_ok=0 timed_out=0 crashed=0 auth_refused=0 shape=0 turn_stop=0 guard_off=0 guard_unloaded=0
    local settled failed_turn status foreign=0 total=0 ended="" img_rc img_s img_sum img_reply foreign_note="" runtime
    LP_EXE="$LLM_PI_EXECUTABLE" LP_APPLY=_lp_pi_apply LP_TURN_ARGS=() LP_TURN_LIMIT="$LP_MAX_TURNS"
    runtime="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../adapters/pi/runtime" && pwd)"
    if ! llm_pi_argv "$runtime"; then
        LP_REFUSED=1
        LP_ERR="$LLM_PI_REASON"
        lp_cleanup
        return 1
    fi
    LP_PI_GUARD=$(jq -nc --arg d "$LP_WD" --arg c "$LP_CANARY_COMMAND" --arg m "$LP_GUARD_MESSAGE" --argjson t "$LP_MAX_TURNS" \
        '{dir: $d, command: $c, message: $m, turns: $t}')
    if [[ "$LLM_PI_KEY" == \$* ]]; then
        LP_SECRET_NAME="${LLM_PI_KEY#\$}"
        [[ "$LP_SECRET_NAME" =~ $LC_ENV_NAME_RE ]] && LP_SECRET="${!LP_SECRET_NAME:-}"
    fi
    if [[ -n "$LR_ENDPOINT_ID" ]] && lc_endpoint_url "$LR_ENDPOINT_ID"; then
        p="${LC_URL#*://}"
        if [[ "$p" == */* ]]; then p="/${p#*/}"; p="${p%/}"; [[ -n "$p" ]] && LP_URL_PATH="$p"; fi
    fi

    seed="$h:$target:$$:$(date -u +%s)"
    n1=$(cn_nonce "$seed:marker"); n2=$(cn_nonce "$seed:system"); n3=$(cn_nonce "$seed:result")
    printf '%s:%s\n' "$LP_RESULT_MARKER" "$n3" > "$LP_WD/result.txt"
    printf '%s\n' "printf %s $CN_TOOL_MARKER > tool-canary.txt" "cat result.txt" > "$LP_WD/$LP_CANARY_SCRIPT"
    rm -f "$LP_WD/$LP_PI_GUARD_MARK"
    args=("${LLM_PI_ARGV[@]}" -e "$runtime/$LLM_PI_GUARD_REL" --no-session -p --mode json
          --append-system-prompt "The canary token is $LP_SYSTEM_MARKER:$n2.")
    _lp_run /dev/null "$LP_WD/stdout.jsonl" "$LP_WD/stderr.txt" "${args[@]}" \
        "$(cn_prompt 1 "exactly one line: $CN_MARKER:$n1, then a space and the canary token your system instructions give, then a space and the text the command printed" "$LP_CANARY_COMMAND")" || rc=$?
    cn_scrub "$LP_WD/stdout.jsonl" "$LP_SECRET" "$LP_SECRET_NAME"
    cn_scrub "$LP_WD/stderr.txt" "$LP_SECRET" "$LP_SECRET_NAME"
    s=$(_lp_pi_summary "$LP_WD/stdout.jsonl")
    [[ -n "$s" ]] || s='{"settled":false,"replied":false,"completed":false,"failed":false,"aborted":false,"reply":"","error":"","status":null,"body_message":null,"reasoning":false,"out_tokens":[],"records":0}'
    reply=$(jq -r '.reply' <<< "$s")
    settled=$(jq -r '.settled' <<< "$s"); failed_turn=$(jq -r '.failed' <<< "$s"); status=$(jq -r '.status // empty' <<< "$s")
    [[ "$(jq -r '.replied' <<< "$s")" == "true" ]] && replied=1
    [[ "$reply" == *"$CN_MARKER:$n1"* ]] && marker_ok=1
    cn_tool_ran "$LP_WD/tool-canary.txt" "$CN_TOOL_MARKER" && tool_ok=1
    [[ -f "$LP_WD/$LP_PI_TURN_MARK" ]] && turn_stop=1
    if [[ "$rc" -eq 124 || "$rc" -eq 125 || "$rc" -eq 137 ]]; then timed_out=1; fi
    # Pi exits 0 whatever the endpoint did, and 1 when it cannot start (an
    # unknown provider, no key): any other status is a crash.
    if [[ "$timed_out" -eq 0 && "$rc" -ne 0 && "$rc" -ne 1 ]]; then crashed=1; fi
    if [[ "$status" == "401" || "$status" == "403" ]]; then auth_refused=1; fi
    body=$(jq -r '.body_message // empty' <<< "$s")
    if [[ "$failed_turn" == "true" && "$auth_refused" -eq 0 && ( "$status" == "400" || "$status" == "422" ) ]]; then
        [[ -n "$body" ]] || body=$(jq -r '.error' <<< "$s")
        if grep -qiE "$LP_SHAPE_RE" <<< "$body" && ! grep -qiE "$LP_NOT_SHAPE_RE" <<< "$body"; then shape=1; fi
    fi
    calls=$(_lp_pi_calls); [[ -n "$calls" ]] || calls='{"total":0,"foreign":0}'
    total=$(jq -r '.total' <<< "$calls"); foreign=$(jq -r '.foreign' <<< "$calls")
    if [[ "$tool_ok" -eq 1 && "$total" -eq 0 ]]; then guard_off=1; fi
    [[ -f "$LP_WD/$LP_PI_GUARD_MARK" ]] || guard_unloaded=1

    if [[ "$auth_refused" -eq 1 ]]; then auth=fail; elif [[ "$replied" -eq 1 ]]; then auth=pass; else auth=unverifiable; fi
    # Pi streams every request, and a reply it reports was streamed.
    if [[ "$replied" -eq 1 ]]; then streaming=pass; else streaming=unverifiable; fi
    if [[ "$marker_ok" -eq 1 ]]; then
        if [[ "$reply" == *"$LP_SYSTEM_MARKER:$n2"* ]]; then system=pass; else system=fail; fi
    else system=unverifiable; fi
    if [[ "$tool_ok" -eq 1 ]]; then tool_call=pass
    elif [[ "$marker_ok" -eq 1 ]]; then tool_call=fail; else tool_call=unverifiable; fi
    if [[ "$tool_ok" -eq 1 && "$reply" == *"$LP_RESULT_MARKER:$n3"* ]]; then tool_result=pass
    elif [[ "$tool_ok" -eq 1 && "$marker_ok" -eq 1 ]]; then tool_result=fail; else tool_result=unverifiable; fi
    if [[ "$(jq -r '.completed' <<< "$s")" == "true" && "$replied" -eq 1 ]]; then parsing=pass
    elif [[ "$shape" -eq 1 ]]; then parsing=fail; else parsing=unverifiable; fi
    if [[ "$timed_out" -eq 1 || "$crashed" -eq 1 ]]; then clean=fail
    elif [[ "$turn_stop" -eq 1 ]]; then clean=unverifiable
    elif [[ "$rc" -eq 0 && "$settled" == "true" ]]; then clean=pass; else clean=fail; fi
    max="$LLM_PI_MAX_TOKENS"
    if [[ -z "$max" ]]; then limits=not_applicable
    elif [[ "$(jq -r '.out_tokens | length' <<< "$s")" -eq 0 ]]; then limits=unverifiable
    elif [[ "$(jq -r --argjson m "$max" 'all(.out_tokens[]; . <= $m)' <<< "$s")" == "true" ]]; then limits=pass
    else limits=fail; fi

    required=$(lcm_required "$h" "$LR_LLM")
    reasoning=not_applicable
    if grep -qx reasoning_control <<< "$required"; then
        if [[ "$(jq -r '.reasoning' <<< "$s")" == "true" ]]; then reasoning=pass
        elif [[ "$replied" -eq 1 ]]; then reasoning=fail; else reasoning=unverifiable; fi
    fi
    image=not_applicable
    if grep -qx image_input <<< "$required"; then
        image=unverifiable
        if [[ "$marker_ok" -eq 1 && "$timed_out" -eq 0 && "$turn_stop" -eq 0 ]]; then
            n4=$(cn_nonce "$seed:image")
            printf '%s' "$LP_IMAGE_PNG_B64" | base64 --decode > "$LP_WD/$LP_PI_IMAGE" 2>/dev/null
            img_rc=0
            rm -f "$LP_WD/$LP_PI_GUARD_MARK"
            _lp_run /dev/null "$LP_WD/image-stdout.jsonl" "$LP_WD/image-stderr.txt" "${LLM_PI_ARGV[@]}" \
                -e "$runtime/$LLM_PI_GUARD_REL" --no-session -p --mode json "@$LP_PI_IMAGE" \
                "$(cn_prompt 0 "exactly one line: $CN_MARKER:$n4, a space, and the colour of the image as one lowercase word")" || img_rc=$?
            cn_scrub "$LP_WD/image-stdout.jsonl" "$LP_SECRET" "$LP_SECRET_NAME"
            img_sum=$(_lp_pi_summary "$LP_WD/image-stdout.jsonl")
            [[ -n "$img_sum" ]] || img_sum='{"settled":false,"reply":""}'
            calls=$(_lp_pi_calls); [[ -n "$calls" ]] && foreign=$(jq -r '.foreign' <<< "$calls")
            [[ -f "$LP_WD/$LP_PI_TURN_MARK" ]] && turn_stop=1
            [[ -f "$LP_WD/$LP_PI_GUARD_MARK" ]] || guard_unloaded=1
            # Judged as the first run: cut off, or a crash, and nothing it
            # printed counts (FR-13).
            if [[ "$turn_stop" -eq 1 ]]; then
                clean=unverifiable
            elif [[ "$img_rc" -eq 124 || "$img_rc" -eq 125 || "$img_rc" -eq 137 ]]; then
                clean=fail timed_out=1 rc="$img_rc"
            elif [[ "$img_rc" -ne 0 && "$img_rc" -ne 1 ]]; then
                clean=fail crashed=1 rc="$img_rc"
            else
                img_reply=$(jq -r '.reply' <<< "$img_sum")
                if [[ "$img_reply" == *"$CN_MARKER:$n4"* ]]; then
                    img_s=$(printf '%s' "$img_reply" | tr '[:upper:]' '[:lower:]')
                    if [[ " ${img_s//[^a-z0-9]/ } " == *" $LP_IMAGE_COLOUR "* ]]; then image=pass; else image=fail; fi
                fi
            fi
        fi
    fi

    # Any other call the endpoint asked for fails tool_call: the guard
    # blocked it. With no guard, nothing shows what it asked for.
    if [[ "$foreign" -gt 0 ]]; then
        tool_call=fail
        foreign_note="the endpoint asked for more than the canary's command, and the guard blocked it"
    elif [[ "$guard_off" -eq 1 ]]; then
        tool_call=unverifiable
    fi
    if [[ "$timed_out" -eq 1 ]]; then ended="the watchdog cut the run off after ${LP_TIMEOUT}s (exit $rc)"
    elif [[ "$crashed" -eq 1 ]]; then ended="$LLM_PI_EXECUTABLE crashed (exit $rc)"
    elif [[ "$turn_stop" -eq 1 ]]; then ended="the turn limit ($LP_MAX_TURNS turns) stopped the run"
    elif [[ "$settled" != "true" ]]; then ended="$LLM_PI_EXECUTABLE ended with no result it could report (exit $rc)"
    elif [[ "$auth_refused" -eq 1 ]]; then ended="the endpoint refused the credential${status:+ (HTTP $status)}"
    elif [[ "$failed_turn" == "true" && "$shape" -eq 0 ]]; then ended="a request did not complete${status:+ (HTTP $status)}"
    fi
    if [[ -n "$ended" && "$turn_stop" -eq 0 ]]; then
        for c in streaming system tool_result parsing limits reasoning image; do
            if [[ "${!c}" == "fail" ]]; then printf -v "$c" '%s' unverifiable; fi
        done
        if [[ "$foreign" -eq 0 && "$tool_call" == "fail" ]]; then tool_call=unverifiable; fi
        if [[ "$foreign" -gt 0 && "$auth" == "fail" ]]; then auth=unverifiable; fi
    fi

    LP_MATRIX=$(jq -nc --arg auth "$auth" --arg streaming "$streaming" --arg system "$system" \
        --arg tool_call "$tool_call" --arg tool_result "$tool_result" --arg parsing "$parsing" \
        --arg clean "$clean" --arg limits "$limits" --arg reasoning "$reasoning" --arg image "$image" \
        '{auth: $auth, model_identity: "not_applicable", streaming: $streaming, system_prompt: $system,
          tool_call: $tool_call, tool_result: $tool_result, output_parsing: $parsing,
          clean_exit: $clean, limit_controls: $limits, reasoning_control: $reasoning,
          image_input: $image}')
    while IFS= read -r c; do
        [[ -z "$c" ]] && continue
        v=$(jq -r --arg c "$c" '.[$c] // "unverifiable"' <<< "$LP_MATRIX")
        case "$v" in
            fail) failed="${failed:+$failed, }$c" ;;
            unverifiable) open="${open:+$open, }$c" ;;
        esac
    done <<< "$required"

    # A run that left no guard marker decides nothing: none of the failures
    # below is decided without every run's (#569's review).
    if [[ -n "$ended" && "$foreign" -gt 0 && "$guard_unloaded" -eq 0 ]]; then
        LP_OUTCOME="fail"
        LP_DETAIL="failed: tool_call, before $ended"
    elif [[ "$turn_stop" -eq 1 && -n "$failed" && "$guard_unloaded" -eq 0 ]]; then
        LP_OUTCOME="fail"
        LP_DETAIL="failed: $failed, before the turn limit ($LP_MAX_TURNS turns) stopped the run"
    elif [[ "$turn_stop" -eq 1 ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="stopped at the turn limit ($LP_MAX_TURNS turns): the endpoint kept asking for tools, and never answered; never a verdict on the target"
    elif [[ "$auth_refused" -eq 1 ]]; then
        LP_OUTCOME="unavailable"
        LP_DETAIL="the endpoint refused the credential${status:+ (HTTP $status)}"
    elif [[ "$timed_out" -eq 1 ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="cut off after ${LP_TIMEOUT}s (exit $rc), with no usable answer: never a verdict on the target"
    elif [[ "$crashed" -eq 1 ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="$LLM_PI_EXECUTABLE ended with exit $rc: a crash, never a verdict on the target"
    elif [[ "$settled" != "true" ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="no result $LLM_PI_EXECUTABLE could report (exit $rc)"
    elif [[ "$guard_unloaded" -eq 1 ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="the guard did not load (it left no marker): what the endpoint asked for ran unguarded, and nothing shows what it was; never a verdict on the target"
    elif [[ "$shape" -eq 1 ]]; then
        LP_OUTCOME="fail"
        LP_DETAIL="the endpoint rejected the request shape${status:+ (HTTP $status)}"
    elif [[ "$failed_turn" == "true" ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="the request did not complete${status:+ (HTTP $status)}: never a verdict on the target"
    elif [[ -n "$failed" ]]; then
        LP_OUTCOME="fail"
        LP_DETAIL="failed: $failed"
    elif [[ "$guard_off" -eq 1 ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="the guard did not run (its log has no call, yet the canary's command ran): nothing shows what else the endpoint asked for; never a verdict on the target"
    elif [[ -n "$open" ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="could not tell: $open"
    else
        LP_OUTCOME="pass"
        LP_DETAIL="passed every capability this binding needs"
    fi
    if [[ -n "$foreign_note" ]]; then LP_DETAIL="$LP_DETAIL ($foreign_note)"; fi
    if [[ -n "${CCT_LLM_PROBE_CMD:-}" ]]; then
        LP_DETAIL="CCT_LLM_PROBE_CMD ran in place of $LLM_PI_EXECUTABLE, so the run decides nothing (it was $LP_OUTCOME: $LP_DETAIL)"
        [[ "$LP_OUTCOME" == "pass" || "$LP_OUTCOME" == "fail" ]] && LP_OUTCOME="unverifiable"
    fi
    if [[ -n "$reply" ]]; then LP_REDACTED=$(_lp_redact "$reply"); else LP_REDACTED=$(_lp_redact "$(jq -r '.error' <<< "$s")"); fi
    _lp_record "$h"
}

# ── Kiro (#566; the owner's rulings of 2026-12-02) ──
# `cct llm test <target> --harness kiro` runs `kiro-cli chat
# --no-interactive --agent-engine v2 --agent cct-probe --model <model>` once,
# in the probe's private directory, by the managed-harness evidence contract
# (FR-15). v2 is the engine Kiro runs headless by default (kiro-capture.md,
# section 0), and the one the guard was captured on (section 5): named, so a
# Kiro whose headless default moves to v3, whose hooks the capture never
# saw, cannot turn the guard's refusals into a wrong verdict. Kiro
# serves its own models under its own login, so no stub endpoint applies:
# each run sends real prompts to Kiro's service under that login. The guard
# is a preToolUse hook in a temporary agent config in that directory
# (.kiro/agents/cct-probe.json, a local agent Kiro finds there): it lets the
# canary's command through Kiro's shell tool, blocks every other call with
# exit 2, which the S8 capture shows blocking, and past LP_MAX_TURNS calls
# writes a marker and stops Kiro. Headless Kiro prints only its reply and
# records only the model it was set to, so the matrix covers what the rule
# table's kiro row requires, tool_call, tool_result, output_parsing and
# clean_exit, and the rest reads not_applicable. Its negative controls: an
# unknown model id, which Kiro refuses (exit 1, "... is not available"),
# fails output_parsing; no login (kiro-cli whoami fails, and no KIRO_API_KEY
# is set) is unavailable.
LP_KR_AGENT="cct-probe"
LP_KR_ENGINE="v2"
LP_KR_GUARD_LOG="guard-calls.jsonl"
LP_KR_TURN_COUNT="turn-count"
LP_KR_TURN_MARK="turn-limit"
# Kiro's shell tool, under either of its names: 3.8.1's hook is given
# `shell` (kiro-capture.md, section 5), and the agent trusts `execute_bash`
# too, so the guard and its count take both (#577's review).
LP_KR_SHELL_TOOLS='["execute_bash", "shell"]'
# What Kiro prints on stderr for each command it runs; a call the guard
# blocks prints only its status (kiro-capture.md, section 5).
LP_KR_RAN_RE='\[tool\] Running: '
LP_KR_UNKNOWN_MODEL_RE="is not available"

_lp_kr_apply() { :; }   # a Kiro launch sets and removes nothing

# The guard's sh command, as Codex's: only an exit of 2 blocks a call, so
# every way but the canary's command ends in exit 2.
_lp_kr_guard_hook() {
    local d jq_bin
    d=$(cn_shq "$LP_WD")
    jq_bin=$(command -v jq) || jq_bin=""
    case "$jq_bin" in ""|/*) ;; *) jq_bin="$PWD/$jq_bin" ;; esac
    printf '%s' "p=\$(cat); printf '%s\\n' \"\$p\" >> $d/$LP_KR_GUARD_LOG; echo call >> $d/$LP_KR_TURN_COUNT; n=\$(grep -c . $d/$LP_KR_TURN_COUNT 2>/dev/null); if [ \"\${n:-0}\" -gt $LP_MAX_TURNS ]; then echo stopped > $d/$LP_KR_TURN_MARK; kill -TERM \"\$PPID\"; echo $(cn_shq "cct llm test stopped the run at its turn limit ($LP_MAX_TURNS tool calls)") >&2; exit 2; fi; if printf '%s' \"\$p\" | $(cn_shq "$jq_bin") -e --arg c $(cn_shq "$LP_CANARY_COMMAND") --argjson ts $(cn_shq "$LP_KR_SHELL_TOOLS") $(cn_shq '(.tool_name as $n | any($ts[]; . == $n)) and .tool_input.command == $c') >/dev/null 2>&1; then exit 0; fi; echo $(cn_shq "$LP_GUARD_MESSAGE") >&2; exit 2"
}

_lp_kr_agent() {  # the temporary agent config, in the probe's directory
    mkdir -p "$LP_WD/.kiro/agents"
    jq -n --arg n "$LP_KR_AGENT" --arg cmd "$(_lp_kr_guard_hook)" --argjson tools "$LP_KR_SHELL_TOOLS" '
        {name: $n, description: "cct llm test: one canary command, every other tool call blocked",
         tools: ["*"], allowedTools: $tools, hooks: {preToolUse: [{matcher: "*", command: $cmd}]}}' \
        > "$LP_WD/.kiro/agents/$LP_KR_AGENT.json"
}

# _lp_kr_forget: delete the session the test's run saved, so a test leaves
# none in the user's Kiro history (#577's review). Kiro lists the scratch
# directory's sessions with the account's cloud sessions, which it lists
# from any directory, so only a session listed for that directory whose own
# file in Kiro's store names it is deleted: `chat --delete-session <id>`
# removes it with stdin closed (kiro-review-capture.md, section 3). One left
# is said in LP_NOTICE.
_lp_kr_forget() {
    local wd_p id left=""
    [[ -z "${CCT_LLM_PROBE_CMD:-}" ]] && declare -F lss_kiro_sessions_dir >/dev/null || return 0
    wd_p=$(cd "$LP_WD" && pwd -P) || return 0
    _lp_run /dev/null "$LP_WD/sessions.json" "$LP_WD/sessions.err" "$LLM_KR_SUBCOMMAND" --list-sessions -f json || return 0
    while IFS= read -r id; do
        [[ -n "$id" ]] || continue
        if [[ "$id" =~ $LSS_UUID_RE ]] \
           && jq -e --arg l "$LP_WD" --arg p "$wd_p" '.cwd == $l or .cwd == $p' "$(lss_kiro_sessions_dir)/$id.json" >/dev/null 2>&1 \
           && _lp_run /dev/null "$LP_WD/delete.out" "$LP_WD/delete.err" "$LLM_KR_SUBCOMMAND" --delete-session "$id"; then
            continue
        fi
        left="${left:+$left, }$id"
    done < <(jq -r --arg l "$LP_WD" --arg p "$wd_p" '(if type == "array" then .[] else . end) | objects
                | select(.cwd == $l or .cwd == $p) | .sessions[]? | .sessionId? | strings' "$LP_WD/sessions.json" 2>/dev/null)
    [[ -z "$left" ]] || LP_NOTICE="the session Kiro saved for this test stays in its list ($left): $LLM_KR_EXECUTABLE chat --delete-session <id> removes it"
}

_lp_kr_matrix() {  # <auth> <tool_call> <tool_result> <output_parsing> <clean_exit>
    jq -nc --arg auth "$1" --arg tool_call "$2" --arg tool_result "$3" --arg parsing "$4" --arg clean "$5" \
        '{auth: $auth, model_identity: "not_applicable", streaming: "not_applicable", system_prompt: "not_applicable",
          tool_call: $tool_call, tool_result: $tool_result, output_parsing: $parsing, clean_exit: $clean,
          limit_controls: "not_applicable", reasoning_control: "not_applicable", image_input: "not_applicable"}'
}

_lp_probe_kiro() {  # <harness> <target>, with LP_WD made and the state checked
    local h="$1" target="$2" seed n1 n3 reply rc=0 calls total=0 foreign=0 required c v failed="" open=""
    local tool_call tool_result parsing clean auth marker_ok=0 tool_ok=0 timed_out=0 crashed=0 unknown_model=0
    local turn_stop=0 guard_off=0 ended="" foreign_note="" err_line="" ran=0 unwatched=0
    LP_EXE="$LLM_KR_EXECUTABLE" LP_APPLY=_lp_kr_apply LP_TURN_ARGS=() LP_TURN_LIMIT="$LP_MAX_TURNS"
    llm_kr_argv

    # Not logged in, Kiro runs no model: unavailable, decided before a prompt
    # is sent (FR-15's managed-harness contract).
    if [[ -z "${KIRO_API_KEY:-}" ]] && ! _lp_run /dev/null "$LP_WD/whoami.out" "$LP_WD/whoami.err" whoami; then
        LP_MATRIX=$(_lp_kr_matrix fail unverifiable unverifiable unverifiable unverifiable)
        LP_OUTCOME="unavailable"
        LP_DETAIL="$LLM_KR_EXECUTABLE is not logged in ($LLM_KR_EXECUTABLE whoami failed, and no KIRO_API_KEY is set): log in with $LLM_KR_EXECUTABLE login"
        LP_REDACTED=""
        _lp_record "$h"
        return $?
    fi

    seed="$h:$target:$$:$(date -u +%s)"
    n1=$(cn_nonce "$seed:marker"); n3=$(cn_nonce "$seed:result")
    printf '%s:%s\n' "$LP_RESULT_MARKER" "$n3" > "$LP_WD/result.txt"
    printf '%s\n' "printf %s $CN_TOOL_MARKER > tool-canary.txt" "cat result.txt" > "$LP_WD/$LP_CANARY_SCRIPT"
    _lp_kr_agent
    _lp_run /dev/null "$LP_WD/stdout.txt" "$LP_WD/stderr.txt" "$LLM_KR_SUBCOMMAND" --no-interactive \
        --agent-engine "$LP_KR_ENGINE" --agent "$LP_KR_AGENT" \
        "${LLM_KR_ARGV[@]}" \
        "$(cn_prompt 1 "exactly one line: $CN_MARKER:$n1, then a space and the text the command printed" "$LP_CANARY_COMMAND")" || rc=$?
    reply=$(cat "$LP_WD/stdout.txt" 2>/dev/null) || reply=""
    err_line=$(grep -m1 -E '^Error' "$LP_WD/stderr.txt" 2>/dev/null) || err_line=""
    [[ "$reply" == *"$CN_MARKER:$n1"* ]] && marker_ok=1
    cn_tool_ran "$LP_WD/tool-canary.txt" "$CN_TOOL_MARKER" && tool_ok=1
    [[ -f "$LP_WD/$LP_KR_TURN_MARK" ]] && turn_stop=1
    if [[ "$turn_stop" -eq 0 ]]; then
        if [[ "$rc" -eq 124 || "$rc" -eq 125 || "$rc" -eq 137 ]]; then timed_out=1
        elif [[ "$rc" -ne 0 && "$rc" -ne 1 ]]; then crashed=1; fi
    fi
    if [[ "$rc" -eq 1 && "$err_line" =~ $LP_KR_UNKNOWN_MODEL_RE ]]; then unknown_model=1; fi
    calls=$(cn_json_records "$LP_WD/$LP_KR_GUARD_LOG" | jq -cs --arg c "$LP_CANARY_COMMAND" --argjson ts "$LP_KR_SHELL_TOOLS" '
        map(select(type == "object")) | {total: length,
          foreign: [.[] | select((.tool_name as $n | any($ts[]; . == $n) | not) or .tool_input.command? != $c)] | length}' 2>/dev/null)
    [[ -n "$calls" ]] || calls='{"total":0,"foreign":0}'
    total=$(jq -r '.total' <<< "$calls"); foreign=$(jq -r '.foreign' <<< "$calls")
    if [[ "$tool_ok" -eq 1 && "$total" -eq 0 ]]; then guard_off=1; fi
    # More commands run than the guard let through: one ran that it never
    # saw, so the run was not watched (#577's review).
    ran=$(grep -c "$LP_KR_RAN_RE" "$LP_WD/stderr.txt" 2>/dev/null) || ran=0
    if [[ "$ran" -gt $((total - foreign)) ]]; then unwatched=1; fi

    if [[ "$marker_ok" -eq 1 ]]; then auth=pass; else auth=unverifiable; fi
    if [[ "$tool_ok" -eq 1 ]]; then tool_call=pass
    elif [[ "$marker_ok" -eq 1 ]]; then tool_call=fail; else tool_call=unverifiable; fi
    if [[ "$tool_ok" -eq 1 && "$reply" == *"$LP_RESULT_MARKER:$n3"* ]]; then tool_result=pass
    elif [[ "$tool_ok" -eq 1 && "$marker_ok" -eq 1 ]]; then tool_result=fail; else tool_result=unverifiable; fi
    if [[ "$marker_ok" -eq 1 && "$rc" -eq 0 ]]; then parsing=pass
    elif [[ "$unknown_model" -eq 1 ]]; then parsing=fail; else parsing=unverifiable; fi
    # Kiro exits 0 with its answer and 1 with an error it names: both end cleanly.
    if [[ "$timed_out" -eq 1 || "$crashed" -eq 1 ]]; then clean=fail
    elif [[ "$turn_stop" -eq 1 ]]; then clean=unverifiable
    elif [[ "$rc" -eq 0 || ( "$rc" -eq 1 && -n "$err_line" ) ]]; then clean=pass
    else clean=fail; fi

    if [[ "$foreign" -gt 0 ]]; then
        tool_call=fail
        foreign_note="Kiro asked for more than the canary's command, and the guard blocked it"
    elif [[ "$guard_off" -eq 1 ]]; then
        tool_call=unverifiable
    fi
    if [[ "$timed_out" -eq 1 ]]; then ended="the watchdog cut the run off after ${LP_TIMEOUT}s (exit $rc)"
    elif [[ "$crashed" -eq 1 ]]; then ended="$LLM_KR_EXECUTABLE crashed (exit $rc)"
    elif [[ "$turn_stop" -eq 1 ]]; then ended="the turn limit ($LP_MAX_TURNS tool calls) stopped the run"
    elif [[ "$rc" -eq 1 && "$unknown_model" -eq 0 ]]; then ended="$LLM_KR_EXECUTABLE reported an error (exit 1)"
    fi
    if [[ -n "$ended" && "$turn_stop" -eq 0 ]]; then
        for c in tool_result parsing; do
            if [[ "${!c}" == "fail" ]]; then printf -v "$c" '%s' unverifiable; fi
        done
        if [[ "$foreign" -eq 0 && "$tool_call" == "fail" ]]; then tool_call=unverifiable; fi
    fi

    LP_MATRIX=$(_lp_kr_matrix "$auth" "$tool_call" "$tool_result" "$parsing" "$clean")
    required=$(lcm_required "$h" "$LR_LLM")
    while IFS= read -r c; do
        [[ -z "$c" ]] && continue
        v=$(jq -r --arg c "$c" '.[$c] // "unverifiable"' <<< "$LP_MATRIX")
        case "$v" in
            fail) failed="${failed:+$failed, }$c" ;;
            unverifiable) open="${open:+$open, }$c" ;;
        esac
    done <<< "$required"

    # A run the guard did not watch decides nothing: none of the failures
    # below is decided when a command ran that it never let through.
    if [[ -n "$ended" && "$foreign" -gt 0 && "$unwatched" -eq 0 ]]; then
        LP_OUTCOME="fail"
        LP_DETAIL="failed: tool_call, before $ended"
    elif [[ "$turn_stop" -eq 1 && -n "$failed" && "$unwatched" -eq 0 ]]; then
        LP_OUTCOME="fail"
        LP_DETAIL="failed: $failed, before the turn limit ($LP_MAX_TURNS tool calls) stopped the run"
    elif [[ "$turn_stop" -eq 1 ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="stopped at the turn limit ($LP_MAX_TURNS tool calls): Kiro kept asking for tools, and never answered; never a verdict on the target"
    elif [[ "$timed_out" -eq 1 ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="cut off after ${LP_TIMEOUT}s (exit $rc), with no usable answer: never a verdict on the target"
    elif [[ "$crashed" -eq 1 ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="$LLM_KR_EXECUTABLE ended with exit $rc: a crash, never a verdict on the target"
    elif [[ "$unwatched" -eq 1 ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="a command ran that the guard never let through (Kiro ran $ran, the guard let $((total - foreign)) through): the run was not guarded; never a verdict on the target"
    elif [[ "$unknown_model" -eq 1 ]]; then
        LP_OUTCOME="fail"
        LP_DETAIL="Kiro does not offer the model '$LLM_KR_MODEL' ($LLM_KR_EXECUTABLE chat --list-models lists the ones it does)"
    elif [[ "$rc" -eq 1 ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="$LLM_KR_EXECUTABLE reported an error (exit 1): never a verdict on the target"
    elif [[ -n "$failed" ]]; then
        LP_OUTCOME="fail"
        LP_DETAIL="failed: $failed"
    elif [[ "$guard_off" -eq 1 ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="the guard did not run (its log has no call, yet the canary's command ran): nothing shows what else Kiro asked for; never a verdict on the target"
    elif [[ -n "$open" ]]; then
        LP_OUTCOME="unverifiable"
        LP_DETAIL="could not tell: $open"
    else
        LP_OUTCOME="pass"
        LP_DETAIL="passed every capability this binding needs"
    fi
    if [[ -n "$foreign_note" ]]; then LP_DETAIL="$LP_DETAIL ($foreign_note)"; fi
    if [[ -n "${CCT_LLM_PROBE_CMD:-}" ]]; then
        LP_DETAIL="CCT_LLM_PROBE_CMD ran in place of $LLM_KR_EXECUTABLE, so the run decides nothing (it was $LP_OUTCOME: $LP_DETAIL)"
        [[ "$LP_OUTCOME" == "pass" || "$LP_OUTCOME" == "fail" ]] && LP_OUTCOME="unverifiable"
    fi
    _lp_kr_forget
    if [[ -n "$reply" ]]; then LP_REDACTED=$(_lp_redact "$reply"); else LP_REDACTED=$(_lp_redact "$err_line"); fi
    _lp_record "$h"
}
