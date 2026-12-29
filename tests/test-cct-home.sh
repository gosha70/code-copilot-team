#!/usr/bin/env bash
# test-cct-home.sh — the CCT home resolver and `cct home` (#411).
#
# Covers: the bash resolver (CCT_HOME override, the home), what counts as
# unmigrated in the old home, that nothing creates or reads an unmigrated
# entry (#594), and `cct home show` / `cct home migrate` (moves, conflicts,
# --dry-run, never deletes).
#
# Run from the repo root:
#   bash tests/test-cct-home.sh

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
COUNTS_FILE="$SCRIPT_DIR/test-counts.env"
# shellcheck source=/dev/null
source "$COUNTS_FILE"
# shellcheck source=/dev/null
source "$REPO_DIR/scripts/lib/cct-home.sh"
CCT="$REPO_DIR/scripts/cct"
PASS=0
FAIL=0

assert_eq() {
  local name="$1" expected="$2" actual="$3"
  if [[ "$expected" == "$actual" ]]; then
    echo "  PASS: $name"; PASS=$((PASS + 1))
  else
    echo "  FAIL: $name (expected '$expected', got '$actual')"; FAIL=$((FAIL + 1))
  fi
}
assert_exit() {
  local name="$1" expected="$2" actual="$3"
  if [[ "$actual" -eq "$expected" ]]; then
    echo "  PASS: $name (exit $actual)"; PASS=$((PASS + 1))
  else
    echo "  FAIL: $name (expected exit $expected, got $actual)"; FAIL=$((FAIL + 1))
  fi
}
assert_contains() {
  local name="$1" haystack="$2" needle="$3"
  if [[ "$haystack" == *"$needle"* ]]; then
    echo "  PASS: $name"; PASS=$((PASS + 1))
  else
    echo "  FAIL: $name (expected to contain '$needle')"; FAIL=$((FAIL + 1))
  fi
}

fresh_home() {  # a throwaway HOME with neither directory
  local h; h=$(mktemp -d); echo "$h"
}

echo "=== resolver: precedence ==="
H=$(fresh_home)
assert_eq "no override, nothing on disk: the home is ~/.cct" "$H/.cct" "$(HOME=$H CCT_HOME= bash -c 'source "'"$REPO_DIR"'/scripts/lib/cct-home.sh"; cct_home')"
assert_eq "...and a file to create goes under it" "$H/.cct/providers.toml" "$(HOME=$H CCT_HOME= bash -c 'source "'"$REPO_DIR"'/scripts/lib/cct-home.sh"; cct_home_path providers.toml')"
mkdir -p "$H/.code-copilot-team"; printf 'x\n' > "$H/.code-copilot-team/providers.toml"
assert_eq "only in the old home: the path is still the home's (#594)" "$H/.cct/providers.toml" "$(HOME=$H CCT_HOME= bash -c 'source "'"$REPO_DIR"'/scripts/lib/cct-home.sh"; cct_home_path providers.toml')"
assert_eq "...the entry is unmigrated, and its old path is named" "$H/.code-copilot-team/providers.toml" "$(HOME=$H CCT_HOME= bash -c 'source "'"$REPO_DIR"'/scripts/lib/cct-home.sh"; cct_home_unmigrated "$(cct_home_path providers.toml)"')"
assert_eq "...in one message with the command that moves it" "providers.toml is still in the old home, at $H/.code-copilot-team/providers.toml, which CCT no longer reads. Move it with: cct home migrate" "$(HOME=$H CCT_HOME= bash -c 'source "'"$REPO_DIR"'/scripts/lib/cct-home.sh"; cct_home_unmigrated_note "$(cct_home_path providers.toml)"')"
assert_eq "...a path outside the home (an override) is never unmigrated" "1:" "$(HOME=$H CCT_HOME= bash -c 'source "'"$REPO_DIR"'/scripts/lib/cct-home.sh"; o=$(cct_home_unmigrated /elsewhere/providers.toml); echo "$?:$o"')"
assert_eq "...an entry the old home lacks is not unmigrated" "1:" "$(HOME=$H CCT_HOME= bash -c 'source "'"$REPO_DIR"'/scripts/lib/cct-home.sh"; o=$(cct_home_unmigrated "$(cct_home_path routing.toml)"); echo "$?:$o"')"
mkdir -p "$H/.cct"; printf 'y\n' > "$H/.cct/providers.toml"
assert_eq "in both: not unmigrated, the home's is read" "1:" "$(HOME=$H CCT_HOME= bash -c 'source "'"$REPO_DIR"'/scripts/lib/cct-home.sh"; o=$(cct_home_unmigrated "$(cct_home_path providers.toml)"); echo "$?:$o"')"
assert_eq "CCT_HOME set: that directory, even when the legacy home has the file" "/srv/cct/providers.toml" "$(HOME=$H CCT_HOME=/srv/cct bash -c 'source "'"$REPO_DIR"'/scripts/lib/cct-home.sh"; cct_home_path providers.toml')"
assert_eq "CCT_HOME set: the home is that directory" "/srv/cct" "$(HOME=$H CCT_HOME=/srv/cct bash -c 'source "'"$REPO_DIR"'/scripts/lib/cct-home.sh"; cct_home')"
mkdir -p "$H/.code-copilot-team/pi"
assert_eq "a directory is unmigrated like a file (pi/)" "$H/.code-copilot-team/pi" "$(HOME=$H CCT_HOME= bash -c 'source "'"$REPO_DIR"'/scripts/lib/cct-home.sh"; cct_home_unmigrated "$(cct_home_path pi)"')"
# The top-level entry decides: pi/audit.log is unmigrated while pi/ is only in
# the old home, so a first write never creates ~/.cct/pi to shadow it.
assert_eq "a nested path absent everywhere is unmigrated with its directory (pi/audit.log)" "$H/.code-copilot-team/pi" "$(HOME=$H CCT_HOME= bash -c 'source "'"$REPO_DIR"'/scripts/lib/cct-home.sh"; cct_home_unmigrated "$(cct_home_path pi/audit.log)"')"
assert_eq "...none with CCT_HOME set: the old home is not looked at" "1:" "$(HOME=$H CCT_HOME=$H/.cct bash -c 'source "'"$REPO_DIR"'/scripts/lib/cct-home.sh"; o=$(cct_home_unmigrated "$(cct_home_path pi)"); echo "$?:$o"')"
assert_eq "...and the home's pi/ is never created by asking" "no" "$([[ -e $H/.cct/pi ]] && echo yes || echo no)"
mkdir -p "$H/.cct/pi"
assert_eq "once the home has the directory, nested paths are not unmigrated" "1:" "$(HOME=$H CCT_HOME= bash -c 'source "'"$REPO_DIR"'/scripts/lib/cct-home.sh"; o=$(cct_home_unmigrated "$(cct_home_path pi/audit.log)"); echo "$?:$o"')"
rmdir "$H/.cct/pi"

# A dangling symlink in the home is an entry: it selects the home (and fails
# loudly there) instead of silently reviving the stale legacy copy.
HD=$(fresh_home); mkdir -p "$HD/.cct" "$HD/.code-copilot-team"
printf 'stale\n' > "$HD/.code-copilot-team/providers.toml"; ln -s "$HD/nowhere" "$HD/.cct/providers.toml"
assert_eq "a dangling home entry still selects the home" "$HD/.cct/providers.toml" "$(HOME=$HD CCT_HOME= bash -c 'source "'"$REPO_DIR"'/scripts/lib/cct-home.sh"; cct_home_path providers.toml')"
assert_eq "...and is not counted as unmigrated" "" "$(HOME=$HD CCT_HOME= bash -c 'source "'"$REPO_DIR"'/scripts/lib/cct-home.sh"; cct_home_legacy_hits')"
OUT=$(HOME=$HD CCT_HOME= bash "$CCT" home 2>&1)
assert_contains "...and cct home calls it a conflict where the home copy is read, which is now true" "$OUT" "conflict: in both homes"
rm -rf "$HD"

