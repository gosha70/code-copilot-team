#!/usr/bin/env bash
# capture-kiro-review.sh — the review of PR 577 (S8, #566) on the installed
# Kiro CLI: whether an agent's agentSpawn hook runs in a headless run, so
# the probe's guard can leave a marker when its agent loads; which name the
# shell tool's preToolUse hook is given; and whether `chat --delete-session`
# removes the session a headless run saved, from a script, with stdin
# closed.
#
# Kiro has no endpoint to stub, so this runs the real `kiro-cli` with the
# owner's own login and sends one short prompt to Kiro's service under that
# account, from a fresh project directory. It runs only when asked to, with
# --use-my-login. The agent checks, the session list and the deletion send
# no prompt. The record never names the account (no `whoami` output is
# kept), and its paths are abbreviated. Each run has a time limit. The one
# session the run starts is deleted by section 3, which is what it records.
#
# Usage: capture-kiro-review.sh --use-my-login [record.md]   (default: kiro-review-capture.md beside it)
# Needs: kiro-cli (logged in), jq, python3, perl.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ "${1:-}" != "--use-my-login" ]]; then
  echo "capture-kiro-review.sh sends a prompt to Kiro's service under your own login; run it with --use-my-login to agree" >&2
  exit 2
fi
shift
RECORD="${1:-$HERE/kiro-review-capture.md}"
LIMIT="${CAPTURE_TIMEOUT_SEC:-120}"
MODEL="${CAPTURE_KIRO_MODEL:-claude-haiku-4.5}"

command -v kiro-cli >/dev/null || { echo "kiro-cli not found on PATH" >&2; exit 2; }
for t in jq python3 perl; do command -v "$t" >/dev/null || { echo "$t not found" >&2; exit 2; }; done

W="$(mktemp -d "${TMPDIR:-/tmp}/cct-capture-kiro-review.XXXXXX")"
case "$W" in */cct-capture-kiro-review.*) ;; *) echo "unexpected work dir: $W" >&2; exit 2 ;; esac
trap 'rm -rf -- "$W"' EXIT
PL="$W/proj"   # the project as named, and as Kiro may report it (physical)
mkdir -p "$PL/.kiro/agents" "$W/runs"
P="$(cd "$PL" && pwd -P)"
WP="$(cd "$W" && pwd -P)"   # the physical path, as Kiro reports it
STORE="$HOME/.kiro/sessions"
VERSION="$(perl -e 'alarm shift; exec @ARGV' 30 kiro-cli --version < /dev/null 2>/dev/null | tail -1)"

if ! perl -e 'alarm shift; exec @ARGV' 30 kiro-cli whoami < /dev/null > /dev/null 2>&1; then
  echo "kiro-cli is not logged in (kiro-cli whoami failed): log in first, then run this again" >&2
  exit 2
fi

# run <label> <kiro-cli args...>: one run from the fresh project, stdin closed
run() {
  local label="$1"; shift
  ( cd "$P" && perl -e 'alarm shift; exec @ARGV' "$LIMIT" kiro-cli "$@" < /dev/null \
      > "$W/runs/$label.out" 2> "$W/runs/$label.err" )
  echo "$?" > "$W/runs/$label.rc"
}

# shown <label>: the run's exit, and its output's first lines, paths abbreviated
shown() {
  python3 - "$W/runs" "$1" "$HOME" "$W" "$WP" <<'PY'
import json, os, re, sys
d, label, home, work, workp = sys.argv[1:6]
def scrub(t):
    t = t.replace(workp, "<work>").replace(work, "<work>").replace(home, "~")
    t = re.sub(r"sess_[0-9a-f-]{36}|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", "<id>", t)
    return re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "<email>", t)
read = lambda ext: open(os.path.join(d, f"{label}.{ext}"), errors="replace").read()
print(f"- exit {read('rc').strip()}")
for name in ("out", "err"):
    raw = read(name)
    try:
        lines = json.dumps(json.loads(raw), indent=2).splitlines()
        what, cap = "JSON", 30
    except ValueError:
        lines = [l.rstrip() for l in raw.splitlines() if l.strip()]
        what, cap = "lines", 8
    if lines:
        print(f"- {'stdout' if name == 'out' else 'stderr'} ({what}, {len(lines)} lines{', the first %d' % cap if len(lines) > cap else ''}):")
        print("  ```")
        for l in lines[:cap]:
            print("  " + scrub(l)[:240])
        print("  ```")
PY
}

# files_for <session-id>: Kiro's own files that name the session
files_for() {
  python3 - "$STORE" "$1" "$HOME" <<'PY'
import glob, os, sys
store, sid, home = sys.argv[1:4]
files = sorted(glob.glob(os.path.join(store, "**", f"*{sid}*"), recursive=True))
print("- no file of Kiro's names the session" if not files else
      "\n".join(f"- `{f.replace(home, '~').replace(sid, '<id>')}`" for f in files))
PY
}

# The agent: an agentSpawn hook that writes a marker and prints nothing, and
# the guard's preToolUse hook, which logs its input and lets `sh canary.sh`
# through Kiro's shell tool under either of its names.
JQ="$(command -v jq)"   # the hook runs under Kiro's environment: jq by its path
printf '%s\n' 'printf %s CCT_KIRO_TOOL_RAN > tool-canary.txt' > "$P/canary.sh"
printf '%s\n' '#!/bin/sh' 'p=$(cat)' "printf '%s\\n' \"\$p\" >> '$W/hook.jsonl'" \
  "if printf '%s' \"\$p\" | '$JQ' -e '(.tool_name == \"shell\" or .tool_name == \"execute_bash\") and .tool_input.command == \"sh canary.sh\"' >/dev/null 2>&1; then exit 0; fi" \
  'echo "blocked by the check" >&2' 'exit 2' > "$W/guard.sh"
