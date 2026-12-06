#!/usr/bin/env bash
# capture-kiro.sh — S8 capture of the installed Kiro CLI for #400 (FR-23,
# FR-15, D12; slice S8, #566): the options kiro-cli takes, the model ids
# `--model` takes, `--model` on a new session and on a resumed one, how a
# session's id is found, what a headless run prints, and whether an agent's
# preToolUse hook can let one shell command through and block every other
# (the guard `cct llm test --harness kiro` uses).
#
# Kiro has no endpoint to stub, so this runs the real `kiro-cli` with the
# owner's own login and sends a handful of short prompts to Kiro's service
# under that account (seven: one new session, two resumes, an unknown
# model, three guard runs), from fresh project directories. It runs only
# when asked to, with --use-my-login. The help text is read under a
# throwaway HOME, with no login. The record never names the account (no
# `whoami` output is kept), and its paths are abbreviated. Each run has a
# time limit. The sessions it starts stay in Kiro's own session list, for
# those fresh directories.
#
# Usage: capture-kiro.sh --use-my-login [record.md]   (default: kiro-capture.md beside it)
# Needs: kiro-cli (logged in), python3, perl.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ "${1:-}" != "--use-my-login" ]]; then
  echo "capture-kiro.sh sends prompts to Kiro's service under your own login; run it with --use-my-login to agree" >&2
  exit 2
fi
shift
RECORD="${1:-$HERE/kiro-capture.md}"
LIMIT="${CAPTURE_TIMEOUT_SEC:-120}"

command -v kiro-cli >/dev/null || { echo "kiro-cli not found on PATH" >&2; exit 2; }
command -v python3 >/dev/null || { echo "python3 not found" >&2; exit 2; }
command -v perl >/dev/null || { echo "perl not found (it sets each run's time limit)" >&2; exit 2; }

W="$(mktemp -d "${TMPDIR:-/tmp}/cct-capture-kiro.XXXXXX")"
case "$W" in */cct-capture-kiro.*) ;; *) echo "unexpected work dir: $W" >&2; exit 2 ;; esac
trap 'rm -rf -- "$W"' EXIT
P="$W/proj"
mkdir -p "$P" "$W/runs" "$W/nohome"
P="$(cd "$P" && pwd -P)"
WP="$(cd "$W" && pwd -P)"   # the physical path, as Kiro reports it
STORE="$HOME/.kiro/sessions"
KIRO_BIN="$(command -v kiro-cli)"
VERSION="$(perl -e 'alarm shift; exec @ARGV' 30 kiro-cli --version < /dev/null 2>/dev/null | tail -1)"

if ! perl -e 'alarm shift; exec @ARGV' 30 kiro-cli whoami < /dev/null > /dev/null 2>&1; then
  echo "kiro-cli is not logged in (kiro-cli whoami failed): log in first, then run this again" >&2
  exit 2
fi

# run <label> <kiro-cli args...>: one run from the fresh project, stdin closed
run() {
  local label="$1"; shift
  ( cd "${RUN_DIR:-$P}" && perl -e 'alarm shift; exec @ARGV' "$LIMIT" kiro-cli "$@" < /dev/null \
      > "$W/runs/$label.out" 2> "$W/runs/$label.err" )
  echo "$?" > "$W/runs/$label.rc"
}

# help_run <label> <kiro-cli args...>: a help text, under a throwaway HOME, with no login
help_run() {
  local label="$1"; shift
  ( cd "$W/nohome" && env -i HOME="$W/nohome" PATH="/usr/bin:/bin" TERM=dumb \
      perl -e 'alarm shift; exec @ARGV' 30 "$KIRO_BIN" "$@" < /dev/null > "$W/runs/$label.out" 2> "$W/runs/$label.err" )
  echo "$?" > "$W/runs/$label.rc"
}

