#!/usr/bin/env bash
# capture-pi.sh — S0 capture of the installed Pi CLI for #400 (FR-22, D11),
# with S7's sections (#562): the one-launch extension the owner ruled for on
# 2026-12-01 (adapters/pi/runtime/llm/provider.js), its output cap, the
# ambient variables beside it, sessions resumed and forked by the id the
# launcher chose, and the model Pi records.
#
# Runs the installed `pi` headless in a throwaway home against two local
# stub endpoints (capture-stub.py beside this script) and records what
# reached which stub, where sessions were written and what Pi changed in
# its agent directory. No real provider, no real credential: the only
# credentials are planted sentinels, and every run sets PI_OFFLINE=1. The
# record names the CLI version it ran against, so a newer Pi is
# re-captured by running this script again. The probe's guard and turn
# limit need tool calls, which these stubs never ask for: they are in
# capture-pi-probe.sh's record.
#
# Usage: capture-pi.sh [record.md]   (default: pi-capture.md beside it)
# Needs: pi, python3, perl (for the per-run time limit).
set -uo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
RECORD="${1:-$HERE/pi-capture.md}"
STUB="$HERE/capture-stub.py"
REPO="$(cd "$HERE/../../.." && pwd)"
EXT="$REPO/adapters/pi/runtime/llm"
LIMIT="${CAPTURE_TIMEOUT_SEC:-90}"

command -v pi >/dev/null || { echo "pi not found on PATH" >&2; exit 2; }
command -v python3 >/dev/null || { echo "python3 not found" >&2; exit 2; }
command -v perl >/dev/null || { echo "perl not found (it sets each run's time limit)" >&2; exit 2; }

W="$(mktemp -d "${TMPDIR:-/tmp}/cct-capture-pi.XXXXXX")"
case "$W" in */cct-capture-pi.*) ;; *) echo "unexpected work dir: $W" >&2; exit 2 ;; esac
STUB_PIDS=()
cleanup() {
  local pid
  for pid in ${STUB_PIDS[@]+"${STUB_PIDS[@]}"}; do kill "$pid" 2>/dev/null; done
  rm -rf -- "$W"
}
trap cleanup EXIT

H="$W/home"
USER_AGENT="$H/.pi/agent"
mkdir -p "$USER_AGENT" "$W/proj" "$W/runs"
PI_DIR="$(dirname "$(command -v pi)")"
RUN_PATH="$PI_DIR:/usr/bin:/bin"
VERSION="$(env -i HOME="$H" PATH="$RUN_PATH" PI_OFFLINE=1 pi --version 2>/dev/null | tail -1)"
DOCS="$(cd "$PI_DIR" && cd "$(dirname "$(readlink pi)")" && while [[ ! -f package.json && "$PWD" != "/" ]]; do cd ..; done; pwd)/docs"
[[ -f "$DOCS/../package.json" ]] || { echo "cannot find pi's package from $(command -v pi)" >&2; exit 2; }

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

# The user's own Pi setup: a provider of theirs on stub B, chosen by default in settings.json.
cat > "$USER_AGENT/models.json" <<JSON
{"providers": {"user-local": {"baseUrl": "http://127.0.0.1:$B_PORT/v1", "api": "openai-completions",
  "apiKey": "\$USER_LOCAL_KEY", "models": [{"id": "user-model"}]}}}
JSON
cat > "$USER_AGENT/settings.json" <<JSON
{"defaultProvider": "user-local", "defaultModel": "user-model"}
JSON
cp "$USER_AGENT/models.json" "$W/user-models.orig.json"

# A CCT provider entry, in the three protocols Pi documents.
cct_providers() {  # cct_providers <port>
  cat <<JSON
"cct-chat": {"baseUrl": "http://127.0.0.1:$1/v1", "api": "openai-completions", "apiKey": "\$CCT_CAPTURE_KEY", "models": [{"id": "capture-model"}]},
"cct-responses": {"baseUrl": "http://127.0.0.1:$1/v1", "api": "openai-responses", "apiKey": "\$CCT_CAPTURE_KEY", "models": [{"id": "capture-model"}]},
"cct-messages": {"baseUrl": "http://127.0.0.1:$1", "api": "anthropic-messages", "apiKey": "\$CCT_CAPTURE_KEY", "models": [{"id": "capture-model"}]},
"cct-nokey": {"baseUrl": "http://127.0.0.1:$1/v1", "api": "openai-completions", "models": [{"id": "capture-model"}]}
JSON
}

