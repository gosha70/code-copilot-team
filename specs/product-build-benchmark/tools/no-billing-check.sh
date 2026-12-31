#!/usr/bin/env bash
# Refuse to go on if a model call from this shell could be billed.
#
#   no-billing-check.sh            the full check, before an attempt and before every resume
#   no-billing-check.sh --env      only the environment (fast; claude-guard runs it before every single call)
#
# The owner's rule: nothing is billed; only the usage included in the monthly plan is used. Claude Code bills when it
# is given an API key or a gateway in place of the plan's login, and a plan with usage credits switched on goes on at
# pay-as-you-go prices when the included usage is spent. So this check wants:
#   1. no key, token, gateway or cloud-provider switch in the environment, for Anthropic or any other vendor;
#   2. no "apiKeyHelper" in a Claude Code settings file, and no reviewer in CCT's providers file that needs a key;
#   3. Claude Code logged in the way the run manifest names (BENCH_AUTH_METHOD);
#   4. the operator's statement, made today, that usage credits are switched off for the account (BENCH_CREDITS_OFF,
#      a file holding the date, the operator's name and how it was checked). No command can read that switch.
# Exit 0: nothing found. Exit 1: the reasons are printed, and no model may be called.
set -uo pipefail
bad=0
say() { echo "no-billing-check: $*" >&2; bad=1; }

for v in ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN ANTHROPIC_BASE_URL ANTHROPIC_BEDROCK_BASE_URL ANTHROPIC_VERTEX_BASE_URL \
         CLAUDE_CODE_USE_BEDROCK CLAUDE_CODE_USE_VERTEX CLAUDE_CODE_USE_FOUNDRY AWS_BEARER_TOKEN_BEDROCK; do
  [ -n "${!v:-}" ] && say "$v is set: Claude Code would not use the plan's login"
done
while IFS='=' read -r name _; do
  case "$name" in
    *_API_KEY|*_API_TOKEN) [ -n "${!name:-}" ] && say "$name is set: a key for a billed service is in reach of the run" ;;
  esac
done < <(env)
[ "${1:-}" = "--env" ] && exit $bad

for f in "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/settings.json" "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/settings.local.json" \
         .claude/settings.json .claude/settings.local.json; do
  [ -f "$f" ] && grep -q '"apiKeyHelper"' "$f" && say "$f has an apiKeyHelper"
done
providers="${CCT_HOME:-$HOME/.cct}/providers.toml"
if [ -f "$providers" ] && grep -Eq '^[[:space:]]*(api_key_env|base_url)[[:space:]]*=' "$providers"; then
  say "$providers has a reviewer that is reached with a key or an address of its own"
fi

want=${BENCH_AUTH_METHOD:-}
if [ -z "$want" ]; then
  say "BENCH_AUTH_METHOD is not set: take it from the run manifest"
elif ! status=$("${BENCH_CLAUDE:-claude}" auth status --json 2>/dev/null); then
  say "claude auth status failed"
else
  got=$(printf '%s' "$status" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get("authMethod","") if d.get("loggedIn") else "not-logged-in")' 2>/dev/null)
  [ "$got" = "$want" ] || say "Claude Code is logged in as '$got', the manifest says '$want'"
fi

note=${BENCH_CREDITS_OFF:-}
if [ -z "$note" ] || [ ! -s "$note" ]; then
  say "no statement that usage credits are off (BENCH_CREDITS_OFF)"
elif ! grep -q "$(date -u +%Y-%m-%d)" "$note"; then
  say "the statement that usage credits are off is not from today"
fi
exit $bad
