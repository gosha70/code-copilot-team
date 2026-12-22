#!/usr/bin/env bash
# llm-sessions.sh — the stamp of a --llm session and the rules for resuming
# one (#400 FR-17, FR-18, FR-19, D9; slice S4).
#
#   STAMP    llm-sessions/<harness>/<session-id>.json under the user home,
#            written through cct-statefile.sh (private, atomic, locked)
#            before the harness runs: status "attempted", the resolved
#            target, the names the launch clears (FR-30), its three
#            digests and the evidence digest, the compatibility state and
#            rule version, the gate (none before S3), the project and the
#            times. Names only, never a value.
#   SESSION  the launcher generates the session id and passes it with
#            --session-id (D9): the harness's id is the stamp's key. Codex
#            and Kiro name their own, so their launches are stamped under
#            a launch id and matched to the session later (below).
#   PROMOTE  "established", with the effective model, only from the
#            harness's own evidence: Claude Code's transcript for that id,
#            Codex's, Pi's or Kiro's session file (below).
#   RESUME   the rules FR-18 sets for each way a session is started or
#            continued, and FR-19's for a restored target, applied before
#            anything runs.
#
# Needs llm-catalog.sh, llm-resolve.sh, llm-compat.sh and cct-statefile.sh
# loaded first. bash 3.2.

LSS_REL="llm-sessions"
LSS_SCHEMA_VERSION=1
LSS_UUID_RE='^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$'
# A Kiro session's id: a UUID on Kiro's v2 engine, sess_<uuid> on its v3
# engine (specs/llm-catalog/verification/kiro-v3-capture.md).
LSS_KIRO_ID_RE='^(sess_)?[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$'
# The gate a stamp records (#400 FR-12, FR-17, D7; S3): the state the
# launcher's gate admitted (supported, or unverified under
# --allow-unverified) and whether it was bypassed. The launcher sets both
# before it stamps; a stamp written without the gate says so.
LSS_GATE_NONE="no gate ran"
LSS_GATE_STATE=""
LSS_GATE_BYPASSED=false
LSS_GATE_TARGET=""   # <harness>:<target> whose state (LCM_*) the gate computed in this process

lss_dir() { cct_home_path "$LSS_REL/$1"; }   # <harness>
lss_exist() {  # <harness>: it has stamps, here or unmigrated in the old home (lss_read then says so)
    [[ -d "$(lss_dir "$1")" ]] || cct_home_unmigrated "$(lss_dir "$1")" >/dev/null
}
lss_path() { printf '%s/%s.json\n' "$(lss_dir "$1")" "$2"; }   # <harness> <session-id>
lss_now() { date -u +%Y-%m-%dT%H:%M:%SZ; }

# lss_new_id -> a new session id: a lower-case UUID.
lss_new_id() {
    local id=""
    if command -v uuidgen >/dev/null 2>&1; then
        id=$(uuidgen 2>/dev/null)
    elif [[ -r /proc/sys/kernel/random/uuid ]]; then
        id=$(cat /proc/sys/kernel/random/uuid)
    else
        id=$(python3 -c 'import uuid; print(uuid.uuid4())' 2>/dev/null)
    fi
    id=$(printf '%s' "$id" | tr 'A-F' 'a-f')
    [[ "$id" =~ $LSS_UUID_RE ]] || return 1
    printf '%s\n' "$id"
}

# How a launch starts its session is read by the launcher, from the
# arguments as Claude Code's option parser reads them (llm_classify_launch in
# adapters/claude-code/claude-code), into:
#   LSS_MODE  new | continue (--continue, whose session the harness picks;
#             it wins over --resume) | linked (--teleport or --from-pr: a
#             session the harness finds for itself) | picker (--resume with
#             no value, or with a name or a search term) | exact (--resume
#             <uuid>) | fork (exact plus --fork-session: a new session from
#             an existing one)
#   LSS_RESUME_ID    the session resumed or forked from (exact, fork)
#   LSS_CONT_FLAG    the continue flag as written: --continue, -c, or
#                    "-c (in -pc)"
#   LSS_LINKED_FLAG  the flag that made it linked
#   LSS_ID_GIVEN     1 when the arguments pass a --session-id of their own

# lss_read <harness> <session-id>: LSS_STAMP (JSON) and LSS_STAMP_TARGET.
# 0 read; 1 no stamp; 2 a stamp that cannot be read, or stamps still in the
# old home (#594), where this session's may be (LSS_ERR).
lss_read() {
    local rc=0
    LSS_STAMP="" LSS_STAMP_TARGET="" LSS_ERR=""
    LSS_STAMP=$(sf_read "$(lss_path "$1" "$2")") || rc=$?
    if [[ "$rc" -eq 1 ]]; then
        if LSS_ERR=$(cct_home_unmigrated_note "$(lss_dir "$1")"); then return 2; fi
        return 1
    fi
    if [[ "$rc" -ne 0 ]] || ! jq -e 'type == "object" and (.llm | type) == "string" and (.binding | type) == "string"' >/dev/null 2>&1 <<< "$LSS_STAMP"; then
        LSS_ERR="the stamp of session $2 cannot be read: $(lss_path "$1" "$2")${SF_ERR:+ ($SF_ERR)}"
        LSS_STAMP=""
        return 2
    fi
    LSS_STAMP_TARGET=$(jq -r '.llm + "@" + .binding' <<< "$LSS_STAMP")
}

