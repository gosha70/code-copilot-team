#!/usr/bin/env bash
# test-llm-codex.sh — Codex on the LLM catalog (#400 slice S6, #559): the
# catalog's codex bindings, the codex rule row, the plan `cct harness
# explain` prints, the codex-code launcher (native passthrough, refusals,
# the overlay, stamps under a launch id, matching, resume and fork), `cct
# llm sessions --harness codex`, and `cct llm test --harness codex` under
# the stub gateway's switches, with the guard and its turn limit.
#
# The mock harness (tests/fixtures/llm-mock-codex.py) is the `codex` first
# on PATH, behind the stub gateway (tests/fixtures/llm-stub-gateway.py), as
# the S6 capture runs the real codex-cli 0.147.0. Every run has its own
# HOME, CODEX_HOME and CCT home; nothing leaves the machine. A planted
# credential and a token planted in an endpoint's path must never appear in
# any output.
set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=/dev/null
source "$SCRIPT_DIR/test-counts.env"
CCT="$REPO_DIR/scripts/cct"
CODEX_CODE="$REPO_DIR/adapters/codex/bin/codex-code"
SCHEMA="$REPO_DIR/shared/schemas/llm-catalog-cli.schema.json"
RULES="$REPO_DIR/shared/llm/compat-rules.json"
GATEWAY="$REPO_DIR/tests/fixtures/llm-stub-gateway.py"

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
assert_not_contains() {
    local name="$1" haystack="$2" needle="$3"
    if echo "$haystack" | grep -qF -- "$needle"; then FAIL=$((FAIL+1)); echo "  FAIL: $name (must not contain '$needle')";
    else PASS=$((PASS+1)); echo "  PASS: $name"; fi
}
denied() {  # <test flag: -r | -x> <path> <assertion name>...: 0 when chmod took the permission away
    test "$1" "$2" || return 0
    local name; shift 2
    for name in "$@"; do SKIPPED=$((SKIPPED+1)); echo "  SKIP: $name (chmod has no effect here, as when run as root)"; done
    return 1
}

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT
SECRET="probe-planted-credential"     # the gateway's sentinel: it records this name, never another value
AMBIENT="probe-ambient-credential"
PATH_TOKEN="tenant-path-token-c0d3"
PROJ="$TMP/proj"; mkdir -p "$PROJ"; PROJ=$(cd "$PROJ" && pwd -P)
MOCK_BIN="$TMP/bin"; mkdir -p "$MOCK_BIN"
MOCK="$TMP/mock-codex-$$-$RANDOM.py"   # a path of this run's own
cp "$REPO_DIR/tests/fixtures/llm-mock-codex.py" "$MOCK"
printf '#!/bin/sh\nexec python3 "%s" "$@"\n' "$MOCK" > "$MOCK_BIN/codex"; chmod +x "$MOCK_BIN/codex"
PROBE_TMP="$TMP/probe-tmp"; mkdir -p "$PROBE_TMP"
ARGV_LOG="$TMP/argv.jsonl"
OTHER_PATH="$PATH"   # PATH without the mock, for the codex a test supplies itself

gateway() {  # <log> [--switch <name>]...: a stub gateway; GW_PID and GW_PORT
    local log="$1"; shift
    rm -f "$log.port" "$log.extra"
    python3 "$GATEWAY" "$log" "$log.port" --extra-file "$log.extra" "$@" &
    GW_PID=$!
    for _ in $(seq 1 50); do [[ -s "$log.port" ]] && break; sleep 0.1; done
    GW_PORT=$(cat "$log.port" 2>/dev/null)
}
gateway_stop() { kill "$GW_PID" 2>/dev/null; wait "$GW_PID" 2>/dev/null; }

# home <name> <port> [reasoning true|false]: a HOME with a catalog whose target
# pm@cx reaches the gateway at <port> over OpenAI Responses (pm@cy over a
# second endpoint), and a Codex config whose own provider is unusable.
home() {
    local h="$TMP/$1"
    mkdir -p "$h/.cct" "$h/.codex"
    cat > "$h/.cct/llms.toml" <<EOF
schema_version = 1

[providers.p]
display_name = "Provider P"
kind = "api"
credential_mode = "env"
credential_env = "TEST_LLM_KEY"

[providers.native]
kind = "managed"
credential_mode = "native"

[providers.local]
display_name = "Local"
kind = "api"
credential_mode = "none"

[endpoints.gw]
provider = "p"
protocol = "openai-responses"
base_url = "http://127.0.0.1:$2/$PATH_TOKEN/v1"
auth_header = "bearer"

[endpoints.gw2]
provider = "p"
protocol = "openai-responses"
base_url = "http://127.0.0.1:$2/$PATH_TOKEN/v2"
auth_header = "bearer"

[endpoints.gwn]
provider = "local"
protocol = "openai-responses"
base_url = "http://127.0.0.1:$2/$PATH_TOKEN/vn"
auth_header = "none"

[endpoints.msgs]
provider = "p"
protocol = "anthropic-messages"
base_url = "https://msgs.example/v1"
auth_header = "bearer"

[endpoints.xkey]
provider = "p"
protocol = "openai-responses"
base_url = "https://xkey.example/v1"
auth_header = "x-api-key"

[llms.pm]
provider = "p"
model = "probe-model"
reasoning = ${3:-true}
input = ["text", "image"]

[llms.own]
provider = "native"
model = "gpt-own"

[llms.lm]
provider = "local"
model = "local-model"

[bindings.cx]
harness = "codex"
llm = "pm"
endpoint = "gw"
reasoning_effort = "high"

[bindings.cy]
harness = "codex"
llm = "pm"
endpoint = "gw2"

[bindings.cm]
harness = "codex"
llm = "pm"
endpoint = "msgs"

[bindings.ck]
harness = "codex"
llm = "pm"
endpoint = "xkey"

[bindings.co]
harness = "codex"
llm = "own"

[bindings.cn]
harness = "codex"
llm = "lm"
endpoint = "gwn"
EOF
    # Codex's own provider, which a launch without --llm uses: nothing listens.
    printf '%s\n' 'model = "home-model"' 'model_provider = "home"' '[model_providers.home]' 'name = "home"' \
        'base_url = "http://127.0.0.1:9/v1"' 'env_key = "HOME_KEY"' 'wire_api = "responses"' 'request_max_retries = 0' > "$h/.codex/config.toml"
    printf '%s' "$h"
}

