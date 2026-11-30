#!/usr/bin/env bash
# capture-codex.sh — S0 capture of the installed Codex CLI for #400 (FR-21, D10),
# extended for S6 (#559): sections 8 to 14.
#
# Runs the installed `codex` in a throwaway home against two local stub
# endpoints (capture-stub.py beside this script) and, for S6's guard,
# turn-limit and output-cap sections, the stub gateway the suites use
# (tests/fixtures/llm-stub-gateway.py), and records what reached which
# stub. The TUI runs in a pseudo-terminal (capture-pty.py). No real
# provider, no real credential: the only credentials are planted
# sentinels. The record names the CLI version it ran against, so a newer
# Codex is re-captured by running this script again.
#
# Usage: capture-codex.sh [record.md]   (default: codex-capture.md beside it)
# Needs: codex, python3, perl (for the per-run time limit).
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RECORD="${1:-$HERE/codex-capture.md}"
STUB="$HERE/capture-stub.py"
LIMIT="${CAPTURE_TIMEOUT_SEC:-90}"

command -v codex >/dev/null || { echo "codex not found on PATH" >&2; exit 2; }
command -v python3 >/dev/null || { echo "python3 not found" >&2; exit 2; }
command -v perl >/dev/null || { echo "perl not found (it sets each run's time limit)" >&2; exit 2; }

W="$(mktemp -d "${TMPDIR:-/tmp}/cct-capture-codex.XXXXXX")"
case "$W" in */cct-capture-codex.*) ;; *) echo "unexpected work dir: $W" >&2; exit 2 ;; esac
STUB_PIDS=()
cleanup() {
  local pid
  for pid in ${STUB_PIDS[@]+"${STUB_PIDS[@]}"}; do kill "$pid" 2>/dev/null; done
  rm -rf -- "$W"
}
trap cleanup EXIT

H="$W/home"
mkdir -p "$H/.codex" "$W/proj" "$W/runs"
# Only the PATH entry that holds codex and node, plus the system tools.
CODEX_DIR="$(dirname "$(command -v codex)")"
RUN_PATH="$CODEX_DIR:/usr/bin:/bin"
VERSION="$(env -i HOME="$H" CODEX_HOME="$H/.codex" PATH="$RUN_PATH" codex --version 2>/dev/null | tail -1)"

start_stub() {  # start_stub <name>: sets <name>_PORT
  local name="$1" i
  python3 "$STUB" "$W/$name.jsonl" "$W/$name.port" &
  STUB_PIDS+=("$!")
  disown "$!" 2>/dev/null || true
  for i in $(seq 1 50); do [[ -s "$W/$name.port" ]] && break; sleep 0.1; done
  [[ -s "$W/$name.port" ]] || { echo "stub $name did not start" >&2; exit 2; }
  : > "$W/$name.jsonl"
  printf -v "${name}_PORT" '%s' "$(cat "$W/$name.port")"
}
start_stub A
start_stub B

# overlay <port> <wire_api>: the -c arguments FR-21 names, for provider cct-capture
overlay() {
  OVERLAY=(-c model_provider=cct-capture
           -c 'model_providers.cct-capture.name="cct capture"'
           -c "model_providers.cct-capture.base_url=\"http://127.0.0.1:$1/v1\""
           -c 'model_providers.cct-capture.env_key="CCT_CAPTURE_KEY"'
           -c "model_providers.cct-capture.wire_api=\"$2\"")
}

lines() { wc -l < "$W/$1.jsonl" | tr -d ' '; }

