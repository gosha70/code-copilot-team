#!/usr/bin/env bash
# test-llm-pi.sh — Pi on the LLM catalog (#400 slice S7, #562): the
# catalog's pi bindings, the pi rule row, the plan `cct harness explain`
# prints, the provider a one-launch extension registers, pi-code --llm
# (native passthrough, refusals, the extension, the clear-list, stamps,
# resume and fork), `cct llm sessions --harness pi`, and `cct llm test
# --harness pi` under the stub gateway's switches, with the guard extension
# and its turn limit.
#
# The mock harness (tests/fixtures/llm-mock-pi.mjs, run by node) is the `pi`
# first on PATH, behind the stub gateway (tests/fixtures/llm-stub-gateway.py),
# as the S7 capture runs the real pi 0.83.0; it loads the real extensions,
# adapters/pi/runtime/llm/{provider,guard}.js. Every run has its own HOME and
# CCT home; nothing leaves the machine. A planted credential and a token
# planted in an endpoint's path must never appear in any output.
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=/dev/null
source "$SCRIPT_DIR/test-counts.env"
CCT="$REPO_DIR/scripts/cct"
PI_CODE="$REPO_DIR/adapters/pi/bin/pi-code"
SCHEMA="$REPO_DIR/shared/schemas/llm-catalog-cli.schema.json"
RULES="$REPO_DIR/shared/llm/compat-rules.json"
GATEWAY="$REPO_DIR/tests/fixtures/llm-stub-gateway.py"
EXT_DIR="$REPO_DIR/adapters/pi/runtime/llm"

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

if ! command -v node >/dev/null 2>&1; then
    echo "  FAIL: node is needed: the mock pi is a Node script"
    exit 1
fi

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
SECRET="probe-planted-credential"     # the gateway's sentinel: it records this name, never another value
AMBIENT="probe-ambient-credential"
PATH_TOKEN="tenant-path-token-p1e0"
PROJ="$TMP/proj"; mkdir -p "$PROJ"; PROJ=$(cd "$PROJ" && pwd -P)
MOCK_BIN="$TMP/bin"; mkdir -p "$MOCK_BIN"
printf '#!/bin/sh\nexec node "%s" "$@"\n' "$REPO_DIR/tests/fixtures/llm-mock-pi.mjs" > "$MOCK_BIN/pi"; chmod +x "$MOCK_BIN/pi"
PROBE_TMP="$TMP/probe-tmp"; mkdir -p "$PROBE_TMP"
ARGV_LOG="$TMP/argv.jsonl"
OTHER_PATH="$PATH"   # PATH without the mock, for the pi a test supplies itself

gateway() {  # <log> [--switch <name>]...: a stub gateway; GW_PID and GW_PORT
    local log="$1"; shift
    rm -f "$log.port" "$log.extra"
    python3 "$GATEWAY" "$log" "$log.port" --extra-file "$log.extra" "$@" &
    GW_PID=$!
    for _ in $(seq 1 50); do [[ -s "$log.port" ]] && break; sleep 0.1; done
    GW_PORT=$(cat "$log.port" 2>/dev/null)
}
gateway_stop() { kill "$GW_PID" 2>/dev/null; wait "$GW_PID" 2>/dev/null; }

# home <name> <port>: a HOME whose catalog reaches the gateway at <port>:
# pm@pa over Anthropic Messages (x-api-key, max_output_tokens), pm@pc over
# Chat Completions (bearer, thinking), pm@pr over Responses, pm@pb over
# Anthropic Messages with a Bearer token, lm@pn with no credential; and some
# Pi cannot take.
home() {
    local h="$TMP/$1"
    mkdir -p "$h/.cct" "$h/.pi/agent"
    cat > "$h/.cct/llms.toml" <<EOF
schema_version = 1

[providers.p]
display_name = "Provider P"
kind = "api"
credential_mode = "env"
credential_env = "TEST_LLM_KEY"

[providers.local]
display_name = "Local"
kind = "api"
credential_mode = "none"

[providers.native]
kind = "managed"
credential_mode = "native"

[endpoints.anth]
provider = "p"
protocol = "anthropic-messages"
base_url = "http://127.0.0.1:$2/$PATH_TOKEN"
auth_header = "x-api-key"

[endpoints.anth-bearer]
provider = "p"
protocol = "anthropic-messages"
base_url = "http://127.0.0.1:$2/$PATH_TOKEN/b"
auth_header = "bearer"

[endpoints.chat]
provider = "p"
protocol = "openai-chat"
base_url = "http://127.0.0.1:$2/$PATH_TOKEN/v1"
auth_header = "bearer"

[endpoints.resp]
provider = "p"
protocol = "openai-responses"
base_url = "http://127.0.0.1:$2/$PATH_TOKEN/r1"
auth_header = "bearer"

[endpoints.chat-xkey]
provider = "p"
protocol = "openai-chat"
base_url = "https://xkey.example/v1"
auth_header = "x-api-key"

[endpoints.none]
provider = "local"
protocol = "anthropic-messages"
base_url = "http://127.0.0.1:$2/$PATH_TOKEN/n"
auth_header = "none"

[llms.pm]
provider = "p"
model = "probe-model"
reasoning = true
input = ["text", "image"]

[llms.lm]
provider = "local"
model = "local-model"

[llms.own]
provider = "native"
model = "pi-own"

[bindings.pa]
harness = "pi"
llm = "pm"
endpoint = "anth"
max_output_tokens = 2000

[bindings.pc]
harness = "pi"
llm = "pm"
endpoint = "chat"
thinking = "high"

[bindings.pr]
harness = "pi"
llm = "pm"
endpoint = "resp"

[bindings.pb]
harness = "pi"
llm = "pm"
endpoint = "anth-bearer"

[bindings.px]
harness = "pi"
llm = "pm"
endpoint = "chat-xkey"

[bindings.pn]
harness = "pi"
llm = "lm"
endpoint = "none"

[bindings.po]
harness = "pi"
llm = "own"
EOF
    printf '%s' "$h"
}

