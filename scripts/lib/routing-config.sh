#!/usr/bin/env bash
# routing-config.sh — the execution-profile registry: constrained-TOML
# parser, vocabulary, and validator (#248, increment A of #109).
#
# routing.toml accepts ONLY the TOML subset implemented here; anything
# else is REJECTED BY NAME, never approximated (plan decision 1) — a
# closed schema over an approximating parser would not be closed, and
# this file is policy surface. Accepted grammar:
#   - comments (# ...) and blank lines
#   - one root key before any table: schema_version = 1 (REQUIRED)
#   - [policy], [route_classes.<name>], [[profiles]] table headers
#   - key = value with bare keys [A-Za-z0-9_-]+
#   - values: single-line basic strings ("...", the only escape is \"),
#     integers, booleans, single-line arrays of basic strings
# Rejected by name: duplicate keys in a table, duplicate table
# declarations, dotted keys, inline tables, multiline strings, literal
# (single-quoted) strings, non-string arrays, malformed quoting, any
# other array-of-tables, and any unrecognized line.
#
# The security boundary for credentials is STRUCTURAL (decision 3): no
# field can hold a literal credential — credential_env / base_url_env
# carry environment-variable NAMES and nothing here ever reads those
# variables' values. The secret-shape scan below is defense in depth
# against operator mistakes, not complete secret detection.
#
# bash 3.2 compatible: no associative arrays; parsed form is a
# newline-list of ctx<US>key<US>type<US>value records (US = \x1f;
# array elements joined with RS = \x1e).
#
# The line lexer (key = value, the value forms and their named
# rejections) and the secret-shape scan live in cct-toml.sh, shared with
# the LLM catalog (#479, #400 D4). The tables and keys stay here.

# shellcheck source=cct-toml.sh
source "$(dirname "${BASH_SOURCE[0]}")/cct-toml.sh"
_RC_LIB_DIR="$(dirname "${BASH_SOURCE[0]}")"

RC_US="$CT_US"
RC_RS="$CT_RS"

# The framework vocabulary (decision 2). Tiers are CLOSED semantic
# classes — operators configure profiles/priorities/pools, never the
# tier vocabulary itself.
RC_BACKENDS="claude-code codex pi"
RC_TIERS="tier1 tier2"
RC_ROLES="build reconcile land bounded-build"
RC_DATA_POLICIES="approved-cloud local-only"

# [policy] accepts ONLY what increment A consumes: `enabled` (gates the
# whole feature in the T4 merge and every command) and
# `preferred_profile` (declarative identity, rendered by status).
# Behavior-bearing keys whose enforcement arrives with B/D are REFUSED
# BY NAME, not accepted as inert configuration — a validated registry
# must never claim a behavior nothing enforces. When an increment
# implements one, its task moves that key from refused to accepted AND
# behaviorally tested (a crisp audit trail for when config becomes
# real).
RC_POLICY_KEYS="enabled preferred_profile failback healthy_probes_required minimum_profile_dwell_sec"
RC_POLICY_FUTURE_KEYS="max_switches_per_task"
RC_HEALTHY_PROBES_REQUIRED_DEFAULT=2
RC_MINIMUM_PROFILE_DWELL_SEC_DEFAULT=300
RC_FAILBACK_DEFAULT="auto"

RC_PROFILE_REQUIRED="id backend provider model capability_tier priority quota_pool roles tool_profile data_policy"
# context_limit (#109 increment F, promoted refused->implemented->
# tested): the operator's DECLARED context window in tokens. Optional;
# absent means UNDECLARED, never "unlimited" — F's selection filter
# treats an unknown effective limit as ineligible whenever a task
# states a requirement (capacity is unproven).
RC_PROFILE_OPTIONAL="credential_mode credential_env protocol base_url base_url_env context_limit llm binding"
# A profile may name an LLM catalog target instead (#400 FR-25; slice S10;
# the owner's rulings of 2026-12-03): llm = "<id>" and binding = "<id>".
# Then these come from the catalog (~/.cct/llms.toml), and one written
# beside llm is refused as a conflict: backend is the binding's harness,
# the rest the llm's provider, model and endpoint, and the provider's
# credential and data_policy.
RC_LLM_DERIVED="backend provider model protocol base_url base_url_env credential_env credential_mode data_policy"

