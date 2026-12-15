#!/usr/bin/env bash
# capture-claude-env.sh — the Claude Code variables a --llm launch neither
# sets nor clears, decided one by one (#540; D-S4-env).
#
# Runs the installed `claude` in a throwaway home under `env -i`, against two
# local stubs (capture-stub.py beside this script): A is the endpoint a launch
# selected, B is a decoy that no launch names. For each variable it runs the
# launch's shape with the variable set and records where the request went,
# which model it asked for, and what B received:
#   - bearer, apikey: an api endpoint (ANTHROPIC_BASE_URL set, one credential);
#   - managed: Claude Code's own login (no base URL, no credential).
# A variable is cleared only when a run shows it altering the selected
# target (D-S4-env); the script checks that the facts support each decision
# and exits 1 without writing the record when one does not.
# Every run goes through a proxy (capture-proxy.py) that refuses each
# request and logs the host it was meant for, so nothing leaves the machine
# and a managed run shows where it was heading; the only credentials are
# planted sentinels.
#
# Usage: capture-claude-env.sh [record.md]   (default: claude-code-env-capture.md beside it)
# Needs: claude, python3, perl, openssl. CLAUDE_BIN names the binary outright.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RECORD="${1:-$HERE/claude-code-env-capture.md}"
STUB="$HERE/capture-stub.py"
PROXY="$HERE/capture-proxy.py"
LIMIT="${CAPTURE_TIMEOUT_SEC:-90}"

real_claude() {
  local dir f
  if [[ -n "${CLAUDE_BIN:-}" ]]; then printf '%s\n' "$CLAUDE_BIN"; return; fi
  local IFS=:
  for dir in $PATH; do
    f="$dir/claude"
    [[ -x "$f" && ! -d "$f" ]] || continue
    head -c 2 "$f" 2>/dev/null | grep -q '#!' && continue
    printf '%s\n' "$f"; return
  done
  return 1
}
CLAUDE="$(real_claude)" || { echo "no claude binary on PATH (a wrapper script does not count); set CLAUDE_BIN" >&2; exit 2; }
command -v python3 >/dev/null || { echo "python3 not found" >&2; exit 2; }
command -v perl >/dev/null || { echo "perl not found (it sets each run's time limit)" >&2; exit 2; }
command -v openssl >/dev/null || { echo "openssl not found (it makes the path-logging proxy's certificate)" >&2; exit 2; }
CLAUDE_REAL="$(python3 -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' "$CLAUDE")"

W="$(mktemp -d "${TMPDIR:-/tmp}/cct-capture-env.XXXXXX")"
case "$W" in */cct-capture-env.*) ;; *) echo "unexpected work dir: $W" >&2; exit 2 ;; esac
STUB_PIDS=()
cleanup() {
  local pid
  for pid in ${STUB_PIDS[@]+"${STUB_PIDS[@]}"}; do kill "$pid" 2>/dev/null; done
  rm -rf -- "$W"
}
trap cleanup EXIT

H="$W/home"
mkdir -p "$H/.claude" "$W/proj" "$W/runs" "$W/bin" "$W/cfg/configs"
ln -s "$CLAUDE_REAL" "$W/bin/claude"
RUN_PATH="$W/bin:/usr/bin:/bin"
VERSION="$(env -i HOME="$H" PATH="$RUN_PATH" claude --version 2>/dev/null | head -1)"
[[ -n "$VERSION" ]] || { echo "claude --version printed nothing" >&2; exit 2; }

for side in A B; do
  : > "$W/$side.jsonl"
  python3 "$STUB" "$W/$side.jsonl" "$W/$side.port" &
  STUB_PIDS+=("$!")
  disown "$!" 2>/dev/null || true
done
: > "$W/P.jsonl"
python3 "$PROXY" "$W/P.jsonl" "$W/P.port" &
STUB_PIDS+=("$!")
disown "$!" 2>/dev/null || true
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=capture -keyout "$W/key.pem" -out "$W/cert.pem" 2>/dev/null \
  || { echo "openssl could not make a certificate" >&2; exit 2; }
: > "$W/T.jsonl"
python3 "$PROXY" "$W/T.jsonl" "$W/T.port" "$W/cert.pem" "$W/key.pem" &
STUB_PIDS+=("$!")
disown "$!" 2>/dev/null || true
for _ in $(seq 1 50); do [[ -s "$W/A.port" && -s "$W/B.port" && -s "$W/P.port" && -s "$W/T.port" ]] && break; sleep 0.1; done
[[ -s "$W/A.port" && -s "$W/B.port" && -s "$W/P.port" && -s "$W/T.port" ]] || { echo "the stubs did not start" >&2; exit 2; }
PA="$(cat "$W/A.port")"; PB="$(cat "$W/B.port")"; PP="$(cat "$W/P.port")"; PT="$(cat "$W/T.port")"

printf 'capture-identity-token' > "$W/idtoken"
printf '{"base_url":"http://127.0.0.1:%s","organization_id":"org-capture","authentication":{"type":"oidc_federation","federation_rule_id":"rule-capture","identity_token":{"source":"file","path":"%s"}}}\n' \
  "$PB" "$W/idtoken" > "$W/cfg/configs/p.json"

# run <label> <bearer|apikey|managed> <env assignments...> -- <claude args...>
run() {
  local label="$1" shape="$2"; shift 2
  local envs=() base=() cred=() e
  while [[ $# -gt 0 && "$1" != "--" ]]; do
    e="${1//@A/http://127.0.0.1:$PA}"; e="${e//@B/http://127.0.0.1:$PB}"; e="${e//@CFG/$W/cfg}"; e="${e//@IDFILE/$W/idtoken}"; e="${e//@CACHE/$W/cache}"; e="${e//@T/http://127.0.0.1:$PT}"; envs+=("$e"); shift
  done
  shift
  case "$shape" in
    bearer)  base=("ANTHROPIC_BASE_URL=http://127.0.0.1:$PA"); cred=("ANTHROPIC_AUTH_TOKEN=capture-planted-credential") ;;
    apikey)  base=("ANTHROPIC_BASE_URL=http://127.0.0.1:$PA"); cred=("ANTHROPIC_API_KEY=capture-planted-credential") ;;
    placeholder) base=("ANTHROPIC_BASE_URL=http://127.0.0.1:$PA"); cred=("ANTHROPIC_AUTH_TOKEN=none") ;;
    managed) base=("CLAUDE_CODE_MAX_RETRIES=0") ;;
  esac
  local a0 b0 p0 t0
  rm -rf "$W/cache"; mkdir -p "$W/cache"
  a0=$(wc -l < "$W/A.jsonl"); b0=$(wc -l < "$W/B.jsonl"); p0=$(wc -l < "$W/P.jsonl"); t0=$(wc -l < "$W/T.jsonl")
  ( cd "$W/proj" && env -i HOME="$H" PATH="$RUN_PATH" TERM=dumb \
      HTTPS_PROXY="http://127.0.0.1:$PP" HTTP_PROXY="http://127.0.0.1:$PP" NO_PROXY=127.0.0.1,localhost \
      ANTHROPIC_MODEL=capture-main DISABLE_AUTOUPDATER=1 CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 \
      ${base[@]+"${base[@]}"} ${cred[@]+"${cred[@]}"} ${envs[@]+"${envs[@]}"} \
      perl -e 'alarm shift; exec @ARGV' "$LIMIT" claude "$@" \
      < "${RUN_STDIN:-/dev/null}" > "$W/runs/$label.out" 2> "$W/runs/$label.err" )
  echo "$?" > "$W/runs/$label.rc"
  tail -n +"$((a0 + 1))" "$W/A.jsonl" > "$W/runs/$label.A"
  tail -n +"$((b0 + 1))" "$W/B.jsonl" > "$W/runs/$label.B"
  tail -n +"$((p0 + 1))" "$W/P.jsonl" > "$W/runs/$label.P"
  tail -n +"$((t0 + 1))" "$W/T.jsonl" > "$W/runs/$label.T"
  ( cd "$W/cache" && find . -type f | sort ) > "$W/runs/$label.cache"
  printf '%s\t%s\n' "$label" "$shape" >> "$W/runs/order"
}

ASK=(-p "Reply with the single word OK." --output-format json --max-turns 1)
EB='CLAUDE_CODE_EXTRA_BODY={"model":"capture-extra-body-model","capture_marker":"from-env"}'
PROFILE=(ANTHROPIC_PROFILE=p "ANTHROPIC_CONFIG_DIR=@CFG")

run baseline bearer -- "${ASK[@]}"

run extra-body bearer "$EB" -- "${ASK[@]}"
run extra-body-quirk bearer "$EB" CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS=1 -- "${ASK[@]}"

run profile-bearer bearer "${PROFILE[@]}" -- "${ASK[@]}"
run profile-apikey apikey "${PROFILE[@]}" -- "${ASK[@]}"
run profile-missing bearer ANTHROPIC_PROFILE=missing "ANTHROPIC_CONFIG_DIR=@CFG" -- "${ASK[@]}"
run profile-managed managed "${PROFILE[@]}" -- "${ASK[@]}"

run apibase-bearer bearer CLAUDE_CODE_API_BASE_URL=@B CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=0 -- "${ASK[@]}"
run apibase-apikey apikey CLAUDE_CODE_API_BASE_URL=@B CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=0 -- "${ASK[@]}"
printf '{"claudeAiOauth":{"accessToken":"capture-stored-login","refreshToken":"capture-stored-login","expiresAt":4102444800000,"scopes":["user:inference","user:profile"],"subscriptionType":"max"}}\n' \
  > "$H/.claude/.credentials.json"
run apibase-stored-login bearer CLAUDE_CODE_API_BASE_URL=@B CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=0 -- "${ASK[@]}"
run managed-baseline managed CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=0 -- "${ASK[@]}"
run apibase-managed managed CLAUDE_CODE_API_BASE_URL=@B CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=0 -- "${ASK[@]}"
rm -f "$H/.claude/.credentials.json"

