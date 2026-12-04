#!/usr/bin/env bash
# capture-codex-provider-id.sh — a provider id per launch, on the installed
# Codex CLI (#400 S6, #559; the review of 62a29c4 and the owner's ruling of
# 2026-12-03).
#
# Runs the installed `codex` in a throwaway home against a local stub
# endpoint (capture-stub.py beside this script): an `exec` session and a TUI
# session (capture-pty.py), each behind a provider id of its own,
# cct-capture-<id>; then the exec session resumed with that id and with
# cct-capture, and forked in the TUI behind a third id (the review of
# ed86e29). It records what each session file's first record names, and
# what reached the stub. Nothing leaves the machine: every run has the
# overlay, and the only credential is a planted sentinel.
#
# Usage: capture-codex-provider-id.sh [record.md]
#        (default: codex-provider-id-capture.md beside it)
# Needs: codex, python3, perl (for the per-run time limit).
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RECORD="${1:-$HERE/codex-provider-id-capture.md}"
LIMIT="${CAPTURE_TIMEOUT_SEC:-90}"

command -v codex >/dev/null || { echo "codex not found on PATH" >&2; exit 2; }
command -v python3 >/dev/null || { echo "python3 not found" >&2; exit 2; }
command -v perl >/dev/null || { echo "perl not found (it sets each run's time limit)" >&2; exit 2; }

W="$(mktemp -d "${TMPDIR:-/tmp}/cct-capture-pid.XXXXXX")"
case "$W" in */cct-capture-pid.*) ;; *) echo "unexpected work dir: $W" >&2; exit 2 ;; esac
STUB_PID=""
cleanup() { [[ -n "$STUB_PID" ]] && kill "$STUB_PID" 2>/dev/null; rm -rf -- "$W"; }
trap cleanup EXIT

H="$W/home"
mkdir -p "$H/.codex" "$W/proj" "$W/runs"
PROJ="$(cd "$W/proj" && pwd -P)"
# The TUI asks to trust a project it has not seen; this one is trusted.
printf '%s\n' "[projects.\"$PROJ\"]" 'trust_level = "trusted"' > "$H/.codex/config.toml"
CODEX_DIR="$(dirname "$(command -v codex)")"
RUN_PATH="$CODEX_DIR:/usr/bin:/bin"
KEY=CCT_CAPTURE_KEY=capture-planted-credential
VERSION="$(env -i HOME="$H" CODEX_HOME="$H/.codex" PATH="$RUN_PATH" codex --version 2>/dev/null | tail -1)"

python3 "$HERE/capture-stub.py" "$W/A.jsonl" "$W/A.port" &
STUB_PID=$!
disown "$STUB_PID" 2>/dev/null || true
for i in $(seq 1 50); do [[ -s "$W/A.port" ]] && break; sleep 0.1; done
[[ -s "$W/A.port" ]] || { echo "the stub did not start" >&2; exit 2; }
: > "$W/A.jsonl"
PORT="$(cat "$W/A.port")"
lines() { wc -l < "$W/A.jsonl" | tr -d ' '; }

P_EXEC="cct-capture-10000000-0000-4000-8000-000000000001"
P_TUI="cct-capture-20000000-0000-4000-8000-000000000002"
P_FORK="cct-capture-30000000-0000-4000-8000-000000000003"
overlay() {  # overlay <provider id>: the -c arguments a launch gives Codex
  OVERLAY=(-c "model_provider=$1" -c "model_providers.$1.name=\"cct capture\""
           -c "model_providers.$1.base_url=\"http://127.0.0.1:$PORT/v1\""
           -c "model_providers.$1.env_key=\"CCT_CAPTURE_KEY\"" -c "model_providers.$1.wire_api=\"responses\"")
}
run() {  # run <label> <codex args...>: exit status and the stub's new requests
  local label="$1" a0; shift; a0=$(lines)
  ( cd "$W/proj" && env -i HOME="$H" CODEX_HOME="$H/.codex" PATH="$RUN_PATH" "$KEY" \
      perl -e 'alarm shift; exec @ARGV' "$LIMIT" codex "$@" < /dev/null > "$W/runs/$label.out" 2> "$W/runs/$label.err" )
  echo "$? $(( $(lines) - a0 ))" > "$W/runs/$label.rc"
}
thread_of() {  # thread_of <label>: the thread id `exec --json` reported
  python3 -c 'import json, sys
for l in open(sys.argv[1]):
    e = json.loads(l) if l.strip().startswith("{") else {}
    if e.get("type") == "thread.started": print(e["thread_id"]); break' "$W/runs/$1.out" 2>/dev/null
}

