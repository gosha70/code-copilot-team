#!/usr/bin/env bash
# test-claude-code-launcher.sh — #195: the branded launcher's headless
# passthrough and autonomous `build` entry, plus the driver's branded
# default. All claude invocations are mocked; no cmux/tmux, no network.
#
# Run from the repo root: bash tests/test-claude-code-launcher.sh

set -uo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=/dev/null
source "$SCRIPT_DIR/test-counts.env"
LAUNCHER="$REPO_DIR/adapters/claude-code/claude-code"

PASS=0; FAIL=0
assert_exit() {
    local name="$1" expected="$2" actual="$3"
    if [[ "$actual" -eq "$expected" ]]; then PASS=$((PASS+1)); echo "  PASS: $name (exit $actual)";
    else FAIL=$((FAIL+1)); echo "  FAIL: $name (expected exit $expected, got $actual)"; fi
}
assert_contains() {
    local name="$1" haystack="$2" needle="$3"
    if echo "$haystack" | grep -qF -- "$needle"; then PASS=$((PASS+1)); echo "  PASS: $name";
    else FAIL=$((FAIL+1)); echo "  FAIL: $name (expected to contain '$needle')"; fi
}
assert_eq() {
    local name="$1" expected="$2" actual="$3"
    if [[ "$expected" == "$actual" ]]; then PASS=$((PASS+1)); echo "  PASS: $name";
    else FAIL=$((FAIL+1)); echo "  FAIL: $name (expected '$expected', got '$actual')"; fi
}

# Mock claude: records argv + selected env, echoes a result marker,
# exits per MOCK_CLAUDE_RC. First on PATH for every launcher run.
MOCK_BIN=$(mktemp -d)
cat > "$MOCK_BIN/claude" << 'MOCK'
#!/usr/bin/env bash
{
    printf 'ARGV:'; printf ' %q' "$@"; printf '\n'
    printf 'BUN_OPTIONS:%s\n' "${BUN_OPTIONS:-}"
    printf 'PWD:%s\n' "$PWD"
    printf 'PEER:%s %s\n' "${CCT_PEER_REVIEW_ENABLED-<unset>}" "${CCT_PEER_PROVIDER-<unset>}"
} >> "${MOCK_CLAUDE_LOG:?}"
echo '{"subtype":"success","result":"mock headless output"}'
exit "${MOCK_CLAUDE_RC:-0}"
MOCK
chmod +x "$MOCK_BIN/claude"
# tmux/cmux canaries: if the launcher ever attaches a multiplexer in
# headless mode, these record the violation instead of hanging the suite.
for mux in tmux cmux; do
    cat > "$MOCK_BIN/$mux" << MOCK
#!/usr/bin/env bash
echo "MUX-VIOLATION:$mux \$*" >> "\${MUX_LOG:?}"
exit 0
MOCK
    chmod +x "$MOCK_BIN/$mux"
done

# Isolated HOME so ~/.claude/logs writes never touch the real one.
FAKE_HOME=$(mktemp -d)
run_launcher() {
    RC=0
    OUTPUT=$(cd "${RUN_DIR:-$REPO_DIR}" && \
        HOME="$FAKE_HOME" PATH="$MOCK_BIN:$PATH" \
        MOCK_CLAUDE_LOG="$CLAUDE_LOG" MUX_LOG="$MUX_LOG" \
        TMUX= CMUX_SESSION= \
        bash "$LAUNCHER" "$@" 2>&1) || RC=$?
}
new_logs() { CLAUDE_LOG=$(mktemp); MUX_LOG=$(mktemp); }

trap 'rm -rf "$MOCK_BIN" "$FAKE_HOME"' EXIT

echo "=== claude-code launcher tests (#195) ==="

# ── Headless passthrough ──
new_logs
run_launcher -p "build the thing" --output-format json --permission-mode acceptEdits --max-turns 10
assert_exit "headless -p invocation succeeds" 0 "$RC"
assert_contains "stdout is pure claude output" "$OUTPUT" "mock headless output"
assert_contains "all driver flags forwarded verbatim" "$(cat "$CLAUDE_LOG")" \
    "ARGV: -p build\\ the\\ thing --output-format json --permission-mode acceptEdits --max-turns 10"
assert_eq "no multiplexer attached in headless mode" "" "$(cat "$MUX_LOG")"
assert_contains "headless session inherits the BUN_OPTIONS ipv4 fix" \
    "$(cat "$CLAUDE_LOG")" "BUN_OPTIONS:--dns-result-order=ipv4first"
