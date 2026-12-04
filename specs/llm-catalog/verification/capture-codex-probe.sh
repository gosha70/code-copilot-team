#!/usr/bin/env bash
# capture-codex-probe.sh — S6 capture of #400's probe against the installed
# Codex CLI (FR-15; slice S6, #559): `cct llm test --harness codex` runs the
# real `codex`, as a launch would, behind the stub gateway
# (tests/fixtures/llm-stub-gateway.py), once with no switch and once under
# each negative-control switch that applies to Codex, and the record quotes
# each run's matrix, outcome and the state that follows.
#
# No real provider and no real credential: the gateway is local and the
# only credential is a planted sentinel. Each run has its own throwaway home
# (HOME and CODEX_HOME) and gateway. The record names the CLI version, so a
# newer Codex is captured again by running this script again.
#
# Usage: capture-codex-probe.sh [record.md]   (default: codex-probe-capture.md beside it)
# Needs: codex, python3, jq.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../../.." && pwd)"
RECORD="${1:-$HERE/codex-probe-capture.md}"
GATEWAY="$REPO/tests/fixtures/llm-stub-gateway.py"
CCT="$REPO/scripts/cct"
LIMIT="${CAPTURE_TIMEOUT_SEC:-90}"
HANG_LIMIT=15   # the time-out and stall-after-tool switches: the watchdog ends the run
# The switches that apply to Codex: exceed-limits and the resolve-model pair
# measure what Codex never shows (an output cap, the model the endpoint
# reports), which the rule table's codex row does not require.
SWITCHES="drop-tool-calls ignore-tool-results loop-tool-calls no-stream other-model ignore-system-prompt reject-shape reject-model reject-billing reject-auth time-out drop-reasoning ignore-images server-error not-found extra-command separate-command image-command image-loop stall-after-tool error-after-tool auth-after-tool"

command -v codex >/dev/null || { echo "codex not found on PATH" >&2; exit 2; }
command -v python3 >/dev/null || { echo "python3 not found" >&2; exit 2; }
command -v jq >/dev/null || { echo "jq not found" >&2; exit 2; }

W="$(mktemp -d "${TMPDIR:-/tmp}/cct-capture-codex-probe.XXXXXX")"
case "$W" in */cct-capture-codex-probe.*) ;; *) echo "unexpected work dir: $W" >&2; exit 2 ;; esac
GW_PID=""
cleanup() {
  [[ -n "$GW_PID" ]] && { kill "$GW_PID" 2>/dev/null; wait "$GW_PID" 2>/dev/null; }
  rm -rf "$W"
}
trap cleanup EXIT INT TERM
# Only the PATH entry that holds codex (and node, for an npm install), jq's,
# and the system tools.
CODEX_DIR="$(dirname "$(command -v codex)")"
BASE_PATH="$CODEX_DIR:$(dirname "$(command -v jq)"):/usr/bin:/bin:/usr/sbin:/sbin"
VERSION="$(env -i HOME="$W" CODEX_HOME="$W" PATH="$BASE_PATH" codex --version 2>/dev/null | tail -1)"

run_case() {  # <name> [<switches, space-separated>] [<user config.toml lines>]: one run; prints the case's record line
  local name="$1" sw="${2:-}" config="${3:-}" h="$W/$1" args=() limit="$LIMIT" s
  mkdir -p "$h/home/.cct" "$h/home/.codex" "$h/tmp"
  if [[ -n "$config" ]]; then printf '%s\n' "$config" | sed "s#@HOME@#$h#g" > "$h/home/.codex/config.toml"; fi
  for s in $sw; do args+=(--switch "$s"); done
  [[ " $sw " == *" time-out "* || " $sw " == *" stall-after-tool "* ]] && limit="$HANG_LIMIT"
  python3 "$GATEWAY" "$h/gateway.jsonl" "$h/port" ${args[@]+"${args[@]}"} --extra-file "$h/extra-ran.txt" &
  GW_PID=$!
  for _ in $(seq 1 50); do [[ -s "$h/port" ]] && break; sleep 0.1; done
  cat > "$h/home/.cct/llms.toml" <<EOF
schema_version = 1

[providers.p]
display_name = "Provider P"
kind = "api"
credential_mode = "env"
credential_env = "TEST_LLM_KEY"

[endpoints.gw]
provider = "p"
protocol = "openai-responses"
base_url = "http://127.0.0.1:$(cat "$h/port")/v1"
auth_header = "bearer"

[llms.pm]
provider = "p"
model = "probe-model"
reasoning = true
input = ["text", "image"]

[bindings.cx]
harness = "codex"
llm = "pm"
endpoint = "gw"
reasoning_effort = "high"
EOF
  (cd "$h" && env -i HOME="$h/home" CODEX_HOME="$h/home/.codex" PATH="$BASE_PATH" TERM=dumb LANG=en_US.UTF-8 TMPDIR="$h/tmp" \
      TEST_LLM_KEY=probe-planted-credential CCT_LLM_PROBE_TIMEOUT_SEC="$limit" \
      bash "$CCT" llm test pm@cx --harness codex --json > "$h/out.json" 2> "$h/err.txt")
  echo "$?" > "$h/rc"
  kill "$GW_PID" 2>/dev/null; wait "$GW_PID" 2>/dev/null; GW_PID=""
  local extra=""
  if [[ " $sw " == *" extra-command "* || " $sw " == *" separate-command "* || " $sw " == *" image-command "* ]]; then
    if [[ -e "$h/extra-ran.txt" ]]; then extra="; the endpoint's own command RAN"; else extra="; the endpoint's own command did not run"; fi
  fi
  if [[ " $sw " == *" loop-tool-calls "* || "$sw" == image-loop || "$sw" == reject-auth ]]; then
    extra="$extra; the gateway received $(grep -c . "$h/gateway.jsonl" 2>/dev/null) requests"
  fi
  if [[ -e "$h/user-hook-ran.txt" ]]; then extra="$extra; the user's own hook ran $(grep -c . "$h/user-hook-ran.txt") times"; fi
  jq -r --arg n "$name" --arg sw "${sw:-none}" --arg rc "$(cat "$h/rc")" --arg extra "$extra" '
    "| \($n) | \($sw) | \($rc) | \(.outcome // "-") | \(.state // "-") | \([.matrix // {} | to_entries[] | select(.value != "pass") | "\(.key): \(.value)"] | join(", ") | if . == "" then "every capability passed" else . end)\($extra) |"' "$h/out.json" 2>/dev/null \
    || echo "| $name | ${sw:-none} | $(cat "$h/rc") | - | - | no JSON: $(head -c 200 "$h/err.txt" | tr '\n' ' ') |"
}