echo "=== resolver: legacy hits ==="
assert_eq "entries only in the legacy home are reported" "pi" "$(HOME=$H CCT_HOME= bash -c 'source "'"$REPO_DIR"'/scripts/lib/cct-home.sh"; cct_home_legacy_hits' | tr '\n' ' ' | sed 's/ $//')"
assert_eq "...none with CCT_HOME set" "" "$(HOME=$H CCT_HOME=/srv/cct bash -c 'source "'"$REPO_DIR"'/scripts/lib/cct-home.sh"; cct_home_legacy_hits')"
H2=$(fresh_home)
assert_eq "...none without a legacy home" "" "$(HOME=$H2 CCT_HOME= bash -c 'source "'"$REPO_DIR"'/scripts/lib/cct-home.sh"; cct_home_legacy_hits')"
rm -rf "$H" "$H2"

echo "=== cct home show ==="
H=$(fresh_home); mkdir -p "$H/.code-copilot-team/pi" "$H/.cct"
printf 'p\n' > "$H/.code-copilot-team/providers.toml"; printf 'h\n' > "$H/.cct/harness.json"
OUT=$(HOME=$H CCT_HOME= bash "$CCT" home 2>&1); RC=$?
assert_exit "cct home exits 0" 0 "$RC"
assert_contains "it names the home" "$OUT" "$H/.cct"
assert_contains "it lists what is only in the old home" "$OUT" "providers.toml"
assert_contains "...and the directory" "$OUT" "pi"
assert_contains "...with the migrate command" "$OUT" "cct home migrate"
assert_contains "...and an entry that is only in the home, as home" "$OUT" "harness.json"
assert_eq "...each marked as not read" "2" "$(grep -c 'legacy: only in .*, not read' <<<"$OUT")"
OUT=$(HOME=$H CCT_HOME=/srv/cct bash "$CCT" home 2>&1)
assert_contains "with CCT_HOME set it names the override" "$OUT" "CCT_HOME"

echo "=== cct home migrate ==="
OUT=$(HOME=$H CCT_HOME= bash "$CCT" home migrate --dry-run 2>&1); RC=$?
assert_exit "--dry-run exits 0" 0 "$RC"
assert_contains "--dry-run says what it would move" "$OUT" "providers.toml"
assert_eq "--dry-run moved nothing" "yes" "$([[ -f $H/.code-copilot-team/providers.toml && ! -e $H/.cct/providers.toml ]] && echo yes || echo no)"
OUT=$(HOME=$H CCT_HOME= bash "$CCT" home migrate 2>&1); RC=$?
assert_exit "migrate exits 0 when every entry moved" 0 "$RC"
assert_eq "providers.toml moved into the home" "p" "$(cat "$H/.cct/providers.toml")"
assert_eq "the pi directory moved into the home" "yes" "$([[ -d $H/.cct/pi && ! -e $H/.code-copilot-team/pi ]] && echo yes || echo no)"
assert_eq "the legacy home is left in place (empty), never deleted" "yes" "$([[ -d $H/.code-copilot-team ]] && echo yes || echo no)"
assert_eq "harness.json already in the home is untouched" "h" "$(cat "$H/.cct/harness.json")"
OUT=$(HOME=$H CCT_HOME= bash "$CCT" home migrate 2>&1); RC=$?
assert_exit "a second migrate has nothing to do and exits 0" 0 "$RC"
# conflict: the same name on both sides
printf 'old\n' > "$H/.code-copilot-team/routing.toml"; printf 'new\n' > "$H/.cct/routing.toml"
OUT=$(HOME=$H CCT_HOME= bash "$CCT" home migrate 2>&1); RC=$?
assert_exit "a conflict is left in place and reported with exit 1" 1 "$RC"
assert_contains "...naming the entry" "$OUT" "routing.toml"
assert_eq "...the home's copy is not overwritten" "new" "$(cat "$H/.cct/routing.toml")"
assert_eq "...the legacy copy is not deleted" "old" "$(cat "$H/.code-copilot-team/routing.toml")"
OUT=$(HOME=$H CCT_HOME= bash "$CCT" home 2>&1)
assert_eq "cct home no longer lists moved entries as legacy" "0" "$(grep -c 'providers.toml.*legacy' <<<"$OUT")"
assert_contains "cct home after a refused conflict names the conflict" "$OUT" "routing.toml"
assert_contains "...as a conflict, not as migrated" "$OUT" "conflict: in both homes"
assert_eq "...and does not say nothing is left" "0" "$(grep -c 'nothing left' <<<"$OUT")"
rm -rf "$H"

echo "=== entries whose names begin with two dots ==="
H=$(fresh_home); mkdir -p "$H/.code-copilot-team"; printf 'd\n' > "$H/.code-copilot-team/..hidden"
assert_eq "cct_home_legacy_hits sees a ..name entry" "..hidden" "$(HOME=$H CCT_HOME= bash -c 'source "'"$REPO_DIR"'/scripts/lib/cct-home.sh"; cct_home_legacy_hits')"
OUT=$(HOME=$H CCT_HOME= bash "$CCT" home 2>&1)
assert_contains "cct home lists it as legacy" "$OUT" "..hidden"
OUT=$(HOME=$H CCT_HOME= bash "$CCT" home migrate 2>&1); RC=$?
assert_exit "migrate moves it" 0 "$RC"
assert_eq "...into the home" "d" "$(cat "$H/.cct/..hidden" 2>/dev/null)"
rm -rf "$H"

echo "=== nothing creates or reads an unmigrated entry (#594) ==="
# Each case: the entry is only in the old home; the real script runs; the new
# home must not have it, the old bytes must stand, and the message must name
# the move. Every creator in tests/fixtures/cct-home/callers.txt has a case
# here, in test_home.py, in pi-runtime/ or in test-pi-launcher.sh.
OLD_BYTES='mine, not a template'
CASE_OUT="" CASE_RC=0
case_home() {  # <entry>: H, with the entry only in the old home (a trailing / makes a directory holding "f")
  H=$(fresh_home); mkdir -p "$H/.code-copilot-team"
  case "$1" in
    */) mkdir "$H/.code-copilot-team/${1%/}"; printf '%s\n' "$OLD_BYTES" > "$H/.code-copilot-team/${1}f" ;;
    *)  printf '%s\n' "$OLD_BYTES" > "$H/.code-copilot-team/$1" ;;
  esac
}
unmigrated_case() {  # <name> <entry> <expected exit> <command...>
  local name="$1" entry="$2" want="$3" old; shift 3
  case_home "$entry"
  CASE_RC=0; CASE_OUT=$(cd "$H" && HOME=$H CCT_HOME= "$@" 2>&1 </dev/null) || CASE_RC=$?
  assert_exit "$name: exit" "$want" "$CASE_RC"
  assert_eq "$name: the home does not get ${entry%/}" "no" "$([[ -e $H/.cct/${entry%/} ]] && echo yes || echo no)"
  old="$H/.code-copilot-team/$entry"; [[ "$entry" == */ ]] && old="${old}f"
  assert_eq "$name: the old one is unchanged" "$OLD_BYTES" "$(cat "$old")"
}
says_move() { assert_contains "$1: it names the move" "$CASE_OUT" "cct home migrate"; }   # <name>
rlib() { printf 'set -u; source "%s/scripts/lib/%s"; ' "$REPO_DIR" "$1"; }

