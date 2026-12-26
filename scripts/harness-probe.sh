#!/usr/bin/env bash
# harness-probe.sh — the probe of the one-candidate harness refinement pilot
# (issue #550; design in specs/harness-refinement-loop/, build spec in
# specs/harness-refinement-pilot/).
#
# A person writes one candidate edit to a workflow or tool-guidance skill as
# a commit. `run` builds the Claude Code plugin from the base commit and from
# the candidate in a temporary directory, runs the same evaluation cases on
# both with `claude plugin eval`, and writes a record and a report under
# .cct/harness-refinement/<run-id>/. `check` only says whether a candidate is
# inside the allowed files. `decide` records a person's decision on a run.
# An accepted edit lands only as a pull request a person opens.
#
# Nothing but a person starts this script: no hook, schedule or workflow
# calls it, and it has no on/off setting.
#
# The evaluation program is `claude`, or the program named by
# CCT_PROBE_CLAUDE_BIN (the tests' stand-in). The launch budget is read from
# the command line only; the tool checks it before each run starts, so runs
# in flight can pass it.
#
# Exit codes:
#   0 — success
#   2 — usage error
#   3 — the candidate or an input is refused
#   4 — the run did not complete (partial, failed, or the copies differ wrongly),
#       or decide could not write the record

set -euo pipefail

readonly EXIT_OK=0
readonly EXIT_USAGE=2
readonly EXIT_REFUSED=3
readonly EXIT_INCOMPLETE=4

# What a candidate may edit (FR-6, FR-8). These rules are read from the
# checkout that runs the script, never from the candidate commit.
readonly SKILL_PATH_PATTERN='^shared/skills/([^/]+)/SKILL\.md$'
readonly GUARDRAIL_SKILLS="safety origin-confirmation copilot-conventions coding-standards"
readonly REGULAR_FILE_MODE="100644"
readonly SELF_PATH="scripts/harness-probe.sh"
SELF_FILE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)/$(basename "${BASH_SOURCE[0]}")"
readonly SELF_FILE

readonly RUN_ID_PATTERN='^[A-Za-z0-9][A-Za-z0-9._-]*$'
readonly BUDGET_PATTERN='^([0-9]+)(\.([0-9]+))?$'
readonly BUDGET_MAX_INTEGER_DIGITS=9
readonly MICROS_PER_USD=1000000
readonly DEFAULT_BASE="master"
readonly DEFAULT_RUNS=3
readonly MIN_RUNS=1
readonly MAX_RUNS=50
readonly MIN_COUNTED_RUNS=3

readonly RECORD_PARENT=".cct/harness-refinement"
readonly PLUGIN_SUBPATH="adapters/claude-code/plugin"
readonly PLUGIN_MANIFEST=".claude-plugin/plugin.json"
readonly GENERATOR="scripts/generate.sh"
readonly CASES_SUBDIR="evals"
readonly CLAUDE_BIN_VAR="CCT_PROBE_CLAUDE_BIN"
readonly DEFAULT_CLAUDE_BIN="claude"

readonly STATUS_COMPLETE="complete"
readonly STATUS_PARTIAL="partial"
readonly STATUS_FAILED="failed"
readonly STATUS_REFUSED="refused"

readonly DECISION_ACCEPTED="accepted"
readonly DECISION_REJECTED="rejected"
readonly VERDICT_IMPROVED="improved"

PROG="harness-probe"

die_usage() { echo "$PROG: $1" >&2; echo "Run '$0 --help' for usage." >&2; exit "$EXIT_USAGE"; }

usage_main() {
  cat <<'EOF'
Usage: scripts/harness-probe.sh <subcommand> [options]

The probe of the one-candidate harness refinement pilot (#550).

Subcommands:
  check    Say whether a candidate commit edits only allowed skill files
  run      Build the plugin from the base and the candidate, evaluate both
           with `claude plugin eval`, and write a record and a report
  decide   Record a person's decision (accepted or rejected) on a run

Run '<subcommand> --help' for its options.

Exit codes: 0 success; 2 usage error; 3 refused; 4 the run did not complete,
or decide could not write the record.
EOF
}

usage_check() {
  cat <<'EOF'
Usage: scripts/harness-probe.sh check --candidate <ref> [--base <ref>]

Checks every path that differs between the base (default: master) and the
candidate commit. Each must be an ordinary edit of an existing
shared/skills/<name>/SKILL.md, <name> not a guardrail skill (safety,
origin-confirmation, copilot-conventions, coding-standards), removing at most
half of the base file's lines. Writes no file.

Exit codes: 0 the candidate is allowed; 2 usage error; 3 refused.
EOF
}

usage_run() {
  cat <<'EOF'
Usage: scripts/harness-probe.sh run --candidate <ref> --cases <dir>
         --target <case> [--target <case> ...] --model <model>
         --max-cost-usd <usd> --weakness <text> --signal <text>
         [--base <ref>] [--runs <n>] [--run-id <id>]

  --candidate <ref>     The commit with the edit
  --base <ref>          The commit it is compared with (default: master);
                        it must be an ancestor of the candidate
  --cases <dir>         The evaluation cases, copied into both plugin copies
                        as evals/
  --target <case>       A case that shows the weakness (repeatable); every
                        other case is a regression case
  --model <model>       Passed to `claude plugin eval --model`
  --max-cost-usd <usd>  The launch budget, shared by both sides. The base
                        invocation gets all of it, the candidate invocation
                        what the base left. The tool checks it before each
                        run starts, so runs in flight can pass it
  --weakness <text>     The weakness the edit targets
  --signal <text>       The signal that would show the edit worked
  --runs <n>            Runs per case, 1 to 50 (default: 3); with fewer than 3
                        the verdict can only be inconclusive
  --run-id <id>         The run directory's name (default: UTC time and the
                        short candidate id)

Writes .cct/harness-refinement/<run-id>/: record.json, report.md,
candidate.diff and the result files.

Exit codes: 0 complete; 2 usage error; 3 refused; 4 partial or failed.
EOF
}

usage_decide() {
  cat <<'EOF'
Usage: scripts/harness-probe.sh decide <run-id> --decision accepted|rejected
         --by <who> --reason <text> [--pr <url>]

Writes the decision into the run's record.json and report.md. A record that
already has a decision is refused. `accepted` is refused unless the run is
complete with the verdict `improved`.

Exit codes: 0 written; 2 usage error; 3 refused; 4 the record could not be
written.
EOF
}

require_tools() {
  local tool
  for tool in git jq tar; do
    command -v "$tool" >/dev/null 2>&1 || { echo "$PROG: $tool is required and was not found on PATH" >&2; exit "$EXIT_USAGE"; }
  done
}

say() {
  # Prints one line. The write is in a subshell: when the reader of the output
  # has gone, only the subshell is stopped, never the script.
  ( printf '%s\n' "$1" ) 2>/dev/null || true
}

utc_now() { date -u +%Y-%m-%dT%H:%M:%SZ; }

