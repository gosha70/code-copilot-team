#!/usr/bin/env bash

# test-cct-cli.sh — the `cct` front door (#214 Phase 5).
#
# `cct` composes what other scripts own; these assertions check the composing:
# that every command is reachable, that `features` reports the catalog
# faithfully (including without PyYAML, which this repository does not
# require), and that a bad argument fails loudly instead of printing nothing.
#
# Run from the repo root:
#   bash tests/test-cct-cli.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
CCT="$REPO_DIR/scripts/cct"
CATALOG="$REPO_DIR/shared/features/catalog.yaml"
PASS=0
FAIL=0

assert() {
  local name="$1" condition="$2"
  if eval "$condition"; then
    echo "  PASS: $name"; PASS=$((PASS + 1))
  else
    echo "  FAIL: $name"; FAIL=$((FAIL + 1))
  fi
}

echo "=== cct CLI ==="

assert "cct is executable" "[[ -x '$CCT' ]]"
HELP=$(bash "$CCT" help)
for c in start init templates sync build run permissions playwright features list routing refresh doctor config home help; do
  assert "help documents: $c" "grep -qE '^  $c ' <<<\"\$HELP\""
done
# Capture, then grep: these commands exit nonzero by design, and under
# `set -o pipefail` the pipeline inherits that even when grep matches.
UNKNOWN_OUT=$(bash "$CCT" no-such-command 2>&1 || true)
RC=0; bash "$CCT" no-such-command >/dev/null 2>&1 || RC=$?
assert "an unknown command exits 2" "[[ '$RC' == '2' ]]"
assert "an unknown command suggests the real ones" \
  "grep -q 'Did you mean: features' <<<\"\$UNKNOWN_OUT\""
assert "an unknown command suggests start too" \
  "grep -q ', start, ' <<<\"\$UNKNOWN_OUT\""
assert "an unknown command suggests the launcher's commands too" \
  "grep -q 'start, init, templates, sync, build, permissions, playwright, help' <<<\"\$UNKNOWN_OUT\""

# ── start: a harness session is a cct action (#410) ──────────
# A mock launcher records its argv; cct must hand everything through
# unchanged and return the launcher's exit code.
START_BIN=$(mktemp -d)
START_LOG=$(mktemp)
cat > "$START_BIN/claude-code" <<'MOCK'
#!/usr/bin/env bash
{ printf 'LAUNCHER-ARGV:'; printf ' %q' "$@"; printf '\n'; } >> "${START_LOG:?}"
exit "${MOCK_LAUNCHER_RC:-0}"
MOCK
chmod +x "$START_BIN/claude-code"
START_RC=0; PATH="$START_BIN:$PATH" START_LOG="$START_LOG" bash "$CCT" start /tmp/demo-app --peer-review deepseek || START_RC=$?
assert "start execs the launcher on PATH" "[[ '$START_RC' == '0' ]]"
assert "start passes the path and launcher flags through verbatim" \
  "grep -qF 'LAUNCHER-ARGV: /tmp/demo-app --peer-review deepseek' '$START_LOG'"
START_RC=0; PATH="$START_BIN:$PATH" START_LOG="$START_LOG" MOCK_LAUNCHER_RC=3 bash "$CCT" start || START_RC=$?
assert "start returns the launcher's exit code" "[[ '$START_RC' == '3' ]]"

# Without the launcher on PATH, ~/.local/bin is the install location.
START_HOME=$(mktemp -d)
mkdir -p "$START_HOME/.local/bin"
cp "$START_BIN/claude-code" "$START_HOME/.local/bin/claude-code"
: > "$START_LOG"
START_RC=0; HOME="$START_HOME" PATH="/usr/bin:/bin" START_LOG="$START_LOG" bash "$CCT" start || START_RC=$?
assert "start falls back to ~/.local/bin/claude-code" \
  "[[ '$START_RC' == '0' ]] && grep -q 'LAUNCHER-ARGV:' '$START_LOG'"

# No launcher anywhere: a named failure, never this checkout's own copy.
EMPTY_HOME=$(mktemp -d)
NOLAUNCHER_OUT=$(HOME="$EMPTY_HOME" PATH="/usr/bin:/bin" bash "$CCT" start 2>&1 || true)
START_RC=0; HOME="$EMPTY_HOME" PATH="/usr/bin:/bin" bash "$CCT" start >/dev/null 2>&1 || START_RC=$?
assert "start without an installed launcher exits 2" "[[ '$START_RC' == '2' ]]"
assert "start without a launcher names the install command" \
  "grep -q 'setup.sh --claude-code' <<<\"\$NOLAUNCHER_OUT\""
assert "start without a launcher says it wants the installed one, not the checkout" \
  "grep -q 'INSTALLED launcher' <<<\"\$NOLAUNCHER_OUT\""

# ── the launcher's other commands, under the cct name ────────
# Each hands its arguments to the same installed launcher, behind the
# launcher's own command name; `cct templates` is the launcher's `list`,
# because `cct list` is the feature index.
: > "$START_LOG"
while IFS='|' read -r cct_args launcher_argv; do
  # shellcheck disable=SC2086  # the fixture's words are split on purpose
  PASS_RC=0; PATH="$START_BIN:$PATH" START_LOG="$START_LOG" bash "$CCT" $cct_args </dev/null || PASS_RC=$?
  assert "cct $cct_args runs: claude-code $launcher_argv" \
    "[[ '$PASS_RC' == '0' ]] && grep -qxF 'LAUNCHER-ARGV: $launcher_argv' '$START_LOG'"
done <<'PAIRS'
init ml-rag /tmp/demo-rag --permissions balanced|init ml-rag /tmp/demo-rag --permissions balanced
sync /tmp/demo-rag --dry-run|sync /tmp/demo-rag --dry-run
build demo-feature --dry-run|build demo-feature --dry-run
permissions balanced /tmp/demo-rag|permissions balanced /tmp/demo-rag
playwright /tmp/demo-rag|playwright /tmp/demo-rag
templates|list
PAIRS
PASS_RC=0; PATH="$START_BIN:$PATH" START_LOG="$START_LOG" MOCK_LAUNCHER_RC=3 bash "$CCT" init ml-rag /tmp/demo-rag || PASS_RC=$?
assert "init returns the launcher's exit code" "[[ '$PASS_RC' == '3' ]]"
NOINIT_OUT=$(HOME="$EMPTY_HOME" PATH="/usr/bin:/bin" bash "$CCT" init ml-rag /tmp/demo-rag 2>&1 || true)
PASS_RC=0; HOME="$EMPTY_HOME" PATH="/usr/bin:/bin" bash "$CCT" init ml-rag /tmp/demo-rag >/dev/null 2>&1 || PASS_RC=$?
assert "init without an installed launcher exits 2" "[[ '$PASS_RC' == '2' ]]"
assert "init without a launcher names itself and the install command" \
  "grep -q 'cct init: the claude-code launcher is not installed' <<<\"\$NOINIT_OUT\" && grep -q 'setup.sh --claude-code' <<<\"\$NOINIT_OUT\""