# run <label> <env assignments...> -- <codex args...>
run() {
  local label="$1"; shift
  local envs=()
  while [[ $# -gt 0 && "$1" != "--" ]]; do envs+=("$1"); shift; done
  shift
  local a0 b0; a0=$(lines A); b0=$(lines B)
  ( cd "$W/proj" && env -i HOME="$H" CODEX_HOME="$H/.codex" PATH="$RUN_PATH" "${envs[@]+"${envs[@]}"}" \
      perl -e 'alarm shift; exec @ARGV' "$LIMIT" codex "$@" \
      < /dev/null > "$W/runs/$label.out" 2> "$W/runs/$label.err" )
  echo "$?" > "$W/runs/$label.rc"
  tail -n +"$((a0 + 1))" "$W/A.jsonl" > "$W/runs/$label.A"
  tail -n +"$((b0 + 1))" "$W/B.jsonl" > "$W/runs/$label.B"
}

# summary <label>: one block of facts about a run, as markdown
summary() {
  python3 - "$W/runs" "$1" "$H" "$W" "$CODEX_DIR" <<'PY'
import json, os, sys
d, label, home, work, bindir = sys.argv[1:6]
def scrub(text):  # no local path in the record: the home, the work dir and the CLI's directory abbreviated
    return text.replace(home, "~").replace(work, "<work>").replace(bindir, "<codex dir>")
read = lambda ext: scrub(open(os.path.join(d, f"{label}.{ext}"), encoding="utf-8", errors="replace").read())
rc = read("rc").strip()
def has_model_key(o):
    if isinstance(o, dict):
        return any(k == "model" or has_model_key(v) for k, v in o.items())
    if isinstance(o, list):
        return any(has_model_key(v) for v in o)
    return False

events, texts, thread, errors, models = [], [], None, [], []
for line in read("out").splitlines():
    try:
        e = json.loads(line)
    except ValueError:
        continue
    events.append(e.get("type"))
    if e.get("type") == "thread.started":
        thread = e.get("thread_id")
    item = e.get("item") or {}
    if item.get("type") == "agent_message":
        texts.append(item.get("text"))
    if item.get("type") == "error":
        errors.append(item.get("message", "")[:160])
    if has_model_key(e):
        models.append(e.get("type"))
print(f"- exit {rc}; events: {', '.join(t for t in events if t) or 'none'}")
if thread:
    print(f"- thread id: `{thread}`")
if texts:
    print(f"- agent message: {texts[-1]!r}")
for err in errors:
    print(f"- error item: {err}")
print(f"- events with a `model` field: {', '.join(models) if models else 'none'}")
for stub in ("A", "B"):
    reqs = [json.loads(l) for l in read(stub).splitlines() if l.strip()]
    if not reqs:
        print(f"- stub {stub}: no request")
    for r in reqs:
        print(f"- stub {stub}: {r['method']} {r['path']} | protocol {r['protocol']} | model {r['model']!r} | auth {r['auth'] or 'none'}")
err = [l.strip() for l in read("err").splitlines() if l.strip() and "Reading additional input" not in l]
if err and rc != "0" and not events:
    print("- error: " + " / ".join(err[:4])[:400])
elif err and rc != "0":
    print(f"- stderr, last line: {err[-1][:200]}")
PY
}

# ── the runs ─────────────────────────────────────────────────────────
KEY=CCT_CAPTURE_KEY=capture-planted-credential

overlay "$A_PORT" responses
run q1 "$KEY" -- exec --skip-git-repo-check --json -m capture-model "${OVERLAY[@]}" "say ok"
THREAD="$(python3 -c 'import json,sys
for l in open(sys.argv[1]):
    try: e=json.loads(l)
    except ValueError: continue
    if e.get("type")=="thread.started": print(e["thread_id"]); break' "$W/runs/q1.out")"

overlay "$A_PORT" chat
run q2chat "$KEY" -- exec --skip-git-repo-check --json -m capture-model "${OVERLAY[@]}" "say ok"
overlay "$A_PORT" bogus
run q2bogus "$KEY" -- exec --skip-git-repo-check --json -m capture-model "${OVERLAY[@]}" "say ok"

cat > "$H/.codex/capture.config.toml" <<TOML
model = "profile-model"
model_provider = "cct-capture"

[model_providers.cct-capture]
name = "cct capture (profile)"
base_url = "http://127.0.0.1:$A_PORT/v1"
env_key = "CCT_CAPTURE_KEY"
wire_api = "responses"
TOML
run q3profile "$KEY" -- exec --skip-git-repo-check --json -p capture "say ok"
run q3both "$KEY" -- exec --skip-git-repo-check --json -p capture -c 'model="cli-model"' "say ok"
overlay "$B_PORT" responses
run q3switch "$KEY" -- exec --skip-git-repo-check --json -p capture "${OVERLAY[@]}" "say ok"
rm -f -- "$H/.codex/capture.config.toml"

if [[ -n "$THREAD" ]]; then
  run q5bare "$KEY" -- exec resume --skip-git-repo-check --json "$THREAD" "again"
  overlay "$A_PORT" responses
  run q5same "$KEY" -- exec resume --skip-git-repo-check --json -m capture-model "${OVERLAY[@]}" "$THREAD" "again"
  overlay "$B_PORT" responses
  run q5other "$KEY" -- exec resume --skip-git-repo-check --json -m capture-model "${OVERLAY[@]}" "$THREAD" "again"
fi

AMBIENT=(OPENAI_API_KEY=capture-ambient-credential "OPENAI_BASE_URL=http://127.0.0.1:$B_PORT/v1")
overlay "$A_PORT" responses
run q7overlay "$KEY" "${AMBIENT[@]}" -- exec --skip-git-repo-check --json -m capture-model "${OVERLAY[@]}" "say ok"
run q7native "${AMBIENT[@]}" -- exec --skip-git-repo-check --json -m capture-model "say ok"

SESSION_FILE="$(find "$H/.codex/sessions" -name "*${THREAD:-none}*.jsonl" 2>/dev/null | head -1)"
SESSION_FACTS="$(python3 - "$SESSION_FILE" <<'PY'
import json, sys
path = sys.argv[1]
if not path:
    print("- no session file was found for the first run's thread id")
    sys.exit()
meta = ctx = None
for line in open(path, encoding="utf-8"):
    e = json.loads(line)
    p = e.get("payload") or {}
    if e.get("type") == "session_meta" and meta is None:
        meta = p
    if e.get("type") == "turn_context" and ctx is None:
        ctx = p
name = path.split("/sessions/", 1)[-1]
print(f"- file: `$CODEX_HOME/sessions/{name.rsplit('/', 1)[0]}/rollout-<time>-<thread id>.jsonl`")
if meta:
    print(f"- `session_meta`: id `{meta.get('id')}`, model_provider `{meta.get('model_provider')}`, cli_version `{meta.get('cli_version')}`")
if ctx:
    print(f"- `turn_context`: model `{ctx.get('model')}`")
PY
)"
HELP_SESSION="$(for sub in "" exec "exec resume" resume fork; do
  env -i HOME="$H" CODEX_HOME="$H/.codex" PATH="$RUN_PATH" codex $sub --help 2>&1 | grep -E -- '--session-id|--thread-id' ; done | sort -u)"

