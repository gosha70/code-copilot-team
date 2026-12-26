#!/usr/bin/env bash
# test-cooldown-supervisor.sh — US4 of unattended-cross-harness-execution.
#
# Drives scripts/cooldown-supervisor.sh with MOCK harnesses and an injected
# clock (CCT_SUPERVISOR_SLEEP=true), proving FR-14..FR-21:
#   - usage-limit → cooldown → relaunch → success, with stored evidence;
#   - clean exit with unchecked tasks is NOT success (park or relaunch);
#   - non-usage breakers park; caps (attempts/cooldowns/wall) fail deterministically;
#   - a corrupt ledger fails closed;
#   - the supervisor issues NO destructive git operations;
#   - notifications are non-blocking and never flip a terminal state.
#
# No network, no real harness, no waiting. Run from the repo root:
#   bash tests/test-cooldown-supervisor.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
SUP="$REPO_DIR/scripts/cooldown-supervisor.sh"

PASS=0
FAIL=0
assert_exit() { # assert_exit <name> <expected> <actual>
  if [[ "$2" == "$3" ]]; then echo "  PASS: $1 (exit $3)"; PASS=$((PASS + 1))
  else echo "  FAIL: $1 (expected $2, got $3)"; FAIL=$((FAIL + 1)); fi
}
assert() { # assert <name> <condition>
  if eval "$2"; then echo "  PASS: $1"; PASS=$((PASS + 1))
  else echo "  FAIL: $1"; FAIL=$((FAIL + 1)); fi
}

command -v jq >/dev/null 2>&1 || { echo "[SKIP] jq not found."; exit 0; }

# A fresh worktree with a tasks.md. $1 = "done" (all checked) or "open" (one [ ]).
mkproj() { # mkproj <done|open>
  local w; w="$(mktemp -d)"
  mkdir -p "$w/specs/demo"
  if [[ "$1" == "done" ]]; then
    printf '| # | Task | Done |\n|---|---|---|\n| 1 | a | [x] |\n' > "$w/specs/demo/tasks.md"
  else
    printf '| # | Task | Done |\n|---|---|---|\n| 1 | a | [x] |\n| 2 | b | [ ] |\n' > "$w/specs/demo/tasks.md"
  fi
  echo "$w"
}

# A mock harness that emits a scripted line + exit code per attempt. It records
# its call count in $CCT_PROJECT_DIR/.n so a sequence can be scripted.
run_sup() { # run_sup <worktree> <mock-cmd> [extra args...]; echoes exit code
  local w="$1" mock="$2"; shift 2
  set +e
  CCT_SUPERVISOR_HARNESS_CMD="$mock" CCT_SUPERVISOR_SLEEP=true \
    bash "$SUP" demo --worktree "$w" --cooldown-sec 1 "$@" >"$w/.out" 2>&1
  local rc=$?
  set -e
  echo "$rc"
}

echo "=== cooldown-supervisor (US4) ==="

# ── FR-16/18: usage-limit → cooldown → success, evidence stored ──
echo "--- usage-limit → cooldown → success ---"
W="$(mkproj done)"
MOCK='n=$(cat "$CCT_PROJECT_DIR/.n" 2>/dev/null||echo 0);n=$((n+1));echo $n>"$CCT_PROJECT_DIR/.n";
if [ "$n" -eq 1 ]; then echo "HTTP 429: usage limit reached"; exit 1; fi; echo ok; exit 0'
RC="$(run_sup "$W" "$MOCK")"
assert_exit "usage then clean → done (exit 0)" 0 "$RC"
assert "ledger status is done" "[[ \"\$(jq -r .status "$W/.cct/supervisor/demo/run.json")\" == done ]]"
assert "one cooldown recorded" "[[ \"\$(jq -r .cooldowns "$W/.cct/supervisor/demo/run.json")\" == 1 ]]"
assert "usage evidence stored (not inferred from silence)" \
  "jq -r .last_usage_evidence "$W/.cct/supervisor/demo/run.json" | grep -qi '429'"
assert "events journal recorded a usage_limit event" \
  "grep -q usage_limit "$W/.cct/supervisor/demo/events.jsonl""
rm -r "$W"

# ── FR-17: clean exit but tasks remain → NOT success ──
echo "--- clean exit + unchecked tasks ---"
W="$(mkproj open)"   # one task still [ ]
RC="$(run_sup "$W" 'echo done; exit 0')"    # default --on-incomplete=park
assert_exit "clean exit + unchecked tasks → parked (exit 4), not 0" 4 "$RC"
assert "status parked, not done" "[[ \"\$(jq -r .status "$W/.cct/supervisor/demo/run.json")\" == parked ]]"
rm -r "$W"

W="$(mkproj open)"
# relaunch policy: first exit clean-but-open, then the task file is completed by
# the mock's side effect so the next pass sees 0 remaining → success.
# On the 2nd pass, complete the work by overwriting tasks.md with an all-done
# file (so tasks_remaining sees 0), simulating the harness finishing the task.
MOCK='n=$(cat "$CCT_PROJECT_DIR/.n" 2>/dev/null||echo 0);n=$((n+1));echo $n>"$CCT_PROJECT_DIR/.n";
if [ "$n" -ge 2 ]; then printf "| 1 | a | [x] |\n| 2 | b | [x] |\n" > "$CCT_PROJECT_DIR/specs/demo/tasks.md"; fi; echo pass; exit 0'
RC="$(run_sup "$W" "$MOCK" --on-incomplete relaunch --max-attempts 5)"
assert_exit "on-incomplete=relaunch eventually completes (exit 0)" 0 "$RC"
rm -r "$W"

# ── FR-19: non-usage breaker → parked ──
echo "--- non-usage breaker ---"
W="$(mkproj done)"
RC="$(run_sup "$W" 'echo "compile error, unrelated"; exit 2')"
assert_exit "breaker (nonzero, no usage evidence) → parked (exit 4)" 4 "$RC"
assert "does not cool down on an unclassified error" \
  "[[ \"\$(jq -r .cooldowns "$W/.cct/supervisor/demo/run.json")\" == 0 ]]"
rm -r "$W"

# ── FR-8 (#191): terminated_policy (exit 6) is TERMINAL ──
# The output deliberately contains a usage-limit phrase AND relaunch is
# requested: exit 6 must win over both — never cooled down, never
# relaunched, never reclassified.
echo "--- policy termination (exit 6) is terminal ---"
W="$(mkproj open)"
RC="$(run_sup "$W" 'echo "HTTP 429: usage limit reached"; echo "[auto-build] TERMINATED (policy): cap_exceeded"; exit 6' --on-incomplete relaunch)"
assert_exit "exit 6 propagates as exit 6 (never relaunched)" 6 "$RC"
assert "ledger status is terminated_policy" \
  "[[ \"\$(jq -r .status "$W/.cct/supervisor/demo/run.json")\" == terminated_policy ]]"