# lss_rules <harness>: FR-18 and FR-19 for a --llm launch, on the classified
# launch (LSS_MODE and the rest) and the resolved target (LR_*, its
# digests). 0 to go
# on, with LSS_NOTICE when something is worth one line; 3 refused, with
# LSS_REFUSAL and the remedy lines in LSS_REMEDY (one per line).
lss_rules() {
    local h="$1" target rc who="Claude Code" by_id="--resume <session-id>" list="'cct llm sessions'" fork p
    LSS_NOTICE="" LSS_REFUSAL="" LSS_REMEDY=""
    target="$LR_LLM@$LR_BINDING"
    fork="--resume $LSS_RESUME_ID --fork-session"
    if [[ "$h" == "${LLM_CX_HARNESS:-codex}" ]]; then
        who="Codex" by_id="resume <session-id>" list="'cct llm sessions --harness codex'" fork="fork $LSS_RESUME_ID"
    elif [[ "$h" == "${LLM_PI_HARNESS:-pi}" ]]; then
        who="Pi" by_id="--session <session-id>" list="'cct llm sessions --harness pi'" fork="--fork $LSS_RESUME_ID"
    elif [[ "$h" == "${LLM_KR_HARNESS:-kiro}" ]]; then
        # Kiro has no fork: a session stays on the model it was started on.
        who="Kiro" by_id="--resume-id <session-id>" list="'cct llm sessions --harness kiro'" fork=""
    fi
    case "$LSS_MODE" in
        new) return 0 ;;
        continue|linked|picker)
            case "$LSS_MODE" in
                continue)
                    if [[ "$who" != "Claude Code" ]]; then
                        LSS_REFUSAL="$LSS_CONT_FLAG takes whichever session $who picks (its most recent), so the selection would be ignored or switch a session's model"
                    else
                        LSS_REFUSAL="$LSS_CONT_FLAG resumes whichever session Claude Code picks (it wins over --resume), so the selection would be ignored or switch a session's model"
                    fi ;;
                linked)   LSS_REFUSAL="$LSS_LINKED_FLAG resumes a session Claude Code finds for itself, so the selection would be ignored or switch a session's model" ;;
                *)        LSS_REFUSAL="the resume picker lets $who choose the session, so the selection would be ignored or switch a session's model" ;;
            esac
            LSS_REMEDY="Resume one session by its id: $by_id --llm $target ($list lists them)."$'\n'"Or start a new session with --llm $target."
            return 3 ;;
        fork)
            # A new session: any target, stamped under the fork's own id.
            return 0 ;;
    esac
    rc=0
    lss_read "$h" "$LSS_RESUME_ID" || rc=$?
    if [[ "$rc" -eq 2 ]]; then LSS_REFUSAL="$LSS_ERR"; return 3; fi
    if [[ "$rc" -eq 1 ]]; then
        LSS_REFUSAL="session $LSS_RESUME_ID has no stamp, so the target it was started with is unknown"
        if [[ -n "$fork" ]]; then
            LSS_REMEDY="Resume it without --llm, as it was started, or fork it onto $target: $fork --llm $target."
        else
            LSS_REMEDY="Resume it without --llm, as it was started, or start a new session with --llm $target."
        fi
        # A Codex session started on a catalog target whose launch is not
        # matched: a resume without --llm is refused too (the owner's ruling
        # of 2026-12-03), so a fork is the way on.
        if [[ "$who" == "Codex" ]] && p=$(lss_codex_session_provider "$LSS_RESUME_ID") \
            && [[ "$p" == "${LLM_CX_PROVIDER_PREFIX:-cct-}"* ]]; then
            LSS_REFUSAL="session $LSS_RESUME_ID was started on $p, a catalog target's provider, but its launch is not matched, so that target is unknown"
            LSS_REMEDY="Fork it onto $target: $fork --llm $target ($list lists the launches not matched)."
            # A name no catalog binding has (the owner's ruling of 2026-12-04).
            if ! lss_codex_provider_binding "$p" >/dev/null; then
                LSS_REFUSAL="session $LSS_RESUME_ID was started on $p, a provider id codex-code keeps for catalog targets, and has no stamp, so its target is unknown"
                LSS_REMEDY="$LSS_REMEDY"$'\n'"If $p is a provider of your own, resume the session with plain codex: codex resume $LSS_RESUME_ID."
            fi
        fi
        return 3
    fi
    if [[ "$LSS_STAMP_TARGET" != "$target" ]]; then
        LSS_REFUSAL="session $LSS_RESUME_ID was started with $LSS_STAMP_TARGET, not $target"
        LSS_REMEDY="Resume it with --llm $LSS_STAMP_TARGET, or without --llm to restore that target."$'\n'
        if [[ -n "$fork" ]]; then
            LSS_REMEDY="${LSS_REMEDY}Or fork it onto $target: $fork --llm $target."
        else
            LSS_REMEDY="${LSS_REMEDY}Or start a new session with --llm $target."
        fi
        return 3
    fi
    lr_digests_once || true
    if [[ "$(jq -r '.digests.launch_identity // ""' <<< "$LSS_STAMP")" != "$LR_DIGEST_LAUNCH" ]]; then
        LSS_REFUSAL="the launch identity of $target changed since session $LSS_RESUME_ID was stamped (its provider, endpoint, protocol, auth header, model, credential or quirks): resuming would switch the session's model or endpoint mid-session"
        LSS_REMEDY="Start a new session with --llm $target${fork:+, or fork this one: $fork --llm $target}."
        return 3
    fi
    if [[ "$(jq -r '.digests.options // ""' <<< "$LSS_STAMP")" != "$LR_DIGEST_OPTIONS" ]]; then
        LSS_NOTICE="the tuning options of $target changed since session $LSS_RESUME_ID was stamped; it continues with the current ones"
    fi
    return 0
}

# _lss_stamp_json <harness> <session-id> <status> <forked-from or "">: the
# stamp for the resolved target (LR_*), from lcm_state's compatibility state
# and evidence digest. Run in a command substitution, so lcm_state's own
# resolution stays out of the caller's: 1, printing why instead of the stamp,
# when they cannot be computed.
_lss_stamp_json() {
    local h="$1" now evidence target
    target="$LR_LLM@$LR_BINDING"
    # The launcher's gate computed this target's state in this process just
    # before (S3): it is used as it is, not computed again.
    if [[ "$LSS_GATE_TARGET" != "$h:$target" || -z "${LCM_STATE:-}" ]] && ! lcm_state "$h" "$target"; then
        printf 'the compatibility state of %s cannot be computed: %s' "$target" "${LCM_ERR:-unknown}"
        return 1
    fi
    lr_digests_once || true
    evidence=$(jq -r '.digest // empty' <<< "${LCM_EVIDENCE:-null}" 2>/dev/null) || evidence=""
    now=$(lss_now)
    jq -nc \
        --argjson v "$LSS_SCHEMA_VERSION" --arg id "$2" --arg st "$3" --arg h "$h" --arg hv "${LCM_HV:-unknown}" \
        --arg llm "$LR_LLM" --arg b "$LR_BINDING" --arg p "$LR_PROVIDER" --arg m "$LR_MODEL" \
        --arg proto "$LR_PROTOCOL" --arg origin "$LR_ORIGIN" \
        --arg dc "$LR_DIGEST_CATALOG" --arg dl "$LR_DIGEST_LAUNCH" --arg do "$LR_DIGEST_OPTIONS" --arg de "$evidence" \
        --arg cs "$LCM_STATE" --argjson rv "$(lcm_rule_version)" --arg gate "${LSS_GATE_STATE:-$LSS_GATE_NONE}" \
        --argjson bypassed "${LSS_GATE_BYPASSED:-false}" \
        --arg proj "$(pwd -P)" --arg fork "$4" --arg now "$now" --argjson clear "$(_lr_clear_json)" \
        --arg sdir "${LSS_PI_SESSION_DIR:-}" \
        '{schema_version: $v, session_id: $id, status: $st, harness: $h, harness_version: $hv,
          llm: $llm, binding: $b, provider: $p, requested_model: $m, effective_model: null,
          protocol: (if $proto == "" then null else $proto end), origin: (if $origin == "" then null else $origin end),
          env_clear: $clear,
          digests: {catalog: $dc, launch_identity: $dl, options: $do, evidence: (if $de == "" then null else $de end)},
          compatibility: {state: $cs, rule_version: $rv},
          gate: {state: $gate, bypassed: $bypassed},
          project: $proj, forked_from: (if $fork == "" then null else $fork end),
          created_at: $now, refreshed_at: $now, established_at: null}
         + (if $sdir == "" then {} else {pi_session_dir: $sdir} end)'
}

