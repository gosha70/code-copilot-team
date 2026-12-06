#!/usr/bin/env bash
# capture-kiro-v3.sh — S8 capture of a session on Kiro's v3 engine for #400
# (FR-17, FR-18; slice S8, #566). kiro-cli 3.8.1 runs interactive chat on
# its v3 engine by default and headless runs on v2 (`kiro-cli chat --help`,
# kiro-capture.md section 0), and every session capture-kiro.sh starts is a
# v2 session. This starts one on v3, headless (`--agent-engine v3`), then
# resumes it by id with another `--model` and no engine option, as a
# restored `kiro-code --resume-id` does, and records where Kiro keeps it and
# what it records: whether a v3 session is matched as a v2 one is.
#
# It runs the real `kiro-cli` with the owner's own login and sends two short
# prompts under that account, from a fresh project directory, only when
# asked to, with --use-my-login. The record never names the account, and
# its paths are abbreviated. Each run has a time limit. The session stays
# in Kiro's own list, for that fresh directory.
#
# Usage: capture-kiro-v3.sh --use-my-login [record.md]   (default: kiro-v3-capture.md beside it)
# Needs: kiro-cli (logged in), python3, perl.
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ "${1:-}" != "--use-my-login" ]]; then
  echo "capture-kiro-v3.sh sends prompts to Kiro's service under your own login; run it with --use-my-login to agree" >&2
  exit 2
fi
shift
RECORD="${1:-$HERE/kiro-v3-capture.md}"
LIMIT="${CAPTURE_TIMEOUT_SEC:-120}"
M1="${CAPTURE_KIRO_MODEL:-claude-sonnet-4.5}"
M2="${CAPTURE_KIRO_MODEL2:-claude-haiku-4.5}"

command -v kiro-cli >/dev/null || { echo "kiro-cli not found on PATH" >&2; exit 2; }
command -v python3 >/dev/null || { echo "python3 not found" >&2; exit 2; }
command -v perl >/dev/null || { echo "perl not found (it sets each run's time limit)" >&2; exit 2; }

W="$(mktemp -d "${TMPDIR:-/tmp}/cct-capture-kiro-v3.XXXXXX")"
case "$W" in */cct-capture-kiro-v3.*) ;; *) echo "unexpected work dir: $W" >&2; exit 2 ;; esac
trap 'rm -rf -- "$W"' EXIT
P="$W/proj"
mkdir -p "$P" "$W/runs"
P="$(cd "$P" && pwd -P)"
WP="$(cd "$W" && pwd -P)"
APP="$HOME/Library/Application Support/kiro-cli"
VERSION="$(perl -e 'alarm shift; exec @ARGV' 30 kiro-cli --version < /dev/null 2>/dev/null | tail -1)"

if ! perl -e 'alarm shift; exec @ARGV' 30 kiro-cli whoami < /dev/null > /dev/null 2>&1; then
  echo "kiro-cli is not logged in (kiro-cli whoami failed): log in first, then run this again" >&2
  exit 2
fi

run() {  # <label> <kiro-cli args...>: one run from the fresh project, stdin closed
  local label="$1"; shift
  ( cd "$P" && perl -e 'alarm shift; exec @ARGV' "$LIMIT" kiro-cli "$@" < /dev/null \
      > "$W/runs/$label.out" 2> "$W/runs/$label.err" )
  echo "$?" > "$W/runs/$label.rc"
}

shown() {  # <label>: the run's exit, and its output's first lines, paths abbreviated
  python3 - "$W/runs" "$1" "$HOME" "$W" "$WP" <<'PY'
import json, os, re, sys
d, label, home, work, workp = sys.argv[1:6]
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
        what, cap = "lines", 8
    if lines:
        print(f"- {'stdout' if name == 'out' else 'stderr'} ({what}, {len(lines)} lines{', the first %d' % cap if len(lines) > cap else ''}):")
        print("  ```")
        for l in lines[:cap]:
            print("  " + scrub(l)[:240])
        print("  ```")
PY
}

json_ids() {  # <label> <python expression over `data`>
  python3 - "$W/runs/$1.out" "$2" <<'PY'
import json, sys
try:
    data = json.loads(open(sys.argv[1]).read() or "null")
    print(eval(sys.argv[2], {"data": data}) or "")
except Exception:
    print("")
PY
}