assert "exactly one attempt (no relaunch despite on-incomplete=relaunch)" \
  "[[ \"\$(jq -r .attempts "$W/.cct/supervisor/demo/run.json")\" == 1 ]]"
assert "no cooldown despite the usage phrase in output (exit 6 precedence)" \
  "[[ \"\$(jq -r .cooldowns "$W/.cct/supervisor/demo/run.json")\" == 0 ]]"
# Terminal ACROSS supervisor runs: a second invocation on the same ledger
# refuses (exit 6) without relaunching or reclassifying as parked.
RC2="$(run_sup "$W" 'echo should-never-run; exit 0' --on-incomplete relaunch)"
assert_exit "re-invocation on a terminated ledger refuses (exit 6)" 6 "$RC2"
assert "no relaunch on re-invocation (attempts still 1)" \
  "[[ \"\$(jq -r .attempts "$W/.cct/supervisor/demo/run.json")\" == 1 ]]"
rm -r "$W"

# ── FR-18/19: caps fail deterministically ──
echo "--- caps ---"
W="$(mkproj done)"
RC="$(run_sup "$W" 'echo "rate limit exceeded"; exit 1' --max-cooldowns 2)"
assert_exit "always-usage hits max-cooldowns → failed (exit 5)" 5 "$RC"
assert "failed status recorded" "[[ \"\$(jq -r .status "$W/.cct/supervisor/demo/run.json")\" == failed ]]"
rm -r "$W"

W="$(mkproj open)"
RC="$(run_sup "$W" 'echo pass; exit 0' --on-incomplete relaunch --max-attempts 3)"
assert_exit "relaunch loop hits max-attempts → failed (exit 5)" 5 "$RC"
rm -r "$W"

# ── FR-15: corrupt ledger fails closed ──
echo "--- corrupt ledger ---"
W="$(mkproj done)"
mkdir -p "$W/.cct/supervisor/demo"; printf 'not json{' > "$W/.cct/supervisor/demo/run.json"
RC="$(run_sup "$W" 'echo ok; exit 0')"
assert_exit "corrupt ledger → fail closed (exit 5)" 5 "$RC"
assert "corrupt-ledger message names recovery" "grep -qi 'corrupt' "$W/.out""
rm -r "$W"

# Parseable JSON but a structurally invalid numeric field is ALSO corrupt: it
# would otherwise reach shell arithmetic and crash (exit 1, status left running)
# instead of the documented fail-closed exit 5.
for BADFIELD in '"attempts":"notnum"' '"cooldowns":"x"' '"started_epoch":"abc"'; do
  W="$(mkproj done)"
  mkdir -p "$W/.cct/supervisor/demo"
  printf '{"schema_version":1,"feature_id":"demo","status":"running","attempts":0,"cooldowns":0,"started_epoch":1000000,%s}\n' \
    "$BADFIELD" > "$W/.cct/supervisor/demo/run.json"
  RC="$(run_sup "$W" 'echo ok; exit 0')"
  assert_exit "invalid ledger field ($BADFIELD) → fail closed (exit 5)" 5 "$RC"
  assert "invalid-field run does not leave status running" \
    "[[ \"\$(jq -r .status "$W/.cct/supervisor/demo/run.json")\" != running ]] || grep -qi corrupt "$W/.out""
  rm -r "$W"
done

# A valid resumed ledger (numeric fields) still resumes and completes.
W="$(mkproj done)"
mkdir -p "$W/.cct/supervisor/demo"
printf '{"schema_version":1,"feature_id":"demo","status":"running","attempts":2,"cooldowns":1,"started_epoch":1000000}\n' \
  > "$W/.cct/supervisor/demo/run.json"
set +e
CCT_SUPERVISOR_NOW=1000050 CCT_SUPERVISOR_HARNESS_CMD='echo ok; exit 0' CCT_SUPERVISOR_SLEEP=true \
  bash "$SUP" demo --worktree "$W" --cooldown-sec 1 >"$W/.out" 2>&1
RC=$?; set -e
assert_exit "valid resumed ledger still completes (exit 0)" 0 "$RC"
assert "resumed attempts counter advanced from 2" \
  "[[ \"\$(jq -r .attempts "$W/.cct/supervisor/demo/run.json")\" == 3 ]]"
rm -r "$W"

# ── FR-20: NO destructive git operations ──
echo "--- no destructive git ---"
W="$(mkproj done)"
SHIM="$(mktemp -d)"
cat > "$SHIM/git" <<'GIT'
#!/usr/bin/env bash
echo "git $*" >> "$GIT_RECORDER"
exit 0
GIT
chmod +x "$SHIM/git"
export GIT_RECORDER="$W/.git-calls"
set +e
CCT_SUPERVISOR_HARNESS_CMD='echo ok; exit 0' CCT_SUPERVISOR_SLEEP=true \
  PATH="$SHIM:$PATH" bash "$SUP" demo --worktree "$W" >/dev/null 2>&1
set -e
assert "supervisor issued no git commands at runtime" "[[ ! -s '$W/.git-calls' ]]"
assert "supervisor source contains no git mutation commands" \
  "! grep -qE '(^|[^A-Za-z])git[[:space:]]+(commit|push|merge|branch|worktree|checkout|reset|rebase|tag|clean)' '$SUP'"
unset GIT_RECORDER
rm -r "$W" "$SHIM"

# ── FR-21: notifications are non-blocking, never flip terminal state ──
echo "--- notifications ---"
W="$(mkproj done)"
NOTES="$W/notes.log"
MOCK='n=$(cat "$CCT_PROJECT_DIR/.n" 2>/dev/null||echo 0);n=$((n+1));echo $n>"$CCT_PROJECT_DIR/.n";
if [ "$n" -eq 1 ]; then echo "usage limit"; exit 1; fi; echo ok; exit 0'
set +e
CCT_SUPERVISOR_HARNESS_CMD="$MOCK" CCT_SUPERVISOR_SLEEP=true \
  CCT_SUPERVISOR_NOTIFY_CMD='echo "$CCT_NOTIFY_REASON" >> '"$NOTES" \
  bash "$SUP" demo --worktree "$W" --cooldown-sec 1 >/dev/null 2>&1
RC=$?; set -e
assert_exit "notified run still succeeds (exit 0)" 0 "$RC"
assert "cooldown notification fired" "grep -q cooldown '$NOTES'"
assert "done notification fired" "grep -q done '$NOTES'"
rm -r "$W"

# A FAILING notify command must not change the terminal status.
W="$(mkproj done)"
set +e
CCT_SUPERVISOR_HARNESS_CMD='echo ok; exit 0' CCT_SUPERVISOR_SLEEP=true \
  CCT_SUPERVISOR_NOTIFY_CMD='exit 7' \
  bash "$SUP" demo --worktree "$W" >/dev/null 2>&1