# run <kind: cct|launcher> <home> [VAR=value ...] -- <args>: RC, OUT (stdout) and ERR (stderr), from the project
run() {
    local kind="$1" h="$2" envs=() cmd; shift 2
    while [[ $# -gt 0 && "$1" != "--" ]]; do envs+=("$1"); shift; done
    shift
    if [[ "$kind" == cct ]]; then cmd="$CCT"; else cmd="$PI_CODE"; fi
    RC=0
    OUT=$(cd "$PROJ" && env -u CCT_HOME -u PI_CODING_AGENT_DIR -u PI_CODING_AGENT_SESSION_DIR -u OPENAI_API_KEY \
        -u ANTHROPIC_API_KEY -u CCT_LLM_PROBE_CMD -u CCT_REPO_DIR -u CCT_PI_PROVIDER -u CCT_PI_GUARD \
        HOME="$h" PATH="$MOCK_BIN:$PATH" TMPDIR="$PROBE_TMP" TEST_LLM_KEY="$SECRET" OPENAI_ORG_ID=org-ambient \
        CCT_MOCK_PI_LOG="$ARGV_LOG" CCT_LLM_PROBE_TIMEOUT_SEC=20 \
        ${envs[@]+"${envs[@]}"} bash "$cmd" "$@" < /dev/null 2> "$TMP/stderr") || RC=$?
    ERR=$(cat "$TMP/stderr")
}
runs() { { jq -c 'select(.argv != ["--version"])' "$ARGV_LOG" 2>/dev/null || true; } | grep -c . || true; }   # pi's runs, not counting `--version`
last_run() { jq -c 'select(.argv != ["--version"])' "$ARGV_LOG" | tail -1; }
last_argv() { last_run | jq -c '.argv'; }
stamps() { ls "$1/.cct/llm-sessions/pi" 2>/dev/null | tr '\n' ' ' | sed 's/ $//'; }

# ── The catalog and the rule table (S7.2) ──
echo "=== catalog, rules and plan ==="
gateway "$TMP/gw-base.jsonl"
H=$(home base "$GW_PORT")
run cct "$H" -- llm validate
assert_eq "catalog: pi bindings validate, thinking and max_output_tokens among their keys" "0" "$RC"
sed 's/^thinking = "high"$/thinking = "ultra"/' "$H/.cct/llms.toml" > "$TMP/bad.toml"
run cct "$H" -- llm validate "$TMP/bad.toml"
assert_contains "catalog: a thinking level pi does not take is refused, naming the levels" "$OUT$ERR" "thinking 'ultra' is not one of off, minimal, low, medium, high, xhigh, max"
sed 's/^max_output_tokens = 2000$/max_output_tokens = 2000\nsmall_fast_model = "m"/' "$H/.cct/llms.toml" > "$TMP/bad.toml"
run cct "$H" -- llm validate "$TMP/bad.toml"
assert_contains "catalog: a Claude Code key on a pi binding is refused by name" "$OUT$ERR" "small_fast_model"
assert_eq "rules: pi does not require model_identity (the owner's ruling of 2026-12-01); limit_controls stays" \
    "auth streaming system_prompt tool_call tool_result output_parsing clean_exit limit_controls|reasoning_control image_input" \
    "$(jq -r '.harnesses.pi | "\(.required | join(" "))|\(.conditional | join(" "))"' "$RULES")"

run cct "$H" -- harness explain pi --llm pm@pa
EXPLAIN="$OUT"
assert_contains "explain: the extension, the provider and the model go ahead of the user's arguments" "$EXPLAIN" "-e <runtime>/llm/provider.js"
assert_contains "explain: ...the provider by the binding's id" "$EXPLAIN" "--provider cct-pa"
assert_contains "explain: the provider the extension registers: its api, the endpoint by its origin, the key by its variable" "$EXPLAIN" \
    "registers cct-pa through CCT_PI_PROVIDER: api anthropic-messages, http://127.0.0.1:$GW_PORT/…, key \$TEST_LLM_KEY"
assert_contains "explain: CCT_PI_PROVIDER and the credential are what the launch sets" "$EXPLAIN" "TEST_LLM_KEY, from TEST_LLM_KEY (set)"
run cct "$H" -- harness explain pi --llm pm@pc --json
PLAN="$OUT"
assert_eq "explain --json: on Chat Completions, OPENAI_ORG_ID and OPENAI_PROJECT_ID are removed, and thinking passed" \
    "pi|[\"OPENAI_ORG_ID\",\"OPENAI_PROJECT_ID\"]|[]|--thinking high" \
    "$(jq -r '"\(.executable)|\(.env_clear | tojson)|\(.overlay | tojson)|\(.argv[-2:] | join(" "))"' <<< "$PLAN")"
run cct "$H" -- harness explain pi --llm pm@pb
assert_contains "explain: a Bearer endpoint on Anthropic Messages also gets the key as a Bearer token" "$OUT" "key \$TEST_LLM_KEY, also as a Bearer token"
run cct "$H" -- harness explain pi --llm lm
assert_contains "explain: an endpoint with no credential gets a placeholder key, which pi needs" "$OUT" "key cct-no-credential"
unsupported() {  # <target> <why>
    run cct "$H" -- harness explain pi --llm "$1"
    assert_eq "explain: $1 is unsupported on pi, saying why" "3|1" "$RC|$(grep -cF "$2" <<< "$OUT")"
}
unsupported pm@px "endpoint 'chat-xkey' takes its credential as x-api-key; pi sends a Bearer token on openai-chat"
unsupported own "pi cannot use a managed provider's own login"
assert_eq "explain: no credential value or endpoint path in any output" "0" \
    "$(printf '%s\n' "$EXPLAIN" "$PLAN" | grep -cF -e "$SECRET" -e "$PATH_TOKEN")"

# ── The provider the extension is given ──
entry() {  # <target>: CCT_PI_PROVIDER for it, as llm_pi_argv makes it
    bash -c 'R="$1"; shift; source "$R/scripts/lib/cct-home.sh"; source "$R/scripts/lib/llm-catalog.sh"; source "$R/scripts/lib/llm-adapters/claude-code.sh"
        source "$R/scripts/lib/llm-adapters/codex.sh"; source "$R/scripts/lib/llm-adapters/pi.sh"; source "$R/scripts/lib/llm-resolve.sh"
        lc_validate "$(lc_catalog_path)" >/dev/null; lr_resolve pi "$1" . >/dev/null; llm_pi_argv /rt; printf "%s" "$LLM_PI_PROVIDER_JSON"' _ "$REPO_DIR" "$1"
}
assert_eq "provider: Anthropic Messages with x-api-key: the key by its variable, the binding's cap, the llm's reasoning and input" \
    "cct-pa|anthropic-messages|\$TEST_LLM_KEY|null|2000|true|text,image" \
    "$(HOME="$H" TEST_LLM_KEY=x entry pm@pa | jq -r '"\(.id)|\(.api)|\(.apiKey)|\(.authHeader)|\(.maxTokens)|\(.reasoning)|\(.input | join(","))"')"
assert_eq "provider: a Bearer endpoint on Anthropic Messages sets authHeader" "true" "$(HOME="$H" TEST_LLM_KEY=x entry pm@pb | jq -r .authHeader)"
assert_eq "provider: the catalog's openai-chat is pi's openai-completions" "openai-completions" "$(HOME="$H" TEST_LLM_KEY=x entry pm@pc | jq -r .api)"
assert_eq "provider: no credential: the placeholder key" "cct-no-credential" "$(HOME="$H" entry lm | jq -r .apiKey)"

# ── pi-code without --llm: as it was (FR-11, FR-27) ──
echo "=== pi-code, native ==="
HN=$(home native "$GW_PORT")
cat > "$HN/.pi/agent/models.json" <<EOF
{"providers": {"mine": {"baseUrl": "http://127.0.0.1:$GW_PORT/$PATH_TOKEN", "api": "anthropic-messages",
  "apiKey": "\$TEST_LLM_KEY", "models": [{"id": "my-model"}]}}}
EOF
run launcher "$HN" -- -p "say hi"
assert_eq "native: pi runs on the user's own provider, after the CCT runtime; nothing of --llm" "0|false|false" \
    "$RC|$(last_argv | jq -r 'any(.[]; endswith("llm/provider.js"))')|$(last_run | jq -r '.env | index("CCT_PI_PROVIDER") != null')"
assert_eq "native: ...the runtime extension first, the arguments unchanged" "--extension|-p say hi" \
    "$(last_argv | jq -r '.[0]')|$(last_argv | jq -r '.[2:] | join(" ")')"
run launcher "$H" -- --allow-unverified -p x
assert_eq "native: --allow-unverified needs --llm or a stamped session" "1|1" "$RC|$(grep -c 'applies only to a launch with --llm' <<< "$ERR")"

# ── pi-code --llm: refused before pi runs (FR-12, FR-18, FR-22) ──
echo "=== pi-code --llm, refusals ==="
refused() {  # <name> <expected text> -- <pi-code args>
    local name="$1" want="$2" before; shift 3
    before=$(runs)
    run launcher "$H" -- "$@"
    assert_eq "refused: $name (exit 3, pi not run)" "3|$before|1" "$RC|$(runs)|$(grep -cF -- "$want" <<< "$ERR")"
}
refused "an untested target, naming the test" "Test it: cct llm test pm@pa --harness pi" -- --llm pm@pa -p hi
refused "--model, which picks another model" "'--model' would change the provider, model or key --llm pm@pa selects" -- --llm pm@pa --allow-unverified --model x -p hi
refused "--api-key=…, another key" "'--api-key=k' would change" -- --llm pm@pa --allow-unverified --api-key=k -p hi
refused "--provider" "'--provider' would change" -- --llm pm@pa --allow-unverified --provider openai -p hi
refused "--continue" "--continue takes whichever session Pi picks (its most recent)" -- --llm pm@pa --allow-unverified --continue -p hi
refused "the resume picker" "the resume picker lets Pi choose the session" -- --llm pm@pa --allow-unverified --resume
assert_contains "refused: ...the way out is a resume by id, or a new session" "$ERR" "Resume one session by its id: --session <session-id> --llm pm@pa ('cct llm sessions --harness pi' lists them)."
refused "a partial session id" "the resume picker lets Pi choose the session" -- --llm pm@pa --allow-unverified --session 0c0a1e5e -p hi
refused "--session-id, which the launcher chooses" "--session-id is not accepted with --llm" -- --llm pm@pa --allow-unverified --session-id 00000000-0000-4000-8000-000000000001 -p hi
refused "a target pi cannot reach" "pm@px is unsupported on pi" -- --llm pm@px --allow-unverified -p hi
mv "$H/.cct/llms.toml" "$TMP/llms.saved"
refused "no catalog" "there is no LLM catalog at" -- --llm pm@pa -p hi
mv "$TMP/llms.saved" "$H/.cct/llms.toml"

BC=$(home bad-config "$GW_PORT"); printf 'not valid toml\n' > "$BC/.cct/config.toml"
before=$(runs)
run launcher "$BC" -- --llm pm@pa --allow-unverified -p "x"
assert_eq "refusals: a config file that cannot be read stops --llm before a stamp is written (#618)" "78|0|" \
    "$RC|$(($(runs) - before))|$(stamps "$BC")"

# ── pi-code --llm: the extension, the clear-list and the stamp ──
echo "=== pi-code --llm, launch and stamp ==="
# The stamp is written before pi runs: a pi that fails at once leaves it.
mkdir -p "$TMP/failing-bin"
printf '#!/bin/sh\nif [ "$1" = "--version" ]; then echo "0.83.0"; exit 0; fi\nexit 7\n' > "$TMP/failing-bin/pi"; chmod +x "$TMP/failing-bin/pi"
FH=$(home failing "$GW_PORT")
run launcher "$FH" PATH="$TMP/failing-bin:$OTHER_PATH" -- --llm pm@pa --allow-unverified -p hi
FSTAMP=$(ls "$FH/.cct/llm-sessions/pi/"*.json 2>/dev/null | head -1)
assert_eq "launch: the stamp is written before pi runs (pi failed at once, and its status came back)" "7|attempted" \
    "$RC|$(jq -r .status "$FSTAMP" 2>/dev/null)"

run launcher "$H" -- --llm pm@pa --allow-unverified -p --mode json "say hi"
LAUNCH_ERR="$ERR"
SID=$(sed -nE 's/^\[pi-code\] session ([0-9a-f-]{36}) \(resume it with .*/\1/p' <<< "$LAUNCH_ERR")
assert_eq "launch: the runtime, the provider extension, --provider, --model, the chosen --session-id, then the user's arguments" \
    "--extension|-e $EXT_DIR/provider.js --provider cct-pa --model probe-model --session-id $SID -p --mode json say hi" \
    "$(last_argv | jq -r '.[0]')|$(last_argv | jq -r '.[2:] | join(" ")')"
assert_eq "launch: CCT_PI_PROVIDER names the key's variable and the endpoint, never the key" "cct-pa|\$TEST_LLM_KEY|0" \
    "$(last_run | jq -r '.env | index("CCT_PI_PROVIDER") != null' | sed 's/true/cct-pa/')|\$TEST_LLM_KEY|$(grep -cF "$SECRET" "$ARGV_LOG")"
assert_eq "launch: the endpoint got the model and the planted key, at the catalog's path" "/$PATH_TOKEN/v1/messages|probe-model|$SECRET" \
    "$(tail -1 "$TMP/gw-base.jsonl" | jq -r '"\(.path)|\(.model)|\(.auth["x-api-key"])"')"
assert_contains "launch: the notice names the target and the gate's bypass" "$LAUNCH_ERR" \
    "[pi-code] --llm pm@pa: Provider P · probe-model · http://127.0.0.1:$GW_PORT (untested, launched with --allow-unverified: never tested)"
assert_eq "launch: stamped under pi's own id, the gate's bypass recorded, the project physical" "attempted|$SID|unverified true|$PROJ" \
    "$(jq -r '"\(.status)|\(.session_id)|\(.gate.state) \(.gate.bypassed)|\(.project)"' "$H/.cct/llm-sessions/pi/$SID.json")"
assert_eq "launch: on Anthropic Messages OPENAI_ORG_ID is left alone" "true" "$(last_run | jq -r '.env | index("OPENAI_ORG_ID") != null')"
run launcher "$H" -- --llm pm@pc --allow-unverified -p --mode json "say hi"
assert_eq "launch: on Chat Completions OPENAI_ORG_ID is removed, so no OpenAI-Organization header reaches the endpoint" "false|false" \
    "$(last_run | jq -r '.env | index("OPENAI_ORG_ID") != null')|$(tail -1 "$TMP/gw-base.jsonl" | jq -r '.header_names | index("openai-organization") != null')"
run launcher "$H" -- --llm lm --allow-unverified -p --mode json "no key"
assert_eq "launch: an endpoint with no credential gets the placeholder, not the user's key" "0|cct-no-credential" \
    "$RC|$(tail -1 "$TMP/gw-base.jsonl" | jq -r '.auth["x-api-key"] // "none"' | sed 's/<other>/cct-no-credential/')"
before=$(stamps "$H" | wc -w | tr -d ' ')
run launcher "$H" -- --llm pm@pa --allow-unverified --no-session -p "ephemeral"
assert_eq "launch: --no-session saves no session, so no stamp and no --session-id" "0|$before|false|1" \
    "$RC|$(stamps "$H" | wc -w | tr -d ' ')|$(last_argv | jq -r 'index("--session-id") != null')|$(grep -c 'the session is not saved, so it has no stamp' <<< "$ERR")"
assert_eq "launch: no credential value or endpoint path in what the launcher printed or stamped" "0" \
    "$(printf '%s\n' "$LAUNCH_ERR" "$(cat "$H/.cct/llm-sessions/pi/"*.json)" | grep -cF -e "$SECRET" -e "$PATH_TOKEN")"

# ── Sessions: promoted from Pi's session file; resume and fork ──
echo "=== sessions: resume and fork ==="
run cct "$H" -- llm sessions --harness pi --json
SESSIONS="$OUT"
assert_eq "sessions: promoted from Pi's session file, with the model it was set to" "established|probe-model" \
    "$(jq -r --arg s "$SID" '.sessions[] | select(.session_id == $s) | "\(.status)|\(.effective_model)"' <<< "$SESSIONS")"
assert_eq "sessions: a stamp that records no session directory, as none did before #569's review, is found in Pi's own" \
    "false|established" \
    "$(jq -r 'has("pi_session_dir")' "$H/.cct/llm-sessions/pi/$SID.json")|$(jq -r --arg s "$SID" '.sessions[] | select(.session_id == $s) | .status' <<< "$SESSIONS")"
run cct "$H" -- llm sessions --harness pi
assert_contains "sessions: the text says how to resume one" "$OUT" "Resume one by its id, on the target it was started with: pi-code --session <session>"
# A session saved with --session-dir: its stamp records the directory, so
# the session is found there and established (#569's review).
SDH=$(home sessiondir "$GW_PORT")
run launcher "$SDH" -- --llm pm@pa --allow-unverified --session-dir "$TMP/own-sessions" -p --mode json "elsewhere"
SD_SID=$(sed -nE 's/^\[pi-code\] session ([0-9a-f-]{36}) \(resume it with .*/\1/p' <<< "$ERR")
run cct "$SDH" -- llm sessions --harness pi --json
assert_eq "sessions: one saved with --session-dir is found there, the directory in its stamp, and established" \
    "$TMP/own-sessions|established" \
    "$(jq -r '.pi_session_dir' "$SDH/.cct/llm-sessions/pi/$SD_SID.json" 2>/dev/null)|$(jq -r --arg s "$SD_SID" '.sessions[] | select(.session_id == $s) | .status' <<< "$OUT")"
run launcher "$H" -- --session "$SID" -p again
assert_eq "resume without --llm: the stamped target is restored, and the gate still applies" "3|1|1" \
    "$RC|$(grep -c "session $SID was started with --llm pm@pa: resuming it on that target." <<< "$ERR")|$(grep -c 'has not passed a test on pi' <<< "$ERR")"
run launcher "$H" -- --allow-unverified --session "$SID" -p again
assert_eq "resume without --llm: ...restored: the extension and the provider come back, ahead of --session" "0|cct-pa|--session $SID -p again" \
    "$RC|$(last_argv | jq -r '.[index("--provider") + 1]')|$(last_argv | jq -r '.[-4:] | join(" ")')"
# A --session prefix that names one stamped session alone resumes it by its
# id, on its target (#569's review); one that names none leaves Pi to
# complete it, with the note.
run launcher "$H" -- --allow-unverified --session "${SID:0:8}" -p again
assert_eq "resume by a prefix without --llm: one stamped session alone is resumed by its full id, on its target" \
    "0|1|cct-pa|--session $SID -p again" \
    "$RC|$(grep -c "session ${SID:0:8} names session $SID alone: resuming it by its id." <<< "$ERR")|$(last_argv | jq -r '.[index("--provider") + 1] // "none"')|$(last_argv | jq -r '.[-4:] | join(" ")')"
run launcher "$H" -- --session "ffffffff" -p again
assert_eq "resume by a prefix without --llm: one naming no session runs natively (pi says what it finds), with the note" "1|none" \
    "$(grep -c 'this resumes a session Pi picks, with no check of the LLM' <<< "$ERR")|$(last_argv | jq -r 'if index("--provider") then "provider" else "none" end')"
# ...and one two stamped sessions share is no guess: Pi gets the prefix.
TWIN="${SID:0:8}-0000-4000-8000-000000000000"
SID_FILE=$(ls "$H"/.pi/agent/sessions/*/*_"$SID".jsonl)
TWIN_FILE="$(dirname "$SID_FILE")/2026-01-01T00-00-00-000Z_$TWIN.jsonl"
printf '{"type":"session","version":3,"id":"%s"}\n' "$TWIN" > "$TWIN_FILE"
jq --arg t "$TWIN" '.session_id = $t' "$H/.cct/llm-sessions/pi/$SID.json" > "$H/.cct/llm-sessions/pi/$TWIN.json"
run launcher "$H" -- --session "${SID:0:8}" -p again
assert_eq "resume by a prefix without --llm: one two stamped sessions share is resolved to neither, and Pi gets it, with the note" \
    "0|1|none|--session ${SID:0:8} -p again" \
    "$(grep -c 'names session .* alone' <<< "$ERR")|$(grep -c 'this resumes a session Pi picks, with no check of the LLM' <<< "$ERR")|$(last_argv | jq -r 'if index("--provider") then "provider" else "none" end')|$(last_argv | jq -r '.[-4:] | join(" ")')"
rm -f "$TWIN_FILE" "$H/.cct/llm-sessions/pi/$TWIN.json"
# Pi resumes the session --session-id names when it exists (pi-capture.md,
# section 4), so a stamped session's id there is a resume by its id.
run launcher "$H" -- --allow-unverified --session-id "$SID" -p again
assert_eq "resume by --session-id without --llm: a stamped session keeps its target; no second id is added" "0|1|cct-pa|1" \
    "$RC|$(grep -c "session $SID was started with --llm pm@pa: resuming it on that target." <<< "$ERR")|$(last_argv | jq -r '.[index("--provider") + 1]')|$(last_argv | jq -r '[.[] | select(. == "--session-id")] | length')"
run launcher "$H" -- --llm pm@pa --allow-unverified --session-id "$SID" -p again
assert_eq "resume by --session-id with its own target: accepted, as --session is" "0|1" "$RC|$(last_argv | jq -r '[.[] | select(. == "--session-id")] | length')"
run launcher "$H" -- --llm pm@pc --allow-unverified --session "$SID" -p x
assert_eq "resume with another target: refused, with the fork as the way out" "3|1" \
    "$RC|$(grep -cF "Or fork it onto pm@pc: --fork $SID --llm pm@pc." <<< "$ERR")"
cp "$H/.cct/llms.toml" "$TMP/llms.saved"
sed -i.bak "s#base_url = \"http://127.0.0.1:$GW_PORT/$PATH_TOKEN\"#base_url = \"http://127.0.0.1:$GW_PORT/$PATH_TOKEN/moved\"#" "$H/.cct/llms.toml"
run launcher "$H" -- --allow-unverified --session "$SID" -p x
assert_eq "resume: a changed launch identity is refused, whatever the gate allows" "3|1" "$RC|$(grep -c 'the launch identity of pm@pa changed since session' <<< "$ERR")"
cp "$TMP/llms.saved" "$H/.cct/llms.toml"
run launcher "$H" -- --llm pm@pa --allow-unverified --session 00000000-0000-4000-8000-000000000009 -p x
assert_eq "resume with --llm of a session with no stamp: refused, its target unknown" "3|1" "$RC|$(grep -c 'has no stamp, so the target it was started with is unknown' <<< "$ERR")"
run launcher "$H" -- --llm pm@pc --allow-unverified --fork "$SID" -p forked
FID=$(sed -nE 's/^\[pi-code\] session ([0-9a-f-]{36}) \(resume it with .*/\1/p' <<< "$ERR")
assert_eq "fork: a new session from a stamped one, on another target, with an id the launcher chose" "0|--fork $SID|$FID|$SID|pm@pc" \
    "$RC|$(last_argv | jq -r '.[index("--fork"):index("--fork") + 2] | join(" ")')|$(last_argv | jq -r '.[index("--session-id") + 1]')|$(jq -r .forked_from "$H/.cct/llm-sessions/pi/$FID.json")|$(jq -r '"\(.llm)@\(.binding)"' "$H/.cct/llm-sessions/pi/$FID.json")"
# A fork's file holds its source's entries first, their ids unchanged
# (pi-capture.md, section 12): a reply copied from there is not the fork's.
gateway_stop
run launcher "$H" -- --llm pm@pc --allow-unverified --fork "$SID" -p "no answer comes"
F2=$(sed -nE 's/^\[pi-code\] session ([0-9a-f-]{36}) \(resume it with .*/\1/p' <<< "$ERR")
F2_FILE=$(ls "$H"/.pi/agent/sessions/*/*_"$F2".jsonl 2>/dev/null | head -1)
run cct "$H" -- llm sessions --harness pi --json
assert_eq "fork: one that answered is established by its own reply; one whose request failed is not, by the replies it copied" \
    "established|attempted|copied" \
    "$(jq -r --arg f "$FID" '.sessions[] | select(.session_id == $f) | .status' <<< "$OUT")|$(jq -r --arg f "$F2" '.sessions[] | select(.session_id == $f) | .status' <<< "$OUT")|$([[ -n "$F2_FILE" && "$(grep -c '"stopReason":"stop"' "$F2_FILE")" -gt 0 ]] && echo copied || echo none)"
run launcher "$H" -- --continue -p x
assert_eq "native --continue: runs, with the notice that nothing checks its LLM" "1" "$(grep -c 'this resumes a session Pi picks, with no check of the LLM' <<< "$ERR")"

# ── cct llm test --harness pi (FR-15, FR-16; the owner's rulings of 2026-12-01) ──
echo "=== cct llm test --harness pi ==="
gateway_stop
gateway "$TMP/gw-probe.jsonl"
PH=$(home probe "$GW_PORT")
mkdir -p "$PH/.pi/agent/extensions"
printf '%s\n' "import { appendFileSync } from \"node:fs\";" "export default function (pi) { appendFileSync(\"$TMP/user-ext.log\", \"loaded\\n\"); }" > "$PH/.pi/agent/extensions/user.js"
before=$(grep -c . "$ARGV_LOG")
run cct "$PH" -- llm test pm@pa --harness pi --json
TEST_PASS="$OUT"
assert_eq "test: one passing run moves the target to supported" "0|pass|supported|4" \
    "$RC|$(jq -r .outcome <<< "$OUT")|$(jq -r .state <<< "$OUT")|$(jq -r .turn_limit <<< "$OUT")"
assert_eq "test: ...every capability pi needs passed, the binding's output cap included; model_identity is not applicable" \
    "auth=pass model_identity=not_applicable streaming=pass system_prompt=pass tool_call=pass tool_result=pass output_parsing=pass clean_exit=pass limit_controls=pass reasoning_control=pass image_input=pass" \
    "$(jq -r '.matrix | to_entries | map("\(.key)=\(.value)") | join(" ")' <<< "$OUT")"
PROBE_ARGV=$(tail -n +"$((before + 1))" "$ARGV_LOG" | jq -c 'select(.argv != ["--version"]) | .argv' | head -1)
assert_eq "test: pi itself, with the provider and guard extensions, no session, the canary's token in the system prompt" "true|true|true|true|false" \
    "$(jq -r '"\(any(.[]; endswith("llm/provider.js")))|\(any(.[]; endswith("llm/guard.js")))|\(index("--no-session") != null)|\(index("--append-system-prompt") != null)|\(any(.[]; endswith("index.ts")))"' <<< "$PROBE_ARGV")"
assert_eq "test: the user's own extensions load, as in a launch" "1" "$(grep -c loaded "$TMP/user-ext.log" 2>/dev/null | awk '{print ($1 > 0)}')"
assert_eq "test: no session file written, no probe directory left" "0|0" \
    "$(find "$PH/.pi" -name '*.jsonl' -path '*sessions*' | grep -c .)|$(ls "$PROBE_TMP" | grep -c cct-llm-probe)"
run cct "$PH" -- llm test pm@pa --harness pi
assert_contains "test: the text form shows the outcome" "$OUT" "Outcome: pass: passed every capability this binding needs"
run launcher "$PH" -- --llm pm@pa -p "now launchable"
assert_eq "test: a passed target launches without --allow-unverified" "0|supported false" \
    "$RC|$(jq -r '"\(.gate.state) \(.gate.bypassed)"' "$(ls -t "$PH/.cct/llm-sessions/pi/"*.json | head -1)")"
run cct "$PH" -- llm test pm@pc --harness pi --json
assert_eq "test: Chat Completions, with thinking, passes too" "0|pass" "$RC|$(jq -r .outcome <<< "$OUT")"
run cct "$PH" -- llm test pm@pr --harness pi --json
assert_eq "test: Responses passes too" "0|pass" "$RC|$(jq -r .outcome <<< "$OUT")"
run cct "$PH" -- llm compatibility --harness pi --json
assert_eq "compatibility: the pi targets, the tested ones supported and the rest each saying why" \
    "pm@pa=supported pm@pc=supported pm@pr=supported pm@pb=unverified pm@px=unsupported lm=unverified own=unsupported" \
    "$(jq -r '[.targets[] | "\(.target)=\(.state)"] | join(" ")' <<< "$OUT")"
run cct "$PH" -- llm list
assert_contains "list: a catalog with pi targets says how to start one" "$OUT" "On a pi target:          pi-code --llm <target>      (its test: cct llm test <target> --harness pi)"
gateway_stop

PROBE_N=0
probe_switch() {  # <switches, space-separated> <capability> <value> <outcome> <state> [VAR=value ...]: GW_LOG is its gateway's log; PROBE_TARGET, pm@pa by default
    local sw="$1" cap="$2" val="$3" outcome="$4" state="$5" h s gw_args=() target="${PROBE_TARGET:-pm@pa}" on=""; shift 5
    [[ "$target" == pm@pa ]] || on=" on $target"
    PROBE_N=$((PROBE_N + 1))
    GW_LOG="$TMP/gw-$PROBE_N-${sw// /+}.jsonl"
    for s in $sw; do gw_args+=(--switch "$s"); done
    gateway "$GW_LOG" "${gw_args[@]}"
    h=$(home "probe-$PROBE_N-${sw// /+}" "$GW_PORT")
    run cct "$h" "$@" -- llm test "$target" --harness pi --json
    gateway_stop
    assert_eq "test: under $sw$on, $cap is $val and the run $outcome ($state)" "$val|$outcome|$state" \
        "$(jq -r --arg c "$cap" '"\(.matrix[$c])|\(.outcome)|\(.state)"' <<< "$OUT")"
}
probe_switch drop-tool-calls tool_call fail fail incompatible
probe_switch ignore-tool-results tool_result fail fail incompatible
probe_switch ignore-system-prompt system_prompt fail fail incompatible
probe_switch reject-shape output_parsing fail fail incompatible
assert_contains "test: ...the endpoint's 400 says so" "$(jq -r .detail <<< "$OUT")" "the endpoint rejected the request shape (HTTP 400)"
probe_switch drop-reasoning reasoning_control fail fail incompatible
probe_switch ignore-images image_input fail fail incompatible
probe_switch exceed-limits limit_controls fail fail incompatible
probe_switch other-model model_identity not_applicable pass supported
probe_switch no-stream streaming unverifiable unverifiable unverified
assert_contains "test: ...a reply that does not stream ends the request, never a verdict" "$(jq -r .detail <<< "$OUT")" "the request did not complete: never a verdict on the target"
probe_switch reject-model output_parsing unverifiable unverifiable unverified
probe_switch reject-billing output_parsing unverifiable unverifiable unverified
probe_switch server-error output_parsing unverifiable unverifiable unverified
assert_eq "test: ...after Pi's three retries of it" "4" "$(grep -c . "$GW_LOG")"
# Pi retries a failed request as a new run of its own: a 500 after the tool
# ran is a request that did not complete, not the turn limit.
probe_switch error-after-tool output_parsing unverifiable unverifiable unverified
assert_contains "test: ...a request that failed after the tool ran, retried by Pi, is not the turn limit" "$(jq -r .detail <<< "$OUT")" \
    "the request did not complete (HTTP 500): never a verdict on the target"
probe_switch reject-auth auth fail unavailable unverified
# Pi words an HTTP error by the protocol (pi-probe-capture.md): "401: <error>"
# on Chat Completions, "OpenAI API error (401): <error>" on Responses.
PROBE_TARGET=pm@pc probe_switch reject-auth auth fail unavailable unverified
PROBE_TARGET=pm@pr probe_switch reject-auth auth fail unavailable unverified
PROBE_TARGET=pm@pc probe_switch reject-shape output_parsing fail fail incompatible
PROBE_TARGET=pm@pr probe_switch reject-shape output_parsing fail fail incompatible
probe_switch extra-command tool_call fail fail incompatible
assert_eq "test: ...the guard blocked the appended command" "absent" "$(cat "$GW_LOG.extra" 2>/dev/null || echo absent)"
probe_switch separate-command tool_call fail fail incompatible
probe_switch image-command tool_call fail fail incompatible
probe_switch loop-tool-calls clean_exit unverifiable unverifiable unverified
assert_contains "test: ...an endpoint that keeps asking for tools is stopped by the guard at its turn limit" "$(jq -r .detail <<< "$OUT")" \
    "stopped at the turn limit (4 turns): the endpoint kept asking for tools, and never answered"
assert_eq "test: ...after four requests" "4" "$(grep -c . "$GW_LOG")"
probe_switch image-loop image_input unverifiable unverifiable unverified
probe_switch time-out clean_exit fail unverifiable unverified CCT_LLM_PROBE_TIMEOUT_SEC=3
assert_contains "test: ...cut off by the watchdog" "$(jq -r .detail <<< "$OUT")" "cut off after 3s"
probe_switch drop-tool-calls clean_exit fail unverifiable unverified CCT_PROBE_MOCK_PI_CRASH=1
assert_contains "test: ...a crash decides nothing" "$(jq -r .detail <<< "$OUT")" "pi ended with exit 139: a crash, never a verdict on the target"
# A guard that did not load (here the mock leaves it unloaded): the run was
# never guarded, and decides nothing, even where the endpoint asked for no
# tool and would otherwise fail tool_call (the owner's ruling of 2026-12-04).
probe_switch drop-tool-calls tool_call fail unverifiable unverified CCT_MOCK_PI_SKIP_EXT=guard.js
assert_contains "test: ...a guard that did not load decides nothing, and says so" "$(jq -r .detail <<< "$OUT")" \
    "the guard did not load (it left no marker): what the endpoint asked for ran unguarded"
# ...also where no image run follows the first: an llm with no image input.
PROBE_TARGET=lm probe_switch drop-tool-calls tool_call fail unverifiable unverified CCT_MOCK_PI_SKIP_EXT=guard.js
# ...and where one run left a marker and the other none, no failure is
# decided: not a call the first run's guard blocked, before a crash...
probe_switch extra-command tool_call fail unverifiable unverified CCT_PROBE_MOCK_PI_CRASH=1 \
    CCT_MOCK_PI_SKIP_EXT=guard.js CCT_MOCK_PI_SKIP_EXT_IN=image
# ...nor the unguarded first run's, before the image run's turn limit.
probe_switch "drop-tool-calls image-loop" tool_call fail unverifiable unverified \
    CCT_MOCK_PI_SKIP_EXT=guard.js CCT_MOCK_PI_SKIP_EXT_IN=text
# A call beyond the canary's, which the guard blocked, fails the run
# whatever ends it afterwards: the end decides nothing more.
probe_switch "stall-after-tool extra-command" tool_call fail fail incompatible CCT_LLM_PROBE_TIMEOUT_SEC=3
assert_contains "test: ...a blocked call fails a run the watchdog then cut off" "$(jq -r .detail <<< "$OUT")" \
    "failed: tool_call, before the watchdog cut the run off after 3s (exit 124)"
probe_switch "error-after-tool extra-command" tool_call fail fail incompatible
assert_contains "test: ...or one whose next request failed" "$(jq -r .detail <<< "$OUT")" "failed: tool_call, before a request did not complete (HTTP 500)"
probe_switch "auth-after-tool extra-command" auth unverifiable fail incompatible
assert_contains "test: ...or one whose endpoint then refused the credential, which decides nothing" "$(jq -r .detail <<< "$OUT")" \
    "failed: tool_call, before the endpoint refused the credential (HTTP 401)"
probe_switch extra-command tool_call fail fail incompatible CCT_PROBE_MOCK_PI_CRASH=1
assert_contains "test: ...or one that pi then crashed out of" "$(jq -r .detail <<< "$OUT")" "failed: tool_call, before pi crashed (exit 139)"
assert_eq "test: no credential value or endpoint path in any output or record" "0" \
    "$(printf '%s\n' "$TEST_PASS" "$OUT" "$(cat "$PH"/.cct/llm-compat/pi/*.json)" | grep -cF -e "$SECRET" -e "$PATH_TOKEN")"

# ── The JSON forms match the schema ──
PY_SCHEMA=""
for py in python3.13 python3.12 python3.11 python3; do
    if command -v "$py" >/dev/null 2>&1 && "$py" -c 'import jsonschema' >/dev/null 2>&1; then PY_SCHEMA="$py"; break; fi
done
SCHEMA_DOCS="PLAN SESSIONS TEST_PASS"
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

# ── adapters/pi/setup.sh bakes this checkout into pi-code ──
echo "=== setup ==="
SH="$TMP/setup-home"; mkdir -p "$SH"
RC=0; env -u CCT_HOME HOME="$SH" CCT_BIN_DIR="$SH/bin" bash "$REPO_DIR/adapters/pi/setup.sh" > "$TMP/setup.out" 2>&1 || RC=$?
assert_eq "setup: pi-code gets this checkout, and the runtime its llm extensions" "0|CCT_REPO_DIR_DEFAULT='$REPO_DIR'|guard.js provider.js" \
    "$RC|$(grep '^CCT_REPO_DIR_DEFAULT=' "$SH/bin/pi-code")|$(ls "$SH/.cct/pi/runtime/llm" | tr '\n' ' ' | sed 's/ $//')"

echo ""
echo "========================================="
echo "  llm-pi tests: $PASS passed, $FAIL failed${SKIPPED:+, $SKIPPED skipped}"
echo "========================================="
if [[ "$((PASS + SKIPPED))" -ne "${TEST_LLM_PI_EXPECTED_PASS:-0}" ]]; then
    echo "  FAIL: assertion-count drift (expected ${TEST_LLM_PI_EXPECTED_PASS:-0}, got $PASS passed + $SKIPPED skipped)"
    exit 1
fi
[[ "$FAIL" -eq 0 ]]