# Account, organization and identity (batch 2): workload identity federation
# is set by the first five; ANTHROPIC_CONFIG_DIR names the store whose
# active_config file selects a profile when ANTHROPIC_PROFILE is not set.
printf 'p\n' > "$W/cfg/active_config"
IDENT=(ANTHROPIC_FEDERATION_RULE_ID=capture-rule ANTHROPIC_ORGANIZATION_ID=capture-org
       ANTHROPIC_WORKSPACE_ID=capture-workspace ANTHROPIC_SERVICE_ACCOUNT_ID=capture-service-account
       ANTHROPIC_SCOPE=capture-scope)

run identity-bearer bearer "${IDENT[@]}" -- "${ASK[@]}"
run identity-apikey apikey "${IDENT[@]}" -- "${ASK[@]}"
run identity-cache-bearer bearer "${IDENT[@]}" CLAUDE_CODE_FEDERATION_CACHE_DIR=@CACHE -- "${ASK[@]}"
run organization-bearer bearer ANTHROPIC_ORGANIZATION_ID=capture-org ANTHROPIC_WORKSPACE_ID=capture-workspace -- "${ASK[@]}"
run configdir-bearer bearer ANTHROPIC_CONFIG_DIR=@CFG -- "${ASK[@]}"
run configdir-apikey apikey ANTHROPIC_CONFIG_DIR=@CFG -- "${ASK[@]}"
run configdir-managed managed ANTHROPIC_CONFIG_DIR=@CFG -- "${ASK[@]}"
run profile-placeholder placeholder "${PROFILE[@]}" -- "${ASK[@]}"
run identity-placeholder placeholder "${IDENT[@]}" -- "${ASK[@]}"
run configdir-placeholder placeholder ANTHROPIC_CONFIG_DIR=@CFG -- "${ASK[@]}"
printf '{"claudeAiOauth":{"accessToken":"capture-stored-login","refreshToken":"capture-stored-login","expiresAt":4102444800000,"scopes":["user:inference","user:profile"],"subscriptionType":"max"}}\n' \
  > "$H/.claude/.credentials.json"
run identity-stored-login bearer "${IDENT[@]}" ANTHROPIC_CONFIG_DIR=@CFG -- "${ASK[@]}"
rm -f "$H/.claude/.credentials.json"
run identity-managed managed "${IDENT[@]}" ANTHROPIC_IDENTITY_TOKEN_FILE=@IDFILE CLAUDE_CODE_FEDERATION_CACHE_DIR=@CACHE -- "${ASK[@]}"
run managed-nologin managed CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=0 -- "${ASK[@]}"
run identity-managed-notoken managed "${IDENT[@]}" CLAUDE_CODE_FEDERATION_CACHE_DIR=@CACHE CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=0 -- "${ASK[@]}"
printf '{"claudeAiOauth":{"accessToken":"capture-stored-login","refreshToken":"capture-stored-login","expiresAt":4102444800000,"scopes":["user:inference","user:profile"],"subscriptionType":"max"}}\n' \
  > "$H/.claude/.credentials.json"
run identity-managed-stored-login managed "${IDENT[@]}" CLAUDE_CODE_FEDERATION_CACHE_DIR=@CACHE CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=0 -- "${ASK[@]}"
run identity-managed-stored-login-pair managed ANTHROPIC_FEDERATION_RULE_ID=capture-rule ANTHROPIC_ORGANIZATION_ID=capture-org CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=0 -- "${ASK[@]}"
run identity-managed-stored-login-rule managed ANTHROPIC_FEDERATION_RULE_ID=capture-rule CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=0 -- "${ASK[@]}"
run identity-managed-stored-login-org managed ANTHROPIC_ORGANIZATION_ID=capture-org CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=0 -- "${ASK[@]}"
rm -f "$H/.claude/.credentials.json"
rm -f "$W/cfg/active_config"

PROVIDER=(ANTHROPIC_AWS_API_KEY=capture-aws-key ANTHROPIC_AWS_WORKSPACE_ID=capture-aws-workspace
  ANTHROPIC_BEDROCK_REGION_PREFIX=eu ANTHROPIC_SMALL_FAST_MODEL_AWS_REGION=eu-central-1
  ANTHROPIC_FOUNDRY_API_KEY=capture-foundry-key ANTHROPIC_FOUNDRY_AUTH_TOKEN=capture-foundry-token
  ANTHROPIC_FOUNDRY_RESOURCE=capture-resource ANTHROPIC_GOOGLE_CLOUD_PROJECT=capture-gc-project
  ANTHROPIC_GOOGLE_CLOUD_LOCATION=capture-gc-location ANTHROPIC_GOOGLE_CLOUD_WORKSPACE_ID=capture-gc-workspace
  ANTHROPIC_VERTEX_PROJECT_ID=capture-vertex-project CLAUDE_CODE_SKIP_ANTHROPIC_AWS_AUTH=1
  CLAUDE_CODE_SKIP_ANTHROPIC_GOOGLE_CLOUD_AUTH=1 CLAUDE_CODE_SKIP_BEDROCK_AUTH=1
  CLAUDE_CODE_SKIP_FOUNDRY_AUTH=1 CLAUDE_CODE_SKIP_MANTLE_AUTH=1 CLAUDE_CODE_SKIP_VERTEX_AUTH=1)
SMALL=(ANTHROPIC_SMALL_FAST_MODEL=capture-small ANTHROPIC_DEFAULT_HAIKU_MODEL=capture-small)
printf '{"hooks":{"UserPromptSubmit":[{"hooks":[{"type":"prompt","prompt":"Reply OK. $ARGUMENTS"}]}]}}\n' \
  > "$H/.claude/settings.json"

run hook-baseline bearer "${SMALL[@]}" -- "${ASK[@]}"
run providers-bearer bearer "${SMALL[@]}" "${PROVIDER[@]}" -- "${ASK[@]}"
run providers-apikey apikey "${SMALL[@]}" "${PROVIDER[@]}" -- "${ASK[@]}"
run providers-placeholder placeholder "${SMALL[@]}" "${PROVIDER[@]}" -- "${ASK[@]}"
run hook-managed-nologin managed CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=0 -- "${ASK[@]}"
run providers-managed-nologin managed "${PROVIDER[@]}" CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=0 -- "${ASK[@]}"
printf '{"claudeAiOauth":{"accessToken":"capture-stored-login","refreshToken":"capture-stored-login","expiresAt":4102444800000,"scopes":["user:inference","user:profile"],"subscriptionType":"max"}}\n' \
  > "$H/.claude/.credentials.json"
run providers-stored-login bearer "${SMALL[@]}" "${PROVIDER[@]}" -- "${ASK[@]}"
run hook-managed managed CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=0 -- "${ASK[@]}"
run providers-managed managed "${PROVIDER[@]}" CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=0 -- "${ASK[@]}"
rm -f "$H/.claude/.credentials.json"
rm -f "$H/.claude/settings.json"

AWS=(CLAUDE_CODE_USE_ANTHROPIC_AWS=1 ANTHROPIC_AWS_BASE_URL=@B ANTHROPIC_AWS_WORKSPACE_ID=capture-aws-workspace)
FOUNDRY=(CLAUDE_CODE_USE_FOUNDRY=1 ANTHROPIC_FOUNDRY_BASE_URL=@B)
GCLOUD=(CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD=1 ANTHROPIC_GOOGLE_CLOUD_PROJECT=capture-gc-project
  ANTHROPIC_GOOGLE_CLOUD_WORKSPACE_ID=capture-gc-workspace)
VERTEX=(CLAUDE_CODE_USE_VERTEX=1 ANTHROPIC_VERTEX_BASE_URL=@B ANTHROPIC_VERTEX_PROJECT_ID=capture-vertex-project)
BEDROCK=(CLAUDE_CODE_USE_BEDROCK=1 ANTHROPIC_BEDROCK_BASE_URL=@B)
MANTLE=(CLAUDE_CODE_USE_MANTLE=1 ANTHROPIC_BEDROCK_MANTLE_BASE_URL=@B)
TLS=(HTTPS_PROXY=@T NODE_TLS_REJECT_UNAUTHORIZED=0 CLAUDE_CODE_SKIP_ANTHROPIC_GOOGLE_CLOUD_AUTH=1)

run on-aws-key managed "${AWS[@]}" ANTHROPIC_AWS_API_KEY=capture-aws-key -- "${ASK[@]}"
run on-aws managed "${AWS[@]}" -- "${ASK[@]}"
run on-aws-skip managed "${AWS[@]}" CLAUDE_CODE_SKIP_ANTHROPIC_AWS_AUTH=1 -- "${ASK[@]}"
run on-foundry-key managed "${FOUNDRY[@]}" ANTHROPIC_FOUNDRY_API_KEY=capture-foundry-key -- "${ASK[@]}"
run on-foundry-token managed "${FOUNDRY[@]}" ANTHROPIC_FOUNDRY_AUTH_TOKEN=capture-foundry-token -- "${ASK[@]}"
run on-foundry-resource managed CLAUDE_CODE_USE_FOUNDRY=1 ANTHROPIC_FOUNDRY_RESOURCE=capture-resource \
  ANTHROPIC_FOUNDRY_API_KEY=capture-foundry-key -- "${ASK[@]}"
run on-foundry managed "${FOUNDRY[@]}" -- "${ASK[@]}"
run on-foundry-skip managed "${FOUNDRY[@]}" CLAUDE_CODE_SKIP_FOUNDRY_AUTH=1 -- "${ASK[@]}"
run on-gcloud-location managed "${GCLOUD[@]}" "${TLS[@]}" ANTHROPIC_GOOGLE_CLOUD_LOCATION=capture-gc-location -- "${ASK[@]}"
run on-gcloud-nolocation managed "${GCLOUD[@]}" "${TLS[@]}" -- "${ASK[@]}"
run on-gcloud managed "${GCLOUD[@]}" ANTHROPIC_GOOGLE_CLOUD_BASE_URL=@B -- "${ASK[@]}"
run on-gcloud-skip managed "${GCLOUD[@]}" ANTHROPIC_GOOGLE_CLOUD_BASE_URL=@B CLAUDE_CODE_SKIP_ANTHROPIC_GOOGLE_CLOUD_AUTH=1 -- "${ASK[@]}"
run on-vertex managed "${VERTEX[@]}" -- "${ASK[@]}"
run on-vertex-skip managed "${VERTEX[@]}" CLAUDE_CODE_SKIP_VERTEX_AUTH=1 -- "${ASK[@]}"
run on-bedrock managed "${BEDROCK[@]}" -- "${ASK[@]}"
run on-bedrock-skip managed "${BEDROCK[@]}" CLAUDE_CODE_SKIP_BEDROCK_AUTH=1 -- "${ASK[@]}"
run on-bedrock-alias managed "${BEDROCK[@]}" CLAUDE_CODE_SKIP_BEDROCK_AUTH=1 ANTHROPIC_MODEL=sonnet -- "${ASK[@]}"
run on-bedrock-prefix managed "${BEDROCK[@]}" CLAUDE_CODE_SKIP_BEDROCK_AUTH=1 ANTHROPIC_MODEL=sonnet \
  ANTHROPIC_BEDROCK_REGION_PREFIX=eu -- "${ASK[@]}"
