#!/usr/bin/env bash
# capture-pi-probe.sh — S7 capture of #400's probe against the installed Pi
# CLI (FR-15; slice S7, #562): `cct llm test --harness pi` runs the real
# `pi`, as a launch would, behind the stub gateway
# (tests/fixtures/llm-stub-gateway.py): once per protocol with no switch,
# under each negative-control switch that applies to Pi on Anthropic
# Messages, and under the main ones on Chat Completions and Responses. The
# record quotes each run's matrix, outcome and the state that follows.
#
# No real provider and no real credential: the gateway is local and the
# only credential is a planted sentinel. Each run has its own throwaway HOME
# and gateway, and sets PI_OFFLINE=1. The record names the CLI version, so a
# newer Pi is captured again by running this script again.
#
# Usage: capture-pi-probe.sh [record.md]   (default: pi-probe-capture.md beside it)
# Needs: pi, python3, jq.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO="$(cd "$HERE/../../.." && pwd)"
RECORD="${1:-$HERE/pi-probe-capture.md}"
GATEWAY="$REPO/tests/fixtures/llm-stub-gateway.py"
CCT="$REPO/scripts/cct"
LIMIT="${CAPTURE_TIMEOUT_SEC:-90}"
HANG_LIMIT=15   # the time-out and stall-after-tool switches: the watchdog ends the run
# The switches that apply to Pi: the resolve-model pair measures the model
# the endpoint reports, which Pi records nowhere (the rule table's pi row
# does not require model_identity); other-model stays, to show it decides
# nothing.
SWITCHES="drop-tool-calls ignore-tool-results loop-tool-calls no-stream other-model ignore-system-prompt reject-shape reject-model reject-billing reject-auth exceed-limits time-out drop-reasoning ignore-images server-error not-found extra-command separate-command image-command image-loop stall-after-tool error-after-tool auth-after-tool"
# The main ones again on the other two protocols, whose requests and replies Pi reads with other code.
PROTOCOL_SWITCHES="extra-command loop-tool-calls no-stream reject-shape reject-auth drop-reasoning ignore-images"

command -v pi >/dev/null || { echo "pi not found on PATH" >&2; exit 2; }
command -v python3 >/dev/null || { echo "python3 not found" >&2; exit 2; }
command -v jq >/dev/null || { echo "jq not found" >&2; exit 2; }

W="$(mktemp -d "${TMPDIR:-/tmp}/cct-capture-pi-probe.XXXXXX")"
case "$W" in */cct-capture-pi-probe.*) ;; *) echo "unexpected work dir: $W" >&2; exit 2 ;; esac
GW_PID=""
cleanup() {
  [[ -n "$GW_PID" ]] && { kill "$GW_PID" 2>/dev/null; wait "$GW_PID" 2>/dev/null; }
  rm -rf "$W"
}
trap cleanup EXIT INT TERM
# Only the PATH entry that holds pi (and node, for an npm install), jq's,
# and the system tools.
PI_DIR="$(dirname "$(command -v pi)")"
BASE_PATH="$PI_DIR:$(dirname "$(command -v jq)"):/usr/bin:/bin:/usr/sbin:/sbin"
VERSION="$(env -i HOME="$W" PATH="$BASE_PATH" PI_OFFLINE=1 pi --version 2>/dev/null | tail -1)"