RC=$?; set -e
assert_exit "failing notify does not break success (exit 0)" 0 "$RC"
assert "notify_failed journaled but status still done" \
  "grep -q notify_failed "$W/.cct/supervisor/demo/events.jsonl" && [[ \"\$(jq -r .status "$W/.cct/supervisor/demo/run.json")\" == done ]]"
rm -r "$W"

# ── input validation: unsafe feature id rejected ──
echo "--- validation ---"
set +e
CCT_SUPERVISOR_SLEEP=true bash "$SUP" '../escape' --worktree "$(mktemp -d)" >/dev/null 2>&1
RC=$?; set -e
assert_exit "unsafe feature id rejected (exit 64)" 64 "$RC"

# ── the EXIT trap must not break early refusals ──
# The trap installed at lock acquisition calls rt_tmp_cleanup. When that
# was defined LATER in the file, an early routing refusal exited 127
# from the undefined handler and skipped run_unlock, leaking the lock.
echo "--- early-refusal exit path ---"
ER_W=$(mktemp -d)
set +e
ER_OUT=$(CCT_SUPERVISOR_SLEEP=true bash "$SUP" demo --worktree "$ER_W" --routing 2>&1)
ER_RC=$?
set -e
assert_exit "early routing refusal keeps its own exit code (not 127)" 64 "$ER_RC"
assert "early refusal does not hit an undefined cleanup handler" \
    "! grep -qi 'command not found' <<< \"\$ER_OUT\""
assert "early refusal releases the run lock" \
    "[[ ! -e \"$ER_W/.cct/supervisor/demo/routing-run.lock\" ]]"
assert "the cleanup function is defined BEFORE the trap installs it" \
    "[[ \$(grep -n 'RT_TMP_FILES=()' \"$SUP\" | cut -d: -f1) -lt \$(grep -n \"trap 'rt_tmp_cleanup\" \"$SUP\" | cut -d: -f1) ]]"
rm -rf "$ER_W"

# ── #109: the codex execution backend ──
echo "--- codex backend ---"
# Assert on the MESSAGE, not the exit code: 64 is the usage code for
# several conditions (a missing registry among them), so an exit-code
# assertion here would pass for the wrong reason.
set +e
OUT_CX=$(CCT_SUPERVISOR_SLEEP=true bash "$SUP" demo \
    --worktree "$(mktemp -d)" --backend codex 2>&1)
set -e
assert "codex is an accepted --backend (never rejected as unknown)" \
    "! grep -q 'backend must be' <<< \"\$OUT_CX\""
set +e
OUT_BOGUS=$(CCT_SUPERVISOR_SLEEP=true bash "$SUP" demo --worktree "$(mktemp -d)" \
    --backend cursor 2>&1)
RC=$?; set -e
assert_exit "unknown backend still rejected (exit 64)" 64 "$RC"
assert "rejection names codex among the valid set" \
    "grep -q 'claude|pi|codex' <<< \"\$OUT_BOGUS\""

# STRUCTURAL assertions on the launch chains. These are weaker than a
# behavioural test — the delegate/reconcile suites drive the harness via
# CCT_SUPERVISOR_HARNESS_CMD, which bypasses the backend branches
# entirely — but each one pins a defect that actually shipped:
#   * the reconcile chain had NO codex branch, so a codex reconciler ran
#     claude while being recorded as codex;
#   * the routed model never reached the harness;
#   * merging codex stderr forged a PASS verdict once already in this
#     repo (specs/codex-provider-command/plan.md, captured live).
# count the DISPATCH branches (elif), not every mention of codex — the
# decode call sites legitimately add their own conditionals
CX_BRANCHES=$(grep -c "elif \[\[ .* == \"codex\" \]\]; then" "$SUP")
assert "both launch chains dispatch codex (delegate + reconcile)" \
    "[[ $CX_BRANCHES -eq 2 ]]"
assert "every codex launch invokes CCT_CODEX_BIN" \
    "[[ \$(grep -c 'CCT_CODEX_BIN:-codex' \"$SUP\") -eq 2 ]]"
assert "every codex launch passes the routed model" \
    "[[ \$(grep -c 'CX_MODEL_ARGS\[@\]' \"$SUP\") -eq 2 ]]"
assert "the routed model is read from the profile at both sites" \
    "[[ \$(grep -c \"CX_MODEL_ARGS=(--model\" \"$SUP\") -eq 2 ]]"
assert "no codex launch merges stderr into the parsed stream (#199)" \
    "[[ \$(grep -A 8 'CCT_CODEX_BIN:-codex' \"$SUP\" | grep -c '2>&1') -eq 0 ]]"
# The separated stderr must not become an unscrubbed orphan: it carries
# codex's echoed prompt (the packet + patch on a delegate round).
assert "separated stderr is scrubbed before it persists" \
    "[[ \$(grep -c 'rt_scrub_out \"\$OUT.stderr\"' \"$SUP\") -eq 2 ]]"
assert "separated stderr rides with the transcript (diagnosable)" \
    "[[ \$(grep -c 'transcript-.attempt_no.log' \"$SUP\") -ge 4 ]]"
assert "separated stderr is always cleaned up (no /tmp orphans)" \
    "[[ \$(grep -c 'rm -f \"\$OUT\" \"\$OUT.stderr\"' \"$SUP\") -eq 4 ]]"

# BEHAVIOURAL, against a transcript captured from the real codex CLI
# (codex-cli 0.147.0). The structural assertions above bypass the backend
# branches; this exercises the actual result boundary.
CXLIVE="$REPO_DIR/tests/fixtures/codex/reconcile-verdict-live.jsonl"
CXDEC=$(mktemp); cp "$CXLIVE" "$CXDEC"
# the decoder is the unit under test — source it out of the supervisor
CXFN=$(mktemp); sed -n '/^rt_codex_decode()/,/^}/p' "$SUP" > "$CXFN"
# shellcheck source=/dev/null
source "$CXFN"

assert "live capture: verdict is INVISIBLE before decoding (the bug)" \
    "! grep -qE '^RECONCILE_VERDICT: (accepted|rejected)[[:space:]]*\$' \"$CXDEC\""
rt_codex_decode "$CXDEC" "$CXDEC.txt"
assert "live capture: verdict parses in the decoded view (the fix)" \
    "grep -qE '^RECONCILE_VERDICT: (accepted|rejected)[[:space:]]*\$' \"$CXDEC.txt\""
assert "live capture: the RAW stream is preserved in place, not copied aside" \
    "grep -q 'thread.started' \"$CXDEC\""