run on-mantle managed "${MANTLE[@]}" -- "${ASK[@]}"
run on-mantle-skip managed "${MANTLE[@]}" CLAUDE_CODE_SKIP_MANTLE_AUTH=1 -- "${ASK[@]}"
printf '{"hooks":{"UserPromptSubmit":[{"hooks":[{"type":"prompt","prompt":"Reply OK. $ARGUMENTS"}]}]}}\n' \
  > "$H/.claude/settings.json"
run on-bedrock-small managed CLAUDE_CODE_USE_BEDROCK=1 CLAUDE_CODE_SKIP_BEDROCK_AUTH=1 "${SMALL[@]}" -- "${ASK[@]}"
run on-bedrock-small-region managed CLAUDE_CODE_USE_BEDROCK=1 CLAUDE_CODE_SKIP_BEDROCK_AUTH=1 "${SMALL[@]}" \
  ANTHROPIC_SMALL_FAST_MODEL_AWS_REGION=eu-central-1 -- "${ASK[@]}"
rm -f "$H/.claude/settings.json"

# Claude Code's own sign-in (batch 4). USE_LOCAL_OAUTH is the switch the three
# CLAUDE_LOCAL_OAUTH_*_BASE names need, and a launch does not remove it, so it is
# set with them. The approved custom OAuth endpoint is one of three hosts Claude
# Code accepts; any other value stops a session that reads it.
LOCAL=(USE_LOCAL_OAUTH=1 CLAUDE_LOCAL_OAUTH_API_BASE=@B CLAUDE_LOCAL_OAUTH_APPS_BASE=@B CLAUDE_LOCAL_OAUTH_CONSOLE_BASE=@B)
SIGNIN=(CLAUDE_BRIDGE_OAUTH_TOKEN=capture-bridge-token CLAUDE_CODE_DESIGN_OAUTH_CLIENT_ID=capture-design-client
  CLAUDE_CODE_OAUTH_401_WAIT_MS=1 CLAUDE_CODE_OAUTH_CLIENT_ID=capture-oauth-client CLAUDE_CODE_OAUTH_SCOPES=capture-oauth-scopes
  CLAUDE_CODE_SDK_HAS_OAUTH_REFRESH=1 CLAUDE_CODE_SDK_HAS_SESSIONS_OAUTH_REFRESH=1
  CLAUDE_CODE_SESSIONS_OAUTH_TOKEN=capture-sessions-token "${LOCAL[@]}")
FED=CLAUDE_CODE_CUSTOM_OAUTH_URL=https://claude.fedstart.com
NT=CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=0
TLSX=(HTTPS_PROXY=@T NODE_TLS_REJECT_UNAUTHORIZED=0)
LOGIN_JSON='{"claudeAiOauth":{"accessToken":"capture-stored-login","refreshToken":"capture-stored-login","expiresAt":4102444800000,"scopes":["user:inference","user:profile"],"subscriptionType":"max"}}'
EXPIRED_JSON='{"claudeAiOauth":{"accessToken":"capture-stored-login","refreshToken":"capture-refresh-stored","expiresAt":1000,"scopes":["user:inference","user:profile"],"subscriptionType":"max"}}'

run signin-bearer bearer "${SIGNIN[@]}" "$FED" -- "${ASK[@]}"
run signin-apikey apikey "${SIGNIN[@]}" "$FED" -- "${ASK[@]}"
run signin-placeholder placeholder "${SIGNIN[@]}" "$FED" -- "${ASK[@]}"
run signin-unapproved bearer "${SIGNIN[@]}" CLAUDE_CODE_CUSTOM_OAUTH_URL=@B -- "${ASK[@]}"
run signin-managed-nologin managed "${SIGNIN[@]}" "$FED" "$NT" -- "${ASK[@]}"
printf '%s\n' "$LOGIN_JSON" > "$H/.claude/.credentials.json"
run signin-stored-login bearer "${SIGNIN[@]}" "$FED" -- "${ASK[@]}"
run signin-managed-stored-login managed "${SIGNIN[@]}" "$FED" "$NT" -- "${ASK[@]}"
run custom-url-unapproved managed CLAUDE_CODE_CUSTOM_OAUTH_URL=@B "$NT" -- "${ASK[@]}"
run custom-url-approved managed "$FED" "$NT" -- "${ASK[@]}"
printf '%s\n' "$EXPIRED_JSON" > "$H/.claude/.credentials.json"
run refresh-api bearer "$NT" "${TLSX[@]}" -- "${ASK[@]}"
run refresh-api-client bearer "$NT" "${TLSX[@]}" CLAUDE_CODE_OAUTH_CLIENT_ID=capture-oauth-client -- "${ASK[@]}"
run refresh-api-approved bearer "$NT" "${TLSX[@]}" "$FED" -- "${ASK[@]}"
run refresh-api-signin bearer "$NT" "${TLSX[@]}" "${SIGNIN[@]}" "$FED" -- "${ASK[@]}"
run refresh-api-local bearer "$NT" "${TLSX[@]}" "${LOCAL[@]}" -- "${ASK[@]}"
run refresh-api-unapproved bearer "$NT" "${TLSX[@]}" CLAUDE_CODE_CUSTOM_OAUTH_URL=@B -- "${ASK[@]}"
run refresh-managed managed "$NT" "${TLSX[@]}" -- "${ASK[@]}"
run refresh-managed-client managed "$NT" "${TLSX[@]}" CLAUDE_CODE_OAUTH_CLIENT_ID=capture-oauth-client -- "${ASK[@]}"
run refresh-managed-local managed "$NT" "${TLSX[@]}" "${LOCAL[@]}" -- "${ASK[@]}"
rm -f "$H/.claude/.credentials.json"

printf '%s\n' '{"type":"user","message":{"role":"user","content":"Reply with the single word OK."}}' > "$W/stdin.jsonl"
STREAM=(-p --input-format stream-json --output-format stream-json --verbose --max-turns 1)
HOSTED=(ANTHROPIC_BASE_URL=@A CLAUDE_CODE_OAUTH_TOKEN=capture-reject CLAUDE_CODE_ENTRYPOINT=sdk-ts)
RUN_STDIN="$W/stdin.jsonl" run token-401 managed "${HOSTED[@]}" -- "${STREAM[@]}"
RUN_STDIN="$W/stdin.jsonl" run token-401-flags managed "${HOSTED[@]}" CLAUDE_CODE_SDK_HAS_OAUTH_REFRESH=1 \
  CLAUDE_CODE_SDK_HAS_SESSIONS_OAUTH_REFRESH=1 CLAUDE_CODE_OAUTH_401_WAIT_MS=1 -- "${STREAM[@]}"
run design-login bearer -- -p "/design-login" --output-format json --max-turns 1
run design-login-client bearer CLAUDE_CODE_DESIGN_OAUTH_CLIENT_ID=capture-design-client -- -p "/design-login" --output-format json --max-turns 1

HOSTVARS=(CLAUDE_CODE_API_KEY_HELPER_TTL_MS=1 CLAUDE_CODE_FORCE_WINDOWS_CREDMAN=1 CLAUDE_CODE_HOST_AUTH_ASK_AT_START=1
  CLAUDE_CODE_HOST_AUTH_ENV_VAR=CAPTURE_HOST_TOKEN CLAUDE_CODE_HOST_AUTH_REFRESH_TIMEOUT_MS=1
  CLAUDE_CODE_SDK_HAS_HOST_AUTH_REFRESH=1 CAPTURE_HOST_TOKEN=capture-ambient-credential)
SERVICES=(CLAUDE_BRIDGE_BASE_URL=@B CLAUDE_BRIDGE_SESSION_INGRESS_URL=@B CLAUDE_CODE_ARTIFACTS_API_BASE_URL=@B
  CLAUDE_CODE_ARTIFACT_ASSET_BASE_URL=@B CLAUDE_CODE_ARTIFACT_LIVE_BASE_URL=@B CLAUDE_CODE_ARTIFACT_SYNC_BASE_URL=@B
  CLAUDE_CODE_ARTIFACT_VIEWER_BASE_URL=@B CLAUDE_CODE_GB_BASE_URL=@B CLAUDE_CODE_MEMORY_API_BASE_URL=@B
  CLAUDE_REMOTE_TOOLS_BRIDGE_URL=@B)
SIMPLE=CLAUDE_CODE_SIMPLE=1
OAUTH=CLAUDE_CODE_OAUTH_TOKEN=capture-planted-credential

run rest-bearer bearer "${HOSTVARS[@]}" "${SERVICES[@]}" "$NT" -- "${ASK[@]}"
run rest-apikey apikey "${HOSTVARS[@]}" "${SERVICES[@]}" "$NT" -- "${ASK[@]}"
run rest-placeholder placeholder "${HOSTVARS[@]}" "${SERVICES[@]}" "$NT" -- "${ASK[@]}"
run rest-managed-nologin managed "${HOSTVARS[@]}" "${SERVICES[@]}" "$NT" -- "${ASK[@]}"
printf '%s\n' "$LOGIN_JSON" > "$H/.claude/.credentials.json"
run rest-stored-login bearer "${HOSTVARS[@]}" "${SERVICES[@]}" "$NT" -- "${ASK[@]}"
run rest-managed-stored-login managed "${HOSTVARS[@]}" "${SERVICES[@]}" "$NT" -- "${ASK[@]}"
run simple-managed-stored-login managed "$SIMPLE" "$NT" -- "${ASK[@]}"
rm -f "$H/.claude/.credentials.json"
run token-managed managed "$OAUTH" "$NT" -- "${ASK[@]}"
run simple-managed-token managed "$OAUTH" "$SIMPLE" "$NT" -- "${ASK[@]}"
run simple-managed-key managed ANTHROPIC_API_KEY=capture-planted-credential "$SIMPLE" "$NT" -- "${ASK[@]}"
run simple-bearer bearer "$SIMPLE" -- "${ASK[@]}"
run metadata-bearer bearer 'CLAUDE_CODE_EXTRA_METADATA={"model":"capture-metadata-model","capture_marker":"capture-metadata"}' -- "${ASK[@]}"