assert_eq "headless invocation recorded in the launcher log" "1" \
    "$(ls "$FAKE_HOME/.claude/logs/" | grep -c '^headless-')"

# -p's value is a PROMPT, never a project path (the pre-#195 failure).
new_logs
run_launcher -p "no/such/path shaped prompt" --output-format json
assert_exit "path-shaped prompt still runs headless" 0 "$RC"
assert_eq "prompt not consumed as a directory" "0" \
    "$(echo "$OUTPUT" | grep -c "does not exist")"

# --resume <id> before -p forwards verbatim (the driver's resume form).
new_logs
run_launcher --resume mock-session-1 -p "continue" --output-format json
assert_contains "resume id forwarded, not swallowed by wrapper parsing" \
    "$(cat "$CLAUDE_LOG")" "ARGV: --resume mock-session-1 -p continue --output-format json"

# Exit code fidelity: the driver branches on claude's exit code.
new_logs
MOCK_CLAUDE_RC=3 run_launcher -p "fail please" --output-format json
assert_exit "claude's exit code passes through untouched" 3 "$RC"

# --version probe (the driver's preflight) passes through.
new_logs
run_launcher --version
assert_exit "--version probe succeeds" 0 "$RC"
assert_contains "--version forwarded to claude" "$(cat "$CLAUDE_LOG")" "ARGV: --version"

# A -p AFTER a wrapper subcommand is that subcommand's business.
new_logs
run_launcher list
assert_eq "wrapper subcommand before -p is not hijacked" "0" \
    "$(grep -c 'ARGV' "$CLAUDE_LOG")"

# ── build subcommand ──
# Fixture "repo": a stub driver recording argv + CCT_PROJECT_DIR.
FAKE_REPO=$(mktemp -d)
mkdir -p "$FAKE_REPO/scripts"
DRIVER_LOG=$(mktemp)
cat > "$FAKE_REPO/scripts/auto-build-loop.sh" << STUB
#!/usr/bin/env bash
exit 0
STUB
# #671: cct build launches the isolated entry point, which is the fresh
# child process (the live stub driver above only satisfies repo resolution).
cat > "$FAKE_REPO/scripts/auto-build-isolated.sh" << STUB
#!/usr/bin/env bash
printf 'DRIVER-ARGV:%s\n' "\$*" >> "$DRIVER_LOG"
printf 'DRIVER-PROJECT:%s\n' "\${CCT_PROJECT_DIR:-}" >> "$DRIVER_LOG"
exit 0
STUB
PROJ=$(mktemp -d)
new_logs
RUN_DIR="$PROJ" CCT_REPO_DIR="$FAKE_REPO" run_launcher build demo-feat --profile pr --dry-run
assert_exit "build subcommand delegates to the driver" 0 "$RC"
assert_contains "feature id and driver flags forwarded" "$(cat "$DRIVER_LOG")" \
    "DRIVER-ARGV:demo-feat --profile pr --dry-run"
assert_contains "CCT_PROJECT_DIR is the invoking project" "$(cat "$DRIVER_LOG")" \
    "DRIVER-PROJECT:$PROJ"
assert_eq "build never touches claude directly" "0" "$(grep -c 'ARGV' "$CLAUDE_LOG")"
assert_eq "build never attaches a multiplexer" "" "$(cat "$MUX_LOG")"
assert_eq "no --dangerously-skip-permissions anywhere in the new paths" "0" \
    "$(grep -c 'dangerously-skip-permissions' "$DRIVER_LOG" "$CLAUDE_LOG" | awk -F: '{s+=$2} END {print s}')"

# Repo resolution failure is a hard, named error.
new_logs
RUN_DIR="$PROJ" CCT_REPO_DIR="/nonexistent-cct-repo" run_launcher build demo-feat
assert_exit "unresolvable repo is a hard error" 1 "$RC"
assert_contains "error names both remedies" "$OUTPUT" "CCT_REPO_DIR"

# Walk-up fallback: running from inside the real repo needs no env/bake.
new_logs
REAL_DRIVER_HIT=$(mktemp -u)
# Use a nested fixture repo so the real driver is never executed.
NESTED="$FAKE_REPO/deep/inner"
mkdir -p "$NESTED"
RUN_DIR="$NESTED" run_launcher build demo-feat --dry-run
assert_exit "walk-up finds the enclosing repo" 0 "$RC"
assert_contains "walk-up run reached the stub driver" "$(cat "$DRIVER_LOG")" \
    "DRIVER-PROJECT:$NESTED"