# Setup stops before it installs anything.
for e in providers.toml harness.json pi/ session-analytics.json; do
  unmigrated_case "setup.sh, $e" "$e" 1 bash "$REPO_DIR/scripts/setup.sh" --claude-code --pi
  says_move "setup.sh, $e"
  assert_eq "setup.sh, $e: nothing was installed" ".code-copilot-team" "$(ls -A "$H")"
  rm -r "$H"
done
assert_exit "setup.sh --help still works" 0 "$(case_home pi/; HOME=$H CCT_HOME= bash "$REPO_DIR/scripts/setup.sh" --help >/dev/null 2>&1; echo $?)"
for e in providers.toml harness.json; do
  unmigrated_case "the claude-code setup, $e" "$e" 1 bash "$REPO_DIR/adapters/claude-code/setup.sh"
  says_move "the claude-code setup, $e"
  assert_eq "the claude-code setup, $e: nothing was installed" ".code-copilot-team" "$(ls -A "$H")"
  rm -r "$H"
done
for f in --sync --uninstall --repair; do
  unmigrated_case "the pi setup $f" pi/ 1 bash "$REPO_DIR/adapters/pi/setup.sh" "$f"
  says_move "the pi setup $f"
  assert_eq "the pi setup $f: nothing was installed" ".code-copilot-team" "$(ls -A "$H")"
  rm -r "$H"
done

# The hook writes no stamp and says nothing.
STAMP_IN='{"session_id":"s-1","cwd":"/tmp"}'
unmigrated_case "the stamp hook" harness-stamps.jsonl 0 bash -c 'printf "%s" "$1" | bash "$2"' _ "$STAMP_IN" "$REPO_DIR/adapters/claude-code/.claude/hooks/harness-stamp.sh"
assert_eq "the stamp hook: silent" "" "$CASE_OUT"
HOME=$H CCT_HOME= bash "$CCT" home migrate >/dev/null
printf '%s' "$STAMP_IN" | HOME=$H CCT_HOME= bash "$REPO_DIR/adapters/claude-code/.claude/hooks/harness-stamp.sh"
assert_contains "the stamp hook: after migrate it appends to the moved ledger" "$(tr '\n' ' ' < "$H/.cct/harness-stamps.jsonl")" "$OLD_BYTES {\"session_id\":\"s-1\""
rm -r "$H"

# Routing state: unknown is not empty, so reads and every lock refuse.
for call in 'rs_set_profile a1 p cooldown why -' 'rs_read' 'rs_claim_due' 'rs_operator_enable p'; do
  unmigrated_case "routing state, ${call%% *}" routing-state.json "$([[ $call == rs_claim_due ]] && echo 1 || echo 2)" bash -c "$(rlib routing-state.sh) $call"
  says_move "routing state, ${call%% *}"
  rm -r "$H"
done
unmigrated_case "routing state, the tick lock" routing-state.json 2 bash -c "$(rlib routing-state.sh) rs_tick_trylock"
says_move "routing state, the tick lock"
assert_eq "...and no lock is left in the home" "no" "$([[ -e $H/.cct ]] && echo yes || echo no)"
rm -r "$H"
for call in 'rb_reserve p 1' '_rb_ledger_read'; do
  unmigrated_case "the probe ledger, ${call%% *}" routing-probe-ledger.json 2 bash -c "$(rlib routing-probe.sh) $call"
  says_move "the probe ledger, ${call%% *}"
  rm -r "$H"
done

# --llm session stamps and test records.
LLM_LIBS="set -u; for l in llm-catalog llm-resolve cct-statefile llm-compat llm-sessions; do source \"$REPO_DIR/scripts/lib/\$l.sh\"; done; _lss_stamp_json() { echo '{}'; }; "
for call in 'lss_stamp_new pi s1' 'lss_stamp_launch codex l1' 'lss_read pi s1'; do
  unmigrated_case "session stamps, ${call%% *}" llm-sessions/ "$([[ $call == lss_read* ]] && echo 2 || echo 1)" bash -c "$LLM_LIBS $call; rc=\$?; echo \"\$LSS_ERR\"; exit \$rc"
  says_move "session stamps, ${call%% *}"
  rm -r "$H"
done
HEX=$(printf 'a%.0s' $(seq 64))
ATTEMPT="{\"at\":\"2026-01-01T00:00:00Z\",\"outcome\":\"pass\",\"matrix\":{},\"evidence\":{\"digest\":\"$HEX\",\"launch_identity\":\"$HEX\",\"options\":\"$HEX\",\"harness_version\":\"1\",\"rule_version\":1}}"
COMPAT_REL=$(sed -n 's/^LCM_RECORDS_REL="\([^"]*\)".*/\1/p' "$REPO_DIR/scripts/lib/llm-compat.sh")
for call in "lcm_record_attempt pi m1 b1 '$ATTEMPT'" 'lcm_record_read pi m1 b1'; do
  unmigrated_case "test records, ${call%% *}" "${COMPAT_REL%%/*}/" "$([[ $call == lcm_record_read* ]] && echo 2 || echo 1)" bash -c "$LLM_LIBS $call; rc=\$?; echo \"\$LCM_ERR\"; exit \$rc"
  says_move "test records, ${call%% *}"
  rm -r "$H"
done

# Readers say it in place of "not found" (FR-4), and the new path is never
# suggested as a place to copy an example to.
reader_case() {  # <name> <entry> <expected exit> <command...>
  unmigrated_case "$@"; says_move "$1"
  assert_eq "$1: it does not say not found, or copy an example" "0" "$(grep -ciE 'not found|not configured|no registry|no LLM catalog|copy ' <<<"$CASE_OUT")"
  rm -r "$H"
}
RV=$(mktemp -d); mkdir -p "$RV/.cct/review"; printf '{}\n' > "$RV/.cct/review/state.json"
reader_case "peer review (the round runner)" providers.toml 1 bash "$REPO_DIR/scripts/review-round-runner.sh" "$RV"
reader_case "providers-health" providers.toml 1 bash "$REPO_DIR/scripts/providers-health.sh"
reader_case "validate-providers-profile" providers.toml 1 bash "$REPO_DIR/scripts/validate-providers-profile.sh"
reader_case "provider-emit" providers.toml 2 bash "$REPO_DIR/shared/scripts/provider-emit.sh" aider deepseek
reader_case "cct routing status" routing.toml 2 bash "$REPO_DIR/scripts/routing-cli.sh" status
reader_case "cct llm list" llms.toml 2 bash "$CCT" llm list
reader_case "cct llm validate" llms.toml 2 bash "$CCT" llm validate
reader_case "cct llm edit --json" llms.toml 2 bash "$CCT" llm edit --json
reader_case "cct llm sessions" llm-sessions/ 2 bash "$CCT" llm sessions
rm -r "$RV"
MARKER=$(mktemp -d); printf '{}\n' > "$MARKER/pending.json"
reader_case "peer review (the hook's runner)" providers.toml 1 bash "$REPO_DIR/scripts/peer-review-runner.sh" "$MARKER/pending.json"
rm -r "$MARKER"

# An unmigrated routing state stops `cct routing status` too.
case_home routing-state.json; mkdir -p "$H/.cct"; cp "$REPO_DIR/shared/templates/routing/routing.toml.example" "$H/.cct/routing.toml"
CASE_RC=0; CASE_OUT=$(HOME=$H CCT_HOME= bash "$REPO_DIR/scripts/routing-cli.sh" status 2>&1) || CASE_RC=$?
assert_exit "cct routing status, unmigrated state" 1 "$CASE_RC"; says_move "cct routing status, unmigrated state"
rm -r "$H"