assert "decoder produces no view for a non-codex stream" \
    "printf 'RECONCILE_VERDICT: accepted\\n' > \"$CXDEC.plain\"; rt_codex_decode \"$CXDEC.plain\" \"$CXDEC.plain.txt\"; [[ ! -e \"$CXDEC.plain.txt\" ]]"
# the captured stderr carries an ERROR line — proof the #199 hazard is
# live, and that it must never reach the parsed stream
assert "live capture: real codex stderr carries noise the parser must not see" \
    "grep -q 'ERROR' \"$REPO_DIR/tests/fixtures/codex/reconcile-verdict-live.stderr\""

# THE failover regression. A rate limit appears in an error event or a
# command's output — never inside agent_message.text. An earlier decode
# collapsed $OUT to the agent message, which classified a rate-limited
# round as `unknown` and defeated failover. The raw stream must survive
# decoding intact.
CXRL=$(mktemp)
cat > "$CXRL" <<'RLEOF'
{"type":"thread.started","thread_id":"t1"}
{"type":"item.completed","item":{"id":"i0","type":"agent_message","text":"Working on it."}}
{"type":"error","message":"rate limit reached; try again later"}
RLEOF
CXRL_LINES=$(wc -l < "$CXRL" | tr -d ' ')
rt_codex_decode "$CXRL" "$CXRL.txt"
# Drive the SHARED classifier, not a word search: a regression in
# rr_classify must fail this test, and grepping for "rate limit" would
# not notice one.
# shellcheck source=/dev/null
source "$REPO_DIR/scripts/lib/routing-result.sh" 2>/dev/null || true
CXRL_CLASS="$(rr_classify 1 "$CXRL" 2>/dev/null | jq -r '.failure_class // "none"' 2>/dev/null || echo classifier_unavailable)"
assert "failover: rr_classify still returns rate_limited after decoding" \
    "[[ \"$CXRL_CLASS\" == rate_limited ]]"
assert "failover: the raw stream is not truncated by decoding" \
    "[[ \$(wc -l < \"$CXRL\" | tr -d ' ') -eq $CXRL_LINES ]]"
assert "failover: the decoded view holds only the agent message" \
    "[[ \$(wc -l < \"$CXRL.txt\" | tr -d ' ') -eq 1 ]] && grep -qx 'Working on it.' \"$CXRL.txt\""
assert "failover: the decoded view does NOT carry the error text" \
    "! grep -qiE 'rate limit' \"$CXRL.txt\""
# the counterfactual: classifying the DECODED view (what the destructive
# first fix did) loses the class entirely
CXRL_DECCLASS="$(rr_classify 1 "$CXRL.txt" 2>/dev/null | jq -r '.failure_class // "none"' 2>/dev/null || echo unavailable)"
assert "failover: classifying the decoded view would LOSE rate_limited" \
    "[[ \"$CXRL_DECCLASS\" != rate_limited ]]"
rm -f "$CXRL" "$CXRL.txt"

# the decoded view is a SIBLING, never a replacement
assert "decoder never mutates the file it reads" \
    "grep -q 'rt_codex_decode \"\$OUT\" \"\$OUT.txt\"' \"$SUP\""
assert "both siblings are exit-safe (trap-registered, not just rm'd)" \
    "grep -q \"trap 'rt_tmp_cleanup; run_unlock' EXIT\" \"$SUP\" && [[ \$(grep -c 'rt_tmp_track \"\$OUT\"' \"$SUP\") -eq 2 ]]"
# A SECOND `trap ... EXIT` replaces rather than appends. Adding one here
# silently disabled run_unlock and leaked the run lock — caught by
# routing-delegation/recovery, not by this suite. Exactly one handler.
# count STATEMENTS, not prose — a comment mentioning `trap ... EXIT`
# (including the one explaining this very hazard) is not a trap
assert "exactly one EXIT trap (a second would silently replace it)" \
    "[[ \$(grep -cE '^[[:space:]]*trap .* EXIT' \"$SUP\") -eq 1 ]]"
assert "the single handler still releases the run lock" \
    "grep -q 'run_unlock' <<< \"\$(grep 'trap .* EXIT' \"$SUP\")\""
assert "the decoded view is scrubbed before it persists" \
    "[[ \$(grep -c 'rt_scrub_out \"\$OUT.txt\"' \"$SUP\") -eq 2 ]]"
rm -f "$CXDEC" "$CXDEC.txt" "$CXDEC.plain" "$CXFN"

# ── issue #629: the launch, and what a driver exit means ──
# The default command is <the supervisor's repo>/scripts/auto-build-loop.sh,
# so these scenarios run a copy of the supervisor beside a stand-in driver.
# The stand-in records how it was launched, refuses --resume without a
# ledger and a start over one as the driver does, and then plays the
# project's step for that launch: $CCT_PROJECT_DIR/.step-<n>, or a finished
# run when there is none.
echo "--- #629: a stand-in driver ---"
KIT="$(mktemp -d)"
mkdir -p "$KIT/scripts" "$KIT/home"
cp "$SUP" "$KIT/scripts/"
cp -R "$REPO_DIR/scripts/lib" "$KIT/scripts/lib"
cat > "$KIT/scripts/auto-build-loop.sh" <<'STANDIN'
#!/usr/bin/env bash
set -eu
id="$1"; shift
echo "$id${*:+ $*}" >> "$CCT_PROJECT_DIR/.launches"
echo "${CCT_AUTOBUILD_PROFILE:-}|${CCT_PROFILE:-}|${CCT_AUTOBUILD_BACKEND:-}" >> "$CCT_PROJECT_DIR/.launch-env"
n="$(wc -l < "$CCT_PROJECT_DIR/.launches" | tr -d ' ')"
D="$CCT_PROJECT_DIR/${CCT_AUTOBUILD_DIR:-.cct/auto-build}/$id"
status() { mkdir -p "$D/escalations"; jq -n --arg s "$1" '{status: $s}' > "$D/state.json"; }
record() { # record <reason> <detail> [resolved] — the next escalation
  local k=1
  while [ -f "$D/escalations/esc-$k.json" ]; do k=$((k + 1)); done
  jq -n --arg id "esc-$k" --arg r "$1" --arg d "$2" --argjson done "${3:-false}" \
    '{id: $id, reason: $r, detail: $d, resolved: $done}' > "$D/escalations/esc-$k.json"
}
park() { status parked; record "$1" "$2"; echo "[auto-build] PARK: $1 — $2"; exit 4; }
if [ -f "$CCT_PROJECT_DIR/.step-$n" ] && grep -q '^# before any ledger' "$CCT_PROJECT_DIR/.step-$n"; then
  . "$CCT_PROJECT_DIR/.step-$n"
fi
if [ "${1:-}" = "--resume" ]; then
  [ -f "$D/state.json" ] || { echo "Error: --resume but no ledger at $D/state.json." >&2; exit 1; }