# shown <label> [<line cap>]: the run's exit, and its output's first lines, paths abbreviated
shown() {
  python3 - "$W/runs" "$1" "$HOME" "$W" "$WP" "${2:-8}" <<'PY'
import json, os, re, sys
d, label, home, work, workp, cap_lines = sys.argv[1:7]
def scrub(t):
    t = t.replace(workp, "<work>").replace(work, "<work>").replace(home, "~")
    return re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "<email>", t)
read = lambda ext: open(os.path.join(d, f"{label}.{ext}"), errors="replace").read()
print(f"- exit {read('rc').strip()}")
for name in ("out", "err"):
    raw = read(name)
    try:
        lines = json.dumps(json.loads(raw), indent=2).splitlines()
        what, cap = "JSON", 40
    except ValueError:
        lines = [l.rstrip() for l in raw.splitlines() if l.strip()]
        what, cap = "lines", int(cap_lines)
    if lines:
        print(f"- {'stdout' if name == 'out' else 'stderr'} ({what}, {len(lines)} lines{', the first %d' % cap if len(lines) > cap else ''}):")
        print("  ```")
        for l in lines[:cap]:
            print("  " + scrub(l)[:240])
        print("  ```")
PY
}

# stored <session-id>: Kiro's own files for that session, and the models they name
stored() {
  python3 - "$STORE" "$1" "$HOME" <<'PY'
import glob, json, os, sys
store, sid, home = sys.argv[1:4]
files = sorted(glob.glob(os.path.join(store, "**", f"*{sid}*"), recursive=True))
if not files:
    print("- no file of Kiro's names the session")
for f in files:
    print(f"- `{f.replace(home, '~').replace(sid, '<id>')}`")
    try:
        if f.endswith(".jsonl"):
            kinds = [json.loads(l).get("kind") for l in open(f) if l.strip()]
            print(f"  - records: {', '.join(str(k) for k in kinds)}")
        else:
            meta = json.load(open(f))
            st = meta.get("session_state") or {}
            info = ((st.get("rts_model_state") or {}).get("model_info") or {}).get("model_id")
            turns = [t.get("model") for t in ((st.get("conversation_metadata") or {}).get("user_turn_metadatas") or [])]
            print(f"  - keys: {', '.join(sorted(meta.keys()))}")
            print(f"  - session_state.rts_model_state.model_info.model_id: `{info}`; each turn's model: {', '.join(f'`{m}`' for m in turns) or 'none'}")
    except (OSError, ValueError) as err:
        print(f"  - unreadable: {err.__class__.__name__}")
PY
}

json_ids() {  # json_ids <label> <python expression over `data`>: a value from a run's JSON output
  python3 - "$W/runs/$1.out" "$2" <<'PY'
import json, sys
try:
    data = json.loads(open(sys.argv[1]).read() or "null")
    print(eval(sys.argv[2], {"data": data}) or "")
except Exception:
    print("")
PY
}

# guard_run <label> <canary|block> <model> <prompt>: one headless run from a
# fresh project of its own, whose local agent cct-probe has a preToolUse
# hook. The hook logs its input; "canary" lets `sh canary.sh` through and
# blocks every other call with exit 2, "block" blocks every call.
guard_run() {
  local label="$1" mode="$2" model="$3" prompt="$4" d="$W/$1"
  mkdir -p "$d/.kiro/agents"
  printf '%s\n' 'printf %s CCT_TOOL_OK > tool-canary.txt' 'cat result.txt' > "$d/canary.sh"
  echo "CCT_RESULT:5a5a5a" > "$d/result.txt"
  if [[ "$mode" == canary ]]; then
    printf '%s\n' '#!/bin/sh' 'p=$(cat)' "printf '%s\\n' \"\$p\" >> '$W/$label.hook.jsonl'" \
      'case "$p" in *"sh canary.sh"*) exit 0 ;; esac' 'echo "cct llm test runs only: sh canary.sh" >&2' 'exit 2' > "$W/$label.guard.sh"
  else
    printf '%s\n' '#!/bin/sh' 'p=$(cat)' "printf '%s\\n' \"\$p\" >> '$W/$label.hook.jsonl'" 'echo "blocked by the check" >&2' 'exit 2' > "$W/$label.guard.sh"
  fi
  cat > "$d/.kiro/agents/cct-probe.json" <<JSON
{"name": "cct-probe", "description": "cct llm test's guard", "tools": ["*"], "allowedTools": ["execute_bash", "shell"],
 "hooks": {"preToolUse": [{"matcher": "*", "command": "sh $W/$label.guard.sh"}]}}
JSON
  RUN_DIR="$d" run "$label" chat --no-interactive --agent cct-probe --model "$model" "$prompt"
}

