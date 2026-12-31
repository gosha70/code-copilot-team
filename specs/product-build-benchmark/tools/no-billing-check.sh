#!/usr/bin/env bash
# Refuse to go on if a model call from this shell could be billed.
#
#   no-billing-check.sh                    the full check, before an attempt and before every resume
#   no-billing-check.sh --launch ARGS...   what one launch of `claude` with ARGS would use: the environment, every
#                                          settings file that launch reads, and its flags. No call of `claude`.
#                                          claude-guard runs this before every single call.
#
# The owner's rule: nothing is billed; only the usage included in the monthly plan is used. Claude Code bills when it
# is given an API key or a gateway, when it is logged in to the Console and not to a plan, and when a plan with usage
# credits switched on has spent its included usage. So this check wants:
#   1. no key, token, gateway or cloud-provider switch in the environment, for Anthropic or any other vendor;
#   2. none of these in the "env" block of a settings file the launch reads, no "apiKeyHelper" there, no --bare flag
#      (it reads only API keys), and no reviewer in CCT's providers file that is reached with a key;
#   3. (full check) Claude Code positively logged in to a plan: `claude auth status` must say loggedIn, authMethod
#      "claude.ai", apiProvider "firstParty" and a subscriptionType of pro, max, team or enterprise. Anything else,
#      a Console login among them, is refused. Only a positive answer of the parser passes: an answer that is no JSON
#      object, an empty one and a parser that broke off are refused;
#   4. (full check) the operator's statement, made today, that usage credits are switched off for the account
#      (BENCH_CREDITS_OFF, a file with the date, the operator's name and how it was checked). No command reads that.
# Exit 0: nothing found. Exit 1: the reasons are printed, and no model may be called.
set -uo pipefail
bad=0
say() { echo "no-billing-check: $*" >&2; bad=1; }
BILLED='ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN ANTHROPIC_BASE_URL ANTHROPIC_BEDROCK_BASE_URL ANTHROPIC_VERTEX_BASE_URL CLAUDE_CODE_USE_BEDROCK CLAUDE_CODE_USE_VERTEX CLAUDE_CODE_USE_FOUNDRY AWS_BEARER_TOKEN_BEDROCK CLAUDE_CODE_SIMPLE'

mode=full
if [ "${1:-}" = "--launch" ]; then mode=launch; shift; fi

for v in $BILLED; do
  [ -n "${!v:-}" ] && say "$v is set: Claude Code would not use the plan's login"
done
while IFS='=' read -r name _; do
  case "$name" in
    *_API_KEY|*_API_TOKEN) [ -n "${!name:-}" ] && say "$name is set: a key for a billed service is in reach of the run" ;;
  esac
done < <(env)

# every settings file this launch reads: the user's, the project's, the machine's, and any named with --settings
settings=("${CLAUDE_CONFIG_DIR:-$HOME/.claude}/settings.json" "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/settings.local.json"
          .claude/settings.json .claude/settings.local.json
          /etc/claude-code/managed-settings.json "/Library/Application Support/ClaudeCode/managed-settings.json")
inline=()
prev=
for a in "$@"; do
  case "$a" in
    --bare) say "--bare reads only API keys, never the plan's login" ;;
    --settings=*) if [ -f "${a#--settings=}" ]; then settings+=("${a#--settings=}"); else inline+=("${a#--settings=}"); fi ;;
  esac
  if [ "$prev" = "--settings" ]; then if [ -f "$a" ]; then settings+=("$a"); else inline+=("$a"); fi; fi
  prev=$a
done
look() {  # $1: a name for messages, stdin: JSON settings
  local found last
  found=$(BILLED="$BILLED" python3 -c '
import json, os, sys
try:
    d = json.load(sys.stdin)
except Exception:
    print("cannot be read as JSON"); sys.exit()
if not isinstance(d, dict) or not isinstance(d.get("env", {}), dict):
    print("is not a JSON object with a JSON object as its env"); sys.exit()
if "apiKeyHelper" in d:
    print("has an apiKeyHelper")
for name, value in d.get("env", {}).items():
    if value and (name in os.environ["BILLED"].split() or name.endswith(("_API_KEY", "_API_TOKEN"))):
        print("sets " + name)
print("checked")
' 2>/dev/null)
  last=
  while IFS= read -r line; do
    last=$line
    if [ -n "$line" ] && [ "$line" != checked ]; then say "$1 $line"; fi
  done <<<"$found"
  # a parser that failed or said nothing has cleared nothing
  [ "$last" = checked ] || say "$1 is not cleared"
}
for f in "${settings[@]}"; do [ -f "$f" ] && look "$f" < "$f"; done
for j in ${inline[@]+"${inline[@]}"}; do look "the --settings text" <<<"$j"; done

providers="${CCT_HOME:-$HOME/.cct}/providers.toml"
if [ -f "$providers" ] && grep -Eq '^[[:space:]]*(api_key_env|base_url)[[:space:]]*=' "$providers"; then
  say "$providers has a reviewer that is reached with a key or an address of its own"
fi
[ "$mode" = launch ] && exit $bad

if ! status=$("${BENCH_CLAUDE:-claude}" auth status --json 2>/dev/null); then
  say "claude auth status failed"
else
  # The parser says "plan" for a plan login and a complaint for everything else. Anything but that one word refuses:
  # a complaint, an empty answer, a parser that broke off.
  verdict=$(printf '%s' "$status" | python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
except Exception:
    print("its answer cannot be read"); sys.exit()
if not isinstance(d, dict):
    print("its answer is not a JSON object"); sys.exit()
name = str(d.get("subscriptionType") or "").lower()
if d.get("loggedIn") is not True:
    print("it is not logged in")
elif d.get("authMethod") != "claude.ai" or d.get("apiProvider") != "firstParty":
    print("it is logged in by %r through %r, not to a plan on claude.ai" % (d.get("authMethod"), d.get("apiProvider")))
elif name not in ("pro", "max", "team", "enterprise"):
    print("it names no plan this check knows (subscriptionType %r)" % d.get("subscriptionType"))
else:
    print("plan")
' 2>/dev/null) || verdict="its answer could not be judged"
  [ "$verdict" = plan ] || say "Claude Code: ${verdict:-its answer could not be judged}"
fi

note=${BENCH_CREDITS_OFF:-}
if [ -z "$note" ] || [ ! -s "$note" ]; then
  say "no statement that usage credits are off (BENCH_CREDITS_OFF)"
elif ! grep -q "$(date -u +%Y-%m-%d)" "$note"; then
  say "the statement that usage credits are off is not from today"
fi
exit $bad