# ── Driver default (FR-1) ──
assert_contains "driver defaults CLAUDE_BIN to the branded launcher" \
    "$(grep 'CCT_CLAUDE_BIN:-' "$REPO_DIR/scripts/auto-build-loop.sh")" "claude-code"
assert_contains "PI backend default unchanged (symmetry)" \
    "$(grep 'CCT_PI_BIN:-' "$REPO_DIR/scripts/auto-build-loop.sh")" "pi-code"
assert_eq "setup.sh bakes the repo path at every install site" "3" \
    "$(grep -c '^\s*bake_launcher_repo_path$' "$REPO_DIR/adapters/claude-code/setup.sh")"

# ── Gateway compatibility notice (#399) ──
# A configured gateway (ANTHROPIC_BASE_URL set) with no compatibility
# setting gets the notice on stderr; a setting silences it; no gateway,
# no notice. Never a URL-substring provider guess.
new_logs
ANTHROPIC_BASE_URL="https://gateway.example/anthropic" CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS= ENABLE_TOOL_SEARCH= \
    run_launcher -p "x" --output-format json
assert_contains "#399: a gateway with no compat setting gets the notice" "$OUTPUT" \
    "ANTHROPIC_BASE_URL is set and no tool-compatibility setting is"
new_logs
ANTHROPIC_BASE_URL="https://gateway.example/anthropic" CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS=1 \
    run_launcher -p "x" --output-format json
assert_eq "#399: a compat setting silences the notice" "0" "$(grep -c 'tool-compatibility' <<<"$OUTPUT")"
new_logs
ANTHROPIC_BASE_URL= run_launcher -p "x" --output-format json
assert_eq "#399: no gateway, no notice" "0" "$(grep -c 'tool-compatibility' <<<"$OUTPUT")"
# Review of PR #425: the check is value-aware — ENABLE_TOOL_SEARCH=true keeps
# tool search on, which is what adds the block, so it does not silence.
new_logs
ANTHROPIC_BASE_URL="https://gateway.example/anthropic" CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS= ENABLE_TOOL_SEARCH=true \
    run_launcher -p "x" --output-format json
assert_contains "#399: ENABLE_TOOL_SEARCH=true does not silence the notice" "$OUTPUT" "tool-compatibility setting"
new_logs
ANTHROPIC_BASE_URL="https://gateway.example/anthropic" CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS= ENABLE_TOOL_SEARCH=false \
    run_launcher -p "x" --output-format json
assert_eq "#399: ENABLE_TOOL_SEARCH=false does" "0" "$(grep -c 'tool-compatibility' <<<"$OUTPUT")"
# Review of PR #425: help starts no session, so it gets no notice.
new_logs
ANTHROPIC_BASE_URL="https://gateway.example/anthropic" CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS= ENABLE_TOOL_SEARCH= \
    run_launcher help
assert_eq "#399: help gets no notice — it starts no session" "0" "$(grep -c 'tool-compatibility' <<<"$OUTPUT")"

# ── cct shim (#410) ──
# setup.sh installs ~/.local/bin/cct wherever it installs the launcher.
# Only the installer function is sourced, against a throwaway HOME, so
# the real ~/.claude is never touched.
assert_eq "setup.sh installs the cct shim at every launcher install site" "3" \
    "$(grep -c '^\s*install_cct_shim$' "$REPO_DIR/adapters/claude-code/setup.sh")"
SHIM_HOME=$(mktemp -d)
SHIM_OUT=$(HOME="$SHIM_HOME" SCRIPT_DIR="$REPO_DIR/adapters/claude-code" bash -c '
    eval "$(sed -n "/^install_cct_shim()/,/^}/p" "$SCRIPT_DIR/setup.sh")"
    install_cct_shim && "$HOME/.local/bin/cct" help' 2>&1)
assert_eq "the shim is installed executable" "yes" \
    "$([[ -x "$SHIM_HOME/.local/bin/cct" ]] && echo yes || echo no)"