# run <kind: cct|launcher> <home> [VAR=value ...] -- <args>: RC, OUT (stdout) and ERR (stderr), from the project
run() {
    local kind="$1" h="$2" envs=() cmd; shift 2
    while [[ $# -gt 0 && "$1" != "--" ]]; do envs+=("$1"); shift; done
    shift
    if [[ "$kind" == cct ]]; then cmd="$CCT"; else cmd="$CODEX_CODE"; fi
    RC=0
    OUT=$(cd "$PROJ" && env -u CCT_HOME -u CODEX_HOME -u OPENAI_API_KEY -u OPENAI_BASE_URL -u CODEX_API_KEY \
        -u CCT_LLM_PROBE_CMD -u CCT_REPO_DIR HOME="$h" CODEX_HOME="$h/.codex" PATH="$MOCK_BIN:$PATH" TMPDIR="$PROBE_TMP" \
        TEST_LLM_KEY="$SECRET" HOME_KEY="$AMBIENT" CCT_MOCK_CODEX_LOG="$ARGV_LOG" CCT_LLM_PROBE_TIMEOUT_SEC=20 \
        ${envs[@]+"${envs[@]}"} bash "$cmd" "$@" < /dev/null 2> "$TMP/stderr") || RC=$?
    ERR=$(cat "$TMP/stderr")
}
# codex's runs, leaving out the `--version` a launch asks for its stamp and gate
runs() { { jq -c 'select(.argv != ["--version"])' "$ARGV_LOG" 2>/dev/null || true; } | grep -c . || true; }
last_argv() { jq -c 'select(.argv != ["--version"]) | .argv' "$ARGV_LOG" | tail -1; }
stamps() { ls "$1/.cct/llm-sessions/codex" 2>/dev/null | tr '\n' ' ' | sed 's/ $//'; }
cx_session() { grep -lE "\"model_provider\": \"cct-$2(-[0-9a-f-]{36})?\"" $(find "$1/.codex/sessions" -name 'rollout-*.jsonl' 2>/dev/null) /dev/null 2>/dev/null \
    | sed -nE 's/.*-([0-9a-f-]{36})\.jsonl$/\1/p' | tail -1; }   # <home> <binding>: the newest session of that binding's provider

# ── The catalog and the rule table (S6.2) ──
echo "=== catalog, rules and plan ==="
gateway "$TMP/gw-base.jsonl"
H=$(home base "$GW_PORT")
run cct "$H" -- llm validate
assert_eq "catalog: codex bindings validate, reasoning_effort among their keys" "0" "$RC"
sed 's/^reasoning_effort = "high"$/reasoning_effort = "high"\nmax_output_tokens = 1000/' "$H/.cct/llms.toml" > "$TMP/bad.toml"
run cct "$H" -- llm validate "$TMP/bad.toml"
assert_contains "catalog: a Claude Code key on a codex binding is refused by name" "$OUT$ERR" "max_output_tokens"
sed 's/^reasoning_effort = "high"$/reasoning_effort = "High Effort"/' "$H/.cct/llms.toml" > "$TMP/bad.toml"
run cct "$H" -- llm validate "$TMP/bad.toml"
assert_contains "catalog: reasoning_effort is checked on codex too" "$OUT$ERR" "reasoning_effort must be one lowercase word"
assert_eq "rules: codex requires neither model_identity nor limit_controls (the owner's ruling of 2026-11-30)" \
    "auth streaming system_prompt tool_call tool_result output_parsing clean_exit|reasoning_control image_input" \
    "$(jq -r '.harnesses.codex | "\(.required | join(" "))|\(.conditional | join(" "))"' "$RULES")"

run cct "$H" -- harness explain codex --llm pm@cx
EXPLAIN="$OUT"
assert_contains "explain: the overlay goes after codex, ahead of the user's arguments" "$EXPLAIN" "args      after codex, ahead of yours (a URL by its origin)"
assert_contains "explain: the model and the provider, by the binding's id" "$EXPLAIN" "-m probe-model"
assert_contains "explain: ...the provider table names the credential's variable, never its value" "$EXPLAIN" "-c model_providers.cct-cx.env_key=\"TEST_LLM_KEY\""
assert_contains "explain: ...the base URL by its origin" "$EXPLAIN" "-c model_providers.cct-cx.base_url=\"http://127.0.0.1:$GW_PORT/…\""
assert_contains "explain: ...the binding's reasoning effort" "$EXPLAIN" "-c model_reasoning_effort=\"high\""
assert_contains "explain: the credential is the user's own variable, read by codex" "$EXPLAIN" "TEST_LLM_KEY, from TEST_LLM_KEY (set)"
run cct "$H" -- harness explain codex --llm pm@cx --json
PLAN="$OUT"
assert_eq "explain --json: executable, argv and nothing cleared or written" \
    "codex|-m probe-model -c model_provider=cct-cx|[]|[]" \
    "$(jq -r '"\(.executable)|\(.argv[0:4] | join(" "))|\(.env_clear | tojson)|\(.overlay | tojson)"' <<< "$PLAN")"
assert_eq "explain --json: the argv is the overlay whole: model, provider, its table, the effort" "14" "$(jq '.argv | length' <<< "$PLAN")"
unsupported() {  # <target> <why>
    run cct "$H" -- harness explain codex --llm "$1"
    assert_eq "explain: $1 is unsupported on codex, saying why" "3|1" "$RC|$(grep -cF "$2" <<< "$OUT")"
}
unsupported pm@cm "endpoint 'msgs' speaks anthropic-messages, codex speaks openai-responses"
unsupported pm@ck "endpoint 'xkey' takes its credential as x-api-key; codex sends a Bearer token"
unsupported own@co "codex cannot use a managed provider's own login"
run cct "$H" -- harness explain codex --llm lm@cn --json
assert_eq "explain: a binding with no credential names none, and removes CODEX_API_KEY, which codex would send it" "[]|[\"CODEX_API_KEY\"]|false" \
    "$(jq -c '.env_names' <<< "$OUT")|$(jq -c '.env_clear' <<< "$OUT")|$(jq -r 'any(.argv[]; test("env_key"))' <<< "$OUT")"
run cct "$H" TEST_LLM_KEY= -- harness explain codex --llm pm@cx
assert_contains "explain: an unset credential makes the target unavailable" "$OUT" "credential variable TEST_LLM_KEY is not set"
assert_eq "explain: no credential value or endpoint path in any output" "0" \
    "$(printf '%s\n' "$EXPLAIN" "$PLAN" | grep -cF -e "$SECRET" -e "$PATH_TOKEN")"

# ── The overlay's conflicts (FR-21) ──
conflict() {  # <args...> -> "<rc>|<conflict>"
    bash -c 'source "$1/scripts/lib/llm-adapters/codex.sh"; shift; rc=0; llm_cx_overlay_conflict "$@" || rc=$?; printf "%s|%s" "$rc" "$LLM_CX_CONFLICT"' _ "$REPO_DIR" "$@"
}
assert_eq "conflict: -m" "1|-m" "$(conflict exec -m gpt-x hi)"
assert_eq "conflict: an attached model, -mgpt-x" "1|-mgpt-x" "$(conflict -mgpt-x exec)"
assert_eq "conflict: --model=gpt-x" "1|--model=gpt-x" "$(conflict --model=gpt-x)"
assert_eq "conflict: -c model=..." "1|-c model=\"gpt-x\"" "$(conflict -c 'model="gpt-x"')"
assert_eq "conflict: -cmodel_provider=x" "1|-cmodel_provider=x" "$(conflict -cmodel_provider=x)"
assert_eq "conflict: -c=model_providers.x.base_url=..." "1|-c=model_providers.x.base_url=y" "$(conflict -c=model_providers.x.base_url=y)"
assert_eq "conflict: --config model_providers.cct-cx.base_url=..." "1|--config model_providers.cct-cx.base_url=\"http://elsewhere\"" \
    "$(conflict --config 'model_providers.cct-cx.base_url="http://elsewhere"')"
assert_eq "conflict: --oss, --local-provider and --remote choose the provider" "1|--oss 1|--local-provider=ollama 1|--remote" \
    "$(conflict --oss) $(conflict --local-provider=ollama) $(conflict --remote ws://x)"
assert_eq "no conflict: a tuning key, a profile, and anything after --" "0| 0| 0|" \
    "$(conflict -c model_reasoning_effort=low) $(conflict -p work exec) $(conflict exec -- -m)"

# ── codex-code without --llm: codex as it is (FR-11, FR-27) ──
echo "=== codex-code, native ==="
run launcher "$H" -- --version
assert_eq "native: --version is codex's own" "0|codex-cli 0.147.0|[\"--version\"]" "$RC|$OUT|$(tail -1 "$ARGV_LOG" | jq -c .argv)"
run launcher "$H" -- exec --json "say hi"
assert_eq "native: the arguments reach codex unchanged, and its exit status comes back" "1|[\"exec\",\"--json\",\"say hi\"]" "$RC|$(last_argv)"
NATIVE_ENV=$(tail -1 "$ARGV_LOG" | jq -c '.env - ["_"]')
( cd "$PROJ" && env -u CCT_HOME -u CODEX_HOME -u OPENAI_API_KEY -u OPENAI_BASE_URL -u CODEX_API_KEY -u CCT_LLM_PROBE_CMD -u CCT_REPO_DIR \
    HOME="$H" CODEX_HOME="$H/.codex" PATH="$MOCK_BIN:$PATH" TMPDIR="$PROBE_TMP" TEST_LLM_KEY="$SECRET" HOME_KEY="$AMBIENT" \
    CCT_MOCK_CODEX_LOG="$ARGV_LOG" CCT_LLM_PROBE_TIMEOUT_SEC=20 codex exec --json "say hi" < /dev/null > /dev/null 2>&1 )
# bash, which runs the launcher, gives what it execs `_`, its path: nothing else differs.
assert_eq "native: codex gets the environment it gets without the launcher" "$(tail -1 "$ARGV_LOG" | jq -c '.env - ["_"]')" "$NATIVE_ENV"
run launcher "$H" CCT_REPO_DIR="$TMP/no-checkout" -- exec resume 00000000-0000-4000-8000-000000000000 x
assert_eq "native: a resume with no stamp runs natively, whatever the checkout" "1|[\"exec\",\"resume\",\"00000000-0000-4000-8000-000000000000\",\"x\"]" "$RC|$(last_argv)"
run launcher "$H" -- --allow-unverified exec x
assert_eq "native: --allow-unverified needs --llm or a stamped session" "1|1" "$RC|$(grep -c 'applies only to a launch with --llm' <<< "$ERR")"

# ── codex-code --llm: refused before codex runs (FR-12, FR-18, FR-21) ──
echo "=== codex-code --llm, refusals ==="
refused() {  # <name> <expected text> -- <codex-code args>
    local name="$1" want="$2" before; shift 3
    before=$(runs)
    run launcher "$H" -- "$@"
    assert_eq "refused: $name (exit 3, codex not run)" "3|$before|1" "$RC|$(runs)|$(grep -cF -- "$want" <<< "$ERR")"
}
refused "an untested target, naming the test" "Test it: cct llm test pm@cx --harness codex" -- --llm pm@cx exec hi
refused "an argument that picks another model" "'-m' would change the model or provider --llm pm@cx selects" -- --llm pm@cx --allow-unverified exec -m gpt-x hi
refused "a -c that points the provider elsewhere" "'--config model_providers.cct-cx.base_url=\"http://elsewhere\"' would change" \
    -- --llm pm@cx --allow-unverified --config 'model_providers.cct-cx.base_url="http://elsewhere"' exec hi
refused "a -c after the subcommand, which makes codex drop the selection's" "'-c model_reasoning_effort=low' comes after 'exec': Codex then drops every -c given before 'exec'" \
    -- --llm pm@cx --allow-unverified exec -c model_reasoning_effort=low hi
refused "...in exec resume too" "'--config=model_reasoning_effort=low' comes after 'exec resume'" \
    -- --llm pm@cx --allow-unverified exec resume --config=model_reasoning_effort=low 00000000-0000-4000-8000-000000000000 x
refused "a subcommand that starts no session" "'login' starts no session" -- --llm pm@cx --allow-unverified login
refused "--version" "--help and --version start no session" -- --llm pm@cx --allow-unverified --version
refused "resume --last" "resume --last takes whichever session Codex picks (its most recent)" -- --llm pm@cx --allow-unverified resume --last
refused "exec resume --last" "exec resume --last takes whichever session Codex picks" -- --llm pm@cx --allow-unverified exec resume --last x
refused "fork --last" "fork --last takes whichever session Codex picks" -- --llm pm@cx --allow-unverified fork --last
refused "the resume picker" "the resume picker lets Codex choose the session" -- --llm pm@cx --allow-unverified resume
assert_contains "refused: ...the picker's remedy is a resume by id or a new session" "$ERR" "Resume one session by its id: resume <session-id> --llm pm@cx ('cct llm sessions --harness codex' lists them)."
refused "a session by its name" "the resume picker lets Codex choose the session" -- --llm pm@cx --allow-unverified resume my-thread
refused "-C, which moves the session away from its project" "-C/--cd moves the session away from the directory its stamp names" -- --llm pm@cx --allow-unverified -C /tmp exec hi
refused "a target codex cannot speak to" "pm@cm is unsupported on codex: endpoint 'msgs' speaks anthropic-messages" -- --llm pm@cm --allow-unverified exec hi
refused "a target not in the catalog" "ghost" -- --llm ghost --allow-unverified exec hi
mv "$H/.cct/llms.toml" "$TMP/llms.saved"
refused "no catalog" "there is no LLM catalog at" -- --llm pm@cx exec hi
mv "$TMP/llms.saved" "$H/.cct/llms.toml"

# ── codex-code --llm: the overlay, and a stamp under a launch id ──
echo "=== codex-code --llm, launch and stamp ==="
# The stamp is written before codex runs: a codex that fails at once leaves it.
mkdir -p "$TMP/failing-bin"
printf '#!/bin/sh\nif [ "$1" = "--version" ]; then echo "codex-cli 0.147.0"; exit 0; fi\nexit 7\n' > "$TMP/failing-bin/codex"; chmod +x "$TMP/failing-bin/codex"
FH=$(home failing "$GW_PORT")
run launcher "$FH" PATH="$TMP/failing-bin:$OTHER_PATH" -- --llm pm@cx --allow-unverified exec hi
FSTAMP=$(ls "$FH/.cct/llm-sessions/codex/"launch-*.json 2>/dev/null | head -1)
assert_eq "launch: the stamp is written before codex runs (codex failed at once, and its status came back)" "7|attempted|null" \
    "$RC|$(jq -r .status "$FSTAMP" 2>/dev/null)|$(jq -r .session_id "$FSTAMP" 2>/dev/null)"

run launcher "$H" -- --llm pm@cx --allow-unverified exec --json "say hi"
LAUNCH_ERR="$ERR"
LID=$(sed -nE 's/^\[codex-code\] launch ([0-9a-f-]{36}): .*/\1/p' <<< "$LAUNCH_ERR")
LP="cct-cx-$LID"
assert_eq "launch: codex gets the overlay right after it, its provider named after the launch, then the user's arguments" \
    "[\"-m\",\"probe-model\",\"-c\",\"model_provider=$LP\",\"-c\",\"model_providers.$LP.name=\\\"cct $LP\\\"\",\"-c\",\"model_providers.$LP.base_url=\\\"http://127.0.0.1:$GW_PORT/$PATH_TOKEN/v1\\\"\",\"-c\",\"model_providers.$LP.env_key=\\\"TEST_LLM_KEY\\\"\",\"-c\",\"model_providers.$LP.wire_api=\\\"responses\\\"\",\"-c\",\"model_reasoning_effort=\\\"high\\\"\",\"exec\",\"--json\",\"say hi\"]" \
    "$(last_argv)"
assert_eq "launch: the endpoint got the model and the planted credential, at the catalog's path" \
    "/$PATH_TOKEN/v1/responses|probe-model|$SECRET" \
    "$(tail -1 "$TMP/gw-base.jsonl" | jq -r '"\(.path)|\(.model)|\(.auth.authorization | sub("^Bearer "; ""))"')"
assert_contains "launch: the notice names the target and the gate's bypass" "$LAUNCH_ERR" \
    "[codex-code] --llm pm@cx: Provider P · probe-model · http://127.0.0.1:$GW_PORT (untested, launched with --allow-unverified: never tested)"
LSTAMP="$H/.cct/llm-sessions/codex/launch-$LID.json"
assert_eq "launch: stamped under its launch id: attempted, no session id yet, the gate's bypass, nothing cleared, the provider it named, an exec launch" \
    "attempted|null|$LID|codex|0.147.0|unverified true|[]|$PROJ|$LP|exec" \
    "$(jq -r '"\(.status)|\(.session_id)|\(.launch_id)|\(.harness)|\(.harness_version)|\(.gate.state) \(.gate.bypassed)|\(.env_clear | tojson)|\(.project)|\(.codex_provider)|\(.codex_launch)"' "$LSTAMP" 2>/dev/null)"
assert_eq "launch: no credential value or endpoint path in what the launcher printed or stamped" "0" \
    "$(printf '%s\n' "$LAUNCH_ERR" "$(cat "$LSTAMP")" | grep -cF -e "$SECRET" -e "$PATH_TOKEN")"

XH=$(home launch-extras "$GW_PORT")
run launcher "$XH" -- --llm pm@cx --allow-unverified -c model_reasoning_effort=low exec --json "tuned"
assert_eq "launch: a -c before the subcommand is the user's, beside the overlay, and wins over the binding's" "0|low" \
    "$RC|$(tail -1 "$TMP/gw-base.jsonl" | jq -r .thinking)"
run cct "$XH" -- llm sessions --harness codex
# A binding with no credential: CODEX_API_KEY, which codex sends a provider
# that names none, is removed from the launch.
run launcher "$XH" CODEX_API_KEY="$AMBIENT" -- --llm lm@cn --allow-unverified exec --json "no key"
assert_eq "launch: with no credential, CODEX_API_KEY is removed, so nothing reaches the endpoint" "0|false|{}|[\"CODEX_API_KEY\"]" \
    "$RC|$(tail -1 "$ARGV_LOG" | jq -r '.env | index("CODEX_API_KEY") != null')|$(tail -1 "$TMP/gw-base.jsonl" | jq -c .auth)|$(jq -c .env_clear "$(ls -t "$XH/.cct/llm-sessions/codex/"launch-*.json | head -1)")"
run cct "$XH" -- llm sessions --harness codex
run launcher "$XH" CODEX_API_KEY="$AMBIENT" -- --llm pm@cx --allow-unverified exec --json "with a key"
assert_eq "launch: ...a binding with its own credential leaves CODEX_API_KEY alone, and sends its own" "0|true|$SECRET" \
    "$RC|$(tail -1 "$ARGV_LOG" | jq -r '.env | index("CODEX_API_KEY") != null')|$(tail -1 "$TMP/gw-base.jsonl" | jq -r '.auth.authorization | sub("^Bearer "; "")')"
run cct "$XH" -- llm sessions --harness codex
before=$(stamps "$XH" | wc -w | tr -d ' ')
run launcher "$XH" -- --llm pm@cx --allow-unverified exec --ephemeral --json "not saved"
assert_eq "launch: --ephemeral saves no session, so it leaves no stamp waiting for one" "0|$before|1" \
    "$RC|$(stamps "$XH" | wc -w | tr -d ' ')|$(grep -c 'the session is not saved, so it has no stamp' <<< "$ERR")"

# ── Matching: the stamp finds the session Codex named (the owner's ruling of 2026-11-30) ──
echo "=== sessions: matching, resume and fork ==="
SID=$(cx_session "$H" cx)
run cct "$H" -- llm sessions --harness codex --json
SESSIONS="$OUT"
assert_eq "sessions: the launch is matched to its session, re-keyed to Codex's id, and promoted from the session file" \
    "$SID|pm@cx|established|probe-model|0" \
    "$(jq -r '.sessions[0] | "\(.session_id)|\(.target)|\(.status)|\(.effective_model)|"' <<< "$SESSIONS")$(jq '.unmatched_launches | length' <<< "$SESSIONS")"
assert_eq "sessions: ...its launch stamp is gone, and the session's stamp keeps the launch id" "$SID.json|$LID" \
    "$(stamps "$H")|$(jq -r .launch_id "$H/.cct/llm-sessions/codex/$SID.json")"
run cct "$H" -- llm sessions --harness codex
assert_contains "sessions: the text says how to resume one" "$OUT" "Resume one by its id, on the target it was started with: codex-code resume <session>"
assert_contains "sessions: ...and why it is not resumable without a test" "$OUT" "(cct llm test pm@cx --harness codex; or resume with --allow-unverified)"

run launcher "$H" -- exec resume "$SID" again
assert_eq "resume without --llm: the stamped target is restored, and the gate still applies" "3|1|1" \
    "$RC|$(grep -c "session $SID was started with --llm pm@cx: resuming it on that target." <<< "$ERR")|$(grep -c 'has not passed a test on codex' <<< "$ERR")"
run launcher "$H" -- --allow-unverified exec resume "$SID" again
assert_eq "resume without --llm: ...restored, codex gets the overlay ahead of the resume" "0|-m probe-model|exec resume $SID again" \
    "$RC|$(last_argv | jq -r '.[0:2] | join(" ")')|$(last_argv | jq -r '.[-4:] | join(" ")')"
run launcher "$H" -- --llm pm@cy --allow-unverified exec resume "$SID" x
assert_eq "resume with another target: refused, with the fork as the way out" "3|1" \
    "$RC|$(grep -cF "Or fork it onto pm@cy: fork $SID --llm pm@cy." <<< "$ERR")"
run launcher "$H" -- --llm pm@cx --allow-unverified resume "$SID"
assert_eq "resume with its own target: allowed, its stamp refreshed" "0|resume $SID" "$RC|$(last_argv | jq -r '.[-2:] | join(" ")')"
cp "$H/.cct/llms.toml" "$TMP/llms.saved"
sed -i.bak "s#/$PATH_TOKEN/v1\"#/$PATH_TOKEN/v9\"#" "$H/.cct/llms.toml"
run launcher "$H" -- --allow-unverified exec resume "$SID" x
assert_eq "resume: a changed launch identity is refused, whatever the gate allows" "3|1" "$RC|$(grep -c 'the launch identity of pm@cx changed since session' <<< "$ERR")"
cp "$TMP/llms.saved" "$H/.cct/llms.toml"
run launcher "$H" -- --llm pm@cx --allow-unverified exec resume 00000000-0000-4000-8000-000000000000 x
assert_eq "resume with --llm of a session with no stamp: refused, its target unknown" "3|1" "$RC|$(grep -c 'has no stamp, so the target it was started with is unknown' <<< "$ERR")"

run launcher "$H" -- --llm pm@cy --allow-unverified fork "$SID" "forked"
assert_eq "fork: a new session from a stamped one, on another target" "0|fork $SID forked" "$RC|$(last_argv | jq -r '.[-3:] | join(" ")')"
run cct "$H" -- llm sessions --harness codex --json
assert_eq "fork: ...matched like a launch, remembering the session it came from" "pm@cy|$SID|established" \
    "$(jq -r --arg s "$SID" '.sessions[] | select(.forked_from == $s) | "\(.target)|\(.forked_from)|\(.status)"' <<< "$OUT")"
# A fork's file opens with its source's history, its turn ids too (the S6
# capture, section 17): a reply copied from there is not the fork's own.
run launcher "$H" -- --llm pm@cy --allow-unverified fork "$SID"
run cct "$H" -- llm sessions --harness codex --json
assert_eq "fork: ...one that has not answered yet is not established by the reply it copied from its source" "2|attempted" \
    "$(jq -r --arg s "$SID" '[.sessions[] | select(.forked_from == $s)] | "\(length)|\(sort_by(.created_at) | last | .status)"' <<< "$OUT")"
run launcher "$H" -- resume --last
assert_eq "native resume --last: runs, with the notice that nothing checks its LLM" "0|1" "$RC|$(grep -c 'this resumes a session Codex picks, with no check of the LLM' <<< "$ERR")"

# Some GNU dates read "<time> -1 day" as a zone and a day on (#560's
# review): the match reads no date dialect, so a date whose -d lands a day
# late, and which has no BSD -j, changes nothing.
mkdir -p "$TMP/datebin"
# The wrappers run the system's own date and awk, wherever they are.
REAL_DATE=$(command -v date); REAL_AWK=$(command -v awk)
printf '%s\n' '#!/bin/sh' 'for a in "$@"; do case "$a" in -j) exit 1 ;; -d) echo 99991231; exit 0 ;; esac; done' "exec '$REAL_DATE' \"\$@\"" \
    > "$TMP/datebin/date"
chmod +x "$TMP/datebin/date"
DH=$(home dialect "$GW_PORT")
run launcher "$DH" -- --llm pm@cx --allow-unverified exec --json "dialect"
run cct "$DH" PATH="$TMP/datebin:$MOCK_BIN:$PATH" -- llm sessions --harness codex --json
assert_eq "sessions: the match reads no date dialect: with a date whose -d lands a day late, the session is still found" "1|0" \
    "$(jq -r '"\(.sessions | length)|\(.unmatched_launches | length)"' <<< "$OUT")"
# Nor an awk dialect (#560's second review): an awk without nextfile, as
# mawk before 1.3.4, changes nothing, since bash reads each first line.
printf '%s\n' '#!/bin/sh' 'case "$*" in *nextfile*) echo "awk: syntax error" >&2; exit 2 ;; esac' "exec '$REAL_AWK' \"\$@\"" \
    > "$TMP/datebin/awk"
chmod +x "$TMP/datebin/awk"
AWH=$(home awkless "$GW_PORT")
run launcher "$AWH" -- --llm pm@cx --allow-unverified exec --json "awkless"
run cct "$AWH" PATH="$TMP/datebin:$MOCK_BIN:$PATH" -- llm sessions --harness codex --json
assert_eq "sessions: ...nor an awk dialect: with an awk that has no nextfile, the session is still found" "1|0" \
    "$(jq -r '"\(.sessions | length)|\(.unmatched_launches | length)"' <<< "$OUT")"

# Two sessions under one launch's provider id, as a second conversation in
# one interactive session records: both are the launch's, each stamped (the
# owner's ruling of 2026-12-04), and this exec launch is settled at its claim.
AH=$(home ambiguous "$GW_PORT")
run launcher "$AH" -- --llm pm@cx --allow-unverified exec --json "first"
OVERLAY=$(last_argv | jq -r '.[0:14][]')
OV=(); while IFS= read -r a; do OV+=("$a"); done <<< "$OVERLAY"
( cd "$PROJ" && env HOME="$AH" CODEX_HOME="$AH/.codex" PATH="$MOCK_BIN:$PATH" TEST_LLM_KEY="$SECRET" codex "${OV[@]}" exec --json "second" < /dev/null > /dev/null 2>&1 )
run cct "$AH" -- llm sessions --harness codex --json
assert_eq "matching: two sessions under one launch's provider id are both the launch's, each stamped, and the exec launch is settled" \
    "2|0|pm@cx pm@cx|0" \
    "$(jq -r '"\(.sessions | length)|\(.unmatched_launches | length)|\([.sessions[].target] | join(" "))"' <<< "$OUT")|$(ls "$AH/.cct/llm-sessions/codex/"launch-*.json 2>/dev/null | grep -c .)"
OH=$(home other-project "$GW_PORT")
run launcher "$OH" -- --llm pm@cx --allow-unverified exec --json "elsewhere"
( mkdir -p "$TMP/proj2" && cd "$TMP/proj2" && env HOME="$OH" CODEX_HOME="$OH/.codex" PATH="$MOCK_BIN:$PATH" TEST_LLM_KEY="$SECRET" \
    codex "${OV[@]}" exec --json "another project" < /dev/null > /dev/null 2>&1 )
run cct "$OH" -- llm sessions --harness codex --json
assert_eq "matching: a session of another project never fits a launch" "1|0" "$(jq -r '"\(.sessions | length)|\(.unmatched_launches | length)"' <<< "$OUT")"
# An interactive launch stays open: its first conversation is claimed, and
# so is one started later in the same session, each with its own fork link,
# read from the session's own record (the owner's ruling of 2026-12-04).
# This one is a fork: its first session names the source, a later
# conversation none.
IH=$(home interactive "$GW_PORT")
run launcher "$IH" -- --llm pm@cx --allow-unverified exec --json "interactive"
IHD="$IH/.cct/llm-sessions/codex"
IH_STAMP=$(cat "$(ls "$IHD"/launch-*.json | head -1)")
rm -f "$IHD"/launch-*.json
find "$IH/.codex/sessions" -name 'rollout-*.jsonl' -exec rm -f {} +
mkdir -p "$IH/.codex/sessions/2026/11/30"
IL="50000000-0000-4000-8000-000000000001"; IP="cct-cx-$IL"; ISRC="60000000-0000-4000-8000-000000000001"
jq -c --arg l "$IL" --arg p "$IP" --arg s "$ISRC" \
    '.launch_id = $l | .created_at = "2026-11-30T12:00:10Z" | .codex_provider = $p | .codex_launch = "interactive" | .forked_from = $s' \
    <<< "$IH_STAMP" > "$IHD/launch-$IL.json"
ih_session() {  # <session id> <second> [<forked from>]: a session recorded under the launch's provider id
    jq -nc --arg id "$1" --arg ts "2026-11-30T12:00:$2.000Z" --arg cwd "$PROJ" --arg p "$IP" --arg f "${3:-}" \
        '{timestamp: $ts, type: "session_meta",
          payload: ({id: $id, timestamp: $ts, cwd: $cwd, model_provider: $p} + (if $f == "" then {} else {forked_from_id: $f} end))}' \
        > "$IH/.codex/sessions/2026/11/30/rollout-2026-11-30T12-00-$2-$1.jsonl"
}
ih_session 70000000-0000-4000-8000-000000000001 20 "$ISRC"
run cct "$IH" -- llm sessions --harness codex --json
assert_eq "interactive: its first conversation is claimed, and the launch stays open, not listed as unmatched" "1|0|open" \
    "$(jq -r '"\(.sessions | length)|\(.unmatched_launches | length)"' <<< "$OUT")|$([[ -f "$IHD/launch-$IL.json" ]] && echo open || echo gone)"
ih_session 70000000-0000-4000-8000-000000000002 40
run cct "$IH" -- llm sessions --harness codex --json
assert_eq "interactive: a later conversation in the same session is claimed too, each with its own fork link" \
    "2|0|$ISRC|null" \
    "$(jq -r '"\(.sessions | length)|\(.unmatched_launches | length)"' <<< "$OUT")|$(jq -r '.forked_from // "null"' "$IHD/70000000-0000-4000-8000-000000000001.json" 2>/dev/null)|$(jq -r '.forked_from // "null"' "$IHD/70000000-0000-4000-8000-000000000002.json" 2>/dev/null)"
# A launch stamped before, matched by time, that two sessions fit claims
# neither, and is listed as ambiguous.
LG=$(home legacy-ambiguous "$GW_PORT")
run launcher "$LG" -- --llm pm@cx --allow-unverified exec --json "legacy"
LGD="$LG/.cct/llm-sessions/codex"
LG_STAMP=$(jq -c 'del(.codex_provider, .codex_launch)' "$(ls "$LGD"/launch-*.json | head -1)")
rm -f "$LGD"/launch-*.json
find "$LG/.codex/sessions" -name 'rollout-*.jsonl' -exec rm -f {} +
mkdir -p "$LG/.codex/sessions/2026/11/30"
jq -c '.launch_id = "80000000-0000-4000-8000-000000000001" | .created_at = "2026-11-30T12:00:10Z"' \
    <<< "$LG_STAMP" > "$LGD/launch-80000000-0000-4000-8000-000000000001.json"
for s in 1 2; do
    jq -nc --arg id "90000000-0000-4000-8000-00000000000$s" --arg ts "2026-11-30T12:00:2$s.000Z" --arg cwd "$PROJ" \
        '{timestamp: $ts, type: "session_meta", payload: {id: $id, timestamp: $ts, cwd: $cwd, model_provider: "cct-cx"}}' \
        > "$LG/.codex/sessions/2026/11/30/rollout-2026-11-30T12-00-2$s-90000000-0000-4000-8000-00000000000$s.jsonl"
done
run cct "$LG" -- llm sessions --harness codex --json
AMB="$OUT"
assert_eq "ambiguous: a launch stamped before that two sessions fit by time claims neither, and is listed as ambiguous" "0|1|true" \
    "$(jq -r '"\(.sessions | length)|\(.unmatched_launches | length)|\(.unmatched_launches[0].ambiguous)"' <<< "$AMB")"
run cct "$LG" -- llm sessions --harness codex
assert_contains "ambiguous: ...the text says none is claimed, and how to go on" "$OUT" "more than one Codex session fits it, so none is claimed"
# A session recorded under a catalog target's provider that has no stamp
# (here its launch's stamp is gone). Without --llm Codex would resume it on
# its own default provider (the S6 capture, section 5), so the resume is
# refused before Codex runs, and a fork onto its target is the way on (the
# owner's ruling of 2026-12-03); a cct- id no catalog binding has is
# refused with the plain resume for a provider of the user's own as well
# (the owner's ruling of 2026-12-04). A codex that records its arguments
# shows whether it ran; a session Codex started on its own provider still
# resumes.
mkdir -p "$TMP/noop-bin"
printf '#!/bin/sh\nif [ "$1" = "--version" ]; then echo "codex-cli 0.147.0"; exit 0; fi\necho "$*" > "%s/noop-argv"\nexit 0\n' "$TMP" > "$TMP/noop-bin/codex"
chmod +x "$TMP/noop-bin/codex"
lg_session() {  # <session id> <provider>: a session in LG's project, with no stamp
    jq -nc --arg id "$1" --arg cwd "$PROJ" --arg p "$2" \
        '{timestamp: "2026-11-30T12:00:50.000Z", type: "session_meta", payload: {id: $id, timestamp: "2026-11-30T12:00:50.000Z", cwd: $cwd, model_provider: $p}}' \
        > "$LG/.codex/sessions/2026/11/30/rollout-2026-11-30T12-00-50-$1.jsonl"
}
UNST_SID="a1000000-0000-4000-8000-000000000001"
lg_session "$UNST_SID" "cct-cx-a0000000-0000-4000-8000-000000000001"
rm -f "$TMP/noop-argv"
run launcher "$LG" PATH="$TMP/noop-bin:$OTHER_PATH" -- exec resume "$UNST_SID" again
assert_eq "plain resume: a session started on a catalog target with no stamp is refused before codex runs, naming its provider and the fork onto its target" \
    "3|1|1|not run" \
    "$RC|$(grep -c "it was started on cct-cx-a0000000-0000-4000-8000-000000000001, a catalog target's provider, and has no stamp" <<< "$ERR")|$(grep -cF "codex-code --llm pm@cx fork $UNST_SID" <<< "$ERR")|$([[ -e "$TMP/noop-argv" ]] && echo ran || echo 'not run')"
run launcher "$LG" PATH="$TMP/noop-bin:$OTHER_PATH" -- --llm pm@cx --allow-unverified exec resume "$UNST_SID" again
assert_eq "resume with --llm of that session: refused, its launch not matched, the fork its way on" "3|1|1" \
    "$RC|$(grep -c "was started on cct-cx-a0000000-0000-4000-8000-000000000001, a catalog target's provider, but its launch is not matched" <<< "$ERR")|$(grep -cF "Fork it onto pm@cx: fork $UNST_SID --llm pm@cx" <<< "$ERR")"
OWN_SID="a2000000-0000-4000-8000-000000000001"
lg_session "$OWN_SID" "cct-mine"
run launcher "$LG" PATH="$TMP/noop-bin:$OTHER_PATH" -- exec resume "$OWN_SID" again
assert_eq "plain resume: a cct- id no catalog binding has is refused too, naming the plain codex resume for a provider of the user's own" \
    "3|1|1|not run" \
    "$RC|$(grep -c "it was started on cct-mine, a provider id codex-code keeps for catalog targets" <<< "$ERR")|$(grep -cF "If cct-mine is a provider of your own, resume it with plain codex: codex resume $OWN_SID" <<< "$ERR")|$([[ -e "$TMP/noop-argv" ]] && echo ran || echo 'not run')"
NAT_SID="40000000-0000-4000-8000-000000000001"
lg_session "$NAT_SID" "openai"
run launcher "$LG" PATH="$TMP/noop-bin:$OTHER_PATH" -- exec resume "$NAT_SID" again
assert_eq "plain resume: a session Codex started on its own provider still resumes natively" "0|exec resume $NAT_SID again" \
    "$RC|$(cat "$TMP/noop-argv" 2>/dev/null)"
# Older launches, stamped before a launch named its own provider, are
# matched by time. In sequence (#560's review, at ee52d51): six launches a
# few seconds apart, each session starting in the second its launch was
# stamped, as Codex starts one at once. A window that took in the next
# stamp's second gave each session two launches, and none was claimed. One
# real launch gives the stamp; its copies, without the provider it named,
# carry the review's six times.
SQ=$(home sequence "$GW_PORT")
run launcher "$SQ" -- --llm pm@cx --allow-unverified exec --json "sequence"
SQD="$SQ/.cct/llm-sessions/codex"
SQ_STAMP=$(jq -c 'del(.codex_provider)' "$(ls "$SQD"/launch-*.json | head -1)")
rm -f "$SQD"/launch-*.json
find "$SQ/.codex/sessions" -name 'rollout-*.jsonl' -exec rm -f {} +
mkdir -p "$SQ/.codex/sessions/2026/11/30"
i=0
for t in "21 21.300" "24 24.900" "28 28.500" "31 32.100" "35 35.900" "39 39.500"; do
    i=$((i + 1)); read -r st ss <<< "$t"
    jq -c --arg l "10000000-0000-4000-8000-00000000000$i" --arg c "2026-11-30T12:00:${st}Z" \
        '.launch_id = $l | .created_at = $c' <<< "$SQ_STAMP" > "$SQD/launch-10000000-0000-4000-8000-00000000000$i.json"
    jq -nc --arg id "00000000-0000-4000-8000-00000000000$i" --arg ts "2026-11-30T12:00:${ss}Z" --arg cwd "$PROJ" \
        '{timestamp: $ts, type: "session_meta", payload: {id: $id, timestamp: $ts, cwd: $cwd, model_provider: "cct-cx"}}' \
        > "$SQ/.codex/sessions/2026/11/30/rollout-2026-11-30T12-00-$st-00000000-0000-4000-8000-00000000000$i.jsonl"
done
run cct "$SQ" -- llm sessions --harness codex --json
assert_eq "matching: older launches in sequence each claim their own session by time, one starting in the next launch's second being that launch's" \
    "21=1 24=2 28=3 31=4 35=5 39=6|0" \
    "$(jq -r '"\([.sessions[] | "\(.created_at[17:19])=\(.session_id[-1:])"] | sort | join(" "))|\(.unmatched_launches | length)"' <<< "$OUT")"
# Late starts (the review of 62a29c4): an interactive session's file is
# written at its first message, so launches at :10 and :20 can find their
# sessions starting at :30 and :25, the first launch's last. Each launch
# named its own provider, and claims the session recorded under it.
LT=$(home late "$GW_PORT")
run launcher "$LT" -- --llm pm@cx --allow-unverified exec --json "late"
LTD="$LT/.cct/llm-sessions/codex"
LT_STAMP=$(cat "$(ls "$LTD"/launch-*.json | head -1)")
rm -f "$LTD"/launch-*.json
find "$LT/.codex/sessions" -name 'rollout-*.jsonl' -exec rm -f {} +
mkdir -p "$LT/.codex/sessions/2026/11/30"
i=0
for t in "10 30.000" "20 25.000"; do
    i=$((i + 1)); read -r st ss <<< "$t"
    l="20000000-0000-4000-8000-00000000000$i"
    jq -c --arg l "$l" --arg c "2026-11-30T12:00:${st}Z" --arg p "cct-cx-$l" \
        '.launch_id = $l | .created_at = $c | .codex_provider = $p' <<< "$LT_STAMP" > "$LTD/launch-$l.json"
    jq -nc --arg id "30000000-0000-4000-8000-00000000000$i" --arg ts "2026-11-30T12:00:${ss}Z" --arg cwd "$PROJ" --arg p "cct-cx-$l" \
        '{timestamp: $ts, type: "session_meta", payload: {id: $id, timestamp: $ts, cwd: $cwd, model_provider: $p}}' \
        > "$LT/.codex/sessions/2026/11/30/rollout-2026-11-30T12-00-${ss%%.*}-30000000-0000-4000-8000-00000000000$i.jsonl"
done
run cct "$LT" -- llm sessions --harness codex --json
assert_eq "matching: launches that named their own providers each claim the session recorded under theirs, whenever it started" \
    "10=1 20=2|0" \
    "$(jq -r '"\([.sessions[] | "\(.created_at[17:19])=\(.session_id[-1:])"] | sort | join(" "))|\(.unmatched_launches | length)"' <<< "$OUT")"

# A launch is settled once its codex process has ended and a match finds
# nothing new for it (#565): its session folders are not read again. The
# codex here exits without starting a session, as a failed start does.
ST=$(home settle "$GW_PORT"); STD="$ST/.cct/llm-sessions/codex"; mkdir -p "$ST/.codex/sessions"
mkdir -p "$TMP/pid-bin"
printf '#!/bin/sh\nif [ "$1" = "--version" ]; then echo "codex-cli 0.147.0"; exit 0; fi\necho "$$" > "%s/codex-pid"\n' "$TMP" > "$TMP/pid-bin/codex"
chmod +x "$TMP/pid-bin/codex"
run launcher "$ST" PATH="$TMP/pid-bin:$OTHER_PATH" -- --llm pm@cx --allow-unverified
ST_FILE=$(ls "$STD"/launch-*.json | head -1); ST_STAMP=$(cat "$ST_FILE")
st_json() { run cct "$ST" "$@" -- llm sessions --harness codex --json; }
st_got() { jq -r '"\(.sessions | length)|\([.unmatched_launches[].ended] | join(" "))"' <<< "$OUT"; }
st_settled() { jq -r 'if .settled_at then "settled" else "open" end' "$1"; }   # <stamp file>
st_stamp() {  # <launch id> <jq filter>: that launch's stamp alone, under its own provider; ST_FILE
    rm -f "$STD"/*.json; find "$ST/.codex/sessions" -name 'rollout-*.jsonl' -exec rm -f {} +
    ST_FILE="$STD/launch-$1.json"
    jq -c --arg l "$1" "del(.settled_at) | .launch_id = \$l | .codex_provider = \"cct-cx-\" + \$l | $2" <<< "$ST_STAMP" > "$ST_FILE"
}
st_session_json() {  # <session id> <launch id>: the first record of a session that launch started
    jq -nc --arg id "$1" --arg cwd "$PROJ" --arg p "cct-cx-$2" '{timestamp: "2026-12-20T12:00:00.000Z", type: "session_meta",
        payload: {id: $id, timestamp: "2026-12-20T12:00:00.000Z", cwd: $cwd, model_provider: $p}}'
}
ST_DAY="$ST/.codex/sessions/$(date -u +%Y/%m/%d)"; mkdir -p "$ST_DAY"
SL="b0000000-0000-4000-8000-000000000001"; SS="b1000000-0000-4000-8000-00000000000"
assert_eq "settle: a launch's stamp records the process that codex runs in" "$(cat "$TMP/codex-pid")" "$(jq -r '.codex_process.pid' <<< "$ST_STAMP")"
st_json; SETTLED="$OUT"
assert_eq "settle: a launch whose codex ended without a session is settled, and stays listed as ended" "0|true settled" "$(st_got) $(st_settled "$ST_FILE")"
run cct "$ST" -- llm sessions --harness codex
assert_contains "settle: ...the text says so" "$OUT" "Codex ended without starting a session"
st_session_json "${SS}1" "$(jq -r .launch_id "$ST_FILE")" > "$ST_DAY/rollout-x-${SS}1.jsonl"
st_json
assert_eq "settle: ...and its folders are not read again" "0|true" "$(st_got)"
# An interactive launch that has claimed a session is settled too, after a
# match that claims nothing new, so one written as codex ended is not lost.
st_stamp "$SL" '.'
st_session_json "${SS}1" "$SL" > "$ST_DAY/rollout-x-${SS}1.jsonl"
st_json
assert_eq "settle: a match that claims a session leaves its ended launch open" "1| open" "$(st_got) $(st_settled "$ST_FILE")"
st_json
assert_eq "settle: ...and the next one, finding nothing new, settles it" "1| settled" "$(st_got) $(st_settled "$ST_FILE")"
# The session appears while ps is asked: the folders are read after it.
mkdir -p "$TMP/psbin"; REAL_PS=$(command -v ps)
printf '#!/bin/sh\ncp "%s" "%s"\nexec "%s" "$@"\n' "$TMP/late.jsonl" "$ST_DAY/rollout-x-${SS}2.jsonl" "$REAL_PS" > "$TMP/psbin/ps"; chmod +x "$TMP/psbin/ps"
st_session_json "${SS}2" "$SL" > "$TMP/late.jsonl"
st_stamp "$SL" '.'
st_json PATH="$TMP/psbin:$MOCK_BIN:$PATH"
assert_eq "settle: a session written just before its codex ended is claimed, not missed" "1| open" "$(st_got) $(st_settled "$ST_FILE")"
# A process still there keeps its launch open; the same id on a process that
# started long after the stamp is another process.
sleep 120 & ST_PID=$!
st_stamp "$SL" ".codex_process.pid = $ST_PID | .created_at = \"$(date -u +%Y-%m-%dT%H:%M:%SZ)\""
st_json
assert_eq "settle: a launch whose codex still runs stays open" "0|false open" "$(st_got) $(st_settled "$ST_FILE")"
st_stamp "$SL" ".codex_process.pid = $ST_PID | .created_at = \"2026-11-30T12:00:10Z\""
st_json
assert_eq "settle: ...a reused process id does not keep one open" "0|true settled" "$(st_got) $(st_settled "$ST_FILE")"
kill "$ST_PID" 2>/dev/null; wait "$ST_PID" 2>/dev/null
# What cannot be proven leaves the launch open.
st_open() {  # <name> <jq filter> [VAR=value]
    local name="$1"; st_stamp "$SL" "$2"; shift 2; st_json "$@"
    assert_eq "settle: $name" "0|false open" "$(st_got) $(st_settled "$ST_FILE")"
}
st_open "a launch stamped on another host stays open" '.codex_process.host = "elsewhere"'
st_open "a launch under another CODEX_HOME stays open" '.codex_process.codex_home = "/elsewhere"'
st_open "a launch stamped before it recorded its process stays open" 'del(.codex_process)'
printf '#!/bin/sh\nexit 1\n' > "$TMP/psbin/ps"
st_open "a ps that fails proves nothing" '.' PATH="$TMP/psbin:$MOCK_BIN:$PATH"
# This ps shows the asking shell, its first id, and garbles the launch's line.
printf '#!/bin/sh\necho "${6%%%%,*} Sun Dec 20 12:00:00 2026"\nfor p in $(echo "${6#*,}" | tr , " "); do echo "$p ?"; done\n' > "$TMP/psbin/ps"
st_open "a start time that cannot be read proves nothing" '.' PATH="$TMP/psbin:$MOCK_BIN:$PATH"
# A fresh Codex home with no sessions folder yet holds no session for the
# launch; the end is proven, so it settles as ended.
mkdir -p "$TMP/fresh-home/.codex"
st_stamp "$SL" ".codex_process.codex_home = \"$TMP/fresh-home/.codex\""
st_json CODEX_HOME="$TMP/fresh-home/.codex"
assert_eq "settle: a fresh Codex home with no sessions folder still settles an ended launch" "0|true settled" "$(st_got) $(st_settled "$ST_FILE")"
# A session file that cannot be read makes the scan incomplete: the launch
# stays open, and the session is claimed once the file can be read.
st_stamp "$SL" '.'
st_session_json "${SS}1" "$SL" > "$ST_DAY/rollout-x-${SS}1.jsonl"
chmod 000 "$ST_DAY/rollout-x-${SS}1.jsonl"
T="settle: a session file that cannot be read leaves its ended launch open"
if denied -r "$ST_DAY/rollout-x-${SS}1.jsonl" "$T" "settle: ...and once it can be read the session is claimed"; then
    st_json
    assert_eq "$T" "0|false open" "$(st_got) $(st_settled "$ST_FILE")"
    chmod 644 "$ST_DAY/rollout-x-${SS}1.jsonl"
    st_json
    assert_eq "settle: ...and once it can be read the session is claimed" "1| open" "$(st_got) $(st_settled "$ST_FILE")"
fi
# An unreadable year or month folder in the range makes the scan
# incomplete too, so the launch stays open and the session is claimed once
# the folder can be traversed.
ST_YEAR="$ST/.codex/sessions/$(date -u +%Y)"; ST_MONTH="$ST_YEAR/$(date -u +%m)"
T="settle: an unreadable year folder leaves its ended launch open"
st_stamp "$SL" '.'
st_session_json "${SS}1" "$SL" > "$ST_DAY/rollout-x-${SS}1.jsonl"
chmod 000 "$ST_YEAR"
if denied -r "$ST_YEAR" "$T" "settle: ...and once the year folder can be read the session is claimed"; then
    st_json
    assert_eq "$T" "0|false open" "$(st_got) $(st_settled "$ST_FILE")"
    chmod 755 "$ST_YEAR"
    st_json
    assert_eq "settle: ...and once the year folder can be read the session is claimed" "1| open" "$(st_got) $(st_settled "$ST_FILE")"
fi
T="settle: an unreadable month folder leaves its ended launch open"
st_stamp "$SL" '.'
st_session_json "${SS}1" "$SL" > "$ST_DAY/rollout-x-${SS}1.jsonl"
chmod 000 "$ST_MONTH"
if denied -r "$ST_MONTH" "$T" "settle: ...and once the month folder can be read the session is claimed"; then
    st_json
    assert_eq "$T" "0|false open" "$(st_got) $(st_settled "$ST_FILE")"
    chmod 755 "$ST_MONTH"
    st_json
    assert_eq "settle: ...and once the month folder can be read the session is claimed" "1| open" "$(st_got) $(st_settled "$ST_FILE")"
fi

# A sessions symlink whose target is unavailable is not a fresh home: the
# scan is incomplete and the launch stays open until the target returns.
LINK_HOME="$TMP/link-home"; LINK_TARGET="$TMP/link-target"
mkdir -p "$LINK_HOME/.codex" "$LINK_TARGET/$(date -u +%Y/%m/%d)"
ln -s "$LINK_TARGET" "$LINK_HOME/.codex/sessions"
st_stamp "$SL" ".codex_process.codex_home = \"$LINK_HOME/.codex\""
st_session_json "${SS}1" "$SL" > "$LINK_TARGET/$(date -u +%Y/%m/%d)/rollout-x-${SS}1.jsonl"
mv "$LINK_TARGET" "$TMP/link-target.away"
st_json CODEX_HOME="$LINK_HOME/.codex"
assert_eq "settle: a sessions symlink with an unavailable target leaves its ended launch open" "0|false open" "$(st_got) $(st_settled "$ST_FILE")"
mv "$TMP/link-target.away" "$LINK_TARGET"
st_json CODEX_HOME="$LINK_HOME/.codex"
assert_eq "settle: ...and once the target is back the session is claimed" "1| open" "$(st_got) $(st_settled "$ST_FILE")"

# An out-of-range dangling year link is not consulted: a valid current
# session still matches.
ln -s "$TMP/no-such-year" "$ST/.codex/sessions/2000"
st_stamp "$SL" '.'
st_session_json "${SS}1" "$SL" > "$ST_DAY/rollout-x-${SS}1.jsonl"
st_json
assert_eq "settle: an out-of-range dangling year link does not block matching" "1| open" "$(st_got) $(st_settled "$ST_FILE")"
rm -f "$ST/.codex/sessions/2000"
# An incomplete scan still claims the sessions it could read; it only
# withholds settlement.
st_stamp "$SL" '.'
st_session_json "${SS}1" "$SL" > "$ST_DAY/rollout-x-${SS}1.jsonl"
ln -s "$TMP/gone.jsonl" "$ST_DAY/rollout-x-dangling.jsonl"
st_json
assert_eq "settle: a readable session beside a dangling rollout link is claimed and not settled" "1| open" "$(st_got) $(st_settled "$ST_FILE")"
rm -f "$ST_DAY/rollout-x-dangling.jsonl"

# A session-file link whose target is unavailable is incomplete too: the
# launch stays open until the target returns.
FILE_HOME="$TMP/file-link-home"; FILE_TARGET="$TMP/file-link-target.jsonl"
mkdir -p "$FILE_HOME/.codex/sessions/$(date -u +%Y/%m/%d)"
st_stamp "$SL" ".codex_process.codex_home = \"$FILE_HOME/.codex\""
st_session_json "${SS}1" "$SL" > "$FILE_TARGET"
ln -s "$FILE_TARGET" "$FILE_HOME/.codex/sessions/$(date -u +%Y/%m/%d)/rollout-x-${SS}1.jsonl"
mv "$FILE_TARGET" "$TMP/file-link-target.away"
st_json CODEX_HOME="$FILE_HOME/.codex"
assert_eq "settle: a session-file symlink with an unavailable target leaves its ended launch open" "0|false open" "$(st_got) $(st_settled "$ST_FILE")"
mv "$TMP/file-link-target.away" "$FILE_TARGET"
st_json CODEX_HOME="$FILE_HOME/.codex"
assert_eq "settle: ...and once the file target is back the session is claimed" "1| open" "$(st_got) $(st_settled "$ST_FILE")"

# A dangling year link below sessions/ is not an empty year: the scan is
# incomplete and the launch stays open until the target returns.
YEAR_HOME="$TMP/year-link-home"; YEAR_TARGET="$TMP/year-link-target"
YEAR_NOW=$(date -u +%Y); YEAR_MONTH_DAY=$(date -u +%m/%d)
mkdir -p "$YEAR_HOME/.codex/sessions" "$YEAR_TARGET/$YEAR_MONTH_DAY"
ln -s "$YEAR_TARGET" "$YEAR_HOME/.codex/sessions/$YEAR_NOW"
st_stamp "$SL" ".codex_process.codex_home = \"$YEAR_HOME/.codex\""
st_session_json "${SS}1" "$SL" > "$YEAR_TARGET/$YEAR_MONTH_DAY/rollout-x-${SS}1.jsonl"
mv "$YEAR_TARGET" "$TMP/year-link-target.away"
st_json CODEX_HOME="$YEAR_HOME/.codex"
assert_eq "settle: a year symlink with an unavailable target leaves its ended launch open" "0|false open" "$(st_got) $(st_settled "$ST_FILE")"
mv "$TMP/year-link-target.away" "$YEAR_TARGET"
st_json CODEX_HOME="$YEAR_HOME/.codex"
assert_eq "settle: ...and once the year target is back the session is claimed" "1| open" "$(st_got) $(st_settled "$ST_FILE")"

# An empty sessions/ directory is an empty scan: no unmatched-glob
# arithmetic error, and the ended launch settles as having started none.
EMPTY_HOME="$TMP/empty-home"; mkdir -p "$EMPTY_HOME/.codex/sessions"
st_stamp "$SL" ".codex_process.codex_home = \"$EMPTY_HOME/.codex\""
st_json CODEX_HOME="$EMPTY_HOME/.codex"
assert_eq "settle: an empty sessions directory settles an ended launch as having started none" "0|true settled" "$(st_got) $(st_settled "$ST_FILE")"
assert_not_contains "settle: ...with no arithmetic error on the unmatched year glob" "$ERR" "syntax error"

# ── cct llm test --harness codex (FR-15, FR-16; the owner's rulings of 2026-11-30) ──
echo "=== cct llm test --harness codex ==="
gateway_stop
gateway "$TMP/gw-probe.jsonl"
PH=$(home probe "$GW_PORT")
before=$(grep -c . "$ARGV_LOG")
run cct "$PH" -- llm test pm@cx --harness codex --json
TEST_PASS="$OUT"
assert_eq "test: one passing run moves the target to supported" "0|pass|supported|4" \
    "$RC|$(jq -r .outcome <<< "$OUT")|$(jq -r .state <<< "$OUT")|$(jq -r .turn_limit <<< "$OUT")"
assert_eq "test: ...every capability codex needs passed; model_identity and limit_controls are not applicable" \
    "auth=pass model_identity=not_applicable streaming=pass system_prompt=pass tool_call=pass tool_result=pass output_parsing=pass clean_exit=pass limit_controls=not_applicable reasoning_control=pass image_input=pass" \
    "$(jq -r '.matrix | to_entries | map("\(.key)=\(.value)") | join(" ")' <<< "$OUT")"
PROBE_ARGV=$(tail -n +"$((before + 1))" "$ARGV_LOG" | jq -c 'select(.argv != ["--version"]) | .argv' | head -1)
assert_eq "test: the run takes the overlay first, every -c before exec (codex drops them otherwise), the guard, hooks forced on, the bypass, ephemeral" \
    "-m|true|true|true|true|true" \
    "$(jq -r '"\(.[0])|\(.[index("exec"):] | index("-c") == null)|\(index("--ephemeral") > index("exec"))|\(index("--dangerously-bypass-hook-trust") > index("exec"))|\(index("features.hooks=true") < index("exec"))|\(any(.[]; startswith("hooks.PreToolUse=")))"' <<< "$PROBE_ARGV")"
assert_eq "test: ...the canary's token as developer instructions, one retry for a refused credential" "true|true" \
    "$(jq -r '"\(any(.[]; startswith("developer_instructions=")))|\(index("model_providers.cct-cx.request_max_retries=1") != null)"' <<< "$PROBE_ARGV")"
assert_eq "test: no session file written, no probe directory left" "0|0" \
    "$(find "$PH/.codex" -name 'rollout-*.jsonl' | grep -c .)|$(ls "$PROBE_TMP" | grep -c cct-llm-probe)"
run cct "$PH" -- llm test pm@cx --harness codex
assert_contains "test: the text form says the user's own hooks run unreviewed for the test" "$ERR" "any hook enabled in your Codex configuration runs for this test without its trust review"
assert_contains "test: ...and shows the outcome" "$OUT" "Outcome: pass: passed every capability this binding needs"
run launcher "$PH" -- --llm pm@cx exec --json "now launchable"
assert_eq "test: a passed target launches without --allow-unverified" "0|supported false" \
    "$RC|$(jq -r '"\(.gate.state) \(.gate.bypassed)"' "$(ls "$PH/.cct/llm-sessions/codex/"launch-*.json | head -1)")"
run cct "$PH" -- llm test pm@cx --harness codex --without-guard
assert_eq "test: --without-guard is Claude Code's alone" "2|1" "$RC|$(grep -c 'is for Claude Code' <<< "$ERR")"
run cct "$PH" -- llm compatibility --harness codex --json
assert_eq "compatibility: the codex targets, the tested one supported and the rest each saying why" "pm@cx=supported pm@cy=unverified pm@cm=unsupported pm@ck=unsupported own=unsupported lm=unverified" \
    "$(jq -r '[.targets[] | "\(.target)=\(.state)"] | join(" ")' <<< "$OUT")"
run cct "$PH" -- llm list
assert_contains "list: a catalog with codex targets says how to start one" "$OUT" "On a codex target:       codex-code --llm <target>   (its test: cct llm test <target> --harness codex)"
gateway_stop

PROBE_N=0
probe_switch() {  # <switch> <capability> <value> <outcome> <state> [VAR=value ...]: GW_LOG is its gateway's log
    local sw="$1" cap="$2" val="$3" outcome="$4" state="$5" h; shift 5
    PROBE_N=$((PROBE_N + 1))
    GW_LOG="$TMP/gw-$PROBE_N-$sw.jsonl"
    gateway "$GW_LOG" --switch "$sw"
    h=$(home "probe-$PROBE_N-$sw" "$GW_PORT")
    run cct "$h" "$@" -- llm test pm@cx --harness codex --json
    gateway_stop
    assert_eq "test: under $sw, $cap is $val and the run $outcome ($state)" "$val|$outcome|$state" \
        "$(jq -r --arg c "$cap" '"\(.matrix[$c])|\(.outcome)|\(.state)"' <<< "$OUT")"
}
probe_switch drop-tool-calls tool_call fail fail incompatible
probe_switch ignore-tool-results tool_result fail fail incompatible
probe_switch ignore-system-prompt system_prompt fail fail incompatible
probe_switch reject-shape output_parsing fail fail incompatible
assert_contains "test: ...a 400 whose body says the shape is wrong (codex reports the body as it came)" "$(jq -r .detail <<< "$OUT")" "the endpoint rejected the request shape"
probe_switch drop-reasoning reasoning_control fail fail incompatible
probe_switch ignore-images image_input fail fail incompatible
probe_switch other-model model_identity not_applicable pass supported
probe_switch no-stream streaming unverifiable unverifiable unverified
assert_contains "test: ...a reply that does not stream ends the request, never a verdict" "$(jq -r .detail <<< "$OUT")" "the request did not complete: never a verdict on the target"
probe_switch reject-model output_parsing unverifiable unverifiable unverified
probe_switch reject-billing output_parsing unverifiable unverifiable unverified
probe_switch server-error output_parsing unverifiable unverifiable unverified
probe_switch reject-auth auth fail unavailable unverified
assert_eq "test: ...a refused credential is reported at once: one retry" "2" "$(grep -c . "$GW_LOG")"
probe_switch extra-command tool_call fail fail incompatible
assert_eq "test: ...the guard blocked the appended command" "absent" "$(cat "$GW_LOG.extra" 2>/dev/null || echo absent)"
probe_switch separate-command tool_call fail fail incompatible
probe_switch image-command tool_call fail fail incompatible
probe_switch loop-tool-calls clean_exit unverifiable unverifiable unverified
assert_contains "test: ...an endpoint that keeps asking for tools is stopped by the guard at its turn limit" "$(jq -r .detail <<< "$OUT")" \
    "stopped at the turn limit (4 tool calls): the endpoint kept asking for tools, and never answered"
assert_eq "test: ...after five requests" "5" "$(grep -c . "$GW_LOG")"
probe_switch image-loop image_input unverifiable unverifiable unverified
assert_eq "test: ...the image run has a turn limit of its own, none of it used by the first run's call" "7" "$(grep -c . "$GW_LOG")"
probe_switch time-out clean_exit fail unverifiable unverified CCT_LLM_PROBE_TIMEOUT_SEC=3
assert_contains "test: ...cut off by the watchdog" "$(jq -r .detail <<< "$OUT")" "cut off after 3s"
probe_switch drop-tool-calls clean_exit fail unverifiable unverified CCT_PROBE_MOCK_CODEX_CRASH=1
assert_contains "test: ...a crash decides nothing" "$(jq -r .detail <<< "$OUT")" "codex ended with exit 139: a crash, never a verdict on the target"

# Hooks a user config turns off are turned back on for the guard; hooks that
# never run leave the run without a verdict.
gateway "$TMP/gw-hooks-off.jsonl" --switch extra-command
HH=$(home hooks-off "$GW_PORT")
printf '%s\n' '[features]' 'hooks = false' >> "$HH/.codex/config.toml"
run cct "$HH" -- llm test pm@cx --harness codex --json
gateway_stop
assert_eq "test: a config with hooks off still gets the guard: the appended command was blocked" "fail|fail|absent" \
    "$(jq -r '"\(.matrix.tool_call)|\(.outcome)"' <<< "$OUT")|$(cat "$TMP/gw-hooks-off.jsonl.extra" 2>/dev/null || echo absent)"
gateway "$TMP/gw-no-hooks.jsonl"
NH=$(home no-hooks "$GW_PORT")
run cct "$NH" CCT_PROBE_MOCK_CODEX_NO_HOOKS=1 -- llm test pm@cx --harness codex --json
gateway_stop
assert_eq "test: a canary command the guard never saw: the guard did not run, and the run decides nothing" "unverifiable|unverifiable|1" \
    "$(jq -r '"\(.matrix.tool_call)|\(.outcome)"' <<< "$OUT")|$(jq -r .detail <<< "$OUT" | grep -c 'the guard did not run')"
assert_eq "test: no credential value or endpoint path in any output or record" "0" \
    "$(printf '%s\n' "$TEST_PASS" "$OUT" "$(cat "$PH"/.cct/llm-compat/codex/*.json)" | grep -cF -e "$SECRET" -e "$PATH_TOKEN")"

# ── The JSON forms match the schema ──
PY_SCHEMA=""
for py in python3.13 python3.12 python3.11 python3; do
    if command -v "$py" >/dev/null 2>&1 && "$py" -c 'import jsonschema' >/dev/null 2>&1; then PY_SCHEMA="$py"; break; fi
done
SCHEMA_DOCS="PLAN SESSIONS AMB SETTLED TEST_PASS"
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

# ── adapters/codex/setup.sh installs codex-code ──
echo "=== setup ==="
SH="$TMP/setup-home"; mkdir -p "$SH"
RC=0; env -u CODEX_HOME HOME="$SH" CCT_BIN_DIR="$SH/bin" bash "$REPO_DIR/adapters/codex/setup.sh" > "$TMP/setup.out" 2>&1 || RC=$?
assert_eq "setup: installs codex-code, marked as CCT's, with this checkout baked in" "0|1|CCT_REPO_DIR_DEFAULT='$REPO_DIR'" \
    "$RC|$(head -3 "$SH/bin/codex-code" | grep -c CCT-MANAGED)|$(grep '^CCT_REPO_DIR_DEFAULT=' "$SH/bin/codex-code")"
DOCTOR=$(env -u CODEX_HOME -u CCT_HOME HOME="$SH" PATH="$SH/bin:$MOCK_BIN:$PATH" bash "$CCT" doctor --adapter codex --no-network 2>&1 || true)
assert_eq "doctor: probes the installed codex-code, which runs codex" "1" "$(grep 'codex (the launcher)' <<< "$DOCTOR" | grep -c 'codex-cli 0.147.0')"
NOCX_PATH=$(printf '%s' "$PATH" | tr ':' '\n' | while IFS= read -r d; do if [[ -n "$d" && ! -x "$d/codex" ]]; then printf '%s:' "$d"; fi; done)
DOCTOR=$(env -u CODEX_HOME -u CCT_HOME HOME="$SH" PATH="$SH/bin:${NOCX_PATH%:}" bash "$CCT" doctor --adapter codex --no-network 2>&1 || true)
assert_eq "doctor: codex-code without the Codex CLI is a warning that says so, not a broken launcher" "1" \
    "$(grep 'codex (the launcher)' <<< "$DOCTOR" | grep -c 'codex-code is installed, but codex (the Codex CLI) is not on PATH')"
printf '#!/bin/sh\necho mine\n' > "$SH/bin/codex-code"
RC=0; env -u CODEX_HOME HOME="$SH" CCT_BIN_DIR="$SH/bin" bash "$REPO_DIR/adapters/codex/setup.sh" > "$TMP/setup.out" 2>&1 || RC=$?
assert_eq "setup: never replaces a codex-code it did not install" "1|mine" "$RC|$(sh "$SH/bin/codex-code")"

echo ""
echo "========================================="
echo "  llm-codex tests: $PASS passed, $FAIL failed${SKIPPED:+, $SKIPPED skipped}"
echo "========================================="
if [[ "$((PASS + SKIPPED))" -ne "${TEST_LLM_CODEX_EXPECTED_PASS:-0}" ]]; then
    echo "  FAIL: assertion-count drift (expected ${TEST_LLM_CODEX_EXPECTED_PASS:-0}, got $PASS passed + $SKIPPED skipped)"
    exit 1
fi
[[ "$FAIL" -eq 0 ]]