json_strings() {
  # json_strings <value>... — a JSON array of the arguments.
  if [[ $# -eq 0 ]]; then printf '[]'; else jq -cn '$ARGS.positional' --args "$@"; fi
}

is_guardrail() {
  local name="$1" g
  for g in $GUARDRAIL_SKILLS; do [[ "$name" == "$g" ]] && return 0; done
  return 1
}

# ── The candidate (FR-4 to FR-8) ───────────────────────────────────────

BASE_REF="" CAND_REF="" BASE_ID="" CAND_ID=""
CHANGED_FILES=()
CHANGED_NAMES=()
REFUSALS_JSON="[]"
SAME_TREE="null"

add_refusal() {
  # add_refusal <path or empty> <reason>
  local updated
  updated=$(jq -c --arg p "$1" --arg r "$2" '. + [{path: (if $p == "" then null else $p end), reason: $r}]' <<< "$REFUSALS_JSON") && [[ -n "$updated" ]] || return 1
  REFUSALS_JSON="$updated"
}

# Asked without jq: a refusal must hold also when jq cannot run.
refused() { [[ "$REFUSALS_JSON" != "[]" ]]; }

resolve_commit() {
  git rev-parse --verify --quiet "$1^{commit}" 2>/dev/null || true
}

resolve_refs() {
  BASE_ID=$(resolve_commit "$BASE_REF")
  CAND_ID=$(resolve_commit "$CAND_REF")
}

inspect_candidate() {
  # Fills CHANGED_FILES, CHANGED_NAMES and REFUSALS_JSON. Reads commits only.
  [[ -n "$BASE_ID" ]] || add_refusal "" "the base '$BASE_REF' does not name a commit"
  [[ -n "$CAND_ID" ]] || add_refusal "" "the candidate '$CAND_REF' does not name a commit"
  [[ -n "$BASE_ID" && -n "$CAND_ID" ]] || return 0

  if ! git merge-base --is-ancestor "$BASE_ID" "$CAND_ID" 2>/dev/null; then
    add_refusal "" "the base $BASE_ID is not an ancestor of the candidate $CAND_ID: rebase the candidate onto the base"
    return 0
  fi

  # The rules are those of the running script. A candidate that changes them
  # must not be judged by its own copy, whatever that copy allows.
  local self_blob
  self_blob=$(git hash-object --no-filters "$SELF_FILE")
  if [[ "$self_blob" == "$(git rev-parse --verify --quiet "$CAND_ID:$SELF_PATH" || true)" \
    && "$self_blob" != "$(git rev-parse --verify --quiet "$BASE_ID:$SELF_PATH" || true)" ]]; then
    add_refusal "$SELF_PATH" "the running probe is the candidate's own changed copy: run the probe from a checkout of the base"
  fi

  local meta path src_mode dst_mode status name removed base_lines rest
  local count=0
  while IFS= read -r -d '' meta; do
    IFS= read -r -d '' path || break
    count=$((count + 1))
    meta=${meta#:}
    read -r src_mode dst_mode _ _ status <<< "$meta"
    CHANGED_FILES+=("$path")
    local ok=1
    case "$status" in
      M) ;;
      A) add_refusal "$path" "added: a candidate may only modify an existing file"; ok=0 ;;
      D) add_refusal "$path" "deleted: a candidate may only modify an existing file"; ok=0 ;;
      T) add_refusal "$path" "its type changed: a candidate may only modify an existing file"; ok=0 ;;
      *) add_refusal "$path" "change of kind '$status': a candidate may only modify an existing file"; ok=0 ;;
    esac
    if [[ "$status" == M || "$status" == T ]]; then
      if [[ "$src_mode" != "$REGULAR_FILE_MODE" || "$dst_mode" != "$REGULAR_FILE_MODE" ]]; then
        add_refusal "$path" "mode $src_mode -> $dst_mode: only an ordinary file, mode $REGULAR_FILE_MODE in both commits, may change"
        ok=0
      fi
    fi
    if [[ "$path" =~ $SKILL_PATH_PATTERN ]]; then
      name="${BASH_REMATCH[1]}"
      if is_guardrail "$name"; then
        add_refusal "$path" "'$name' is a guardrail skill, which a candidate may not edit"
        ok=0
      fi
    else
      add_refusal "$path" "outside the allowed files: only shared/skills/<name>/SKILL.md may change"
      ok=0
      name=""
    fi
    if [[ "$ok" -eq 1 ]]; then
      rest=$(git diff-tree -r --no-renames --numstat "$BASE_ID" "$CAND_ID" -- ":(literal)$path")
      removed=$(printf '%s\n' "$rest" | cut -f2)
      if [[ ! "$removed" =~ ^[0-9]+$ ]]; then
        add_refusal "$path" "not a text edit: git reports no line counts for it"
        ok=0
      else
        base_lines=$(git cat-file blob "$BASE_ID:$path" | awk 'END { print NR }')
        if (( removed * 2 > base_lines )); then
          add_refusal "$path" "a whole-file rewrite: it removes $removed of the base file's $base_lines lines, more than half"
          ok=0
        fi
      fi
    fi
    [[ "$ok" -eq 1 ]] && CHANGED_NAMES+=("$name")
  done < <(git diff-tree -r -z --no-renames --raw "$BASE_ID" "$CAND_ID")
  if [[ "$count" -eq 0 ]]; then SAME_TREE="true"; else SAME_TREE="false"; fi
}

parse_ref_value() {
  # parse_ref_value <option> <value>: refuses a ref that would read as an option.
  [[ -n "$2" ]] || die_usage "$1 needs a value"
  [[ "$2" != -* ]] || die_usage "$1 '$2' looks like an option, not a ref"
}