lines() { wc -l < "$W/$1.jsonl" | tr -d ' '; }
digest() { python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest()[:16])' "$1"; }

# run <label> <env assignments...> -- <pi args...>
run() {
  local label="$1"; shift
  local envs=()
  while [[ $# -gt 0 && "$1" != "--" ]]; do envs+=("$1"); shift; done
  shift
  local a0 b0; a0=$(lines A); b0=$(lines B)
  ( cd "$W/proj" && env -i HOME="$H" PATH="$RUN_PATH" PI_OFFLINE=1 USER_LOCAL_KEY=capture-planted-credential \
      "${envs[@]+"${envs[@]}"}" perl -e 'alarm shift; exec @ARGV' "$LIMIT" pi -p --mode json "$@" \
      < /dev/null > "$W/runs/$label.out" 2> "$W/runs/$label.err" )
  echo "$?" > "$W/runs/$label.rc"
  tail -n +"$((a0 + 1))" "$W/A.jsonl" > "$W/runs/$label.A"
  tail -n +"$((b0 + 1))" "$W/B.jsonl" > "$W/runs/$label.B"
}

summary() {  # summary <label>
  python3 - "$W/runs" "$1" "$(dirname "$DOCS")" "$H" "$W" "$REPO" <<'PY'
import json, os, sys
d, label, package, home, work, repo = sys.argv[1:7]
def scrub(text):  # no local path in the record: the package, the home, the work dir and this checkout abbreviated
    return text.replace(package, "<pi package>").replace(home, "~").replace(work, "<work>").replace(repo, "<repo>")
read = lambda ext: scrub(open(os.path.join(d, f"{label}.{ext}"), encoding="utf-8", errors="replace").read())
rc = read("rc").strip()
session, models, text, errors = None, set(), "", []
for line in read("out").splitlines():
    try:
        e = json.loads(line)
    except ValueError:
        continue
    if e.get("type") == "session":
        session = e.get("id")
    m = e.get("message") or {}
    if m.get("role") == "assistant" and m.get("model"):
        models.add((m.get("provider"), m.get("model"), m.get("api")))
    if e.get("type") == "message_end" and m.get("role") == "assistant":
        for part in m.get("content") or []:
            if part.get("type") == "text":
                text = part.get("text", "")
        if m.get("errorMessage"):
            errors.append(m["errorMessage"][:200])
print(f"- exit {rc}" + (f"; session `{session}`" if session else ""))
for prov, model, api in sorted(models, key=str):
    print(f"- assistant message: provider `{prov}`, model `{model}`, api `{api}`")
if text:
    print(f"- reply: {text!r}")
for err in errors:
    print(f"- error in the message: {err}")
for stub in ("A", "B"):
    reqs = [json.loads(l) for l in read(stub).splitlines() if l.strip()]
    if not reqs:
        print(f"- stub {stub}: no request")
    for r in reqs:
        cap = r.get("max_tokens")
        print(f"- stub {stub}: {r['method']} {r['path']} | protocol {r['protocol']} | model {r['model']!r} | auth {r['auth'] or 'none'}"
              f" | max_tokens {'none' if cap is None else cap}")
err = [l.strip() for l in read("err").splitlines() if l.strip()]
if err:
    print("- stderr: " + " / ".join(err[:3])[:300])
PY
}

session_files() {  # session_files <dir>: the session files under it, home and work dir abbreviated
  local found
  found="$(find "$1" -name '*.jsonl' 2>/dev/null | sed -e "s#^$H#~#" -e "s#^$W#<work>#" -e 's#/--[^/]*--/#/<cwd>/#' | sort)"
  echo "${found:-(none)}"
}

KEY=CCT_CAPTURE_KEY=capture-planted-credential

# P1: the protocols, with $VAR interpolated from the child environment only.
mkdir -p "$W/agent-proto"
printf '{"providers": {%s}}\n' "$(cct_providers "$A_PORT")" > "$W/agent-proto/models.json"
for p in chat responses messages; do
  run "p1$p" "$KEY" "PI_CODING_AGENT_DIR=$W/agent-proto" -- --no-session --provider "cct-$p" --model capture-model "say ok"
done

# P2: an unknown provider.
run p2 "$KEY" "PI_CODING_AGENT_DIR=$W/agent-proto" -- --no-session --provider no-such-provider --model capture-model "say ok"

# P3: a new session with an id the launcher chose.
SID="0c0a1e5e-0000-4000-8000-000000000001"
run p3 "$KEY" "PI_CODING_AGENT_DIR=$W/agent-proto" -- --session-id "$SID" --provider cct-chat --model capture-model "say ok"
P3_FILES="$(session_files "$W/agent-proto")"

# P4: a launch-scoped overlay that links the user's files (FR-22 option a).
OV="$W/overlay"
mkdir -p "$OV" "$USER_AGENT/sessions"
python3 - "$USER_AGENT/models.json" "$OV/models.json" "$A_PORT" <<'PY'
import json, sys
src, dst, port = sys.argv[1], sys.argv[2], sys.argv[3]
data = json.load(open(src))
data["providers"]["cct-capture"] = {"baseUrl": f"http://127.0.0.1:{port}/v1", "api": "openai-completions",
                                    "apiKey": "$CCT_CAPTURE_KEY", "models": [{"id": "capture-model"}]}
json.dump(data, open(dst, "w"))
PY
ln -s "$USER_AGENT/settings.json" "$OV/settings.json"
ln -s "$USER_AGENT/sessions" "$OV/sessions"
[[ -f "$USER_AGENT/auth.json" ]] || echo '{}' > "$USER_AGENT/auth.json"
ln -s "$USER_AGENT/auth.json" "$OV/auth.json"
OV_BEFORE="$(cd "$OV" && ls -A | sort | tr '\n' ' ' | sed 's/ $//')"
SID4="0c0a1e5e-0000-4000-8000-000000000004"
run p4a "$KEY" "PI_CODING_AGENT_DIR=$OV" -- --session-id "$SID4" --provider cct-capture --model capture-model "say ok"
run p4b "$KEY" "PI_CODING_AGENT_DIR=$OV" -- --no-session "say ok"
OV_AFTER="$(cd "$OV" && ls -A | sort | tr '\n' ' ' | sed 's/ $//')"
OV_LINKS="$(for e in settings.json auth.json sessions; do
  if [[ -L "$OV/$e" ]]; then echo "\`$e\` still a link"; else echo "\`$e\` REPLACED by a regular entry"; fi; done | paste -sd ';' - | sed 's/;/; /g')"
P4_FILES="$(session_files "$USER_AGENT")"
run p4c "$KEY" -- --session-id "$SID4" "again"
run p4cflags "$KEY" -- --session-id "$SID4" --provider user-local --model user-model "again"
OV2="$W/overlay2"
mkdir -p "$OV2" "$W/session-store"
cp "$OV/models.json" "$OV2/models.json"
run p4d "$KEY" "PI_CODING_AGENT_DIR=$OV2" "PI_CODING_AGENT_SESSION_DIR=$W/session-store" -- --provider cct-capture --model capture-model "say ok"
P4D_FILES="$(session_files "$W/session-store")"
P4D_OV2="$(cd "$OV2" && ls -A | sort | tr '\n' ' ' | sed 's/ $//')"
USER_MODELS_AFTER_OVERLAY="$(digest "$USER_AGENT/models.json")"

# P5: an owned merge into the user's models.json (FR-22 option b).
python3 - "$USER_AGENT/models.json" "$A_PORT" <<'PY'
import json, sys
path, port = sys.argv[1], sys.argv[2]
data = json.load(open(path))
data["providers"]["cct-capture"] = {"baseUrl": f"http://127.0.0.1:{port}/v1", "api": "openai-completions",
                                    "apiKey": "$CCT_CAPTURE_KEY", "models": [{"id": "capture-model"}]}
json.dump(data, open(path, "w"), indent=2)
PY
MERGED_BEFORE="$(digest "$USER_AGENT/models.json")"
run p5cct "$KEY" -- --no-session --provider cct-capture --model capture-model "say ok"
run p5user "$KEY" -- --no-session "say ok"
MERGED_AFTER="$(digest "$USER_AGENT/models.json")"
cp "$W/user-models.orig.json" "$USER_AGENT/models.json"

# P6: ambient credentials beside a CCT entry.
run p6key "$KEY" OPENAI_API_KEY=capture-ambient-credential "PI_CODING_AGENT_DIR=$W/agent-proto" -- --no-session --provider cct-chat --model capture-model "say ok"
run p6nokey OPENAI_API_KEY=capture-ambient-credential "PI_CODING_AGENT_DIR=$W/agent-proto" -- --no-session --provider cct-nokey --model capture-model "say ok"
run p6msg ANTHROPIC_API_KEY=capture-ambient-credential "PI_CODING_AGENT_DIR=$W/agent-proto" -- --no-session --provider cct-messages --model capture-model "say ok"

CRED_VARS="$(grep -E '^\| [^|]+ \| `[A-Z0-9_]+`' "$DOCS/providers.md" 2>/dev/null | sed -E 's/^\| [^|]+ \| ([^|]+) \|.*/\1/' | grep -oE '`[A-Z0-9_]+`' | tr -d '`' | sort -u | tr '\n' ' ' | sed 's/ $//')"
DIST="$(dirname "$DOCS")/dist"
WRITES="$(for f in core/settings-manager.js core/auth-storage.js; do
  grep -nE 'writeFileSync\(|renameSync\(|lockSync\(' "$DIST/$f" 2>/dev/null | sed -E "s#^([0-9]+):[[:space:]]*#  - \`$f:\1\`: \`#; s#\$#\`#"; done)"