rm -r "$START_BIN" "$START_HOME" "$EMPTY_HOME"; rm "$START_LOG"

# ── run note: a note for a running build's next phase (#575) ──
# The driver side (the note reaches the next phase) is in
# tests/test-auto-build-loop.sh; here, what the command writes and refuses.
NOTE_P=$(mktemp -d)
git -C "$NOTE_P" init -q
mkdir -p "$NOTE_P/specs/demo" "$NOTE_P/specs/pitches/shaped" "$NOTE_P/sub"
printf '.cct/\n' > "$NOTE_P/.gitignore"
NOTE_IB="$NOTE_P/.cct/auto-build/demo/inbox"
note_count() { find "$NOTE_P/.cct" -type f 2>/dev/null | grep -c . | tr -d ' '; }
NOTE_RC=0; NOTE_OUT=$(CCT_PROJECT_DIR="$NOTE_P" bash "$CCT" run note demo "use the existing RetryPolicy" 2>&1) || NOTE_RC=$?
NOTE_FILE=$(head -1 <<<"$NOTE_OUT")
assert "run note writes a note and exits 0" "[[ '$NOTE_RC' == '0' && -f '$NOTE_FILE' ]]"
assert "...into the run's inbox, as <UTC timestamp>-<pid>.md" \
  "[[ '$NOTE_FILE' =~ ^$NOTE_IB/[0-9]{8}T[0-9]{6}Z-[0-9]+\\.md\$ ]]"
assert "...holding the text" "[[ \"\$(cat '$NOTE_FILE')\" == 'use the existing RetryPolicy' ]]"
assert "...and says when it is read, and that no run is recorded" "grep -q 'No run is recorded for demo' <<<\"\$NOTE_OUT\""
assert "...naming the point" "grep -q 'when the next phase' <<<\"\$NOTE_OUT\""
assert "...leaving no temporary file" "[[ \$(ls -A '$NOTE_IB' | wc -l | tr -d ' ') == 1 ]]"
NOTE_RC=0; ( cd "$NOTE_P/sub" && env -u CCT_PROJECT_DIR bash "$CCT" run note shaped "a pitch's note" >/dev/null ) || NOTE_RC=$?
assert "run note finds the project from the current directory, and a pitch's id" \
  "[[ '$NOTE_RC' == '0' && \$(ls '$NOTE_P/.cct/auto-build/shaped/inbox' | wc -l | tr -d ' ') == 1 ]]"
NOTE_RC=0; CCT_PROJECT_DIR="$NOTE_P" CCT_AUTOBUILD_DIR=.cct/elsewhere bash "$CCT" run note demo "moved root" >/dev/null || NOTE_RC=$?
assert "run note follows CCT_AUTOBUILD_DIR" "[[ '$NOTE_RC' == '0' && -d '$NOTE_P/.cct/elsewhere/demo/inbox' ]]"
NOTE_BEFORE=$(note_count)
while IFS='|' read -r want why args; do
  # shellcheck disable=SC2086  # the fixture's words are split on purpose
  eval "set -- $args"
  NOTE_RC=0; NOTE_ERR=$(CCT_PROJECT_DIR="$NOTE_P" bash "$CCT" run note "$@" 2>&1 >/dev/null) || NOTE_RC=$?
  assert "run note refuses $why (exit $want, one line)" \
    "[[ '$NOTE_RC' == '$want' && -n \"\$NOTE_ERR\" && \$(wc -l <<<\"\$NOTE_ERR\" | tr -d ' ') == 1 ]]"
done <<'CASES'
2|a missing feature id|
2|a missing text|demo
2|a note not quoted as one argument|demo two words
2|an empty feature id|"" "text"
1|a feature id that is not a plain name|"../demo" "text"
1|a feature id of dots|".." "text"
1|a feature with no specs directory|nope "text"
1|empty text|demo ""
1|whitespace-only text|demo "  	 "
CASES
assert "...and writes nothing for any of them" "[[ \$(note_count) == '$NOTE_BEFORE' ]]"
mv "$NOTE_P/.gitignore" "$NOTE_P/gitignore.off"
NOTE_RC=0; NOTE_ERR=$(CCT_PROJECT_DIR="$NOTE_P" bash "$CCT" run note demo "not ignored" 2>&1 >/dev/null) || NOTE_RC=$?
assert "run note refuses an inbox git does not ignore" "[[ '$NOTE_RC' == '1' ]] && grep -q 'does not ignore' <<<\"\$NOTE_ERR\""
assert "...and writes nothing" "[[ \$(note_count) == '$NOTE_BEFORE' ]]"
mv "$NOTE_P/gitignore.off" "$NOTE_P/.gitignore"
printf '{"guidance": {"enabled": false}}\n' > "$NOTE_P/.cct/auto-build/demo/state.json"
NOTE_RC=0; NOTE_ERR=$(CCT_PROJECT_DIR="$NOTE_P" bash "$CCT" run note demo "read later" 2>&1 >"$NOTE_P/warn.out") || NOTE_RC=$?
NOTE_WARN_OUT=$(cat "$NOTE_P/warn.out")
assert "run note warns for a run that does not read the inbox" "grep -q 'does not read the inbox' <<<\"\$NOTE_ERR\""
assert "...without saying that the driver will read it" "! grep -q 'reads it' <<<\"\$NOTE_WARN_OUT\""
assert "...and still writes the note" "[[ '$NOTE_RC' == '0' && \$(ls '$NOTE_IB' | wc -l | tr -d ' ') == 2 ]]"
mkdir -p "$NOTE_P/.cct/auto-build/shaped"
printf '1\tone\t0\n2\ttwo\t0\n' > "$NOTE_P/.cct/auto-build/shaped/phases.tsv"
while IFS='|' read -r state want; do
  printf '%s\n' "$state" > "$NOTE_P/.cct/auto-build/shaped/state.json"
  NOTE_OUT=$(CCT_PROJECT_DIR="$NOTE_P" bash "$CCT" run note shaped "when is it read" 2>&1)
  assert "run note says when it is read: $want" "grep -qF \"$want\" <<<\"\$NOTE_OUT\""