# The four --llm launchers, with stand-ins for every program they could start
# (cmux and tmux included): nothing starts while the catalog, or the stamps a
# resumed session's target is read from, are only in the old home.
STUBS=$(mktemp -d)
for b in claude codex kiro-cli pi cmux tmux; do
  printf '#!/bin/sh\nif [ "$1" = --version ]; then echo 99.0.0; exit 0; fi\necho "%s $*" >> "%s/ran"\n' "$b" "$STUBS" > "$STUBS/$b"; chmod +x "$STUBS/$b"
done
launcher() {  # <launcher, from adapters/> <args...>
  env -u CMUX_WORKSPACE_ID -u CMUX_SURFACE_ID -u TMUX PATH="$STUBS:$PATH" CCT_REPO_DIR="$REPO_DIR" bash "$REPO_DIR/adapters/$1" "${@:2}"
}
SID=11111111-2222-4333-8444-555555555555
LAUNCHES='claude-code/claude-code -p hi|claude-code/claude-code -p --resume SID hi
codex/bin/codex-code exec hi|codex/bin/codex-code resume SID
kiro/bin/kiro-code chat hi|kiro/bin/kiro-code chat --resume-id SID
pi/bin/pi-code -p hi|pi/bin/pi-code --session SID -p hi
pi/bin/pi-code -p hi|pi/bin/pi-code --session-id SID -p hi'
while IFS='|' read -r fresh resume; do
  read -r -a args <<<"$fresh"; l="${args[0]##*/}"
  rm -f "$STUBS/ran"
  reader_case "$l --llm, unmigrated catalog" llms.toml 3 launcher "${args[0]}" --llm t "${args[@]:1}"
  read -r -a args <<<"${resume//SID/$SID}"
  unmigrated_case "$l ${args[*]:1:2}, unmigrated stamps" llm-sessions/ 3 launcher "${args[@]}"
  says_move "$l ${args[*]:1:2}, unmigrated stamps"
  assert_eq "$l ${args[*]:1:2}: nothing started" "no" "$([[ -e $STUBS/ran ]] && echo yes || echo no)"
  HOME=$H CCT_HOME= bash "$CCT" home migrate >/dev/null
  (cd "$H" && HOME=$H CCT_HOME= launcher "${args[@]}") >/dev/null 2>&1 </dev/null
  assert_contains "$l ${args[*]:1:2}: after migrate an unstamped session resumes" "$(cat "$STUBS/ran" 2>/dev/null)" "$SID"
  rm -r "$H"
done <<<"$LAUNCHES"
unmigrated_case "claude-code --continue, unmigrated stamps" llm-sessions/ 0 launcher claude-code/claude-code -p --continue hi
assert_contains "claude-code --continue says the LLM is not checked" "$CASE_OUT" "with no check of the LLM"
rm -r "$H" "$STUBS"

reader_case "the supervisor's --routing" routing.toml 64 bash "$REPO_DIR/scripts/cooldown-supervisor.sh" demo --routing --worktree /tmp

echo "=== the way out always works, and an override skips the check (#594 FR-5, FR-7) ==="
case_home providers.toml; printf 'p\n' > "$H/.code-copilot-team/config.toml"
for cmd in "home" "home migrate --dry-run" "doctor --no-network --json"; do
  OUT=$(HOME=$H CCT_HOME= bash "$CCT" $cmd 2>&1) || true
  assert_contains "cct $cmd runs, and names an unmigrated entry" "$OUT" "providers.toml"
done
OUT=$(HOME=$H CCT_HOME= CCT_PROVIDER_PROFILE="$H/mine.toml" bash "$REPO_DIR/scripts/peer-review-runner.sh" "$H/.code-copilot-team/providers.toml" 2>&1) || true
assert_contains "a profile named by CCT_PROVIDER_PROFILE is judged on its own" "$OUT" "not found: $H/mine.toml"
OUT=$(HOME=$H CCT_HOME="$H/other" bash "$REPO_DIR/scripts/providers-health.sh" 2>&1) || true
assert_contains "with CCT_HOME set the old home is not looked at" "$OUT" "not found: $H/other/providers.toml"
HOME=$H CCT_HOME= bash "$CCT" home migrate >/dev/null 2>&1
OUT=$(HOME=$H CCT_HOME= bash "$REPO_DIR/scripts/providers-health.sh" 2>&1) || true
assert_eq "after migrate the same command no longer stops" "0" "$(grep -c 'cct home migrate' <<<"$OUT")"
rm -r "$H"

# The isolated build launcher creates auto-build-isolated/ under the CCT home.
unmigrated_case "auto-build-isolated.sh, auto-build-isolated/" "auto-build-isolated/" 1 \
    bash "$REPO_DIR/scripts/auto-build-isolated.sh" demo-feat
says_move "auto-build-isolated.sh, auto-build-isolated/"
rm -r "$H"

echo "=== every caller of a resolver is listed (#594) ==="
# A new caller may create an entry: it is listed, with whether it does, and a
# creator gets a case above.
CALLERS="$REPO_DIR/tests/fixtures/cct-home/callers.txt"
callers_now() {
  (cd "$REPO_DIR" && git grep -cE '(cct_home_path|cctHomePath)[ (]' -- scripts adapters shared/scripts ':!*/tests/*') \
    | sed 's/:\([0-9]*\)$/	\1/' | LC_ALL=C sort
}
assert_eq "callers.txt lists every file that resolves a path, and how many times" "" \
  "$(LC_ALL=C diff <(grep -v '^#' "$CALLERS" | cut -f1,2 | LC_ALL=C sort) <(callers_now))"

echo "=== setup writes harness.json through the resolver ==="
HJ_RUN='source "'"$REPO_DIR"'/scripts/lib/cct-home.sh"; SCRIPT_DIR="'"$REPO_DIR"'/adapters/claude-code"; eval "$(sed -n "/^write_harness_json()/,/^}/p" "'"$REPO_DIR"'/adapters/claude-code/setup.sh")"; write_harness_json >/dev/null'
H=$(fresh_home)
HOME=$H CCT_HOME= bash -c "$HJ_RUN"
assert_contains "a fresh home gets ~/.cct/harness.json" "$(cat "$H/.cct/harness.json" 2>/dev/null)" "cct_version"
rm -rf "$H"

echo "=== cct home migrate: a target that appears after the check is never overwritten ==="
# The race: the target is created between any check and the move. A PATH shim
# for `ln` (the file mover) and `mkdir` (the directory claimer) creates the
# target right before the real command runs; the real command must refuse.
H=$(fresh_home); mkdir -p "$H/.code-copilot-team/pi" "$H/.cct"
printf 'legacy\n' > "$H/.code-copilot-team/providers.toml"; printf 'inner\n' > "$H/.code-copilot-team/pi/x"
SHIM=$(mktemp -d)
cat > "$SHIM/ln" <<'SH'
#!/usr/bin/env bash
# Races only a target in the new home; migrate's own set-aside and restore
# steps inside the legacy home run untouched.
for last; do :; done
case "$last" in */.cct/*) [[ -e "$last" ]] || printf 'racer\n' > "$last" ;; esac
exec /bin/ln "$@"
SH
cat > "$SHIM/mkdir" <<'SH'
#!/usr/bin/env bash
for last; do :; done
case "$last" in */.cct/pi) /bin/mkdir -p "$last" && printf 'racer\n' > "$last/x" ;; esac
exec /bin/mkdir "$@"
SH
chmod +x "$SHIM/ln" "$SHIM/mkdir"
OUT=$(HOME=$H CCT_HOME= PATH="$SHIM:$PATH" bash "$CCT" home migrate 2>&1); RC=$?
assert_exit "migrate exits 1 when the target won the race" 1 "$RC"
assert_contains "...and reports the file as a conflict" "$OUT" "providers.toml"
assert_eq "...the racer's file is not overwritten" "racer" "$(cat "$H/.cct/providers.toml")"
assert_eq "...the legacy file is not removed" "legacy" "$(cat "$H/.code-copilot-team/providers.toml")"
assert_contains "...and the directory as a conflict" "$OUT" "pi"
assert_eq "...the racer's directory content is not overwritten" "racer" "$(cat "$H/.cct/pi/x")"
assert_eq "...the legacy directory content is not removed" "inner" "$(cat "$H/.code-copilot-team/pi/x")"
rm -r "$SHIM"; rm -rf "$H"