elif [ -f "$D/state.json" ]; then
  echo "Error: ledger already exists for '$id' ($D/state.json)." >&2; exit 1
fi
status building
if [ -f "$CCT_PROJECT_DIR/.step-$n" ]; then . "$CCT_PROJECT_DIR/.step-$n"; fi
status done
STANDIN

KSUP="$KIT/scripts/cooldown-supervisor.sh"
KDRV="$KIT/scripts/auto-build-loop.sh"
ESC_LIMIT='the session ended on a usage limit and did not complete (phase 1): "You'\''ve hit your 5-hour limit · resets 2:10am (America/New_York)" — its result reads subtype=success, is_error=true, api_error_status=429 (see /p/.cct/auto-build/demo/phase-1/build-result-1.json)'
HIT_LIMIT='the session hit the usage limit before it ended, so its result is not taken as finished work (phase 1): "Your usage limit was reached, so phase 1 is only partly done. None of the checkpoint criteria hold yet, and I ran no tests." — its result reads subtype=success, is_error=false (see /p/.cct/auto-build/demo/phase-1/build-result-1.json)'
KIT_SLEEP=true
kit_sup() { # kit_sup <worktree> [args...]; sets RC
  local w="$1"; shift
  RC=0
  env -u CCT_SUPERVISOR_HARNESS_CMD -u CCT_SUPERVISOR_USAGE_PATTERN -u CCT_SUPERVISOR_DIR \
      -u CCT_SUPERVISOR_NOW -u CCT_ROUTING_ARTIFACT_DIR -u CCT_AUTOBUILD_DIR \
      ${KIT_ROOT:+CCT_AUTOBUILD_DIR="$KIT_ROOT"} ${KIT_CMD:+CCT_SUPERVISOR_HARNESS_CMD="$KIT_CMD"} \
      HOME="$KIT/home" KIT_PROJ="$w" CCT_SUPERVISOR_SLEEP="$KIT_SLEEP" \
      CCT_SUPERVISOR_NOTIFY_CMD='printf "%s: %s\n" "$CCT_NOTIFY_REASON" "$CCT_NOTIFY_SUMMARY" >> "$KIT_PROJ/.notes"' \
    bash "$KSUP" demo --worktree "$w" --cooldown-sec 1 "$@" >"$w/.out" 2>&1 || RC=$?
}
kit_ledger() { # kit_ledger <worktree> <status> [root] — a driver ledger from before
  mkdir -p "$1/${3:-.cct/auto-build}/demo/escalations"
  jq -n --arg s "$2" '{status: $s}' > "$1/${3:-.cct/auto-build}/demo/state.json"
}
kit_esc() { # kit_esc <worktree> <n> <reason> <detail> <resolved>
  jq -n --arg id "esc-$2" --arg r "$3" --arg d "$4" --argjson done "$5" \
    '{id: $id, reason: $r, detail: $d, resolved: $done}' > "$1/.cct/auto-build/demo/escalations/esc-$2.json"
}
kit_park_step() { # kit_park_step <worktree> <n> <reason> <detail>
  printf 'park %q %q\n' "$3" "$4" > "$1/.step-$2"
}
# The launches of a project, joined: "demo;demo --resume".
launches() { if [[ -f "$1/.launches" ]]; then paste -sd';' "$1/.launches"; else echo none; fi; }
run_of() { jq -r "$2" "$1/.cct/supervisor/demo/run.json"; }
assert_same() { # assert_same <name> <expected> <actual>
  if [[ "$2" == "$3" ]]; then echo "  PASS: $1"; PASS=$((PASS + 1))
  else echo "  FAIL: $1 (expected '$2', got '$3')"; FAIL=$((FAIL + 1)); fi
}
assert_has() { # assert_has <name> <text> <part>
  if [[ "$2" == *"$3"* ]]; then echo "  PASS: $1"; PASS=$((PASS + 1))
  else echo "  FAIL: $1 ('$3' is not in '$2')"; FAIL=$((FAIL + 1)); fi
}
# <name> <worktree>: one launch, no cooldown, parked with exit 4.
assert_parked_at_once() {
  assert_same "$1: parks at once (exit | status | attempts | cooldowns)" "4|parked|1|0" \
    "$RC|$(run_of "$2" '"\(.status)|\(.attempts)|\(.cooldowns)"')"
}
# <name> <worktree>: one cooldown, then a resume that finishes.
assert_waited_out() {
  assert_same "$1: waited out once, then done" "0|done|2|1" \
    "$RC|$(run_of "$2" '"\(.status)|\(.attempts)|\(.cooldowns)"')"
}

echo "--- #629: a first launch starts the run (SC-1 to SC-5) ---"
W="$(mkproj done)"
kit_sup "$W" --profile advisory --backend pi
assert_exit "SC-1: no driver ledger → done" 0 "$RC"
assert_same "SC-1: one launch, without --resume or any other option" "demo" "$(launches "$W")"
assert_same "SC-1: ...with the supervisor's profile and backend" "advisory|advisory|pi" "$(cat "$W/.launch-env")"
assert_same "SC-1: the journal names the ledger it looked for" "the driver has no ledger at $W/.cct/auto-build/demo/state.json" \
  "$(jq -r 'select(.event == "launch_without_resume") | .detail' "$W/.cct/supervisor/demo/events.jsonl")"
rm -r "$W"

W="$(mkproj done)"; kit_ledger "$W" parked
kit_sup "$W" --profile advisory --backend pi
assert_exit "SC-2: a driver ledger is there → done" 0 "$RC"
assert_same "SC-2: ...resumed" "demo --resume" "$(launches "$W")"
assert_same "SC-2: ...with the same environment as a first launch" "advisory|advisory|pi" "$(cat "$W/.launch-env")"
rm -r "$W"

W="$(mkproj done)"; mkdir -p "$W/.cct/auto-build/demo/state.json"
kit_sup "$W"
assert_same "SC-3: state.json is a directory → --resume" "demo --resume" "$(launches "$W")"
rm -r "$W"
W="$(mkproj done)"; mkdir -p "$W/.cct/auto-build/demo"; ln -s "$W/absent" "$W/.cct/auto-build/demo/state.json"
kit_sup "$W"
assert_same "SC-3: state.json is a link with no target → --resume" "demo --resume" "$(launches "$W")"
rm -r "$W"

W="$(mkproj done)"; kit_ledger "$W" parked other/root
KIT_ROOT=other/root kit_sup "$W"
assert_same "SC-4: CCT_AUTOBUILD_DIR names the ledger's root → --resume" "0|demo --resume" "$RC|$(launches "$W")"
rm -r "$W"