assert_contains "the shim runs scripts/cct from this checkout" "$SHIM_OUT" "cct — code-copilot-team CLI"
assert_contains "the checkout path is baked into the shim" \
    "$(cat "$SHIM_HOME/.local/bin/cct")" "CCT_REPO_DIR_DEFAULT=\"$REPO_DIR\""
FAKE_CCT=$(mktemp -d)
mkdir -p "$FAKE_CCT/scripts"
printf '#!/usr/bin/env bash\necho "OVERRIDE-CCT $*"\n' > "$FAKE_CCT/scripts/cct"
chmod +x "$FAKE_CCT/scripts/cct"
assert_contains "CCT_REPO_DIR overrides the baked checkout" \
    "$(HOME="$SHIM_HOME" CCT_REPO_DIR="$FAKE_CCT" "$SHIM_HOME/.local/bin/cct" doctor 2>&1)" "OVERRIDE-CCT doctor"
# A moved or deleted checkout is a named failure, not bash's "no such file".
GONE_RC=0; GONE_OUT=$(CCT_REPO_DIR="/nonexistent-cct-checkout" "$SHIM_HOME/.local/bin/cct" help 2>&1) || GONE_RC=$?
assert_exit "the shim exits 2 when its checkout is gone" 2 "$GONE_RC"
assert_contains "the shim names the remedy when its checkout is gone" "$GONE_OUT" "CCT_REPO_DIR"

# ── Peer-review flags reach the session (#481) ──
# Interactive launches: inside a multiplexer the launcher becomes claude,
# from outside it types a command into a new workspace. Nothing in a
# settings file decides any more, so the flags have to.
unset CCT_PEER_REVIEW_ENABLED CCT_PEER_PROVIDER
PEER_PROJ=$(mktemp -d)
peer_seen() { grep -m1 '^PEER:' "$CLAUDE_LOG" | sed 's/^PEER://'; }
new_logs
CMUX_WORKSPACE_ID=1 run_launcher --peer-review deepseek "$PEER_PROJ"
assert_eq "--peer-review <provider> reaches the session" "true deepseek" "$(peer_seen)"
new_logs
CMUX_WORKSPACE_ID=1 CCT_PEER_REVIEW_ENABLED=true run_launcher --peer-review-off "$PEER_PROJ"
assert_eq "--peer-review-off says off, even from a shell that says on" "false" "$(peer_seen | cut -d' ' -f1)"
new_logs
CMUX_WORKSPACE_ID=1 run_launcher "$PEER_PROJ"
assert_eq "without a flag the launcher passes nothing" "<unset> <unset>" "$(peer_seen)"
new_logs
run_launcher --shell cmux --peer-review-off "$PEER_PROJ"
assert_contains "--peer-review-off is typed into a new workspace too" "$(cat "$MUX_LOG")" "env CCT_PEER_REVIEW_ENABLED=false "

# ── --shell direct and cct harness start|exec (#400 S9, #567) ──
# --shell direct runs claude in this shell, never a multiplexer, from
# outside one as well; `cct harness exec claude-code` passes it, and `cct
# harness start` runs the installed launcher as `cct start` does.
new_logs
run_launcher --shell direct --peer-review-off "$PEER_PROJ"
assert_eq "--shell direct: claude runs here, in the project, and no multiplexer is touched" "$PEER_PROJ|false|" \
    "$(grep -m1 '^PWD:' "$CLAUDE_LOG" | sed 's/^PWD://')|$(peer_seen | cut -d' ' -f1)|$(cat "$MUX_LOG")"
assert_contains "--shell direct: says so" "$OUTPUT" "--shell direct: launching Claude in this shell."
ENTRY_BIN=$(mktemp -d)
for n in claude-code codex-code pi-code kiro-code; do
    printf '#!/bin/sh\necho "%s:$*"\n' "$n" > "$ENTRY_BIN/$n"; chmod +x "$ENTRY_BIN/$n"