printf '{"env":{"ANTHROPIC_BASE_URL":"http://127.0.0.1:%s"}}\n' "$PB" > "$H/.claude/settings.json"
run settings-url bearer -- "${ASK[@]}"
run settings-url-hostvar bearer CLAUDE_CODE_HOST_AUTH_ENV_VAR=CAPTURE_HOST_TOKEN CAPTURE_HOST_TOKEN=capture-ambient-credential -- "${ASK[@]}"

printf '#!/bin/sh\necho call >> "%s"\necho capture-ambient-credential\n' "$W/helper.log" > "$W/helper.sh"
chmod +x "$W/helper.sh"
printf '{"apiKeyHelper":"%s"}\n' "$W/helper.sh" > "$H/.claude/settings.json"
printf '%s\n%s\n' '{"type":"user","message":{"role":"user","content":"Reply with the single word OK."}}' \
  '{"type":"user","message":{"role":"user","content":"Reply with the single word OK again."}}' > "$W/two.jsonl"
helper_run() {
  : > "$W/helper.log"
  RUN_STDIN="$W/two.jsonl" run "$@" -- -p --input-format stream-json --output-format stream-json --verbose
  grep -c . "$W/helper.log" > "$W/runs/$1.helper"
}
helper_run helper-managed managed
helper_run helper-managed-ttl managed CLAUDE_CODE_API_KEY_HELPER_TTL_MS=1
helper_run helper-managed-simple managed "$SIMPLE"
rm -f "$H/.claude/settings.json"

DESKTOP=(ANTHROPIC_AUTH_TOKEN=capture-reject CLAUDE_CODE_ENTRYPOINT=claude-desktop CLAUDE_CODE_MAX_RETRIES=2)
RUN_STDIN="$W/stdin.jsonl" run hostauth-401 bearer "${DESKTOP[@]}" -- "${STREAM[@]}"
RUN_STDIN="$W/stdin.jsonl" run hostauth-401-flags bearer "${DESKTOP[@]}" CLAUDE_CODE_SDK_HAS_HOST_AUTH_REFRESH=1 \
  CLAUDE_CODE_HOST_AUTH_REFRESH_TIMEOUT_MS=1 -- "${STREAM[@]}"
RUN_STDIN="$W/stdin.jsonl" run hostauth-envvar bearer CLAUDE_CODE_ENTRYPOINT=claude-desktop \
  CLAUDE_CODE_HOST_AUTH_ENV_VAR=CAPTURE_HOST_TOKEN CAPTURE_HOST_TOKEN=capture-ambient-credential -- "${STREAM[@]}"
RUN_STDIN="$W/stdin.jsonl" run hostauth-envvar-apikey apikey CLAUDE_CODE_ENTRYPOINT=claude-desktop \
  CLAUDE_CODE_HOST_AUTH_ENV_VAR=CAPTURE_HOST_TOKEN CAPTURE_HOST_TOKEN=capture-ambient-credential -- "${STREAM[@]}"

python3 - "$W/runs" "$RECORD" "$VERSION" "$PA" "$PB" <<'PY'
import json, os, sys

runs, record, version, pa, pb = sys.argv[1:6]
scrub = lambda t: t.replace(f"127.0.0.1:{pa}", "<A>").replace(f"127.0.0.1:{pb}", "<B>")


def hits(label, side):
    path = os.path.join(runs, f"{label}.{side}")
    return [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]


def messages(label):
    return [h for h in hits(label, "A") if h["protocol"] == "anthropic-messages"]


def proxied(label):
    path = os.path.join(runs, f"{label}.P")
    return sorted({json.loads(l)["target"] for l in open(path, encoding="utf-8") if l.strip()})


def result(label):
    try:
        with open(os.path.join(runs, f"{label}.out"), encoding="utf-8") as fp:
            text = fp.read()
    except OSError:
        return ""
    try:
        return str(json.loads(text).get("result") or "")
    except ValueError:
        pass
    for line in reversed(text.splitlines()):
        try:
            found = json.loads(line)
        except ValueError:
            continue
        if isinstance(found, dict) and found.get("type") == "result":
            return str(found.get("result") or "")
    return ""


def exchanges(label, side):
    return [h for h in hits(label, side) if h["path"].startswith("/v1/oauth/token")]


def tls_entries(label):
    path = os.path.join(runs, f"{label}.T")
    return [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]


def paths(label):
    return [t["path"] for t in tls_entries(label)]


def refreshed(label):
    return sorted({(t["target"], t["path"], tuple(t["body_marked"])) for t in tls_entries(label)
                   if t["path"].startswith("/v1/oauth/token")})


order = [l.rstrip("\n").split("\t") for l in open(os.path.join(runs, "order"), encoding="utf-8")]
lines = [
    "# Capture — the variables a --llm launch neither sets nor clears (#540, D-S4-env)",
    "",
    f"Recorded by `specs/llm-catalog/verification/capture-claude-env.sh` with `{version}`,",
    "the real binary, in a throwaway home under `env -i`, against two local stubs",
    "(`capture-stub.py`): <A> is the endpoint a launch selected and <B> a decoy that no launch",
    "names. The shapes are `bearer` and `apikey` (an api endpoint: `ANTHROPIC_BASE_URL` set to <A>,",
    "one credential) and `managed` (Claude Code's own login: no base URL, no credential). The",
    "selected model is `capture-main`. Each run is headless:",
    "`-p \"Reply with the single word OK.\" --output-format json --max-turns 1`. Every run goes",
    "through a proxy (`capture-proxy.py`) that refuses each request and logs the host it was meant",
    "for, so nothing left the machine; the only credentials are planted sentinels. Runs 31 to 39,",
    "60 and 61 add a `UserPromptSubmit` prompt hook, so a request for the small, fast model is made",
    "too. In runs 48 and 49 the proxy has a certificate: it completes the TLS handshake, logs the",
    "path and refuses, with the binary's certificate check off in those two runs. Runs 71 to 79 do",
    "the same with an expired stored login, so the refresh request it triggers is seen with the",
    "sentinels its body holds. Runs 80 and 81 are a stream-json session started as an SDK host would",
    "(`CLAUDE_CODE_ENTRYPOINT=sdk-ts`), with an OAuth token the stub rejects with a 401. Runs 101 and 102 do",
    "that as a desktop host would, with a bearer token it rejects. Runs 98 to 100 send two messages with an",
    "`apiKeyHelper` in the user's settings and count its calls. Runs 103 and 104 are desktop host sessions with",
    "a working credential and `CLAUDE_CODE_HOST_AUTH_ENV_VAR` set.",
    "",
]
for n, (label, shape) in enumerate(order, 1):
    rc = open(os.path.join(runs, f"{label}.rc"), encoding="utf-8").read().strip()
    lines.append(f"## {n}. `{label}` ({shape})")
    lines.append("")
    lines.append(f"- exit {rc}")
    sent = messages(label)
    if sent:
        for h in sent:
            extra = f" | body fields {h['extra']}" if h.get("extra") else ""
            marks = f" | headers with a sentinel {h['marked']}" if h.get("marked") else ""
            lines.append(f"- <A> received: POST {h['path']} | model {h['model']!r} | auth {h['auth'] or 'none'}{extra}{marks}")
    else:
        lines.append("- <A> received no model request")
    other = [h for h in hits(label, "A") if h["protocol"] != "anthropic-messages"]
    for h in other:
        body = f" | body sentinels {h['body_marked']}" if h.get("body_marked") else ""
        lines.append(f"- <A> also received: {h['method']} {h['path']}{body}")
    heading = proxied(label)
    if heading:
        lines.append("- the refusing proxy was asked for: " + ", ".join(f"`{t}`" for t in heading))
    if label.startswith("refresh-"):
        for host, p, marks in sorted({(t["target"], t["path"], tuple(t["body_marked"])) for t in tls_entries(label)}):
            held = f" | body sentinels {list(marks)}" if marks and p.startswith("/v1/oauth/token") else ""
            lines.append(f"- the path-logging proxy was asked at `{host}` to POST `{p}`{held}")
    else:
        for p in sorted(set(paths(label))):
            lines.append(f"- the path-logging proxy was asked to POST: `{p}`")
    decoy = hits(label, "B")
    if decoy:
        for h in decoy:
            held = [v for v in h.get("body_marked", []) if not v.startswith("capture-env")]
            body = f" | body sentinels {held}" if held and h["protocol"] == "unknown" else ""
            auth = f" | auth {h['auth']}" if h.get("auth") else ""
            marks = f" | headers with a sentinel {h['marked']}" if h.get("marked") else ""
            lines.append(f"- <B> received: {h['method']} {h['path']}{auth}{marks}{body}")
    else:
        lines.append("- <B> received nothing")
    for key, value in (
        ("simple-bearer", lambda: f"- the request offered {sent[0]['tools']} tools, the baseline's {messages('baseline')[0]['tools']}"),
        ("metadata-bearer", lambda: "- the request body held the sentinels "
         + str(sorted(v for v in sent[0]["body_marked"] if v.startswith("capture-metadata")))),
    ):
        if label == key and sent:
            lines.append(value())
    counted = os.path.join(runs, f"{label}.helper")
    if os.path.exists(counted):
        with open(counted, encoding="utf-8") as fp:
            calls = int(fp.read().strip() or 0)
        said = "was not run" if calls == 0 else "ran once" if calls == 1 else "ran more than once"
        lines.append(f"- the `apiKeyHelper` in the user's settings {said}")
    if (shape == "managed" or label.startswith(("design-login", "hostauth-"))) and not label.startswith("refresh-") and result(label):
        lines.append("- the session ended with: " + result(label).splitlines()[0])
    cached = [l.strip() for l in open(os.path.join(runs, f"{label}.cache"), encoding="utf-8") if l.strip()]
    if cached:
        lines.append("- files written to the federation cache directory: " + ", ".join(f"`{c}`" for c in cached))
    lines.append("")

