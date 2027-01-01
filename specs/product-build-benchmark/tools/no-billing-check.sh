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
#   1. no key, token, gateway or cloud-provider switch in the environment, for Anthropic or any other vendor. This goes
#      by pattern (see billed_route), because `claude auth status` does not show most of these and new ones appear;
#   2. none of these in the "env" block of a settings file the launch reads, no "apiKeyHelper" there, nothing there that
#      moves Claude Code or CCT to another configuration, no --bare flag (it reads only API keys), and no reviewer in
#      the providers file CCT uses that is reached with a key;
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

# Could this variable take a call away from the plan's login? Everything with these beginnings is refused except the
# names known to be harmless, so a name nobody has thought of is refused and not let through.
billed_route() {
  case "$1" in
    ANTHROPIC_MODEL|ANTHROPIC_SMALL_FAST_MODEL|ANTHROPIC_DEFAULT_*|ANTHROPIC_LOG) return 1 ;;  # which model, not who pays
    CLAUDE_CODE_USE_POWERSHELL_TOOL|CLAUDE_CODE_USE_COWORK_PLUGINS|CLAUDE_CODE_USE_NATIVE_FILE_SEARCH) return 1 ;;  # no providers
    ANTHROPIC_*|CLAUDE_CODE_USE_*) return 0 ;;                       # keys, addresses, sockets, identities, providers
    CLAUDE_CODE_OAUTH_*|CLAUDE_CODE_CUSTOM_OAUTH_URL|CLAUDE_CODE_API_KEY_*) return 0 ;;   # a login other than the one checked
    CLAUDE_CODE_HOST_*|CLAUDE_GATEWAY_*|CLAUDE_CODE_PROVIDER_MANAGED_BY_HOST|CLAUDE_CODE_SESSION_ACCESS_TOKEN) return 0 ;;  # one handed over by another program
    CLAUDE_CODE_SIMPLE|AWS_BEARER_TOKEN_BEDROCK|*_API_KEY|*_API_TOKEN) return 0 ;;
  esac
  return 1
}

mode=full
if [ "${1:-}" = "--launch" ]; then mode=launch; shift; fi

while IFS= read -r name; do
  if billed_route "$name" && [ -n "${!name:-}" ]; then say "$name is set: a call could leave the plan's login"; fi
done < <(compgen -e)

# every settings file this launch reads: the user's, the project's, the machine's, and any named with --settings.
# In a subdirectory Claude Code takes the local file from the repository's root, and in a worktree from the main
# checkout. Every folder up to the root is looked at, which is more than it reads and never less.
settings=("${CLAUDE_CONFIG_DIR:-$HOME/.claude}/settings.json" "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/settings.local.json"
          .claude/settings.json .claude/settings.local.json)
if root=$(git rev-parse --show-toplevel 2>/dev/null) && [ -n "$root" ]; then
  at=$(pwd -P); root=$(cd "$root" && pwd -P)
  while [ "$at" != "$root" ] && [ "$at" != / ]; do
    at=$(dirname "$at"); settings+=("$at/.claude/settings.json" "$at/.claude/settings.local.json")
  done
  common=$(git rev-parse --git-common-dir 2>/dev/null) && common=$(cd "$common" 2>/dev/null && pwd -P) && [ "${common%/.git}" != "$root" ] \
    && settings+=("${common%/.git}/.claude/settings.json" "${common%/.git}/.claude/settings.local.json")
fi
# BENCH_MANAGED_TOO is one more folder to look at, for the tests. It takes none away.
for d in /etc/claude-code "/Library/Application Support/ClaudeCode" ${BENCH_MANAGED_TOO:+"$BENCH_MANAGED_TOO"}; do
  settings+=("$d/managed-settings.json")
  for f in "$d"/managed-settings.d/*.json; do [ -f "$f" ] && settings+=("$f"); done
done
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
  found=$(python3 -c '
import json, sys
try:
    d = json.load(sys.stdin)
except Exception:
    print("cannot be read as JSON"); sys.exit()
if not isinstance(d, dict) or not isinstance(d.get("env", {}), dict):
    print("is not a JSON object with a JSON object as its env"); sys.exit()
if "apiKeyHelper" in d:
    print("has an apiKeyHelper")
for name, value in d.get("env", {}).items():
    if value not in ("", None):
        print("variable " + " ".join(name.split()))
print("checked")
' 2>/dev/null)
  last=
  while IFS= read -r line; do
    last=$line
    case "$line" in
      ""|checked) ;;
      "variable CLAUDE_CONFIG_DIR"|"variable CCT_HOME"|"variable CCT_PROVIDER_PROFILE")
        say "$1 sets ${line#variable }: another configuration, which nobody has checked" ;;
      "variable "*) if billed_route "${line#variable }"; then say "$1 sets ${line#variable }"; fi ;;
      *) say "$1 $line" ;;
    esac
  done <<<"$found"
  # a parser that failed or said nothing has cleared nothing
  [ "$last" = checked ] || say "$1 is not cleared"
}
for f in "${settings[@]}"; do [ -f "$f" ] && look "$f" < "$f"; done
for j in ${inline[@]+"${inline[@]}"}; do look "the --settings text" <<<"$j"; done

# CCT takes the providers file from CCT_PROVIDER_PROFILE if that is set
for providers in "${CCT_HOME:-$HOME/.cct}/providers.toml" ${CCT_PROVIDER_PROFILE:+"$CCT_PROVIDER_PROFILE"}; do
  if [ -f "$providers" ] && grep -Eq '^[[:space:]]*(api_key_env|base_url)[[:space:]]*=' "$providers"; then
    say "$providers has a reviewer that is reached with a key or an address of its own"
  fi
done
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