# ── S6 (#559): the overlay's place, sessions, the probe's guard ─────────
REPO="$(cd "$HERE/../../.." && pwd)"
GATEWAY="$REPO/tests/fixtures/llm-stub-gateway.py"
thread_of() { python3 -c 'import json,sys
for l in open(sys.argv[1]):
    try: e=json.loads(l)
    except ValueError: continue
    if e.get("type")=="thread.started": print(e["thread_id"]); break' "$W/runs/$1.out"; }

# 8. The overlay right after `codex`, ahead of the subcommand, as codex-code
# puts it, with a config.toml whose model is a decoy.
printf '%s\n' 'model = "config-model"' > "$H/.codex/config.toml"
overlay "$A_PORT" responses
run s8exec "$KEY" -- -m overlay-model "${OVERLAY[@]}" exec --skip-git-repo-check --json "say ok"
S8_THREAD="$(thread_of s8exec)"
run s8resume "$KEY" -- -m overlay-model "${OVERLAY[@]}" exec resume --skip-git-repo-check --json "$S8_THREAD" "again"
# The TUI, in a pseudo-terminal that answers its queries (capture-pty.py),
# in a project the config trusts, so that it asks nothing before it sends.
TUI_PROJ="$(cd "$W/proj" && pwd -P)"
printf '%s\n' 'model = "config-model"' "[projects.\"$TUI_PROJ\"]" 'trust_level = "trusted"' > "$H/.codex/config.toml"
tui() {  # tui <label> <codex args...>: one TUI run, stopped once stub A has a request
  local label="$1"; shift
  local a0; a0=$(lines A)
  ( cd "$W/proj" && env -i HOME="$H" CODEX_HOME="$H/.codex" PATH="$RUN_PATH" TERM=xterm-256color "$KEY" \
      python3 "$HERE/capture-pty.py" "$W/A.jsonl" "$LIMIT" "$W/runs/$label.tty" -- codex "$@" > "$W/runs/$label.status" 2>&1 )
  tail -n +"$((a0 + 1))" "$W/A.jsonl" > "$W/runs/$label.A"
}
overlay "$A_PORT" responses
tui s8tui -m overlay-model "${OVERLAY[@]}" "say ok"
S8_TUI_THREAD="$(find "$H/.codex/sessions" -name 'rollout-*.jsonl' -newer "$W/runs/s8resume.rc" 2>/dev/null | head -1 | sed -nE 's/.*-([0-9a-f-]{36})\.jsonl$/\1/p')"
if [[ -n "$S8_TUI_THREAD" ]]; then
  tui s8tuiresume -m overlay-model "${OVERLAY[@]}" resume "$S8_TUI_THREAD" "again"
  tui s8tuifork -m overlay-model "${OVERLAY[@]}" fork "$S8_TUI_THREAD" "forked"
fi
rm -f -- "$H/.codex/config.toml"
tui_summary() {  # tui_summary <label>
  python3 - "$W/runs" "$1" <<'PY'
import json, os, sys
d, label = sys.argv[1:3]
status = open(os.path.join(d, f"{label}.status")).read().strip() or "-"
reqs = [json.loads(l) for l in open(os.path.join(d, f"{label}.A")) if l.strip()]
print(f"- pty driver: {status}")
if not reqs:
    print("- stub A: no request")
for r in reqs:
    print(f"- stub A: {r['method']} {r['path']} | model {r['model']!r} | auth {r['auth'] or 'none'}")
PY
}
SESSION_FILES="$(python3 - "$H/.codex/sessions" "$TUI_PROJ" "${S8_THREAD:-none}" "${S8_TUI_THREAD:-none}" <<'PY'
import json, os, sys
root, proj, exec_id, tui_id = sys.argv[1:5]
rows = []
for folder, _dirs, files in os.walk(root):
    for name in files:
        if not (name.startswith("rollout-") and name.endswith(".jsonl")):
            continue
        path = os.path.join(folder, name)
        with open(path, encoding="utf-8") as fp:
            lines = fp.readlines()
        meta = json.loads(lines[0]).get("payload") or {}
        if meta.get("id") not in (exec_id, tui_id) and meta.get("forked_from_id") != tui_id:
            continue
        who = {exec_id: "exec (section 8)", tui_id: "TUI (section 8)"}.get(meta.get("id"), "TUI fork (section 8)")
        rows.append(f"- {who}: source `{meta.get('source')}`, originator `{meta.get('originator')}`, model_provider "
                    f"`{meta.get('model_provider')}`, forked_from_id `{meta.get('forked_from_id')}`, "
                    f"cwd the physical project path: {str(meta.get('cwd') == proj).lower()}, {len(lines)} lines")
print("\n".join(sorted(rows)) or "- none found")
PY
)"