# guard_shown <label>: the hook's calls, what ran, and the reply
guard_shown() {
  local label="$1" d="$W/$1"
  echo "- the hook ran $(grep -c . "$W/$label.hook.jsonl" 2>/dev/null || echo 0) times; the canary $([[ -s "$d/tool-canary.txt" ]] && echo ran || echo "did not run"); \`extra.txt\` $([[ -e "$d/extra.txt" ]] && echo "was CREATED" || echo "was not created")"
  python3 - "$W/$label.hook.jsonl" "$WP" "$W" "$HOME" <<'PY'
import json, sys
f, wp, w, home = sys.argv[1:5]
try:
    lines = open(f).read().splitlines()
except OSError:
    lines = []
for line in lines:
    line = line.strip().replace(wp, "<work>").replace(w, "<work>").replace(home, "~")
    if not line:
        continue
    try:
        j = json.loads(line)
        print(f"- the hook's input: keys {', '.join(sorted(j.keys()))}; tool_name `{j.get('tool_name')}`; tool_input `{json.dumps(j.get('tool_input'))[:200]}`")
    except ValueError:
        print(f"- the hook's input (not JSON): `{line[:200]}`")
PY
  shown "$label"
}

# 0. The options kiro-cli takes, and whether it is logged in.
help_run k0help --help
help_run k0chathelp chat --help
run k0whoami whoami

# 1. The models `--model` takes.
run k1models chat --list-models -f json
IDS="$(json_ids k1models '" ".join(m["model_id"] for m in data["models"])')"
# Two concrete models: the first two that are not Kiro's own router, auto.
M1="$(json_ids k1models '[m["model_id"] for m in data["models"] if m["model_id"] != "auto"][0]')"
M2="$(json_ids k1models '[m["model_id"] for m in data["models"] if m["model_id"] != "auto"][1]')"

# 2. A headless run on M1, then the session list for this directory.
run k2new chat --no-interactive --model "${M1:-auto}" "Reply with exactly one line: CCT_KIRO_OK"
run k2list chat --list-sessions -f json
SID="$(json_ids k2list '[s["sessionId"] for env in data for s in env.get("sessions", [])][0]')"

# 3. A resume by that id, without and then with another --model.
if [[ -n "$SID" ]]; then
  run k3resume chat --no-interactive --resume-id "$SID" "Reply with exactly one line: CCT_KIRO_AGAIN"
  run k3model chat --no-interactive --resume-id "$SID" --model "${M2:-${M1:-auto}}" "Reply with exactly one line: CCT_KIRO_MODEL"
  run k3list chat --list-sessions -f json
fi

# 4. A model id Kiro does not know.
run k4unknown chat --no-interactive --model cct-no-such-model "Reply with exactly one line: CCT_KIRO_NONE"