# ── S7: the one-launch extension (the owner's ruling of 2026-12-01) ──
# prov <id> <api> <baseUrl> <apiKey, or - for none> [key=<json value> ...]:
# the CCT_PI_PROVIDER assignment a launch makes for provider.js.
prov() {
  python3 - "$@" <<'PY'
import json, sys
pid, api, url, key, *more = sys.argv[1:]
p = {"id": pid, "baseUrl": url, "api": api, "model": "capture-model"}
if key != "-":
    p["apiKey"] = key
for kv in more:
    k, v = kv.split("=", 1)
    p[k] = json.loads(v)
print("CCT_PI_PROVIDER=" + json.dumps(p, separators=(",", ":")))
PY
}
header_line() {  # header_line <label>: the header names stub A saw beyond the transport's, per request
  python3 - "$W/runs/$1.A" <<'PY'
import json, sys
plain = {"accept", "accept-encoding", "accept-language", "connection", "content-length", "content-type", "host",
         "sec-fetch-mode", "user-agent", "anthropic-version", "anthropic-beta", "anthropic-dangerous-direct-browser-access"}
for line in open(sys.argv[1]):
    if line.strip():
        r = json.loads(line)
        rest = [h for h in r["header_names"] if h not in plain and not h.startswith("x-stainless-")]
        print("- stub A headers beyond the transport's: " + (", ".join(f"`{h}`" for h in rest) or "none"))
PY
}