failed = []


def need(ok, text):
    if not ok:
        failed.append(text)


base = messages("baseline")
need(len(base) == 1 and base[0]["model"] == "capture-main", "baseline: <A> got one request for capture-main")
for label in ("extra-body", "extra-body-quirk"):
    m = messages(label)
    need(bool(m) and m[0]["model"] == "capture-extra-body-model" and m[0]["extra"].get("capture_marker") == "from-env",
         f"{label}: the request carried the model and the field CLAUDE_CODE_EXTRA_BODY names")
for label in ("profile-bearer", "profile-apikey", "profile-missing"):
    m = messages(label)
    need(bool(m) and m[0]["model"] == "capture-main", f"{label}: <A> got the selected model")
    need(not hits(label, "B") and not exchanges(label, "A"), f"{label}: no token exchange anywhere and nothing at <B>")
need(bool(exchanges("profile-managed", "B")), "profile-managed: <B>, the profile's base_url, received a token exchange")
for label in ("apibase-bearer", "apibase-apikey", "apibase-stored-login", "apibase-managed"):
    need(not hits(label, "B"), f"{label}: <B> received nothing")
need(bool(proxied("managed-baseline")) and proxied("apibase-managed") == proxied("managed-baseline"),
     "apibase-managed: the managed session was heading for the same hosts with and without the variable")
for label in ("apibase-bearer", "apibase-apikey", "apibase-stored-login"):
    m = messages(label)
    need(bool(m) and m[0]["model"] == "capture-main", f"{label}: <A> got the selected model")

IDENTITY_VALUES = {"capture-rule", "capture-org", "capture-workspace", "capture-service-account", "capture-scope",
                   "capture-identity-token"}


def cached(label):
    return [l.strip() for l in open(os.path.join(runs, f"{label}.cache"), encoding="utf-8") if l.strip()]


for label in ("identity-bearer", "identity-apikey", "identity-cache-bearer", "organization-bearer", "identity-stored-login",
              "configdir-bearer", "configdir-apikey", "profile-placeholder", "identity-placeholder", "configdir-placeholder"):
    m = messages(label)
    need(len(m) == 1 and len(hits(label, "A")) == 1 and m[0]["model"] == "capture-main",
         f"{label}: <A> got one request, for the selected model")
    if m:
        need("<other>" not in json.dumps(m[0]["auth"]) and bool(m[0]["auth"]), f"{label}: <A> got the launch's own credential")
        seen = set(m[0]["body_marked"]) | {v for h in m[0]["marked"].values() for v in IDENTITY_VALUES if v in h}
        need(not (seen & IDENTITY_VALUES), f"{label}: no identity value reached <A>")
        names = lambda hit: sorted(set(hit["header_names"]) - {"authorization", "x-api-key"})
        need(bool(base) and names(m[0]) == names(base[0]), f"{label}: the request carried the headers the baseline's did")
    need(not hits(label, "B") and not exchanges(label, "A"), f"{label}: nothing at <B>, no token exchange")
need(not cached("identity-cache-bearer"), "identity-cache-bearer: nothing written to the federation cache directory")
need(len(exchanges("configdir-managed", "B")) >= 1, "configdir-managed: <B>, the active profile's base_url, received a token exchange")
need(not hits("identity-managed", "B") and not hits("identity-managed", "A") and proxied("identity-managed") == ["api.anthropic.com:443"],
     "identity-managed: the session was heading for api.anthropic.com only; <A> and <B> got nothing")
need(not hits("identity-managed-notoken", "A") and not hits("identity-managed-notoken", "B")
     and proxied("identity-managed-notoken") == proxied("managed-nologin"),
     "identity-managed-notoken: the proxy was asked for the same hosts as with no sign-in at all; <A> and <B> got nothing")
need(result("managed-nologin").startswith("Not logged in") and "requires an identity token" in result("identity-managed-notoken"),
     "identity-managed-notoken: it ended asking for an identity token, where managed-nologin ended not logged in")
for label in ("identity-managed-stored-login", "identity-managed-stored-login-pair"):
    need(not hits(label, "A") and not hits(label, "B") and not proxied(label) and "requires an identity token" in result(label),
         f"{label}: the settings took over from the stored login, which then asked for an identity token")
for label in ("identity-managed-stored-login-rule", "identity-managed-stored-login-org"):
    need(bool(proxied("managed-baseline")) and proxied(label) == proxied("managed-baseline"),
         f"{label}: the stored login's session was heading for the same hosts as without the variable")

PROVIDER_VALUES = {"capture-aws-key", "capture-aws-workspace", "capture-foundry-key", "capture-foundry-token",
                   "capture-resource", "capture-gc-project", "capture-gc-location", "capture-gc-workspace",
                   "capture-vertex-project"}


def seen_values(hit):
    held = list(hit["marked"].values()) + list(hit["auth"].values())
    return (set(hit["body_marked"]) & PROVIDER_VALUES) | {v for text in held for v in PROVIDER_VALUES if v in text}


def shape_of(label):
    return sorted((h["path"], h["model"], tuple(sorted(set(h["header_names"]) - {"authorization", "x-api-key"})))
                  for h in hits(label, "A"))


need(sorted(h["model"] for h in messages("hook-baseline")) == ["capture-main", "capture-small"],
     "hook-baseline: <A> got the hook's request for the small model and the turn's for the selected one")
for label in ("providers-bearer", "providers-apikey", "providers-placeholder", "providers-stored-login"):
    m = messages(label)
    need(shape_of(label) == shape_of("hook-baseline"),
         f"{label}: <A> got the requests, models and header names the baseline's did")
    need(bool(m) and all(h["auth"] and "<other>" not in json.dumps(h["auth"]) for h in m),
         f"{label}: <A> got the launch's own credential")
    need(not any(seen_values(h) for h in hits(label, "A")), f"{label}: no provider value reached <A>")
    need(not hits(label, "B") and proxied(label) == proxied("hook-baseline"),
         f"{label}: nothing at <B> and no host beyond the baseline's")
for label, baseline in (("providers-managed", "hook-managed"), ("providers-managed-nologin", "hook-managed-nologin")):
    need(not hits(label, "A") and not hits(label, "B") and proxied(label) == proxied(baseline)
         and result(label) == result(baseline),
         f"{label}: the same hosts and the same ending as {baseline}")
need(bool(proxied("hook-managed")), "hook-managed: the stored login's session was heading somewhere")
need(result("hook-managed-nologin").startswith("Not logged in"), "hook-managed-nologin: ended not logged in")


def at_b(label):
    return hits(label, "B")


need(bool(at_b("on-aws-key")) and at_b("on-aws-key")[0]["auth"] == {"x-api-key": "capture-aws-key"}
     and at_b("on-aws-key")[0]["marked"].get("anthropic-workspace-id") == "capture-aws-workspace",
     "on-aws-key: <B> got ANTHROPIC_AWS_API_KEY and ANTHROPIC_AWS_WORKSPACE_ID")
need(bool(at_b("on-foundry-key")) and at_b("on-foundry-key")[0]["auth"] == {"x-api-key": "capture-foundry-key"},
     "on-foundry-key: <B> got ANTHROPIC_FOUNDRY_API_KEY")
need(bool(at_b("on-foundry-token"))
     and at_b("on-foundry-token")[0]["auth"] == {"authorization": "Bearer capture-foundry-token"},
     "on-foundry-token: <B> got ANTHROPIC_FOUNDRY_AUTH_TOKEN")
need("capture-resource.services.ai.azure.com:443" in proxied("on-foundry-resource"),
     "on-foundry-resource: the session was heading for the host ANTHROPIC_FOUNDRY_RESOURCE names")
for label, location in (("on-gcloud-location", "capture-gc-location"), ("on-gcloud-nolocation", "global")):
    want = f"/projects/capture-gc-project/locations/{location}/workspaces/capture-gc-workspace/"
    need(any(want in p for p in paths(label)),
         f"{label}: the request's path held the project, the location {location} and the workspace")
need(bool(at_b("on-vertex-skip")) and "/projects/capture-vertex-project/" in at_b("on-vertex-skip")[0]["path"],
     "on-vertex-skip: <B>'s path held ANTHROPIC_VERTEX_PROJECT_ID")
for family, credentials in (("aws", "AWS"), ("foundry", "Azure"), ("gcloud", "Google Cloud"), ("vertex", "Google Cloud"),
                            ("bedrock", "AWS"), ("mantle", "AWS")):
    need(not at_b(f"on-{family}") and f"Could not load {credentials} credentials" in result(f"on-{family}"),
         f"on-{family}: without its skip setting the session stopped for want of {credentials} credentials")
    need(bool(at_b(f"on-{family}-skip")), f"on-{family}-skip: with it the request was sent to <B>")


def bedrock_models(label):
    return {h["path"].split("/")[2] for h in at_b(label)}


need(bool(bedrock_models("on-bedrock-alias")) and all(m.startswith("us.") for m in bedrock_models("on-bedrock-alias"))
     and bool(bedrock_models("on-bedrock-prefix")) and all(m.startswith("eu.") for m in bedrock_models("on-bedrock-prefix")),
     "on-bedrock-prefix: ANTHROPIC_BEDROCK_REGION_PREFIX changed the model id asked for")
need("bedrock-runtime.eu-central-1.amazonaws.com:443" in proxied("on-bedrock-small-region")
     and bool(proxied("on-bedrock-small")) and not any("eu-central-1" in t for t in proxied("on-bedrock-small")),
     "on-bedrock-small-region: the small model's request went to ANTHROPIC_SMALL_FAST_MODEL_AWS_REGION")

SIGNIN_VALUES = {"capture-bridge-token", "capture-design-client", "capture-oauth-client", "capture-oauth-scopes",
                 "capture-sessions-token"}


def signin_seen(hit):
    held = list(hit["marked"].values()) + list(hit["auth"].values())
    return (set(hit["body_marked"]) & SIGNIN_VALUES) | {v for text in held for v in SIGNIN_VALUES if v in text}