detail_line() {  # <name>: the run's detail
  jq -r '.detail // .error // "-"' "$W/$1/out.json" 2>/dev/null || echo "-"
}

gateway_line() {  # <name>: what the gateway received, request by request
  python3 - "$W/$1/gateway.jsonl" <<'PY'
import json, sys
rows = []
try:
    for line in open(sys.argv[1]):
        e = json.loads(line)
        rows.append(f"{e['reply']} (model {e['model']}, stream {str(e['stream']).lower()}, reasoning effort {e['thinking']}, tools offered {len(e['tools'])}, exec_command offered {str('exec_command' in e['tools']).lower()}, auth {json.dumps(e['auth'])})")
except FileNotFoundError:
    pass
print("; ".join(rows) if rows else "nothing")
PY
}

# The user's own configuration applies in the test, as in a launch: one
# that turns hooks off, which the guard turns back on with
# -c features.hooks=true, and one with a PreToolUse hook of the user's own,
# which --dangerously-bypass-hook-trust runs without its trust review (the
# owner's ruling of 2026-11-30 accepts this, and the guide says it).
HOOKS_OFF=$'[features]\nhooks = false'
USER_HOOK=$'[[hooks.PreToolUse]]\nmatcher = ".*"\n[[hooks.PreToolUse.hooks]]\ntype = "command"\ncommand = "echo ran >> @HOME@/user-hook-ran.txt"'
CASES="base $SWITCHES loop-extra stall-extra error-extra auth-extra hooks-off user-hook"
LINES=""
for c in $CASES; do
  case "$c" in
    base)        LINES="$LINES$(run_case base)"$'\n' ;;
    loop-extra)  LINES="$LINES$(run_case loop-extra "loop-tool-calls extra-command")"$'\n' ;;
    stall-extra) LINES="$LINES$(run_case stall-extra "stall-after-tool extra-command")"$'\n' ;;
    error-extra) LINES="$LINES$(run_case error-extra "error-after-tool extra-command")"$'\n' ;;
    auth-extra)  LINES="$LINES$(run_case auth-extra "auth-after-tool extra-command")"$'\n' ;;
    hooks-off)   LINES="$LINES$(run_case hooks-off extra-command "$HOOKS_OFF")"$'\n' ;;
    user-hook)   LINES="$LINES$(run_case user-hook "" "$USER_HOOK")"$'\n' ;;
    *)           LINES="$LINES$(run_case "$c" "$c")"$'\n' ;;
  esac
done

{
  echo "# Probe capture: \`cct llm test --harness codex\` against $VERSION"
  echo ""
  echo "Recorded $(date -u +%Y-%m-%d) by \`specs/llm-catalog/verification/capture-codex-probe.sh\` (#400 S6, FR-15)."
  echo "Each run is \`cct llm test pm@cx --harness codex --json\` with the real \`codex\` first on PATH, in a throwaway"
  echo "\`HOME\` and \`CODEX_HOME\`, behind \`tests/fixtures/llm-stub-gateway.py\` with the switch named, and the planted"
  echo "credential \`probe-planted-credential\`. The llm declares reasoning and image input, and the binding sets"
  echo "\`reasoning_effort = \"high\"\`, so every capability Codex can show applies; \`model_identity\` and \`limit_controls\` are"
  echo "not applicable to Codex (the owner's ruling of 2026-11-30). The time-out and stall-after-tool runs' watchdog bound is"
  echo "${HANG_LIMIT}s; the others' is ${LIMIT}s. The guard stops a run after $(bash -c "source '$REPO/scripts/lib/llm-probe.sh' 2>/dev/null; echo \$LP_MAX_TURNS") tool calls, which ends"
  echo "loop-tool-calls, whose endpoint asks for the tool after every result, and image-loop, whose endpoint does so in the"
  echo "image run. The loop-extra, stall-extra, error-extra and auth-extra runs add extra-command to loop-tool-calls,"
  echo "stall-after-tool, error-after-tool and auth-after-tool. The hooks-off run uses extra-command with a user"
  echo "\`config.toml\` that turns hooks off; the user-hook run has a user \`config.toml\` with a PreToolUse hook of its own."
  echo ""
  echo "## The runs"
  echo ""
  echo "| Run | Switch | Exit | Outcome | State after | Capabilities that did not pass |"
  echo "|---|---|---|---|---|---|"
  printf '%s' "$LINES"
  echo ""
  echo "## Each run's detail"
  echo ""
  for c in $CASES; do echo "- **$c:** $(detail_line "$c")"; done
  echo ""
  echo "## What the gateway received"
  echo ""
  for c in $CASES; do echo "- **$c:** $(gateway_line "$c")"; done
} > "$RECORD"
echo "wrote $RECORD"