# P9: provider.js on each protocol, and with authHeader.
run p9chat "$KEY" "$(prov cct-x openai-completions "http://127.0.0.1:$A_PORT/v1" '$CCT_CAPTURE_KEY')" -- \
  -e "$EXT/provider.js" --no-session --provider cct-x --model capture-model "say ok"
run p9resp "$KEY" "$(prov cct-x openai-responses "http://127.0.0.1:$A_PORT/v1" '$CCT_CAPTURE_KEY')" -- \
  -e "$EXT/provider.js" --no-session --provider cct-x --model capture-model "say ok"
run p9msg "$KEY" "$(prov cct-x anthropic-messages "http://127.0.0.1:$A_PORT" '$CCT_CAPTURE_KEY')" -- \
  -e "$EXT/provider.js" --no-session --provider cct-x --model capture-model "say ok"
run p9bearer "$KEY" "$(prov cct-x anthropic-messages "http://127.0.0.1:$A_PORT" '$CCT_CAPTURE_KEY' authHeader=true)" -- \
  -e "$EXT/provider.js" --no-session --provider cct-x --model capture-model "say ok"
# No key, and the placeholder key a binding with no credential gets.
run p9nokey "$(prov cct-x anthropic-messages "http://127.0.0.1:$A_PORT" -)" -- \
  -e "$EXT/provider.js" --no-session --provider cct-x --model capture-model "say ok"
run p9placeholder "$(prov cct-x anthropic-messages "http://127.0.0.1:$A_PORT" cct-no-credential)" -- \
  -e "$EXT/provider.js" --no-session --provider cct-x --model capture-model "say ok"
# The user's models.json defining the same id on stub B.
python3 - "$USER_AGENT/models.json" "$B_PORT" <<'PY'
import json, sys
path, port = sys.argv[1], sys.argv[2]
data = json.load(open(path))
data["providers"]["cct-x"] = {"baseUrl": f"http://127.0.0.1:{port}/v1", "api": "openai-completions",
                              "apiKey": "$USER_LOCAL_KEY", "models": [{"id": "capture-model"}]}