# where <session-id>: every file of Kiro's that names the session, by name or
# by content (its runtime directories left out), and what a JSON file records
where() {
  python3 - "$1" "$HOME" "$HOME/.kiro" "$APP" <<'PY'
import json, os, sys
sid, home = sys.argv[1:3]
roots = sys.argv[3:]
skip = {"kas", "bun", "node", "node_modules", "knowledge_bases", "logs"}
hits = []
for root in roots:
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d not in skip]
        for fn in fns:
            f = os.path.join(dp, fn)
            try:
                if sid in fn or sid.encode() in open(f, "rb").read():
                    hits.append(f)
            except OSError:
                pass
if not hits:
    print("- no file of Kiro's names the session, by name or by content")
project = os.environ.get("CAPTURE_PROJECT")
for f in sorted(hits):
    print(f"- `{f.replace(home, '~').replace(sid, '<id>')}`")
    name = os.path.basename(f)
    try:
        if name == "session.json":
            meta = json.load(open(f))
            print(f"  - keys: {', '.join(sorted(meta.keys()))}")
            print(f"  - id: `{str(meta.get('id')).replace(sid, '<id>')}`; createdAt: `{meta.get('createdAt')}`; lastModifiedAt: `{meta.get('lastModifiedAt')}`")
            print(f"  - workspacePaths is [the project]: {meta.get('workspacePaths') == [project]}; rootPaths is [the project]: {meta.get('rootPaths') == [project]}")
            print(f"  - modelId: `{meta.get('modelId')}`; modelNamedBy: `{json.dumps(meta.get('modelNamedBy'))}`")
        elif name == "messages.jsonl":
            types = [((json.loads(l).get("payload") or {}).get("type")) for l in open(f) if l.strip()]
            print(f"  - each record's payload.type: {', '.join(str(t) for t in types)}")
        else:
            print("  - (an index of Kiro's: named only)")
    except (OSError, ValueError) as err:
        print(f"  - unreadable: {err.__class__.__name__}")
PY
}

run v1new chat --no-interactive --agent-engine v3 --model "$M1" "Reply with exactly one line: CCT_KIRO_V3"
run v1list chat --list-sessions -f json
SID="$(json_ids v1list '[s["sessionId"] for env in data for s in env.get("sessions", [])][0]')"
if [[ -n "$SID" ]]; then
  CAPTURE_PROJECT="$P" where "$SID" > "$W/where1.md"
  run v2resume chat --model "$M2" --resume-id "$SID" --no-interactive "Reply with exactly one line: CCT_KIRO_V3_AGAIN"
  run v2list chat --list-sessions -f json
  CAPTURE_PROJECT="$P" where "$SID" > "$W/where2.md"
fi

{
  echo "# Capture — a Kiro v3 session for #400 (S8)"
  echo
  echo "Generated by \`capture-kiro-v3.sh --use-my-login\` on $(date -u +%Y-%m-%d) (UTC) against **${VERSION:-kiro-cli, version unknown}** ($(uname -sr)), with the owner's own login, from a fresh project directory (\`<work>/proj\`). Each run's stdin is closed, and each is cut off after ${LIMIT}s. No account detail is kept."
  echo
  echo "## 1. A new session on v3: \`chat --no-interactive --agent-engine v3 --model $M1\`"
  echo
  shown v1new
  echo
  echo "### \`chat --list-sessions -f json\` after it"
  echo
  shown v1list
  echo "- the session id taken from it: \`${SID:-none}\`"
  echo
  if [[ -n "$SID" ]]; then
    echo "### Where Kiro keeps it"
    echo
    cat "$W/where1.md"
    echo
    echo "## 2. A resume by id, as a restored launch passes it: \`chat --model $M2 --resume-id <id> --no-interactive\`"
    echo
    shown v2resume
    echo
    echo "### \`chat --list-sessions -f json\` after it"
    echo
    shown v2list
    echo
    echo "### Where Kiro keeps it, after both"
    echo
    cat "$W/where2.md"
  fi
} > "$RECORD"

echo "wrote $RECORD (${VERSION:-kiro-cli version unknown})"