# ── parse ─────────────────────────────────────────────────────────────
# rc_parse <file>
# Sets RC_PARSED (record list) and RC_ERRORS (newline list of named
# grammar violations, each "line N: ..."). Returns 1 when RC_ERRORS is
# non-empty. Parsing continues past errors so one run names them all.
rc_parse() {
    local file="$1"
    RC_PARSED=""
    RC_ERRORS=""
    RC_PROFILE_COUNT=0
    local ctx="" lineno=0 raw line key val
    local seen_tables=$'\n' seen_keys=$'\n'

    _rc_err() { RC_ERRORS="${RC_ERRORS}line $1: $2"$'\n'; }
    _rc_put() {  # ctx key type value
        RC_PARSED="${RC_PARSED}$1${RC_US}$2${RC_US}$3${RC_US}$4"$'\n'
    }

    while IFS= read -r raw || [[ -n "$raw" ]]; do
        lineno=$((lineno + 1))
        ct_trim "$raw"
        line="$CT_LINE"
        [[ -z "$line" || "${line:0:1}" == "#" ]] && continue

        # table headers
        if [[ "$line" == "[[profiles]]" ]]; then
            ctx="profiles.$RC_PROFILE_COUNT"
            RC_PROFILE_COUNT=$((RC_PROFILE_COUNT + 1))
            continue
        fi
        if [[ "$line" =~ ^\[\[ ]]; then
            _rc_err "$lineno" "array-of-tables other than [[profiles]] is not accepted: '$line'"
            ctx="__invalid__"; continue
        fi
        if [[ "$line" =~ ^\[([^]]*)\]$ ]]; then
            local t="${BASH_REMATCH[1]}"
            if [[ "$t" == "policy" || "$t" =~ ^route_classes\.[a-z0-9_]+$ ]]; then
                if [[ "$seen_tables" == *$'\n'"$t"$'\n'* ]]; then
                    _rc_err "$lineno" "duplicate table declaration: [$t]"
                    ctx="__invalid__"; continue
                fi
                seen_tables="${seen_tables}${t}"$'\n'
                ctx="$t"; continue
            fi
            _rc_err "$lineno" "table [$t] is not accepted (only [policy], [route_classes.<name>], [[profiles]])"
            ctx="__invalid__"; continue
        fi
        if [[ "${line:0:1}" == "[" ]]; then
            _rc_err "$lineno" "malformed table header: '$line'"
            ctx="__invalid__"; continue
        fi

        # key = value
        if ! ct_split_kv "$line"; then
            _rc_err "$lineno" "$CT_ERR"
            continue
        fi
        key="$CT_KEY"
        val="$CT_VAL"
        if [[ -z "$ctx" ]]; then
            if [[ "$key" == "schema_version" ]]; then
                ctx=""  # recorded under the root context below
            else
                _rc_err "$lineno" "key '$key' appears outside any table (only schema_version may precede the first table)"
                continue
            fi
        fi
        [[ "$ctx" == "__invalid__" ]] && continue
        if [[ -z "$ctx" ]]; then
            # root: exactly schema_version
            if [[ "$seen_keys" == *$'\n'"root${RC_US}schema_version"$'\n'* ]]; then
                _rc_err "$lineno" "duplicate key 'schema_version'"
                continue
            fi
            seen_keys="${seen_keys}root${RC_US}schema_version"$'\n'
            if [[ "$val" =~ ^[0-9]+$ ]]; then
                _rc_put "root" "schema_version" "int" "$val"
            else
                _rc_err "$lineno" "schema_version must be an integer"
            fi
            continue
        fi
        if [[ "$seen_keys" == *$'\n'"${ctx}${RC_US}${key}"$'\n'* ]]; then
            _rc_err "$lineno" "duplicate key '$key' in [$ctx]"
            continue
        fi
        seen_keys="${seen_keys}${ctx}${RC_US}${key}"$'\n'

        # value forms — the unsupported ones are rejected BY NAME
        if ! ct_lex_value "$val"; then
            _rc_err "$lineno" "$CT_ERR"
            continue
        fi
        _rc_put "$ctx" "$key" "$CT_TYPE" "$CT_VALUE"
    done < "$file"

    _rc_derive_llm
    [[ -z "$RC_ERRORS" ]]
}

# _rc_derive_llm (rc_parse's last step): for each profile that names an
# llm, the fields the catalog decides, appended to RC_PARSED as if written,
# so every reader of a profile sees one shape. A field the profile wrote
# itself is kept, and named in RC_LLM_ERRORS as a conflict; so is a target
# the catalog cannot give. RC_LLM_TARGETS lists <index><US><llm>@<binding>.
# The catalog is read only when a profile names an llm (FR-27).
_rc_derive_llm() {
    local i ctx llm binding id label k h prov ep mode v catalog="" catalog_err="" any=0
    RC_LLM_ERRORS="" RC_LLM_TARGETS=""
    i=0
    while [[ $i -lt $RC_PROFILE_COUNT ]]; do
        rc_get "profiles.$i" llm >/dev/null 2>&1 && any=1
        rc_get "profiles.$i" binding >/dev/null 2>&1 && any=1
        i=$((i + 1))
    done
    [[ $any -eq 1 ]] || return 0
    if ! declare -F lc_validate >/dev/null 2>&1; then
        # shellcheck source=llm-catalog.sh
        source "$_RC_LIB_DIR/llm-catalog.sh"
    fi
    catalog="$(lc_catalog_path)"
    if [[ ! -e "$catalog" ]]; then
        catalog_err=$(cct_home_unmigrated_note "$catalog") || catalog_err="there is no LLM catalog at $catalog"
    elif ! lc_validate "$catalog" >/dev/null 2>&1; then
        catalog_err="the LLM catalog at $catalog is not valid (cct llm validate)"
    fi
    _rc_llm_err() { RC_LLM_ERRORS="${RC_LLM_ERRORS}$1"$'\n'; }
    _rc_llm_put() {  # ctx key value: a derived field, unless the profile wrote its own
        if rc_get "$1" "$2" >/dev/null 2>&1; then return 0; fi
        RC_PARSED="${RC_PARSED}$1${RC_US}$2${RC_US}string${RC_US}$3"$'\n'
    }
    i=0
    while [[ $i -lt $RC_PROFILE_COUNT ]]; do
        ctx="profiles.$i"
        id=$(rc_get "$ctx" id 2>/dev/null) || id=""
        label="profile #$((i + 1))${id:+ ('$id')}"
        i=$((i + 1))
        if ! llm=$(rc_get "$ctx" llm 2>/dev/null); then
            if rc_get "$ctx" binding >/dev/null 2>&1; then _rc_llm_err "$label: binding is only accepted beside llm"; fi
            continue
        fi
        for k in $RC_LLM_DERIVED; do
            if rc_get "$ctx" "$k" >/dev/null 2>&1; then
                _rc_llm_err "$label: '$k' comes from the LLM catalog when a profile names an llm; remove it"
            fi
        done
        if ! binding=$(rc_get "$ctx" binding 2>/dev/null); then
            _rc_llm_err "$label: llm needs binding = \"<id>\", the catalog binding that says which harness runs it"
            continue
        fi
        if [[ -n "$catalog_err" ]]; then _rc_llm_err "$label: names llm '$llm', and $catalog_err"; continue; fi
        if ! lc_has "llms.$llm"; then _rc_llm_err "$label: llm '$llm' is not in the LLM catalog ($catalog)"; continue; fi
        if ! lc_has "bindings.$binding"; then _rc_llm_err "$label: binding '$binding' is not in the LLM catalog ($catalog)"; continue; fi
        v=$(lc_get "bindings.$binding" llm) || v=""
        if [[ "$v" != "$llm" ]]; then _rc_llm_err "$label: binding '$binding' belongs to llm '$v', not '$llm'"; continue; fi
        h=$(lc_get "bindings.$binding" harness) || h=""
        if ! _rc_in_list "$h" "$RC_BACKENDS"; then
            _rc_llm_err "$label: binding '$binding' runs on $h, which routing does not launch ($RC_BACKENDS)"
            continue
        fi
        prov=$(lc_get "llms.$llm" provider) || prov=""
        if ! v=$(lc_get "providers.$prov" data_policy); then
            _rc_llm_err "$label: the catalog's provider '$prov' declares no data_policy; add one there (${RC_DATA_POLICIES// / | })"
            continue
        fi
        _rc_llm_put "$ctx" backend "$h"
        _rc_llm_put "$ctx" provider "$prov"
        _rc_llm_put "$ctx" model "$(lc_get "llms.$llm" model)"
        _rc_llm_put "$ctx" data_policy "$v"
        if ep=$(lc_get "bindings.$binding" endpoint); then
            _rc_llm_put "$ctx" protocol "$(lc_get "endpoints.$ep" protocol)"
            if v=$(lc_get "endpoints.$ep" base_url); then _rc_llm_put "$ctx" base_url "$v"
            elif v=$(lc_get "endpoints.$ep" base_url_env); then _rc_llm_put "$ctx" base_url_env "$v"; fi
        fi
        mode=$(lc_get "providers.$prov" credential_mode) || mode=""
        if [[ "$mode" == env ]]; then _rc_llm_put "$ctx" credential_env "$(lc_get "providers.$prov" credential_env)"
        else _rc_llm_put "$ctx" credential_mode "$mode"; fi
        RC_LLM_TARGETS="${RC_LLM_TARGETS}$((i - 1))${RC_US}$llm@$binding"$'\n'
    done
}

# The resolver and the compatibility rules the launchers use, loaded once
# a profile names an llm.
_rc_llm_libs() {
    local l
    declare -F lcm_state >/dev/null 2>&1 && return 0
    for l in llm-adapters/claude-code llm-adapters/codex llm-adapters/pi llm-resolve cct-statefile llm-compat; do
        # shellcheck source=/dev/null
        source "$_RC_LIB_DIR/$l.sh"
    done
}

# rc_llm_launch_digest <harness> <llm>@<binding>: the launch-identity
# digest a --llm launch of the target computes and stamps (FR-9), or rc 1.
rc_llm_launch_digest() {
    _rc_llm_libs
    lr_resolve "$1" "$2" >/dev/null 2>&1 || return 1
    lr_digests >/dev/null 2>&1 || return 1
    [[ -n "${LR_DIGEST_LAUNCH:-}" ]] || return 1
    printf '%s\n' "$LR_DIGEST_LAUNCH"
}

rc_llm_launch_clears() {
    rc_llm_catalog_reload || return 1
    _rc_llm_libs
    lr_resolve "$1" "$2" >/dev/null 2>&1 || return 1
    printf '%s\n' "$LR_PLAN_CLEAR"
}

# _rc_llm_gate <harness> <llm>@<binding> [project-dir]: the target's
# compatibility state and reason, as a launch's gate computes them (FR-12),
# with the resolver and the rule table the launchers use. With a project,
# its [llm] allow-list applies too (FR-24), as it does to the launch the
# supervisor starts there: a target the project does not allow is
# refused here, not at launch. Prints <state><US><reason>.
_rc_llm_gate() {
    local rc=0
    _rc_llm_libs
    if [[ -n "${3:-}" ]] && ! lr_resolve "$1" "$2" "$3" >/dev/null 2>&1; then
        printf 'refused%s%s' "$RC_US" "${LR_REFUSAL:-it does not resolve in $3}"
        return 0
    fi
    lcm_state "$1" "$2" >/dev/null 2>&1 || rc=$?
    if [[ "$rc" -eq 1 ]]; then
        printf 'unverified%s%s' "$RC_US" "the target does not resolve: ${LCM_ERR:-unknown}"
        return 0
    fi
    printf '%s%s%s' "${LCM_STATE:-unverified}" "$RC_US" "${LCM_REASON:-${LCM_ERR:-unknown}}"
}

# rc_llm_catalog_reload: the LLM catalog parsed again from its file, in
# this shell, which the resolver reads: a run can outlast an edit of the
# catalog (a model changed in Studio, say). RC_LLM_CATALOG_REFUSAL says why
# the catalog cannot be used, and rc 1; empty, and rc 0, when it can.
rc_llm_catalog_reload() {
    local catalog
    RC_LLM_CATALOG_REFUSAL=""
    if ! declare -F lc_validate >/dev/null 2>&1; then
        # shellcheck source=llm-catalog.sh
        source "$_RC_LIB_DIR/llm-catalog.sh"
    fi
    catalog="$(lc_catalog_path)"
    if [[ ! -e "$catalog" ]]; then
        RC_LLM_CATALOG_REFUSAL=$(cct_home_unmigrated_note "$catalog") || RC_LLM_CATALOG_REFUSAL="there is no LLM catalog at $catalog"
    elif ! lc_validate "$catalog" >/dev/null 2>&1; then
        RC_LLM_CATALOG_REFUSAL="the LLM catalog at $catalog is not valid (cct llm validate)"
    fi
    [[ -z "$RC_LLM_CATALOG_REFUSAL" ]]
}

# _rc_llm_tuple_fields <llm>@<binding>: the fields an llm profile's identity
# tuple takes from the catalog as this shell parsed it last, derived as
# _rc_derive_llm derives them and in rc_profile_tuple's form:
# [backend, provider, model, data_policy, credential, endpoint]. rc 1 when
# the target is not in the catalog.
_rc_llm_tuple_fields() {
    local llm="${1%@*}" binding="${1#*@}" h prov model dp mode cred ep="none" e v
    lc_has "llms.$llm" && lc_has "bindings.$binding" || return 1
    h=$(lc_get "bindings.$binding" harness) || return 1
    prov=$(lc_get "llms.$llm" provider) || return 1
    model=$(lc_get "llms.$llm" model) || model=""
    dp=$(lc_get "providers.$prov" data_policy) || dp=""
    mode=$(lc_get "providers.$prov" credential_mode) || mode=""
    if [[ "$mode" == env ]]; then cred="env:$(lc_get "providers.$prov" credential_env)"; else cred="mode:$mode"; fi
    if e=$(lc_get "bindings.$binding" endpoint); then
        if v=$(lc_get "endpoints.$e" base_url); then ep="url:$v"
        elif v=$(lc_get "endpoints.$e" base_url_env); then ep="urlenv:$v"; fi
    fi
    jq -nc --arg h "$h" --arg p "$prov" --arg m "$model" --arg dp "$dp" --arg c "$cred" --arg e "$ep" \
        '[$h, $p, $m, $dp, $c, $e]'
}

# rc_llm_gates_refresh <effective-json> [project-dir] [catalog-refusal]:
# the effective policy with each llm profile's gate computed again, as
# rc_effective computes it, for a selection made after the policy was
# composed: a run can outlast a target's test or an edit of the catalog, or
# see a test pass (#400 S10; the owner's ruling of 2026-12-06). The caller
# reads the catalog again first (rc_llm_catalog_reload) and passes its
# refusal, which refuses every llm profile. A profile whose catalog entry
# now gives its tuple other fields is refused for the rest of the run, which
# keeps the record it started with (the owner's ruling of 2026-12-07). The
# rest of the document is unchanged.
rc_llm_gates_refresh() {
    local eff="$1" project="${2:-}" refusal="${3:-}" g="{}" id tgt backend gate started now
    if [[ "$(jq -r '(.llm_targets // {}) | length' <<< "$eff")" == "0" ]]; then
        printf '%s\n' "$eff"
        return 0
    fi
    while IFS=$'\t' read -r id tgt backend; do
        [[ -z "$id" ]] && continue
        started=$(jq -c --arg id "$id" '.candidates[] | select(.[0] == $id) | [.[1], .[2], .[3], .[9], .[10], .[11]]' <<< "$eff")
        if [[ -n "$refusal" ]]; then
            gate="refused${RC_US}${refusal}"
        elif now=$(_rc_llm_tuple_fields "$tgt") && [[ "$now" != "$started" ]]; then
            gate="refused${RC_US}its catalog entry changed during the run ($(jq -rn --argjson s "$started" --argjson n "$now" \
                '["backend", "provider", "model", "data_policy", "credential", "endpoint"] as $k
                 | [range(0; 6) as $i | select($s[$i] != $n[$i]) | "\($k[$i]) was \($s[$i]), now \($n[$i])"]
                 | join("; ")')); the run keeps the record it started with, so the next run takes the edit"
        else
            gate=$(_rc_llm_gate "$backend" "$tgt" "$project")
        fi
        g=$(jq -c --arg id "$id" --arg s "${gate%%"$RC_US"*}" --arg r "${gate#*"$RC_US"}" \
            '. + {($id): {state: $s, reason: $r}}' <<< "$g")
    done < <(jq -r '(.llm_targets // {}) as $t | .candidates[] | select($t[.[0]] != null) | [.[0], $t[.[0]], .[1]] | @tsv' <<< "$eff")
    jq -c --argjson g "$g" '.llm_gates = $g' <<< "$eff"
}

# rc_llm_target <idx>: the <llm>@<binding> a profile names, or rc 1.
rc_llm_target() {
    local rec
    while IFS= read -r rec; do
        [[ -z "$rec" ]] && continue
        if [[ "${rec%%"$RC_US"*}" == "$1" ]]; then printf '%s\n' "${rec#*"$RC_US"}"; return 0; fi
    done <<< "$RC_LLM_TARGETS"
    return 1
}

# ── accessors over RC_PARSED ─────────────────────────────────────────
rc_get() {  # <ctx> <key> -> value (empty + rc 1 when absent)
    local rec
    while IFS= read -r rec; do
        [[ -z "$rec" ]] && continue
        local c="${rec%%"$RC_US"*}" rest="${rec#*"$RC_US"}"
        local k="${rest%%"$RC_US"*}" rest2="${rest#*"$RC_US"}"
        local v="${rest2#*"$RC_US"}"
        if [[ "$c" == "$1" && "$k" == "$2" ]]; then printf '%s' "$v"; return 0; fi
    done <<< "$RC_PARSED"
    return 1
}

rc_type() {  # <ctx> <key> -> type
    local rec
    while IFS= read -r rec; do
        [[ -z "$rec" ]] && continue
        local c="${rec%%"$RC_US"*}" rest="${rec#*"$RC_US"}"
        local k="${rest%%"$RC_US"*}" rest2="${rest#*"$RC_US"}"
        local t="${rest2%%"$RC_US"*}"
        if [[ "$c" == "$1" && "$k" == "$2" ]]; then printf '%s' "$t"; return 0; fi
    done <<< "$RC_PARSED"
    return 1
}

rc_keys() {  # <ctx> -> newline list of keys
    local rec
    while IFS= read -r rec; do
        [[ -z "$rec" ]] && continue
        local c="${rec%%"$RC_US"*}" rest="${rec#*"$RC_US"}"
        [[ "$c" == "$1" ]] && printf '%s\n' "${rest%%"$RC_US"*}"
    done <<< "$RC_PARSED"
}

rc_route_classes() {  # -> newline list of declared route-class names
    local rec
    while IFS= read -r rec; do
        [[ -z "$rec" ]] && continue
        local c="${rec%%"$RC_US"*}"
        [[ "$c" == route_classes.* ]] && printf '%s\n' "${c#route_classes.}"
    done <<< "$RC_PARSED" | sort -u
}

rc_array_elems() {  # <ctx> <key> -> newline list of array elements
    local v
    v=$(rc_get "$1" "$2") || return 1
    [[ -z "$v" ]] && return 0
    printf '%s' "$v" | tr "$RC_RS" '\n'
}

rc_index_of() {  # <profile-id> -> index (rc 1 when absent)
    local i=0
    while [[ $i -lt $RC_PROFILE_COUNT ]]; do
        if [[ "$(rc_get "profiles.$i" id 2>/dev/null)" == "$1" ]]; then
            printf '%s' "$i"; return 0
        fi
        i=$((i+1))
    done
    return 1
}

_rc_in_list() {  # <needle> <space-separated list>
    local x
    for x in $2; do [[ "$x" == "$1" ]] && return 0; done
    return 1
}

# ── defense-in-depth secret scan (decision 3) ────────────────────────
# Catches obvious value-shaped secrets in ANY field. Not complete
# secret detection — the structural boundary above is the guarantee.
rc_secretish() {  # <value> -> 0 when the value looks like a secret
    ct_secretish "$1"
}

# ── validate ─────────────────────────────────────────────────────────
# rc_validate <file>
# Prints one named violation per line (grammar first, then semantic);
# exit 0 = valid, 1 = violations, 2 = unreadable file.
rc_validate() {
    local file="$1" bad=0
    [[ -r "$file" ]] || { echo "routing.toml: cannot read '$file'"; return 2; }
    rc_parse "$file" || true
    if [[ -n "$RC_ERRORS" ]]; then
        printf '%s' "$RC_ERRORS" | sed 's/^/routing.toml: /'
        bad=1
    fi
    if [[ -n "${RC_LLM_ERRORS:-}" ]]; then
        printf '%s' "$RC_LLM_ERRORS" | sed 's/^/routing.toml: /'
        bad=1
    fi

    local viol
    viol() { echo "routing.toml: $1"; bad=1; }

    # root
    local sv
    if sv=$(rc_get root schema_version); then
        [[ "$sv" == "1" ]] || viol "schema_version $sv is not supported (this build implements 1)"
    else
        viol "schema_version = 1 is required before the first table"
    fi

    # secret scan over every parsed string / array element
    local rec
    while IFS= read -r rec; do
        [[ -z "$rec" ]] && continue
        local c="${rec%%"$RC_US"*}" rest="${rec#*"$RC_US"}"
        local k="${rest%%"$RC_US"*}" rest2="${rest#*"$RC_US"}"
        local t="${rest2%%"$RC_US"*}" v="${rest2#*"$RC_US"}"
        local e
        if [[ "$t" == "array" ]]; then
            while IFS= read -r e; do
                [[ -n "$e" ]] && rc_secretish "$e" && viol "[$c] $k: a value-shaped secret is never accepted in the registry (reference credentials by environment-variable NAME)"
            done <<< "$(printf '%s' "$v" | tr "$RC_RS" '\n')"
        elif [[ "$t" == "string" ]]; then
            rc_secretish "$v" && viol "[$c] $k: a value-shaped secret is never accepted in the registry (reference credentials by environment-variable NAME)"
        fi
    done <<< "$RC_PARSED"

    # [policy]
    local k
    while IFS= read -r k; do
        [[ -z "$k" ]] && continue
        if _rc_in_list "$k" "$RC_POLICY_FUTURE_KEYS"; then
            viol "[policy] '$k' is not implemented by an owning increment — a key nothing enforces is refused, never accepted as inert configuration"
        elif ! _rc_in_list "$k" "$RC_POLICY_KEYS"; then
            viol "[policy] unknown key '$k'"
        fi
    done <<< "$(rc_keys policy)"
    local pv
    if pv=$(rc_get policy enabled); then
        [[ "$(rc_type policy enabled)" == "bool" ]] || viol "[policy] enabled must be a boolean"
    fi
    if pv=$(rc_get policy healthy_probes_required); then
        [[ "$(rc_type policy healthy_probes_required)" == "int" && "$pv" -ge 1 ]] \
            || viol "[policy] healthy_probes_required must be an integer >= 1"
    fi
    if pv=$(rc_get policy minimum_profile_dwell_sec); then
        [[ "$(rc_type policy minimum_profile_dwell_sec)" == "int" && "$pv" -ge 0 ]] \
            || viol "[policy] minimum_profile_dwell_sec must be an integer >= 0"
    fi
    if pv=$(rc_get policy failback); then
        [[ "$(rc_type policy failback)" == "string" && ( "$pv" == "auto" || "$pv" == "operator" ) ]] \
            || viol "[policy] failback must be 'auto' or 'operator'"
    fi

    # [route_classes.*]
    local cls
    while IFS= read -r cls; do
        [[ -z "$cls" ]] && continue
        while IFS= read -r k; do
            [[ -z "$k" ]] && continue
            [[ "$k" == "tier_order" ]] || viol "[route_classes.$cls] unknown key '$k'"
        done <<< "$(rc_keys "route_classes.$cls")"
        if [[ "$(rc_type "route_classes.$cls" tier_order 2>/dev/null)" != "array" ]]; then
            viol "[route_classes.$cls] tier_order must be an array of tiers"
        else
            local seen=" " tier n=0
            while IFS= read -r tier; do
                [[ -z "$tier" ]] && continue
                n=$((n+1))
                _rc_in_list "$tier" "$RC_TIERS" || viol "[route_classes.$cls] tier_order references unknown tier '$tier' (tiers are closed: $RC_TIERS)"
                [[ "$seen" == *" $tier "* ]] && viol "[route_classes.$cls] tier_order repeats '$tier'"
                seen="$seen$tier "
            done <<< "$(rc_array_elems "route_classes.$cls" tier_order)"
            [[ "$n" -eq 0 ]] && viol "[route_classes.$cls] tier_order must not be empty"
        fi
    done <<< "$(rc_route_classes)"

    # [[profiles]]
    local i=0 ids=$'\n' id v
    while [[ $i -lt $RC_PROFILE_COUNT ]]; do
        local ctx="profiles.$i" label
        id=$(rc_get "$ctx" id 2>/dev/null) || id=""
        label="profile #$((i+1))${id:+ ('$id')}"
        while IFS= read -r k; do
            [[ -z "$k" ]] && continue
            _rc_in_list "$k" "$RC_PROFILE_REQUIRED $RC_PROFILE_OPTIONAL" || viol "$label: unknown key '$k'"
        done <<< "$(rc_keys "$ctx")"
        local named_llm=0
        rc_get "$ctx" llm >/dev/null 2>&1 && named_llm=1
        for k in $RC_PROFILE_REQUIRED; do
            # A profile that names an llm takes these from the catalog;
            # one the catalog could not give is already named.
            if [[ $named_llm -eq 1 ]] && _rc_in_list "$k" "$RC_LLM_DERIVED"; then continue; fi
            rc_get "$ctx" "$k" >/dev/null 2>&1 || viol "$label: missing required key '$k'"
        done
        if [[ -n "$id" ]]; then
            [[ "$id" =~ ^[a-z0-9][a-z0-9._-]*$ ]] || viol "$label: id must be lowercase [a-z0-9._-]"
            if [[ "$ids" == *$'\n'"$id"$'\n'* ]]; then viol "duplicate profile id '$id'"; else ids="${ids}${id}"$'\n'; fi
        fi
        if v=$(rc_get "$ctx" backend); then
            _rc_in_list "$v" "$RC_BACKENDS" || viol "$label: backend '$v' is not a known harness backend ($RC_BACKENDS)"
        fi
        if v=$(rc_get "$ctx" capability_tier); then
            _rc_in_list "$v" "$RC_TIERS" || viol "$label: capability_tier '$v' is not a tier (tiers are closed: $RC_TIERS)"
        fi
        if v=$(rc_get "$ctx" priority); then
            [[ "$(rc_type "$ctx" priority)" == "int" && "$v" -gt 0 ]] || viol "$label: priority must be a positive integer"
        fi
        if v=$(rc_get "$ctx" context_limit); then
            [[ "$(rc_type "$ctx" context_limit)" == "int" && "$v" -gt 0 ]] || viol "$label: context_limit must be a positive integer (tokens); omit the key when the window is undeclared — 0 or a negative value is not 'unlimited'"
        fi
        if rc_get "$ctx" roles >/dev/null 2>&1; then
            if [[ "$(rc_type "$ctx" roles)" != "array" ]]; then
                viol "$label: roles must be an array"
            else
                local role n=0
                while IFS= read -r role; do
                    [[ -z "$role" ]] && continue
                    n=$((n+1))
                    _rc_in_list "$role" "$RC_ROLES" || viol "$label: unknown role '$role' (roles: $RC_ROLES)"
                done <<< "$(rc_array_elems "$ctx" roles)"
                [[ "$n" -eq 0 ]] && viol "$label: roles must not be empty"
            fi
        fi
        if v=$(rc_get "$ctx" data_policy); then
            _rc_in_list "$v" "$RC_DATA_POLICIES" || viol "$label: data_policy '$v' is not accepted ($RC_DATA_POLICIES)"
        fi
        local has_mode=0 has_env=0
        rc_get "$ctx" credential_mode >/dev/null 2>&1 && has_mode=1
        rc_get "$ctx" credential_env  >/dev/null 2>&1 && has_env=1
        [[ $((has_mode + has_env)) -eq 1 || $named_llm -eq 1 ]] || viol "$label: exactly one of credential_mode | credential_env is required (references only — never values)"
        if [[ $has_env -eq 1 ]]; then
            v=$(rc_get "$ctx" credential_env)
            [[ "$v" =~ ^[A-Z_][A-Z0-9_]*$ ]] || viol "$label: credential_env must be an environment-variable NAME ([A-Z_][A-Z0-9_]*)"
        fi
        local has_url=0 has_url_env=0
        rc_get "$ctx" base_url     >/dev/null 2>&1 && has_url=1
        rc_get "$ctx" base_url_env >/dev/null 2>&1 && has_url_env=1
        [[ $((has_url + has_url_env)) -le 1 ]] || viol "$label: at most one of base_url | base_url_env"
        if [[ $has_url -eq 1 ]]; then
            v=$(rc_get "$ctx" base_url)
            [[ "$v" =~ ^https?:// ]] || viol "$label: base_url must be an absolute http(s) URL"
        fi
        if [[ $has_url_env -eq 1 ]]; then
            v=$(rc_get "$ctx" base_url_env)
            [[ "$v" =~ ^[A-Z_][A-Z0-9_]*$ ]] || viol "$label: base_url_env must be an environment-variable NAME ([A-Z_][A-Z0-9_]*)"
        fi
        i=$((i+1))
    done

    # cross-references
    if v=$(rc_get policy preferred_profile); then
        [[ "$ids" == *$'\n'"$v"$'\n'* ]] || viol "[policy] preferred_profile '$v' does not name a declared profile"
    fi

    [[ $bad -eq 0 ]]
}

# ── effective policy (#248 T4, plan decision 4) ──────────────────────
# rc_profile_tuple <idx> — the COMPLETE EXECUTABLE IDENTITY of one
# registry profile as CANONICAL compact JSON. The monotonic subset
# invariant compares THESE, not friendly ids: a candidate is what it
# executes as (backend+provider+model+tier+pool+credential reference+
# endpoint reference+roles+tool profile+data policy), so no
# composition step can keep an id while changing what it runs.
# Canonical means COLLISION-FREE, not merely deterministic: a naive
# delimiter join would let two structurally different candidates
# compare equal when a field carries the delimiter — JSON gives
# unambiguous boundaries and escaping. `roles` is semantically a SET
# (order carries no routing meaning) and is sorted/uniqued before
# serialization.
rc_profile_tuple() {
    local ctx="profiles.$1" cred ep roles_json
    if cred=$(rc_get "$ctx" credential_mode 2>/dev/null); then cred="mode:$cred"
    elif cred=$(rc_get "$ctx" credential_env 2>/dev/null); then cred="env:$cred"
    else cred="none"; fi
    if ep=$(rc_get "$ctx" base_url 2>/dev/null); then ep="url:$ep"
    elif ep=$(rc_get "$ctx" base_url_env 2>/dev/null); then ep="urlenv:$ep"
    else ep="none"; fi
    roles_json=$(rc_array_elems "$ctx" roles | sort -u | jq -R . | jq -sc .)
    jq -nc \
        --arg id "$(rc_get "$ctx" id)" --arg backend "$(rc_get "$ctx" backend)" \
        --arg provider "$(rc_get "$ctx" provider)" --arg model "$(rc_get "$ctx" model)" \
        --arg tier "$(rc_get "$ctx" capability_tier)" \
        --argjson priority "$(rc_get "$ctx" priority)" \
        --arg pool "$(rc_get "$ctx" quota_pool)" --argjson roles "$roles_json" \
        --arg tool "$(rc_get "$ctx" tool_profile)" --arg dp "$(rc_get "$ctx" data_policy)" \
        --arg cred "$cred" --arg ep "$ep" \
        '[$id, $backend, $provider, $model, $tier, $priority, $pool, $roles, $tool, $dp, $cred, $ep]'
}

# rc_identity_digest <idx> — sha256 over the canonical tuple bytes.
#
# The tuple is the COMPLETE EXECUTABLE IDENTITY, which makes its digest
# exactly the right KEY for a context-limit observation (#109 increment
# F, plan decision D1): the digest changes the moment provider, model,
# endpoint reference, credential reference, backend, tier, pool, roles,
# tool profile or data policy change, so an observation stops applying
# BY CONSTRUCTION rather than by a staleness rule someone must
# remember to write. Note that `context_limit` is deliberately NOT in
# the tuple — a declared window is a capability attribute, not part of
# what a profile executes as, and two profiles differing only in a
# declared window must remain the same identity.
# The digest binds the RESOLVED endpoint, not merely the
# environment-variable NAME. `base_url_env = "CCT_LOCAL_URL"` is the
# same tuple whether that variable points at one vLLM server or
# another, so a name-only digest would let a context observation made
# against server A silently govern server B. Resolving it here — and
# ONLY here, never in rc_profile_tuple — keeps the executable-identity
# tuple environment-independent (the monotonic subset invariant
# depends on that) while making the OBSERVATION key environment-aware,
# which is what FR-F7 actually requires.
#
# The resolved value is hashed, never stored or journaled. base_url_env
# names an endpoint variable, not a credential one; nothing here reads
# credential_env.
rc_identity_digest() {
    local ctx="profiles.$1" epvar epres=""
    if epvar=$(rc_get "$ctx" base_url_env 2>/dev/null); then
        eval "epres=\${$epvar-}"
    fi
    { rc_profile_tuple "$1"; printf '\x1fresolved_endpoint=%s' "$epres"; } \
        | { command -v shasum >/dev/null 2>&1 && shasum -a 256 || sha256sum; } \
        | cut -d' ' -f1
}

# rc_effective <registry-file> <automation-json-file|-> [project-dir]
# The most-restrictive combination of the two layers:
#   - refuses to compose over an invalid registry;
#   - re-checks (defense in depth) that the repo routing block carries
#     ONLY the closed restriction keys — a merge must never consume a
#     block the standalone validator would refuse;
#   - enabled = user [policy].enabled AND repo routing.enabled (each
#     defaulting true when absent — the registry's presence is the
#     user's opt-in, an absent repo block is no restriction); when the
#     effective policy is DISABLED the candidate set is EMPTY;
#   - candidates = registry profiles ∩ repo allowed_profiles (absent =
#     all), each emitted as its full executable-identity tuple;
#   - a repo-listed id the registry does not define, and a
#     default_task_route naming no registry route class, are NAMED
#     violations — a typo must never silently widen or narrow policy.
# Output: violations (exit 1) or the effective JSON document (exit 0).
rc_effective() {
    local reg="$1" repo="$2" project="${3:-}" bad=0
    local viol
    viol() { echo "effective-policy: $1"; bad=1; }

    if ! rc_validate "$reg" >/dev/null 2>&1; then
        viol "the registry does not validate — refusing to compose an effective policy over an invalid registry (run: cct routing validate)"
        echo ""
        return 1
    fi
    rc_parse "$reg" || true

    local rblock="null"
    if [[ "$repo" != "-" ]]; then
        [[ -r "$repo" ]] || { viol "cannot read '$repo'"; return 1; }
        rblock=$(jq -c '.routing // null' "$repo" 2>/dev/null) || { viol "'$repo' is not valid JSON"; return 1; }
    fi
    if [[ "$rblock" != "null" ]]; then
        local k
        for k in $(jq -r 'keys[]' <<< "$rblock" 2>/dev/null); do
            case "$k" in
                enabled|allowed_profiles|default_task_route) ;;
                tier2) ;;     # promoted with #254 T6 (restriction-only; validated below)
                recovery) ;;  # promoted with #257 D T3 (restriction-only; validated below)
                *) viol "the repo routing block carries a non-restriction key '$k' — a repository can narrow user routing authority, never create it (validate-automation-config refuses this block)" ;;
            esac
        done
    fi
    [[ $bad -ne 0 ]] && return 1

    # both-layers-enable
    local u_en r_en enabled=true
    u_en=$(rc_get policy enabled 2>/dev/null) || u_en="true"
    # NB: jq's // would turn an explicit false back into true (it
    # treats false as empty) — the null test must be explicit.
    r_en=$(jq -r 'if . == null or (.enabled == null) then "true" else (.enabled | tostring) end' <<< "$rblock")
    [[ "$u_en" == "true" && "$r_en" == "true" ]] || enabled=false

    # allowed set = intersection; unknown repo ids are NAMED
    local allowed="" i id
    local repo_ids
    repo_ids=$(jq -r 'if . == null or (.allowed_profiles == null) then "" else .allowed_profiles[] end' <<< "$rblock")
    if [[ -n "$repo_ids" ]]; then
        local rid found
        while IFS= read -r rid; do
            [[ -z "$rid" ]] && continue
            found=false
            i=0
            while [[ $i -lt $RC_PROFILE_COUNT ]]; do
                [[ "$(rc_get "profiles.$i" id)" == "$rid" ]] && found=true
                i=$((i+1))
            done
            [[ "$found" == "true" ]] || viol "repo allowed_profiles names '$rid', which the user registry does not define — refusing to guess (a typo must not silently change policy)"
        done <<< "$repo_ids"
    fi
    # default route class must exist in the registry
    local dtr
    dtr=$(jq -r 'if . == null then "" else (.default_task_route // "") end' <<< "$rblock")
    if [[ -n "$dtr" ]]; then
        rc_route_classes | grep -qx "$dtr" || viol "repo default_task_route '$dtr' names no route class in the user registry"
    fi
    [[ $bad -ne 0 ]] && return 1

    # emit the effective document: full tuples, empty when disabled.
    # context_limits (id -> declared tokens) and identities (id ->
    # execution-identity digest) ride BESIDE the tuples (#109 increment
    # F, plan decision D1) — the tuple itself is never widened, because
    # it is the executable identity the monotonic subset invariant
    # compares. An id absent from context_limits is UNDECLARED.
    # llm_targets (id -> <llm>@<binding>) and llm_gates (id -> the target's
    # compatibility state and reason) ride beside them too, for a profile
    # that names an LLM catalog target (#400 FR-25; the owner's rulings of
    # 2026-12-03): selection skips one whose target is not supported, and
    # the launch passes the target as --llm.
    local out="[]" climits="{}" idents="{}" llmt="{}" llmg="{}" tgt gate
    if [[ "$enabled" == "true" ]]; then
        i=0
        while [[ $i -lt $RC_PROFILE_COUNT ]]; do
            id=$(rc_get "profiles.$i" id)
            if [[ -z "$repo_ids" ]] || grep -qx "$id" <<< "$repo_ids"; then
                out=$(jq -c --argjson t "$(rc_profile_tuple "$i")" '. + [$t]' <<< "$out")
                idents=$(jq -c --arg id "$id" --arg d "$(rc_identity_digest "$i")" \
                    '. + {($id): $d}' <<< "$idents")
                if tgt=$(rc_llm_target "$i"); then
                    gate=$(_rc_llm_gate "$(rc_get "profiles.$i" backend)" "$tgt" "$project")
                    llmt=$(jq -c --arg id "$id" --arg t "$tgt" '. + {($id): $t}' <<< "$llmt")
                    llmg=$(jq -c --arg id "$id" --arg s "${gate%%"$RC_US"*}" --arg r "${gate#*"$RC_US"}" \
                        '. + {($id): {state: $s, reason: $r}}' <<< "$llmg")
                fi
                local cl
                if cl=$(rc_get "profiles.$i" context_limit 2>/dev/null); then
                    climits=$(jq -c --arg id "$id" --argjson v "$cl" '. + {($id): $v}' <<< "$climits")
                fi
            fi
            i=$((i+1))
        done
    fi
    # tier2 delegation (#254 T6, promoted refused->implemented->tested):
    # RESTRICTION-ONLY — a repository may FORBID Tier-2 delegation
    # (routing.tier2.delegation_enabled = false); it can never widen
    # what the user registry permits. Absent (and explicit true) mean
    # "not restricted". The explicit-null discipline mirrors `enabled`
    # (jq's // would turn an explicit false back into true).
    local t2_allowed=true
    if [[ "$(jq -r 'if . == null or (.tier2 == null) or (.tier2.delegation_enabled == null) then "true" else (.tier2.delegation_enabled | tostring) end' <<< "$rblock")" == "false" ]]; then
        t2_allowed=false
    fi

    # recovery wake (#257 D T3, promoted refused->implemented->tested):
    # RESTRICTION-ONLY — a repository may FORBID `routing tick --wake`
    # from relaunching its own parked routed runs
    # (routing.recovery.wake_enabled = false). Same explicit-null
    # discipline as `enabled` and tier2.
    local wake_allowed=true
    if [[ "$(jq -r 'if . == null or (.recovery == null) or (.recovery.wake_enabled == null) then "true" else (.recovery.wake_enabled | tostring) end' <<< "$rblock")" == "false" ]]; then
        wake_allowed=false
    fi
    local auto_failback_allowed=true
    if [[ "$(jq -r 'if . == null or (.recovery == null) or (.recovery.auto_failback_enabled == null) then "true" else (.recovery.auto_failback_enabled | tostring) end' <<< "$rblock")" == "false" ]]; then
        auto_failback_allowed=false
    fi

    jq -n --argjson en "$([[ "$enabled" == "true" ]] && echo true || echo false)" \
          --argjson cands "$out" --arg dtr "$dtr" \
          --argjson t2 "$([[ "$t2_allowed" == "true" ]] && echo true || echo false)" \
          --argjson wk "$([[ "$wake_allowed" == "true" ]] && echo true || echo false)" \
          --argjson af "$([[ "$auto_failback_allowed" == "true" ]] && echo true || echo false)" \
          --argjson cl "$climits" --argjson idm "$idents" \
          --argjson lt "$llmt" --argjson lg "$llmg" \
          '{enabled: $en, candidates: $cands,
            default_task_route: (if $dtr == "" then null else $dtr end),
            tier2_delegation_allowed: $t2, wake_allowed: $wk,
            auto_failback_allowed: $af,
            context_limits: $cl, identities: $idm}
           + (if ($lt | length) > 0 then {llm_targets: $lt, llm_gates: $lg} else {} end)'
}