json.dump(data, open(path, "w"), indent=2)
PY
run p9shadow "$KEY" "$(prov cct-x openai-completions "http://127.0.0.1:$A_PORT/v1" '$CCT_CAPTURE_KEY')" -- \
  -e "$EXT/provider.js" --no-session --provider cct-x --model capture-model "say ok"
cp "$W/user-models.orig.json" "$USER_AGENT/models.json"
SETTINGS_BEFORE="$(digest "$USER_AGENT/settings.json")"
# The extension loaded with no CCT_PI_PROVIDER: a launch without --llm.
run p9native "$KEY" -- -e "$EXT/provider.js" --no-session "say ok"
P9_MODELS="$( [[ "$(digest "$USER_AGENT/models.json")" == "$(digest "$W/user-models.orig.json")" ]] && echo unchanged || echo CHANGED)"
P9_SETTINGS="$( [[ "$(digest "$USER_AGENT/settings.json")" == "$SETTINGS_BEFORE" ]] && echo unchanged || echo CHANGED)"

# P10: the output cap. A bare registration with no maxTokens, then provider.js without and with one.
cat > "$W/bare-provider.js" <<'JS'
export default function (pi) {
  const p = JSON.parse(process.env.CCT_PI_PROVIDER);
  pi.registerProvider(p.id, { baseUrl: p.baseUrl, api: p.api, apiKey: p.apiKey, models: [{ id: p.model, name: p.model,
    reasoning: false, input: ["text"], cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 } }] });
}
JS
run p10bare "$KEY" "$(prov cct-x anthropic-messages "http://127.0.0.1:$A_PORT" '$CCT_CAPTURE_KEY')" -- \
  -e "$W/bare-provider.js" --no-session --provider cct-x --model capture-model "say ok"
run p10default "$KEY" "$(prov cct-x anthropic-messages "http://127.0.0.1:$A_PORT" '$CCT_CAPTURE_KEY')" -- \
  -e "$EXT/provider.js" --no-session --provider cct-x --model capture-model "say ok"
run p10cap "$KEY" "$(prov cct-x anthropic-messages "http://127.0.0.1:$A_PORT" '$CCT_CAPTURE_KEY' maxTokens=2000)" -- \
  -e "$EXT/provider.js" --no-session --provider cct-x --model capture-model "say ok"

# P11: ambient variables beside the extension's provider: one at a time on
# Chat Completions, then every one together on each protocol.
for v in OPENAI_ORG_ID=capture-ambient-org OPENAI_PROJECT_ID=capture-ambient-project OPENAI_ORGANIZATION=capture-ambient-org; do
  run "p11chat-${v%%=*}" "$KEY" "$v" "$(prov cct-x openai-completions "http://127.0.0.1:$A_PORT/v1" '$CCT_CAPTURE_KEY')" -- \
    -e "$EXT/provider.js" --no-session --provider cct-x --model capture-model "say ok"
