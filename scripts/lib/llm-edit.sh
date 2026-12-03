#!/usr/bin/env bash
# llm-edit.sh — `cct llm edit`: the LLM catalog's non-secret fields, read and
# changed in place (#400 FR-26, D14; slice S9, #567; the owner's rulings of
# 2026-12-03). Studio's LLMs page edits the catalog through it, so the
# fields Studio may change are decided here, once.
#
#   FIELDS  a provider's display_name; an llm's model, context_window,
#           reasoning and input; a binding's tuning keys, those its harness
#           takes (the catalog's own lists). Never an endpoint's URL or URL
#           variable, a credential mode or variable, a provider's kind, or
#           which llm or endpoint a binding uses: whatever decides where a
#           request or a credential goes stays a hand edit.
#   IN PLACE  only the edited lines change: a value is replaced on its own
#           line, a new key goes after its table's last key, a removed key's
#           line goes; every comment and every other line stays as it was.
#   VALIDATED  the edited catalog is written to a private temporary file and
#           checked by the validator first; nothing is written when it has
#           a violation.
#   ATOMIC  the catalog is replaced through cct-statefile.sh, under its lock,
#           and only when the file still hashes to what the edits were made
#           against (--expect, or what this run read); its mode is put back.
#
# Needs llm-catalog.sh, llm-resolve.sh (_lr_sha256, _lr_value_json) and
# cct-statefile.sh loaded first. bash 3.2.

LE_LLM_KEYS="model context_window reasoning input"

# _le_binding_keys <harness>: the tuning keys a binding on it takes.
_le_binding_keys() {
    case "$1" in
        claude-code) printf '%s' "$LC_BINDING_KEYS_CLAUDE_CODE" ;;
        codex) printf '%s' "$LC_BINDING_KEYS_CODEX" ;;
        pi) printf '%s' "$LC_BINDING_KEYS_PI" ;;
    esac
}

_le_type() {  # <key> -> string | integer | boolean | array
    case "$1" in
        context_window|max_output_tokens|auto_compact_window) printf 'integer' ;;
        reasoning) printf 'boolean' ;;
        input) printf 'array' ;;
        *) printf 'string' ;;
    esac
}

_le_choices() {  # <key> -> the values it takes, when the catalog lists them
    case "$1" in
        input) printf '%s' "$LC_INPUTS" ;;
        thinking) printf '%s' "$LC_PI_THINKING_LEVELS" ;;
    esac
}

# le_fields: the editable fields of the parsed catalog (LC_* set), one per
# line: <path><US><key><US><type><US><required 0|1>.
le_fields() {
    local id h k
    while IFS= read -r id; do
        [[ -n "$id" ]] && printf '%s\n' "providers.$id.display_name${CT_US}display_name${CT_US}string${CT_US}0"
    done <<< "$(lc_ids providers)"
    while IFS= read -r id; do
        [[ -z "$id" ]] && continue
        for k in $LE_LLM_KEYS; do
            printf '%s\n' "llms.$id.$k${CT_US}$k${CT_US}$(_le_type "$k")${CT_US}$([[ "$k" == model ]] && echo 1 || echo 0)"
        done
    done <<< "$(lc_ids llms)"
    while IFS= read -r id; do
        [[ -z "$id" ]] && continue
        h=$(lc_get "bindings.$id" harness) || h=""
        for k in $(_le_binding_keys "$h"); do
            printf '%s\n' "bindings.$id.$k${CT_US}$k${CT_US}$(_le_type "$k")${CT_US}0"
        done
    done <<< "$(lc_ids bindings)"
}

