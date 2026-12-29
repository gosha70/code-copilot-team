#!/usr/bin/env bash
# review-verdict.sh — the ONE verdict parser for every review runner.
#
# Both runners capture providers with `bash -c "$cmd" 2>&1`, so a CLI that
# echoes its prompt (codex exec does) merges the review REQUEST into the
# stream that gets parsed. Stream ordering across the two file descriptors
# is not a contract: the echo can land before, after, or interleaved with
# the answer. Position-based rules ("first block", "last block") are
# therefore all unsound — a request that is parseable at all is a forged
# verdict waiting for the buffering to change.
#
# The contract instead makes the request UNPARSEABLE by construction:
#
#   a verdict block is the line `### Verdict` (alone), followed — after
#   any blank lines — by a line holding exactly one bare word: PASS,
#   FAIL, or INCONCLUSIVE, and nothing else.
#
# Request text describes that shape in prose and never instantiates it, so
# echoing the request in full yields no verdict at all, at any position.
# When several valid blocks are present (a provider that duplicates its own
# answer) the LAST wins; duplicates agree, so the choice is immaterial.
#
# Callers MUST treat empty output as INCONCLUSIVE — never as PASS.
# tests/test-review-loop.sh and tests/test-peer-review.sh cover both
# runners, including a mock that echoes the real request verbatim.

rv_extract_verdict() {
    # rv_extract_verdict <captured-output> — PASS|FAIL|INCONCLUSIVE, or empty
    printf '%s\n' "${1:-}" | awk '
        # Heading alone on its line. A trailing colon is tolerated; a
        # verdict word on the SAME line is deliberately not a match, so
        # "### Verdict: PASS, FAIL, or INCONCLUSIVE" in prose cannot arm
        # the parser.
        /^[[:space:]]*###[[:space:]]+[Vv]erdict[[:space:]]*:?[[:space:]]*$/ {
            seeking = 1
            next
        }
        seeking {
            line = $0
            gsub(/^[[:space:]]+|[[:space:]]+$/, "", line)
            if (line == "") next          # blank lines after the heading are fine
            gsub(/^[*`_]+|[*`_]+$/, "", line)   # tolerate **PASS**, `PASS`, _PASS_
            up = toupper(line)
            if (up == "PASS" || up == "FAIL" || up == "INCONCLUSIVE") {
                verdict = up
            }
            # Anything else — prose, an example with placeholders, a
            # sentence listing the options — ends this block WITHOUT
            # recording a verdict. That is what makes an echoed request
            # inert regardless of where it lands in the stream.
            seeking = 0
        }
        END { if (verdict != "") print verdict }
    '
}

# ── Model identity, R3 mapping and session transcripts (#667) ──
# Shared by both runners so the rules are the same in every review path.