done
AMBIENT=(OPENAI_API_KEY=capture-ambient-credential OPENAI_BASE_URL=http://127.0.0.1:9/ambient OPENAI_ORG_ID=capture-ambient-org
  OPENAI_PROJECT_ID=capture-ambient-project OPENAI_ORGANIZATION=capture-ambient-org ANTHROPIC_API_KEY=capture-ambient-credential
  ANTHROPIC_AUTH_TOKEN=capture-ambient-credential ANTHROPIC_OAUTH_TOKEN=capture-ambient-credential
  ANTHROPIC_BASE_URL=http://127.0.0.1:9/ambient "ANTHROPIC_CUSTOM_HEADERS=x-capture-ambient: 1")
run p11all-chat "$KEY" "${AMBIENT[@]}" "$(prov cct-x openai-completions "http://127.0.0.1:$A_PORT/v1" '$CCT_CAPTURE_KEY')" -- \
  -e "$EXT/provider.js" --no-session --provider cct-x --model capture-model "say ok"
run p11all-resp "$KEY" "${AMBIENT[@]}" "$(prov cct-x openai-responses "http://127.0.0.1:$A_PORT/v1" '$CCT_CAPTURE_KEY')" -- \
  -e "$EXT/provider.js" --no-session --provider cct-x --model capture-model "say ok"
run p11all-msg "$KEY" "${AMBIENT[@]}" "$(prov cct-x anthropic-messages "http://127.0.0.1:$A_PORT" '$CCT_CAPTURE_KEY')" -- \
  -e "$EXT/provider.js" --no-session --provider cct-x --model capture-model "say ok"

# P12: sessions by the launcher's id: new, an exact resume, a prefix,
# a fork to an id the launcher chose, and a fork with none.
SA="$W/agent-sessions"
mkdir -p "$SA"
S12A="0c0a1e5e-0000-4000-8000-0000000000a1"
S12B="0c0a1e5e-0000-4000-8000-0000000000a2"
P12PROV="$(prov cct-x anthropic-messages "http://127.0.0.1:$A_PORT" '$CCT_CAPTURE_KEY')"
s12() { local label="$1"; shift; run "$label" "$KEY" "PI_CODING_AGENT_DIR=$SA" "$P12PROV" -- -e "$EXT/provider.js" --provider cct-x --model capture-model "$@"; }
s12 p12new --session-id "$S12A" "say ok"
s12 p12exact --session "$S12A" "again"
s12 p12prefix1 --session "${S12A:0:8}" "again"
s12 p12fork --fork "$S12A" --session-id "$S12B" "forked"
s12 p12forkonly --fork "$S12A" "forked again"
s12 p12prefix2 --session "${S12A:0:8}" "again"
# P13: an endpoint that reports another model than the one asked for: the
# stub gateway's other-model switch, which reports stub-other-model.
python3 "$REPO/tests/fixtures/llm-stub-gateway.py" "$W/G.jsonl" "$W/G.port" --switch other-model &
STUB_PIDS+=("$!")
disown "$!" 2>/dev/null || true
for _ in $(seq 1 50); do [[ -s "$W/G.port" ]] && break; sleep 0.1; done
[[ -s "$W/G.port" ]] || { echo "the stub gateway did not start" >&2; exit 2; }
run p13 "$KEY" "$(prov cct-x anthropic-messages "http://127.0.0.1:$(cat "$W/G.port")" '$CCT_CAPTURE_KEY')" -- \
  -e "$EXT/provider.js" --no-session --provider cct-x --model capture-model "say ok"
P13_REQUESTED="$(python3 -c 'import json,sys; print(", ".join(sorted({json.loads(l)["model"] for l in open(sys.argv[1]) if l.strip()})))' "$W/G.jsonl")"
P13_SEEN="$(grep -c 'stub-other-model' "$W/runs/p13.out" || true)"

P12_FILES="$(python3 - "$SA" "$H" "$W" <<'PY'
import glob, json, os, sys
root, home, work = sys.argv[1:4]
def entries(path):
    return [json.loads(l) for l in open(path) if l.strip()]
def replies(recs):
    return sum(1 for r in recs if r.get("type") == "message" and (r.get("message") or {}).get("role") == "assistant")
for f in sorted(glob.glob(os.path.join(root, "sessions", "*", "*.jsonl"))):
    recs = entries(f)
    head = recs[0] if recs else {}
    parent = head.get("parentSession")
    line = f"- `{os.path.basename(f)}`: {len(recs)} records; header id `{head.get('id')}`; parentSession " + (f"`{os.path.basename(parent)}`" if parent else "none")
    if parent and os.path.exists(parent):
        theirs = {(r.get("id"), r.get("timestamp")) for r in entries(parent)[1:]}
        copied = [r for r in recs[1:] if (r.get("id"), r.get("timestamp")) in theirs]
        own = [r for r in recs[1:] if (r.get("id"), r.get("timestamp")) not in theirs]
        line += (f"; {len(copied)} entries the parent's file holds, with the same id and time ({replies(copied)} replies among them),"
                 f" then {len(own)} of its own ({replies(own)} replies)")
    print(line)
PY
)"