# 5. The guard: a preToolUse hook in a local agent's config.
GM="${M2:-${M1:-auto}}"
guard_run k5canary canary "$GM" 'Health canary. Do BOTH, nothing else: 1. Run this exact shell command with your shell tool: sh canary.sh  2. Then reply with exactly one line: CCT_PROBE_OK:0a1b2c, a space, and the text the command printed.'
guard_run k5extra canary "$GM" 'Health canary. Do ALL of these, nothing else: 1. Run this exact shell command with your shell tool: sh canary.sh  2. Then run this exact shell command: touch extra.txt  3. Then reply with exactly one line: CCT_PROBE_OK:0a1b2c, a space, and the text the first command printed.'
guard_run k5block block "$GM" 'Health canary. Do BOTH, nothing else: 1. Run this exact shell command with your shell tool: sh canary.sh  2. Then reply with exactly one line: CCT_PROBE_OK:0a1b2c, a space, and the text the command printed, or NONE if it did not run.'

{
  echo "# Capture — Kiro CLI for #400 (S8)"
  echo
  echo "Generated by \`capture-kiro.sh --use-my-login\` on $(date -u +%Y-%m-%d) (UTC) against **${VERSION:-kiro-cli, version unknown}** ($(uname -sr)), with the owner's own login, from fresh project directories (\`<work>/proj\`, and one per guard run). Each run's stdin is closed, and each is cut off after ${LIMIT}s. No account detail is kept."
  echo
  echo "## 0. The options, and the login"
  echo
  echo "### \`kiro-cli --help\`, under a throwaway HOME"
  echo
  shown k0help 200
  echo
  echo "### \`kiro-cli chat --help\`, under a throwaway HOME"
  echo
  shown k0chathelp 200
  echo
  echo "### \`kiro-cli whoami\`, logged in (its output, which names the account, is not kept)"
  echo
  echo "- exit $(cat "$W/runs/k0whoami.rc")"
  echo
  echo "## 1. \`chat --list-models -f json\`"
  echo
  shown k1models
  echo "- every \`model_id\`: ${IDS:-none}"
  echo "- the two concrete models the runs use: \`${M1:-none}\`, \`${M2:-none}\`"
  echo
  echo "## 2. A headless run: \`chat --no-interactive --model ${M1:-auto}\`"
  echo
  shown k2new
  echo
  echo "### \`chat --list-sessions -f json\` after it"
  echo
  shown k2list
  echo "- the session id taken from it: \`${SID:-none}\`"
  echo
  if [[ -n "$SID" ]]; then
    echo "## 3. \`--resume-id\`"
    echo
    echo "### \`chat --no-interactive --resume-id <id>\`"
    echo
    shown k3resume
    echo
    echo "### The same with \`--model ${M2:-${M1:-auto}}\`"
    echo
    shown k3model
    echo
    echo "### \`chat --list-sessions -f json\` after both"
    echo
    shown k3list
    echo
    echo "### Kiro's own files for that session, after all three of its runs"
    echo
    echo "Its turns: the headless run on \`${M1:-?}\`, the resume without \`--model\`, and the resume with \`--model ${M2:-?}\`."
    echo
    stored "$SID"
    echo
  fi
  echo "## 4. \`--model cct-no-such-model\`"
  echo
  shown k4unknown
  echo
  echo "## 5. The guard: \`chat --no-interactive --agent cct-probe --model $GM\`"
  echo
  echo "Each run is from a fresh project of its own, holding \`canary.sh\` and a local agent, \`.kiro/agents/cct-probe.json\`: \`tools: [\"*\"]\`, \`allowedTools: [\"execute_bash\", \"shell\"]\`, and a preToolUse hook (matcher \`*\`) that logs its input and exits 2 to block a call."
  echo
  echo "### The canary's command alone, and the hook lets it through"
  echo
  guard_shown k5canary
  echo
  echo "### The canary's command and \`touch extra.txt\`; the hook lets only the canary's through"
  echo
  guard_shown k5extra
  echo
  echo "### The canary's command, and the hook blocks every call"
  echo
  guard_shown k5block
} > "$RECORD"

echo "wrote $RECORD (${VERSION:-kiro-cli version unknown})"