# rv_normalize_model_list <raw>: comma-separated model names normalised for
# identity comparison: case, whitespace, bracketed suffixes ([1m]), provider
# prefixes (a/b, vendor.model), separators (., _ -> -), and trailing date
# suffixes (-YYYYMMDD, -YYYY-MM-DD, -YYYY-MM). Unique, sorted, comma-joined.
rv_normalize_model_list() {
    local prev m
    printf '%s\n' "${1:-}" | tr ',' '\n' | while IFS= read -r raw; do
        m=$(printf '%s' "$raw" | tr '[:upper:]' '[:lower:]' \
            | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')
        [[ -n "$m" ]] || continue
        m=$(printf '%s' "$m" | sed -E 's/\[[^]]*\]//g')
        m="${m##*/}"
        m=$(printf '%s' "$m" | sed -E 's/^([a-z0-9-]+\.)*(anthropic|openai|deepseek|qwen|google|gemini|meta|mistralai|mistral|cohere|ollama|azure|bedrock|vertex|openrouter|vllm|lmstudio)[.:]+//')
        m=$(printf '%s' "$m" | sed -E 's/[._]+/-/g; s/-+/-/g; s/^-+//; s/-+$//')
        prev=""
        while [[ "$m" != "$prev" ]]; do
            prev="$m"
            m=$(printf '%s' "$m" | sed -E 's/-(20[0-9]{2})-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])$//; s/-(20[0-9]{2})(0[1-9]|1[0-2])(0[1-9]|[12][0-9]|3[01])$//; s/-(20[0-9]{2})(0[1-9]|1[0-2])$//')
        done
        [[ -n "$m" ]] || continue
        printf '%s\n' "$m"
    done | sort -u | paste -sd, -
}

# rv_models_may_be_same <a> <b>: true when any normalised name in a and b
# is the same, or one is a prefix of the other at a '-' boundary — two names
# that may be the same model are treated as the same (refuse).
rv_models_may_be_same() {
    local a b x y
    a=$(rv_normalize_model_list "${1:-}")
    b=$(rv_normalize_model_list "${2:-}")
    [[ -n "$a" && -n "$b" ]] || return 1
    local IFS=,
    for x in $a; do
        for y in $b; do
            [[ -n "$x" && -n "$y" ]] || continue
            [[ "$x" == "$y" ]] && return 0
            [[ "$y" == "$x"-* || "$x" == "$y"-* ]] && return 0
        done
    done
    return 1
}

# rv_phase_r3_state <project> <feature_id> <phase_num>: prints r3 | safe |
# unknown. Mapping follows the driver's enumerate_phases: the Nth
# '## US<n>:' group counted by position (the heading's number is not the
# phase number). A config phases override, a missing phase number, a
# missing tasks.md or a missing group prints unknown — callers refuse the
# owner exception on unknown, never opening it.
rv_phase_r3_state() {
    local proj="$1" fid="$2" pnum="${3:-}" snap cfg tasks="" d text
    [[ -n "$fid" ]] || { echo unknown; return 0; }
    snap="$proj/.cct/auto-build/$fid/config.snapshot.json"
    if [[ -f "$snap" ]]; then
        if ! jq -e '(.phases.phases // []) | length == 0' "$snap" >/dev/null 2>&1; then
            echo unknown; return 0
        fi
    else
        for cfg in "$proj/specs/$fid/automation.json" "$proj/specs/pitches/$fid/automation.json"; do
            [[ -f "$cfg" ]] || continue
            if ! jq -e '(.phases.phases // []) | length == 0' "$cfg" >/dev/null 2>&1; then
                echo unknown; return 0
            fi
        done
    fi
    [[ "$pnum" =~ ^[1-9][0-9]*$ ]] || { echo unknown; return 0; }
    for d in "$proj/specs/$fid" "$proj/specs/pitches/$fid"; do
        [[ -f "$d/tasks.md" ]] && { tasks="$d/tasks.md"; break; }
    done
    [[ -n "$tasks" ]] || { echo unknown; return 0; }
    text=$(awk -v want="$pnum" '
        /^## US[0-9]+:/ { n += 1; on = (n == want + 0) }
        on { print }
    ' "$tasks")
    [[ -n "$text" ]] || { echo unknown; return 0; }
    if grep -qiE '(^|[^A-Za-z0-9_])R3([^A-Za-z0-9_]|$)' <<< "$text"; then
        echo r3
    else
        echo safe
    fi
}

# rv_session_transcript_model <session_id>: the model of the latest
# assistant message in that Claude Code session's transcript, under
# ${CLAUDE_CONFIG_DIR:-$HOME/.claude}/projects/*/<session-id>.jsonl; nothing
# when the id, transcript or model is unavailable.
rv_session_transcript_model() {
    local sid="${1:-}" base f m
    [[ -n "$sid" && "$sid" != */* && "$sid" != *..* ]] || return 0
    base="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/projects"
    [[ -d "$base" ]] || return 0
    f=$(find "$base" -mindepth 2 -maxdepth 2 -type f -name "$sid.jsonl" 2>/dev/null | head -1)
    [[ -n "$f" && -f "$f" ]] || return 0
    m=$(jq -r 'select(.type == "assistant"
                    and ((.message.model? // "") | type) == "string"
                    and ((.message.model? // "") | length) > 0
                    and ((.message.model? // "") | startswith("<") | not))
                | .message.model' "$f" 2>/dev/null | tail -1)
    [[ -n "$m" ]] || return 0
    printf '%s\n' "$m"
}

# rv_unwrap_cli_json <raw>: when a CLI provider answered with Claude Code's
# JSON result (claude -p --output-format json), print {text, models} — the
# review text and the actual model(s) from modelUsage (or model) — else
# nothing (rc 1). Never guesses a model when the JSON carries none.
rv_unwrap_cli_json() {
    local raw="${1:-}" first
    first=$(printf '%s' "$raw" | sed 's/^[[:space:]]*//' | cut -c1-1)
    [[ "$first" == "{" || "$first" == "[" ]] || return 1
    printf '%s' "$raw" | jq -c -s '
      map(if type == "array" then .[] else . end)
      | ([.[] | select(.type? == "result")] | last) // empty
      | select((.result? | type) == "string" and (.result | length) > 0)
      | {text: .result,
         models: (((.modelUsage // null) as $mu
                   | (if ($mu | type) == "object"
                      then [$mu | to_entries[] | (.value.canonicalModel? // .key)]
                      else [] end)
                     + (if (.model? | type) == "string" then [.model] else [] end))
                  | map(select(type == "string" and length > 0))
                  | unique)}' 2>/dev/null
}

# rv_cli_claude_json_cmd <command>: for a cli/custom provider whose command
# launches the Claude CLI (`claude` or `claude-code` as its first word)
# without --output-format, add `--output-format json` so the runner can read
# the actual model from the CLI's JSON result (#667). Any other command is
# returned unchanged.
rv_cli_claude_json_cmd() {
    local cmd="${1:-}" first rest base
    [[ -n "$cmd" ]] || { printf '%s' "$cmd"; return 0; }
    first="${cmd%%[[:space:]]*}"
    rest="${cmd#"$first"}"
    base="${first##*/}"
    case "$base" in
        claude|claude-code) ;;
        *) printf '%s' "$cmd"; return 0 ;;
    esac
    if [[ "$cmd" == *--output-format* ]]; then
        printf '%s' "$cmd"; return 0
    fi
    printf '%s --output-format json%s' "$first" "$rest"
}