mode_of()  { stat -c '%a' "$1" 2>/dev/null || stat -f '%Lp' "$1"; }   # GNU first, then BSD
mtime_of() { stat -c '%Y' "$1" 2>/dev/null || stat -f '%m' "$1"; }
REAL_PY="$(command -v python3)"

echo "=== cct home migrate: a directory moves whole, with its modes and times ==="
H=$(fresh_home); mkdir -p "$H/.code-copilot-team/secret/inner"
printf 's\n' > "$H/.code-copilot-team/secret/inner/f"
chmod 0600 "$H/.code-copilot-team/secret/inner/f"; chmod 0700 "$H/.code-copilot-team/secret/inner" "$H/.code-copilot-team/secret"
touch -t 202001020304 "$H/.code-copilot-team/secret/inner" "$H/.code-copilot-team/secret"
MT_BEFORE=$(mtime_of "$H/.code-copilot-team/secret")
OUT=$(HOME=$H CCT_HOME= bash -c 'umask 022; bash "'"$CCT"'" home migrate' 2>&1); RC=$?
assert_exit "migrate under umask 022 exits 0" 0 "$RC"
assert_eq "the top directory keeps 0700" "700" "$(mode_of "$H/.cct/secret")"
assert_eq "the nested directory keeps 0700" "700" "$(mode_of "$H/.cct/secret/inner")"
assert_eq "the file keeps 0600" "600" "$(mode_of "$H/.cct/secret/inner/f")"
assert_eq "the directory keeps its mtime" "$MT_BEFORE" "$(mtime_of "$H/.cct/secret")"
assert_eq "nothing of the directory is left in the legacy home" "no" "$([[ -e $H/.code-copilot-team/secret ]] && echo yes || echo no)"
rm -rf "$H"

echo "=== cct home migrate: a directory is never left split between the homes ==="
# Collision after the claim: a PATH shim for python3 (which performs the
# rename) drops a file into the claimed target first. The rename must fail,
# the legacy directory must be intact, and the report must say conflict.
H=$(fresh_home); mkdir -p "$H/.code-copilot-team/pi" "$H/.cct"
printf 'a\n' > "$H/.code-copilot-team/pi/a"; printf 'b\n' > "$H/.code-copilot-team/pi/b"
SHIM=$(mktemp -d)
cat > "$SHIM/python3" <<SH
#!/usr/bin/env bash
for last; do :; done
case "\$last" in */.cct/pi) printf 'racer\n' > "\$last/x" ;; esac
exec "$REAL_PY" "\$@"
SH
chmod +x "$SHIM/python3"
OUT=$(HOME=$H CCT_HOME= PATH="$SHIM:$PATH" bash "$CCT" home migrate 2>&1); RC=$?
assert_exit "a collision inside the claim exits 1" 1 "$RC"
assert_contains "...and is reported as a conflict" "$OUT" "conflict: pi"
assert_eq "...the legacy directory is intact (both files)" "a b" "$(ls "$H/.code-copilot-team/pi" | tr '\n' ' ' | sed 's/ $//')"
assert_eq "...the home directory holds only the racer's file" "x" "$(ls "$H/.cct/pi" | tr '\n' ' ' | sed 's/ $//')"
assert_eq "...no file was moved" "0" "$(grep -cE '^moved [^0-9]' <<<"$OUT")"
# Operational failure mid-move: the rename itself fails. Nothing moved, and the
# empty claim is withdrawn so a retry starts clean.
printf '#!/usr/bin/env bash\nexit 2\n' > "$SHIM/python3"
rm -r "$H/.cct/pi"
OUT=$(HOME=$H CCT_HOME= PATH="$SHIM:$PATH" bash "$CCT" home migrate 2>&1); RC=$?
assert_exit "a failed rename exits 2" 2 "$RC"
assert_eq "...the legacy directory is intact" "a b" "$(ls "$H/.code-copilot-team/pi" | tr '\n' ' ' | sed 's/ $//')"
assert_eq "...and the claim is withdrawn (no pi in the home)" "no" "$([[ -e $H/.cct/pi ]] && echo yes || echo no)"
OUT=$(HOME=$H CCT_HOME= bash "$CCT" home migrate 2>&1); RC=$?
assert_exit "...so a plain retry completes" 0 "$RC"
assert_eq "...with both files in the home" "a b" "$(ls "$H/.cct/pi" | tr '\n' ' ' | sed 's/ $//')"
# A directory merely named like a stage is not this run's: reported, never deleted.
mkdir -p "$H/.cct/.cct-migrate.user-data"; printf 'keep\n' > "$H/.cct/.cct-migrate.user-data/important"
printf 'c\n' > "$H/.code-copilot-team/later.toml"
OUT=$(HOME=$H CCT_HOME= bash "$CCT" home migrate 2>&1); RC=$?
assert_exit "migrate still completes beside an unidentified stage" 0 "$RC"
assert_contains "an unidentified .cct-migrate.* directory is reported" "$OUT" ".cct-migrate.user-data"
assert_contains "...as not touched" "$OUT" "not touched"
assert_eq "...and its contents survive" "keep" "$(cat "$H/.cct/.cct-migrate.user-data/important")"
rm -r "$SHIM"; rm -rf "$H"