W="$(mkproj done)"
printf '# before any ledger\necho "Error: not on the configured branch" >&2; exit 1\n' > "$W/.step-1"
kit_sup "$W"
assert_parked_at_once "SC-5: a first launch that ends before a ledger" "$W"
kit_sup "$W"
assert_same "SC-5: run again, it starts the run again and ends done" "0|done|demo;demo" "$RC|$(run_of "$W" .status)|$(launches "$W")"
assert_same "SC-5: ...two attempts recorded" "2" "$(run_of "$W" .attempts)"
rm -r "$W"

W="$(mkproj done)"
printf '# before any ledger\necho "HTTP 429"; exit 1\n' | tee "$W/.step-1" > "$W/.step-2"
kit_sup "$W" --max-attempts 2
assert_same "FR-14: launches without --resume are counted and capped" "5|failed|demo;demo" "$RC|$(run_of "$W" .status)|$(launches "$W")"
rm -r "$W"

echo "--- #629: a usage limit is waited out; a ledger that is gone is not started over (SC-6 to SC-8) ---"
W="$(mkproj done)"; kit_park_step "$W" 1 build_session_error "$ESC_LIMIT"
kit_sup "$W" --profile advisory
assert_waited_out "SC-6: a first launch stopped by the limit" "$W"
assert_same "SC-6: ...the second launch resumes" "demo;demo --resume" "$(launches "$W")"
assert_same "SC-6: ...and the evidence is the record's detail" "$ESC_LIMIT" "$(run_of "$W" .last_usage_evidence)"
rm -r "$W"

# During the cooldown the driver's ledger is moved aside.
printf '#!/usr/bin/env bash\nmv "$KIT_PROJ/.cct/auto-build/demo" "$KIT_PROJ/.aside"\n' > "$KIT/move-aside"
chmod +x "$KIT/move-aside"
for WAY in restored made; do
  W="$(mkproj done)"; kit_park_step "$W" 1 build_session_error "$ESC_LIMIT"
  KIT_SLEEP="$KIT/move-aside" kit_sup "$W" --profile advisory
  assert_same "SC-7 ($WAY): the ledger is gone → parked, no second launch" "4|parked|1|demo" \
    "$RC|$(run_of "$W" '"\(.status)|\(.attempts)"')|$(launches "$W")"
  assert_has "SC-7 ($WAY): ...the reason names the path" "$(run_of "$W" .last_reason)" "$W/.cct/auto-build/demo/state.json"
  assert_same "SC-7 ($WAY): ...and the notification carries the same text" "parked: $(run_of "$W" .last_reason)" "$(tail -1 "$W/.notes")"
  kit_sup "$W" --profile advisory
  assert_same "SC-7 ($WAY): run again unchanged → still parked, still one launch" "4|parked|1|demo" \
    "$RC|$(run_of "$W" '"\(.status)|\(.attempts)"')|$(launches "$W")"
  if [[ "$WAY" == restored ]]; then
    mv "$W/.aside" "$W/.cct/auto-build/demo"
    WANT="demo;demo --resume"
  else
    kit_park_step "$W" 2 review_breaker "stopped for the owner"
    CCT_PROJECT_DIR="$W" bash "$KDRV" demo >/dev/null 2>&1 || true
    WANT="demo;demo;demo --resume"
  fi
  kit_sup "$W" --profile advisory
  assert_same "SC-7 ($WAY): the ledger is back → resumed to done" "0|done|$WANT" "$RC|$(run_of "$W" .status)|$(launches "$W")"
  rm -r "$W"
done

# Found before the launch only: the launch itself loses the ledger.
W="$(mkproj done)"; kit_ledger "$W" parked
printf 'mv "$D" "$CCT_PROJECT_DIR/.aside"; exit 2\n' > "$W/.step-1"
kit_sup "$W"; kit_sup "$W"
assert_same "FR-3: a ledger found before a launch counts too" "4|demo --resume" "$RC|$(launches "$W")"
KIT_CMD='echo ok' kit_sup "$W"
assert_same "FR-5: CCT_SUPERVISOR_HARNESS_CMD runs as given over a ledger that is gone" "0|done|2" \
  "$RC|$(run_of "$W" '"\(.status)|\(.attempts)"')"
rm -r "$W"

cat > "$KIT/routing.toml" <<'REG'
schema_version = 1

[route_classes.tier1_only]
tier_order = ["tier1"]

[[profiles]]
id = "alpha"
backend = "claude-code"
provider = "anthropic-subscription"
model = "sonnet"
capability_tier = "tier1"
priority = 10
quota_pool = "poolA"
roles = ["build"]
tool_profile = "full-cct"
credential_mode = "claude-login"
data_policy = "approved-cloud"
REG
kit_routed() { # kit_routed <worktree> [args...]
  CCT_ROUTING_REGISTRY="$KIT/routing.toml" CCT_ROUTING_STATE="$1/.routing-state.json" kit_sup "$@" --routing
}
W="$(mkproj done)"
kit_routed "$W"
assert_same "SC-8: routed, no driver ledger → started without --resume" "0|demo" "$RC|$(launches "$W")"
kit_routed "$W"
assert_same "SC-8: routed again → --resume" "0|demo;demo --resume" "$RC|$(launches "$W")"
rm -r "$W"
W="$(mkproj open)"
kit_routed "$W"
mv "$W/.cct/auto-build/demo/state.json" "$W/.aside"
kit_routed "$W"
assert_same "FR-3: routed, the ledger its first launch made is gone → parked, not launched" "4|parked|1|demo" \
  "$RC|$(run_of "$W" '"\(.status)|\(.attempts)"')|$(launches "$W")"
assert "FR-3: ...and no routed attempt is left started without a result" \
  '[[ ! -e "$W/.cct/auto-build/demo/routing/started-2.json" ]]'
mv "$W/.aside" "$W/.cct/auto-build/demo/state.json"
kit_routed "$W"
assert_same "FR-3: ...the ledger is back → resumed" "demo;demo --resume" "$(launches "$W")"
rm -r "$W"

echo "--- #629: a stop is read from the driver's record (SC-9 to SC-18) ---"
W="$(mkproj done)"
kit_park_step "$W" 1 incomplete_phase 'phase 1 is not finished; the build session said: AUTO-BUILD-INCOMPLETE: disk quota values are not specified'
kit_sup "$W"
assert_parked_at_once "SC-9: an incomplete_phase stop that quotes 'quota'" "$W"
WANT="non-usage breaker: harness exit 4 — the driver parked with reason incomplete_phase, escalation esc-1"
assert_same "SC-9: the reason names the driver's reason and escalation" "$WANT" "$(run_of "$W" .last_reason)"
assert_same "SC-9: ...in the journal" "$WANT" "$(jq -r 'select(.event == "parked") | .detail' "$W/.cct/supervisor/demo/events.jsonl")"
assert_same "SC-9: ...in the notification" "parked: $WANT" "$(cat "$W/.notes")"
assert_has "SC-9: ...and on the printed line" "$(tail -1 "$W/.out")" "parked: $WANT"
rm -r "$W"

