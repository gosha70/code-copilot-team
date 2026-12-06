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
    e="${1//@B/http://127.0.0.1:$PB}"; e="${e//@CFG/$W/cfg}"; e="${e//@IDFILE/$W/idtoken}"; e="${e//@CACHE/$W/cache}"; envs+=("$e"); shift
  done
  shift
  case "$shape" in
    bearer)  base=("ANTHROPIC_BASE_URL=http://127.0.0.1:$PA"); cred=("ANTHROPIC_AUTH_TOKEN=capture-planted-credential") ;;
    apikey)  base=("ANTHROPIC_BASE_URL=http://127.0.0.1:$PA"); cred=("ANTHROPIC_API_KEY=capture-planted-credential") ;;
    placeholder) base=("ANTHROPIC_BASE_URL=http://127.0.0.1:$PA"); cred=("ANTHROPIC_AUTH_TOKEN=none") ;;
    managed) base=("CLAUDE_CODE_MAX_RETRIES=0") ;;
  esac
  local a0 b0 p0
  rm -rf "$W/cache"; mkdir -p "$W/cache"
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
            return str(json.load(fp).get("result") or "")
    except (OSError, ValueError):
        return ""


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
    decoy = hits(label, "B")
    if decoy:
        for h in decoy:
            body = f" | body sentinels {h['body_marked']}" if h.get("body_marked") else ""
            lines.append(f"- <B> received: {h['method']} {h['path']}{body}")
    else:
        lines.append("- <B> received nothing")
    if shape == "managed" and result(label):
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
]
open(record, "w", encoding="utf-8").write(scrub("\n".join(lines)))
PY
rc=$?
[[ $rc -eq 0 ]] && echo "wrote $RECORD"
exit $rc