echo "=== cct home migrate: the cross-device path (staged copy, then publish) ==="
# The first rename_dir call is the direct rename; a python3 shim makes it
# report EXDEV (exit 3) once, so the staged copy runs, and the publication
# rename is real. The marker file counts the calls.
H=$(fresh_home); mkdir -p "$H/.code-copilot-team/secret/inner" "$H/.cct"
printf 's\n' > "$H/.code-copilot-team/secret/inner/f"
chmod 0600 "$H/.code-copilot-team/secret/inner/f"; chmod 0700 "$H/.code-copilot-team/secret/inner" "$H/.code-copilot-team/secret"
SHIM=$(mktemp -d)
cat > "$SHIM/python3" <<SH
#!/usr/bin/env bash
# Acts only on a rename INTO the new home: the first reports EXDEV (forcing
# the staged path), later ones apply the mode. Renames inside the legacy
# home (set aside, restore) run for real.
for last; do :; done
case "\$last" in */.cct/*) ;; *) exec "$REAL_PY" "\$@" ;; esac
if [[ ! -e "$SHIM/first-done" ]]; then touch "$SHIM/first-done"; exit 3; fi
case "\$(cat "$SHIM/mode" 2>/dev/null)" in
  conflict) printf 'racer\n' > "\$last/x" ;;
  fail) exit 2 ;;
  term) kill -TERM \$PPID; sleep 1; exit 2 ;;
  term-after) "$REAL_PY" "\$@"; rc=\$?; kill -TERM \$PPID; sleep 1; exit \$rc ;;
esac
exec "$REAL_PY" "\$@"
SH
chmod +x "$SHIM/python3"
OUT=$(HOME=$H CCT_HOME= PATH="$SHIM:$PATH" bash -c 'umask 022; bash "'"$CCT"'" home migrate' 2>&1); RC=$?
assert_exit "a cross-device directory move publishes and keeps both copies (exit 1)" 1 "$RC"
assert_contains "...reported as copied across filesystems" "$OUT" "copied across filesystems"
assert_eq "...the content arrives" "s" "$(cat "$H/.cct/secret/inner/f")"
assert_eq "...with 0700 on the top directory" "700" "$(mode_of "$H/.cct/secret")"
assert_eq "...0700 on the nested directory" "700" "$(mode_of "$H/.cct/secret/inner")"
assert_eq "...0600 on the file" "600" "$(mode_of "$H/.cct/secret/inner/f")"
assert_eq "...the legacy tree is kept under its own name, never deleted" "s" "$(cat "$H/.code-copilot-team/secret/inner/f" 2>/dev/null)"
assert_eq "...and no set-aside name is left behind" "" "$(ls -A "$H/.code-copilot-team" | grep '^\.cct-migrate-aside\.' || true)"
assert_eq "...and no staging directory is left behind" "" "$(ls -d "$H"/.cct/.cct-migrate.* 2>/dev/null)"
# Publication conflict after the copy: the claim gained a file meanwhile.
mkdir -p "$H/.code-copilot-team/pi"; printf 'a\n' > "$H/.code-copilot-team/pi/a"
rm "$SHIM/first-done"; echo conflict > "$SHIM/mode"
OUT=$(HOME=$H CCT_HOME= PATH="$SHIM:$PATH" bash "$CCT" home migrate 2>&1); RC=$?
assert_exit "a collision at publication exits 1" 1 "$RC"
assert_contains "...reported as a conflict" "$OUT" "conflict: pi"
assert_eq "...the legacy directory is intact" "a" "$(ls "$H/.code-copilot-team/pi")"
assert_eq "...the home holds only the racer's file" "x" "$(ls "$H/.cct/pi")"
assert_eq "...and the staged copy is removed" "" "$(ls -d "$H"/.cct/.cct-migrate.* 2>/dev/null)"
# Publication failure after the copy: claim withdrawn, stage removed, retry completes.
rm -r "$H/.cct/pi"; rm "$SHIM/first-done"; echo fail > "$SHIM/mode"
OUT=$(HOME=$H CCT_HOME= PATH="$SHIM:$PATH" bash "$CCT" home migrate 2>&1); RC=$?
assert_exit "a failed publication exits 2" 2 "$RC"
assert_eq "...the legacy directory is intact" "a" "$(ls "$H/.code-copilot-team/pi")"
assert_eq "...the claim is withdrawn" "no" "$([[ -e $H/.cct/pi ]] && echo yes || echo no)"
assert_eq "...the staged copy is removed" "" "$(ls -d "$H"/.cct/.cct-migrate.* 2>/dev/null)"
# A signal during publication: the trap withdraws this run's stage and claim only.
mkdir -p "$H/.cct/.cct-migrate.user-data"; printf 'keep\n' > "$H/.cct/.cct-migrate.user-data/important"
rm "$SHIM/first-done"; echo term > "$SHIM/mode"
OUT=$(HOME=$H CCT_HOME= PATH="$SHIM:$PATH" bash "$CCT" home migrate 2>&1); RC=$?
assert_exit "SIGTERM mid-move exits 143" 143 "$RC"
assert_eq "...the legacy directory is intact" "a" "$(ls "$H/.code-copilot-team/pi")"
assert_eq "...this run's claim is withdrawn" "no" "$([[ -e $H/.cct/pi ]] && echo yes || echo no)"
assert_eq "...this run's stage is removed, the user's look-alike is kept" ".cct-migrate.user-data" "$(ls -d "$H"/.cct/.cct-migrate.* 2>/dev/null | xargs -n1 basename)"
rm "$SHIM/mode"; rm "$SHIM/first-done"
OUT=$(HOME=$H CCT_HOME= PATH="$SHIM:$PATH" bash "$CCT" home migrate 2>&1); RC=$?
assert_exit "...and the next run publishes, keeping both copies (exit 1)" 1 "$RC"
assert_eq "...with the directory in the home" "a" "$(ls "$H/.cct/pi")"
# A signal right AFTER a successful publication rename: the claim's path now
# holds the migrated directory (another inode), which the trap must not touch.
# Same filesystem, an empty legacy directory (the only shape rmdir could eat):
mkdir "$H/.code-copilot-team/empty"
touch "$SHIM/first-done"; echo term-after > "$SHIM/mode"   # first-done present: the first (real) rename is the one signalled after
OUT=$(HOME=$H CCT_HOME= PATH="$SHIM:$PATH" bash "$CCT" home migrate 2>&1); RC=$?
assert_exit "SIGTERM after a successful rename exits 143" 143 "$RC"
assert_eq "...the published empty directory survives" "yes" "$([[ -d $H/.cct/empty ]] && echo yes || echo no)"
assert_eq "...the legacy copy is gone (it was moved)" "no" "$([[ -e $H/.code-copilot-team/empty ]] && echo yes || echo no)"
assert_eq "...the directory is never missing from both homes" "yes" "$([[ -d $H/.cct/empty || -d $H/.code-copilot-team/empty ]] && echo yes || echo no)"
# Cross-device, signalled after the publication rename: the published tree and
# the not-yet-removed legacy copy both stand; the stage is withdrawn.
mkdir -p "$H/.code-copilot-team/vol"; printf 'v\n' > "$H/.code-copilot-team/vol/f"
rm "$SHIM/first-done"
OUT=$(HOME=$H CCT_HOME= PATH="$SHIM:$PATH" bash "$CCT" home migrate 2>&1); RC=$?
assert_exit "SIGTERM after a cross-device publication exits 143" 143 "$RC"
assert_eq "...the published directory survives with its content" "v" "$(cat "$H/.cct/vol/f" 2>/dev/null)"
assert_eq "...the directory is never missing from both homes" "yes" "$([[ -d $H/.cct/vol || -d $H/.code-copilot-team/vol ]] && echo yes || echo no)"
assert_eq "...this run's stage is withdrawn, the user's look-alike kept" ".cct-migrate.user-data" "$(ls -d "$H"/.cct/.cct-migrate.* 2>/dev/null | xargs -n1 basename)"
rm -r "$SHIM"; rm -rf "$H"

echo "=== cct home migrate: the legacy side is never deleted out from under a writer ==="
# (1) Same filesystem, a file: a writer atomically replaces the legacy file
# right after migrate links the set-aside object into the home. The writer's
# new file must survive at the legacy name, and the pair is a conflict.
H=$(fresh_home); mkdir -p "$H/.code-copilot-team" "$H/.cct"; printf 'old\n' > "$H/.code-copilot-team/providers.toml"
SHIM=$(mktemp -d)
cat > "$SHIM/ln" <<SH
#!/usr/bin/env bash
for last; do :; done
/bin/ln "\$@"; rc=\$?
case "\$last" in */.cct/providers.toml) printf 'new\n' > "$H/.code-copilot-team/.w"; /bin/mv -f "$H/.code-copilot-team/.w" "$H/.code-copilot-team/providers.toml" ;; esac
exit \$rc
SH
chmod +x "$SHIM/ln"
OUT=$(HOME=$H CCT_HOME= PATH="$SHIM:$PATH" bash "$CCT" home migrate 2>&1); RC=$?
assert_exit "a legacy file replaced during migrate is a conflict (exit 1)" 1 "$RC"
assert_contains "...reported as written again" "$OUT" "written again"
assert_eq "...the home has the object that was migrated" "old" "$(cat "$H/.cct/providers.toml")"
assert_eq "...the writer's new legacy file is not deleted" "new" "$(cat "$H/.code-copilot-team/providers.toml")"
assert_eq "...and no set-aside name is left behind" "" "$(ls -A "$H/.code-copilot-team" | grep '^\.cct-migrate-aside\.' || true)"
rm -r "$SHIM"; rm -rf "$H"