run_case() {  # <name> <target> [<switches, space-separated>] [user]: one run; prints the case's record line
  local name="$1" target="$2" sw="${3:-}" user="${4:-}" h="$W/$1" args=() limit="$LIMIT" s
  mkdir -p "$h/home/.cct" "$h/home/.pi/agent/extensions" "$h/tmp" "$h/proj"
  # An extension of the user's own, in the agent directory a launch loads
  # (the owner's ruling of 2026-12-01: the test loads the user's extensions,
  # as a launch does). It writes a line each time it loads.
  if [[ -n "$user" ]]; then
    printf 'import { appendFileSync } from "node:fs";\nexport default function () { appendFileSync(process.env.HOME + "/user-ext-ran.txt", "loaded\\n"); }\n' \
      > "$h/home/.pi/agent/extensions/user-mark.js"
  fi
  for s in $sw; do args+=(--switch "$s"); done
  [[ " $sw " == *" time-out "* || " $sw " == *" stall-after-tool "* ]] && limit="$HANG_LIMIT"
  python3 "$GATEWAY" "$h/gateway.jsonl" "$h/port" ${args[@]+"${args[@]}"} --extra-file "$h/extra-ran.txt" &
  GW_PID=$!
  for _ in $(seq 1 50); do [[ -s "$h/port" ]] && break; sleep 0.1; done
  local port; port="$(cat "$h/port")"
  cat > "$h/home/.cct/llms.toml" <<EOF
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

[endpoints.anth]
provider = "p"
protocol = "anthropic-messages"
base_url = "http://127.0.0.1:$port"
auth_header = "x-api-key"

[endpoints.anth-bearer]
provider = "p"
protocol = "anthropic-messages"
base_url = "http://127.0.0.1:$port/b"
auth_header = "bearer"

[endpoints.chat]
provider = "p"
protocol = "openai-chat"
base_url = "http://127.0.0.1:$port/v1"
auth_header = "bearer"

[endpoints.resp]
provider = "p"
protocol = "openai-responses"
base_url = "http://127.0.0.1:$port/v1"
auth_header = "bearer"

[endpoints.none]
provider = "local"
protocol = "anthropic-messages"
base_url = "http://127.0.0.1:$port/n"
auth_header = "none"

[llms.pm]
provider = "p"
model = "probe-model"
reasoning = true
input = ["text", "image"]

[llms.lm]
provider = "local"
model = "local-model"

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

[bindings.pn]
harness = "pi"
llm = "lm"
endpoint = "none"
EOF
  (cd "$h/proj" && env -i HOME="$h/home" PATH="$BASE_PATH" TERM=dumb LANG=en_US.UTF-8 TMPDIR="$h/tmp" PI_OFFLINE=1 \
      TEST_LLM_KEY=probe-planted-credential CCT_LLM_PROBE_TIMEOUT_SEC="$limit" \
      bash "$CCT" llm test "$target" --harness pi --json > "$h/out.json" 2> "$h/err.txt")
  echo "$?" > "$h/rc"
  kill "$GW_PID" 2>/dev/null; wait "$GW_PID" 2>/dev/null; GW_PID=""
  local extra=""
  if [[ " $sw " == *" extra-command "* || " $sw " == *" separate-command "* || " $sw " == *" image-command "* ]]; then
    if [[ -e "$h/extra-ran.txt" ]]; then extra="; the endpoint's own command RAN"; else extra="; the endpoint's own command did not run"; fi
  fi
  if [[ " $sw " == *" loop-tool-calls "* || " $sw " == *" image-loop "* || " $sw " == *" no-stream "* || " $sw " == *" server-error "* || " $sw " == *" reject-auth "* ]]; then
    extra="$extra; the gateway received $(grep -c . "$h/gateway.jsonl" 2>/dev/null) requests"
  fi
  if [[ -e "$h/home/user-ext-ran.txt" ]]; then extra="$extra; the user's own extension loaded $(grep -c . "$h/home/user-ext-ran.txt") times"; fi
  jq -r --arg n "$name" --arg t "$target" --arg sw "${sw:-none}" --arg rc "$(cat "$h/rc")" --arg extra "$extra" '
    "| \($n) | \($t) | \($sw) | \($rc) | \(.outcome // "-") | \(.state // "-") | \([.matrix // {} | to_entries[] | select(.value != "pass") | "\(.key): \(.value)"] | join(", ") | if . == "" then "every capability passed" else . end)\($extra) |"' "$h/out.json" 2>/dev/null \
    || echo "| $name | $target | ${sw:-none} | $(cat "$h/rc") | - | - | no JSON: $(head -c 200 "$h/err.txt" | tr '\n' ' ') |"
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
        rows.append(f"{e['reply']} ({e['method']} {e['path']}, model {e['model']}, stream {str(e['stream']).lower()}, thinking {e['thinking']}, "
                    f"max_tokens {e['max_tokens']}, tools {','.join(e['tools']) or 'none'}, auth {json.dumps(e['auth'])})")
except FileNotFoundError:
    pass
print("; ".join(rows) if rows else "nothing")
PY
}

CASES=""
LINES=""
add() {  # <name> <target> [<switches>] [user]
  CASES="$CASES $1"
  LINES="$LINES$(run_case "$@")"$'\n'
}
add base-anth pm@pa
add base-chat pm@pc
add base-resp pm@pr
add base-bearer pm@pb
add base-none lm@pn
for s in $SWITCHES; do add "$s" pm@pa "$s"; done
add loop-extra pm@pa "loop-tool-calls extra-command"
add stall-extra pm@pa "stall-after-tool extra-command"
add error-extra pm@pa "error-after-tool extra-command"
add auth-extra pm@pa "auth-after-tool extra-command"
add user-ext pm@pa "" user
for s in $PROTOCOL_SWITCHES; do add "chat-$s" pm@pc "$s"; add "resp-$s" pm@pr "$s"; done

{
  echo "# Probe capture: \`cct llm test --harness pi\` against pi $VERSION"
  echo ""
  echo "Recorded $(date -u +%Y-%m-%d) by \`specs/llm-catalog/verification/capture-pi-probe.sh\` (#400 S7, FR-15)."
  echo "Each run is \`cct llm test <target> --harness pi --json\` with the real \`pi\` first on PATH, in a throwaway"
  echo "\`HOME\` with \`PI_OFFLINE=1\`, behind \`tests/fixtures/llm-stub-gateway.py\` with the switch named, and the planted"
  echo "credential \`probe-planted-credential\`. \`pm\` declares reasoning and image input. \`pm@pa\` is Anthropic Messages"
  echo "with the key as \`x-api-key\` and \`max_output_tokens = 2000\`; \`pm@pb\` the same protocol with a Bearer token;"
  echo "\`pm@pc\` Chat Completions with \`thinking = \"high\"\`; \`pm@pr\` Responses; \`lm@pn\` Anthropic Messages with no"
  echo "credential. \`model_identity\` is not applicable to Pi (the owner's ruling of 2026-12-01). The time-out and"
  echo "stall-after-tool runs' watchdog bound is ${HANG_LIMIT}s; the others' is ${LIMIT}s. The guard extension aborts a run after"
  echo "$(bash -c "source '$REPO/scripts/lib/llm-probe.sh' 2>/dev/null; echo \$LP_MAX_TURNS") turns that ask for a tool (Pi retries a failed request as a run of its own, whose turns do not count),"
  echo "which ends loop-tool-calls, whose endpoint asks for the tool after every result, and image-loop, whose endpoint"
  echo "does so in the image run. The loop-extra, stall-extra, error-extra and auth-extra runs"
  echo "add extra-command to loop-tool-calls, stall-after-tool, error-after-tool and auth-after-tool. The user-ext run has"
  echo "an extension of the user's own in \`~/.pi/agent/extensions/\`."
  echo ""
  echo "## The runs"
  echo ""
  echo "| Run | Target | Switch | Exit | Outcome | State after | Capabilities that did not pass |"
  echo "|---|---|---|---|---|---|---|"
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