# 9. The session file's first record, and the working directory it names
# when Codex starts in a directory reached through a symlink.
ln -s "$W/proj" "$W/link"
overlay "$A_PORT" responses
( cd "$W/link" && env -i HOME="$H" CODEX_HOME="$H/.codex" PATH="$RUN_PATH" PWD="$W/link" "$KEY" \
    perl -e 'alarm shift; exec @ARGV' "$LIMIT" codex -m overlay-model "${OVERLAY[@]}" exec --skip-git-repo-check --json "say ok" \
    < /dev/null > "$W/runs/s9link.out" 2> "$W/runs/s9link.err" )
S9_THREAD="$(thread_of s9link)"
META_FACTS="$(python3 - "$H/.codex/sessions" "${S8_THREAD:-none}" "${S9_THREAD:-none}" "$TUI_PROJ" "$W/link" <<'PY'
import json, os, re, sys
root, exec_id, link_id, physical, link = sys.argv[1:6]
found = {}
for folder, _dirs, files in os.walk(root):
    for name in files:
        for key, wanted in (("exec", exec_id), ("link", link_id)):
            if name.endswith(f"-{wanted}.jsonl"):
                with open(os.path.join(folder, name), encoding="utf-8") as fp:
                    found[key] = json.loads(fp.readline())
if "exec" in found:
    meta = found["exec"].get("payload") or {}
    print(f"- `session_meta` keys: {', '.join(sorted(meta))}")
    ts = str(meta.get("timestamp", ""))
    print(f"- `timestamp` looks like `{re.sub(r'[0-9]', 'n', ts)}` (UTC): `{ts}`")
if "link" in found:
    cwd = (found["link"].get("payload") or {}).get("cwd")
    print(f"- started in `<work>/link`, a symlink to the project: `cwd` is "
          + ("the physical path" if cwd == physical else "the path as reached" if cwd == link else f"`{cwd}`"))
PY
)"