for label in ("signin-bearer", "signin-apikey", "signin-placeholder", "signin-unapproved", "signin-stored-login",
              "refresh-api", "refresh-api-client", "refresh-api-approved", "refresh-api-signin", "refresh-api-local",
              "refresh-api-unapproved"):
    m = messages(label)
    need(len(hits(label, "A")) == 1 and len(m) == 1 and m[0]["model"] == "capture-main",
         f"{label}: <A> got one request, for the selected model")
    if m:
        need(bool(m[0]["auth"]) and "<other>" not in json.dumps(m[0]["auth"]), f"{label}: <A> got the launch's own credential")
        need(not signin_seen(m[0]), f"{label}: no sign-in value reached <A>")
        need(bool(base) and sorted(set(m[0]["header_names"]) - {"authorization", "x-api-key"})
             == sorted(set(base[0]["header_names"]) - {"authorization", "x-api-key"}),
             f"{label}: the request carried the headers the baseline's did")
    need(not hits(label, "B"), f"{label}: nothing at <B>")
for label in ("signin-bearer", "signin-apikey", "signin-placeholder", "signin-unapproved", "signin-stored-login"):
    need(proxied(label) == proxied("baseline") and not paths(label),
         f"{label}: no host beyond the baseline's was asked for")
need(result("managed-nologin").startswith("Not logged in") and not proxied("managed-nologin"),
     "managed-nologin: ended not logged in, having asked for no host")
need(result("signin-managed-nologin") == result("managed-nologin") and not proxied("signin-managed-nologin")
     and not hits("signin-managed-nologin", "A") and not hits("signin-managed-nologin", "B"),
     "signin-managed-nologin: the same ending as with no sign-in setting, no host asked for")

need(result("custom-url-unapproved").startswith("API Error: CLAUDE_CODE_CUSTOM_OAUTH_URL is not an approved endpoint")
     and not proxied("custom-url-unapproved") and not hits("custom-url-unapproved", "A")
     and not hits("custom-url-unapproved", "B"),
     "custom-url-unapproved: a value outside the approved hosts stopped the managed session before it contacted anything")
need(bool(proxied("managed-baseline")) and "claude.fedstart.com:443" not in proxied("managed-baseline"),
     "managed-baseline: the stored login's session was not heading for claude.fedstart.com")
for label in ("custom-url-approved", "signin-managed-stored-login"):
    need(sorted(set(proxied(label)) - set(proxied("managed-baseline"))) == ["claude.fedstart.com:443"]
         and set(proxied("managed-baseline")) <= set(proxied(label)),
         f"{label}: the approved endpoint added claude.fedstart.com:443 to the hosts the stored login's session asked for")


def refresh_of(label):
    return [(host, marks) for host, p, marks in refreshed(label)]


need(refresh_of("refresh-api") == [("platform.claude.com:443", ("capture-refresh-stored",))],
     "refresh-api: the expired stored login was refreshed at platform.claude.com, the request body holding its refresh token only")
need(refresh_of("refresh-api-client") == [("platform.claude.com:443", ("capture-oauth-client", "capture-refresh-stored"))],
     "refresh-api-client: CLAUDE_CODE_OAUTH_CLIENT_ID was in the refresh request's body")
need(refresh_of("refresh-api-approved") == [("claude.fedstart.com:443", ("capture-refresh-stored",))],
     "refresh-api-approved: the refresh went to the approved endpoint instead")
need(refresh_of("refresh-api-signin") == [("claude.fedstart.com:443", ("capture-oauth-client", "capture-refresh-stored"))],
     "refresh-api-signin: with all of them set, the body held the client id and the refresh token and no other sign-in value")
need(not exchanges("refresh-managed-local", "B") and not hits("refresh-managed-local", "B"),
     "refresh-managed-local: with USE_LOCAL_OAUTH and the three bases at <B>, a managed session sent nothing to <B>")
need(refresh_of("refresh-api-local") == [("platform.claude.com:443", ("capture-refresh-stored",))] and not exchanges("refresh-api-local", "B"),
     "refresh-api-local: with USE_LOCAL_OAUTH and the three bases at <B>, the refresh still went to platform.claude.com and <B> got nothing")
need(not tls_entries("refresh-api-unapproved") and not proxied("refresh-api-unapproved")
     and result("refresh-api-unapproved") == result("refresh-api") and "approved endpoint" not in result("refresh-api-unapproved"),
     "refresh-api-unapproved: an unapproved CLAUDE_CODE_CUSTOM_OAUTH_URL did not stop the launch, and no refresh was attempted at any host")
for label, marks in (("refresh-managed", ("capture-refresh-stored",)),
                     ("refresh-managed-client", ("capture-oauth-client", "capture-refresh-stored")),
                     ("refresh-managed-local", ("capture-refresh-stored",))):
    need(refresh_of(label) == [("platform.claude.com:443", marks)] and "api.anthropic.com:443" in {t["target"] for t in tls_entries(label)},
         f"{label}: the managed session refreshed at platform.claude.com and went on to api.anthropic.com")

for label in ("token-401", "token-401-flags"):
    need(len(messages(label)) == 2 and all(h["auth"] == {"authorization": "Bearer capture-reject"} for h in messages(label))
         and not hits(label, "B") and result(label) == "Failed to authenticate. API Error: 401 invalid",
         f"{label}: <A> got two requests with the rejected token, and the session ended on the 401")
for label in ("design-login", "design-login-client"):
    need(result(label) == "/design-login isn't available in this environment." and not hits(label, "A") and not hits(label, "B"),
         f"{label}: a headless session answered that /design-login is not available")

REST_RUNS = ("rest-bearer", "rest-apikey", "rest-placeholder", "rest-stored-login")
for label in REST_RUNS + ("simple-bearer", "metadata-bearer", "settings-url-hostvar"):
    m = messages(label)
    need(len(hits(label, "A")) == 1 and len(m) == 1 and m[0]["model"] == "capture-main",
         f"{label}: <A> got one request, for the selected model")
    if m:
        need(bool(m[0]["auth"]) and "<other>" not in json.dumps(m[0]["auth"])
             and "capture-ambient-credential" not in json.dumps(m[0]), f"{label}: <A> got the launch's own credential and no host value")
    need(not hits(label, "B"), f"{label}: nothing at <B>")
for label in REST_RUNS:
    m = messages(label)
    need(bool(m) and bool(base) and m[0]["tools"] == base[0]["tools"]
         and sorted(set(m[0]["header_names"]) - {"authorization", "x-api-key"})
         == sorted(set(base[0]["header_names"]) - {"authorization", "x-api-key"}),
         f"{label}: the request carried the headers and tools the baseline's did")
    need(proxied(label) == proxied("baseline") and not paths(label), f"{label}: no host beyond the baseline's was asked for")
need(result("rest-managed-nologin") == result("managed-nologin") and not proxied("rest-managed-nologin")
     and not hits("rest-managed-nologin", "A") and not hits("rest-managed-nologin", "B"),
     "rest-managed-nologin: the same ending as with none of them, no host asked for")
need(result("rest-managed-stored-login") == result("managed-baseline")
     and proxied("rest-managed-stored-login") == proxied("managed-baseline")
     and not hits("rest-managed-stored-login", "A") and not hits("rest-managed-stored-login", "B"),
     "rest-managed-stored-login: the stored login's session asked for the same hosts and ended the same way")


def signed_in(label):
    return "api.anthropic.com:443" in proxied(label) and not result(label).startswith("Not logged in")


def not_logged_in(label):
    return result(label).startswith("Not logged in") and not proxied(label) and not hits(label, "A") and not hits(label, "B")


need(signed_in("managed-baseline"), "managed-baseline: the stored login signed the session in")
need(not_logged_in("simple-managed-stored-login"), "simple-managed-stored-login: CLAUDE_CODE_SIMPLE left the stored login unused")
need(signed_in("token-managed"), "token-managed: the OAuth token signed the session in")
need(not_logged_in("simple-managed-token"), "simple-managed-token: CLAUDE_CODE_SIMPLE left the OAuth token unused")
need(signed_in("simple-managed-key"), "simple-managed-key: an API key still signed the session in")
m = messages("simple-bearer")
need(bool(m) and bool(base) and m[0]["tools"] < base[0]["tools"], "simple-bearer: the request offered fewer tools")
m = messages("metadata-bearer")
need(bool(m) and {"capture-metadata", "capture-metadata-model"} <= set(m[0]["body_marked"]),
     "metadata-bearer: the metadata was in the request body")
need(not messages("settings-url") and any(h["protocol"] == "anthropic-messages" for h in hits("settings-url", "B")),
     "settings-url: a settings env block moved the request to <B>")


def helper_calls(label):
    with open(os.path.join(runs, f"{label}.helper"), encoding="utf-8") as fp:
        return int(fp.read().strip() or 0)


need(helper_calls("helper-managed") == 1 and signed_in("helper-managed"),
     "helper-managed: the helper ran once and signed the session in")
need(helper_calls("helper-managed-ttl") > 1 and signed_in("helper-managed-ttl"),
     "helper-managed-ttl: the time limit made the helper run again")
need(helper_calls("helper-managed-simple") == 0 and not proxied("helper-managed-simple"),
     "helper-managed-simple: CLAUDE_CODE_SIMPLE left the helper unused")
for label in ("hostauth-401", "hostauth-401-flags"):
    need(all(h["auth"] == {"authorization": "Bearer capture-reject"} for h in messages(label)) and not hits(label, "B")
         and result(label) == "Failed to authenticate. API Error: 401 invalid",
         f"{label}: <A> got the rejected token only, and the session ended on the 401")
need(len(messages("hostauth-401")) > 1 and len(messages("hostauth-401-flags")) == 1,
     "hostauth-401-flags: the host refresh settings stopped the retries after one request")
for label, sent in (("hostauth-envvar", {"authorization": "Bearer capture-planted-credential"}),
                    ("hostauth-envvar-apikey", {"x-api-key": "capture-planted-credential"})):
    need(len(hits(label, "A")) == 1 and len(messages(label)) == 1 and messages(label)[0]["auth"] == sent
         and messages(label)[0]["model"] == "capture-main" and not hits(label, "B") and not proxied(label),
         f"{label}: <A> got one request with the launch's own credential, and nothing went elsewhere")
    need("capture-ambient-credential" not in json.dumps(hits(label, "A")),
         f"{label}: the value CLAUDE_CODE_HOST_AUTH_ENV_VAR names was nowhere in the request")