W="$(mkproj done)"; kit_park_step "$W" 1 build_session_error "$HIT_LIMIT"
kit_sup "$W"
assert_waited_out "SC-10: 'the session hit the usage limit'" "$W"
assert_same "SC-10: ...the evidence is the record's detail" "$HIT_LIMIT" "$(run_of "$W" .last_usage_evidence)"
rm -r "$W"
# (SC-6 is the other form.)

# <scenario> <reason> <detail>: a stop for a person, whatever its words.
person_stop() {
  local w; w="$(mkproj done)"
  kit_park_step "$w" 1 "$2" "$3"
  kit_sup "$w"
  assert_parked_at_once "$1" "$w"
  rm -r "$w"
}
person_stop "SC-11: an error result that quotes limit words" build_session_error \
  'the session ended with an error result and did not complete (phase 1): "quota check: rate limit 429" — its result reads subtype=success, is_error=true'
person_stop "SC-12: the limit words quoted under incomplete_phase" incomplete_phase "$ESC_LIMIT"
person_stop "SC-12: the limit words after another opening" build_session_error "build session said: \"$ESC_LIMIT\""
person_stop "SC-13: provider_unavailable without a limit" provider_unavailable "reviewer 'deepseek' failed healthcheck"

W="$(mkproj done)"; kit_park_step "$W" 1 provider_unavailable "reviewer 'deepseek': HTTP 429 Too Many Requests"
kit_sup "$W"
assert_waited_out "SC-13: provider_unavailable on a rate limit" "$W"
rm -r "$W"

W="$(mkproj done)"; printf 'status milestone-paused; echo "phase 2: the rate limiter"; exit 3\n' > "$W/.step-1"
kit_sup "$W"
assert_parked_at_once "SC-14: a milestone pause that prints 'rate limiter'" "$W"
assert_same "SC-14: ...and says so" "non-usage breaker: harness exit 3 — the driver paused at a milestone" "$(run_of "$W" .last_reason)"
rm -r "$W"

# <scenario> <step>: exit 4 over an older open limit record, with no stop
# record of this launch.
no_stop_record() {
  local w; w="$(mkproj done)"
  kit_ledger "$w" parked
  kit_esc "$w" 1 build_session_error "$ESC_LIMIT" false
  printf '%s\necho "usage limit"; exit 4\n' "$2" > "$w/.step-1"
  kit_sup "$w"
  assert_parked_at_once "SC-15: $1" "$w"
  assert_has "SC-15: ...and says where it looked" "$(run_of "$w" .last_reason)" \
    "no open escalation record of this launch was found in $w/.cct/auto-build/demo/escalations"
  rm -r "$w"
}
no_stop_record "an older open limit record is the only one" ':'
no_stop_record "the newest record is not valid JSON" 'echo "{not json" > "$D/escalations/esc-2.json"'
no_stop_record "the newest record is resolved" 'record build_session_error "the session ended on a usage limit and more" true'

W="$(mkproj done)"; kit_ledger "$W" parked
for n in 1 2 3 4 5 6 7 8 9; do kit_esc "$W" "$n" review_breaker "decided" true; done
kit_park_step "$W" 1 build_session_error "$ESC_LIMIT"
kit_sup "$W"
assert_waited_out "FR-9: the tenth escalation is higher than the ninth" "$W"
rm -r "$W"

for ST in parked milestone-paused terminated_policy; do
  W="$(mkproj done)"; kit_ledger "$W" "$ST"
  printf 'status %s; echo "Error: refused; the build session said: disk quota"; exit 1\n' "$ST" > "$W/.step-1"
  kit_sup "$W"
  assert_parked_at_once "SC-16: exit 1 over a ledger that reads $ST" "$W"
  assert_same "SC-16: ...and says so" \
    "non-usage breaker: harness exit 1 — the driver's ledger $W/.cct/auto-build/demo/state.json reads status $ST" "$(run_of "$W" .last_reason)"
  rm -r "$W"
done
W="$(mkproj done)"; printf '# before any ledger\necho "disk quota"; exit 1\n' > "$W/.step-1"
kit_sup "$W"
assert_waited_out "SC-16: the same exit with no driver ledger, as before" "$W"
rm -r "$W"

W="$(mkproj done)"; printf 'status done; echo "phase 1: rate limit handling landed"; exit 0\n' > "$W/.step-1"
kit_sup "$W"
assert_same "SC-17: a landed run that prints 'rate limit' is done, with no cooldown" "0|done|1|0|null" \
  "$RC|$(run_of "$W" '"\(.status)|\(.attempts)|\(.cooldowns)|\(.last_usage_evidence)"')"
rm -r "$W"

echo "--- #629: with --routing, the routing rules get the driver's record, not a person's stop ---"
routing_of() { # routing_of <worktree> <filter> — "none" when nothing was written
  if [[ -f "$1/.routing-state.json" ]]; then jq -r "$2" "$1/.routing-state.json"; else echo none; fi
}
routed_result() { jq -r "$2" "$1/.cct/auto-build/demo/routing/result-1.json"; }
routed_stop_events() { # what the journal says was read instead of the output
  jq -r 'select(.event == "routing_driver_stop") | .detail' "$1/.cct/supervisor/demo/events.jsonl"
}
# <name> <worktree> <note>: one launch, parked, with the note wherever the
# reason is shown, and nothing written against the profile or its pool.
assert_routed_person_stop() {
  local want="routing_unknown_failure: $3; the launch's output is not searched for a provider failure — no retry, no failover"
  assert_same "$1: parks after one launch (exit | status | launches)" "4|parked|1" \
    "$RC|$(run_of "$2" .status)|$(grep -c '' "$2/.launches")"
  assert_same "$1: ...the reason says what decided it" "$want" "$(run_of "$2" .last_reason)"
  assert_same "$1: ...in the journal" "$want" "$(jq -r 'select(.event == "parked") | .detail' "$2/.cct/supervisor/demo/events.jsonl")"
  assert_same "$1: ...in the notification" "routing: $want" "$(cat "$2/.notes")"
  assert_has "$1: ...and on the printed line" "$(tail -1 "$2/.out")" "parked: $want"
  assert_same "$1: ...no profile is disabled and no pool is cooling" "none" \
    "$(routing_of "$2" '[((.profiles // {}), (.pools // {})) | .[] | .state | select(. == "disabled" or . == "cooldown")] | join(",") | if . == "" then "none" else . end')"
}