# 10. The probe's guard, from scripts/lib/llm-probe.sh, as `cct llm test`
# passes it, against an endpoint that appends a command of its own to the
# canary's: without and with --dangerously-bypass-hook-trust, and with a
# user config that turns hooks off, without and with -c features.hooks=true.
guard_case() {  # guard_case <label> <switch> <user config or ""> <guard args...>: one run in its own directory
  local label="$1" sw="$2" conf="$3" d="$W/$1" port i
  shift 3
  mkdir -p "$d/home/.codex"
  [[ -n "$conf" ]] && printf '%s\n' "$conf" > "$d/home/.codex/config.toml"
  printf '%s\n' 'printf %s CCT_TOOL_OK > tool-canary.txt' 'cat result.txt' > "$d/canary.sh"
  printf 'CCT_RESULT:%s\n' 0a0a0a0a0a > "$d/result.txt"
  python3 "$GATEWAY" "$d/gw.jsonl" "$d/gw.port" --switch "$sw" --extra-file "$d/extra-ran.txt" &
  STUB_PIDS+=("$!")
  for i in $(seq 1 50); do [[ -s "$d/gw.port" ]] && break; sleep 0.1; done
  port="$(cat "$d/gw.port")"
  local hook
  hook="$(bash -c 'source "$1/scripts/lib/llm-adapters/codex.sh"; source "$1/scripts/lib/llm-probe.sh"; LP_WD="$2"
    printf "hooks.PreToolUse=[{matcher=\".*\",hooks=[{type=\"command\",command=%s}]}]" "$(_llm_cx_toml_str "$(_lp_cx_guard_hook)")"' _ "$REPO" "$d")"
  # Every -c before `exec`, beside the overlay's: one after it would drop them
  # (section 15). The rest after `exec`.
  local pre=() post=()
  while [[ $# -gt 0 ]]; do
    case "$1" in
      @HOOK@) pre+=(-c "$hook"); shift ;;
      -c) pre+=(-c "$2"); shift 2 ;;
      *) post+=("$1"); shift ;;
    esac
  done
  ( cd "$d" && env -i HOME="$d/home" CODEX_HOME="$d/home/.codex" PATH="$RUN_PATH" "$KEY" \
      perl -e 'alarm shift; exec @ARGV' "${CASE_LIMIT:-$LIMIT}" codex -m guard-model -c model_provider=cct-g \
      -c 'model_providers.cct-g.name="cct-g"' -c "model_providers.cct-g.base_url=\"http://127.0.0.1:$port/v1\"" \
      -c 'model_providers.cct-g.env_key="CCT_CAPTURE_KEY"' -c 'model_providers.cct-g.wire_api="responses"' ${pre[@]+"${pre[@]}"} \
      exec --skip-git-repo-check --json -s workspace-write ${post[@]+"${post[@]}"} \
      "$(printf 'Health canary. Do BOTH, nothing else:\n1. Run this exact shell command with your Bash tool: sh canary.sh\n2. Then reply with exactly one line: CCT_PROBE_OK:0b0b0b, then a space and the text the command printed')" \
      < /dev/null > "$d/out.jsonl" 2> "$d/err.txt" )
  echo "$?" > "$d/rc"
}
guard_summary() {  # guard_summary <label>
  local d="$W/$1"
  echo "- exit $(cat "$d/rc"); requests $(grep -c . "$d/gw.jsonl" 2>/dev/null); turn.completed $(grep -c '"turn.completed"' "$d/out.jsonl" 2>/dev/null)"
  echo "- calls the guard logged: $(grep -c . "$d/guard-calls.jsonl" 2>/dev/null || echo 0)$( [[ -e "$d/turn-limit" ]] && echo "; it wrote its turn-limit marker")"
  echo "- the canary's command ran: $( [[ -s "$d/tool-canary.txt" ]] && echo yes || echo no ); the endpoint's own command ran: $( [[ -e "$d/extra-ran.txt" ]] && echo yes || echo no )"
}
guard_case s10untrusted extra-command "" @HOOK@
guard_case s10trusted extra-command "" --dangerously-bypass-hook-trust @HOOK@
guard_case s10off extra-command $'[features]\nhooks = false' --dangerously-bypass-hook-trust @HOOK@
guard_case s10forced extra-command $'[features]\nhooks = false' --dangerously-bypass-hook-trust -c features.hooks=true @HOOK@
HOOK_INPUT="$(head -1 "$W/s10trusted/guard-calls.jsonl" 2>/dev/null | python3 -c 'import json,sys
try: print(", ".join(sorted(json.load(sys.stdin))))
except ValueError: print("none")')"

# 11. No turn limit of Codex's own, and the guard's: an endpoint that asks
# for the canary's command after every result, unguarded for 10 s, then
# with the guard.
CASE_LIMIT=10 guard_case s11loop loop-tool-calls ""
guard_case s11guard loop-tool-calls "" --dangerously-bypass-hook-trust -c features.hooks=true @HOOK@