# rc_wake_allowed <effective-json> — THE shared read of the promoted
# recovery restriction (#257 D T3). Explicit-null discipline: an
# explicit false must stay false (jq's // would widen it to true).
rc_wake_allowed() {
    jq -r 'if .wake_allowed == null then true else .wake_allowed end' <<< "$1"
}

rc_auto_failback_allowed() {
    jq -r 'if .auto_failback_allowed == null then true else .auto_failback_allowed end' <<< "$1"
}

rc_healthy_probes_required() {
    local v
    v=$(rc_get policy healthy_probes_required 2>/dev/null || echo "")
    printf '%s\n' "${v:-$RC_HEALTHY_PROBES_REQUIRED_DEFAULT}"
}

rc_minimum_profile_dwell_sec() {
    local v
    v=$(rc_get policy minimum_profile_dwell_sec 2>/dev/null || echo "")
    printf '%s\n' "${v:-$RC_MINIMUM_PROFILE_DWELL_SEC_DEFAULT}"
}

rc_failback_policy() {
    local v
    v=$(rc_get policy failback 2>/dev/null || echo "")
    printf '%s\n' "${v:-$RC_FAILBACK_DEFAULT}"
}

# rc_tier2_allowed <effective-json> — THE shared read of the promoted
# tier2 restriction (#254 T6), used by the CLI's task-addressed
# explain AND the supervisor's --delegate refusal so the two surfaces
# can never drift. Explicit-null discipline: an explicit false must
# stay false (jq's // would silently widen it back to true).
rc_tier2_allowed() {
    jq -r 'if .tier2_delegation_allowed == null then true else .tier2_delegation_allowed end' <<< "$1"
}