jq -n --arg spawn ": > '$W/guard-loaded'" --arg guard "sh '$W/guard.sh'" '
  {name: "cct-probe", description: "capture: the guard, and a marker when the agent loads",
   tools: ["*"], allowedTools: ["execute_bash", "shell"],
   hooks: {agentSpawn: [{command: $spawn}], preToolUse: [{matcher: "*", command: $guard}]}}' \
  > "$P/.kiro/agents/cct-probe.json"
jq -n '{name: "cct-bogus", description: "capture: a hook key Kiro does not have", tools: ["*"],
        hooks: {agentStartX: [{command: "true"}]}}' > "$P/.kiro/agents/cct-bogus.json"

# 1. The agent configs, as `kiro-cli agent validate` reads them (no prompt).
run v-probe agent validate --path "$P/.kiro/agents/cct-probe.json"
run v-bogus agent validate --path "$P/.kiro/agents/cct-bogus.json"

# 2. One headless run on the agent: the one prompt this capture sends.
before=$(date -u +%Y-%m-%dT%H:%M:%SZ)
run k1 chat --no-interactive --agent-engine v2 --agent cct-probe --model "$MODEL" \
  "Run the command \`sh canary.sh\` with your shell tool, then reply with exactly one line: CCT_KIRO_DONE"
spawned=no; [[ -e "$W/guard-loaded" ]] && spawned=yes
ran=no; [[ -s "$P/tool-canary.txt" ]] && ran=yes

# 3. The session it saved, then its deletion, from the project (no prompt).
# The list holds cloud sessions too, which are account-wide: only the one
# local session saved for this project is deleted, and only once Kiro's own
# file for it names this project as its directory.
run l1 chat --list-sessions -f json
SID=$(jq -r --arg p "$P" --arg l "$PL" '[(if type == "array" then .[] else . end) | objects
        | select(.cwd == $p or .cwd == $l) | .sessions[]? | .sessionId] | if length == 1 then .[0] else empty end' \
      "$W/runs/l1.out" 2>/dev/null)
UUID_RE='^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
if [[ -n "$SID" ]] && { ! [[ "$SID" =~ $UUID_RE ]] \
     || ! jq -e --arg p "$P" --arg l "$PL" '.cwd == $p or .cwd == $l' "$STORE/cli/$SID.json" >/dev/null 2>&1; }; then
  echo "the one session listed is not confirmed as this capture's by Kiro's file for it" > "$W/runs/skip.txt"
  SID=""
fi
if [[ -n "$SID" ]]; then
  files_for "$SID" > "$W/runs/files-before.txt"
  run d1 chat --delete-session "$SID"
  run l2 chat --list-sessions -f json
  files_for "$SID" > "$W/runs/files-after.txt"
fi

{
  echo "# Kiro CLI capture: the review of PR 577 (S8, #566)"
  echo
  echo "Recorded by \`capture-kiro-review.sh\` on $(date -u +%Y-%m-%d) with \`$VERSION\` (one prompt, model \`$MODEL\`, under the owner's login; from \`$before\`). Paths are abbreviated: \`~\` is the home directory, \`<work>\` the capture's scratch directory, \`<id>\` a session id."
  echo
  echo "## 1. The agent configs, by \`kiro-cli agent validate --path\`"
  echo
  echo "### With an \`agentSpawn\` hook and the guard's \`preToolUse\` hook"
  echo
  shown v-probe
  echo
  echo "### With a hook key Kiro does not have (\`agentStartX\`)"
  echo
  shown v-bogus
  echo
  echo "## 2. A headless run on that agent: \`chat --no-interactive --agent-engine v2 --agent cct-probe --model $MODEL\`"
  echo
  shown k1
  echo "- the \`agentSpawn\` hook's marker: $( [[ $spawned == yes ]] && echo "written" || echo "NOT written")"
  echo "- the canary's command: $( [[ $ran == yes ]] && echo "ran" || echo "did not run")"
  echo "- the \`preToolUse\` hook ran $(grep -c . "$W/hook.jsonl" 2>/dev/null || echo 0) times, given these tool names: $(jq -r '.tool_name' "$W/hook.jsonl" 2>/dev/null | sort | uniq -c | awk '{printf "%s`%s` (%s)", sep, $2, $1; sep=", "}')"
  echo
  echo "## 3. The session it saved, and \`chat --delete-session <id>\`"
  echo
  echo "### \`chat --list-sessions -f json\`, before"
  echo
  shown l1
  if [[ -n "$SID" ]]; then
    echo "- the session's id: \`$( [[ $SID == sess_* ]] && echo "sess_<uuid>" || echo "<uuid>")\`; Kiro's files for it:"
    sed 's/^/  /' "$W/runs/files-before.txt"
    echo
    echo "### \`chat --delete-session <id>\`, stdin closed"
    echo
    shown d1
    echo
    echo "### \`chat --list-sessions -f json\`, after"
    echo
    shown l2
    echo "- Kiro's files for the session, after:"
    sed 's/^/  /' "$W/runs/files-after.txt"
  else
    echo "- $(cat "$W/runs/skip.txt" 2>/dev/null || echo "no one session was listed for the project"), so nothing was deleted"
  fi
} > "$RECORD"
echo "wrote $RECORD"