cmd_check() {
  BASE_REF="$DEFAULT_BASE"
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --help|-h) usage_check; exit "$EXIT_OK" ;;
      --candidate) [[ $# -ge 2 ]] || die_usage "--candidate needs a value"; parse_ref_value "$1" "$2"; CAND_REF="$2"; shift 2 ;;
      --base) [[ $# -ge 2 ]] || die_usage "--base needs a value"; parse_ref_value "$1" "$2"; BASE_REF="$2"; shift 2 ;;
      *) die_usage "check: unknown argument '$1'" ;;
    esac
  done
  [[ -n "$CAND_REF" ]] || die_usage "check needs --candidate <ref>"
  ROOT=$(git rev-parse --show-toplevel 2>/dev/null) || die_usage "not inside a git repository"
  cd "$ROOT"

  resolve_refs
  inspect_candidate
  if refused; then
    echo "check: the candidate is refused; nothing was built or started" >&2
    jq -r '.[] | "  " + (if .path then .path + ": " else "" end) + .reason' <<< "$REFUSALS_JSON" >&2 || true
    exit "$EXIT_REFUSED"
  fi
  if [[ "$SAME_TREE" == "true" ]]; then
    echo "check: the candidate is identical to the base; a run compares the base with itself"
  else
    echo "check: the candidate is allowed; it changes:"
    printf '  %s\n' "${CHANGED_FILES[@]}"
  fi
  exit "$EXIT_OK"
}

# ── run (FR-9 to FR-26) ────────────────────────────────────────────────

ROOT="" ORIG_PWD="" RUN_ID="" RUN_ID_GIVEN=0 RUN_DIR="" WORK="" CREATED_AT=""
CASES_DIR="" CASES_ABS="" CASES_DIGEST="" CASE_NAMES=()
TARGETS=()
MODEL="" BUDGET="" BUDGET_NORM="" BUDGET_MICROS=0 RUNS="$DEFAULT_RUNS" WEAKNESS="" SIGNAL=""
CLAUDE_BIN=""
STATUS="" STOP_REASON=""
INVOCATIONS_JSON="[]"
RECORD_WRITTEN=0
IN_FLIGHT_SIDE="" IN_FLIGHT_BUDGET="" IN_FLIGHT_RC="null"

usd_from_micros() {
  # usd_from_micros <micros> — a decimal string with at most six decimals.
  local m="$1" int frac
  int=$((m / MICROS_PER_USD))
  frac=$((m % MICROS_PER_USD))
  if [[ "$frac" -eq 0 ]]; then printf '%s' "$int"; return; fi
  frac=$(printf '%06d' "$frac")
  while [[ "$frac" == *0 ]]; do frac=${frac%0}; done
  printf '%s.%s' "$int" "$frac"
}

budget_to_micros() {
  # The budget string in micro-dollars, its fraction truncated past six
  # digits, so it is never more than the budget passed.
  local int frac
  [[ "$1" =~ $BUDGET_PATTERN ]] || return 1
  int="${BASH_REMATCH[1]}"
  frac="${BASH_REMATCH[3]:-}"
  frac="${frac:0:6}"
  while [[ ${#frac} -lt 6 ]]; do frac="${frac}0"; done
  printf '%s' $(( 10#$int * MICROS_PER_USD + 10#$frac ))
}

result_readable() {
  # result_readable <file> — the file holds exactly one JSON object.
  [[ -f "$1" ]] && jq -se 'length == 1 and (.[0] | type) == "object"' "$1" >/dev/null 2>&1
}

result_field() {
  # result_field <file> <jq filter> — the filter's value, or empty.
  jq -r "$2 // empty" "$1" 2>/dev/null || true
}

cost_of() {
  # cost_of <file> — a non-negative numeric costUsd, or empty.
  jq -r 'if (.costUsd | type) == "number" and .costUsd >= 0 then .costUsd else empty end' "$1" 2>/dev/null || true
}

remaining_micros() {
  # remaining_micros <cost> — what the cost leaves of the budget, from 0 to
  # BUDGET_MICROS. The cost is rounded up to a micro-dollar (with a tolerance
  # for binary noise). It is compared in jq, before any subtraction: a cost
  # can be larger than shell integers hold.
  jq -rn --argjson c "$1" --argjson b "$BUDGET_MICROS" --argjson per_usd "$MICROS_PER_USD" '
    ($c * $per_usd) as $spent |
    if $spent >= $b then 0 else $b - ([($spent - 0.001 | ceil), 0] | max) end'
}

add_invocation() {
  # add_invocation <side> <budget> <exit, or null> <result file> — returns
  # non-zero, with the rows as they were, when the new one could not be made.
  local side="$1" budget="$2" rc="$3" file="$4" readable="false" updated
  result_readable "$file" && readable="true"
  updated=$(jq -c --arg side "$side" --argjson budget "$budget" --argjson rc "$rc" \
    --argjson readable "$readable" --slurpfile r "$( [[ "$readable" == true ]] && echo "$file" || echo /dev/null )" '
    ($r[0] // null) as $res |
    . + [{
      side: $side,
      budget_usd: $budget,
      exit_code: $rc,
      result_readable: $readable,
      cost_usd: (if $res != null and ($res.costUsd | type) == "number" then $res.costUsd else null end),
      partial: (if $res != null and ($res.partial | type) == "boolean" then $res.partial else null end),
      partial_reason: (if $res != null then ($res.partialReason // null) else null end)
    }]' <<< "$INVOCATIONS_JSON") && [[ -n "$updated" ]] || return 1
  # One command: no signal can land between the row and the end of the flight.
  INVOCATIONS_JSON="$updated" IN_FLIGHT_SIDE=""
}

read -r -d '' COMPARE_PROGRAM <<'JQ' || true
def shape($r; $side):
  if $r == null then ["the \($side) result is missing or not readable"]
  else [
    (if $r.schemaVersion != 1 then "the \($side) result is not in the documented shape: schemaVersion is \($r.schemaVersion | tojson), not 1" else empty end),
    (if ($r.partial | type) != "boolean" then "the \($side) result is not in the documented shape: partial is not a boolean" else empty end),
    (if ($r.partialReason != null) and (($r.partialReason | type) != "string") then "the \($side) result is not in the documented shape: partialReason is not a string" else empty end),
    (if ($r.costUsd | type) != "number" then "the \($side) result is not in the documented shape: costUsd is not a number" else empty end),
    (if ($r.claudeVersion | type) != "string" then "the \($side) result is not in the documented shape: claudeVersion is not a string" else empty end),
    (if ($r.cases | type) != "array" then "the \($side) result is not in the documented shape: cases is not an array"
     else
       ($r.cases | to_entries[] | .key as $i | .value as $c |
         if ($c | type) != "object" then "the \($side) result is not in the documented shape: cases[\($i)] is not an object"
         else
           (if ($c.name | type) != "string" then "the \($side) result is not in the documented shape: cases[\($i)].name is not a string" else empty end),
           (if ($c.aggregates | type) != "object" or ($c.aggregates.score | type) != "number"
            then "the \($side) result is not in the documented shape: cases[\($i)].aggregates.score is not a number" else empty end),
           (if ($c.arms | type) != "object" or ($c.arms.with | type) != "array"
            then "the \($side) result is not in the documented shape: cases[\($i)].arms.with is not an array"
            elif any($c.arms.with[]; (type != "object") or (has("error") | not))
            then "the \($side) result is not in the documented shape: an entry of cases[\($i)].arms.with has no error field"
            elif any($c.arms.with[]; .skippedPaidGraders != null and (.skippedPaidGraders | type) != "boolean")
            then "the \($side) result is not in the documented shape: a skippedPaidGraders of cases[\($i)].arms.with is not a boolean"
            else empty end)
         end),
       (if ([$r.cases[] | objects | .name | strings] | length) != ([$r.cases[] | objects | .name | strings] | unique | length)
        then "the \($side) result names a case more than once" else empty end)
     end)
  ] end;

def by_case($r):
  if $r == null or ($r.cases | type) != "array" then {}
  else [$r.cases[] | objects | select((.name | type) == "string") | {
      key: .name,
      value: {
        score: ((.aggregates.score? | numbers) // null),
        counted: (if (.arms.with? | type) == "array" then [.arms.with[] | objects | select(.error == null)] | length else null end),
        errored: (if (.arms.with? | type) == "array" then [.arms.with[] | objects | select(.error != null)] | length else 0 end),
        skipped: (if (.arms.with? | type) == "array" then [.arms.with[] | objects | select(.skippedPaidGraders == true)] | length else 0 end)
      }
    }] | from_entries
  end;

def round6: if type == "number" then (. * 1000000 | round) / 1000000 else . end;

($b[0] // null) as $base | ($c[0] // null) as $cand |
(shape($base; "base") + shape($cand; "candidate")) as $shape |
by_case($base) as $bc | by_case($cand) as $cc |
([$bc | keys[]] + [$cc | keys[]] | unique) as $names |
[$names[] as $n | {
  name: $n,
  target: ($targets | index($n) != null),
  base_score: ($bc[$n].score // null),
  candidate_score: ($cc[$n].score // null),
  difference: (if ($bc[$n].score | type) == "number" and ($cc[$n].score | type) == "number" then ($cc[$n].score - $bc[$n].score | round6) else null end),
  base_counted_runs: ($bc[$n].counted // null),
  candidate_counted_runs: ($cc[$n].counted // null)
}] as $rows |
([
  (if $status != "complete" then "the run is not complete (status: \($status))" else empty end),
  $shape[],
  (if $shape == [] then
     ([$bc | keys[]] | sort) as $bn | ([$cc | keys[]] | sort) as $cn |
     (if $bn != $cn then "the two results do not have the same case names (only in the base: \(($bn - $cn) | join(", ") | if . == "" then "none" else . end); only in the candidate: \(($cn - $bn) | join(", ") | if . == "" then "none" else . end))" else empty end),
     ($targets[] as $t | if ($bc | has($t)) and ($cc | has($t)) then empty else "the target case \($t) is not among the results' case names" end),
     ($rows[] | select(((.base_counted_runs // 0) < $min_counted) or ((.candidate_counted_runs // 0) < $min_counted))
       | "the case \(.name) has fewer than \($min_counted) counted runs (base \(.base_counted_runs // 0), candidate \(.candidate_counted_runs // 0))"),
     ($names[] | select((($bc[.].errored // 0) + ($cc[.].errored // 0)) > 0)
       | "the case \(.) has runs that ended with an error (base \($bc[.].errored // 0), candidate \($cc[.].errored // 0)), and its scores are means over those runs too, so they are not comparable"),
     ($names[] | select((($bc[.].skipped // 0) + ($cc[.].skipped // 0)) > 0)
       | "the case \(.) has runs whose judge graders the cost ceiling skipped (base \($bc[.].skipped // 0), candidate \($cc[.].skipped // 0)), so its scores are not comparable"),
     (if ($targets | length) > 0 and all($targets[]; ($bc[.].score // null) == 1)
      then "the base scores 1 on every target case: there is no observed weakness to fix" else empty end),
     (if $same and any($rows[]; (.difference // 0) != 0)
      then "the candidate is identical to the base and case scores differ: the difference is noise between two identical copies" else empty end)
   else empty end)
]) as $reasons |
[$rows[] | select((.difference // 0) < 0) | .name] as $worse |
[$rows[] | select(.target and (.difference // 0) > 0) | .name] as $better |
{
  verdict: (if ($reasons | length) > 0 then "inconclusive"
            elif ($worse | length) > 0 then "regression"
            elif ($better | length) > 0 then "improved"
            else "no_change" end),
  reasons: $reasons,
  worse_cases: $worse,
  improved_target_cases: $better,
  min_counted_runs: $min_counted,
  cases: $rows
}
JQ

read -r -d '' REPORT_PROGRAM <<'JQ' || true
def usd:
  if type != "number" then "unknown"
  elif . >= 1000000000 then "$\(.)"
  else (. * 1000000 | round) as $m |
       (if $m < 0 then -$m else $m end) as $a |
       ($a / 1000000 | floor) as $i |
       (($a - $i * 1000000) | tostring) as $f |
       (("000000" + $f) | .[-6:] | sub("0+$"; "")) as $t |
       (if ($t | length) < 2 then ($t + "00") | .[0:2] else $t end) as $frac |
       (if $m < 0 then "-$" else "$" end) + ($i | tostring) + "." + $frac
  end;
def score: if type == "number" then ((. * 1000 | round) / 1000 | tostring) else "-" end;
def cell: tostring | gsub("\\|"; "\\|");
def kind: if .target then "target" else "regression" end;

"# Harness probe run \(.run_id)",
"",
"**Verdict: \(.comparison.verdict)** · **Status: \(.status)**",
"",
(if .compares_base_with_itself == true then
  "This run compares the base with itself: the candidate is identical to the base, so any difference in the scores is noise between two identical copies.", ""
 else empty end),
(if .stop_reason then "Stopped: \(.stop_reason)", "" else empty end),
(if (.refusal_reasons | length) > 0 then
  "## Refused", "",
  "Nothing was built and the evaluation program was not started.", "",
  (.refusal_reasons[] | "- " + (if .path then "`\(.path)`: " else "" end) + .reason),
  ""
 else empty end),
"## The run",
"",
"- Started: \(.created_at)",
"- Base: \(.base.ref) (\(.base.commit // "unresolved"))",
"- Candidate: \(.candidate.ref) (\(.candidate.commit // "unresolved"))",
"- Changed files: \(if (.changed_files | length) == 0 then "none" else (.changed_files | map("`\(.)`") | join(", ")) end)",
"- Weakness: \(.weakness)",
"- Signal: \(.signal)",
"- Target cases: \(.targets | join(", "))",
"- Cases: \(.cases.dir) (digest \(.cases.digest // "none"))",
"- Model: \(.model); runs per case: \(.runs)",
"- Launch budget: \(.budget_usd | usd), shared by both sides. The tool checks it before each run starts, so runs in flight can pass it.",
(.invocations[] |
  "- The \(.side) invocation was given \(.budget_usd | usd), \(if .exit_code == null then "was interrupted" else "exited \(.exit_code)" end) and spent \(.cost_usd | usd)"
  + (if .partial == true then "; it reported a partial result (\(.partial_reason // "no reason given"))" else "" end)
  + (if .result_readable then "" else "; it wrote no readable result" end) + "."),
# At most one invocation has no cost: the candidate starts only after a base
# that reported one.
(any(.invocations[]; (.cost_usd | type) != "number" or .cost_usd < 0) as $unknown |
  "- Spent in all: " + (if $unknown then "at least " else "" end) + (.total_spent_usd | usd)
  + (if .passed_budget then ", \(.passed_budget_by_usd | usd) more than the launch budget (runs already in flight passed it)" else "" end)
  + (if $unknown then "; the cost of one invocation is unknown" else "" end) + "."),
"- CLI version the results report: base \(.claude_version.base // "unknown"), candidate \(.claude_version.candidate // "unknown")",
"",
"## Verdict",
"",
(if .comparison.verdict == "inconclusive" then
   "Inconclusive, because:", "", (.comparison.reasons[] | "- \(.)")
 elif .comparison.verdict == "regression" then
   "Regression: these cases score lower under the candidate: \(.comparison.worse_cases | join(", "))."
 elif .comparison.verdict == "improved" then
   "Improved: these target cases score higher under the candidate, and no case scores lower: \(.comparison.improved_target_cases | join(", "))."
 else "No change: no case scores lower and no target case scores higher." end),
"",
(if (.comparison.cases | length) > 0 and all(.comparison.cases[]; .target) then
  "No regression case was run: every case in the table is a target.", ""
 else empty end),
(if (.comparison.cases | length) > 0 then
  "| Case | Kind | Base score | Candidate score | Difference | Runs without an error (base / candidate) |",
  "|---|---|---|---|---|---|",
  (.comparison.cases[] | "| \(.name | cell) | \(kind) | \(.base_score | score) | \(.candidate_score | score) | \(.difference | score) | \(.base_counted_runs // "-") / \(.candidate_counted_runs // "-") |"),
  "",
  "A score is the mean the tool reports over all of the case's runs, those that ended with an error included.",
  ""
 else empty end),
"## Limits",
"",
"- The two sides are whole plugin copies: everything in the plugin besides the edited skill is the same on both sides, but the scores belong to the whole copy.",
"- \(.runs) runs a case is a signal, not a measurement.",
"- The tool reports no variance, so a small difference can be noise.",
"- The replies are not kept: only the scores, the costs and the tool's own report files are.",
(if .decision then
  "",
  "## Decision",
  "",
  "- \(.decision.decision) by \(.decision.by) at \(.decision.decided_at)",
  "- Reason: \(.decision.reason)",
  (if .decision.pr then "- Pull request: \(.decision.pr)" else empty end)
 else empty end)
JQ

replace_json() {
  # replace_json <new file> <file> — moves the new file into place only if it
  # is one whole JSON object; otherwise drops it and leaves the old one.
  if result_readable "$1" && mv -f "$1" "$2"; then return 0; fi
  rm -f "$1"
  return 1
}

write_record() {
  # Returns non-zero, with record.json as it was, when no valid record could
  # be written. Called with and without errexit, so each step is checked.
  local base_res="/dev/null" cand_res="/dev/null" comparison total passed passed_by versions
  [[ -n "$WORK" ]] && result_readable "$WORK/base/result.json" && base_res="$WORK/base/result.json"
  [[ -n "$WORK" ]] && result_readable "$WORK/candidate/result.json" && cand_res="$WORK/candidate/result.json"

  local same_bool="false"
  [[ "$SAME_TREE" == "true" ]] && same_bool="true"
  comparison=$(jq -cn --slurpfile b "$base_res" --slurpfile c "$cand_res" \
    --argjson targets "$(json_strings ${TARGETS[@]+"${TARGETS[@]}"})" \
    --arg status "$STATUS" --argjson same "$same_bool" --argjson min_counted "$MIN_COUNTED_RUNS" \
    "$COMPARE_PROGRAM") || return 1
  versions=$(jq -cn --slurpfile b "$base_res" --slurpfile c "$cand_res" \
    '{base: (($b[0].claudeVersion? | strings) // null), candidate: (($c[0].claudeVersion? | strings) // null)}') || return 1
  total=$(jq -c '[.[] | .cost_usd | numbers | select(. >= 0)] | add // 0 | (. * 1000000 | round) / 1000000' <<< "$INVOCATIONS_JSON") || return 1
  passed=$(jq -cn --argjson t "$total" --argjson b "$BUDGET_NORM" '$t > $b') || return 1
  passed_by=$(jq -cn --argjson t "$total" --argjson b "$BUDGET_NORM" 'if $t > $b then (($t - $b) * 1000000 | round) / 1000000 else null end') || return 1

  jq -n \
    --arg run_id "$RUN_ID" --arg created_at "$CREATED_AT" \
    --arg base_ref "$BASE_REF" --arg base_commit "$BASE_ID" \
    --arg cand_ref "$CAND_REF" --arg cand_commit "$CAND_ID" \
    --argjson same "$SAME_TREE" \
    --argjson changed "$(json_strings ${CHANGED_FILES[@]+"${CHANGED_FILES[@]}"})" \
    --arg weakness "$WEAKNESS" --arg signal "$SIGNAL" \
    --argjson targets "$(json_strings ${TARGETS[@]+"${TARGETS[@]}"})" \
    --arg cases_dir "$CASES_DIR" --arg cases_digest "$CASES_DIGEST" \
    --argjson case_names "$(json_strings ${CASE_NAMES[@]+"${CASE_NAMES[@]}"})" \
    --arg model "$MODEL" --argjson runs "$RUNS" --argjson budget "$BUDGET_NORM" \
    --arg program "$CLAUDE_BIN" \
    --argjson invocations "$INVOCATIONS_JSON" \
    --argjson total "$total" --argjson passed "$passed" --argjson passed_by "$passed_by" \
    --arg status "$STATUS" --arg stop_reason "$STOP_REASON" \
    --argjson refusals "$REFUSALS_JSON" --argjson comparison "$comparison" \
    --argjson versions "$versions" '
    def nonempty: if . == "" then null else . end;
    {
      record: "harness-probe run record (scripts/harness-probe.sh; not a shared patch schema)",
      run_id: $run_id,
      created_at: $created_at,
      base: {ref: $base_ref, commit: ($base_commit | nonempty)},
      candidate: {ref: $cand_ref, commit: ($cand_commit | nonempty)},
      compares_base_with_itself: $same,
      changed_files: $changed,
      weakness: $weakness,
      signal: $signal,
      targets: $targets,
      cases: {dir: $cases_dir, digest: ($cases_digest | nonempty), names: $case_names},
      model: $model,
      runs: $runs,
      budget_usd: $budget,
      evaluation_program: $program,
      invocations: $invocations,
      total_spent_usd: $total,
      passed_budget: $passed,
      passed_budget_by_usd: $passed_by,
      status: $status,
      stop_reason: ($stop_reason | nonempty),
      refusal_reasons: $refusals,
      comparison: $comparison,
      claude_version: $versions,
      decision: null
    }' > "$RUN_DIR/record.json.tmp" || { rm -f "$RUN_DIR/record.json.tmp"; return 1; }
  replace_json "$RUN_DIR/record.json.tmp" "$RUN_DIR/record.json" || return 1
  write_report "$RUN_DIR"
}

write_report() {
  # write_report <run directory> — report.md from record.json, replaced whole.
  # The record is what counts: a report that cannot be written is only said.
  if jq -r "$REPORT_PROGRAM" "$1/record.json" > "$1/report.md.tmp" && mv -f "$1/report.md.tmp" "$1/report.md"; then return 0; fi
  rm -f "$1/report.md.tmp"
  say "$PROG: $1/report.md could not be written" >&2
}

save_run_files() {
  if [[ -n "$BASE_ID" && -n "$CAND_ID" ]]; then
    git diff --no-renames --no-color --no-ext-diff "$BASE_ID" "$CAND_ID" > "$RUN_DIR/candidate.diff"
  else
    : > "$RUN_DIR/candidate.diff"
  fi
  local side
  if [[ -n "$WORK" ]]; then
    for side in base candidate; do
      [[ -f "$WORK/$side/result.json" ]] && cp "$WORK/$side/result.json" "$RUN_DIR/$side-result.json"
      [[ -f "$WORK/$side/report.html" ]] && cp "$WORK/$side/report.html" "$RUN_DIR/$side-report.html"
    done
  fi
  return 0
}

remove_work() {
  if [[ -n "$WORK" && -d "$WORK" ]]; then rm -rf "$WORK"; fi
}

finish() {
  # finish <status> <exit code> [stop reason] — the one exit path of a run.
  # Signals are ignored until the record is written and the work directory is
  # gone, and nothing is printed before that.
  trap '' INT TERM HUP
  STATUS="$1"
  [[ $# -ge 3 ]] && STOP_REASON="$3"
  save_run_files
  write_record
  RECORD_WRITTEN=1
  remove_work
  trap - INT TERM HUP
  say "run $RUN_ID: status $STATUS, verdict $(jq -r '.comparison.verdict' "$RUN_DIR/record.json")"
  [[ -n "$STOP_REASON" ]] && say "  $STOP_REASON"
  say "  record: $RUN_DIR/record.json"
  say "  report: $RUN_DIR/report.md"
  exit "$2"
}

on_exit() {
  local rc=$? message=""
  trap '' INT TERM HUP
  set +e
  if [[ -n "$RUN_DIR" && -d "$RUN_DIR" && "$RECORD_WRITTEN" -eq 0 ]]; then
    STATUS="$STATUS_FAILED"
    [[ -n "$STOP_REASON" ]] || STOP_REASON="the script stopped before the run finished (exit $rc)"
    # An invocation cut off in flight may have spent money: keep what it left.
    [[ -n "$IN_FLIGHT_SIDE" ]] && add_invocation "$IN_FLIGHT_SIDE" "$IN_FLIGHT_BUDGET" "$IN_FLIGHT_RC" "$WORK/$IN_FLIGHT_SIDE/result.json"
    save_run_files
    if write_record; then
      message="$STOP_REASON; record: $RUN_DIR/record.json"
    else
      message="$STOP_REASON; no record could be written in $RUN_DIR"
    fi
    rc="$EXIT_INCOMPLETE"
  fi
  remove_work
  trap - INT TERM HUP
  [[ -n "$message" ]] && say "$PROG: $message" >&2
  exit "$rc"
}

on_signal() {
  # A second signal would end the script before on_exit writes the record.
  trap '' INT TERM HUP
  STOP_REASON="interrupted by a signal"
  exit "$EXIT_INCOMPLETE"
}

inspect_cases() {
  # Fills CASES_ABS, CASE_NAMES and CASES_DIGEST, or adds refusals.
  local given
  case "$CASES_DIR" in /*) given="$CASES_DIR" ;; *) given="$ORIG_PWD/$CASES_DIR" ;; esac
  given="${given%/}"
  if [[ -L "$given" ]]; then
    add_refusal "" "the cases directory '$CASES_DIR' is a symbolic link"; return 0
  fi
  if [[ ! -d "$given" ]]; then
    add_refusal "" "the cases directory '$CASES_DIR' does not exist"; return 0
  fi
  CASES_ABS=$(cd "$given" && pwd -P)
  local links
  links=$(cd "$CASES_ABS" && find . -type l | LC_ALL=C sort)
  if [[ -n "$links" ]]; then
    local l
    while IFS= read -r l; do
      add_refusal "" "the cases directory holds a symbolic link: ${l#./}"
    done <<< "$links"
    return 0
  fi
  local d
  for d in "$CASES_ABS"/*/; do
    [[ -d "$d" ]] || continue
    if [[ -f "$d/prompt.md" || -f "$d/case.yaml" ]]; then
      d=${d%/}
      CASE_NAMES+=("${d##*/}")
    fi
  done
  if [[ ${#CASE_NAMES[@]} -eq 0 ]]; then
    add_refusal "" "the cases directory '$CASES_DIR' holds no case (a directory with a prompt.md or a case.yaml)"
    return 0
  fi
  local files hashes
  files=$(cd "$CASES_ABS" && find . -type f | LC_ALL=C sort)
  hashes=$(hash_paths "$CASES_ABS" "$files")
  CASES_DIGEST=$(paste <(printf '%s\n' "$hashes") <(printf '%s\n' "$files") | git hash-object --stdin)
}

inspect_targets() {
  if [[ ${#TARGETS[@]} -eq 0 ]]; then
    add_refusal "" "no --target: name at least one case that shows the weakness"
    return 0
  fi
  [[ ${#CASE_NAMES[@]} -gt 0 ]] || return 0
  local t n found
  for t in "${TARGETS[@]}"; do
    found=0
    for n in "${CASE_NAMES[@]}"; do [[ "$n" == "$t" ]] && found=1; done
    [[ "$found" -eq 1 ]] || add_refusal "" "the target '$t' is not a case of '$CASES_DIR'"
  done
}

hash_paths() {
  # hash_paths <dir> <"./relative" paths, one a line> — one blob id a line.
  # The paths are made absolute: git reads --stdin-paths relative to the top
  # of whatever repository encloses the current directory.
  local dir="$1" p
  printf '%s\n' "$2" | while IFS= read -r p; do printf '%s/%s\n' "$dir" "${p#./}"; done | git hash-object --stdin-paths
}

plugin_manifest() {
  # plugin_manifest <dir> — one sorted "path<TAB>kind:content" line per entry.
  local dir="$1" files hashes p
  (
    cd "$dir"
    dir=$(pwd -P)
    files=$(find . -type f | LC_ALL=C sort)
    if [[ -n "$files" ]]; then
      hashes=$(hash_paths "$dir" "$files")
      paste <(printf '%s\n' "$files") <(printf '%s\n' "$hashes") | while IFS=$'\t' read -r p h; do
        if [[ -x "$p" ]]; then printf '%s\tx:%s\n' "${p#./}" "$h"; else printf '%s\tf:%s\n' "${p#./}" "$h"; fi
      done
    fi
    find . -type l | LC_ALL=C sort | while IFS= read -r p; do
      printf '%s\tl:%s\n' "${p#./}" "$(readlink "$p")"
    done
  ) | LC_ALL=C sort
}

build_side() {
  # build_side <side> <commit> — export, generate, copy the plugin, add the cases.
  local side="$1" commit="$2" tree="$WORK/$1/tree" rc=0
  local archive="$WORK/$1/export.tar" log="$WORK/$1/export.log"
  mkdir -p "$tree"
  # Two steps with a file between them: a reader that is done before the
  # writer cannot fail a whole export, and a failure names its step.
  git -C "$ROOT" archive --format=tar -o "$archive" "$commit" 2> "$log" || rc=$?
  if [[ "$rc" -ne 0 ]]; then
    tail -n 20 "$log" >&2 || true
    finish "$STATUS_FAILED" "$EXIT_INCOMPLETE" "the $side commit could not be exported: writing the archive failed (git archive, exit $rc)"
  fi
  tar -x -f "$archive" -C "$tree" 2> "$log" || rc=$?
  if [[ "$rc" -ne 0 ]]; then
    tail -n 20 "$log" >&2 || true
    finish "$STATUS_FAILED" "$EXIT_INCOMPLETE" "the $side commit could not be exported: reading the archive failed (tar, exit $rc)"
  fi
  rm -f "$archive"
  if [[ ! -f "$tree/$GENERATOR" ]]; then
    finish "$STATUS_FAILED" "$EXIT_INCOMPLETE" "the $side commit has no $GENERATOR"
  fi
  if ! (cd "$tree" && bash "$GENERATOR") > "$WORK/$side/generate.log" 2>&1; then
    tail -n 20 "$WORK/$side/generate.log" >&2 || true
    finish "$STATUS_FAILED" "$EXIT_INCOMPLETE" "$GENERATOR failed in the export of the $side commit"
  fi
  if [[ ! -f "$tree/$PLUGIN_SUBPATH/$PLUGIN_MANIFEST" ]]; then
    finish "$STATUS_FAILED" "$EXIT_INCOMPLETE" "the $side export built no $PLUGIN_SUBPATH/$PLUGIN_MANIFEST"
  fi
  cp -R "$tree/$PLUGIN_SUBPATH" "$WORK/$side/plugin"
  rm -rf "$tree"
  if [[ -e "$WORK/$side/plugin/$CASES_SUBDIR" ]]; then
    finish "$STATUS_FAILED" "$EXIT_INCOMPLETE" "the $side plugin already has an $CASES_SUBDIR directory"
  fi
  cp -R "$CASES_ABS" "$WORK/$side/plugin/$CASES_SUBDIR"
}

compare_copies() {
  # FR-10: the copies differ in exactly skills/<name>/SKILL.md of the changed skills.
  local actual expected n
  actual=$(LC_ALL=C sort <(plugin_manifest "$WORK/base/plugin") <(plugin_manifest "$WORK/candidate/plugin") | uniq -u | cut -f1 | LC_ALL=C sort -u)
  expected=$(for n in ${CHANGED_NAMES[@]+"${CHANGED_NAMES[@]}"}; do printf 'skills/%s/SKILL.md\n' "$n"; done | LC_ALL=C sort -u)
  if [[ "$actual" != "$expected" ]]; then
    finish "$STATUS_FAILED" "$EXIT_INCOMPLETE" "the two plugin copies are not what they should be: they differ in [$(printf '%s' "$actual" | paste -sd, -)], expected [$(printf '%s' "$expected" | paste -sd, -)]"
  fi
}

evaluate_side() {
  # evaluate_side <side> <budget string> — runs one invocation; returns its exit code.
  local side="$1" budget="$2" dir="$WORK/$1" rc=0
  say "run $RUN_ID: evaluating the $side copy with a launch budget of \$$budget" >&2
  IN_FLIGHT_SIDE="$side" IN_FLIGHT_BUDGET="$budget" IN_FLIGHT_RC="null"
  (
    cd "$dir"
    "$CLAUDE_BIN" plugin eval "$dir/plugin" \
      --ablation none --model "$MODEL" --runs "$RUNS" \
      --max-cost-usd "$budget" --concurrency 1 \
      --no-publish --trust-plugin --threshold 0 \
      --json "$dir/result.json" --report "$dir/report.html" --output-dir "$dir/results"
  ) >&2 || rc=$?
  IN_FLIGHT_RC="$rc"
  # The side stays in flight when its row could not be made: on_exit adds it.
  add_invocation "$side" "$budget" "$rc" "$dir/result.json" || exit "$EXIT_INCOMPLETE"
  return "$rc"
}

cmd_run() {
  BASE_REF="$DEFAULT_BASE"
  local runs_given="" budget_given=0
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --help|-h) usage_run; exit "$EXIT_OK" ;;
      --candidate|--base|--cases|--target|--model|--max-cost-usd|--runs|--run-id|--weakness|--signal)
        [[ $# -ge 2 ]] || die_usage "$1 needs a value"
        case "$1" in
          --candidate) parse_ref_value "$1" "$2"; CAND_REF="$2" ;;
          --base) parse_ref_value "$1" "$2"; BASE_REF="$2" ;;
          --cases) CASES_DIR="$2" ;;
          --target) TARGETS+=("$2") ;;
          --model) MODEL="$2" ;;
          --max-cost-usd) BUDGET="$2"; budget_given=1 ;;
          --runs) runs_given="$2" ;;
          --run-id) RUN_ID="$2"; RUN_ID_GIVEN=1 ;;
          --weakness) WEAKNESS="$2" ;;
          --signal) SIGNAL="$2" ;;
        esac
        shift 2 ;;
      *) die_usage "run: unknown argument '$1'" ;;
    esac
  done
  [[ -n "$CAND_REF" ]] || die_usage "run needs --candidate <ref>"
  [[ -n "$CASES_DIR" ]] || die_usage "run needs --cases <dir>"
  [[ -n "$MODEL" ]] || die_usage "run needs --model <model>"
  [[ "$budget_given" -eq 1 ]] || die_usage "run needs --max-cost-usd <usd>, the launch budget; it is read from the command line only"
  [[ "$BUDGET" =~ $BUDGET_PATTERN ]] || die_usage "--max-cost-usd '$BUDGET' is not a positive decimal number"
  [[ ${#BASH_REMATCH[1]} -le $BUDGET_MAX_INTEGER_DIGITS ]] || die_usage "--max-cost-usd '$BUDGET' is too large"
  BUDGET_MICROS=$(budget_to_micros "$BUDGET")
  [[ "$BUDGET_MICROS" -gt 0 ]] || die_usage "--max-cost-usd '$BUDGET' is not a positive decimal number"
  BUDGET_NORM=$(usd_from_micros "$BUDGET_MICROS")
  if [[ -n "$runs_given" ]]; then
    [[ "$runs_given" =~ ^[0-9]{1,3}$ ]] || die_usage "--runs '$runs_given' is not a whole number"
    (( 10#$runs_given >= MIN_RUNS && 10#$runs_given <= MAX_RUNS )) || die_usage "--runs must be from $MIN_RUNS to $MAX_RUNS"
    RUNS=$((10#$runs_given))
  fi
  [[ -n "$WEAKNESS" ]] || die_usage "run needs --weakness <text>: the weakness the edit targets"
  [[ -n "$SIGNAL" ]] || die_usage "run needs --signal <text>: the signal that would show it worked"
  ORIG_PWD=$(pwd)
  ROOT=$(git rev-parse --show-toplevel 2>/dev/null) || die_usage "not inside a git repository"
  cd "$ROOT"

  resolve_refs
  if [[ "$RUN_ID_GIVEN" -eq 0 ]]; then
    RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)-$( [[ -n "$CAND_ID" ]] && git rev-parse --short "$CAND_ID" || echo unresolved)"
  fi
  if [[ ! "$RUN_ID" =~ $RUN_ID_PATTERN ]]; then
    echo "$PROG: the run id '$RUN_ID' is refused: it must match $RUN_ID_PATTERN" >&2
    exit "$EXIT_REFUSED"
  fi
  local p
  for p in .cct "$RECORD_PARENT"; do
    if [[ -L "$ROOT/$p" ]]; then
      echo "$PROG: $p is a symbolic link; the record is written only inside the repository" >&2
      exit "$EXIT_REFUSED"
    fi
  done
  mkdir -p "$ROOT/$RECORD_PARENT"
  if ! mkdir "$ROOT/$RECORD_PARENT/$RUN_ID" 2>/dev/null; then
    echo "$PROG: the run directory $RECORD_PARENT/$RUN_ID already exists or cannot be made; a record is never overwritten" >&2
    exit "$EXIT_REFUSED"
  fi
  RUN_DIR="$ROOT/$RECORD_PARENT/$RUN_ID"
  CREATED_AT=$(utc_now)
  CLAUDE_BIN="${CCT_PROBE_CLAUDE_BIN:-$DEFAULT_CLAUDE_BIN}"
  trap on_exit EXIT
  trap on_signal INT TERM HUP
  # Handled, not ignored: a write to a closed pipe fails instead of stopping
  # the script, and the programs it starts keep the default.
  trap ':' PIPE

  inspect_candidate
  inspect_cases
  inspect_targets
  if refused; then
    jq -r '.[] | "  " + (if .path then .path + ": " else "" end) + .reason' <<< "$REFUSALS_JSON" >&2 || true
    finish "$STATUS_REFUSED" "$EXIT_REFUSED" "the candidate or an input is refused; nothing was built or started"
  fi

  if ! command -v "$CLAUDE_BIN" >/dev/null 2>&1; then
    finish "$STATUS_FAILED" "$EXIT_INCOMPLETE" "the evaluation program '$CLAUDE_BIN' was not found (set by $CLAUDE_BIN_VAR, or claude)"
  fi

  local tmp="${TMPDIR:-/tmp}"
  WORK=$(mktemp -d "${tmp%/}/harness-probe.XXXXXX")
  build_side base "$BASE_ID"
  build_side candidate "$CAND_ID"
  compare_copies

  local base_rc=0 base_file="$WORK/base/result.json" base_cost="" base_partial="false"
  evaluate_side base "$BUDGET_NORM" || base_rc=$?
  if result_readable "$base_file"; then
    base_cost=$(cost_of "$base_file")
    [[ "$(result_field "$base_file" '.partial')" == "true" ]] && base_partial="true"
  fi
  local remaining=0
  if [[ -n "$base_cost" ]]; then
    remaining=$(remaining_micros "$base_cost")
  fi
  local stop=""
  if [[ "$base_rc" -ne 0 ]]; then stop="the base invocation exited $base_rc"
  elif ! result_readable "$base_file"; then stop="the base invocation wrote no readable result"
  elif [[ "$base_partial" == "true" ]]; then stop="the base invocation reported a partial result"
  elif [[ -z "$base_cost" ]]; then stop="the base invocation reported no numeric, non-negative costUsd"
  elif [[ "$remaining" -le 0 ]]; then stop="the base invocation spent the whole launch budget"
  fi
  if [[ -n "$stop" ]]; then
    stop="$stop; the candidate invocation was not started"
    if [[ "$base_rc" -eq 2 || "$base_partial" == "true" || ( -n "$base_cost" && "$remaining" -le 0 ) ]]; then
      finish "$STATUS_PARTIAL" "$EXIT_INCOMPLETE" "$stop"
    fi
    finish "$STATUS_FAILED" "$EXIT_INCOMPLETE" "$stop"
  fi

  local cand_rc=0 cand_file="$WORK/candidate/result.json" cand_partial="false" cand_cost=""
  evaluate_side candidate "$(usd_from_micros "$remaining")" || cand_rc=$?
  if result_readable "$cand_file"; then
    cand_cost=$(cost_of "$cand_file")
    [[ "$(result_field "$cand_file" '.partial')" == "true" ]] && cand_partial="true"
  fi
  if [[ "$cand_rc" -eq 2 || "$cand_partial" == "true" ]]; then
    finish "$STATUS_PARTIAL" "$EXIT_INCOMPLETE" "the candidate invocation reported a partial result (exit $cand_rc)"
  fi
  if [[ "$cand_rc" -ne 0 ]]; then
    finish "$STATUS_FAILED" "$EXIT_INCOMPLETE" "the candidate invocation exited $cand_rc"
  fi
  if ! result_readable "$cand_file"; then
    finish "$STATUS_FAILED" "$EXIT_INCOMPLETE" "the candidate invocation wrote no readable result"
  fi
  if [[ -z "$cand_cost" ]]; then
    finish "$STATUS_FAILED" "$EXIT_INCOMPLETE" "the candidate invocation reported no numeric, non-negative costUsd"
  fi
  finish "$STATUS_COMPLETE" "$EXIT_OK"
}

# ── decide (FR-27 to FR-29) ────────────────────────────────────────────

cmd_decide() {
  local run_id="" decision="" by="" reason="" pr=""
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --help|-h) usage_decide; exit "$EXIT_OK" ;;
      --decision|--by|--reason|--pr)
        [[ $# -ge 2 ]] || die_usage "$1 needs a value"
        case "$1" in
          --decision) decision="$2" ;;
          --by) by="$2" ;;
          --reason) reason="$2" ;;
          --pr) pr="$2" ;;
        esac
        shift 2 ;;
      -*) die_usage "decide: unknown option '$1'" ;;
      *) [[ -z "$run_id" ]] || die_usage "decide takes one run id"; run_id="$1"; shift ;;
    esac
  done
  [[ -n "$run_id" ]] || die_usage "decide needs a run id"
  [[ "$decision" == "$DECISION_ACCEPTED" || "$decision" == "$DECISION_REJECTED" ]] || die_usage "--decision must be $DECISION_ACCEPTED or $DECISION_REJECTED"
  [[ -n "$by" ]] || die_usage "decide needs --by <who>"
  [[ -n "$reason" ]] || die_usage "decide needs --reason <text>"
  local root
  root=$(git rev-parse --show-toplevel 2>/dev/null) || die_usage "not inside a git repository"
  if [[ ! "$run_id" =~ $RUN_ID_PATTERN ]]; then
    echo "$PROG: the run id '$run_id' is refused: it must match $RUN_ID_PATTERN" >&2
    exit "$EXIT_REFUSED"
  fi
  local dir="$root/$RECORD_PARENT/$run_id"
  local record="$dir/record.json"
  if [[ -L "$root/.cct" || -L "$root/$RECORD_PARENT" || -L "$dir" || ! -f "$record" || -L "$record" ]]; then
    echo "$PROG: there is no run '$run_id' under $RECORD_PARENT" >&2
    exit "$EXIT_REFUSED"
  fi
  if ! jq -e 'type == "object"' "$record" >/dev/null 2>&1; then
    echo "$PROG: $RECORD_PARENT/$run_id/record.json is not a readable record" >&2
    exit "$EXIT_REFUSED"
  fi
  if [[ "$(jq -r '.decision == null' "$record")" != "true" ]]; then
    echo "$PROG: run '$run_id' already has a decision: $(jq -r '.decision.decision // "?"' "$record"); a decision is never replaced" >&2
    exit "$EXIT_REFUSED"
  fi
  if [[ "$decision" == "$DECISION_ACCEPTED" ]]; then
    local status verdict
    status=$(jq -r '.status' "$record")
    verdict=$(jq -r '.comparison.verdict' "$record")
    if [[ "$status" != "$STATUS_COMPLETE" || "$verdict" != "$VERDICT_IMPROVED" ]]; then
      echo "$PROG: '$DECISION_ACCEPTED' needs a $STATUS_COMPLETE run with the verdict $VERDICT_IMPROVED; run '$run_id' is $status with the verdict $verdict" >&2
      exit "$EXIT_REFUSED"
    fi
  fi
  if ! jq --arg d "$decision" --arg by "$by" --arg reason "$reason" --arg pr "$pr" --arg at "$(utc_now)" \
    '.decision = {decision: $d, by: $by, reason: $reason, pr: (if $pr == "" then null else $pr end), decided_at: $at}' \
    "$record" > "$record.tmp" || ! replace_json "$record.tmp" "$record"; then
    rm -f "$record.tmp"
    say "$PROG: the decision could not be written; $record is unchanged" >&2
    exit "$EXIT_INCOMPLETE"
  fi
  write_report "$dir"
  say "decide: run $run_id is $decision by $by"
  say "  record: $record"
  exit "$EXIT_OK"
}

main() {
  case "${1:-}" in
    ""|--help|-h|help) usage_main; [[ -n "${1:-}" ]] && exit "$EXIT_OK"; exit "$EXIT_USAGE" ;;
  esac
  local sub="$1"; shift
  case "$sub" in
    check|run|decide)
      if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
        "usage_$sub"; exit "$EXIT_OK"
      fi
      require_tools
      "cmd_$sub" "$@" ;;
    *) die_usage "unknown subcommand '$sub'" ;;
  esac
}

main "$@"
