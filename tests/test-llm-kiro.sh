#!/usr/bin/env bash
# test-llm-kiro.sh — Kiro on the LLM catalog (#400 slice S8, #566): the
# catalog's kiro bindings (managed providers only), the kiro rule row, the
# plan `cct harness explain kiro` prints, kiro-code --llm (native
# passthrough, refusals, `chat --model`, stamps under a launch id matched to
# Kiro's sessions, resume with the stamped --model), `cct llm sessions
# --harness kiro`, `cct llm test --harness kiro` by the managed-harness
# contract (the guard as a preToolUse hook, an unknown model, no login),
# `cct doctor` and adapters/kiro/setup.sh.
#
# Kiro serves its own models, so no endpoint is stubbed: the mock
# (tests/fixtures/llm-mock-kiro.py) is the `kiro-cli` first on PATH and its
# model too, as the S8 capture saw the real kiro-cli 2.36.0 behave. Every
# run has its own HOME and CCT home; nothing leaves the machine.
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=/dev/null
source "$SCRIPT_DIR/test-counts.env"
CCT="$REPO_DIR/scripts/cct"
KIRO_CODE="$REPO_DIR/adapters/kiro/bin/kiro-code"
SCHEMA="$REPO_DIR/shared/schemas/llm-catalog-cli.schema.json"
RULES="$REPO_DIR/shared/llm/compat-rules.json"

PASS=0; FAIL=0; SKIPPED=0
assert_eq() {
    local name="$1" expected="$2" actual="$3"
    if [[ "$expected" == "$actual" ]]; then PASS=$((PASS+1)); echo "  PASS: $name";
    else FAIL=$((FAIL+1)); echo "  FAIL: $name (expected '$expected', got '$actual')"; fi
}
assert_contains() {
    local name="$1" haystack="$2" needle="$3"
    if echo "$haystack" | grep -qF -- "$needle"; then PASS=$((PASS+1)); echo "  PASS: $name";
    else FAIL=$((FAIL+1)); echo "  FAIL: $name (expected to contain '$needle')"; echo "$haystack" | sed 's/^/        | /' | head -8; fi
}

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
PROJ="$TMP/proj"; mkdir -p "$PROJ"; PROJ=$(cd "$PROJ" && pwd -P)
MOCK_BIN="$TMP/bin"; mkdir -p "$MOCK_BIN"
MOCK="$TMP/mock-kiro-$$-$RANDOM.py"   # a path of this run's own
cp "$REPO_DIR/tests/fixtures/llm-mock-kiro.py" "$MOCK"
printf '#!/bin/sh\nexec python3 "%s" "$@"\n' "$MOCK" > "$MOCK_BIN/kiro-cli"; chmod +x "$MOCK_BIN/kiro-cli"
PROBE_TMP="$TMP/probe-tmp"; mkdir -p "$PROBE_TMP"
ARGV_LOG="$TMP/argv.jsonl"

# home <name>: a HOME whose catalog has ks@ks-kiro (claude-sonnet-4.5) and
# kh@kh-kiro (claude-haiku-4.5) on Kiro's own login, kx@kx-kiro on a model
# Kiro does not offer, and api@api-kiro, an endpoint binding Kiro cannot use.
home() {
    local h="$TMP/$1"
    mkdir -p "$h/.cct"
    cat > "$h/.cct/llms.toml" <<'EOF'
schema_version = 1

[providers.kiro]
display_name = "Kiro"
kind = "managed"
credential_mode = "native"

[providers.p]
display_name = "Provider P"
kind = "api"
credential_mode = "none"

[endpoints.e]
provider = "p"
protocol = "anthropic-messages"
base_url = "http://127.0.0.1:9"
auth_header = "none"

[llms.ks]
provider = "kiro"
model = "claude-sonnet-4.5"

[llms.kh]
provider = "kiro"
model = "claude-haiku-4.5"

[llms.kx]
provider = "kiro"
model = "cct-no-such-model"

[llms.api]
provider = "p"
model = "m"

[bindings.ks-kiro]
harness = "kiro"
llm = "ks"

[bindings.kh-kiro]
harness = "kiro"
llm = "kh"

[bindings.kx-kiro]
harness = "kiro"
llm = "kx"

[bindings.api-kiro]
harness = "kiro"
llm = "api"
endpoint = "e"
EOF
    printf '%s' "$h"
}

