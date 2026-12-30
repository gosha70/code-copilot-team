#!/usr/bin/env bash
# run-report.sh — one report per auto-build run, rendered from its ledger (#570).
#
#   rr_render <ledger-dir> <ledger-name> <spec-dir> <full|committed> [landed]
#       prints the report. `full` is the ledger's own copy. `committed` goes
#       into a tracked, pushed file, so it leaves out the recorded error text.
#       `landed` renders the outcome a commit made just before the driver
#       records it will have.
#   rr_write <ledger-dir> <ledger-name> <spec-dir>
#       writes <ledger-dir>/run-report.md.
#   rr_embed <summary-file> <report-file>
#       replaces the report between the two markers, or appends it.
#
# No LLM, network or gh call, and no clock: one ledger, one text.

RR_MARK_START="<!-- run-report:start -->"
RR_MARK_END="<!-- run-report:end -->"

# The guidance inbox's names (#575), for the Guidance section.
if ! declare -F rg_pending >/dev/null && [[ -f "$(dirname "${BASH_SOURCE[0]}")/run-guidance.sh" ]]; then
    # shellcheck source=run-guidance.sh
    source "$(dirname "${BASH_SOURCE[0]}")/run-guidance.sh"
fi

# rr_docs <file>… — the parsed files as one array; an unreadable one is null.
rr_docs() {
    local f
    for f in "$@"; do
        [[ -e "$f" ]] || continue
        jq -c --arg f "$(basename "$f")" '{file: $f, doc: .}' "$f" 2>/dev/null \
            || jq -nc --arg f "$(basename "$f")" '{file: $f, doc: null}'
    done | jq -s '.'
}