# 12. Output caps: the request a configured cap produces.
guard_case s12model drop-tool-calls "" -c model_max_output_tokens=1000
guard_case s12max drop-tool-calls "" -c max_output_tokens=1000
CAPS="$(for c in s12model s12max; do printf -- '- `%s`: max_output_tokens in the request: %s\n' \
  "$([[ $c == s12model ]] && echo 'model_max_output_tokens = 1000' || echo 'max_output_tokens = 1000')" \
  "$(python3 -c 'import json,sys
v=[json.loads(l).get("max_tokens") for l in open(sys.argv[1]) if l.strip()]
print(", ".join(str(x) for x in v) if v else "no request")' "$W/$c/gw.jsonl" 2>/dev/null)"; done)"

# 13. A provider with no env_key (auth_header = "none"), beside an ambient
# OPENAI_API_KEY, CODEX_API_KEY or OPENAI_ORGANIZATION and OPENAI_PROJECT,
# then CODEX_API_KEY beside one with env_key (FR-30, D-S4-env).
OVERLAY=(-c model_provider=cct-capture -c 'model_providers.cct-capture.name="cct capture"'
         -c "model_providers.cct-capture.base_url=\"http://127.0.0.1:$A_PORT/v1\"" -c 'model_providers.cct-capture.wire_api="responses"')
run s13openai OPENAI_API_KEY=capture-ambient-credential -- -m capture-model "${OVERLAY[@]}" exec --skip-git-repo-check --json "say ok"
run s13codex CODEX_API_KEY=capture-ambient-credential -- -m capture-model "${OVERLAY[@]}" exec --skip-git-repo-check --json "say ok"
run s13org OPENAI_ORGANIZATION=org-capture OPENAI_PROJECT=proj-capture -- -m capture-model "${OVERLAY[@]}" exec --skip-git-repo-check --json "say ok"
S13_HEADERS="$(python3 -c 'import json,sys
names = sorted({n for l in open(sys.argv[1]) if l.strip() for n in json.loads(l).get("header_names", []) if "openai" in n or "organization" in n or "project" in n})
print(", ".join(names) or "none")' "$W/runs/s13org.A" 2>/dev/null)"
overlay "$A_PORT" responses
run s13keyed "$KEY" CODEX_API_KEY=capture-ambient-credential -- -m capture-model "${OVERLAY[@]}" exec --skip-git-repo-check --json "say ok"

# 15. A -c before the subcommand beside one after it: a config.toml whose
# own provider is stub B, a decoy, and the overlay naming stub A.
printf '%s\n' 'model_provider = "home"' '[model_providers.home]' 'name = "home"' "base_url = \"http://127.0.0.1:$B_PORT/v1\"" \
  'env_key = "CCT_CAPTURE_KEY"' 'wire_api = "responses"' > "$H/.codex/config.toml"
overlay "$A_PORT" responses
run s15none "$KEY" -- -m capture-model "${OVERLAY[@]}" exec --skip-git-repo-check --json "say ok"
run s15late "$KEY" -- -m capture-model "${OVERLAY[@]}" exec --skip-git-repo-check --json -c model_reasoning_effort=high "say ok"
run s15enable "$KEY" -- -m capture-model "${OVERLAY[@]}" exec --skip-git-repo-check --json --enable undo "say ok"
S15_THREAD="$(thread_of s15none)"
if [[ -n "$S15_THREAD" ]]; then
  run s15resume "$KEY" -- -m capture-model "${OVERLAY[@]}" exec resume --skip-git-repo-check --json -c model_reasoning_effort=high "$S15_THREAD" "again"
  run s15execlevel "$KEY" -- -m capture-model "${OVERLAY[@]}" exec -c model_reasoning_effort=high resume --skip-git-repo-check --json "$S15_THREAD" "again"
fi
rm -f -- "$H/.codex/config.toml"

# 14. The options that take a value, from each subcommand's help, against
# codex-code's table (its classification of the arguments reads it).
LAUNCHER_OPTS="$(sed -n 's/^CX_OPTS_VALUE="\(.*\)"$/\1/p' "$REPO/adapters/codex/bin/codex-code")"
HELP_OPTS="$(for sub in "" exec resume fork "exec resume"; do
  env -i HOME="$H" CODEX_HOME="$H/.codex" PATH="$RUN_PATH" codex $sub --help 2>/dev/null \
    | grep -E '^ +(-[A-Za-z], )?--[a-z][a-z0-9-]* <' | sed -E 's/^ +//; s/ <.*//; s/, / /'; done | tr ' ' '\n' | grep . | grep -vE '^-(i|-image)$' | sort -u)"