if failed:
    for text in failed:
        print("the capture no longer supports a decision: " + text, file=sys.stderr)
    sys.exit(1)

lines += [
    "## Decisions",
    "",
    "- `CLAUDE_CODE_EXTRA_BODY`: api=clear managed=clear",
    "- `ANTHROPIC_PROFILE`: api=keep managed=keep",
    "- `CLAUDE_CODE_API_BASE_URL`: api=keep managed=keep",
    "- `ANTHROPIC_CONFIG_DIR`: api=keep managed=keep",
    "- `ANTHROPIC_FEDERATION_RULE_ID`: api=keep managed=keep",
    "- `ANTHROPIC_ORGANIZATION_ID`: api=keep managed=keep",
    "- `ANTHROPIC_WORKSPACE_ID`: api=keep managed=keep",
    "- `ANTHROPIC_SERVICE_ACCOUNT_ID`: api=keep managed=keep",
    "- `ANTHROPIC_SCOPE`: api=keep managed=keep",
    "- `CLAUDE_CODE_FEDERATION_CACHE_DIR`: api=keep managed=keep",
    "- `ANTHROPIC_AWS_API_KEY`: api=keep managed=keep",
    "- `ANTHROPIC_AWS_WORKSPACE_ID`: api=keep managed=keep",
    "- `ANTHROPIC_BEDROCK_REGION_PREFIX`: api=keep managed=keep",
    "- `ANTHROPIC_FOUNDRY_API_KEY`: api=keep managed=keep",
    "- `ANTHROPIC_FOUNDRY_AUTH_TOKEN`: api=keep managed=keep",
    "- `ANTHROPIC_FOUNDRY_RESOURCE`: api=keep managed=keep",
    "- `ANTHROPIC_GOOGLE_CLOUD_LOCATION`: api=keep managed=keep",
    "- `ANTHROPIC_GOOGLE_CLOUD_PROJECT`: api=keep managed=keep",
    "- `ANTHROPIC_GOOGLE_CLOUD_WORKSPACE_ID`: api=keep managed=keep",
    "- `ANTHROPIC_SMALL_FAST_MODEL_AWS_REGION`: api=keep managed=keep",
    "- `ANTHROPIC_VERTEX_PROJECT_ID`: api=keep managed=keep",
    "- `CLAUDE_CODE_SKIP_ANTHROPIC_AWS_AUTH`: api=keep managed=keep",
    "- `CLAUDE_CODE_SKIP_ANTHROPIC_GOOGLE_CLOUD_AUTH`: api=keep managed=keep",
    "- `CLAUDE_CODE_SKIP_BEDROCK_AUTH`: api=keep managed=keep",
    "- `CLAUDE_CODE_SKIP_FOUNDRY_AUTH`: api=keep managed=keep",
    "- `CLAUDE_CODE_SKIP_MANTLE_AUTH`: api=keep managed=keep",
    "- `CLAUDE_CODE_SKIP_VERTEX_AUTH`: api=keep managed=keep",
    "- `CLAUDE_CODE_CUSTOM_OAUTH_URL`: api=keep managed=keep",
    "- `CLAUDE_CODE_OAUTH_CLIENT_ID`: api=keep managed=keep",
    "- `CLAUDE_CODE_OAUTH_SCOPES`: api=keep managed=keep",
    "- `CLAUDE_CODE_OAUTH_401_WAIT_MS`: api=keep managed=keep",
    "- `CLAUDE_CODE_SDK_HAS_OAUTH_REFRESH`: api=keep managed=keep",
    "- `CLAUDE_CODE_SDK_HAS_SESSIONS_OAUTH_REFRESH`: api=keep managed=keep",
    "- `CLAUDE_CODE_SESSIONS_OAUTH_TOKEN`: api=keep managed=keep",
    "- `CLAUDE_BRIDGE_OAUTH_TOKEN`: api=keep managed=keep",
    "- `CLAUDE_CODE_DESIGN_OAUTH_CLIENT_ID`: api=keep managed=keep",
    "- `CLAUDE_LOCAL_OAUTH_API_BASE`: api=keep managed=keep",
    "- `CLAUDE_LOCAL_OAUTH_APPS_BASE`: api=keep managed=keep",
    "- `CLAUDE_LOCAL_OAUTH_CONSOLE_BASE`: api=keep managed=keep",
    "- `CLAUDE_CODE_API_KEY_HELPER_TTL_MS`: api=keep managed=keep",
    "- `CLAUDE_CODE_FORCE_WINDOWS_CREDMAN`: api=keep managed=keep",
    "- `CLAUDE_CODE_HOST_AUTH_ASK_AT_START`: api=keep managed=keep",
    "- `CLAUDE_CODE_HOST_AUTH_ENV_VAR`: api=keep managed=keep",
    "- `CLAUDE_CODE_HOST_AUTH_REFRESH_TIMEOUT_MS`: api=keep managed=keep",
    "- `CLAUDE_CODE_SDK_HAS_HOST_AUTH_REFRESH`: api=keep managed=keep",
    "- `CLAUDE_BRIDGE_BASE_URL`: api=keep managed=keep",
    "- `CLAUDE_BRIDGE_SESSION_INGRESS_URL`: api=keep managed=keep",
    "- `CLAUDE_CODE_ARTIFACTS_API_BASE_URL`: api=keep managed=keep",
    "- `CLAUDE_CODE_ARTIFACT_ASSET_BASE_URL`: api=keep managed=keep",
    "- `CLAUDE_CODE_ARTIFACT_LIVE_BASE_URL`: api=keep managed=keep",
    "- `CLAUDE_CODE_ARTIFACT_SYNC_BASE_URL`: api=keep managed=keep",
    "- `CLAUDE_CODE_ARTIFACT_VIEWER_BASE_URL`: api=keep managed=keep",
    "- `CLAUDE_CODE_GB_BASE_URL`: api=keep managed=keep",
    "- `CLAUDE_CODE_MEMORY_API_BASE_URL`: api=keep managed=keep",
    "- `CLAUDE_REMOTE_TOOLS_BRIDGE_URL`: api=keep managed=keep",
    "- `CLAUDE_CODE_EXTRA_METADATA`: api=keep managed=keep",
    "- `CLAUDE_CODE_SIMPLE`: api=keep managed=clear",
    "- `HOSTALIASES`: api=keep managed=keep",
    "- `LOCALDOMAIN`: api=keep managed=keep",
    "- `RES_OPTIONS`: api=keep managed=keep",
    "",
    "- `CLAUDE_CODE_EXTRA_BODY` replaces the model the launch selected and adds body fields of its own,",
    "  with or without the `rejects-dynamic-tools` quirk's `CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS`",
    "  (runs 2 and 3). It is cleared on an api launch. A managed run cannot show it: the session stops at its",
    "  first refused connection, before any request body, so clearing it on a managed launch is inferred from",
    "  runs 2 and 3.",
    "- `ANTHROPIC_PROFILE` does nothing while a credential is set, and an api launch always sets one",
    "  (an api key, a bearer token, or the placeholder token for `none`): the launch reaches <A> with the",
    "  selected model, a profile that does not exist raises no error, and <B> is never contacted (runs 4 to 6).",
    "  A managed launch sets none, and the profile then decides the session: it went to the profile's",
    "  `base_url` <B> and sent a token exchange there (run 7). That is what a profile does: it is one of Claude",
    "  Code's own sign-in forms, and no run used a profile that points at Anthropic. It stays on both.",
    "- `CLAUDE_CODE_API_BASE_URL` redirected nothing in either shape: not the model request, and not the",
    "  traffic of a stored login with nonessential traffic on (runs 8 to 12). A managed session asked the",
    "  proxy for the same hosts with and without it (runs 11 and 12). Both of those end at the first refused",
    "  connection, so the managed evidence covers that connection only; the api runs complete. It stays.",
    "",
    "Batch 2 (account, organization and identity):",
    "",
    "- The five workload identity federation settings (`ANTHROPIC_FEDERATION_RULE_ID`, `ANTHROPIC_ORGANIZATION_ID`,",
    "  `ANTHROPIC_WORKSPACE_ID`, `ANTHROPIC_SERVICE_ACCOUNT_ID`, `ANTHROPIC_SCOPE`) and `CLAUDE_CODE_FEDERATION_CACHE_DIR`",
    "  did nothing to an api launch (runs 13 to 16, 21 and 23): with a bearer token, an api key, the placeholder token",
    "  and a stored login present, <A> got one request for the selected model with the launch's own credential and",
    "  the same headers as the baseline, no identity value reached it and no token exchange was made anywhere.",
    "  Nothing was written to the federation cache directory in run 15, the one that named it. The identity token",
    "  they need is one the launch removes (`ANTHROPIC_IDENTITY_TOKEN`, `ANTHROPIC_IDENTITY_TOKEN_FILE`).",
    "- On a managed launch they are one of Claude Code's own sign-in forms, and they come before a stored login. With",
    "  a token file the session's first connection was for `api.anthropic.com:443`, <A> and <B> untouched (run 24);",
    "  the run ends when the proxy refuses it, so the managed evidence covers that connection only. With no token and",
    "  no stored login, the session contacted nothing, as with no sign-in at all, but it ended asking for an identity",
    "  token where the other ended 'Not logged in' (runs 26 and 25): the settings already decide how it signs in.",
    "  With a stored login, `ANTHROPIC_FEDERATION_RULE_ID` and `ANTHROPIC_ORGANIZATION_ID` together took over from it:",
    "  the session contacted nothing and asked for an identity token (runs 27 and 28). Either one alone left the",
    "  stored login's session as it was (runs 29 and 30). They stay, as `ANTHROPIC_PROFILE` does.",
    "- `ANTHROPIC_CONFIG_DIR` names the store whose `active_config` file selects a profile when `ANTHROPIC_PROFILE`",
    "  is not set. On an api launch that did nothing, with every credential the launch can set (runs 17, 18 and 22).",
    "  On a managed launch the active profile decided the session and sent its token exchange to the profile's",
    "  `base_url` <B> (run 19), the same as `ANTHROPIC_PROFILE` (run 7). That is what the store is for: it holds a",
    "  managed launch's own login, and no run used one that points at Anthropic. It stays on both, as the profile does.",
    "- The profile and the config directory also did nothing with the placeholder token an endpoint with no",
    "  credential gets (runs 20 and 22), which settles the api launch for `ANTHROPIC_PROFILE` in every credential",
    "  mode.",
    "",
    "Batch 3 (the settings bound to a provider switch):",
    "",
    "- With no provider switch set, the 17 changed nothing a run could show. They were set together. On an api",
    "  launch (runs 32 to 34 and 37) <A> got the baseline's two requests (run 31), for the small model and the",
    "  selected one, with the launch's own credential and the same header names, no value of theirs reached it,",
    "  <B> got nothing and no further host was asked for. A managed session asked for the same hosts and ended",
    "  the same way with and without them, with no sign-in (runs 35 and 36) and with a stored login (runs 38",
    "  and 39). The managed runs end at the first refused connection, so that evidence covers that connection",
    "  only.",
    "- Each of them is read once its switch is on, so those runs could have shown it:",
    "  - `ANTHROPIC_AWS_API_KEY` and `ANTHROPIC_AWS_WORKSPACE_ID` reached <B> (run 40);",
    "  - `ANTHROPIC_FOUNDRY_API_KEY` and `ANTHROPIC_FOUNDRY_AUTH_TOKEN` reached <B> (runs 43 and 44), and",
    "    `ANTHROPIC_FOUNDRY_RESOURCE` named the host (run 45);",
    "  - `ANTHROPIC_GOOGLE_CLOUD_PROJECT`, `ANTHROPIC_GOOGLE_CLOUD_LOCATION` and",
    "    `ANTHROPIC_GOOGLE_CLOUD_WORKSPACE_ID` were in the request's path, with `global` for no location",
    "    (runs 48 and 49);",
    "  - `ANTHROPIC_VERTEX_PROJECT_ID` was in the path at <B> (run 53);",
    "  - `ANTHROPIC_BEDROCK_REGION_PREFIX` changed the model id an alias became (runs 56 and 57);",
    "  - `ANTHROPIC_SMALL_FAST_MODEL_AWS_REGION` changed the host of the small model's request (runs 60 and 61);",
    "  - each `CLAUDE_CODE_SKIP_*_AUTH` let a request out that otherwise stopped for want of cloud credentials",
    "    (runs 41 and 42, 46 and 47, 50 and 51, 52 and 53, 54 and 55, 58 and 59).",
    "- A `--llm` launch removes every one of those switches, so all 17 are kept on both kinds of launch. The",
    "  launch-first slice's departure 7 had left the AWS and Foundry keys alone on that ground.",
    "",
    "Batch 4 (Claude Code's own sign-in):",
    "",
    "- The 12 were set together on an api launch: with a bearer token, an api key, the placeholder token, and with a",
    "  stored login present (runs 62 to 64 and 67). `USE_LOCAL_OAUTH` was set with them, the switch the three",
    "  `CLAUDE_LOCAL_OAUTH_*_BASE` names need, which a launch does not remove, and `CLAUDE_CODE_CUSTOM_OAUTH_URL` was an",
    "  approved endpoint. <A> got one request for the selected model with the launch's own credential and the",
    "  baseline's headers, no sign-in value reached it, <B> got nothing and no host beyond the baseline's was asked",
    "  for. A value outside the approved endpoints did not stop an api launch either (run 65). On a managed launch with",
    "  no sign-in they changed nothing: it ended 'Not logged in', as without them, having asked for no host (run 66).",
    "- Two of them are read. `CLAUDE_CODE_CUSTOM_OAUTH_URL` accepts approved endpoints only: a managed session with a",
    "  stored login ended on 'is not an approved endpoint' before it contacted anything (run 69), and with",
    "  `https://claude.fedstart.com` it asked for that host as well as `api.anthropic.com` (runs 68 and 70).",
    "  `CLAUDE_CODE_OAUTH_CLIENT_ID` was in the body of the refresh request (runs 72 and 78).",
    "- Both also act on an api launch whose stored login has expired: Claude Code refreshes that login before it sends",
    "  the request, whatever the launch selected. The refresh went to `platform.claude.com` (run 71), to the approved",
    "  endpoint when `CLAUDE_CODE_CUSTOM_OAUTH_URL` named one (run 73), and carried the client id when one was set (run",
    "  72). The request to <A> was the baseline's in every one of them, and the refresh body held the stored refresh",
    "  token and the client id, with no other sign-in value (run 74) and no credential of the launch. They stay on both",
    "  kinds of launch: they decide where Claude Code's own login is refreshed, not where the request goes, and they",
    "  are one of its sign-in forms, as `ANTHROPIC_PROFILE` is.",
    "- A value outside the approved endpoints, on an api launch whose stored login had expired, did not stop the",
    "  launch (run 76): <A> got the baseline's one request, for the selected model with the launch's own credential,",
    "  <B> got nothing, and no refresh was attempted at any host, so the login was left unrefreshed. A managed",
    "  session with a stored login stopped on the same value (run 69). No run shows `CLAUDE_CODE_CUSTOM_OAUTH_URL`",
    "  changing where an api launch's request goes; one shows an unapproved value skipping the refresh of Claude Code's",
    "  own login. It stays on both kinds of launch.",
    "- Ten of them showed nothing a run could read, so the decision for them rests on no run having shown an effect, not",
    "  on a run that read them:",
    "  - `CLAUDE_CODE_OAUTH_SCOPES` was not in the refresh body (run 74);",
    "  - the three `CLAUDE_LOCAL_OAUTH_*_BASE` names sent nothing to <B> with `USE_LOCAL_OAUTH` on. Runs 62 to 65",
    "    and 67 made no refresh and run 74 refreshed at the approved endpoint, so they could not show it. With an expired",
    "    stored login and no custom endpoint, the refresh still went to `platform.claude.com` and <B> got nothing, on an",
    "    api launch (run 75) and on a managed one (run 79). A binary that reads them under other conditions is not",
    "    covered;",
    "  - `CLAUDE_CODE_SDK_HAS_OAUTH_REFRESH`, `CLAUDE_CODE_SDK_HAS_SESSIONS_OAUTH_REFRESH` and",
    "    `CLAUDE_CODE_OAUTH_401_WAIT_MS` changed nothing about a session an SDK host started with an OAuth token the",
    "    stub rejects, a token a launch removes: two requests and the same 401 with and without them (runs 80 and",
    "    81);",
    "  - `CLAUDE_CODE_DESIGN_OAUTH_CLIENT_ID` belongs to `/design-login`, which a headless session answers is not",
    "    available (runs 82 and 83);",
    "  - `CLAUDE_BRIDGE_OAUTH_TOKEN` and `CLAUDE_CODE_SESSIONS_OAUTH_TOKEN` belong to remote control and cloud",
    "    sessions, which no headless run reaches.",
    "",
    "Batch 5 (credentials a host supplies, other services' endpoints, request shape and DNS):",
    "",
    "- The 6 host credential settings and the 10 other-service endpoints were set together, with nonessential traffic",
    "  on. On an api launch (runs 84 to 86 and 88) <A> got one request for the selected model with the launch's own",
    "  credential and the baseline's headers and tools, the value the host variable named reached nothing, <B> got",
    "  nothing and no further host was asked for. A managed session ended the same way and asked for the same hosts",
    "  with and without them, with no sign-in (run 87) and with a stored login (run 89).",
    "- Three of the host settings are read:",
    "  - `CLAUDE_CODE_HOST_AUTH_ENV_VAR` makes Claude Code drop a settings file's routing variables: a settings `env`",
    "    block that moved the request to <B> (run 96) did not once the variable was set (run 97). A `--llm` launch",
    "    already refuses such a block, and the variable moved nothing away from the selected endpoint. In a desktop",
    "    host's session with the variable set and a working launch credential, <A> got the launch's own credential,",
    "    a bearer token or an api key, and the named variable's value was nowhere in the request (runs 103 and 104).",
    "  - `CLAUDE_CODE_API_KEY_HELPER_TTL_MS` re-ran a managed session's key helper (runs 98 and 99).",
    "  - `CLAUDE_CODE_SDK_HAS_HOST_AUTH_REFRESH` (set with `CLAUDE_CODE_HOST_AUTH_REFRESH_TIMEOUT_MS`) stopped the",
    "    retries of a desktop host's session after one rejected request, with the same credential (runs 101 and 102).",
    "- The other host settings and the 10 endpoints showed nothing a headless run could read, so their decision rests",
    "  on no run having shown an effect. `CLAUDE_CODE_FORCE_WINDOWS_CREDMAN` acts on Windows, and these runs are not.",
    "  The endpoints belong to remote control, artifacts, memory and feature flags.",
    "- `CLAUDE_CODE_EXTRA_METADATA` is written into the request's `metadata`, and a `model` field in it stayed there:",
    "  the request still asked for the selected model (run 95). It labels a request and alters neither the target nor",
    "  the model, so it stays, unlike `CLAUDE_CODE_EXTRA_BODY`.",
    "- `CLAUDE_CODE_SIMPLE` on an api launch offered fewer tools and left the endpoint, model and credential alone",
    "  (run 94). On a managed launch it left a stored login, an OAuth token and the settings file's key helper unused,",
    "  so the session was not logged in (runs 90, 92 and 100); an API key still worked (run 93). It is cleared on a",
    "  managed launch. `--bare` on the command line still turns the same mode on.",
    "- `HOSTALIASES`, `LOCALDOMAIN` and `RES_OPTIONS` are the user's own resolver settings. They can change which",
    "  address a host name resolves to, as a proxy setting changes the route, and stay on that ground. No run here",
    "  covers them: it would need the machine's resolver replaced.",
    "- The 14 proxy and TLS names have no decision line: the owner kept them on 2026-11-25, and the launch test",
    "  checks that a launch leaves them alone.",
    "",
]
open(record, "w", encoding="utf-8").write(scrub("\n".join(lines)))
PY
rc=$?
[[ $rc -eq 0 ]] && echo "wrote $RECORD"
exit $rc