# le_fields_json: the editable fields with their values, as a JSON array,
# typed as the file wrote them (one jq run for them all).
le_fields_json() {
    local path key type req ctx t v
    while IFS="$CT_US" read -r path key type req; do
        [[ -z "$path" ]] && continue
        ctx="${path%.*}"
        if t=$(lc_type "$ctx" "$key"); then v=$(lc_get "$ctx" "$key"); else t="none" v=""; fi
        printf '%s\n' "$path$CT_US$type$CT_US$req$CT_US$t$CT_US$v$CT_US$(_le_choices "$key")"
    done <<< "$(le_fields)" | jq -R -s -c --arg us "$CT_US" --arg rs "$CT_RS" '
        [split("\n")[] | select(length > 0) | split($us) as [$p, $ty, $rq, $t, $v, $ch]
         | {path: $p, type: $ty,
            value: (if $t == "none" then null
                    elif $t == "int" then ($v | tonumber)
                    elif $t == "bool" then ($v == "true")
                    elif $t == "array" then (if $v == "" then [] else ($v | split($rs)) end)
                    else $v end),
            required: ($rq == "1")}
           + (if $ch == "" then {} else {choices: ($ch | split(" "))} end)]'
}

# _le_toml <type> <key> <value>: LE_VALUE, the value as the catalog writes
# it, or rc 1 with LE_ERR.
_le_toml() {
    local type="$1" key="$2" v="$3" w out="" c
    LE_VALUE=""
    case "$type" in
        integer)
            if [[ ! "$v" =~ ^[0-9]+$ ]]; then LE_ERR="$key takes a whole number, not '$v'"; return 1; fi
            LE_VALUE="$v" ;;
        boolean)
            if [[ "$v" != true && "$v" != false ]]; then LE_ERR="$key takes true or false, not '$v'"; return 1; fi
            LE_VALUE="$v" ;;
        array)
            c=$(_le_choices "$key")
            for w in ${v//,/ }; do
                if ! _lc_in "$w" "$c"; then LE_ERR="$key takes ${c// /, }, not '$w'"; return 1; fi
                out="${out:+$out, }\"$w\""
            done
            LE_VALUE="[$out]" ;;
        *)
            # One line, no quote or backslash: the catalog's strings hold no
            # escape but \", which no id or name here needs.
            if [[ "$v" == *[[:cntrl:]]* || "$v" == *'"'* || "$v" == *'\'* ]]; then
                LE_ERR="$key may not hold a quote, a backslash or a control character"; return 1
            fi
            LE_VALUE="\"$v\"" ;;
    esac
}

# An sf_update command: <file> <expected sha256> <new content file>. The
# file itself is hashed, under the lock, against the edits' expectation.
_le_swap() {
    local now
    cat > /dev/null
    now=$(_lr_sha256 < "$1") || { printf 'cannot read %s' "$1"; return 1; }
    if [[ "$now" != "$2" ]]; then
        printf '%s changed since it was read: read it again, and redo the edit' "$1"
        return 1
    fi
    cat "$3"
}

_le_mode() {  # <file> -> its permission bits, octal
    stat -c %a "$1" 2>/dev/null || stat -f %Lp "$1" 2>/dev/null
}

# le_apply <file> <expected sha256, or empty> <path=value>...: apply the
# edits (an empty value removes an optional key). Sets LE_ERR and
# LE_VIOLATIONS on failure, LE_SHA (the new hash) on success. Returns 0
# written, 1 the edited catalog has violations (nothing written), 2 a
# request that cannot be applied, 3 refused (the file changed since it was
# read, or cannot be replaced).
le_apply() {
    local file="$1" expect="$2" e path value ctx key type req line lead allowed tmpd tmp mode i n
    local now text
    shift 2
    LE_ERR="" LE_VIOLATIONS="" LE_SHA=""
    now=$(_lr_sha256 < "$file") || { LE_ERR="cannot read $file"; return 2; }
    if [[ -n "$expect" && "$expect" != "$now" ]]; then
        LE_ERR="$file changed since it was read: read it again, and redo the edit"; return 3
    fi
    [[ -n "$expect" ]] || expect="$now"
    if ! lc_parse "$file"; then
        LE_ERR="$file does not parse; fix it by hand first (cct llm validate)"; return 2
    fi
    allowed=$'\n'"$(le_fields)"$'\n'
    # The file, line by line (1-based), and what each edit does to it.
    local -a lines=() repl=() del=() ins=()
    n=0
    while IFS= read -r text || [[ -n "$text" ]]; do
        n=$((n + 1)); lines[$n]="$text"
    done < "$file"
    local seen=$'\n'
    for e in "$@"; do
        if [[ "$e" != *=* ]]; then LE_ERR="an edit is <field>=<value>, not '$e'"; return 2; fi
        path="${e%%=*}" value="${e#*=}"
        if [[ "$seen" == *$'\n'"$path"$'\n'* ]]; then LE_ERR="$path is edited twice"; return 2; fi
        seen="${seen}${path}"$'\n'
        if [[ "$allowed" != *$'\n'"$path${CT_US}"* ]]; then
            LE_ERR="$path is not a field cct llm edit changes (cct llm edit lists them; endpoints, credentials, provider kinds and what a binding uses are edited by hand)"
            return 2
        fi
        type="${allowed#*$'\n'"$path${CT_US}"}"; type="${type%%$'\n'*}"
        key="${type%%"$CT_US"*}"; type="${type#*"$CT_US"}"; req="${type#*"$CT_US"}"; type="${type%%"$CT_US"*}"
        ctx="${path%.*}"
        line=$(lc_line "$ctx" "$key") || line=""
        if [[ -z "$value" ]]; then
            if [[ "$req" == 1 ]]; then LE_ERR="$path is required; give it a value"; return 2; fi
            [[ -n "$line" ]] && del[$line]=1
            continue
        fi
        _le_toml "$type" "$key" "$value" || return 2
        text="$key = $LE_VALUE"
        if [[ -n "$line" ]]; then
            lead="${lines[$line]%%[![:space:]]*}"
            repl[$line]="$lead$text"
        else
            # After the table's last line: its header or its last key.
            local last rec c rest k l
            last=0
            while IFS= read -r rec; do
                [[ -z "$rec" ]] && continue
                c="${rec%%"$CT_US"*}"; rest="${rec#*"$CT_US"}"; k="${rest%%"$CT_US"*}"; l="${rest#*"$CT_US"}"
                if [[ "$c" == "$ctx" && "$l" -gt "$last" ]]; then last="$l"; fi
            done <<< "$LC_LINES"
            ins[$last]="${ins[$last]:+${ins[$last]}$'\n'}$text"
        fi
    done
    tmpd=$(umask 077; mktemp -d "${TMPDIR:-/tmp}/cct-llm-edit.XXXXXX") || { LE_ERR="cannot make a private temporary directory"; return 2; }
    tmp="$tmpd/llms.toml"
    {
        i=1
        while [[ $i -le $n ]]; do
            if [[ -z "${del[$i]:-}" ]]; then printf '%s\n' "${repl[$i]:-${lines[$i]}}"; fi
            if [[ -n "${ins[$i]:-}" ]]; then printf '%s\n' "${ins[$i]}"; fi
            i=$((i + 1))
        done
    } > "$tmp"
    LE_VIOLATIONS=$(lc_validate "$tmp" 2>&1) || {
        local rc=$?
        rm -f -- "$tmp"; rmdir -- "$tmpd" 2>/dev/null
        if [[ "$rc" -eq 1 ]]; then LE_ERR="the edited catalog would have violations; nothing was written"; return 1; fi
        LE_ERR="cannot check the edited catalog"; return 2
    }
    LE_VIOLATIONS=""
    mode=$(_le_mode "$file")
    if ! sf_update "$file" _le_swap "$file" "$expect" "$tmp"; then
        rm -f -- "$tmp"; rmdir -- "$tmpd" 2>/dev/null
        LE_ERR="$SF_ERR"; return 3
    fi
    rm -f -- "$tmp"; rmdir -- "$tmpd" 2>/dev/null
    if [[ -n "$mode" ]]; then chmod "$mode" "$file" 2>/dev/null || true; fi
    LE_SHA=$(_lr_sha256 < "$file")
    return 0
}