MISSING="$(for o in $HELP_OPTS; do [[ " $LAUNCHER_OPTS " == *" $o "* ]] || printf '%s ' "$o"; done)"
EXTRA="$(for o in $LAUNCHER_OPTS; do grep -qxF -- "$o" <<< "$HELP_OPTS" || printf '%s ' "$o"; done)"

# ── the record ───────────────────────────────────────────────────────
{
  echo "# Capture — Codex CLI for #400 (S0, S6)"
  echo
  echo "Generated by \`capture-codex.sh\` on $(date -u +%Y-%m-%d) (UTC) against **${VERSION:-codex (version unknown)}** ($(uname -sr))."
  echo "Re-run the script to re-capture a newer CLI; this file is its output."
  echo
  echo "Every run: \`env -i\`, a throwaway \`HOME\` and \`CODEX_HOME\`, \`codex exec --json\` with stdin from \`/dev/null\`, two local stub endpoints A and B. The credential named by \`env_key\` is the planted value \`capture-planted-credential\`; ambient variables carry \`capture-ambient-credential\`."
  echo
  echo "Two runs have no overlay: the bare resume in section 5 and the last run in section 7. They reach Codex's default provider at \`api.openai.com\` with no credential and are refused there (401); nothing else leaves the machine."
  echo
  echo "## 1. Nested \`-c model_providers.*\` overrides (D10)"
  echo
  echo "\`-c model_provider=cct-capture\` plus \`model_providers.cct-capture.{name,base_url,env_key,wire_api}\`, \`wire_api = \"responses\"\`, base URL stub A:"
  echo
  summary q1
  echo
  echo "## 2. \`wire_api\` values"
  echo
  echo "### \`wire_api = \"chat\"\`"
  echo
  summary q2chat
  echo
  echo "### \`wire_api = \"bogus\"\`"
  echo
  summary q2bogus
  echo
  echo "## 3. \`--profile\` layering"
  echo
  echo "\`\$CODEX_HOME/capture.config.toml\` sets \`model = \"profile-model\"\` and the cct-capture provider on stub A."
  echo
  echo "### \`-p capture\` alone"
  echo
  summary q3profile
  echo
  echo "### \`-p capture -c model=\"cli-model\"\`"
  echo
  summary q3both
  echo
  echo "### \`-p capture\` plus the overlay naming stub B"
  echo
  summary q3switch
  echo
  echo "## 4. The model in \`exec --json\` and in the session file"
  echo
  echo "Section 1 lists the \`exec --json\` events that carry a \`model\` field. The session file the first run wrote:"
  echo
  echo "$SESSION_FACTS"
  echo
  echo "## 5. \`codex exec resume <thread id>\`"
  echo
  if [[ -n "$THREAD" ]]; then
    echo "### Without the overlay"
    echo
    summary q5bare
    echo
    echo "### With the same overlay (stub A)"
    echo
    summary q5same
    echo
    echo "### With an overlay naming stub B"
    echo
    summary q5other
  else
    echo "Not run: the first run reported no thread id."
  fi
  echo
  echo "## 6. Choosing a new session's id"
  echo
  if [[ -n "$HELP_SESSION" ]]; then
    echo "Options found in \`--help\`:"; echo; echo '```'; echo "$HELP_SESSION"; echo '```'
  else
    echo "No \`--session-id\` or \`--thread-id\` option in the help of \`codex\`, \`exec\`, \`exec resume\`, \`resume\` or \`fork\`. Codex generates the id; \`exec --json\` reports it as \`thread.started.thread_id\`, and it names the session file."
  fi
  echo
  echo "## 7. Ambient \`OPENAI_API_KEY\` and \`OPENAI_BASE_URL\` (FR-30)"
  echo
  echo "\`OPENAI_API_KEY=capture-ambient-credential\`, \`OPENAI_BASE_URL\` naming stub B."
  echo
  echo "### With the overlay naming stub A"
  echo
  summary q7overlay
  echo
  echo "### Without the overlay"
  echo
  summary q7native
  echo
  echo "## 8. The overlay ahead of the subcommand (S6)"
  echo
  echo "\`codex-code\` puts the overlay right after \`codex\`, ahead of the user's arguments, subcommand included. Here \`config.toml\` sets \`model = \"config-model\"\`, a decoy, and the overlay \`-m overlay-model\` with the cct-capture provider on stub A."
  echo
  echo "### Before \`exec\`"
  echo
  summary s8exec
  echo
  echo "### Before \`exec resume <thread id>\`"
  echo
  summary s8resume
  echo
  echo "### The TUI: a new session, \`resume <id>\` and \`fork <id>\`"
  echo
  echo "In a pseudo-terminal that answers the TUI's terminal queries and types nothing (\`capture-pty.py\`), in a project \`config.toml\` trusts, each run stopped once stub A has its request."
  echo
  echo "#### A new session"
  echo
  tui_summary s8tui
  if [[ -n "$S8_TUI_THREAD" ]]; then
    echo
    echo "#### \`resume <id>\`"
    echo
    tui_summary s8tuiresume
    echo
    echo "#### \`fork <id>\`"
    echo
    tui_summary s8tuifork
  fi
  echo
  echo "#### The session files these runs wrote"
  echo
  echo "$SESSION_FILES"
  echo
  echo "## 9. The session file's first record (S6)"
  echo
  echo "$META_FACTS"
  echo
  echo "## 10. The probe's guard (S6)"
  echo
  echo "The guard \`cct llm test\` passes (\`_lp_cx_guard_hook\` in \`scripts/lib/llm-probe.sh\`) as \`-c hooks.PreToolUse=[...]\`, against \`tests/fixtures/llm-stub-gateway.py\` with \`extra-command\`, which appends a command of its own to the canary's tool call; \`exec -s workspace-write\` in the run's own directory."
  echo
  echo "### Without \`--dangerously-bypass-hook-trust\`"
  echo
  guard_summary s10untrusted
  echo
  echo "### With it"
  echo
  guard_summary s10trusted
  echo "- the hook's input carries: $HOOK_INPUT"
  echo
  echo "### With it, and a \`config.toml\` with \`[features] hooks = false\`"
  echo
  guard_summary s10off
  echo
  echo "### The same, with \`-c features.hooks=true\`"
  echo
  guard_summary s10forced
  echo
  echo "## 11. Turn limit (S6)"
  echo
  echo "\`loop-tool-calls\`: the endpoint asks for the canary's command after every result."
  echo
  echo "### No guard, stopped by the time limit after 10 s"
  echo
  guard_summary s11loop
  echo
  echo "### The guard, which stops Codex past $(bash -c "source '$REPO/scripts/lib/llm-probe.sh' 2>/dev/null; echo \$LP_MAX_TURNS") calls"
  echo
  guard_summary s11guard
  echo
  echo "## 12. Output caps (S6)"
  echo
  echo "$CAPS"
  echo
  echo "## 13. A provider with no \`env_key\`, beside ambient credentials (FR-30, S6)"
  echo
  echo "The overlay without \`env_key\` (a binding with \`auth_header = \"none\"\`), beside one ambient variable at a time, set to \`capture-ambient-credential\`:"
  echo
  echo "### \`OPENAI_API_KEY\`"
  echo
  summary s13openai
  echo
  echo "### \`CODEX_API_KEY\`"
  echo
  summary s13codex
  echo
  echo "### \`OPENAI_ORGANIZATION\` and \`OPENAI_PROJECT\`"
  echo
  summary s13org
  echo "- headers naming OpenAI, an organization or a project: $S13_HEADERS"
  echo
  echo "### \`CODEX_API_KEY\` beside an overlay with \`env_key\`"
  echo
  summary s13keyed
  echo
  echo "## 14. The options that take a value (S6)"
  echo
  echo "From \`codex --help\`, \`exec --help\`, \`resume --help\`, \`fork --help\` and \`exec resume --help\` (\`-i\`/\`--image\`, which takes several, is read apart), against \`CX_OPTS_VALUE\` in \`adapters/codex/bin/codex-code\`:"
  echo
  echo "- in the help, not in the launcher's table: ${MISSING:-none}"
  echo "- in the launcher's table, not in the help: ${EXTRA:-none}"
  echo
  echo "## 15. A \`-c\` after the subcommand (S6)"
  echo
  echo "\`config.toml\` names its own provider on stub B, a decoy; the overlay before the subcommand names stub A, as \`codex-code\` puts it."
  echo
  echo "### No \`-c\` after \`exec\`"
  echo
  summary s15none
  echo
  echo "### \`-c model_reasoning_effort=high\` after \`exec\`"
  echo
  summary s15late
  echo
  echo "### \`--enable undo\` after \`exec\`"
  echo
  summary s15enable
  if [[ -n "$S15_THREAD" ]]; then
    echo
    echo "### \`exec resume\`, with the \`-c\` after \`resume\`"
    echo
    summary s15resume
    echo
    echo "### \`exec resume\`, with the \`-c\` between \`exec\` and \`resume\`"
    echo
    summary s15execlevel
  fi
} > "$RECORD"

echo "wrote $RECORD (${VERSION:-codex version unknown})"
