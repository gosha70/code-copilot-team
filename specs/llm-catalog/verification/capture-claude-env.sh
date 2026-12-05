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
# Needs: claude, python3, perl. CLAUDE_BIN names the binary outright.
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
for _ in $(seq 1 50); do [[ -s "$W/A.port" && -s "$W/B.port" && -s "$W/P.port" ]] && break; sleep 0.1; done
[[ -s "$W/A.port" && -s "$W/B.port" && -s "$W/P.port" ]] || { echo "the stubs did not start" >&2; exit 2; }
PA="$(cat "$W/A.port")"; PB="$(cat "$W/B.port")"; PP="$(cat "$W/P.port")"

printf 'capture-identity-token' > "$W/idtoken"
printf '{"base_url":"http://127.0.0.1:%s","organization_id":"org-capture","authentication":{"type":"oidc_federation","federation_rule_id":"rule-capture","identity_token":{"source":"file","path":"%s"}}}\n' \
  "$PB" "$W/idtoken" > "$W/cfg/configs/p.json"

# run <label> <bearer|apikey|managed> <env assignments...> -- <claude args...>
run() {
  local label="$1" shape="$2"; shift 2
  local envs=() base=() cred=() e
  while [[ $# -gt 0 && "$1" != "--" ]]; do
    e="${1//@B/http://127.0.0.1:$PB}"; e="${e//@CFG/$W/cfg}"; envs+=("$e"); shift
  done
  shift
  case "$shape" in
    bearer)  base=("ANTHROPIC_BASE_URL=http://127.0.0.1:$PA"); cred=("ANTHROPIC_AUTH_TOKEN=capture-planted-credential") ;;
    apikey)  base=("ANTHROPIC_BASE_URL=http://127.0.0.1:$PA"); cred=("ANTHROPIC_API_KEY=capture-planted-credential") ;;
    managed) base=("CLAUDE_CODE_MAX_RETRIES=0") ;;
  esac
  local a0 b0 p0
  a0=$(wc -l < "$W/A.jsonl"); b0=$(wc -l < "$W/B.jsonl"); p0=$(wc -l < "$W/P.jsonl")
  ( cd "$W/proj" && env -i HOME="$H" PATH="$RUN_PATH" TERM=dumb \
      HTTPS_PROXY="http://127.0.0.1:$PP" HTTP_PROXY="http://127.0.0.1:$PP" NO_PROXY=127.0.0.1,localhost \
      ANTHROPIC_MODEL=capture-main DISABLE_AUTOUPDATER=1 CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 \
      ${base[@]+"${base[@]}"} ${cred[@]+"${cred[@]}"} ${envs[@]+"${envs[@]}"} \
      perl -e 'alarm shift; exec @ARGV' "$LIMIT" claude "$@" \
      < /dev/null > "$W/runs/$label.out" 2> "$W/runs/$label.err" )
  echo "$?" > "$W/runs/$label.rc"
  tail -n +"$((a0 + 1))" "$W/A.jsonl" > "$W/runs/$label.A"
  tail -n +"$((b0 + 1))" "$W/B.jsonl" > "$W/runs/$label.B"
  tail -n +"$((p0 + 1))" "$W/P.jsonl" > "$W/runs/$label.P"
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


def exchanges(label, side):
    return [h for h in hits(label, side) if h["path"].startswith("/v1/oauth/token")]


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
    "for, so nothing left the machine; the only credentials are planted sentinels.",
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
            lines.append(f"- <A> received: POST {h['path']} | model {h['model']!r} | auth {h['auth'] or 'none'}{extra}")
    else:
        lines.append("- <A> received no model request")
    other = [h for h in hits(label, "A") if h["protocol"] != "anthropic-messages"]
    for h in other:
        lines.append(f"- <A> also received: {h['method']} {h['path']}")
    heading = proxied(label)
    if heading:
        lines.append("- the refusing proxy was asked for: " + ", ".join(f"`{t}`" for t in heading))
    decoy = hits(label, "B")
    if decoy:
        for h in decoy:
            lines.append(f"- <B> received: {h['method']} {h['path']}")
    else:
        lines.append("- <B> received nothing")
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
]
open(record, "w", encoding="utf-8").write(scrub("\n".join(lines)))
PY
rc=$?
[[ $rc -eq 0 ]] && echo "wrote $RECORD"
exit $rc