overlay "$P_EXEC"
run exec -m capture-model "${OVERLAY[@]}" exec --skip-git-repo-check --json "say ok"
THREAD="$(thread_of exec)"
if [[ -n "$THREAD" ]]; then
  run resume-own -m capture-model "${OVERLAY[@]}" exec resume --skip-git-repo-check --json "$THREAD" "again"
  overlay cct-capture
  run resume-binding -m capture-model "${OVERLAY[@]}" exec resume --skip-git-repo-check --json "$THREAD" "again"
fi
overlay "$P_TUI"
a0=$(lines)
( cd "$W/proj" && env -i HOME="$H" CODEX_HOME="$H/.codex" PATH="$RUN_PATH" TERM=xterm-256color "$KEY" \
    python3 "$HERE/capture-pty.py" "$W/A.jsonl" "$LIMIT" "$W/runs/tui.tty" -- codex -m capture-model "${OVERLAY[@]}" "say ok" \
    > "$W/runs/tui.status" 2>&1 )
echo "$(( $(lines) - a0 ))" > "$W/runs/tui.requests"
# A fork of the exec session, in the TUI, behind a provider id of its own.
if [[ -n "$THREAD" ]]; then
  overlay "$P_FORK"
  a0=$(lines)
  ( cd "$W/proj" && env -i HOME="$H" CODEX_HOME="$H/.codex" PATH="$RUN_PATH" TERM=xterm-256color "$KEY" \
      python3 "$HERE/capture-pty.py" "$W/A.jsonl" "$LIMIT" "$W/runs/fork.tty" -- codex -m capture-model "${OVERLAY[@]}" fork "$THREAD" "forked" \
      > "$W/runs/fork.status" 2>&1 )
  echo "$(( $(lines) - a0 ))" > "$W/runs/fork.requests"
fi

FILES="$(python3 - "$H/.codex/sessions" "$THREAD" <<'PY'
import glob, json, os, sys
root, thread = sys.argv[1], sys.argv[2]
for f in sorted(glob.glob(os.path.join(root, "*", "*", "*", "rollout-*.jsonl")), key=os.path.getmtime):
    first = open(f).readline()
    meta = (json.loads(first).get("payload") or {}) if first.strip().startswith("{") else {}
    if meta.get("id") == thread:
        which = "the `exec` session"
    elif meta.get("forked_from_id") == thread:
        which = "its fork, `forked_from_id` the `exec` session's"
    else:
        which = "the TUI session"
    print(f"- {which}: `model_provider` = `{meta.get('model_provider')}`, its file's records: {sum(1 for l in open(f) if l.strip())}")
PY
)"
rc_of() { [[ -f "$W/runs/$1.rc" ]] && read -r a b < "$W/runs/$1.rc" && echo "exit $a, stub requests $b" || echo "not run"; }

{
  echo "# Capture — a provider id per launch, Codex CLI (#400 S6)"
  echo
  echo "Generated by \`capture-codex-provider-id.sh\` on $(date -u +%Y-%m-%d) (UTC) against **${VERSION:-codex version unknown}** ($(uname -sr))."
  echo "Re-run the script to re-capture a newer CLI; this file is its output."
  echo
  echo "Every run: \`env -i\`, a throwaway \`HOME\` and \`CODEX_HOME\`, a trusted scratch project, one local stub endpoint behind the provider id each run names, the credential named by \`env_key\` a planted sentinel. Nothing leaves the machine."
  echo
  echo "## The runs"
  echo
  echo "- \`exec\`, behind \`$P_EXEC\`: $(rc_of exec)"
  echo "- \`exec resume <its id>\` with the same provider id: $(rc_of resume-own)"
  echo "- \`exec resume <its id>\` with \`cct-capture\`: $(rc_of resume-binding)"
  echo "- the TUI, behind \`$P_TUI\`, stopped once the stub had its request: stub requests $(cat "$W/runs/tui.requests" 2>/dev/null)"
  echo "- \`fork <its id>\` in the TUI, behind \`$P_FORK\`, stopped once the stub had its request: stub requests $(cat "$W/runs/fork.requests" 2>/dev/null || echo 'not run')"
  echo
  echo "## What each session file's first record names, after every run"
  echo
  echo "${FILES:-(no session files)}"
} > "$RECORD"

echo "wrote $RECORD (${VERSION:-codex version unknown})"