# run <kind: cct|launcher> <home> [VAR=value ...] -- <args>: RC, OUT (stdout) and ERR (stderr), from the project
run() {
    local kind="$1" h="$2" envs=() cmd; shift 2
    while [[ $# -gt 0 && "$1" != "--" ]]; do envs+=("$1"); shift; done
    shift
    if [[ "$kind" == cct ]]; then cmd="$CCT"; else cmd="$KIRO_CODE"; fi
    RC=0
    OUT=$(cd "$PROJ" && env -u CCT_HOME -u KIRO_API_KEY -u CCT_LLM_PROBE_CMD -u CCT_REPO_DIR -u CCT_MOCK_KIRO_SWITCH \
        HOME="$h" PATH="$MOCK_BIN:$PATH" TMPDIR="$PROBE_TMP" CCT_MOCK_KIRO_LOG="$ARGV_LOG" CCT_LLM_PROBE_TIMEOUT_SEC=20 \
        ${envs[@]+"${envs[@]}"} bash "$cmd" "$@" < /dev/null 2> "$TMP/stderr") || RC=$?
    ERR=$(cat "$TMP/stderr")
}
# kiro-cli's runs, leaving out the `--version` and `whoami` around them
runs() { { jq -c 'select(.argv != ["--version"] and .argv != ["whoami"])' "$ARGV_LOG" 2>/dev/null || true; } | grep -c . || true; }
last_argv() { jq -c 'select(.argv != ["--version"] and .argv != ["whoami"]) | .argv' "$ARGV_LOG" | tail -1; }
stamps() { ls "$1/.cct/llm-sessions/kiro" 2>/dev/null | tr '\n' ' ' | sed 's/ $//'; }
kr_session() { ls -t "$1/.kiro/sessions/cli/"*.json 2>/dev/null | head -1 | xargs -n1 basename 2>/dev/null | sed 's/\.json$//'; }

# ── The catalog and the rule table (S8.2) ──
echo "=== catalog, rules and plan ==="
H=$(home base)
run cct "$H" -- llm validate
assert_eq "catalog: kiro bindings validate" "0" "$RC"
sed 's/^llm = "ks"$/llm = "ks"\nreasoning_effort = "high"/' "$H/.cct/llms.toml" > "$TMP/bad.toml"
run cct "$H" -- llm validate "$TMP/bad.toml"
assert_contains "catalog: a tuning key on a kiro binding is refused by name (FR-23: --model and nothing else)" "$OUT$ERR" "reasoning_effort"
assert_eq "rules: kiro requires neither model_identity nor streaming (the owner's ruling of 2026-12-02); the table is version 5" \
    "tool_call tool_result output_parsing clean_exit|5|true" \
    "$(jq -r '"\(.harnesses.kiro.required | join(" "))|\(.rule_version)|\(.harnesses.kiro.managed)"' "$RULES")"

run cct "$H" -- harness explain kiro --llm ks
EXPLAIN="$OUT"
assert_contains "explain: kiro-cli chat --model <model>, ahead of the user's arguments" "$EXPLAIN" "--model claude-sonnet-4.5"
assert_contains "explain: ...reached through Kiro's own login, no endpoint" "$EXPLAIN" "endpoint  none: kiro's own login"
run cct "$H" -- harness explain kiro --llm ks --json
PLAN="$OUT"
assert_eq "explain --json: kiro-cli, chat --model; nothing set, removed or written" "kiro-cli|chat --model claude-sonnet-4.5|[]|[]|[]" \
    "$(jq -r '"\(.executable)|\(.argv | join(" "))|\(.env_clear | tojson)|\(.env_names | tojson)|\(.overlay | tojson)"' <<< "$PLAN")"
run cct "$H" -- harness explain kiro --llm api
assert_eq "explain: an endpoint binding is unsupported on kiro, as the rule table's kiro row says" "3|1" \
    "$RC|$(grep -cF "kiro reaches only its own managed models; endpoint 'e' cannot be used" <<< "$OUT")"

# ── kiro-code without --llm: as it was (FR-11, FR-27) ──
echo "=== kiro-code, native ==="
run launcher "$H" -- chat --no-interactive "say hi"
assert_eq "native: kiro-cli gets the arguments, byte for byte" "0|[\"chat\",\"--no-interactive\",\"say hi\"]" "$RC|$(last_argv)"
run launcher "$H" -- --allow-unverified --no-interactive x
assert_eq "native: --allow-unverified needs --llm or a stamped session" "1|1" "$RC|$(grep -c 'applies only to a launch with --llm' <<< "$ERR")"

# ── kiro-code --llm: refused before kiro-cli runs (FR-12, FR-18, FR-23) ──
echo "=== kiro-code --llm, refusals ==="
refused() {  # <name> <expected text> -- <kiro-code args>
    local name="$1" want="$2" before; shift 3
    before=$(runs)
    run launcher "$H" -- "$@"
    assert_eq "refused: $name" "3|1|$before" "$RC|$(grep -cF -- "$want" <<< "$ERR")|$(runs)"
}
refused "untested, without --allow-unverified" "ks@ks-kiro has not passed a test on kiro" -- --llm ks --no-interactive hi
refused "--model, which would change the model" "'--model' would change the model --llm ks selects" -- --llm ks --allow-unverified --model claude-haiku-4.5 hi
refused "-r, the session Kiro picks" "-r takes whichever session Kiro picks (its most recent)" -- --llm ks --allow-unverified -r
refused "--resume-picker" "the resume picker lets Kiro choose the session" -- --llm ks --allow-unverified --resume-picker
refused "a subcommand that starts no session" "'login' starts no session" -- --llm ks --allow-unverified login
refused "--list-models, which starts none" "--list-models starts no session" -- --llm ks --allow-unverified chat --list-models
refused "--cloud, a session this machine never sees" "--cloud runs the session in a cloud sandbox" -- --llm ks --allow-unverified --cloud
refused "--help" "--help and --version start no session" -- --llm ks --help
refused "an endpoint binding" "api@api-kiro is unsupported on kiro" -- --llm api --allow-unverified hi
assert_contains "refused: ...an endpoint binding says why" "$ERR" "kiro reaches no endpoint: it serves its own models under its own login"

# ── kiro-code --llm: launch and stamp (FR-17; the owner's rulings of 2026-12-02) ──
echo "=== kiro-code --llm, launch and stamp ==="
run launcher "$H" -- --llm ks --allow-unverified --no-interactive "say hi"
LID=$(sed -nE 's/^\[kiro-code\] launch ([0-9a-f-]{36}): .*/\1/p' <<< "$ERR")
assert_eq "launch: kiro-cli chat --model <model>, then the user's arguments" \
    "0|[\"chat\",\"--model\",\"claude-sonnet-4.5\",\"--no-interactive\",\"say hi\"]" "$RC|$(last_argv)"
assert_eq "launch: ...stamped under its launch id before kiro-cli ran, the session's id unknown yet" "launch-$LID.json|null|claude-sonnet-4.5" \
    "$(stamps "$H")|$(jq -r .session_id "$H/.cct/llm-sessions/kiro/launch-$LID.json")|$(jq -r .requested_model "$H/.cct/llm-sessions/kiro/launch-$LID.json")"
run launcher "$H" -- --llm kh --allow-unverified chat --no-interactive "haiku"
assert_eq "launch: the user's own chat is folded into the launch's, never doubled" \
    "[\"chat\",\"--model\",\"claude-haiku-4.5\",\"--no-interactive\",\"haiku\"]" "$(last_argv)"

# ── Matching: the stamp finds the session Kiro named ──
echo "=== sessions: matching and resume ==="
run cct "$H" -- llm sessions --harness kiro --json
SESSIONS="$OUT"
SID=$(jq -r '.sessions[] | select(.target == "ks@ks-kiro") | .session_id' <<< "$SESSIONS")
assert_eq "sessions: the launch is matched by model, project and start time, re-keyed to Kiro's id, promoted from its files" \
    "established|claude-sonnet-4.5|0|true" \
    "$(jq -r --arg s "$SID" '.sessions[] | select(.session_id == $s) | "\(.status)|\(.effective_model)|"' <<< "$SESSIONS")$(jq '.unmatched_launches | length' <<< "$SESSIONS")|$([[ -f "$H/.cct/llm-sessions/kiro/$SID.json" ]] && echo true || echo false)"
run cct "$H" -- llm sessions --harness kiro
assert_contains "sessions: the text says how to resume one" "$OUT" "Resume one by its id, on the target it was started with: kiro-code --resume-id <session>"

run launcher "$H" -- --allow-unverified --resume-id "$SID" --no-interactive again
assert_eq "resume without --llm: the stamped target is restored, with its --model (the owner's ruling of 2026-12-02)" \
    "0|1|[\"chat\",\"--model\",\"claude-sonnet-4.5\",\"--resume-id\",\"$SID\",\"--no-interactive\",\"again\"]" \
    "$RC|$(grep -c "session $SID was started with --llm ks@ks-kiro: resuming it on that target." <<< "$ERR")|$(last_argv)"
run launcher "$H" -- --resume-id "$SID" --no-interactive again
assert_eq "resume without --llm: ...and the gate still applies" "3|1" "$RC|$(grep -c 'has not passed a test on kiro' <<< "$ERR")"
run launcher "$H" -- --llm kh --allow-unverified --resume-id "$SID" x
assert_eq "resume with another target: refused; Kiro has no fork, so the way out is a new session" "3|1|1" \
    "$RC|$(grep -c "was started with ks@ks-kiro, not kh@kh-kiro" <<< "$ERR")|$(grep -cF "Or start a new session with --llm kh@kh-kiro." <<< "$ERR")"
run launcher "$H" -- --llm ks --allow-unverified --resume-id 00000000-0000-4000-8000-000000000000 x
assert_eq "resume with --llm of a session with no stamp: refused, its target unknown" "3|1" "$RC|$(grep -c 'has no stamp, so the target it was started with is unknown' <<< "$ERR")"
cp "$H/.cct/llms.toml" "$TMP/llms.saved"
sed -i.bak 's/^model = "claude-sonnet-4.5"$/model = "claude-haiku-4.5"/' "$H/.cct/llms.toml"
run launcher "$H" -- --allow-unverified --resume-id "$SID" x
assert_eq "resume: a changed launch identity is refused, whatever the gate allows" "3|1" "$RC|$(grep -c 'the launch identity of ks@ks-kiro changed since session' <<< "$ERR")"
cp "$TMP/llms.saved" "$H/.cct/llms.toml"
run launcher "$H" -- -r --no-interactive x
assert_eq "native -r: runs, with the notice that nothing checks its LLM" "0|1" "$RC|$(grep -c 'this resumes a session Kiro picks, with no check of the LLM' <<< "$ERR")"

# A launch that saved no session (the mock saves none before a first message).
UH=$(home unmatched)
run launcher "$UH" -- --llm ks --allow-unverified
run cct "$UH" -- llm sessions --harness kiro --json
assert_eq "unmatched: a launch that started no session is listed as such" "0|1|false" \
    "$(jq -r '"\(.sessions | length)|\(.unmatched_launches | length)|\(.unmatched_launches[0].ambiguous)"' <<< "$OUT")"
run cct "$UH" -- llm sessions --harness kiro
assert_contains "unmatched: ...and the text says no Kiro session fits it yet" "$OUT" "no Kiro session fits it yet"
# Two sessions in one launch's window: neither is claimed.
AH=$(home ambiguous)
run launcher "$AH" -- --llm ks --allow-unverified --no-interactive "first"
( cd "$PROJ" && env HOME="$AH" PATH="$MOCK_BIN:$PATH" kiro-cli chat --no-interactive --model claude-sonnet-4.5 "second" < /dev/null > /dev/null 2>&1 )
run cct "$AH" -- llm sessions --harness kiro --json
AMB="$OUT"
assert_eq "ambiguous: a launch two sessions fit claims neither, and is listed as ambiguous" "0|1|true" \
    "$(jq -r '"\(.sessions | length)|\(.unmatched_launches | length)|\(.unmatched_launches[0].ambiguous)"' <<< "$AMB")"
# A session in the second of the next launch's stamp is that launch's
# (#560's review; Kiro's window is Codex's): a launch that saved none, then
# another of the same target whose session Kiro started in the second of its
# stamp. The times are set here, so the run does not depend on how fast the
# launcher or the mock is.
BH=$(home both)
run launcher "$BH" -- --llm ks --allow-unverified
run launcher "$BH" -- --llm ks --allow-unverified --no-interactive "only"
B_STAMPS=$(for f in "$BH/.cct/llm-sessions/kiro/"launch-*.json; do printf '%s %s\n' "$(jq -r .created_at "$f")" "$f"; done | sort | cut -d' ' -f2-)
B_T=(2026-11-30T12:00:21Z 2026-11-30T12:00:24Z); i=0
while IFS= read -r f; do
    jq -c --arg t "${B_T[$i]}" '.created_at = $t' "$f" > "$TMP/both.json"; cat "$TMP/both.json" > "$f"; i=$((i + 1))
done <<< "$B_STAMPS"
B_SESSION=$(kr_session "$BH")
jq '.created_at = "2026-11-30T12:00:24.500000Z"' "$BH/.kiro/sessions/cli/$B_SESSION.json" > "$TMP/both.json"
cat "$TMP/both.json" > "$BH/.kiro/sessions/cli/$B_SESSION.json"
run cct "$BH" -- llm sessions --harness kiro --json
assert_eq "matching: a session started in the second of the next launch's stamp is that launch's; the earlier launch, which saved none, stays unmatched" \
    "$B_SESSION|24|1|false" \
    "$(jq -r '"\(.sessions[0].session_id)|\(.sessions[0].created_at[17:19])|\(.unmatched_launches | length)|\(.unmatched_launches[0].ambiguous)"' <<< "$OUT")"
# The session files read are those written since the day before the oldest
# unmatched launch (#577's review): one last written before it is skipped
# unread, and read again once written since.
OH=$(home old)
run launcher "$OH" -- --llm ks --allow-unverified --no-interactive "dated"
O_SESSION=$(kr_session "$OH")
touch -t 202501010000 "$OH/.kiro/sessions/cli/$O_SESSION.json"
run cct "$OH" -- llm sessions --harness kiro --json
O_BEFORE=$(jq -r '"\(.sessions | length)|\(.unmatched_launches | length)"' <<< "$OUT")
touch "$OH/.kiro/sessions/cli/$O_SESSION.json"
run cct "$OH" -- llm sessions --harness kiro --json
assert_eq "matching: a session file last written before the oldest unmatched launch is skipped; written since, it is matched" \
    "0|1 1|0" "$O_BEFORE $(jq -r '"\(.sessions | length)|\(.unmatched_launches | length)"' <<< "$OUT")"
# One session two launches fit: two launches stamped in one second, and a
# session of that second. Neither claims it.
SH=$(home same)
run launcher "$SH" -- --llm ks --allow-unverified
run launcher "$SH" -- --llm ks --allow-unverified --no-interactive "only"
for f in "$SH/.cct/llm-sessions/kiro/"launch-*.json; do
    jq -c '.created_at = "2026-11-30T12:00:24Z"' "$f" > "$TMP/same.json"; cat "$TMP/same.json" > "$f"
done
S_SESSION=$(kr_session "$SH")
jq '.created_at = "2026-11-30T12:00:24.500000Z"' "$SH/.kiro/sessions/cli/$S_SESSION.json" > "$TMP/same.json"
cat "$TMP/same.json" > "$SH/.kiro/sessions/cli/$S_SESSION.json"
run cct "$SH" -- llm sessions --harness kiro
assert_contains "ambiguous: one session two launches stamped in one second fit is claimed by neither, and the text says so" "$OUT" \
    "more than one Kiro session fits it, or its session fits another launch as well, so none is claimed"

# A session on Kiro's v3 engine (kiro-cli 3.8's interactive default): Kiro
# keeps it as sess_<uuid>, under the directory's hash, with the model it is
# set to (kiro-v3-capture.md).
VH=$(home v3)
run launcher "$VH" -- --llm ks --allow-unverified --agent-engine v3 --no-interactive "on v3"
run cct "$VH" -- llm sessions --harness kiro --json
V3SESSIONS="$OUT"
V3SID=$(jq -r '.sessions[0].session_id // ""' <<< "$V3SESSIONS")
assert_eq "v3: the launch is matched to Kiro's v3 session, sess_<uuid>, and established on the stamped model" \
    "sess_|established|claude-sonnet-4.5|0" \
    "${V3SID:0:5}|$(jq -r '"\(.sessions[0].status)|\(.sessions[0].effective_model)|\(.unmatched_launches | length)"' <<< "$V3SESSIONS")"
run launcher "$VH" -- --allow-unverified --resume-id "$V3SID" --no-interactive again
assert_eq "v3: a resume by its sess_ id restores the target, with its --model" \
    "0|1|[\"chat\",\"--model\",\"claude-sonnet-4.5\",\"--resume-id\",\"$V3SID\",\"--no-interactive\",\"again\"]" \
    "$RC|$(grep -c "session $V3SID was started with --llm ks@ks-kiro: resuming it on that target." <<< "$ERR")|$(last_argv)"

# A turn with no reply leaves its session attempted, on either engine: only
# a reply establishes it (FR-17).
NH=$(home noreply)
run launcher "$NH" CCT_MOCK_KIRO_SWITCH=no-reply -- --llm ks --allow-unverified --no-interactive "v2, no reply"
run launcher "$NH" CCT_MOCK_KIRO_SWITCH=no-reply -- --llm kh --allow-unverified --agent-engine v3 --no-interactive "v3, no reply"
run cct "$NH" -- llm sessions --harness kiro --json
assert_eq "no reply: a v2 and a v3 session with no reply are matched, and attempted, never established" \
    "2|attempted attempted|v2 v3" \
    "$(jq -r '"\(.sessions | length)|\([.sessions[].status] | join(" "))|\([.sessions[] | if (.session_id | startswith("sess_")) then "v3" else "v2" end] | sort | join(" "))"' <<< "$OUT")"

# ── cct llm test --harness kiro (FR-15's managed-harness contract) ──
echo "=== cct llm test --harness kiro ==="
PH=$(home probe)
run cct "$PH" -- llm test ks --harness kiro --json
TEST_PASS="$OUT"
assert_eq "test: the session Kiro saved for the test is deleted, and nothing says one stays (#577's review)" "0|0" \
    "$(ls "$PH/.kiro/sessions/cli/"*.json 2>/dev/null | wc -l | tr -d ' ')|$(grep -c 'stays in its list' <<< "$ERR")"
assert_eq "test: passes on the four capabilities kiro needs; the rest not_applicable" \
    "0|pass|supported|pass|pass|pass|pass|not_applicable|not_applicable" \
    "$RC|$(jq -r '"\(.outcome)|\(.state)|\(.matrix.tool_call)|\(.matrix.tool_result)|\(.matrix.output_parsing)|\(.matrix.clean_exit)|\(.matrix.model_identity)|\(.matrix.streaming)"' <<< "$TEST_PASS")"
# The test's run is the last with the guard's agent: the session's listing
# and deletion follow it.
PROBE_ARGV=$(jq -c 'select(.argv | index("--agent")) | .argv' "$ARGV_LOG" | tail -1)
assert_eq "test: kiro-cli chat --no-interactive on the v2 engine, its guard agent, the model" "chat|true|v2|cct-probe|claude-sonnet-4.5" \
    "$(jq -r '"\(.[0])|\(index("--no-interactive") != null)|\(.[index("--agent-engine") + 1])|\(.[index("--agent") + 1])|\(.[index("--model") + 1])"' <<< "$PROBE_ARGV")"
run cct "$PH" -- llm test ks --harness kiro
assert_contains "test: the text says it sends real prompts under the user's login" "$ERR" "runs on Kiro's own service under your login: this test sends it real prompts"
run launcher "$PH" -- --llm ks --no-interactive "after the test"
assert_eq "test: a passed target launches without --allow-unverified" "0" "$RC"
run cct "$PH" -- llm list
assert_contains "list: a catalog with kiro targets says how to start one" "$OUT" "On a kiro target:        kiro-code --llm <target>    (its test: cct llm test <target> --harness kiro)"

PROBE_N=0
probe_mock() {  # <switch|-> <capability> <value> <outcome> <state> [target] [VAR=value ...]: one probe under a mock switch
    local sw="$1" cap="$2" val="$3" outcome="$4" state="$5" target="${6:-ks}" h envs=(); shift 6 2>/dev/null || shift $#
    [[ "$sw" == - ]] || envs+=("CCT_MOCK_KIRO_SWITCH=$sw")
    PROBE_N=$((PROBE_N + 1))
    h=$(home "probe-$PROBE_N")
    run cct "$h" ${envs[@]+"${envs[@]}"} "$@" -- llm test "$target" --harness kiro --json
    assert_eq "test: under $sw${target:+ ($target)}, $cap is $val and the run $outcome ($state)" "$val|$outcome|$state" \
        "$(jq -r --arg c "$cap" '"\(.matrix[$c])|\(.outcome)|\(.state)"' <<< "$OUT")"
}
probe_mock drop-tool-calls tool_call fail fail incompatible
probe_mock ignore-tool-results tool_result fail fail incompatible
probe_mock extra-command tool_call fail fail incompatible ks CCT_MOCK_KIRO_EXTRA_FILE="$TMP/extra-ran.txt"
assert_eq "test: ...the guard blocked the extra command, which never ran" "1|false" \
    "$(jq -r .detail <<< "$OUT" | grep -c "Kiro asked for more than the canary's command, and the guard blocked it")|$([[ -e "$TMP/extra-ran.txt" ]] && echo true || echo false)"
probe_mock loop-tool-calls clean_exit unverifiable unverifiable unverified
assert_contains "test: ...a model that keeps asking for tools is stopped at the turn limit" "$(jq -r .detail <<< "$OUT")" \
    "stopped at the turn limit (4 tool calls): Kiro kept asking for tools"
probe_mock time-out clean_exit fail unverifiable unverified ks CCT_LLM_PROBE_TIMEOUT_SEC=3
assert_contains "test: ...cut off by the watchdog" "$(jq -r .detail <<< "$OUT")" "cut off after 3s"
probe_mock service-error output_parsing unverifiable unverifiable unverified
assert_contains "test: ...an error of Kiro's own decides nothing" "$(jq -r .detail <<< "$OUT")" "kiro-cli reported an error (exit 1): never a verdict on the target"
probe_mock - output_parsing fail fail incompatible kx
assert_contains "test: ...an unknown model id is the behavioral negative control" "$(jq -r .detail <<< "$OUT")" "Kiro does not offer the model 'cct-no-such-model'"
probe_mock - auth fail unavailable unverified ks CCT_MOCK_KIRO_LOGGED_OUT=1
assert_contains "test: ...not logged in is unavailable, before any prompt" "$(jq -r .detail <<< "$OUT")" "kiro-cli is not logged in (kiro-cli whoami failed, and no KIRO_API_KEY is set)"
probe_mock - tool_call pass pass supported ks CCT_MOCK_KIRO_LOGGED_OUT=1 KIRO_API_KEY=probe-planted-credential
probe_mock - clean_exit fail unverifiable unverified ks CCT_PROBE_MOCK_KIRO_CRASH=1
assert_contains "test: ...a crash decides nothing" "$(jq -r .detail <<< "$OUT")" "kiro-cli ended with exit 139: a crash, never a verdict on the target"
# Kiro's shell tool under its other name, which the agent trusts too: the
# canary still passes the guard (#577's review).
probe_mock - tool_call pass pass supported ks CCT_MOCK_KIRO_TOOL_NAME=execute_bash
# A command ran that the guard never let through (a Kiro that ran no hook):
# Kiro reports each command it runs, so the run decides nothing...
probe_mock other-command tool_call fail unverifiable unverified ks CCT_MOCK_KIRO_SKIP_HOOKS=1 CCT_MOCK_KIRO_EXTRA_FILE="$TMP/unwatched.txt"
assert_contains "test: ...a command the guard never saw ran, so the run is not a verdict" "$(jq -r .detail <<< "$OUT")" \
    "a command ran that the guard never let through (Kiro ran 1, the guard let 0 through)"
# ...while a guard that watches blocks the same command, and fails the run...
probe_mock other-command tool_call fail fail incompatible ks CCT_MOCK_KIRO_EXTRA_FILE="$TMP/watched.txt"
# ...and where no command ran, nothing ran unguarded: the run is decided.
probe_mock drop-tool-calls tool_call fail fail incompatible ks CCT_MOCK_KIRO_SKIP_HOOKS=1

# ── The JSON forms match the schema ──
PY_SCHEMA=""
for py in python3.13 python3.12 python3.11 python3; do
    if command -v "$py" >/dev/null 2>&1 && "$py" -c 'import jsonschema' >/dev/null 2>&1; then PY_SCHEMA="$py"; break; fi
done
SCHEMA_DOCS="PLAN SESSIONS AMB V3SESSIONS TEST_PASS"
if [[ -n "$PY_SCHEMA" ]]; then
    for doc in $SCHEMA_DOCS; do
        if printf '%s' "${!doc}" | "$PY_SCHEMA" -c '
import json, sys, jsonschema
jsonschema.Draft202012Validator(json.load(open(sys.argv[1]))).validate(json.load(sys.stdin))' "$SCHEMA" >/dev/null 2>&1; then
            PASS=$((PASS+1)); echo "  PASS: schema: the $doc document"
        else FAIL=$((FAIL+1)); echo "  FAIL: schema: the $doc document does not match $SCHEMA"; fi
    done
else
    SKIPPED=$((SKIPPED + $(wc -w <<< "$SCHEMA_DOCS")))
    echo "  SKIP: jsonschema not installed — the schema checks did not run"
fi

# ── adapters/kiro/setup.sh installs kiro-code ──
echo "=== setup ==="
SH="$TMP/setup-home"; mkdir -p "$SH"
RC=0; HOME="$SH" CCT_BIN_DIR="$SH/bin" bash "$REPO_DIR/adapters/kiro/setup.sh" > "$TMP/setup.out" 2>&1 || RC=$?
assert_eq "setup: installs kiro-code, marked as CCT's, with this checkout baked in" "0|1|CCT_REPO_DIR_DEFAULT='$REPO_DIR'" \
    "$RC|$(head -3 "$SH/bin/kiro-code" | grep -c CCT-MANAGED)|$(grep '^CCT_REPO_DIR_DEFAULT=' "$SH/bin/kiro-code")"
DOCTOR=$(env -u CCT_HOME HOME="$SH" PATH="$SH/bin:$MOCK_BIN:$PATH" bash "$CCT" doctor --adapter kiro --no-network 2>&1 || true)
assert_eq "doctor: probes the installed kiro-code, which runs kiro-cli" "1" "$(grep 'kiro (the launcher)' <<< "$DOCTOR" | grep -c 'kiro-cli 3.8.1')"
NOKR_PATH=$(printf '%s' "$PATH" | tr ':' '\n' | while IFS= read -r d; do if [[ -n "$d" && ! -x "$d/kiro-cli" ]]; then printf '%s:' "$d"; fi; done)
DOCTOR=$(env -u CCT_HOME HOME="$SH" PATH="$SH/bin:${NOKR_PATH%:}" bash "$CCT" doctor --adapter kiro --no-network 2>&1 || true)
assert_eq "doctor: kiro-code without the Kiro CLI is a warning that says so" "1" \
    "$(grep 'kiro (the launcher)' <<< "$DOCTOR" | grep -c 'kiro-code is installed, but kiro-cli (the Kiro CLI) is not on PATH')"
printf '#!/bin/sh\necho mine\n' > "$SH/bin/kiro-code"
RC=0; HOME="$SH" CCT_BIN_DIR="$SH/bin" bash "$REPO_DIR/adapters/kiro/setup.sh" > "$TMP/setup.out" 2>&1 || RC=$?
assert_eq "setup: never replaces a kiro-code it did not install" "1|mine" "$RC|$(sh "$SH/bin/kiro-code")"

# ── The guide and the example never offer Kiro an endpoint (the spec's doc guard) ──
echo "=== guide and example ==="
GUIDE_KIRO=$(sed -n '/^## Kiro$/,/^## Not in this version$/p' "$REPO_DIR/docs/llm-catalog.md")
assert_contains "guide: Kiro's section says a binding with an endpoint is unsupported" "$GUIDE_KIRO" 'a binding with an endpoint is `unsupported`'
EH="$TMP/example-home"; mkdir -p "$EH/.cct"; cp "$REPO_DIR/shared/templates/llm/llms.toml.example" "$EH/.cct/llms.toml"
run cct "$EH" -- harness explain kiro --llm kiro-sonnet --json
assert_eq "example: its kiro target is a managed provider's, with no endpoint, launched as chat --model" \
    "managed|null|chat --model claude-sonnet-4.5" "$(jq -r '"\(.identity.provider_kind)|\(.identity.endpoint)|\(.argv | join(" "))"' <<< "$OUT")"

echo ""
echo "========================================="
echo "  llm-kiro tests: $PASS passed, $FAIL failed${SKIPPED:+, $SKIPPED skipped}"
echo "========================================="
if [[ "$((PASS + SKIPPED))" -ne "${TEST_LLM_KIRO_EXPECTED_PASS:-0}" ]]; then
    echo "  FAIL: assertion-count drift (expected ${TEST_LLM_KIRO_EXPECTED_PASS:-0}, got $PASS passed + $SKIPPED skipped)"
    exit 1
fi
[[ "$FAIL" -eq 0 ]]