rr_render() {
    local ledger="$1" name="$2" spec="$3" mode="$4" how="${5:-}" f
    jq -e 'type == "object"' "$ledger/state.json" >/dev/null 2>&1 \
        || { echo "run-report: no readable state.json in $ledger" >&2; return 1; }
    local evidence records
    evidence=$(for f in state.json events.jsonl phases.tsv termination.json triage-report.md \
                   reviewer-probe.json verification-results.json escalations conformance visual; do
                   [[ -e "$ledger/$f" ]] && echo "$f"
               done
               for f in "$ledger"/termination-*.json "$ledger"/phase-*; do
                   [[ -e "$f" ]] && basename "$f"
               done)
    records=$(for f in "$spec"/collaboration/*.md; do [[ -e "$f" ]] && basename "$f"; done)
    local unread=0
    declare -F rg_pending >/dev/null && unread=$(rg_pending "$ledger" | grep -c . || true)
    jq -rn --arg mode "$mode" --arg how "$how" --arg name "$name" \
        --arg evidence "$evidence" --arg records "$records" --arg unread "$unread" \
        --rawfile events <(cat "$ledger/events.jsonl" 2>/dev/null || true) \
        --slurpfile state "$ledger/state.json" \
        --slurpfile escs <(rr_docs "$ledger"/escalations/esc-*.json) \
        --slurpfile terms <(rr_docs "$ledger"/termination-*.json) \
        --slurpfile term <(rr_docs "$ledger"/termination.json) \
        --slurpfile contract <(rr_docs "$ledger"/frozen-contract.json) \
        --slurpfile results <(rr_docs "$ledger"/verification-results.json) \
        --slurpfile visual <(rr_docs "$ledger"/visual/critique-feedback.json) \
        --slurpfile reviews <(for f in "$ledger"/phase-*/review/loop-summary.json; do
                [[ -e "$f" ]] || continue
                f="${f%/review/loop-summary.json}"
                rr_docs "$f/review/loop-summary.json" | jq -c --arg n "${f##*/phase-}" '{key: $n, value: .[0].doc}'
            done | jq -s 'from_entries') '
    # Ledger text on one line, with nothing in it that the sign-off check,
    # the markers or a table could read as their own.
    def flat: tostring | gsub("[\\r\\n\\t ]+"; " ") | gsub("<!--|-->"; "") | gsub("checkpoint-after-phase:"; "checkpoint-after-phase")
        | gsub("\\|"; "/") | if $mode == "committed" then gsub("(/Users|/home)/[^/ ]+"; "~") else . end;
    def units: . * 10000 | round;
    def usd: "$" + ((. / 10000 | floor | tostring) + "." + ((. % 10000) + 10000 | tostring | .[1:]));
    def span: if . < 60 then "\(.)s" elif . < 3600 then "\(. / 60 | floor)m" else "\(. / 3600 | floor)h \(. % 3600 / 60 | floor)m" end;
    def num: type == "number";
    def list: if length == 0 then "None." else map("- " + .) | join("\n") end;
    def where_detail: if $mode == "committed" then " (detail in the ledger copy)" else "" end;

    $state[0] as $s
    | (if $how == "landed" then "done" else $s.status end) as $status
    | (if $how == "landed" then "landed" else $s.outcome end) as $outcome
    | ($term[0][0].doc // null) as $t
    | ($escs[0] | sort_by(.file | ltrimstr("esc-") | rtrimstr(".json") | tonumber? // 0)) as $e
    | [$e[] | select(.doc != null and .doc.resolved != true)] as $open
    | ($s.totals // {}) as $tot
    | (($tot.cost_usd // 0) | units) as $met | (($tot.cost_estimated_usd // 0) | units) as $est
    | ($s.updated | fromdateiso8601? // null) as $now
    | [($s.phases // {}) | to_entries | sort_by(.key | tonumber? // 0)[] | .key as $n | .value as $p
        | ($reviews[0][$n] // null) as $r
        | (if $p.finished != null then $p.finished
           else {epoch: $now, cost_usd: ($tot.cost_usd // 0), cost_estimated_usd: ($tot.cost_estimated_usd // 0)} end) as $fin
        | {n: $n, p: $p, r: $r,
           cost: (if ($p.started.cost_usd | num) and ($fin.cost_usd | num)
                  then (($fin.cost_usd + $fin.cost_estimated_usd) | units) - (($p.started.cost_usd + $p.started.cost_estimated_usd) | units)
                  else null end),
           time: (if ($p.started.epoch | num) and ($fin.epoch | num) then $fin.epoch - $p.started.epoch else null end)}] as $ph
    | (if ($ph | length) == 0 then "No phase models recorded."
       else
         [$ph[] | . as $p
           | ("- Phase \(.n) builder model: " + (if ((.p.builder_model // "") | length) > 0 then "`\(.p.builder_model)` (\(.p.builder_model_status // "unverified"))" else "unverified (no model reported)" end)),
             (if .r != null and ((.r.round_models // {}) | type) == "object" then
                ((.r.round_models // {}) | to_entries | sort_by(.key | tonumber? // 0)[] |
                  "- Phase \($p.n) round \(.key) reviewer: \(.value.reviewer_provider // "?") model " +
                  (if ((.value.reviewer_model // "") | length) > 0 then "`\(.value.reviewer_model)` (\(.value.reviewer_model_status // "unverified"))" else "unverified (\(.value.reviewer_model_status // "unverified"))" end) +
                  ", independence \(.value.independence // "unknown")" +
                  (if ((.value.same_model_exception_reason // "") | length) > 0 then " — owner exception: \(.value.same_model_exception_reason | flat)" else "" end))
              else empty end)
         ] | join("\n")
       end) as $prov
    | ([$ph[] | . as $p
        | if (.r != null) and ((.r.advisory // null) != null) then
            ([((.r.advisory.reviewers // [])[]
                | if type == "object" then (.provider // "?") else tostring end)] | join(", ")) as $advs
            | [.r.advisory.findings[]?] as $afs
            | if ($afs | length) == 0 then
                 "Phase \($p.n): advisory reviewer(s) \(if $advs == "" then "none" else $advs end): no findings."
              else
                 ($afs[] | "Phase \($p.n): [advisory] \(.description // "") (reviewer: \(.reviewer // "?"), specialization: \(.specialization // "general"), file: \(.file // ""))")
              end
          else empty end]) as $adv
    | ([$results[0][0].doc.frs // {} | to_entries[]] | map({key, value: .value}) | from_entries) as $res
    | ([$contract[0][0].doc | .. | objects | .fr? | strings] + ($res | keys) | unique) as $frs
    | [$frs[] | {fr: ., state: (if $res[.] == null then "not run" elif $res[.].green then "green" else "failed" end)}] as $ver
    | (if $status == "parked" then ($open | last | .doc.resumable)
       elif $status == "terminated_policy" then $t.resumable
       elif $status == "milestone-paused" then true
       else null end) as $resumable
    | ($t.reason // $s.disposition_reason // ($open | last | .doc.reason) // null) as $reason
    | [
      "## Run report",
      "",
      "Rendered from the run ledger `\($name)/`.",
      "",
      "### Outcome",
      "",
      "- Outcome: \($outcome // "none recorded") (status: \($status // "unknown"))",
      (if $reason != null and $outcome != "landed" then
         "- Stopped for: `\($reason | flat)`"
         + (($t.phase // ($open | last | .doc.phase)) | if . == null then "" else " in phase \(.)" end)
         + (if $mode == "full" then (($t.detail // ($open | last | .doc.detail)) | if . == null then "" else ": " + flat end) else where_detail end)
       else empty end),
      (if $outcome == "landed" or $status == "done" or $status == "aborted" then empty
       else "- Can be resumed with `--resume`: " + (if $resumable == true then "yes" elif $resumable == false then "no" else "not recorded" end) end),
      "- Profile: \($s.profile // "unknown"); branch: `\($s.branch // "unknown")`",
      "- Pull request: " + (if $s.pr.number == null then "none" else "#\($s.pr.number) \($s.pr.url // "")" + (if $s.pr.auto_merge_armed == true then " (GitHub merges it when its checks pass)" else "" end) end),
      ($terms[0] | sort_by(.file)[] | if .doc == null then "- Earlier stop: `\(.file)` cannot be read"
         else "- Earlier stop: `\(.doc.reason // "unknown" | flat)` in phase \(.doc.phase // "?"), \(.doc.created // "time not recorded")" end),
      "",
      "### Phases",
      "",
      (if ($ph | length) == 0 then "No phase started." else
        "| Phase | Status | Review | Fix sessions | Cost | Elapsed |", "|---|---|---|---|---|---|",
        ($ph[] | "| \(.n). \(.p.title // "untitled" | flat) | \(.p.status // "unknown") | "
          + (if .r.bypass == true then "bypassed by a person (\(.p.bypass_approved // "escalation not recorded"))"
             elif .r == null then "no verdict recorded"
             else "\(.r.verdict // "no verdict recorded")" + (if (.r.rounds_completed | num) then ", \(.r.rounds_completed) round(s)" else "" end) end)
          + " | \(.p.fix_sessions // 0) | \(if .cost == null then "not recorded" else .cost | usd end)"
          + " | \(if .time == null then "not recorded" else .time | span end) |"),
        "", "Elapsed time includes time spent stopped." end),
      (if ($adv | length) > 0 then "", "### Advisory findings", "", ($adv | list) else empty end),
      "",
      "### Provenance",
      "",
      $prov,
      "",
      "### Cost",
      "",
      "- Total: \($met + $est | usd)" + (if ($s.caps.max_cost_usd | num) then " of a \($s.caps.max_cost_usd | units | usd) cap" else " (no cap recorded)" end),
      "- Metered: \($met | usd); estimated: \($est | usd)",
      "- Outside phases (probe, landing gates): " + (if any($ph[]; .cost == null) then "not recorded" else ($met + $est - ([$ph[].cost] | add // 0)) | usd end),
      "",
      "### Verification",
      "",
      (if ($ver | length) == 0 then "No requirement has a verifier in this run."
       else ($ver | map("\(.fr): \(.state)") | list) end),
      "",
      "### Escalations",
      "",
      ([$e[] | .file as $f | ($f | rtrimstr(".json")) as $id | .doc
        | if . == null then "\($id): the record cannot be read"
          else "\($id), phase \(.phase // "?"): `\(.reason // "unknown" | flat)`" 
            + (if $mode == "full" and .detail != null then " — \(.detail | flat)" else "" end)
            + (if .resolved != true then ". Open."
               else ". Resolved" + (if .resolved_by == "person" then " by a person" elif .resolved_by == "driver" then " by the driver on --resume" else ", by whom is not recorded" end)
                 + (if .resolution == null then "." else ": \(.resolution | flat)." end) end) end] | list),
      "",
      "### Guidance",
      "",
      # #575 FR-17: the committed copy gives no note text, no declined text
      # and no inbox file name.
      (($s.guidance // {}) as $g
       | [$events | split("\n")[] | select(. != "") | (fromjson? // null) | objects] as $ev
       | [ ($g.notes // [] | sort_by(.id)[]
             | "Note \(.id), phase \(.phase // "?"): sha256 `\(.sha256 // "not recorded")`, \(.bytes // "?") bytes"
               + (if $mode == "full" then ", `\(.file // "?" | flat)` from inbox file `\(.name // "?" | flat)`" else "" end)
               + (if .during_run == false then "" else ", arrived while the run was going, so a session may have written it" end)),
           ($g.rejected // [] | sort_by(.id)[]
             | "Refused \(.id), phase \(.phase // "?"): \(.reason // "no reason recorded" | flat)"
               + (if $mode == "full" then " (inbox entry `\(.name // "?" | flat)`, moved to `guidance/rejected/\(.id)`)" else "" end)),
           ($g.declined // [] | .[]
             | "Declined, phase \(.phase // "?"): "
               + (if $mode == "full" then (.line // "" | flat)
                  else ((.line // "") | [match("note ([0-9]+)").captures[0].string] | first
                        | if . == null then "a note" else "note \(.)" end) + where_detail end)),
           ([$ev[] | select(.event == "guidance_mismatch") | (.detail // "")
             | [match("^guidance ([0-9]+) phase ([0-9]+):").captures[].string | tonumber] | select(length == 2)] | unique[]
             | "Withheld, phase \(.[1]): note \(.[0]); its ledger copy no longer matched the SHA-256 recorded when it was received"),
           ($ev[] | select(.event == "guidance_ignored") | "Not read, \(.detail // "" | flat)"),
           (if $g.enabled == false then "This run does not read the inbox (state.json records guidance.enabled: false)" else empty end),
           "Notes still in the inbox, unread: \($unread)"
         ] | list),
      "",
      "### For a person to do",
      "",
      ([ ($open[] | .doc as $d | if $mode == "full" and (($d.human_actions // []) | length) > 0
            then $d.human_actions[] | "\($d.id): \(flat)"
            else "\($d.id // "an escalation"): resolve `\($d.reason // "unknown" | flat)`" + where_detail end),
         (if $status == "terminated_policy" then
            (if $resumable == true then "Fix the cause outside the run, then rerun with `--resume`"
             elif $resumable == false then "Fix the cause, then start a fresh run"
             else "Fix the cause; the triage report says whether `--resume` can continue the run" end)
          elif $status == "milestone-paused" then "Sign off the milestone in `automation-summary.md`, then rerun with `--resume`"
          else empty end),
         ($ver[] | select(.state != "green") | "\(.fr): the verifier \(if .state == "failed" then "failed" else "did not run" end)"),
         (if $visual[0][0].doc.passed == true then ($visual[0][0].doc.actionableFixes // [])[] | "Visual review suggestion: \(flat)" else empty end),
         (if $outcome == "landed" then
            (if $s.pr.number == null then "Review branch `\($s.branch)`; this profile opened no pull request"
             elif $s.pr.auto_merge_armed == true then empty
             else "Review and merge PR #\($s.pr.number)" end)
          else empty end)
       ] | list),
      "",
      "### Evidence",
      "",
      ([ ($records | split("\n")[] | select(. != "") | if $mode == "committed" then "[\(.)](collaboration/\(.))" else "`collaboration/\(.)` in the spec directory" end),
         ("On the machine that ran it, in `\($name)/`: " + ([$evidence | split("\n")[] | select(. != "") | "`\(.)`"] | join(", ")))
       ] | list)
    ] | .[]'
}

# rr_put <file> — stdin to <file> through a sibling, so a reader never sees
# half a report. A directory in its place is a failure, not a target.
rr_put() {
    local dst="$1" tmp
    [[ ! -d "$dst" ]] || { echo "run-report: $dst is a directory" >&2; return 1; }
    tmp=$(mktemp "$dst.XXXXXX") || return 1
    if ! cat > "$tmp" || ! chmod 644 "$tmp" || ! mv "$tmp" "$dst"; then
        rm -f "$tmp"
        return 1
    fi
}

rr_write() {
    local text
    text=$(rr_render "$1" "$2" "$3" full) || return 1
    printf '%s\n' "$text" | rr_put "$1/run-report.md"
}

rr_embed() {
    local summary="$1" report="$2" starts=0 ends=0 text
    if [[ -f "$summary" ]]; then
        starts=$(grep -cxF -- "$RR_MARK_START" "$summary" || true)
        ends=$(grep -cxF -- "$RR_MARK_END" "$summary" || true)
    fi
    if [[ "$starts" == 0 && "$ends" == 0 ]]; then
        text=$( { [[ -f "$summary" ]] && cat "$summary"
                  printf '\n%s\n' "$RR_MARK_START"; cat "$report"; printf '%s\n' "$RR_MARK_END"; } ) || return 1
    elif [[ "$starts" == 1 && "$ends" == 1 ]]; then
        text=$(awk -v s="$RR_MARK_START" -v e="$RR_MARK_END" -v r="$report" '
            $0 == s { print; while ((getline line < r) > 0) print line; skip = 1; next }
            $0 == e { if (!skip) bad = 1; skip = 0 }
            !skip
            END { exit (bad || skip) }' "$summary") || return 1
    else
        echo "run-report: the markers in $summary are not one pair" >&2
        return 1
    fi
    printf '%s\n' "$text" | rr_put "$summary"
}