# lss_stamp_new <harness> <session-id> [<forked-from>]: write the stamp of a
# session about to start, before the harness runs. 1 with LSS_ERR.
lss_stamp_new() {
    local json
    LSS_ERR=""
    if ! json=$(_lss_stamp_json "$1" "$2" attempted "${3:-}"); then LSS_ERR="$json"; return 1; fi
    if LSS_ERR=$(cct_home_unmigrated_note "$(lss_dir "$1")"); then return 1; fi
    sf_dir "$(lss_dir "$1")" || { LSS_ERR="$SF_ERR"; return 1; }
    sf_write "$(lss_path "$1" "$2")" "$json" || { LSS_ERR="$SF_ERR"; return 1; }
}

# The merge for a resume with the same target: the current digests, names
# cleared, state, harness version and refresh time; the creation time,
# status, effective model and fork origin kept. An sf_update command: the
# current stamp on stdin, the new one printed (whole, when the file went
# missing).
_lss_refresh_update() {  # <new stamp>
    local cur
    cur=$(cat)
    if [[ -z "$cur" ]]; then printf '%s' "$1"; return 0; fi
    jq -c --argjson n "$1" '. + ($n | {harness_version, env_clear, digests, compatibility, gate, refreshed_at})
        + ($n | if has("pi_session_dir") then {pi_session_dir} else {} end)' <<< "$cur"
}

# lss_stamp_refresh <harness> <session-id>: refresh the stamp of a session
# resumed with its own target. 1 with LSS_ERR.
lss_stamp_refresh() {
    local json
    LSS_ERR=""
    if ! json=$(_lss_stamp_json "$1" "$2" attempted ""); then LSS_ERR="$json"; return 1; fi
    sf_update "$(lss_path "$1" "$2")" _lss_refresh_update "$json" || { LSS_ERR="$SF_ERR"; return 1; }
}

# lss_transcript <project> <session-id>: the path of Claude Code's transcript
# for that session (it names a project's directory after its path, every
# other character a dash).
lss_transcript() {
    local slug
    slug=$(printf '%s' "$1" | sed 's/[^A-Za-z0-9]/-/g')
    printf '%s/projects/%s/%s.jsonl\n' "${CLAUDE_CONFIG_DIR:-$HOME/.claude}" "$slug" "$2"
}

# lss_effective_model <project> <session-id>: the model of the last reply the
# transcript records, or nothing (no transcript, no reply). Not a reply of
# this session: an API error that Claude Code writes as its own assistant
# entry (isApiErrorMessage, model "<synthetic>"), and in a fork the source's
# history copied into the new transcript (each entry marked forkedFrom).
# Claude Code shortens a long project path in the directory's name, so a
# transcript that is not where the path says is found by the session id.
lss_effective_model() {
    local t f
    t=$(lss_transcript "$1" "$2")
    if [[ ! -f "$t" || -L "$t" ]]; then
        t=""
        for f in "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/projects/"*"/$2.jsonl"; do
            if [[ -f "$f" && ! -L "$f" ]]; then t="$f"; break; fi
        done
        [[ -n "$t" ]] || return 1
    fi
    jq -rs '[.[] | select(type == "object" and .type == "assistant" and (.isApiErrorMessage // false) != true
                           and .forkedFrom == null)
             | .message.model // empty | select(. != "<synthetic>")] | last // empty' "$t" 2>/dev/null \
        | grep . || return 1
}

# ── Codex: a session Codex names (#559; the owner's ruling of 2026-11-30) ──
# Codex chooses a session's id and no option sets it, so a launch writes its
# stamp under a launch id of its own: launch-<launch id>.json, status
# "attempted", session_id null. The stamp is matched later to Codex's session
# file, $CODEX_HOME/sessions/YYYY/MM/DD/rollout-<time>-<id>.jsonl, whose first
# record, session_meta, gives the id, the provider, the working directory
# and the start time, and is re-keyed to Codex's id: the stamp <id>.json,
# promoted when the file holds a reply. A launch names its provider
# cct-<binding>-<launch id> and its stamp records that id (codex_provider;
# the owner's ruling of 2026-12-03), so its candidates are its project's
# sessions recorded under that id, whenever their first message came: an
# interactive session's file is written only then (#560's review). A
# launch stamped before that has no codex_provider, and its sessions record
# cct-<binding>: its candidates are those of its project that started from
# its stamp's second up to the next stamp's of the same binding and
# project, which is that next launch's. Either way it claims one only when
# that session is its one candidate and it is that session's one claimant,
# so two launches never claim one session, and an ambiguous match claims
# nothing.
#
# Only the launch's own process names its provider id (a resume names
# cct-<binding>), so once that process has ended and a match finds nothing
# new for it, the launch is settled (settled_at) and its folders are not read
# again (#565). What cannot be proven leaves it open.

LSS_LAUNCH_PREFIX="launch-"
# A process that started this much later than a launch's stamp is another one
# under a reused id. Generous: a launch wrongly kept open costs a scan.
LSS_PID_REUSE_SEC=60

lss_codex_home() { printf '%s\n' "${CODEX_HOME:-$HOME/.codex}"; }

# lss_process_host: where a process id means something: the host's name and,
# on Linux, the process namespace, which a container has of its own.
lss_process_host() {
    local ns
    ns=$(readlink /proc/self/ns/pid 2>/dev/null) || ns=""
    printf '%s%s\n' "$(uname -n)" "${ns:+ $ns}"
}