done <<'CASES'
{"status": "building", "current_phase": 1}|The driver reads it when the next phase's build session starts.
{"status": "building", "current_phase": 2}|The run's last phase (2) has started
{"status": "parked", "current_phase": 1}|The run is stopped (parked). After --resume
{"status": "done", "current_phase": 2}|The recorded run is done
CASES
NOTE_ELSE=$(mktemp -d)
mkdir -p "$NOTE_P/.cct/auto-build/linked"; mkdir -p "$NOTE_P/specs/linked"; ln -s "$NOTE_ELSE" "$NOTE_P/.cct/auto-build/linked/inbox"
NOTE_RC=0; CCT_PROJECT_DIR="$NOTE_P" bash "$CCT" run note linked "through a link" >/dev/null 2>&1 || NOTE_RC=$?
assert "run note refuses an inbox the driver would not follow (a symlink)" \
  "[[ '$NOTE_RC' == '1' && \$(ls -A '$NOTE_ELSE' | wc -l | tr -d ' ') == 0 ]]"
NOTE_RC=0; bash "$CCT" run >/dev/null 2>&1 || NOTE_RC=$?
assert "run without a subcommand exits 2" "[[ '$NOTE_RC' == '2' ]]"
NOTE_RC=0; bash "$CCT" run refresh >/dev/null 2>&1 || NOTE_RC=$?
assert "run refuses any subcommand but note" "[[ '$NOTE_RC' == '2' ]]"
assert "an unknown command suggests run" "grep -q ', run, ' <<<\"\$UNKNOWN_OUT\""
rm -rf "$NOTE_P" "$NOTE_ELSE"