W="$(mkproj done)"
kit_park_step "$W" 1 incomplete_phase 'phase 1 is not finished; the build session said: AUTO-BUILD-INCOMPLETE: the rate limit value is not specified'
kit_routed "$W" --profile advisory
assert_routed_person_stop "routed: incomplete_phase that quotes 'rate limit'" "$W" \
  "the driver parked with reason incomplete_phase, escalation esc-1"
assert_same "routed: ...the attempt keeps a complete record (class | action | legacy evidence)" "unknown|park|null" \
  "$(routed_result "$W" '"\(.result.failure_class)|\(.decision.action)|\(.legacy_usage_fallback)"')"
assert "routed: ...with its checkpoint, and a transcript that is the whole output" \
  '[[ -f "$W/.cct/auto-build/demo/routing/checkpoint-1.json" ]] && grep -q "PARK: incomplete_phase — .*rate limit" "$W/.cct/auto-build/demo/routing/transcript-1.log"'
assert_same "routed: ...and one journal entry says what was read" \
  "the driver parked with reason incomplete_phase, escalation esc-1" "$(routed_stop_events "$W")"
kit_routed "$W" --profile advisory
assert_same "routed: started again after the owner's decision, it resumes to done" "0|done|demo;demo --resume" \
  "$RC|$(run_of "$W" .status)|$(launches "$W")"
assert "routed: ...and no attempt was reported indeterminate" \
  '! grep -q routing_attempt_indeterminate "$W/.cct/supervisor/demo/events.jsonl"'
rm -r "$W"

W="$(mkproj done)"
kit_park_step "$W" 1 review_breaker 'high: an unauthorized caller reaches the handler'
kit_routed "$W" --profile advisory
assert_routed_person_stop "routed: review_breaker that quotes 'unauthorized'" "$W" \
  "the driver parked with reason review_breaker, escalation esc-1"
rm -r "$W"

W="$(mkproj done)"
kit_park_step "$W" 1 incomplete_phase 'the build session said: the text for "usage limit reached" is not specified'
kit_routed "$W" --profile advisory
assert_routed_person_stop "routed: incomplete_phase that quotes 'usage limit reached'" "$W" \
  "the driver parked with reason incomplete_phase, escalation esc-1"
rm -r "$W"

W="$(mkproj done)"
kit_park_step "$W" 1 incomplete_phase 'the rate limit value is not specified'
kit_routed "$W" --profile unattended
assert_same "routed: the same stop under --profile unattended ends failed, as every such park" "5|failed|demo" \
  "$RC|$(run_of "$W" .status)|$(launches "$W")"
rm -r "$W"

W="$(mkproj done)"; printf 'status milestone-paused; echo "phase 2: the rate limiter"; exit 3\n' > "$W/.step-1"
kit_routed "$W" --profile advisory
assert_routed_person_stop "routed: a milestone pause that prints 'rate limiter'" "$W" "the driver paused at a milestone"
rm -r "$W"

W="$(mkproj done)"; kit_ledger "$W" parked
printf 'status parked; echo "Error: refused; the build session said: rate limit"; exit 1\n' > "$W/.step-1"
kit_routed "$W" --profile advisory
assert_routed_person_stop "routed: exit 1 over a ledger that reads parked" "$W" \
  "the driver's ledger $W/.cct/auto-build/demo/state.json reads status parked"
rm -r "$W"

W="$(mkproj done)"; kit_ledger "$W" parked
kit_esc "$W" 1 provider_unavailable "HTTP 429 Too Many Requests" false
printf 'echo "rate limit"; exit 4\n' > "$W/.step-1"
kit_routed "$W" --profile advisory
assert_routed_person_stop "routed: exit 4 with only an older open record" "$W" \
  "no open escalation record of this launch was found in $W/.cct/auto-build/demo/escalations"
rm -r "$W"

W="$(mkproj done)"; kit_park_step "$W" 1 build_session_error "$ESC_LIMIT"
kit_routed "$W" --profile advisory
assert_same "routed: a session that ended on the usage limit still cools its pool (class | pool)" "quota_exhausted|cooldown" \
  "$(routed_result "$W" .result.failure_class)|$(routing_of "$W" '.pools.poolA.state')"
assert_same "routed: ...its legacy evidence is the record's detail" "$ESC_LIMIT" "$(routed_result "$W" .legacy_usage_fallback)"
rm -r "$W"

W="$(mkproj done)"; kit_park_step "$W" 1 provider_unavailable "reviewer 'deepseek': HTTP 429 Too Many Requests"
kit_routed "$W" --profile advisory
assert_same "routed: a reviewer's 429 is retried once and the run ends done" "rate_limited|0|done|demo;demo --resume" \
  "$(routed_result "$W" .result.failure_class)|$RC|$(run_of "$W" .status)|$(launches "$W")"
rm -r "$W"

W="$(mkproj done)"
printf 'echo "phase 1: the page says: hit your usage limit"\npark provider_unavailable %q\n' \
  "reviewer 'deepseek': HTTP 429 Too Many Requests" > "$W/.step-1"
kit_routed "$W" --profile advisory
assert_same "routed: the provider's own error decides, not words quoted before it (class | pool state)" "rate_limited|none" \
  "$(routed_result "$W" .result.failure_class)|$(routing_of "$W" '.pools.poolA.state // "none"')"
assert_same "routed: ...and the journal says whose detail was read" \
  "the driver parked with reason provider_unavailable, escalation esc-1: its detail is read, not the launch's output" "$(routed_stop_events "$W")"
rm -r "$W"

W="$(mkproj done)"; printf '# before any ledger\necho "HTTP 429 rate limit"; exit 1\n' > "$W/.step-1"
kit_routed "$W" --profile advisory
assert_same "routed: exit 1 with no driver ledger is still read from its output" "rate_limited|0|demo;demo|" \
  "$(routed_result "$W" .result.failure_class)|$RC|$(launches "$W")|$(routed_stop_events "$W")"
rm -r "$W"

# The driver writes "the session $what (phase N)", so its source holds each
# opening without the first two words.
DRV_SRC="$REPO_DIR/scripts/auto-build-loop.sh"
eval "$(sed -n '/^DRIVER_LIMIT_OPENINGS=(/,/^)/p' "$SUP")"
assert_same "SC-18: the supervisor knows both openings" "2" "${#DRIVER_LIMIT_OPENINGS[@]}"
for OPENING in "${DRIVER_LIMIT_OPENINGS[@]}"; do
  assert_same "SC-18: the driver still writes '$OPENING'" "1" "$(grep -cF "what=\"${OPENING#the session }" "$DRV_SRC")"
done
assert "SC-18: ...right after 'the session'" 'grep -qF "\"the session \$what (phase" "$DRV_SRC"'
rm -r "$KIT"

echo ""
echo "========================================="
echo "  cooldown-supervisor tests: $PASS passed, $FAIL failed"
echo "========================================="
[[ $FAIL -eq 0 ]]