# lss_stamp_launch <harness> <launch-id> [<forked-from>] [<codex-provider>]
# [<codex-launch>]: the stamp of a session the harness will name, under the
# launch's own id, with the provider id a Codex launch named, whether it
# runs `exec` (one session) or is interactive (above), and the process:
# codex-code execs codex, so this one's id is Codex's. 1 with LSS_ERR.
lss_stamp_launch() {
    local json
    LSS_ERR=""
    if ! json=$(_lss_stamp_json "$1" "$2" attempted "${3:-}"); then LSS_ERR="$json"; return 1; fi
    json=$(jq -c --arg l "$2" --arg cp "${4:-}" --arg cl "${5:-}" --argjson pid "$$" --arg host "$(lss_process_host)" \
        --arg home "$(lss_codex_home)" '.session_id = null | .launch_id = $l
        | if $cp == "" then . else .codex_provider = $cp
            | .codex_process = {pid: $pid, host: $host, codex_home: $home} end
        | if $cl == "" then . else .codex_launch = $cl end' <<< "$json")
    if LSS_ERR=$(cct_home_unmigrated_note "$(lss_dir "$1")"); then return 1; fi
    sf_dir "$(lss_dir "$1")" || { LSS_ERR="$SF_ERR"; return 1; }
    sf_write "$(lss_path "$1" "$LSS_LAUNCH_PREFIX$2")" "$json" || { LSS_ERR="$SF_ERR"; return 1; }
}

# _lss_codex_sessions <ranges>: one JSON object for each session file of
# Codex in a day folder within one of the ranges, lines of "<from> <to>"
# (YYYYMMDD, both included): {start (UTC, to the second), id, provider,
# cwd, forked (the source a fork names, or "")}. Only a file's first record
# is read, by bash itself, so no awk's dialect matters; a first line Codex
# is still writing is skipped. A fresh home with no sessions folder holds
# none; a relevant session folder (year, month, day) or file that cannot be
# read, or a link at any of those levels whose target is unavailable, exits
# non-zero with no output, so no launch is settled on an incomplete scan.
_lss_codex_sessions() {
    local ranges="$1" home root yr yrname mo moname d first last day from to hit f line raw="" incomplete=0
    home="$(lss_codex_home)"
    root="$home/sessions"
    if [[ ! -e "$root" ]]; then
        [[ -L "$root" ]] && return 2   # an unresolved link is not a fresh home
        [[ -d "$home" && -r "$home" && -x "$home" ]] || return 2
        return 0
    fi
    [[ -d "$root" && -r "$root" && -x "$root" ]] || return 2
    for yr in "$root"/[0-9][0-9][0-9][0-9]; do
        yrname="${yr##*/}"
        [[ "$yrname" =~ ^[0-9]{4}$ ]] || continue   # unmatched glob
        hit=0
        while read -r from to; do
            [[ -n "$from" ]] || continue
            if [[ "$yrname" -ge "${from:0:4}" && "$yrname" -le "${to:0:4}" ]]; then hit=1; break; fi
        done <<< "$ranges"
        [[ "$hit" -eq 1 ]] || continue
        if [[ ! -d "$yr" ]]; then
            [[ -L "$yr" ]] && incomplete=1
            continue
        fi
        [[ -r "$yr" && -x "$yr" ]] || { incomplete=1; continue; }
        for mo in "$yr"/[0-9][0-9]; do
            moname="${mo##*/}"
            [[ "$moname" =~ ^[0-9]{2}$ ]] || continue   # unmatched glob
            first="${yrname}${moname}01"
            last="${yrname}${moname}31"
            hit=0
            while read -r from to; do
                [[ -n "$from" ]] || continue
                if [[ "$first" -le "$to" && "$last" -ge "$from" ]]; then hit=1; break; fi
            done <<< "$ranges"
            [[ "$hit" -eq 1 ]] || continue
            if [[ ! -d "$mo" ]]; then
                [[ -L "$mo" ]] && incomplete=1
                continue
            fi
            [[ -r "$mo" && -x "$mo" ]] || { incomplete=1; continue; }
            for d in "$mo"/[0-9][0-9]; do
                [[ "${d##*/}" =~ ^[0-9]{2}$ ]] || continue   # unmatched glob
                day=$(printf '%s' "${d#"$root"/}" | tr -d /)
                hit=0
                while read -r from to; do
                    [[ -n "$from" ]] || continue
                    if [[ "$day" -ge "$from" && "$day" -le "$to" ]]; then hit=1; break; fi
                done <<< "$ranges"
                [[ "$hit" -eq 1 ]] || continue
                if [[ ! -d "$d" ]]; then
                    [[ -L "$d" ]] && incomplete=1
                    continue
                fi
                [[ -r "$d" && -x "$d" ]] || { incomplete=1; continue; }
                for f in "$d"/rollout-*.jsonl; do
                    if [[ ! -f "$f" ]]; then
                        [[ -L "$f" ]] && incomplete=1
                        continue
                    fi
                    if ! { exec 3<"$f"; } 2>/dev/null; then incomplete=1; continue; fi
                    line=""
                    if IFS= read -r line <&3 || [[ -n "$line" ]]; then raw+="$line"$'\n'; fi
                    exec 3<&-
                done
            done
        done
    done
    if ! jq -Rc 'fromjson? | select(type == "object" and .type == "session_meta") | .payload
        | {start: ((.timestamp // "") | tostring | .[0:19]), id: (.id // "" | tostring),
           provider: (.model_provider // "" | tostring), cwd: (.cwd // "" | tostring),
           forked: (.forked_from_id // "" | tostring)}' <<< "$raw" 2>/dev/null; then
        return 2
    fi
    [[ "$incomplete" -eq 1 ]] && return 2
    return 0
}

# _lss_codex_file <session-id>: Codex's session file for that id.
_lss_codex_file() {
    local f
    for f in "$(lss_codex_home)/sessions"/*/*/*/rollout-*-"$1".jsonl; do
        if [[ -f "$f" && ! -L "$f" ]]; then printf '%s\n' "$f"; return 0; fi
    done
    return 1
}

# lss_codex_session_provider <session-id>: the provider id the session's
# file records in its first record, or rc 1 (no file, no provider).
lss_codex_session_provider() {
    local f line=""
    f=$(_lss_codex_file "$1") || return 1
    IFS= read -r line < "$f" || [[ -n "$line" ]] || return 1
    jq -Rr 'fromjson? | select(type == "object" and .type == "session_meta") | .payload.model_provider // empty | strings' <<< "$line" 2>/dev/null | grep . || return 1
}

# lss_codex_provider_binding <provider-id>: the codex binding a launcher's
# provider id names, cct-<binding> or cct-<binding>-<launch id>, in the
# catalog last parsed, or rc 1 (another name, or no such binding).
lss_codex_provider_binding() {
    local b="${1#"${LLM_CX_PROVIDER_PREFIX:-cct-}"}"
    local suffix='-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
    [[ "$b" != "$1" ]] || return 1
    if [[ "$b" =~ $suffix ]]; then b="${b%"${BASH_REMATCH[0]}"}"; fi
    [[ "$(lc_get "bindings.$b" harness 2>/dev/null)" == "${LLM_CX_HARNESS:-codex}" ]] || return 1
    printf '%s\n' "$b"
}

# lss_codex_effective_model <session-id> [<forked-from>]: the model of the
# turn that gave the session's last reply (Codex records the model it was
# set to, in each turn's turn_context, and never the one the endpoint
# reports), or nothing (no session file, no reply). A line Codex is still
# writing is skipped. A fork's file opens with its source's history, copied
# with the source's turn ids (the S6 capture, section 17): a turn whose id
# the source's file holds is not the fork's, and its reply does not count.
# With the source's file gone nothing tells them apart, so nothing counts.
lss_codex_effective_model() {
    local f src skip="[]"
    f=$(_lss_codex_file "$1") || return 1
    if [[ -n "${2:-}" ]]; then
        src=$(_lss_codex_file "$2") || return 1
        skip=$(jq -Rnc '[inputs | fromjson? | select(type == "object") | .payload.turn_id? | strings] | unique' "$src" 2>/dev/null) || return 1
    fi
    jq -Rnr --argjson skip "$skip" 'reduce (inputs | fromjson? | select(type == "object")) as $e ({m: null, t: null, r: null};
        if $e.type == "turn_context" then .m = ($e.payload.model // null) | .t = ($e.payload.turn_id // null)
        elif $e.type == "response_item" and $e.payload.type == "message" and $e.payload.role == "assistant"
             and (.t as $t | $t == null or (any($skip[]; . == $t) | not)) then .r = .m
        else . end) | .r // empty' "$f" 2>/dev/null | grep . || return 1
}

_lss_claim_update() {  # an sf_update command: <stamp>; nothing replaced
    local cur
    cur=$(cat)
    if [[ -n "$cur" ]]; then printf 'the session already has a stamp'; return 1; fi
    printf '%s' "$1"
}

_lss_claimed_update() {  # an sf_update command: <session id>, a launch's stamp on stdin
    local cur
    cur=$(cat)
    if [[ -z "$cur" ]]; then printf 'the launch stamp went missing'; return 1; fi
    jq -c --arg s "$1" '.claimed_sessions = (((.claimed_sessions // []) + [$s]) | unique)' <<< "$cur"
}

_lss_settle_update() {  # an sf_update command: <time>, a launch's stamp on stdin
    local cur
    cur=$(cat)
    if [[ -z "$cur" ]]; then printf 'the launch stamp went missing'; return 1; fi
    jq -c --arg t "$1" '.settled_at = $t' <<< "$cur"
}

# _lss_codex_ended <stamps>: the open launches whose codex process is proven
# to have ended, as a JSON array of launch ids. Only for this host and this
# CODEX_HOME, whose sessions are there to be read (or a fresh home with no
# sessions folder yet); and only on one answer of ps that shows this shell:
# a ps that fails, or sees no processes, proves nothing, and a start time it
# cannot read leaves its process running.
_lss_codex_ended() {
    local home pids seen stamps
    home="$(lss_codex_home)"
    [[ -d "$home" && -r "$home" && -x "$home" ]] || { echo '[]'; return 0; }
    if [[ -e "$home/sessions" ]]; then
        [[ -d "$home/sessions" && -r "$home/sessions" && -x "$home/sessions" ]] || { echo '[]'; return 0; }
    fi
    stamps=$(jq -c --arg host "$(lss_process_host)" --arg home "$home" '[.[]
        | select(.sid == null and .lid != null and .settled == null and .proc.host == $host and .proc.codex_home == $home
                 and (.proc.pid | type == "number" and . > 0 and . == floor))]' <<< "$1" 2>/dev/null) || stamps='[]'
    pids=$(jq -r '[.[].proc.pid] | unique | join(",")' <<< "$stamps")
    [[ -n "$pids" ]] || { echo '[]'; return 0; }
    seen=$(TZ=UTC0 LC_ALL=C ps -o pid= -o lstart= -p "$$,$pids" 2>/dev/null) || true
    jq -c --arg seen "$seen" --arg self "$$" --argjson slack "$LSS_PID_REUSE_SEC" '
        ([$seen | split("\n")[] | [splits(" +")] | map(select(. != "")) | select(length > 0)
          | {key: .[0], value: (try (.[1:] | join(" ") | strptime("%a %b %d %H:%M:%S %Y") | mktime) catch null)}] | from_entries) as $procs
        | if $procs | has($self) | not then [] else
            [.[] | (.proc.pid | tostring) as $p | (try ((.created + "Z") | fromdateiso8601) catch null) as $made
             | select(($procs | has($p) | not)
                      or ($procs[$p] != null and $made != null and $procs[$p] > $made + $slack)) | .lid] end' <<< "$stamps" 2>/dev/null || echo '[]'
}

# lss_codex_match: match the stamps still under a launch id to the sessions
# they started, as above: each claimed session's stamp is written under its
# id, and promoted when its file holds a reply. Every session recorded under
# a launch's own provider id is that launch's, its fork link read from the
# session's own record; an interactive launch's stamp stays, listing what it
# claimed, so later conversations are claimed too, while an `exec` launch,
# which runs one session, and a launch stamped before are removed once
# their claim is written (the owner's ruling of 2026-12-04). A launch whose
# process had ended before the sessions were read, and that claims nothing
# new, is settled and not scanned for again (#565). LSS_AMBIGUOUS
# lists the launch ids whose candidates were ambiguous.
lss_codex_match() {
    local h="${LLM_CX_HARNESS:-codex}" dir f stamps ranges ended scan_ok sessions claims kind lid sid file forked settle how stamp json model settled=""
    LSS_AMBIGUOUS=""
    dir=$(lss_dir "$h")
    set -- "$dir/$LSS_LAUNCH_PREFIX"*.json
    [[ -e "$1" ]] || return 0
    stamps=$(for f in "$dir"/*.json; do
                 sf_read "$f" 2>/dev/null | jq -c --arg f "$f" 'select(type == "object")
                     | {file: $f, lid: (.launch_id // null), sid: (.session_id // null), binding: (.binding // ""),
                        cp: (.codex_provider // null), cl: (.codex_launch // null), project: (.project // ""),
                        proc: (.codex_process // null | if type == "object" then . else null end), settled: (.settled_at // null),
                        created: ((.created_at // "") | tostring | .[0:19])}' 2>/dev/null
             done | jq -sc .)
    # The day folders each launch still unmatched can find its session in,
    # from a day before its stamp, since the folders are named in local time:
    # open-ended for a launch that named its own provider, whose session may
    # start at any later first message, and for an older launch while no
    # later stamp of its binding and project closes its window, a day wider
    # then. A settled launch has none. A time that cannot be read widens the
    # range, never narrows it.
    ranges=$(jq -r '. as $st | .[] | select(.sid == null and .lid != null and .settled == null) as $l
        | ([$st[] | select(.binding == $l.binding and .project == $l.project and .created > $l.created) | .created] | min) as $next
        | [(try (($l.created + "Z") | fromdateiso8601 - 86400 | strftime("%Y%m%d")) catch "00000000"),
           (if $next == null or $l.cp != null then "99999999"
            else (try (($next + "Z") | fromdateiso8601 + 86400 | strftime("%Y%m%d")) catch "99999999") end)]
        | join(" ")' <<< "$stamps" 2>/dev/null)
    [[ -n "$ranges" ]] || return 0
    # Before the sessions are read: one written as its process ended is seen.
    ended=$(_lss_codex_ended "$stamps")
    if sessions=$(_lss_codex_sessions "$ranges"); then scan_ok=1; else scan_ok=0; fi
    sessions=$(jq -sc . <<< "$sessions")
    claims=$(jq -nr --argjson st "$stamps" --argjson se "$sessions" --argjson ended "$ended" --argjson scan_ok "$scan_ok" \
        --arg pre "${LLM_CX_PROVIDER_PREFIX:-cct-}" '
        [$st[] | select(.sid != null) | .sid] as $taken
        | [$st[] | select(.sid == null and .lid != null) as $l
            | ([$st[] | select(.binding == $l.binding and .project == $l.project and .created > $l.created) | .created]
               | min // "9999") as $next
            | {lid: $l.lid, file: $l.file, own: ($l.cp != null),
               settle: ($l.cp == null or $l.cl == "exec"),
               cands: [$se[] | select(.cwd == $l.project
                                      and (if $l.cp != null then .provider == $l.cp
                                           else .provider == ($pre + $l.binding)
                                                and .start >= $l.created and .start < $next end))
                             | select(.id as $i | any($taken[]; . == $i) | not)
                             | {id, forked: (if .forked == "" then "-" else .forked end)}] | unique_by(.id)}] as $launches
        | (reduce ($launches[] | select(.own | not) | .cands[].id) as $c ({}; .[$c] += 1)) as $claimants
        | $launches[]
        | (if .settle then "1" else "0" end) as $settle
        | if .own and $scan_ok == 1 and (.cands | length) == 0 and (.lid as $l | any($ended[]; . == $l)) then ["ended", .lid, "-", .file, "-", "-", "-"]
          elif .own then (.file as $f | .lid as $lid | .cands[] | ["claim", $lid, .id, $f, .forked, $settle, "own"])
          elif (.cands | length) == 1 and $claimants[.cands[0].id] == 1 then ["claim", .lid, .cands[0].id, .file, "-", $settle, "time"]
          elif (.cands | length) == 0 then empty
          else ["ambiguous", .lid, "-", .file, "-", "-", "-"] end
        | @tsv')
    # Every field is non-empty ("-" for none): read collapses empty ones.
    while IFS=$'\t' read -r kind lid sid file forked settle how; do
        [[ -n "$kind" ]] || continue
        if [[ "$kind" == ambiguous ]]; then LSS_AMBIGUOUS="${LSS_AMBIGUOUS:+$LSS_AMBIGUOUS }$lid"; continue; fi
        if [[ "$kind" == ended ]]; then sf_update "$file" _lss_settle_update "$(lss_now)" || true; continue; fi
        [[ "$sid" =~ $LSS_UUID_RE ]] || continue
        stamp=$(sf_read "$file" 2>/dev/null) || continue
        if [[ "$how" == own ]]; then
            stamp=$(jq -c --arg f "$forked" '.forked_from = (if $f == "-" then null else $f end)' <<< "$stamp") || continue
        fi
        model=$(lss_codex_effective_model "$sid" "$(jq -r '.forked_from // ""' <<< "$stamp")") || model=""
        json=$(jq -c --arg s "$sid" --arg m "$model" --arg t "$(lss_now)" '.session_id = $s | del(.claimed_sessions, .codex_process, .settled_at)
            | if $m == "" then . else .status = "established" | .effective_model = $m | .established_at = $t end' <<< "$stamp") || continue
        sf_update "$(lss_path "$h" "$sid")" _lss_claim_update "$json" || continue
        if [[ "$settle" == 1 ]]; then settled="${settled}${file}"$'\n'
        else sf_update "$file" _lss_claimed_update "$sid" || true; fi
    done <<< "$claims"
    while IFS= read -r f; do [[ -n "$f" ]] && rm -f "$f"; done <<< "$(printf '%s' "$settled" | sort -u)"
    return 0
}

# ── Pi: its session file (#562) ──
# Pi takes the launcher's id (--session-id), so its stamps are keyed by it,
# as Claude Code's are. The session file is
# <agent dir>/sessions/--<cwd>--/<time>_<id>.jsonl (PI_CODING_AGENT_DIR, else
# ~/.pi/agent; PI_CODING_AGENT_SESSION_DIR in place of <agent dir>/sessions).
# Each message record names the provider and the model Pi was set to, which
# is the one it records: never the one the endpoint reports.

lss_pi_agent_dir() { printf '%s\n' "${PI_CODING_AGENT_DIR:-$HOME/.pi/agent}"; }

_lss_pi_file() {  # <session-id> [<session dir>]: Pi's session file for that id
    local d f dirs=()
    # A --session-dir the launch named, then Pi's own (#569's review).
    [[ -n "${2:-}" ]] && dirs+=("$2")
    dirs+=("${PI_CODING_AGENT_SESSION_DIR:-$(lss_pi_agent_dir)/sessions}")
    for d in "${dirs[@]}"; do
        for f in "$d"/*_"$1".jsonl "$d"/*/*_"$1".jsonl; do
            if [[ -f "$f" && ! -L "$f" ]]; then printf '%s\n' "$f"; return 0; fi
        done
    done
    return 1
}

# lss_pi_prefix_id <prefix> [<session dir>]: the full id of the one session
# whose id starts with <prefix>, in the --session-dir and Pi's own session
# directory, which Pi itself would complete the prefix to (the S7 capture,
# section 12), or rc 1: none, more than one, or not a prefix of an id.
lss_pi_prefix_id() {
    local p d f id ids=() dirs=()
    p=$(printf '%s' "$1" | tr 'A-F' 'a-f')
    [[ "$p" =~ ^[0-9a-f-]{1,35}$ ]] || return 1
    [[ -n "${2:-}" ]] && dirs+=("$2")
    dirs+=("${PI_CODING_AGENT_SESSION_DIR:-$(lss_pi_agent_dir)/sessions}")
    for d in "${dirs[@]}"; do
        for f in "$d"/*_"$p"*.jsonl "$d"/*/*_"$p"*.jsonl; do
            [[ -f "$f" && ! -L "$f" ]] || continue
            id="${f##*_}"; id="${id%.jsonl}"
            [[ "$id" =~ $LSS_UUID_RE && "$id" == "$p"* ]] || continue
            [[ " ${ids[*]-} " == *" $id "* ]] || ids+=("$id")
        done
    done
    [[ ${#ids[@]} -eq 1 ]] || return 1
    printf '%s\n' "${ids[0]}"
}

# lss_pi_effective_model <session-id> [<forked-from>] [<session dir>]: the model of the
# session's last reply, or nothing (no session file, no reply). An assistant
# message that ended in an error or was aborted is not a reply. A line Pi is
# still writing is skipped. A fork's file holds its source's entries first,
# copied with their ids (the S7 capture, section 12): an entry whose id the
# source's file holds is not the fork's, and a reply among them does not
# count. With the source's file gone nothing tells them apart, so nothing
# counts.
lss_pi_effective_model() {
    local f src skip="[]"
    f=$(_lss_pi_file "$1" "${3:-}") || return 1
    if [[ -n "${2:-}" ]]; then
        src=$(_lss_pi_file "$2" "${3:-}") || return 1
        skip=$(jq -Rnc '[inputs | fromjson? | select(type == "object") | .id? | strings] | unique' "$src" 2>/dev/null) || return 1
    fi
    jq -Rnr --argjson skip "$skip" '[inputs | fromjson? | select(type == "object" and .type == "message")
              | select((.id // null) as $i | $i == null or (any($skip[]; . == $i) | not))
              | .message | select(.role == "assistant" and (.stopReason == "stop" or .stopReason == "toolUse" or .stopReason == "length"))
              | .model // empty] | last // empty' "$f" 2>/dev/null | grep . || return 1
}

# ── Kiro: a session Kiro names (#566; the owner's rulings of 2026-12-02) ──
# Kiro chooses a session's id and no option sets it, so a launch writes its
# stamp under a launch id of its own, as Codex's does, and the stamp is
# matched later to the session Kiro keeps. Kiro keeps it in one of two
# forms. On its v2 engine (headless runs; the S8 capture, section 2):
# ~/.kiro/sessions/cli/<uuid>.json, naming the working directory, the start
# time (created_at, UTC) and the model of each turn, beside <uuid>.jsonl,
# its messages. On its v3 engine (kiro-cli 3.8's interactive default;
# kiro-v3-capture.md): ~/.kiro/sessions/<workspace hash>/sess_<uuid>/
# session.json, naming the workspace (workspacePaths), the start time
# (createdAt, UTC) and the model the session is set to now (modelId: v3
# keeps no model per turn), beside messages.jsonl. A launch's candidates
# are its project's sessions whose model is the binding's (a v2 session's
# first turn's, a v3 session's own) and that started from its stamp's second
# up to the next stamp's of the same binding and project, which is that next
# launch's, as for Codex (#560's review); it claims one only when that
# session is its one candidate and it
# is that session's one claimant. The session is established once its
# messages hold a reply, with the model of its last turn as Kiro records it
# (v3: the model the session is set to): the one it was set to, never the
# one its router chose.

lss_kiro_store_dir() { printf '%s\n' "$HOME/.kiro/sessions"; }
lss_kiro_sessions_dir() { printf '%s\n' "$(lss_kiro_store_dir)/cli"; }

# _lss_kiro_sessions [<since>]: one JSON object for each of Kiro's sessions:
# {start (UTC, to the second), id, cwd, model}. With <since> (UTC,
# YYYY-MM-DDTHH:MM:SS), a session file last written a day or more before it
# is skipped unread: a session written before the oldest unmatched launch
# cannot be one it started (#577's review). A time that cannot be read, or
# a touch that cannot set it, leaves every file to read.
_lss_kiro_sessions() {
    local f v2=() v3=() ref="" t
    if [[ -n "${1:-}" ]] && t=$(jq -rn --arg t "$1" '($t + "Z") | fromdateiso8601 - 86400 | todateiso8601' 2>/dev/null) \
        && ref=$(mktemp "${TMPDIR:-/tmp}/cct-kiro-since.XXXXXX" 2>/dev/null); then
        touch -d "$t" "$ref" 2>/dev/null || { rm -f "$ref"; ref=""; }
    fi
    for f in "$(lss_kiro_sessions_dir)"/*.json; do
        [[ -f "$f" && ! -L "$f" ]] || continue
        [[ -z "$ref" || "$f" -nt "$ref" ]] || continue
        [[ "$(basename "$f" .json)" =~ $LSS_UUID_RE ]] && v2+=("$f")
    done
    for f in "$(lss_kiro_store_dir)"/*/sess_*/session.json; do
        [[ -f "$f" && ! -L "$f" ]] || continue
        [[ -z "$ref" || "$f" -nt "$ref" ]] || continue
        [[ "$(basename "$(dirname "$f")")" =~ $LSS_KIRO_ID_RE ]] && v3+=("$f")
    done
    [[ -z "$ref" ]] || rm -f "$ref"
    if [[ ${#v2[@]} -gt 0 ]]; then
        jq -c 'select(type == "object")
            | {start: ((.created_at // "") | tostring | .[0:19]), id: (.session_id // "" | tostring),
               cwd: (.cwd // "" | tostring),
               model: (((.session_state.conversation_metadata.user_turn_metadatas // [])[0].model
                        // .session_state.rts_model_state.model_info.model_id // "") | tostring)}' "${v2[@]}" 2>/dev/null
    fi
    if [[ ${#v3[@]} -gt 0 ]]; then
        jq -c 'select(type == "object")
            | {start: ((.createdAt // "") | tostring | .[0:19]), id: (.id // "" | tostring),
               cwd: ((.workspacePaths // [])[0] // "" | tostring), model: (.modelId // "" | tostring)}' "${v3[@]}" 2>/dev/null
    fi
    return 0
}

# _lss_kiro_file <session-id> [json|jsonl]: Kiro's record of that session
# (json, the default) or its messages (jsonl), in the form its id names.
_lss_kiro_file() {
    local f d
    if [[ "$1" == sess_* ]]; then
        for d in "$(lss_kiro_store_dir)"/*/"$1"; do
            if [[ "${2:-json}" == json ]]; then f="$d/session.json"; else f="$d/messages.jsonl"; fi
            if [[ -f "$f" && ! -L "$f" ]]; then printf '%s\n' "$f"; return 0; fi
        done
        return 1
    fi
    f="$(lss_kiro_sessions_dir)/$1.${2:-json}"
    [[ -f "$f" && ! -L "$f" ]] || return 1
    printf '%s\n' "$f"
}

# lss_kiro_effective_model <session-id>: the model of the session's last
# turn (v3: the model the session is set to), once its messages hold a
# reply; nothing before that, or without its files.
lss_kiro_effective_model() {
    local meta msgs
    meta=$(_lss_kiro_file "$1") || return 1
    msgs=$(_lss_kiro_file "$1" jsonl) || return 1
    if [[ "$1" == sess_* ]]; then
        jq -Rne '[inputs | fromjson? | select(type == "object" and (.payload | type) == "object" and .payload.type == "assistant")]
                 | length > 0' "$msgs" >/dev/null 2>&1 || return 1
        jq -r '.modelId // empty' "$meta" 2>/dev/null | grep . || return 1
        return 0
    fi
    jq -Rne '[inputs | fromjson? | select(type == "object" and .kind == "AssistantMessage")] | length > 0' "$msgs" >/dev/null 2>&1 || return 1
    jq -r '((.session_state.conversation_metadata.user_turn_metadatas // []) | map(.model // empty) | last)
           // .session_state.rts_model_state.model_info.model_id // empty' "$meta" 2>/dev/null | grep . || return 1
}

# lss_kiro_match: match the stamps still under a launch id to the sessions
# they started, as above: each claimed session's stamp is written under its
# id, and promoted when its messages hold a reply, and the launch's stamp
# removed. LSS_AMBIGUOUS lists the launch ids whose candidates were
# ambiguous.
lss_kiro_match() {
    local h="${LLM_KR_HARNESS:-kiro}" dir f stamps sessions claims kind lid sid file stamp json model since
    LSS_AMBIGUOUS=""
    dir=$(lss_dir "$h")
    set -- "$dir/$LSS_LAUNCH_PREFIX"*.json
    [[ -e "$1" ]] || return 0
    stamps=$(for f in "$dir"/*.json; do
                 sf_read "$f" 2>/dev/null | jq -c --arg f "$f" 'select(type == "object")
                     | {file: $f, lid: (.launch_id // null), sid: (.session_id // null), binding: (.binding // ""),
                        model: (.requested_model // ""), project: (.project // ""),
                        created: ((.created_at // "") | tostring | .[0:19])}' 2>/dev/null
             done | jq -sc .)
    # The oldest unmatched launch bounds the session files read; one whose
    # start cannot be read leaves them all to read.
    since=$(jq -r '[.[] | select(.sid == null and .lid != null) | .created]
                   | if length == 0 or any(.[]; . == "") then "" else min end' <<< "$stamps")
    sessions=$(_lss_kiro_sessions "$since" | jq -sc .)
    claims=$(jq -nr --argjson st "$stamps" --argjson se "$sessions" '
        [$st[] | select(.sid != null) | .sid] as $taken
        | [$st[] | select(.sid == null and .lid != null) as $l
            | ([$st[] | select(.binding == $l.binding and .project == $l.project and .created > $l.created) | .created]
               | min // "9999") as $next
            | {lid: $l.lid, file: $l.file,
               cands: [$se[] | select(.model == $l.model and .cwd == $l.project
                                      and .start >= $l.created and .start < $next)
                             | .id as $i | select(any($taken[]; . == $i) | not) | $i] | unique}] as $launches
        | (reduce ($launches[] | .cands[]) as $c ({}; .[$c] += 1)) as $claimants
        | $launches[]
        | if (.cands | length) == 1 and $claimants[.cands[0]] == 1 then ["claim", .lid, .cands[0], .file]
          elif (.cands | length) == 0 then empty
          else ["ambiguous", .lid, "", .file] end
        | @tsv')
    while IFS=$'\t' read -r kind lid sid file; do
        [[ -n "$kind" ]] || continue
        if [[ "$kind" == ambiguous ]]; then LSS_AMBIGUOUS="${LSS_AMBIGUOUS:+$LSS_AMBIGUOUS }$lid"; continue; fi
        [[ "$sid" =~ $LSS_KIRO_ID_RE ]] || continue
        stamp=$(sf_read "$file" 2>/dev/null) || continue
        model=$(lss_kiro_effective_model "$sid") || model=""
        json=$(jq -c --arg s "$sid" --arg m "$model" --arg t "$(lss_now)" '.session_id = $s
            | if $m == "" then . else .status = "established" | .effective_model = $m | .established_at = $t end' <<< "$stamp") || continue
        sf_update "$(lss_path "$h" "$sid")" _lss_claim_update "$json" || continue
        rm -f "$file"
    done <<< "$claims"
    return 0
}

_lss_promote_update() {  # an sf_update command: <model> <time>, the stamp on stdin
    local cur
    cur=$(cat)
    if [[ -z "$cur" ]]; then printf 'the stamp went missing; not promoted'; return 1; fi
    jq -c --arg m "$1" --arg t "$2" \
        '.status = "established" | .effective_model = $m | (.established_at //= $t)' <<< "$cur"
}

# lss_promote <harness> <session-id>: promote a stamp to "established", with
# the effective model, when the harness's transcript for that id has an
# assistant message (Codex, Pi: its session file has a reply). 0 promoted or
# already established; 1 no evidence yet.
lss_promote() {
    local rc=0 project model
    lss_read "$1" "$2" || rc=$?
    [[ "$rc" -eq 0 ]] || return 1
    project=$(jq -r '.project // ""' <<< "$LSS_STAMP")
    if [[ "$1" == "${LLM_CX_HARNESS:-codex}" ]]; then
        model=$(lss_codex_effective_model "$2" "$(jq -r '.forked_from // ""' <<< "$LSS_STAMP")") || return 1
    elif [[ "$1" == "${LLM_PI_HARNESS:-pi}" ]]; then
        model=$(lss_pi_effective_model "$2" "$(jq -r '.forked_from // ""' <<< "$LSS_STAMP")" \
            "$(jq -r '.pi_session_dir // ""' <<< "$LSS_STAMP")") || return 1
    elif [[ "$1" == "${LLM_KR_HARNESS:-kiro}" ]]; then
        model=$(lss_kiro_effective_model "$2") || return 1
    else
        model=$(lss_effective_model "$project" "$2") || return 1
    fi
    [[ "$(jq -r '.status' <<< "$LSS_STAMP")" == established && "$(jq -r '.effective_model // ""' <<< "$LSS_STAMP")" == "$model" ]] && return 0
    sf_update "$(lss_path "$1" "$2")" _lss_promote_update "$model" "$(lss_now)" || { LSS_ERR="$SF_ERR"; return 1; }
}