# ── doctor reports the CCT home and what is left in the old one (#411, #594) ──
home_rows() {  # home_rows <json> → "check=status" per Home row
  python3 -c "
import json, sys
d = json.loads(sys.stdin.read())
print(' '.join(f\"{c['check']}={c['status']}\" for c in d['checks'] if c['section'] == 'Home'))" <<<"$1"
}
HOME_TMP=$(mktemp -d)
H_FRESH=$(HOME="$HOME_TMP" CCT_HOME= bash "$CCT" doctor --no-network --json 2>&1 || true)
assert "doctor: a fresh machine reports the home and no legacy home" "[[ \$(home_rows \"\$H_FRESH\") == 'home=ok legacy=ok' ]]"
assert "doctor: ...naming ~/.cct as the default" "grep -q '$HOME_TMP/.cct (default)' <<<\"\$H_FRESH\""
mkdir -p "$HOME_TMP/.code-copilot-team/pi"; printf 'x\n' > "$HOME_TMP/.code-copilot-team/providers.toml"
H_LEGACY=$(HOME="$HOME_TMP" CCT_HOME= bash "$CCT" doctor --no-network --json 2>&1 || true)
assert "doctor: entries still in the legacy home warn, one row each" "[[ \$(home_rows \"\$H_LEGACY\") == 'home=ok pi=warn providers.toml=warn' ]]"
assert "doctor: ...as not read, with the migrate command" "grep -q 'no longer read.*run .cct home migrate' <<<\"\$H_LEGACY\""
assert "doctor: ...and the missing provider profile says where it is" "python3 -c 'import json,sys; d=json.load(sys.stdin); sys.exit(0 if any(c[\"check\"]==\"provider profile\" and \"still in the old home\" in c[\"detail\"] for c in d[\"checks\"]) else 1)' <<<\"\$H_LEGACY\""
mkdir -p "$HOME_TMP/both/.cct" "$HOME_TMP/both/.code-copilot-team"
printf 'x\n' > "$HOME_TMP/both/.cct/notes"; printf 'y\n' > "$HOME_TMP/both/.code-copilot-team/notes"
H_BOTH=$(HOME="$HOME_TMP/both" CCT_HOME= bash "$CCT" doctor --no-network --json 2>&1 || true)
assert "doctor: an entry in both homes warns, and says which is read" "[[ \$(home_rows \"\$H_BOTH\") == 'home=ok notes=warn' ]] && grep -q 'in both homes: $HOME_TMP/both/.cct/notes is read' <<<\"\$H_BOTH\""
H_OVERRIDE=$(HOME="$HOME_TMP" CCT_HOME="$HOME_TMP/elsewhere" bash "$CCT" doctor --no-network --json 2>&1 || true)
assert "doctor: CCT_HOME set reports the override and no fallback rows" "[[ \$(home_rows \"\$H_OVERRIDE\") == 'home=ok legacy=ok' ]]"
# Leftovers of `cct home migrate` (never listed as legacy entries) warn here.
mkdir -p "$HOME_TMP/.code-copilot-team/.cct-migrate-aside.abc123" "$HOME_TMP/.cct/.cct-migrate.def456"
H_LEFT=$(HOME="$HOME_TMP" CCT_HOME= bash "$CCT" doctor --no-network --json 2>&1 || true)
assert "doctor: a set-aside entry and a staging directory each warn" "[[ \$(home_rows \"\$H_LEFT\") == 'home=ok .cct-migrate-aside.abc123=warn .cct-migrate.def456=warn pi=warn providers.toml=warn' ]]"
assert "doctor: ...the set-aside row says why it is there" "grep -q 'interrupted, or kept because the name was recreated' <<<\"\$H_LEFT\""
assert "doctor: ...and the staging row names the interrupted migrate" "grep -q 'staging directory left by an interrupted' <<<\"\$H_LEFT\""
# With CCT_HOME set (the usual cross-filesystem case) the legacy aside is
# retained data and still warns, beside the overridden home's stage.
mkdir -p "$HOME_TMP/elsewhere/.cct-migrate.ghi789"
H_LEFT_OVR=$(HOME="$HOME_TMP" CCT_HOME="$HOME_TMP/elsewhere" bash "$CCT" doctor --no-network --json 2>&1 || true)
assert "doctor: with CCT_HOME set, one warning for the legacy aside and one for the overridden home's stage" "[[ \$(home_rows \"\$H_LEFT_OVR\") == 'home=ok .cct-migrate-aside.abc123=warn .cct-migrate.ghi789=warn legacy=ok' ]]"
rm -rf "$HOME_TMP"

# ── doctor reports the Claude Code gateway and its compat settings (#399) ──
gw_status() {
  # gw_status <json> → the Gateway row's status
  python3 -c "
import json, sys
d = json.loads(sys.stdin.read())
print(next(c for c in d['checks'] if c['section'] == 'Gateway')['status'])" <<<"$1"
}
GW_NONE=$(ANTHROPIC_BASE_URL= bash "$CCT" doctor --no-network --json 2>&1 || true)
assert "doctor: no gateway reads ok (native endpoint)" "[[ \$(gw_status \"\$GW_NONE\") == ok ]]"
GW_BARE=$(ANTHROPIC_BASE_URL=https://gateway.example CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS= ENABLE_TOOL_SEARCH= bash "$CCT" doctor --no-network --json 2>&1 || true)
assert "doctor: a gateway with no compat setting warns" "[[ \$(gw_status \"\$GW_BARE\") == warn ]]"
assert "doctor: ...naming the variables, never their values" \
  "grep -q 'CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS' <<<\"\$GW_BARE\" && ! grep -q 'gateway.example' <<<\"\$GW_BARE\""
GW_SET=$(ANTHROPIC_BASE_URL=https://gateway.example CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS=1 bash "$CCT" doctor --no-network --json 2>&1 || true)
assert "doctor: a gateway with a compat setting reads ok" "[[ \$(gw_status \"\$GW_SET\") == ok ]]"
GW_TRUE=$(ANTHROPIC_BASE_URL=https://gateway.example CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS= ENABLE_TOOL_SEARCH=true bash "$CCT" doctor --no-network --json 2>&1 || true)
assert "doctor: ENABLE_TOOL_SEARCH=true still warns (value-aware)" "[[ \$(gw_status \"\$GW_TRUE\") == warn ]]"
GW_FALSE=$(ANTHROPIC_BASE_URL=https://gateway.example CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS= ENABLE_TOOL_SEARCH=false bash "$CCT" doctor --no-network --json 2>&1 || true)
assert "doctor: ENABLE_TOOL_SEARCH=false reads ok" "[[ \$(gw_status \"\$GW_FALSE\") == ok ]]"

# ── doctor reports the wiki tooling as the launcher would run it (#384) ──
wiki_row() {
  # wiki_row <json> <field> → the Wiki/wiki-studio row's field
  python3 -c "
import json, sys
d = json.loads(sys.stdin.read())
print(next(c for c in d['checks'] if c['section'] == 'Wiki' and c['check'] == 'wiki-studio')['$2'])" <<<"$1"
}
WIKI_NONE=$(CCT_WIKI_VENV=/nonexistent-cct-venv bash "$CCT" doctor --no-network --json 2>&1 || true)
assert "doctor: no managed venv warns, never fails the whole doctor" "[[ \$(wiki_row \"\$WIKI_NONE\" status) == warn ]]"
assert "doctor: ...naming the missing environment and the remedy" \
  "[[ \$(wiki_row \"\$WIKI_NONE\" detail) == *'no managed environment'* && \$(wiki_row \"\$WIKI_NONE\" detail) == *'setup-wiki.sh'* ]]"
# A venv without the package, deterministic on every host: a fake
# bin/python that answers the resolver's version probe with 3.12 and fails
# its package-metadata probe (both are `-c` calls), which is exactly the
# "missing" state. A real empty venv would depend on the runner's python3
# (ubuntu-26 ships 3.14, outside the range), and so never pinned this path.
MISS_VENV=$(mktemp -d)/venv; mkdir -p "$MISS_VENV/bin"
printf '#!/usr/bin/env bash\ncase "$2" in *importlib.metadata*) exit 1 ;; *) echo 3.12 ;; esac\n' > "$MISS_VENV/bin/python"; chmod +x "$MISS_VENV/bin/python"
WIKI_MISSING=$(CCT_WIKI_VENV="$MISS_VENV" bash "$CCT" doctor --no-network --json 2>&1 || true)
assert "doctor: a venv without the package warns as missing, with the remedy" \
  "[[ \$(wiki_row \"\$WIKI_MISSING\" status) == warn && \$(wiki_row \"\$WIKI_MISSING\" detail) == *'not installed in'* && \$(wiki_row \"\$WIKI_MISSING\" detail) == *'setup-wiki.sh'* ]]"
# A venv on an unsupported interpreter, deterministic on every host: a
# fake bin/python that reports 3.10.
OLD_VENV=$(mktemp -d)/venv; mkdir -p "$OLD_VENV/bin"
printf '#!/usr/bin/env bash\n[[ "$1" == "-c" ]] && { echo 3.10; exit 0; }\nexit 1\n' > "$OLD_VENV/bin/python"; chmod +x "$OLD_VENV/bin/python"
WIKI_OLD=$(CCT_WIKI_VENV="$OLD_VENV" bash "$CCT" doctor --no-network --json 2>&1 || true)
assert "doctor: a venv on an unsupported Python warns with the range and the remedy" \
  "[[ \$(wiki_row \"\$WIKI_OLD\" status) == warn && \$(wiki_row \"\$WIKI_OLD\" detail) == *'runs Python 3.10, outside'* && \$(wiki_row \"\$WIKI_OLD\" detail) == *'setup-wiki.sh'* ]]"

# ── doctor looks at the cct shim's target (#410) ─────────────
# A shim on PATH whose baked checkout is gone must FAIL doctor; one whose
# checkout is present is OK. Both shims are planted first on PATH.
SHIM_BIN=$(mktemp -d)
printf '#!/usr/bin/env bash\nCCT_REPO_DIR_DEFAULT="/nonexistent-cct-checkout"\nexec "$CCT_REPO_DIR_DEFAULT/scripts/cct" "$@"\n' > "$SHIM_BIN/cct"
chmod +x "$SHIM_BIN/cct"
DEAD_SHIM_JSON=$(PATH="$SHIM_BIN:$PATH" bash "$CCT" doctor --no-network --json 2>&1 || true)
assert "doctor fails a cct shim whose checkout is gone" \
  "python3 -c \"
import json, sys
d = json.loads(sys.stdin.read())
row = next(c for c in d['checks'] if c['check'] == 'cct')
sys.exit(0 if row['status'] == 'fail' and 'gone' in row['detail'] else 1)\" <<<\"\$DEAD_SHIM_JSON\""
printf '#!/usr/bin/env bash\nCCT_REPO_DIR_DEFAULT="%s"\nexec "$CCT_REPO_DIR_DEFAULT/scripts/cct" "$@"\n' "$REPO_DIR" > "$SHIM_BIN/cct"
LIVE_SHIM_JSON=$(PATH="$SHIM_BIN:$PATH" bash "$CCT" doctor --no-network --json 2>&1 || true)
assert "doctor passes a cct shim whose checkout is present" \
  "python3 -c \"
import json, sys
d = json.loads(sys.stdin.read())
row = next(c for c in d['checks'] if c['check'] == 'cct')
sys.exit(0 if row['status'] == 'ok' else 1)\" <<<\"\$LIVE_SHIM_JSON\""
rm -r "$SHIM_BIN"

# ── features: faithful to the catalog ────────────────────────
N=$(ruby -ryaml -e 'puts YAML.load_file(ARGV[0])["features"].size' "$CATALOG")
OUT=$(bash "$CCT" features)
assert "features lists every feature ($N)" "[[ \$(grep -c . <<<\"\$OUT\") -ge $N ]]"
assert "features says where maturity is defined" "grep -q 'docs/maturity.md' <<<\"\$OUT\""

JSON=$(bash "$CCT" features --json)
assert "features --json is valid JSON with every feature" \
  "python3 -c \"
import json, sys
d = json.loads(sys.stdin.read())
sys.exit(0 if len(d) == $N else 1)\" <<<\"\$JSON\""

# The catalog is YAML and this repository does not require PyYAML, so the
# fallback reader must agree with a real parser — field for field, not just
# in count. A block list (prerequisites) was dropped silently by the first
# version of that reader.
ruby -ryaml -rjson -e 'puts JSON.generate(YAML.load_file(ARGV[0])["features"])' "$CATALOG" > "$REPO_DIR/.cct-test-ruby.json"
bash "$CCT" features --json > "$REPO_DIR/.cct-test-mine.json"
assert "the fallback YAML reader matches a real parser, field for field" \
  "python3 -c \"
import json, re, sys
a = json.load(open('$REPO_DIR/.cct-test-ruby.json'))
b = json.load(open('$REPO_DIR/.cct-test-mine.json'))
norm = lambda v: re.sub(r'\\\\s+', ' ', v).strip() if isinstance(v, str) else v
bad = [(x.get('id'), k) for x, y in zip(a, b) for k in set(x) | set(y)
       if norm(x.get(k)) != norm(y.get(k))]
if bad:
    print(bad[:3], file=sys.stderr)
sys.exit(0 if not bad and len(a) == len(b) else 1)\""
rm -f "$REPO_DIR/.cct-test-ruby.json" "$REPO_DIR/.cct-test-mine.json"

assert "prerequisites survive the fallback reader" \
  "bash '$CCT' features --feature peer-review | grep -q 'prerequisites'"

# ── filters ──────────────────────────────────────────────────
for adapter in claude-code pi aider; do
  assert "filter --adapter $adapter returns features" \
    "[[ \$(bash '$CCT' features --adapter $adapter --json | python3 -c 'import json,sys; print(len(json.load(sys.stdin)))') -gt 0 ]]"
done
assert "filter --maturity stable returns only stable features" \
  "[[ \$(bash '$CCT' features --maturity stable --json | python3 -c \"
import json, sys
d = json.load(sys.stdin)
print(len({f['maturity'] for f in d}))\") -eq 1 ]]"

# Under --adapter the last column must answer "what does MY tool do with
# this?" — it printed the globally enforcing adapters, so an Aider user was
# told "claude-code, pi" and nothing about Aider (#360 review).
PI_OUT=$(bash "$CCT" features --adapter pi)
AIDER_OUT=$(bash "$CCT" features --adapter aider)
assert "--adapter pi marks an enforced feature as enforced by pi" \
  "grep -q 'Spec-driven development.*enforced by pi' <<<\"\$PI_OUT\""
assert "--adapter pi marks an advisory feature as advisory in pi" \
  "grep -q 'Shape-Up product bets.*advisory in pi' <<<\"\$PI_OUT\""
assert "--adapter aider never claims another adapter's enforcement" \
  "! grep -qE 'claude-code|enforced by' <<<\"\$AIDER_OUT\""
assert "--adapter aider marks its features advisory" \
  "grep -q 'advisory in aider' <<<\"\$AIDER_OUT\""
assert "the filtered footer names the adapter" \
  "grep -q 'features delivered by aider' <<<\"\$AIDER_OUT\""
UNFILTERED=$(bash "$CCT" features)
assert "unfiltered output still lists the enforcing adapters" \
  "grep -q 'Spec-driven development.*claude-code, pi' <<<\"\$UNFILTERED\""

RC=0; bash "$CCT" features --adapter no-such-adapter >/dev/null 2>&1 || RC=$?
assert "an unknown adapter exits 2 and names the known ones" "[[ '$RC' == '2' ]]"
ADAPTER_ERR=$(bash "$CCT" features --adapter no-such-adapter 2>&1 || true)
assert "the unknown-adapter error lists the adapters" \
  "grep -q 'claude-code' <<<\"\$ADAPTER_ERR\""
RC=0; bash "$CCT" features --feature no-such-feature >/dev/null 2>&1 || RC=$?
assert "an unknown feature exits 2" "[[ '$RC' == '2' ]]"

# ── the detail view carries the catalog's fields ─────────────
DETAIL=$(bash "$CCT" features --feature auto-build)
for field in maturity since guide adapters; do
  assert "detail shows $field" "grep -q '$field' <<<\"\$DETAIL\""
done
assert "detail marks an unsupported adapter, not a blank" "grep -qE 'cursor +—' <<<\"\$DETAIL\""

# ── doctor (#214 Phase 5.2) ──────────────────────────────────
# --no-network everywhere: a test must not depend on a provider being up.
DOCTOR=$(bash "$CCT" doctor --no-network 2>&1 || true)
assert "doctor reports the tool checks" "grep -q 'Tools' <<<\"\$DOCTOR\""
assert "doctor reports the repository registries" "grep -q 'feature catalog' <<<\"\$DOCTOR\""
assert "doctor reports adapters" "grep -q 'Adapters' <<<\"\$DOCTOR\""
assert "doctor skips healthchecks when asked" "grep -q 'no-network' <<<\"\$DOCTOR\""

# The rule this command must never break: a key's NAME and whether it is set,
# never the value. A sentinel value must not appear anywhere in the output.
SENTINEL_PROFILE="$(mktemp -d)/providers.toml"
cat > "$SENTINEL_PROFILE" <<'TOML'
[providers.hosted]
type = "openai-compatible"
base_url = "https://api.example.com/v1"
api_key_env = "CCT_DOCTOR_TEST_KEY"
healthcheck = "true"
TOML
SECRET_OUT=$(CCT_PROVIDER_PROFILE="$SENTINEL_PROFILE" CCT_DOCTOR_TEST_KEY="sk-SENTINELdoNOTprint" \
  bash "$CCT" doctor --no-network 2>&1 || true)
assert "doctor names the key variable" "grep -q 'CCT_DOCTOR_TEST_KEY' <<<\"\$SECRET_OUT\""
assert "doctor says the variable is set" "grep -qE 'CCT_DOCTOR_TEST_KEY.*set' <<<\"\$SECRET_OUT\""
assert "doctor never prints the key itself" "! grep -q 'SENTINELdoNOTprint' <<<\"\$SECRET_OUT\""
UNSET_OUT=$(CCT_PROVIDER_PROFILE="$SENTINEL_PROFILE" bash -c "unset CCT_DOCTOR_TEST_KEY; bash '$CCT' doctor --no-network" 2>&1 || true)
assert "doctor flags an unset key variable" "grep -qE 'CCT_DOCTOR_TEST_KEY.*not set' <<<\"\$UNSET_OUT\""
rm -rf "$(dirname "$SENTINEL_PROFILE")"

# A key pasted into api_key_env must never be echoed. The valid-name case
# above was the only one tested, and an INVALID one printed the field verbatim
# — a credential in the terminal and in CI logs (#361 review).
BAD_PROFILE="$(mktemp -d)/providers.toml"
cat > "$BAD_PROFILE" <<'TOML'
[providers.hosted]
type = "openai-compatible"
base_url = "https://api.example.com/v1"
api_key_env = "sk-SENTINELpastedKEYnotAname"
healthcheck = "true"
TOML
BAD_OUT=$(CCT_PROVIDER_PROFILE="$BAD_PROFILE" bash "$CCT" doctor --no-network 2>&1 || true)
assert "an api_key_env holding a key is never echoed" "! grep -q 'SENTINELpastedKEY' <<<\"\$BAD_OUT\""
assert "it is reported as not a variable name" "grep -q 'not a variable name' <<<\"\$BAD_OUT\""
assert "it says how many characters were redacted" "grep -qE '[0-9]+ characters, redacted' <<<\"\$BAD_OUT\""
assert "it tells the user to rotate the key" "grep -q 'rotate it' <<<\"\$BAD_OUT\""
BAD_JSON=$(CCT_PROVIDER_PROFILE="$BAD_PROFILE" bash "$CCT" doctor --no-network --json 2>&1 || true)
assert "the JSON output does not leak it either" "! grep -q 'SENTINELpastedKEY' <<<\"\$BAD_JSON\""
rm -rf "$(dirname "$BAD_PROFILE")"

# Healthchecks must run against the profile doctor validated, and a healthy
# provider must not read as a failure: the summary line "0 failed" did.
HEALTH_PROFILE="$(mktemp -d)/providers.toml"
cat > "$HEALTH_PROFILE" <<'TOML'
[providers.alive]
type = "cli"
command = "true < {review_request}"
healthcheck = "true"

[providers.dead]
type = "cli"
command = "true < {review_request}"
healthcheck = "false"
TOML
HEALTH_OUT=$(CCT_PROVIDER_PROFILE="$HEALTH_PROFILE" bash "$CCT" doctor 2>&1 || true)
assert "a healthy provider from the given profile is reported reachable" \
  "grep -q 'alive healthcheck.*reachable' <<<\"\$HEALTH_OUT\""
assert "a failing provider from the given profile is reported failed" \
  "grep -q 'dead healthcheck.*healthcheck failed' <<<\"\$HEALTH_OUT\""
assert "healthchecks use the profile given, not the default" \
  "! grep -qE '(deepseek|spark) healthcheck' <<<\"\$HEALTH_OUT\""
ONLY_OK_PROFILE="$(mktemp -d)/providers.toml"
printf '[providers.alive]\ntype = "cli"\ncommand = "true < {review_request}"\nhealthcheck = "true"\n' > "$ONLY_OK_PROFILE"
OK_OUT=$(CCT_PROVIDER_PROFILE="$ONLY_OK_PROFILE" bash "$CCT" doctor 2>&1 || true)
OK_RC=0; CCT_PROVIDER_PROFILE="$ONLY_OK_PROFILE" bash "$CCT" doctor >/dev/null 2>&1 || OK_RC=$?
assert "an all-healthy profile does not make doctor fail" "[[ '$OK_RC' == '0' ]]"
assert "the health summary line is not read as a failure" "! grep -q '0 failed healthcheck' <<<\"\$OK_OUT\""
rm -rf "$(dirname "$HEALTH_PROFILE")" "$(dirname "$ONLY_OK_PROFILE")"

# A missing profile is a warning, not a failure: peer review is optional.
ABSENT=$(CCT_PROVIDER_PROFILE="/nonexistent/providers.toml" bash "$CCT" doctor --no-network 2>&1 || true)
assert "a missing provider profile warns rather than fails" "grep -q 'peer review is off' <<<\"\$ABSENT\""

# An adapter that is not installed is absent, not broken — cct assumes nothing.
assert "an advisory adapter is reported as nothing to probe" \
  "grep -qE 'cursor.*nothing to probe' <<<\"\$DOCTOR\""
RC=0; bash "$CCT" doctor --adapter no-such-adapter >/dev/null 2>&1 || RC=$?
assert "an unknown adapter exits 2" "[[ '$RC' == '2' ]]"
ONLY=$(bash "$CCT" doctor --adapter pi 2>&1 || true)
assert "--adapter runs only that adapter's section" "! grep -q 'Tools' <<<\"\$ONLY\""

DOCTOR_JSON=$(bash "$CCT" doctor --no-network --json 2>&1 || true)
assert "doctor --json is valid and carries a status" \
  "python3 -c \"
import json, sys
d = json.loads(sys.stdin.read())
sys.exit(0 if d['status'] in ('ok', 'warn', 'fail') and d['checks'] else 1)\" <<<\"\$DOCTOR_JSON\""

# ── config (#214 Phase 5.3) ──────────────────────────────────
KEYS=$(bash "$CCT" config explain --list)
assert "explain --list names the automation keys" "grep -q '^caps.cost_usd$' <<<\"\$KEYS\""
assert "explain --list names the provider keys" "grep -q 'providers.<name>.model' <<<\"\$KEYS\""
assert "explain --list names the analytics keys" "grep -q '^analytics.judge.workers$' <<<\"\$KEYS\""
assert "explain --list --json is a JSON array" \
  "bash '$CCT' config explain --list --json | python3 -c \"
import json, sys
d = json.load(sys.stdin)
sys.exit(0 if isinstance(d, list) and len(d) > 50 else 1)\""

# Descriptions come from the schemas; nothing is retyped in the CLI.
CAP=$(bash "$CCT" config explain providers.\<name\>.disable_thinking)
assert "explain uses the schema's own description" "grep -q 'hidden reasoning' <<<\"\$CAP\""
assert "explain names the file the key lives in" "grep -q 'providers.toml' <<<\"\$CAP\""

# §7: a provider-owned setting is reported as externally resolved.
MODEL=$(bash "$CCT" config explain providers.\<name\>.model)
assert "a provider-owned key says who owns it" "grep -q 'owner     the provider' <<<\"\$MODEL\""
assert "a provider-owned key says it resolves externally" "grep -q 'resolved externally' <<<\"\$MODEL\""
CCT_OWNED=$(bash "$CCT" config explain caps.cost_usd)
assert "a cct-owned key does not claim external ownership" "! grep -q 'owner     the provider' <<<\"\$CCT_OWNED\""

# An analytics key shows its default and the layer in effect.
WORKERS=$(bash "$CCT" config explain analytics.judge.workers)
assert "an analytics key shows its default" "grep -qE 'default   [0-9]' <<<\"\$WORKERS\""
assert "an analytics key shows the layer in effect" "grep -q 'set by' <<<\"\$WORKERS\""

# Partial keys help rather than guess; unknown keys fail.
AMBIG=$(bash "$CCT" config explain cost 2>&1 || true)
assert "an ambiguous key lists the candidates" "grep -q 'caps.cost_usd' <<<\"\$AMBIG\""
RC=0; bash "$CCT" config explain cost >/dev/null 2>&1 || RC=$?
assert "an ambiguous key exits 2" "[[ '$RC' == '2' ]]"
RC=0; bash "$CCT" config explain no.such.key >/dev/null 2>&1 || RC=$?
assert "an unknown key exits 2" "[[ '$RC' == '2' ]]"
UNIQUE=$(bash "$CCT" config explain wall_clock_sec)
assert "an unambiguous partial key resolves" "grep -q 'caps.wall_clock_sec' <<<\"\$UNIQUE\""

# validate delegates; it must report per validator, and survive a bad profile.
VALIDATE=$(bash "$CCT" config validate 2>&1 || true)
assert "validate reports the feature catalog" "grep -q 'feature catalog' <<<\"\$VALIDATE\""
assert "validate reports the capability registry" "grep -q 'capability registry' <<<\"\$VALIDATE\""
assert "validate reports the provider profile" "grep -q 'provider profile' <<<\"\$VALIDATE\""
VALIDATE_JSON=$(bash "$CCT" config validate --json 2>&1 || true)
assert "validate --json is valid JSON" \
  "python3 -c \"
import json, sys
d = json.loads(sys.stdin.read())
sys.exit(0 if isinstance(d, list) and d and 'status' in d[0] else 1)\" <<<\"\$VALIDATE_JSON\""
BROKEN="$(mktemp -d)/providers.toml"
printf '[providers.x]\ntype = "cli"\n' > "$BROKEN"
RC=0; CCT_PROVIDER_PROFILE="$BROKEN" bash "$CCT" config validate >/dev/null 2>&1 || RC=$?
assert "an invalid profile makes validate exit 1" "[[ '$RC' == '1' ]]"
BROKEN_OUT=$(CCT_PROVIDER_PROFILE="$BROKEN" bash "$CCT" config validate 2>&1 || true)
assert "the failing validator's first finding is shown" "grep -q 'command' <<<\"\$BROKEN_OUT\""
rm -rf "$(dirname "$BROKEN")"
RC=0; bash "$CCT" config validate --config /nonexistent/automation.json >/dev/null 2>&1 || RC=$?
assert "a missing automation config exits 2" "[[ '$RC' == '2' ]]"

# ── explain must never print a credential (#362 review) ──────
SA_CONFIG="$(mktemp -d)/session-analytics.json"
printf '{"judge": {"api_key": "sk-SENTINELdoNOTprintTHIS"}}' > "$SA_CONFIG"
KEY_OUT=$(CCT_SA_USER_CONFIG="$SA_CONFIG" bash "$CCT" config explain analytics.judge.api_key 2>&1 || true)
KEY_JSON=$(CCT_SA_USER_CONFIG="$SA_CONFIG" bash "$CCT" config explain analytics.judge.api_key --json 2>&1 || true)
assert "explain never prints a credential (human)" "! grep -q 'SENTINELdoNOTprint' <<<\"\$KEY_OUT\""
assert "explain never prints a credential (json)" "! grep -q 'SENTINELdoNOTprint' <<<\"\$KEY_JSON\""
assert "explain says the value is redacted" "grep -q '(redacted)' <<<\"\$KEY_OUT\""
assert "explain marks the key as a credential" "grep -q 'never the value' <<<\"\$KEY_OUT\""
assert "the json marks it sensitive" "grep -q '\"sensitive\": true' <<<\"\$KEY_JSON\""
assert "a dsn is treated as a credential too" \
  "bash '$CCT' config explain analytics.dsn --json | grep -q '\"sensitive\": true'"
assert "an ordinary key is not redacted" \
  "! bash '$CCT' config explain analytics.judge.workers --json | grep -q 'redacted'"
rm -rf "$(dirname "$SA_CONFIG")"

# ── the value in effect must respect every layer ─────────────
# Reading only defaults and the user file reported the default for a key an
# exported variable or a .env had already changed.
ENV_OUT=$(CCT_SA_JUDGE_WORKERS=7 bash "$CCT" config explain analytics.judge.workers 2>&1 || true)
assert "an exported variable is the value in effect" "grep -q 'in effect \"7\"' <<<\"\$ENV_OUT\""
assert "and the environment is named as the layer" "grep -q 'set by the environment' <<<\"\$ENV_OUT\""
assert "the controlling variable is shown" "grep -q 'CCT_SA_JUDGE_WORKERS' <<<\"\$ENV_OUT\""

# .env precedence, against a fixture repository so the developer's own .env
# cannot decide whether this passes.
FIXTURE=$(mktemp -d)
mkdir -p "$FIXTURE/scripts/session_analytics/config_data" "$FIXTURE/shared/schemas"
for f in config.py constants.py; do
  ln -s "$REPO_DIR/scripts/session_analytics/$f" "$FIXTURE/scripts/session_analytics/$f"
done
ln -s "$REPO_DIR/scripts/session_analytics/config_data/defaults.json" \
      "$FIXTURE/scripts/session_analytics/config_data/defaults.json"
printf 'CCT_SA_JUDGE_WORKERS=5\n' > "$FIXTURE/.env"
DOTENV=$(python3 -c "
import sys
sys.path.insert(0, '$REPO_DIR/scripts/lib')
import analytics_layers
from pathlib import Path
print(analytics_layers.resolve('judge.workers', Path('$FIXTURE'), environ={}))
")
assert ".env sets the value when nothing is exported" "grep -q \"'value': '5'\" <<<\"\$DOTENV\""
assert "and .env is named as the layer" "grep -q '.env (\$CCT_SA_JUDGE_WORKERS)' <<<\"\$DOTENV\""
EXPORTED=$(python3 -c "
import sys
sys.path.insert(0, '$REPO_DIR/scripts/lib')
import analytics_layers
from pathlib import Path
print(analytics_layers.resolve('judge.workers', Path('$FIXTURE'), environ={'CCT_SA_JUDGE_WORKERS': '9'}))
")
assert "an exported variable beats .env" "grep -q \"'value': '9'\" <<<\"\$EXPORTED\""
DEFAULTED=$(python3 -c "
import sys
sys.path.insert(0, '$REPO_DIR/scripts/lib')
import analytics_layers
from pathlib import Path
import os
os.remove('$FIXTURE/.env')
print(analytics_layers.resolve('judge.workers', Path('$FIXTURE'), environ={}))
")
assert "with no override the default is reported as such" "grep -q \"'layer': 'defaults.json'\" <<<\"\$DEFAULTED\""
rm -rf "$FIXTURE"

# ── the database key has two names (#362 review) ─────────────
# config.py reads CCT_SA_DB then the legacy CCT_SA_DSN *within each layer*, so
# a process-level legacy name beats a .env of the new one. Treating dsn as
# unpaired made explain report an empty default while the runtime used the
# exported value.
DB_ENV=$(CCT_SA_DB=sqlite:///synthetic.db bash "$CCT" config explain analytics.dsn 2>&1 || true)
assert "an exported CCT_SA_DB is the layer in effect" "grep -q 'set by the environment' <<<\"\$DB_ENV\""
assert "and the variable is named" "grep -q 'CCT_SA_DB' <<<\"\$DB_ENV\""
assert "a dsn value stays redacted even when overridden" "! grep -q 'synthetic.db' <<<\"\$DB_ENV\""
LEGACY_ENV=$(CCT_SA_DSN=sqlite:///legacy.db bash "$CCT" config explain analytics.dsn 2>&1 || true)
assert "the legacy CCT_SA_DSN is honoured too" "grep -q 'CCT_SA_DSN' <<<\"\$LEGACY_ENV\""

ALIAS_FIXTURE=$(mktemp -d)
mkdir -p "$ALIAS_FIXTURE/scripts/session_analytics/config_data"
for f in config.py constants.py; do
  ln -s "$REPO_DIR/scripts/session_analytics/$f" "$ALIAS_FIXTURE/scripts/session_analytics/$f"
done
ln -s "$REPO_DIR/scripts/session_analytics/config_data/defaults.json" \
      "$ALIAS_FIXTURE/scripts/session_analytics/config_data/defaults.json"
printf 'CCT_SA_DB=dotenv-new.db\n' > "$ALIAS_FIXTURE/.env"

# The resolver reads the real environment when none is passed, so each case is
# one variable in front of the command.
{
  echo "import sys"
  echo "sys.path.insert(0, '$REPO_DIR/scripts/lib')"
  echo "import analytics_layers"
  echo "from pathlib import Path"
  echo "print(analytics_layers.resolve('dsn', Path('$ALIAS_FIXTURE')))"
} > "$ALIAS_FIXTURE/resolve.py"

PROCESS_LEGACY=$(CCT_SA_DSN=process-legacy.db python3 "$ALIAS_FIXTURE/resolve.py")
DOTENV_ONLY=$(env -u CCT_SA_DB -u CCT_SA_DSN python3 "$ALIAS_FIXTURE/resolve.py")
BOTH_EXPORTED=$(CCT_SA_DB=new.db CCT_SA_DSN=legacy.db python3 "$ALIAS_FIXTURE/resolve.py")
assert "a process legacy name beats a .env of the new name" "grep -q 'process-legacy.db' <<<\"\$PROCESS_LEGACY\""
assert "with nothing exported the .env value wins" "grep -q 'dotenv-new.db' <<<\"\$DOTENV_ONLY\""
assert "the new name wins over the legacy one in the same layer" "grep -q \"'value': 'new.db'\" <<<\"\$BOTH_EXPORTED\""
assert "the alias order comes from config.py, not a list typed here" "grep -q 'env_db' '$REPO_DIR/scripts/lib/analytics_layers.py'"
rm -rf "$ALIAS_FIXTURE"

# One pairing rule for the CLI and the generated reference.
assert "the reference and the CLI share the pairing module" \
  "grep -q 'analytics_layers' '$REPO_DIR/scripts/lib/config_reference.py'"

echo ""
echo "========================================="
printf "  Results: %d passed, %d failed\n" "$PASS" "$FAIL"
echo "========================================="
[[ $FAIL -gt 0 ]] && exit 1
exit 0