done
entry() { RC=0; OUTPUT=$(env -i HOME="$FAKE_HOME" PATH="$ENTRY_BIN:/usr/bin:/bin" bash "$REPO_DIR/scripts/cct" harness "$@" 2>&1) || RC=$?; }
entry start codex --llm gpt a
assert_eq "cct harness start codex: the installed codex-code, with the arguments" "0|codex-code:--llm gpt a" "$RC|$OUTPUT"
entry start claude-code --llm t .
assert_eq "cct harness start claude-code: the installed launcher, as cct start runs it" "0|claude-code:--llm t ." "$RC|$OUTPUT"
entry exec claude-code --llm t .
assert_eq "cct harness exec claude-code: --shell direct, ahead of the arguments" "0|claude-code:--shell direct --llm t ." "$RC|$OUTPUT"
entry exec claude-code -p hi
assert_eq "cct harness exec claude-code -p: headless, which opens no pane, as it is" "0|claude-code:-p hi" "$RC|$OUTPUT"
entry exec claude-code --shell tmux .
assert_eq "cct harness exec claude-code --shell: refused, exec runs in this shell" "2|1" "$RC|$(grep -c 'exec runs in this shell' <<< "$OUTPUT")"
entry exec kiro --llm k x
assert_eq "cct harness exec kiro: the installed kiro-code, with the arguments" "0|kiro-code:--llm k x" "$RC|$OUTPUT"
rm "$ENTRY_BIN/pi-code"
entry start pi --llm p
assert_eq "cct harness start pi, not installed: refused, naming the setup flag" "2|1" "$RC|$(grep -c 'setup.sh --pi' <<< "$OUTPUT")"
entry start vim
assert_eq "cct harness start with an unknown harness: refused" "2|1" "$RC|$(grep -c "unknown harness 'vim'" <<< "$OUTPUT")"
rm -rf "$ENTRY_BIN"

# ── Any terminal: where an auto session runs ──
# cmux is a terminal of its own, so from any other interactive terminal an
# auto session runs in that terminal; `direct` can be saved as the backend;
# and when the backend cannot be had, a terminal runs the session itself.
# start_session decides with the launcher's own functions, loaded from the
# script with the multiplexers and the final exec stubbed: nothing here
# opens cmux or tmux or replaces the test's shell.
LAUNCH_FUNCS=$(sed -n '1,/^# ── Main/p' "$LAUNCHER")
TERM_HOME=$(mktemp -d)
# where <saved|""> <tty 0|1> <--shell value> <tmux 0|1> <cmux 0|1> [inside cmux 0|1]
# -> what start_session ran, then its [info] line
where() {
    FUNCS="$LAUNCH_FUNCS" T_HOME="$TERM_HOME" T_SAVED="$1" T_TTY="$2" T_SHELL="$3" \
    T_TMUX="$4" T_CMUX="$5" T_IN_CMUX="${6:-0}" bash -c '
        eval "$FUNCS"
        set +e
        LAUNCHER_CONFIG="$T_HOME/launcher.json"; LOGS_DIR="$T_HOME/logs"; mkdir -p "$LOGS_DIR"
        rm -f "$LAUNCHER_CONFIG"
        if [[ -n "$T_SAVED" ]]; then printf "{\"sessionBackend\": \"%s\"}\n" "$T_SAVED" > "$LAUNCHER_CONFIG"; fi
        SESSION_BACKEND="$T_SHELL"
        unset TMUX ZELLIJ_SESSION_NAME
        if [[ "$T_IN_CMUX" == 1 ]]; then export CMUX_WORKSPACE_ID=1; else unset CMUX_WORKSPACE_ID; fi
        is_interactive_terminal() { [[ "$T_TTY" == 1 ]]; }
        command_exists() { if [[ "$1" == tmux ]]; then [[ "$T_TMUX" == 1 ]]; else command -v "$1" >/dev/null 2>&1; fi; }
        ensure_cmux_available() { [[ "$T_CMUX" == 1 ]]; }
        ensure_tmux_available() { [[ "$T_TMUX" == 1 ]]; }
        exec_claude_in_current_shell() { echo "RAN-HERE"; }
        start_cmux_session() { echo "RAN-CMUX"; }
        start_tmux_session() { echo "RAN-TMUX"; }
        start_session "$T_HOME"
    ' 2>&1 | grep -E "^RAN-|^\[info\]|^Error" | tr '\n' '|'
}
assert_eq "any terminal: cmux saved, in another terminal (iTerm2): Claude runs here, saying how to get a cmux workspace" \
    "[info] This terminal is not cmux: launching Claude here (--shell cmux opens a new cmux workspace instead).|RAN-HERE|" \
    "$(where cmux 1 auto 1 1)"