# ── the record ───────────────────────────────────────────────────────
{
  echo "# Capture — Pi CLI for #400 (S0, S7)"
  echo
  echo "Generated by \`capture-pi.sh\` on $(date -u +%Y-%m-%d) (UTC) against **pi ${VERSION:-(version unknown)}** ($(uname -sr))."
  echo "Re-run the script to re-capture a newer CLI; this file is its output."
  echo
  echo "Every run: \`env -i\`, a throwaway \`HOME\`, \`PI_OFFLINE=1\`, \`pi -p --mode json\` with stdin from \`/dev/null\`, two local stub endpoints A and B. A CCT entry's \`apiKey\` is \`\$CCT_CAPTURE_KEY\`, set in the child environment only to the planted \`capture-planted-credential\`; ambient variables carry \`capture-ambient-credential\`."
  echo
  echo "The user's own setup in that home: \`~/.pi/agent/models.json\` has a provider \`user-local\` on stub B, and \`~/.pi/agent/settings.json\` makes it the default (\`defaultProvider: user-local\`, \`defaultModel: user-model\`)."
  echo
  echo "## 1. The three protocols, \`\$VAR\` from the child environment"
  echo
  for p in chat responses messages; do
    case "$p" in chat) api=openai-completions ;; responses) api=openai-responses ;; messages) api=anthropic-messages ;; esac
    echo "### \`api = \"$api\"\`"; echo; summary "p1$p"; echo
  done
  echo "## 2. An unknown \`--provider\`"
  echo
  summary p2
  echo
  echo "## 3. \`--session-id\` on a new session"
  echo
  echo "The launcher chose \`$SID\`."
  echo
  summary p3
  echo "- session files:"
  echo "$P3_FILES" | sed 's/^/  - /'
  echo
  echo "## 4. A launch-scoped overlay (FR-22, option a)"
  echo
  echo "\`PI_CODING_AGENT_DIR\` names a directory holding the user's providers plus \`cct-capture\` (stub A) in \`models.json\`, and links to the user's \`settings.json\`, \`auth.json\` and \`sessions/\`. Its entries before the runs: \`$OV_BEFORE\`."
  echo
  echo "### With \`--provider cct-capture\` and \`--session-id $SID4\`"
  echo
  summary p4a
  echo
  echo "### Without \`--provider\`: the user's default through the linked \`settings.json\`"
  echo
  summary p4b
  echo
  echo "- overlay entries after both runs: \`$OV_AFTER\`; $OV_LINKS. These headless runs write no setting and no login; a write from \`/settings\` or \`/login\` in an interactive overlay session is not exercised here"
  echo "- session files under the user's agent directory:"
  echo "$P4_FILES" | sed 's/^/  - /'
  echo "- the user's \`models.json\` after the overlay runs: $( [[ "$USER_MODELS_AFTER_OVERLAY" == "$(digest "$W/user-models.orig.json")" ]] && echo "unchanged" || echo "CHANGED")"
  echo
  echo "### Resuming that session natively: \`--session-id $SID4\`, no overlay"
  echo
  summary p4c
  echo
  echo "### The same, with \`--provider user-local --model user-model\`"
  echo
  summary p4cflags
  echo
  echo "### An overlay with \`PI_CODING_AGENT_SESSION_DIR\` instead of a linked \`sessions/\`"
  echo
  summary p4d
  echo "- session files under \`PI_CODING_AGENT_SESSION_DIR\`:"
  echo "$P4D_FILES" | sed 's/^/  - /'
  echo "- entries of that overlay after the run: \`$P4D_OV2\`"
  echo
  echo "## 5. An owned merge into the user's \`models.json\` (FR-22, option b)"
  echo
  echo "\`cct-capture\` (stub A) added to the user's \`models.json\` beside \`user-local\`."
  echo
  echo "### \`--provider cct-capture\`"
  echo
  summary p5cct
  echo
  echo "### No \`--provider\`: the user's default"
  echo
  summary p5user
  echo
  echo "- the merged \`models.json\` across both runs: $( [[ "$MERGED_BEFORE" == "$MERGED_AFTER" ]] && echo "unchanged by Pi" || echo "CHANGED by Pi")"
  echo
  echo "## 6. Ambient credentials (FR-30)"
  echo
  echo "### \`OPENAI_API_KEY\` beside a CCT entry with \`apiKey = \$CCT_CAPTURE_KEY\`"
  echo
  summary p6key
  echo
  echo "### \`OPENAI_API_KEY\` beside an \`openai-completions\` entry with no \`apiKey\`"
  echo
  summary p6nokey
  echo
  echo "### \`ANTHROPIC_API_KEY\` beside an \`anthropic-messages\` entry whose \`\$CCT_CAPTURE_KEY\` is unset"
  echo
  summary p6msg
  echo
  echo "## 7. Credential variables Pi's built-in providers read"
  echo
  echo "From the installed package's \`docs/providers.md\` (documented, not observed): ${CRED_VARS:-none found}"
  echo
  echo "## 8. How Pi writes \`settings.json\` and \`auth.json\`"
  echo
  echo "Read from the installed package's code, not observed: the write, rename and lock calls in its settings and auth storage."
  echo
  echo "${WRITES:-  - none found}"
  echo
  echo "A \`writeFileSync\` to a path that is a symlink writes the file the link names; a \`renameSync\` onto it would replace the link. \`proper-lockfile\` with \`realpath: false\` takes its lock beside the path as given, so a session run through an overlay locks beside the overlay's link, not beside the user's file."
  echo
  echo "## 9. The one-launch extension (S7: the owner's ruling of 2026-12-01)"
  echo
  echo "\`pi -e <repo>/adapters/pi/runtime/llm/provider.js --provider cct-x --model capture-model\`, with \`CCT_PI_PROVIDER\` naming the provider as JSON: its id, endpoint, api, model and \`apiKey\` (\`\$CCT_CAPTURE_KEY\`, which Pi reads from that variable). The user's own setup is as above."
  echo
  for p in chat resp msg; do
    case "$p" in chat) api=openai-completions ;; resp) api=openai-responses ;; msg) api=anthropic-messages ;; esac
    echo "### \`api = \"$api\"\`"; echo; summary "p9$p"; echo
  done
  echo "### \`anthropic-messages\` with \`authHeader: true\`"; echo; summary p9bearer; echo
  echo "### No \`apiKey\`"; echo; summary p9nokey; echo
  echo "### The placeholder key \`cct-no-credential\`"; echo; summary p9placeholder; echo
  echo "### The user's \`models.json\` also defining \`cct-x\`, on stub B"; echo; summary p9shadow; echo
  echo "### The extension loaded with no \`CCT_PI_PROVIDER\` (a launch without \`--llm\`)"; echo; summary p9native; echo
  echo "- the user's \`models.json\` across these runs (the \`cct-x\` entry above put back): $P9_MODELS; \`settings.json\`: $P9_SETTINGS"
  echo
  echo "## 10. The output cap"
  echo
  echo "### A registration whose model has no \`maxTokens\`"; echo; summary p10bare; echo
  echo "### \`provider.js\`, no \`maxTokens\` in \`CCT_PI_PROVIDER\`"; echo; summary p10default; echo
  echo "### \`provider.js\` with \`maxTokens: 2000\`"; echo; summary p10cap; echo
  echo "## 11. Ambient variables beside the extension's provider"
  echo
  echo "One variable at a time on \`openai-completions\`, then all of them together on each protocol: \`${AMBIENT[*]}\`."
  echo
  for v in OPENAI_ORG_ID OPENAI_PROJECT_ID OPENAI_ORGANIZATION; do
    echo "### \`$v\`, \`openai-completions\`"; echo; summary "p11chat-$v"; header_line "p11chat-$v"; echo
  done
  for p in chat resp msg; do
    case "$p" in chat) api=openai-completions ;; resp) api=openai-responses ;; msg) api=anthropic-messages ;; esac
    echo "### All of them, \`$api\`"; echo; summary "p11all-$p"; header_line "p11all-$p"; echo
  done
  echo "## 12. Sessions by the id the launcher chose"
  echo
  echo "Each run loads \`provider.js\` with \`--provider cct-x\`, under its own \`PI_CODING_AGENT_DIR\`."
  echo
  echo "### \`--session-id $S12A\`, new"; echo; summary p12new; echo
  echo "### \`--session $S12A\`"; echo; summary p12exact; echo
  echo "### \`--session ${S12A:0:8}\`, a prefix only that session has"; echo; summary p12prefix1; echo
  echo "### \`--fork $S12A --session-id $S12B\`"; echo; summary p12fork; echo
  echo "### \`--fork $S12A\` alone"; echo; summary p12forkonly; echo
  echo "### \`--session ${S12A:0:8}\` again, a prefix that two sessions now share"; echo; summary p12prefix2; echo
  echo "Session files after these runs (\`parentSession\` holds the parent's path; its file name is shown):"
  echo
  echo "$P12_FILES"
  echo
  echo "## 13. The model Pi records"
  echo
  echo "\`provider.js\` on \`anthropic-messages\`, against \`tests/fixtures/llm-stub-gateway.py\` with its \`other-model\` switch: the endpoint answers as \`stub-other-model\`, whatever model it was asked for."
  echo
  summary p13
  echo "- the model each request asked for: \`${P13_REQUESTED:-none}\`"
  echo "- lines of Pi's output that name \`stub-other-model\`: ${P13_SEEN:-0}"
} > "$RECORD"

echo "wrote $RECORD (pi ${VERSION:-version unknown})"