# (2) Cross-device, a directory: the legacy tree changes after the copy and
# before publication. The home gets the copy as it was; the legacy tree is put
# back with the later change; nothing is deleted.
H=$(fresh_home); mkdir -p "$H/.code-copilot-team/pi" "$H/.cct"; printf 'a\n' > "$H/.code-copilot-team/pi/a"
SHIM=$(mktemp -d)
cat > "$SHIM/python3" <<SH
#!/usr/bin/env bash
for last; do :; done
case "\$last" in */.cct/*) ;; *) exec "$REAL_PY" "\$@" ;; esac
if [[ ! -e "$SHIM/first-done" ]]; then touch "$SHIM/first-done"; exit 3; fi
for d in "$H"/.code-copilot-team/.cct-migrate-aside.*; do [[ -d "\$d" ]] && printf 'late\n' > "\$d/late.txt"; done
exec "$REAL_PY" "\$@"
SH
chmod +x "$SHIM/python3"
OUT=$(HOME=$H CCT_HOME= PATH="$SHIM:$PATH" bash "$CCT" home migrate 2>&1); RC=$?
assert_exit "a legacy tree changed during a cross-device copy is a conflict (exit 1)" 1 "$RC"
assert_contains "...reported as copied across filesystems, both kept" "$OUT" "copied across filesystems"
assert_eq "...the home has the copy as it was" "a" "$(ls "$H/.cct/pi" | tr '\n' ' ' | sed 's/ $//')"
assert_eq "...the legacy tree is back with the later change" "a late.txt" "$(ls "$H/.code-copilot-team/pi" | tr '\n' ' ' | sed 's/ $//')"
assert_eq "...and no set-aside name is left behind" "" "$(ls -A "$H/.code-copilot-team" | grep '^\.cct-migrate-aside\.' || true)"
rm -r "$SHIM"; rm -rf "$H"

# (3) Cross-device, a file: the set-aside file changes after the copy and
# before the copy is linked into the home. Same outcome as (2).
H=$(fresh_home); mkdir -p "$H/.code-copilot-team" "$H/.cct"; printf 'old\n' > "$H/.code-copilot-team/routing.toml"
SHIM=$(mktemp -d)
cat > "$SHIM/ln" <<SH
#!/usr/bin/env bash
for last; do :; done
case "\$last" in
  */.cct/routing.toml)
    if [[ ! -e "$SHIM/first-done" ]]; then touch "$SHIM/first-done"; exit 1; fi   # as if across devices
    for f in "$H"/.code-copilot-team/.cct-migrate-aside.*; do [[ -f "\$f" ]] && printf 'later\n' >> "\$f"; done ;;
esac
exec /bin/ln "\$@"
SH
chmod +x "$SHIM/ln"
OUT=$(HOME=$H CCT_HOME= PATH="$SHIM:$PATH" bash "$CCT" home migrate 2>&1); RC=$?
assert_exit "a legacy file changed during a cross-device copy is a conflict (exit 1)" 1 "$RC"
assert_eq "...the home has the copy as it was" "old" "$(cat "$H/.cct/routing.toml")"
assert_eq "...the legacy file is back with the later change" "old later" "$(tr '\n' ' ' < "$H/.code-copilot-team/routing.toml" | sed 's/ $//')"
assert_eq "...and no set-aside name is left behind" "" "$(ls -A "$H/.code-copilot-team" | grep '^\.cct-migrate-aside\.' || true)"
rm -r "$SHIM"; rm -rf "$H"

# (3b) The review's case: a writer holding the set-aside file changes it
# AFTER the copy is published. Nothing is deleted, so the later write
# survives in the legacy copy.
H=$(fresh_home); mkdir -p "$H/.code-copilot-team" "$H/.cct"; printf 'old\n' > "$H/.code-copilot-team/routing.toml"
SHIM=$(mktemp -d)
cat > "$SHIM/ln" <<SH
#!/usr/bin/env bash
for last; do :; done
case "\$last" in
  */.cct/routing.toml)
    if [[ ! -e "$SHIM/first-done" ]]; then touch "$SHIM/first-done"; exit 1; fi   # as if across devices
    /bin/ln "\$@"; rc=\$?
    for f in "$H"/.code-copilot-team/.cct-migrate-aside.*; do [[ -f "\$f" ]] && printf 'new\n' > "\$f"; done   # the late write
    exit \$rc ;;
esac
exec /bin/ln "\$@"
SH
chmod +x "$SHIM/ln"
OUT=$(HOME=$H CCT_HOME= PATH="$SHIM:$PATH" bash "$CCT" home migrate 2>&1); RC=$?
assert_exit "a write after a cross-device publish is never lost (exit 1)" 1 "$RC"
assert_eq "...the home has the published copy" "old" "$(cat "$H/.cct/routing.toml")"
assert_eq "...the legacy copy keeps the later write" "new" "$(cat "$H/.code-copilot-team/routing.toml" 2>/dev/null || echo MISSING)"
rm -r "$SHIM"; rm -rf "$H"

# (3c) A writer recreates the legacy name during a cross-device copy: the
# set-aside copy cannot go back, so it stays under its private name and the
# exact path is reported.
H=$(fresh_home); mkdir -p "$H/.code-copilot-team" "$H/.cct"; printf 'old\n' > "$H/.code-copilot-team/routing.toml"
SHIM=$(mktemp -d)
cat > "$SHIM/ln" <<SH
#!/usr/bin/env bash
for last; do :; done
case "\$last" in
  */.cct/routing.toml)
    if [[ ! -e "$SHIM/first-done" ]]; then touch "$SHIM/first-done"; exit 1; fi
    printf 'recreated\n' > "$H/.code-copilot-team/routing.toml" ;;
esac
exec /bin/ln "\$@"
SH
chmod +x "$SHIM/ln"
OUT=$(HOME=$H CCT_HOME= PATH="$SHIM:$PATH" bash "$CCT" home migrate 2>&1); RC=$?
ASIDE=$(ls -d "$H"/.code-copilot-team/.cct-migrate-aside.* 2>/dev/null | head -1)
assert_exit "a legacy name recreated during a cross-device copy is a conflict (exit 1)" 1 "$RC"
assert_eq "...the writer's recreated file is kept" "recreated" "$(cat "$H/.code-copilot-team/routing.toml")"
assert_eq "...the set-aside copy is kept under its private name" "old" "$(cat "$ASIDE" 2>/dev/null || echo MISSING)"
assert_contains "...and its exact path is reported" "$OUT" "$ASIDE"
rm -r "$SHIM"; rm -rf "$H"

# (4) A set-aside entry left by an interrupted run is never listed, served or
# migrated, only noted.
H=$(fresh_home); mkdir -p "$H/.code-copilot-team/.cct-migrate-aside.abc123"; printf 'k\n' > "$H/.code-copilot-team/.cct-migrate-aside.abc123/f"
assert_eq "cct_home_legacy_hits does not list a set-aside entry" "" "$(HOME=$H CCT_HOME= bash -c 'source "'"$REPO_DIR"'/scripts/lib/cct-home.sh"; cct_home_legacy_hits')"
OUT=$(HOME=$H CCT_HOME= bash "$CCT" home migrate 2>&1)
assert_contains "migrate notes it" "$OUT" "migrate set aside (interrupted, or kept because the name was recreated)"
assert_eq "...and leaves it exactly where it is" "k" "$(cat "$H/.code-copilot-team/.cct-migrate-aside.abc123/f" 2>/dev/null)"
rm -rf "$H"