assert_eq "any terminal: cmux saved, no terminal attached: a cmux workspace, as before" "RAN-CMUX|" "$(where cmux 0 auto 1 1)"
assert_eq "any terminal: --shell cmux from another terminal: a cmux workspace, as asked" "RAN-CMUX|" "$(where cmux 1 cmux 1 1)"
assert_eq "any terminal: inside cmux: the cmux session, as before" "RAN-CMUX|" "$(where cmux 1 auto 1 1 1)"
assert_eq "any terminal: direct saved: runs here and says why, with no terminal check" \
    "[info] Session backend 'direct' ($TERM_HOME/launcher.json): launching Claude in this terminal.|RAN-HERE|" \
    "$(where direct 0 auto 1 1)"
assert_eq "any terminal: tmux saved and installed: a tmux session, as before" "RAN-TMUX|" "$(where tmux 1 auto 1 1)"
assert_eq "any terminal: tmux saved but missing, in a terminal: runs here instead of failing" \
    "[info] tmux is unavailable: launching Claude in this terminal.|RAN-HERE|" "$(where tmux 1 auto 0 0)"
assert_eq "any terminal: tmux saved but missing and no terminal: the same error as before" \
    "Error: No session backend available. Install cmux or tmux.|" "$(where tmux 0 auto 0 0)"
rm -rf "$TERM_HOME"

# The whole launcher, with `direct` saved: claude runs in the project, in
# this process, and no multiplexer is touched.
mkdir -p "$FAKE_HOME/.claude"
printf '{"sessionBackend": "direct"}\n' > "$FAKE_HOME/.claude/launcher.json"
new_logs
CMUX_WORKSPACE_ID= ZELLIJ_SESSION_NAME= run_launcher --peer-review-off "$PEER_PROJ"
assert_eq "any terminal: the launcher reads a saved direct and runs claude here, in the project, touching no multiplexer" \
    "0|$PEER_PROJ||1" \
    "$RC|$(grep -m1 '^PWD:' "$CLAUDE_LOG" | sed 's/^PWD://')|$(cat "$MUX_LOG")|$(grep -c "Session backend 'direct'" <<< "$OUTPUT")"
rm -f "$FAKE_HOME/.claude/launcher.json"

# setup.sh keeps a saved backend when it runs without a terminal (a later
# full setup no longer resets direct to cmux), and sets the platform default
# when none, or none it knows, is saved.
SETUP_HOME=$(mktemp -d)
setup_backend() {  # <saved|""> -> CHOSEN_BACKEND|launcher.json's sessionBackend
    LAUNCHER_CONFIG="$SETUP_HOME/launcher.json" SAVED="$1" SCRIPT_DIR="$REPO_DIR/adapters/claude-code" bash -c '
        eval "$(sed -n "/^saved_session_backend()/,/^}/p;/^choose_session_backend()/,/^}/p" "$SCRIPT_DIR/setup.sh")"
        rm -f "$LAUNCHER_CONFIG"
        if [[ -n "$SAVED" ]]; then printf "{\"sessionBackend\": \"%s\"}\n" "$SAVED" > "$LAUNCHER_CONFIG"; fi
        choose_session_backend >/dev/null </dev/null
        printf "%s|%s\n" "$CHOSEN_BACKEND" "$(saved_session_backend)"'
}
PLATFORM_DEFAULT=$([[ "$(uname -s)" == "Darwin" ]] && echo cmux || echo tmux)
assert_eq "setup without a terminal keeps a saved direct" "direct|direct" "$(setup_backend direct)"
assert_eq "setup without a terminal sets the platform default when nothing is saved" \
    "$PLATFORM_DEFAULT|$PLATFORM_DEFAULT" "$(setup_backend "")"
assert_eq "setup without a terminal replaces a backend it does not know with the platform default" \
    "$PLATFORM_DEFAULT|$PLATFORM_DEFAULT" "$(setup_backend screen)"
rm -rf "$SETUP_HOME"

rm -rf "$FAKE_REPO" "$PROJ" "$DRIVER_LOG" "$SHIM_HOME" "$FAKE_CCT" "$PEER_PROJ"

echo ""
echo "========================================="
echo "  claude-code launcher tests: $PASS passed, $FAIL failed"
echo "========================================="
if [[ "$PASS" -ne "${TEST_CLAUDE_CODE_LAUNCHER_EXPECTED_PASS:-0}" ]]; then
    echo "  FAIL: assertion-count drift (expected ${TEST_CLAUDE_CODE_LAUNCHER_EXPECTED_PASS:-0}, got $PASS)"
    FAIL=$((FAIL+1))
fi
[[ $FAIL -eq 0 ]]