echo "=== #463: a non-empty profile, its backups and a ledger keep every byte ==="
sha_of() { { sha256sum "$1" 2>/dev/null || shasum -a 256 "$1"; } | cut -d' ' -f1; }
seed_profile() {  # <home> → the legacy profile, four backups and a 0600 ledger, all non-empty
  mkdir -p "$1/.code-copilot-team" "$1/.cct"
  local n
  for n in providers.toml providers.toml.bak-2026-10-24 providers.toml.bak-20260808-091632 providers.toml.bak-20260909-run2 providers.toml.bak-20260910-deepseek; do
    printf '[defaults]\npeer_for.claude = "deepseek"\n\n[providers.deepseek]\ntype = "openai-compatible"\napi_key_env = "DEEPSEEK_API_KEY"\n# %s\n' "$n" > "$1/.code-copilot-team/$n"
  done
  printf '{"probes": [1, 2, 3]}\n' > "$1/.code-copilot-team/routing-probe-ledger.json"; chmod 0600 "$1/.code-copilot-team/routing-probe-ledger.json"
}
PROFILE_SET="providers.toml providers.toml.bak-2026-10-24 providers.toml.bak-20260808-091632 providers.toml.bak-20260909-run2 providers.toml.bak-20260910-deepseek routing-probe-ledger.json"
# Same filesystem: every file arrives in the home with its bytes and mode.
H=$(fresh_home); seed_profile "$H"
declare_sums=""; for n in $PROFILE_SET; do declare_sums+="$n=$(sha_of "$H/.code-copilot-team/$n") "; done
OUT=$(HOME=$H CCT_HOME= bash "$CCT" home migrate 2>&1); RC=$?
assert_exit "migrating the profile set exits 0" 0 "$RC"
got=""; for n in $PROFILE_SET; do got+="$n=$(sha_of "$H/.cct/$n") "; done
assert_eq "every file in the home has the bytes it had in the legacy home (sha256)" "$declare_sums" "$got"
empty=$(find "$H/.cct" -maxdepth 1 -type f -size 0 | wc -l | tr -d ' ')
assert_eq "...and none of them is empty" "0" "$empty"
assert_eq "...and the ledger keeps its 0600 mode" "600" "$(mode_of "$H/.cct/routing-probe-ledger.json")"
rm -rf "$H"
# Across filesystems (ln refuses each first link): the home gets the same bytes
# and every legacy original is kept, never deleted.
H=$(fresh_home); seed_profile "$H"
declare_sums=""; for n in $PROFILE_SET; do declare_sums+="$n=$(sha_of "$H/.code-copilot-team/$n") "; done
SHIM=$(mktemp -d)
cat > "$SHIM/ln" <<SH
#!/usr/bin/env bash
for last; do :; done
case "\$last" in */.cct/*) m="$SHIM/first-\${last##*/}"; if [[ ! -e "\$m" ]]; then touch "\$m"; exit 1; fi ;; esac
exec /bin/ln "\$@"
SH
chmod +x "$SHIM/ln"
OUT=$(HOME=$H CCT_HOME= PATH="$SHIM:$PATH" bash "$CCT" home migrate 2>&1); RC=$?
assert_exit "across filesystems the profile set is copied and reported (exit 1)" 1 "$RC"
got=""; for n in $PROFILE_SET; do got+="$n=$(sha_of "$H/.cct/$n") "; done
assert_eq "...every home copy has the original bytes (sha256)" "$declare_sums" "$got"
got=""; for n in $PROFILE_SET; do got+="$n=$(sha_of "$H/.code-copilot-team/$n") "; done
assert_eq "...and every legacy original is kept with its bytes" "$declare_sums" "$got"
rm -r "$SHIM"; rm -rf "$H"

echo "=== cct home migrate output is safe to paste back into a shell ==="
# A pasted "moved: x -> /path/x" once emptied six real files (zsh opened the
# path for writing before failing on "moved:"). Every line migrate and
# --dry-run print, on every path, must carry none of > < | ; & $ or backtick.
PASTE_OUT=""
H=$(fresh_home); mkdir -p "$H/.code-copilot-team/pi" "$H/.cct/.cct-migrate.stale" "$H/.code-copilot-team/.cct-migrate-aside.old"
printf 'p\n' > "$H/.code-copilot-team/providers.toml"; printf 'a\n' > "$H/.code-copilot-team/pi/a"
printf 'old\n' > "$H/.code-copilot-team/routing.toml"; printf 'new\n' > "$H/.cct/routing.toml"
PASTE_OUT+=$(HOME=$H CCT_HOME= bash "$CCT" home migrate --dry-run 2>&1)$'\n'
PASTE_OUT+=$(HOME=$H CCT_HOME= bash "$CCT" home migrate 2>&1)$'\n'
PASTE_OUT+=$(HOME=$H CCT_HOME= bash "$CCT" home migrate 2>&1)$'\n'
rm -rf "$H"
# written again during the move
H=$(fresh_home); mkdir -p "$H/.code-copilot-team" "$H/.cct"; printf 'old\n' > "$H/.code-copilot-team/providers.toml"
SHIM=$(mktemp -d)
cat > "$SHIM/ln" <<SH
#!/usr/bin/env bash
for last; do :; done
/bin/ln "\$@"; rc=\$?
case "\$last" in */.cct/providers.toml) printf 'new\n' > "$H/.code-copilot-team/providers.toml" ;; esac
exit \$rc
SH
chmod +x "$SHIM/ln"
PASTE_OUT+=$(HOME=$H CCT_HOME= PATH="$SHIM:$PATH" bash "$CCT" home migrate 2>&1)$'\n'
rm -r "$SHIM"; rm -rf "$H"
# across filesystems, both kept: a directory (python3 rename reports EXDEV once) and a file (ln fails once)
H=$(fresh_home); mkdir -p "$H/.code-copilot-team/pi" "$H/.cct"; printf 'a\n' > "$H/.code-copilot-team/pi/a"; printf 'r\n' > "$H/.code-copilot-team/routing.toml"
SHIM=$(mktemp -d)
cat > "$SHIM/python3" <<SH
#!/usr/bin/env bash
for last; do :; done
case "\$last" in */.cct/*) ;; *) exec "$REAL_PY" "\$@" ;; esac
if [[ ! -e "$SHIM/py-first" ]]; then touch "$SHIM/py-first"; exit 3; fi
exec "$REAL_PY" "\$@"
SH
cat > "$SHIM/ln" <<SH
#!/usr/bin/env bash
for last; do :; done
case "\$last" in */.cct/routing.toml) if [[ ! -e "$SHIM/ln-first" ]]; then touch "$SHIM/ln-first"; exit 1; fi ;; esac
exec /bin/ln "\$@"
SH
chmod +x "$SHIM/python3" "$SHIM/ln"
PASTE_OUT+=$(HOME=$H CCT_HOME= PATH="$SHIM:$PATH" bash "$CCT" home migrate 2>&1)$'\n'
rm -r "$SHIM"; rm -rf "$H"
assert_contains "the paste check saw a move" "$PASTE_OUT" "moved providers.toml into"
assert_contains "...a dry-run line" "$PASTE_OUT" "would move "
assert_contains "...a conflict" "$PASTE_OUT" "conflict: routing.toml"
assert_contains "...a leftover note" "$PASTE_OUT" "not touched"
assert_contains "...a legacy name written again" "$PASTE_OUT" "written again"
assert_contains "...a cross-filesystem copy" "$PASTE_OUT" "copied across filesystems"
UNSAFE=$(printf '%s\n' "$PASTE_OUT" | grep -nE '[<>|;&$`]' || true)
assert_eq "no migrate or --dry-run line contains a shell metacharacter" "" "$UNSAFE"

echo ""
echo "========================================="
echo "  Results: $PASS passed, $FAIL failed"
echo "========================================="
if [[ "$PASS" -ne "${TEST_CCT_HOME_EXPECTED_PASS:-0}" ]]; then
  echo "  FAIL: assertion-count drift (expected ${TEST_CCT_HOME_EXPECTED_PASS:-0}, got $PASS)"
  FAIL=$((FAIL + 1))
fi
[[ $FAIL -gt 0 ]] && exit 1
exit 0
