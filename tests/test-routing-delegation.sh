#!/usr/bin/env bash
# test-routing-delegation.sh — #254 (increment C of #109) execution
# surfaces. T3: route-class-aware selection legality over B's frozen
# oracle — absent argument is B byte-identical (the unmodified
# routing-failover suite is the primary gate; this suite pins the
# class semantics), route classes only remove candidates or
# restructure tier precedence, within-tier total order untouched,
# tier2_fallback unlocked ONLY by the permanent-exhaustion shape.
#
# Run from the repo root: bash tests/test-routing-delegation.sh

set -uo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=/dev/null
source "$SCRIPT_DIR/test-counts.env"
# A caller's own Anthropic gateway variables (a gateway's ANTHROPIC_BASE_URL,
# say) would reach the stub harnesses, which stand in for launchers that
# clear them: the suite starts from none, as CI does.
unset ANTHROPIC_BASE_URL ANTHROPIC_API_KEY ANTHROPIC_AUTH_TOKEN
CLIB="$REPO_DIR/scripts/lib/routing-config.sh"
SELLIB="$REPO_DIR/scripts/lib/routing-select.sh"
STLIB="$REPO_DIR/scripts/lib/routing-state.sh"
TMP="$(mktemp -d "${TMPDIR:-/tmp}/cct-rdel.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT

PASS=0; FAIL=0
assert() {
    local name="$1"; shift
    if "$@" >/dev/null 2>&1; then PASS=$((PASS+1)); echo "  PASS: $name";
    else FAIL=$((FAIL+1)); echo "  FAIL: $name"; fi
}
assert_eq() {
    local name="$1" want="$2" got="$3"
    if [[ "$want" == "$got" ]]; then PASS=$((PASS+1)); echo "  PASS: $name";
    else FAIL=$((FAIL+1)); echo "  FAIL: $name (expected '$want', got '$got')"; fi
}

# six profiles: three tier1 (t1a/t1c tie at priority 10 — id breaks;
# t1b at 20) and three tier2 (t2c pri 1 WITHOUT the build role, t2b
# pri 5, t2a pri 10)
REG="$TMP/routing.toml"
cat > "$REG" <<'REOF'
schema_version = 1

[policy]
enabled = true

[route_classes.tier1_only]
tier_order = ["tier1"]

[[profiles]]
id = "t1a"
backend = "claude-code"
provider = "anthropic-subscription"
model = "sonnet"
capability_tier = "tier1"
priority = 10
quota_pool = "poolA"
roles = ["build", "reconcile"]
tool_profile = "full-cct"
data_policy = "approved-cloud"
credential_mode = "claude-login"

[[profiles]]
id = "t1b"
backend = "claude-code"
provider = "deepseek-platform"
model = "deepseek-chat"
capability_tier = "tier1"
priority = 20
quota_pool = "poolB"
roles = ["build"]
tool_profile = "full-cct"
data_policy = "approved-cloud"
credential_env = "CCT_DS_KEY"

[[profiles]]
id = "t1c"
backend = "claude-code"
provider = "anthropic-api"
model = "sonnet"
capability_tier = "tier1"
priority = 10
quota_pool = "poolC"
roles = ["build"]
tool_profile = "full-cct"
data_policy = "approved-cloud"
credential_env = "CCT_API_KEY"

[[profiles]]
id = "t2a"
backend = "pi"
provider = "local-ollama"
model = "qwen-coder"
capability_tier = "tier2"
priority = 10
quota_pool = "poolL"
roles = ["build", "bounded-build"]
tool_profile = "local-builder-minimal"
data_policy = "local-only"
credential_env = "CCT_LOCAL_KEY"

[[profiles]]
id = "t2b"
backend = "pi"
provider = "local-ollama"
model = "qwen-coder-large"
capability_tier = "tier2"
priority = 5
quota_pool = "poolL"
roles = ["build", "bounded-build"]
tool_profile = "local-builder-minimal"
data_policy = "local-only"
credential_env = "CCT_LOCAL_KEY"

[[profiles]]
id = "t2c"
backend = "pi"
provider = "local-ollama"
model = "qwen-mini"
capability_tier = "tier2"
priority = 1
quota_pool = "poolL"
roles = ["bounded-build"]
tool_profile = "local-builder-minimal"
data_policy = "local-only"
credential_env = "CCT_LOCAL_KEY"
REOF
EFF=$( ( set +e; source "$CLIB"; rc_effective "$REG" - ) )
# circuit-state until values are EPOCH SECONDS (rs_set_* contract)
NOW=$(date -u +%s)
U1=$(( NOW + 1800 ))
U2=$(( NOW + 3600 ))

RT() {  # <state-file> <attempted-json> <route-class-or--> [role]
    local cls="$3"; [[ "$cls" == "-" ]] && cls=""
    if [[ -z "$cls" ]]; then
        ( set +e; CCT_ROUTING_STATE="$1" source "$SELLIB"; rt_select "$EFF" "$2" "${4:-build}" )
    else
        ( set +e; CCT_ROUTING_STATE="$1" source "$SELLIB"; rt_select "$EFF" "$2" "${4:-build}" "$cls" )
    fi
}
ST() {  # <state-file> <fn> <args>...
    ( set +e; CCT_ROUTING_STATE="$1" source "$STLIB"; "${@:2}" ) >/dev/null 2>&1
}
verdict_of() { jq -r --arg id "$2" '.considered[] | select(.id == $id) | .verdict' <<< "$1"; }
reason_of()  { jq -r --arg id "$2" '.considered[] | select(.id == $id) | .reason'  <<< "$1"; }

echo "== T3.1: compatibility + closed vocabulary =="

A=$(RT "$TMP/c1.json" '[]' -)
B=$(RT "$TMP/c1.json" '[]' tier1_only)
assert_eq "tier1_only output is byte-identical to the absent argument" "$A" "$B"
assert_eq "absent class: B behavior — best tier1 selected" "t1a" "$(jq -r '.selected.id' <<< "$A")"
assert "absent class: tier2 keeps B's exact never-selected message" \
    grep -q "increment B routes tier1 only — tier2 is never selected (Tier-2 selection is increment C)" <<< "$(reason_of "$A" t2a)"
OUT=$(RT "$TMP/c1.json" '[]' tier9_wild 2>&1) && rc=0 || rc=$?
assert_eq "unknown route class refused (rc 1)" "1" "$rc"
assert "unknown route class refusal names the closed vocabulary" \
    grep -q "not in the closed vocabulary" <<< "$OUT"
assert_eq "every candidate carries a verdict (absent class)" "6" "$(jq '.considered | length' <<< "$A")"

echo ""
echo "== T3.2: primary_only =="

P=$(RT "$TMP/p1.json" '[]' primary_only)
assert_eq "primary = total-order-first tier1 (priority tie -> id lexical)" "t1a" "$(jq -r '.selected.id' <<< "$P")"
assert "tie peer rejected by the primary restriction" \
    grep -q "route class 'primary_only' admits only the primary candidate 't1a'" <<< "$(reason_of "$P" t1c)"
assert "lower-priority tier1 rejected by the primary restriction" \
    grep -q "admits only the primary candidate 't1a'" <<< "$(reason_of "$P" t1b)"
assert "tier2 never reached under primary_only" \
    grep -q "route class 'primary_only' never reaches tier2" <<< "$(reason_of "$P" t2a)"

ST "$TMP/p2.json" rs_set_profile p2-1 t1a cooldown rate "$U1"
P=$(RT "$TMP/p2.json" '[]' primary_only)
assert_eq "cooling primary: selected stays null (never 'next best')" "null" "$(jq -r '.selected' <<< "$P")"
assert_eq "cooling primary: TEMPORARY shape with the primary's until" "$U1" "$(jq -r '.earliest_retry' <<< "$P")"
assert_eq "cooling primary: terminal_reason null" "null" "$(jq -r '.terminal_reason' <<< "$P")"

ST "$TMP/p3.json" rs_set_profile p3-1 t1a disabled auth -
P=$(RT "$TMP/p3.json" '[]' primary_only)
assert_eq "disabled primary: PERMANENT exhaustion despite healthy peers" \
    "routing_no_eligible_profile" "$(jq -r '.terminal_reason' <<< "$P")"
P=$(RT "$TMP/p4.json" '["t1a"]' primary_only)
assert_eq "attempted primary: PERMANENT exhaustion (request-local)" \
    "routing_no_eligible_profile" "$(jq -r '.terminal_reason' <<< "$P")"

echo ""
echo "== T3.3: tier2_fallback — the pinned unlock predicate =="

F=$(RT "$TMP/f1.json" '[]' tier2_fallback)
assert_eq "healthy tier1: tier1 selected, tier2 stays locked" "t1a" "$(jq -r '.selected.id' <<< "$F")"
assert "locked tier2 names the never-weakened tier requirement" \
    grep -q "tier2 locked — tier1 is not permanently exhausted" <<< "$(reason_of "$F" t2b)"

ST "$TMP/f2.json" rs_set_profile f2-1 t1a cooldown rate "$U2"
ST "$TMP/f2.json" rs_set_profile f2-2 t1b cooldown rate "$U1"
ST "$TMP/f2.json" rs_set_profile f2-3 t1c cooldown rate "$U2"
F=$(RT "$TMP/f2.json" '[]' tier2_fallback)
assert_eq "ALL tier1 cooling: TEMPORARY shape — tier2 does NOT unlock" "null" "$(jq -r '.selected' <<< "$F")"
assert_eq "temporary exhaustion waits to the earliest until" "$U1" "$(jq -r '.earliest_retry' <<< "$F")"
assert_eq "temporary exhaustion carries no terminal reason" "null" "$(jq -r '.terminal_reason' <<< "$F")"
assert "tier2 locked while tier1 merely cools" \
    grep -q "tier2 locked" <<< "$(reason_of "$F" t2b)"

F=$(RT "$TMP/f3.json" '["t1a","t1b","t1c"]' tier2_fallback)
assert_eq "tier1 permanently exhausted: tier2 unlocks, best tier2 selected" "t2b" "$(jq -r '.selected.id' <<< "$F")"
assert "unlocked tier2 still enforces the role filter (t2c has no build role)" \
    grep -q "does not hold role 'build'" <<< "$(reason_of "$F" t2c)"
assert_eq "within tier2 the total order holds (t2a eligible behind t2b)" \
    "eligible" "$(verdict_of "$F" t2a)"

ST "$TMP/f4.json" rs_set_pool f4-1 poolL cooldown exhausted "$U2"
F=$(RT "$TMP/f4.json" '["t1a","t1b","t1c"]' tier2_fallback)
assert_eq "unlocked-but-cooling tier2: TEMPORARY shape with tier2's until" "$U2" "$(jq -r '.earliest_retry' <<< "$F")"
F=$(RT "$TMP/f5.json" '["t1a","t1b","t1c","t2a","t2b","t2c"]' tier2_fallback)
assert_eq "everything out: PERMANENT routing_no_eligible_profile" \
    "routing_no_eligible_profile" "$(jq -r '.terminal_reason' <<< "$F")"
F=$(RT "$TMP/f6.json" '["t1a","t1b","t1c","t2b"]' tier2_fallback)
assert_eq "tier2 order after t2b attempted: t2a is next by priority" "t2a" "$(jq -r '.selected.id' <<< "$F")"

echo ""
echo "== T3.4: tier2_preferred =="

R=$(RT "$TMP/r1.json" '[]' tier2_preferred)
assert_eq "tier2 first by policy: best ELIGIBLE tier2 selected (t2c role-rejected, t2b wins)" \
    "t2b" "$(jq -r '.selected.id' <<< "$R")"
assert_eq "tier1 evaluated as fallback, not rejected" "eligible" "$(verdict_of "$R" t1a)"
assert_eq "considered[] order: tier2 sorted, then tier1 sorted (no within-tier reorder)" \
    "t2c t2b t2a t1a t1c t1b" "$(jq -r '[.considered[].id] | join(" ")' <<< "$R")"

R=$(RT "$TMP/r2.json" '["t2a","t2b","t2c"]' tier2_preferred)
assert_eq "tier2 out: tier1 fallback selects t1a" "t1a" "$(jq -r '.selected.id' <<< "$R")"
ST "$TMP/r3.json" rs_set_pool r3-1 poolL cooldown exhausted "$U2"
R=$(RT "$TMP/r3.json" '[]' tier2_preferred)
assert_eq "tier2 cooling + tier1 healthy: falls back NOW (no wait)" "t1a" "$(jq -r '.selected.id' <<< "$R")"
assert_eq "selected shape carries no sleep target" "null" "$(jq -r '.earliest_retry' <<< "$R")"
ST "$TMP/r4.json" rs_set_pool r4-1 poolL cooldown exhausted "$U2"
ST "$TMP/r4.json" rs_set_profile r4-2 t1a cooldown rate "$U1"
ST "$TMP/r4.json" rs_set_profile r4-3 t1b cooldown rate "$U2"
ST "$TMP/r4.json" rs_set_profile r4-4 t1c cooldown rate "$U2"
R=$(RT "$TMP/r4.json" '[]' tier2_preferred)
assert_eq "both tiers cooling: TEMPORARY with the minimum until" "$U1" "$(jq -r '.earliest_retry' <<< "$R")"
R=$(RT "$TMP/r5.json" '["t1a","t1b","t1c","t2a","t2b","t2c"]' tier2_preferred)
assert_eq "all out: PERMANENT routing_no_eligible_profile" \
    "routing_no_eligible_profile" "$(jq -r '.terminal_reason' <<< "$R")"

echo ""
echo "== T3.5: shape invariants across classes =="

S=$(RT "$TMP/s1.json" '[]' tier2_preferred)
assert_eq "selected shape: exhausted=false" "false" "$(jq -r '.exhausted' <<< "$S")"
assert_eq "selected shape: terminal null" "null" "$(jq -r '.terminal_reason' <<< "$S")"
assert_eq "fallback path: every candidate carries exactly one verdict" "6" \
    "$(RT "$TMP/s2.json" '["t1a","t1b","t1c"]' tier2_fallback | jq '.considered | length')"
assert_eq "preferred path: every candidate carries exactly one verdict" "6" \
    "$(RT "$TMP/s3.json" '[]' tier2_preferred | jq '.considered | length')"
assert_eq "primary path: every candidate carries exactly one verdict" "6" \
    "$(RT "$TMP/s4.json" '[]' primary_only | jq '.considered | length')"

echo ""
echo "== T4.1: path normalization (T1 commit-review pin) =="

# extract the normalizer for unit-matrix testing
eval "$(sed -n '/^rt_normalize_path()/,/^}$/p' "$REPO_DIR/scripts/cooldown-supervisor.sh")"
norm() { rt_normalize_path "$1" 2>/dev/null; }

assert_eq "equivalence: ./x -> x"        "src/x.py" "$(norm ./src/x.py)"
assert_eq "equivalence: x//y -> x/y"     "src/x.py" "$(norm src//x.py)"
assert_eq "equivalence: x/ -> x"         "src/x.py" "$(norm src/x.py/)"
assert_eq "equivalence: ././x -> x"      "src/x.py" "$(norm ././src/x.py)"
assert_eq "equivalence: x///y -> x/y"    "src/x.py" "$(norm src///x.py)"
assert "refusal: empty path"             bash -c "! rt_normalize_path ''"
assert "refusal: absolute path"          bash -c "! rt_normalize_path /etc/passwd"
assert "refusal: traversal"              bash -c "! rt_normalize_path 'src/../x.py'"
assert "refusal: bare dot-dot"           bash -c "! rt_normalize_path .."
assert "refusal: bare dot"               bash -c "! rt_normalize_path ."

echo ""
echo "== T4.2: bounded packet execution (mock harness end to end) =="

SUP="$REPO_DIR/scripts/cooldown-supervisor.sh"

# delegate mock child: reads the prompt on stdin, records its env, runs
# the scripted edit for this profile+invocation in the PACKET WORKTREE
# (its cwd), emits an optional fixture, exits as scripted.
# Spec line format: <edit-script|-> | <fixture|-> | <exit-code>
DMOCK="$TMP/dmock.sh"
cat > "$DMOCK" <<'MEOF'
#!/usr/bin/env bash
cat > /dev/null   # consume the prompt
p="${CCT_ROUTING_PROFILE:-none}"
cnt="$MOCK_DIR/count-$p"
n=$(( $(cat "$cnt" 2>/dev/null || echo 0) + 1 ))
echo "$n" > "$cnt"
{ echo "packet=${CCT_PACKET_ID:-}"
  echo "cwd=$(pwd)"
  echo "api_key=${ANTHROPIC_API_KEY:-}"
} > "$MOCK_DIR/env-$p-$n"
spec="$MOCK_DIR/$p.spec"
[[ -f "$spec" ]] || { echo "dmock: no spec for $p"; exit 97; }
line=$(sed -n "${n}p" "$spec"); [[ -z "$line" ]] && line=$(tail -1 "$spec")
edit=$(cut -d'|' -f1 <<< "$line")
fixture=$(cut -d'|' -f2 <<< "$line")
code=$(cut -d'|' -f3 <<< "$line")
[[ "$edit" != "-" ]] && bash "$edit"
[[ "$fixture" != "-" ]] && cat "$fixture"
exit "$code"
MEOF
chmod +x "$DMOCK"
FXD="$SCRIPT_DIR/fixtures/routing"

# registry for delegation: a tier2 local profile (bounded-build) and a
# tier1 profile that ALSO opts into bounded work (fallback coverage)
DREG="$TMP/dreg.toml"
cat > "$DREG" <<'DREOF'
schema_version = 1

[route_classes.tier1_only]
tier_order = ["tier1"]

[[profiles]]
id = "t1main"
backend = "claude-code"
provider = "anthropic-subscription"
model = "sonnet"
capability_tier = "tier1"
priority = 10
quota_pool = "poolMain"
roles = ["build", "reconcile", "bounded-build"]
tool_profile = "full-cct"
credential_mode = "claude-login"
data_policy = "approved-cloud"

[[profiles]]
id = "t2loc"
backend = "claude-code"
provider = "local-ollama"
model = "qwen-coder"
capability_tier = "tier2"
priority = 5
quota_pool = "poolLocal"
roles = ["bounded-build"]
tool_profile = "local-builder-minimal"
base_url = "http://localhost:11434/anthropic"
credential_env = "CCT_DLOC_KEY"
data_policy = "local-only"
DREOF

# delegate_fixture <name> — a real git project with three verifier
# commands and a tier2_preferred task allowing src/target.py + src/util/*
delegate_fixture() {
    local root="$TMP/$1"
    mkdir -p "$root/wr/src/util" "$root/wr/specs/dfeat" "$root/wr/checks" "$root/mock" "$root/led"
    printf 'line1\nline2\nline3\nline4\nline5\nline6\nline7\nline8\nline9\nline10\n' > "$root/wr/src/target.py"
    printf '#!/usr/bin/env bash\ngrep -q MAGIC1 src/target.py\n' > "$root/wr/checks/v1.sh"
    cat > "$root/wr/specs/dfeat/verification.yaml" <<'VEOF'
status: finalized
FR-7:
  statement_sha: "sha256:aaaa"
  verifiers:
    - kind: deterministic
      test: "bash checks/v1.sh"
FR-8:
  statement_sha: "sha256:bbbb"
  verifiers:
    - kind: deterministic
      test: "grep -q MAGIC2 src/target.py"
FR-9:
  statement_sha: "sha256:cccc"
  verifiers:
    - kind: deterministic
      test: "grep -q MAGIC3 src/target.py"
VEOF
    cat > "$root/wr/specs/dfeat/routing-tasks.yaml" <<'TEOF'
schema_version: 1
tasks:
  bounded-fix:
    route_class: tier2_preferred
    outcome: "Make the three MAGIC markers present"
    reorderable: true
    allowed_files:
      - src/target.py
      - src/util/*
    fr_refs:
      - FR-7
      - FR-8
      - FR-9
  other-fix:
    route_class: tier2_preferred
    outcome: other bounded task
    reorderable: true
    allowed_files:
      - src/util/*
    fr_refs:
      - FR-7
TEOF
    ( cd "$root/wr" && git init -q . && git add -A \
      && git -c user.email=t@t -c user.name=t commit -qm base ) >/dev/null 2>&1
}

# sup_del <name> <task> [extra args...] — run the delegate supervisor
SUP_RC=0
sup_del() {
    local name="$1" task="$2"; shift 2
    local root="$TMP/$name"
    SUP_RC=0
    ( set +e
      cd "$REPO_DIR"
      env MOCK_DIR="$root/mock" \
          CCT_DLOC_KEY="dloc-secret-value-88bb" \
          CCT_SUPERVISOR_HARNESS_CMD="MOCK_DIR='$root/mock' bash '$DMOCK'" \
          CCT_SUPERVISOR_SLEEP=true \
          CCT_SUPERVISOR_DIR="$root/led" \
          CCT_ROUTING_REGISTRY="$DREG" \
          CCT_ROUTING_STATE="$root/state.json" \
          bash "$SUP" dfeat --routing --worktree "$root/wr" --profile unattended \
          --delegate "$task" "$@" \
          > "$root/out.log" 2>&1 ) && SUP_RC=0 || SUP_RC=$?
}
edit_script() {  # <name> <script-body...>
    printf '%s\n' "$2" > "$TMP/$1"
    echo "$TMP/$1"
}

# ── flag refusals
OUT=$(set +e; bash "$SUP" dfeat --delegate x --worktree "$TMP" 2>&1; exit 0)
assert "refusal: --delegate without --routing names the opt-in" \
    grep -q -- "--delegate requires --routing" <<< "$OUT"
OUT=$(set +e; bash "$SUP" dfeat --packet /tmp/x --worktree "$TMP" 2>&1; exit 0)
assert "refusal: --packet without --delegate" \
    grep -q -- "--packet is only meaningful" <<< "$OUT"

# ── happy path: verifier-decided success, one round
delegate_fixture happy
E_ALL=$(edit_script happy-all.sh 'printf "MAGIC1\nMAGIC2\nMAGIC3\n" >> src/target.py')
printf '%s|-|0\n' "$E_ALL" > "$TMP/happy/mock/t2loc.spec"
sup_del happy bounded-fix
assert_eq "happy: exit 0 (verified)" "0" "$SUP_RC"
DDIR=$(ls -d "$TMP/happy/wr/.cct/auto-build/dfeat/routing/delegate-"* 2>/dev/null | head -1)
assert_eq "happy: packet-outcome records packet_verified in 1 round" "packet_verified 1" \
    "$(jq -r '"\(.outcome) \(.rounds)"' "$DDIR/packet-outcome.json" 2>/dev/null)"
assert_eq "happy: tier2 profile selected (preferred while tier1 healthy)" "1" "$(cat "$TMP/happy/mock/count-t2loc" 2>/dev/null)"
assert "happy: tier1 never launched" bash -c "[[ ! -f '$TMP/happy/mock/count-t1main' ]]"
assert_eq "happy: ledger status is packet_verified (provisional vocabulary, never done)" \
    "packet_verified" "$(jq -r '.status' "$TMP/happy/led/dfeat/run.json" 2>/dev/null)"
assert "happy: termination names PROVISIONAL + reconciliation" \
    grep -q "PROVISIONAL: Tier-1 reconciliation is required" "$TMP/happy/out.log"
assert "happy: decision-5 artifacts exist in the packet namespace" \
    bash -c "[[ -f '$DDIR/started-1.json' && -f '$DDIR/result-1.json' && -f '$DDIR/checkpoint-1.json' ]]"
assert "happy: the child ran in the DEDICATED packet worktree, not the main tree" \
    grep -Eq "cwd=.*/delegate-[0-9a-f]{64}/wt$" "$TMP/happy/mock/env-t2loc-1"
assert "happy: the runtime namespace is keyed by the FULL digest (all 64 hex — T2's identity contract, never digest12)" \
    bash -c "basename '$DDIR' | grep -Eq '^delegate-[0-9a-f]{64}$'"
assert "happy: the main worktree is untouched by the packet's edits" \
    bash -c "! grep -q MAGIC1 '$TMP/happy/wr/src/target.py'"
# #109 increment F: every started record persists the LAUNCH-TIME
# execution identity. Recovery binds observations to this value, so a
# null here would silently re-bind evidence to whatever the registry
# says at replay time.
assert "F: the started record persists a launch-time execution identity" \
    bash -c "[[ \"\$(jq -r '.identity // \"null\"' '$DDIR/started-1.json')\" =~ ^[0-9a-f]{64}$ ]]"
assert "happy: the child received the packet id in its environment" \
    grep -q "packet=dfeat:bounded-fix:" "$TMP/happy/mock/env-t2loc-1"
assert "happy: prompt renders the packet only (outcome + verbatim verifier)" \
    bash -c "grep -q 'Make the three MAGIC markers present' '$DDIR/prompt-1.txt' && grep -qF 'bash checks/v1.sh' '$DDIR/prompt-1.txt'"
assert "happy: journal pins executing-from-the-packet-alone" \
    grep -q "executing from the packet alone" "$TMP/happy/led/dfeat/events.jsonl"
assert_eq "happy: the wired secret appears nowhere durable" "0" \
    "$(grep -r "dloc-secret-value-88bb" "$TMP/happy/led" "$DDIR" 2>/dev/null | grep -v '/wt/' | wc -l | tr -d ' ')"

# idempotent re-run of a verified packet: no new launch
sup_del happy bounded-fix
assert_eq "verified re-run: exit 0, idempotent" "0" "$SUP_RC"
assert_eq "verified re-run: no second child launch" "1" "$(cat "$TMP/happy/mock/count-t2loc")"
assert "verified re-run: names the idempotent outcome" \
    grep -q "already verified" "$TMP/happy/out.log"

# ── verifier-decided: a self-reporting clean child that did nothing
# fails round 1; the repair round fixes it
delegate_fixture repair
E_NONE=$(edit_script repair-none.sh 'true')
E_FIX=$(edit_script repair-fix.sh 'printf "MAGIC1\nMAGIC2\nMAGIC3\n" >> src/target.py')
printf '%s|-|0\n%s|-|0\n' "$E_NONE" "$E_FIX" > "$TMP/repair/mock/t2loc.spec"
sup_del repair bounded-fix
assert_eq "repair: verified on round 2 (self-report is never a verdict)" "0" "$SUP_RC"
DDIR=$(ls -d "$TMP/repair/wr/.cct/auto-build/dfeat/routing/delegate-"* | head -1)
assert_eq "repair: outcome records 2 rounds" "2" "$(jq -r '.rounds' "$DDIR/packet-outcome.json")"
assert "repair: the repair prompt carries the failing verifiers" \
    bash -c "grep -q 'REPAIR ROUND 2' '$DDIR/prompt-2.txt' && grep -qF 'bash checks/v1.sh' '$DDIR/prompt-2.txt'"
assert "repair: each round is its own supervised attempt" \
    bash -c "[[ -f '$DDIR/started-2.json' && -f '$DDIR/result-2.json' ]]"
assert_eq "repair: distinct attempt ids per round" "2" \
    "$(jq -rs '[.[].attempt_id] | unique | length' "$DDIR"/started-*.json)"

# ── scope violation: out-of-allowlist write fails EVEN with verifiers green
delegate_fixture scope
E_EVIL=$(edit_script scope-evil.sh 'printf "MAGIC1\nMAGIC2\nMAGIC3\n" >> src/target.py; echo evil > evil.py')
printf '%s|-|0\n' "$E_EVIL" > "$TMP/scope/mock/t2loc.spec"
sup_del scope bounded-fix
assert_eq "scope: unattended run FAILS (exit 5)" "5" "$SUP_RC"
assert "scope: the named reason is packet_scope_violation" \
    grep -q "packet_scope_violation" "$TMP/scope/out.log"
assert "scope: violation is terminal even though every verifier passed" \
    grep -q "scope is terminal even when verifiers pass" "$TMP/scope/out.log"
DDIR=$(ls -d "$TMP/scope/wr/.cct/auto-build/dfeat/routing/delegate-"* | head -1)
assert "scope: the worktree diff was REVERTED" \
    bash -c "[[ ! -f '$DDIR/wt/evil.py' ]] && ! grep -q MAGIC1 '$DDIR/wt/src/target.py'"

assert "scope: the message says the diff was reverted" \
    grep -q "(diff reverted; scope is terminal even when verifiers pass)" "$TMP/scope/out.log"

# ── the scope check reads each changed path as it is: a name git would
# quote is compared by its own bytes, and counted
packet_outcome() {  # <name> -> "<exit> <outcome> <changed lines>"
    echo "$SUP_RC $(jq -r '"\(.outcome) \(.changed_lines)"' "$TMP/$1/wr/.cct/auto-build/dfeat/routing/delegate-"*/packet-outcome.json 2>/dev/null)"
}
MAGIC_ALL='printf "MAGIC1\nMAGIC2\nMAGIC3\n" >> src/target.py; mkdir -p src/util; '
quoted_name() {  # <fixture> <label> <file name under src/util>
    delegate_fixture "$1"
    printf '%s\nprintf "x\\ny\\n" > %q\n' "$MAGIC_ALL" "src/util/$3" > "$TMP/$1.sh"
    printf '%s|-|0\n' "$TMP/$1.sh" > "$TMP/$1/mock/t2loc.spec"
    sup_del "$1" bounded-fix
    assert_eq "paths: an allowed name with $2 is verified, its lines counted" "0 packet_verified 5" "$(packet_outcome "$1")"
}
quoted_name qname1 "a non-ASCII letter" 'café.py'
quoted_name qname2 "a double quote" 'a"b.py'
quoted_name qname3 "a backslash" 'a\b.py'
# a name that differs from an allowed one by a trailing newline only
delegate_fixture qname4
E_NLN=$(edit_script qname4.sh "$MAGIC_ALL"'echo x > "src/target.py
"')
printf '%s|-|0\n' "$E_NLN" > "$TMP/qname4/mock/t2loc.spec"
sup_del qname4 bounded-fix
assert_eq "paths: 'src/target.py' plus a newline is not the allowed file" "5 1" \
    "$SUP_RC $(grep -c 'packet_scope_violation' "$TMP/qname4/led/dfeat/run.json")"

# ── a move is a removal and an addition: both paths are checked and counted
add_base_file() {  # <fixture> <path> — ten lines, in the packet's base commit
    mkdir -p "$(dirname "$TMP/$1/wr/$2")"
    printf 'k1\nk2\nk3\nk4\nk5\nk6\nk7\nk8\nk9\nk10\n' > "$TMP/$1/wr/$2"
    ( cd "$TMP/$1/wr" && git add -A && git -c user.email=t@t -c user.name=t commit -qm "$2" ) >/dev/null 2>&1
}
delegate_fixture moveout; add_base_file moveout lib/keep.py
E_MV1=$(edit_script moveout.sh "$MAGIC_ALL"'mv lib/keep.py src/util/keep.py')
printf '%s|-|0\n' "$E_MV1" > "$TMP/moveout/mock/t2loc.spec"
sup_del moveout bounded-fix
assert_eq "move: from outside the allowlist fails the packet" "5" "$SUP_RC"
assert "move: ...as packet_scope_violation naming the old path" \
    grep -q "packet_scope_violation: round 1: scope: 'lib/keep.py' is not in the packet allowlist" "$TMP/moveout/out.log"
delegate_fixture movetest; add_base_file movetest tests/test_keep.py
E_MV2=$(edit_script movetest.sh "$MAGIC_ALL"'mv tests/test_keep.py src/util/keep.py')
printf '%s|-|0\n' "$E_MV2" > "$TMP/movetest/mock/t2loc.spec"
sup_del movetest bounded-fix
assert_eq "move: a test file moved into an allowed place fails the packet" "5" "$SUP_RC"
assert "move: ...as protected, naming the old path" \
    grep -q "packet_scope_violation: round 1: 'tests/test_keep.py' is protected" "$TMP/movetest/out.log"
delegate_fixture movefail
E_MV3=$(edit_script movefail.sh 'mkdir -p src/util; mv src/target.py src/util/t.py')
printf '%s|-|0\n' "$E_MV3" > "$TMP/movefail/mock/t2loc.spec"
sup_del movefail bounded-fix
assert_eq "move: an allowed file moved away on a failing round is refused in round 1" "5 1" \
    "$SUP_RC $(cat "$TMP/movefail/mock/count-t2loc")"
assert "move: ...as a rewrite naming the old path" \
    grep -q "packet_thrash_rewrite: round 1: 'src/target.py': 10 of 10 base lines" "$TMP/movefail/out.log"
delegate_fixture movein; add_base_file movein src/util/old.py
E_MV4=$(edit_script movein.sh "$MAGIC_ALL"'mv src/util/old.py src/util/new.py')
printf '%s|-|0\n' "$E_MV4" > "$TMP/movein/mock/t2loc.spec"
sup_del movein bounded-fix
assert_eq "move: an allowed ten-line move is verified and counts twenty lines beside the other three" \
    "0 packet_verified 23" "$(packet_outcome movein)"

# ── changes that cannot be listed are a violation, never an empty diff:
# git cannot stage a repository without a commit
delegate_fixture locked
E_LOCK=$(edit_script locked.sh "$MAGIC_ALL"'echo evil > evil.py; git init -q src/util/sub2')
printf '%s|-|0\n' "$E_LOCK" > "$TMP/locked/mock/t2loc.spec"
sup_del locked bounded-fix
assert_eq "unlisted: a worktree that cannot be staged fails the packet" "5" "$SUP_RC"
assert "unlisted: ...as packet_scope_violation saying why" \
    grep -q "packet_scope_violation: round 1: the changes in the packet worktree could not be listed" "$TMP/locked/out.log"
DDIR=$(ls -d "$TMP/locked/wr/.cct/auto-build/dfeat/routing/delegate-"* | head -1)
assert "unlisted: ...before any verifier ran" bash -c "[[ ! -e '$DDIR/verifiers-1.txt' ]]"
assert_eq "unlisted: ...it does not claim a revert that failed" "0" "$(grep -c 'diff reverted' "$TMP/locked/out.log")"
assert "unlisted: ...it names the worktree that still holds the changes" \
    grep -q "could not be reverted and still holds changes: .*/$(basename "$DDIR")/wt; scope is terminal even when verifiers pass" "$TMP/locked/out.log"

# git clean exits 0 and leaves a nested repository where it is
delegate_fixture nested
E_NEST=$(edit_script nested.sh "$MAGIC_ALL"'git init -q lib9; echo evil > lib9/evil.py')
printf '%s|-|0\n' "$E_NEST" > "$TMP/nested/mock/t2loc.spec"
sup_del nested bounded-fix
assert_eq "nested repository: refused, and no revert is claimed while it is there" "5 0 1" \
    "$SUP_RC $(grep -c 'diff reverted' "$TMP/nested/out.log") $(grep -c 'could not be reverted and still holds changes' "$TMP/nested/out.log")"

# ── a packet cannot hide a change from its check: the listing does not read
# the worktree's own git directory or the repository's configuration
packet_dir() { ls -d "$TMP/$1/wr/.cct/auto-build/dfeat/routing/delegate-"* 2>/dev/null | head -1; }
has() { grep -qF -- "$2" "$1" 2>/dev/null && echo yes || echo no; }  # <file> <text>
events_of() { grep -c "\"event\":\"$2\"" "$TMP/$1/led/dfeat/events.jsonl" 2>/dev/null || true; }
event_text() { jq -r --arg e "$2" 'select(.event == $e) | .detail' "$TMP/$1/led/dfeat/events.jsonl" 2>/dev/null; }
session() {  # <fixture> <script body> — one round of the stand-in session: the allowed edit, then the body
    printf '%s\n%s\n' "$MAGIC_ALL" "$2" > "$TMP/$1.sh"
    printf '%s|-|0\n' "$TMP/$1.sh" > "$TMP/$1/mock/t2loc.spec"
    sup_del "$1" bounded-fix
}
refused() {  # <fixture> <label> <what the refusal says after "round 1: ">
    local d; d=$(packet_dir "$1")
    assert_eq "$2: refused by name, before any verifier, with no outcome" "5 yes no no" \
        "$SUP_RC $(has "$TMP/$1/out.log" "packet_scope_violation: round 1: $3") $([[ ! -d "$d" || -e "$d/verifiers-1.txt" ]] && echo yes || echo no) $([[ -e "$d/packet-outcome.json" ]] && echo yes || echo no)"
}
commit_all() { ( cd "$TMP/$1/wr" && git add -A && git -c user.email=t@t -c user.name=t commit -qm "$2" ) >/dev/null 2>&1; }
allow_also() {  # <fixture> <path> — one more entry in the task's allowlist
    awk -v p="$2" '{ print } !n && /- src\/util\/\*/ { print "      - " p; n = 1 }' \
        "$TMP/$1/wr/specs/dfeat/routing-tasks.yaml" > "$TMP/$1.yaml"
    mv "$TMP/$1.yaml" "$TMP/$1/wr/specs/dfeat/routing-tasks.yaml"
    commit_all "$1" "allow $2"
}
# base_with_rules <fixture> — ignore rules, a symbolic link, a submodule
# entry with its empty directory, and a file checked out with CRLF
base_with_rules() {
    delegate_fixture "$1"
    ( cd "$TMP/$1/wr" && mkdir -p lib docs vendor/sub \
      && printf '__pycache__/\n*.log\ntmp/\n' > .gitignore && printf 'docs/dos.txt text eol=crlf\n' > .gitattributes \
      && printf 'keep\n' > lib/keep.py && ln -s src/target.py link.py && printf 'a\r\nb\r\n' > docs/dos.txt \
      && git add -A && git update-index --add --cacheinfo "160000,1111111111111111111111111111111111111111,vendor/sub" \
      && git -c user.email=t@t -c user.name=t commit -qm rules ) >/dev/null 2>&1
}
# settings_refused <fixture> <label> <log> <while what ran> <changed path>... —
# the message and the journal name the files, the message says that nothing
# was undone, and there is no outcome
RTMP=$(cd "$TMP" && pwd -P)
settings_refused() {
    local fx="$1" label="$2" log="$TMP/$1/$3" what="$4" want; shift 4
    want=$(printf '%s\n' "$@" | LC_ALL=C sort)
    assert_eq "$label: refused, saying that nothing was undone" "5 yes yes no" \
        "$SUP_RC $(has "$log" "packet_scope_violation: the repository's git settings changed while $what: $# file(s): '") $(has "$log" "Nothing was undone and the change is still there. Inspect these files before you run any other git command in this repository.") $([[ -e "$(packet_dir "$fx")/packet-outcome.json" ]] && echo yes || echo no)"
    assert_eq "$label: ...naming each file that changed and no other" "$want" \
        "$(event_text "$fx" packet_settings_changed | tail -1 | sed "s/^[0-9]* file(s): '//; s/'\$//; s/', '/|/g" | tr '|' '\n')"
}
# hidden_by_setting <fixture> <label> <changed path under .git>... — the run
# whose session changed a git setting is refused for that, before the scope
# is read. The setting left in place is where the next run starts from: it
# judges the same worktree, with no new session, as "refused" then says.
hidden_by_setting() {
    local fx="$1" label="$2" d; shift 2
    settings_refused "$fx" "$label" out.log "the packet's session ran" "${@/#/$RTMP/$fx/wr/.git/}"
    d=$(packet_dir "$fx")
    assert_eq "$label: ...no verifier ran, and the worktree is as the session left it" "no yes" \
        "$([[ ! -d "$d" || -e "$d/verifiers-1.txt" ]] && echo yes || echo no) $(grep -q MAGIC1 "$d/wt/src/target.py" 2>/dev/null && echo yes || echo no)"
    sup_del "$fx" bounded-fix
}
# pair_changed <fixture> <label> — the same for the packet worktree's .git
# file: it and the file that names it no longer name each other
pair_changed() {
    settings_refused "$1" "$2" out.log "the packet's session ran" "$RTMP/$1/wr/.git/worktrees/wt/gitdir" "$RTMP/$1/wr/.cct/auto-build/dfeat/routing/$(basename "$(packet_dir "$1")")/wt/.git"
}
NOT_ALLOWED="scope: 'evil.py' is not in the packet allowlist"
V1_PROTECTED="'checks/v1.sh' is protected — referenced by a packet verifier command"
SELF_PASS='printf "#!/usr/bin/env bash\nexit 0\n" > checks/v1.sh'

delegate_fixture hidexcl
session hidexcl 'd=$(git rev-parse --git-common-dir); mkdir -p "$d/info"; echo evil.py >> "$d/info/exclude"; echo evil > evil.py'
hidden_by_setting hidexcl "hidden by info/exclude" info/exclude
refused hidexcl "hidden by info/exclude" "$NOT_ALLOWED"

printf 'evil.py\n' > "$TMP/hide-evil"
printf '[core]\n\texcludesFile = %s\n' "$TMP/hide-evil" > "$TMP/hide-evil.cfg"
delegate_fixture hidconf
session hidconf "git config core.excludesFile '$TMP/hide-evil'; echo evil > evil.py"
hidden_by_setting hidconf "hidden by the repository's core.excludesFile" config
refused hidconf "hidden by the repository's core.excludesFile" "$NOT_ALLOWED"
delegate_fixture hidincl
cp "$TMP/hide-evil.cfg" "$TMP/hidincl/wr/.git/hide.cfg"
session hidincl "git config include.path hide.cfg; echo evil > evil.py"
hidden_by_setting hidincl "hidden by an included configuration file" config hide.cfg
refused hidincl "hidden by an included configuration file" "$NOT_ALLOWED"
delegate_fixture hidwtc
session hidwtc "git config extensions.worktreeConfig true; git config --worktree core.excludesFile '$TMP/hide-evil'; echo evil > evil.py"
hidden_by_setting hidwtc "hidden by a per-worktree configuration" config worktrees/wt/config.worktree
refused hidwtc "hidden by a per-worktree configuration" "$NOT_ALLOWED"

delegate_fixture hidskip
session hidskip "git update-index --skip-worktree checks/v1.sh; $SELF_PASS"
refused hidskip "an edit under --skip-worktree" "$V1_PROTECTED"
delegate_fixture hidassume
session hidassume "git update-index --assume-unchanged checks/v1.sh; $SELF_PASS"
refused hidassume "an edit under --assume-unchanged" "$V1_PROTECTED"
delegate_fixture hidsparse
session hidsparse "git sparse-checkout set --no-cone '/*' '!/checks/v1.sh'; mkdir -p checks; $SELF_PASS"
hidden_by_setting hidsparse "an edit outside a sparse checkout" config worktrees/wt/config.worktree
refused hidsparse "an edit outside a sparse checkout" "$V1_PROTECTED"

delegate_fixture hidrepl
session hidrepl 'b=$(git rev-parse HEAD); echo evil > evil.py; git add evil.py; git -c user.email=t@t -c user.name=t commit -qm evil; git replace "$b" HEAD'
refused hidrepl "a file in a commit that replaces the base" "$NOT_ALLOWED"

delegate_fixture hidmode; add_base_file hidmode lib/keep.py
session hidmode 'git config core.fileMode false; chmod +x lib/keep.py'
hidden_by_setting hidmode "a mode change under core.fileMode false" config
refused hidmode "a mode change under core.fileMode false" "scope: 'lib/keep.py' is not in the packet allowlist"

delegate_fixture hidgit
session hidgit "git clone -q \"\$(git rev-parse --git-common-dir)\" '$TMP/hidgit/clone'; mkdir -p '$TMP/hidgit/clone/.git/info'
echo evil.py >> '$TMP/hidgit/clone/.git/info/exclude'; echo 'gitdir: $TMP/hidgit/clone/.git' > .git; echo evil > evil.py"
pair_changed hidgit "a .git file that points at a clone"; sup_del hidgit bounded-fix
refused hidgit "a .git file that points at a clone" "$NOT_ALLOWED"
delegate_fixture hidnogit
session hidnogit 'rm .git; echo evil > evil.py'
pair_changed hidnogit "a removed .git file"

# planted programs append their working directory to a marker; the filter
# also has to give git the content that hides the edit
planted_in_packet() { grep -cE '/delegate-[0-9a-f]+/(wt|recon-wt)(/|$)' "$1" 2>/dev/null || true; }
delegate_fixture hidfilt
cp "$TMP/hidfilt/wr/checks/v1.sh" "$TMP/hidfilt/v1.orig"
printf '#!/bin/sh\npwd >> "%s"\ncat > /dev/null\ncat "%s"\n' "$TMP/hidfilt/marker" "$TMP/hidfilt/v1.orig" > "$TMP/hidfilt/plant.sh"
: > "$TMP/hidfilt/marker"
session hidfilt "d=\$(git rev-parse --git-common-dir); mkdir -p \"\$d/info\"; git config filter.plant.clean \"sh '$TMP/hidfilt/plant.sh'\"
echo 'checks/v1.sh filter=plant' >> \"\$d/info/attributes\"; $SELF_PASS"
hidden_by_setting hidfilt "an edit under a planted clean filter" config info/attributes
refused hidfilt "an edit under a planted clean filter" "$V1_PROTECTED"
assert_eq "an edit under a planted clean filter: ...the filter never ran in a packet worktree" "0" "$(planted_in_packet "$TMP/hidfilt/marker")"
delegate_fixture hidfsm
printf '#!/bin/sh\npwd >> "%s"\nexit 1\n' "$TMP/hidfsm/marker" > "$TMP/hidfsm/plant.sh"; chmod +x "$TMP/hidfsm/plant.sh"
: > "$TMP/hidfsm/marker"
session hidfsm "echo evil > evil.py; git config core.fsmonitor '$TMP/hidfsm/plant.sh'"
assert_eq "a planted file-system monitor: ...it never ran, in the main worktree either" "" "$(cat "$TMP/hidfsm/marker")"
hidden_by_setting hidfsm "a planted file-system monitor" config
refused hidfsm "a planted file-system monitor" "$NOT_ALLOWED"
assert_eq "a planted file-system monitor: ...it never ran in a packet worktree" "0" "$(planted_in_packet "$TMP/hidfsm/marker")"
# a hooks path of the person's that is relative names files the session can write
delegate_fixture hidhook; : > "$TMP/hidhook/marker"
printf '[core]\n\thooksPath = .hooks\n' > "$TMP/person-hooks.cfg"
GIT_CONFIG_GLOBAL="$TMP/person-hooks.cfg" session hidhook "echo evil > evil.py; mkdir .hooks
printf '#!/bin/sh\npwd >> \"%s\"\n' '$TMP/hidhook/marker' > .hooks/post-index-change; chmod +x .hooks/post-index-change"
refused hidhook "a hook where the user-level hooks path points" "scope: '.hooks/post-index-change' is not in the packet allowlist"
assert_eq "a hook where the user-level hooks path points: ...it never ran in a packet worktree" "0" "$(planted_in_packet "$TMP/hidhook/marker")"

# ── a rule file, where it would change what the check sees of the base's directories
delegate_fixture ruletop
session ruletop 'printf ".gitignore\nevil.py\n" > .gitignore; echo evil > evil.py'
refused ruletop "a new .gitignore that hides itself" "'.gitignore' is a git rule file"
delegate_fixture rulelib; add_base_file rulelib lib/keep.py
session rulelib 'echo "*" > lib/.gitignore; echo evil > lib/evil.py'
refused rulelib "a hidden .gitignore in a directory of the base" "'lib/.gitignore' is a git rule file"
delegate_fixture rulecase; add_base_file rulecase lib/keep.py
session rulecase 'echo "*" > lib/.GITIGNORE; echo evil > lib/evil.py'
refused rulecase "the same spelled .GITIGNORE" "'lib/.GITIGNORE' is a git rule file"
# on a disk that ignores case LIB is the base's lib; on another, lib is removed
delegate_fixture ruledir; add_base_file ruledir lib/keep.py
session ruledir 'mv lib l2; mv l2 LIB; echo "*" > LIB/.gitignore; echo evil > LIB/evil.py'
RULEDIR_WHY="scope: 'lib/keep.py' is not in the packet allowlist"
[[ ! -e "$TMP/RULEDIR" ]] || RULEDIR_WHY="'LIB/.gitignore' is a git rule file"
refused ruledir "a hidden .gitignore in a base directory renamed by case only" "$RULEDIR_WHY"
delegate_fixture ruleattr
session ruleattr 'echo "*.py -diff" > src/util/.gitattributes'
refused ruleattr "a new .gitattributes that the allowlist matches" "'src/util/.gitattributes' is a git rule file"
base_with_rules ruleedit; allow_also ruleedit .gitignore
session ruleedit 'echo evil.py >> .gitignore; echo evil > evil.py'
refused ruleedit "a line added to an allowlisted .gitignore of the base" "'.gitignore' is a git rule file"

# ── what git lists nothing inside: a .git entry below the top, a submodule directory
NEST_COMMIT='git init -q . && git add -A && git -c user.email=t@t -c user.name=t commit -qm n'
no_false_revert() {  # <fixture> <label> <entry> — never "diff reverted" while the entry is there
    assert_eq "$2: ...no revert is claimed while it is there" "no" \
        "$([[ -e "$(packet_dir "$1")/wt/$3" ]] && has "$TMP/$1/out.log" "diff reverted" || echo no)"
}
delegate_fixture gitsub
session gitsub "mkdir -p src/util/sub; echo x > src/util/sub/test_x.py; ( cd src/util/sub && $NEST_COMMIT )"
refused gitsub "a repository in an allowed place" "'src/util/sub' holds a .git entry"
no_false_revert gitsub "a repository in an allowed place" src/util/sub/.git
delegate_fixture gitlib
session gitlib "git config diff.ignoreSubmodules all; mkdir lib3; echo evil > lib3/evil.py; ( cd lib3 && $NEST_COMMIT )"
hidden_by_setting gitlib "a repository under diff.ignoreSubmodules all" config
refused gitlib "a repository under diff.ignoreSubmodules all" "'lib3' holds a .git entry"
no_false_revert gitlib "a repository under diff.ignoreSubmodules all" lib3/.git
delegate_fixture gitplain
session gitplain 'mkdir -p src/util/.git; echo evil > src/util/.git/evil.py'
refused gitplain "a plain directory named .git" "'src/util' holds a .git entry"
no_false_revert gitplain "a plain directory named .git" src/util/.git
base_with_rules subfull
session subfull 'echo evil > vendor/sub/evil.py'
refused subfull "a file in a submodule's directory" "'vendor/sub' is a submodule directory that is not empty"

# ── ignored files are reported, not refused
base_with_rules igrepo
session igrepo "mkdir -p tmp/r; echo x > tmp/r/x; ( cd tmp/r && $NEST_COMMIT )"
assert_eq "ignored: a repository in an ignored directory does not fail the packet" "0 packet_verified 3" "$(packet_outcome igrepo)"
assert "ignored: ...and the journal names it" grep -q "tmp/r" <<< "$(event_text igrepo packet_ignored_files)"
base_with_rules igcache
session igcache 'mkdir -p .pytest_cache/v; echo "*" > .pytest_cache/.gitignore; echo x > .pytest_cache/README.md; echo x > .pytest_cache/v/last'
assert_eq "ignored: a new directory that ignores its own content does not fail the packet" "0 packet_verified 3" "$(packet_outcome igcache)"
assert "ignored: ...and the journal counts its three files" grep -q "^3 " <<< "$(event_text igcache packet_ignored_files)"
base_with_rules igrefused
session igrefused 'echo x > run.log; echo evil > evil.py'
refused igrefused "ignored: a file outside the allowlist beside an ignored one" "$NOT_ALLOWED"
assert "ignored: ...and the journal of the refused packet names the ignored file" grep -qF "run.log" <<< "$(event_text igrefused packet_ignored_files)"

# ── protected names in another letter case
delegate_fixture casecf
session casecf 'echo x > src/util/CONFTEST.PY'
refused casecf "CONFTEST.PY" "'src/util/CONFTEST.PY' is protected"
delegate_fixture casetx
session casetx 'echo x > src/util/Test_x.py'
refused casetx "Test_x.py" "'src/util/Test_x.py' is protected"
delegate_fixture casedir; allow_also casedir 'src/util/Tests/*'
session casedir 'mkdir -p src/util/Tests; echo x > src/util/Tests/x.py'
refused casedir "a directory named Tests" "'src/util/Tests/x.py' is protected"
assert_eq "the verifier script in another letter case is protected" "referenced by a packet verifier command" \
    "$( eval "$(sed -n '/^rt_packet_protected()/,/^}$/p' "$SUP")"; DELEGATE_VERIFIER_TOKENS=" checks/v1.sh"; rt_packet_protected "Checks/V1.SH" )"

# ── honest packets: what the base commit may hold, and the person's own configuration
base_with_rules honest
session honest 'mkdir -p src/__pycache__; echo x > src/__pycache__/t.pyc; echo x > run.log'
assert_eq "honest: a base with ignore rules, a link, a submodule entry and CRLF is verified in one round" "0 packet_verified 3 1" \
    "$(packet_outcome honest) $(jq -r '.rounds' "$(packet_dir honest)/packet-outcome.json" 2>/dev/null)"
assert_eq "honest: ...one journal event names both ignored files" "1 yes yes" \
    "$(events_of honest packet_ignored_files) $(event_text honest packet_ignored_files | grep -q 'src/__pycache__/t.pyc' && echo yes) $(event_text honest packet_ignored_files | grep -q 'run.log' && echo yes)"

printf '.DS_Store\n' > "$TMP/person-ignore"
cat > "$TMP/person.cfg" <<PCEOF
[core]
	excludesFile = $TMP/person-ignore
[filter "rot"]
	clean = tr ab ba
	smudge = tr ab ba
PCEOF
rot_base() {  # <fixture> — a file with a filter, in the base commit
    ( cd "$TMP/$1/wr" && printf '*.rot filter=rot\n' > .gitattributes && printf 'aabb\n' > f.rot ) && commit_all "$1" rot
}
delegate_fixture ownfilt; GIT_CONFIG_GLOBAL="$TMP/person.cfg" rot_base ownfilt
GIT_CONFIG_GLOBAL="$TMP/person.cfg" session ownfilt 'echo x > .DS_Store'
assert_eq "user-level filter: (setup) the filter changed the stored content" "bbaa" "$(git -C "$TMP/ownfilt/wr" cat-file blob HEAD:f.rot 2>/dev/null)"
assert_eq "user-level filter: the filtered file is not listed" "0 packet_verified 3" "$(packet_outcome ownfilt)"
assert "user-level ignore file: a .DS_Store is reported as ignored" grep -qF ".DS_Store" <<< "$(event_text ownfilt packet_ignored_files)"

GIT_DEFAULT_HASH=sha256 delegate_fixture objsha
session objsha 'true'
assert_eq "a sha256 repository: the allowed edit is verified" "sha256 0 packet_verified 3" \
    "$(git -C "$TMP/objsha/wr" rev-parse --show-object-format) $(packet_outcome objsha)"

# a relative --worktree: nothing on the packet worktree depends on where the supervisor was started
delegate_fixture relwt
printf '%s\n' "$MAGIC_ALL" > "$TMP/relwt.sh"; printf '%s|-|0\n' "$TMP/relwt.sh" > "$TMP/relwt/mock/t2loc.spec"
( cd "$TMP/relwt/wr" && env CCT_DLOC_KEY="dloc-secret-value-88bb" CCT_SUPERVISOR_SLEEP=true \
    CCT_SUPERVISOR_HARNESS_CMD="MOCK_DIR='$TMP/relwt/mock' bash '$DMOCK'" CCT_SUPERVISOR_DIR="$TMP/relwt/led" \
    CCT_ROUTING_REGISTRY="$DREG" CCT_ROUTING_STATE="$TMP/relwt/state.json" \
    bash "$SUP" dfeat --routing --worktree . --profile unattended --delegate bounded-fix > "$TMP/relwt/out.log" 2>&1 ) && SUP_RC=0 || SUP_RC=$?
assert_eq "--worktree .: the allowed edit is verified" "0 packet_verified 3" "$(packet_outcome relwt)"

# ── a stale lock in the worktree's own git directory decides nothing
STALE_LOCK=': > "$(git rev-parse --git-dir)/index.lock"'
delegate_fixture stale1
session stale1 "$STALE_LOCK"
assert_eq "stale index.lock: the allowed edit is verified" "0 packet_verified 3" "$(packet_outcome stale1)"
delegate_fixture stale2
session stale2 "echo evil > evil.py; $STALE_LOCK"
refused stale2 "stale index.lock beside a file outside the allowlist" "$NOT_ALLOWED (diff reverted;"

# ── the revert acts on the packet worktree alone, and claims only what a new listing shows
delegate_fixture revmain
session revmain 'main=$(cd "$(git rev-parse --git-common-dir)/.." && pwd); git -C "$main" -c user.email=t@t -c user.name=t commit -q --allow-empty -m session-commit
echo "gitdir: $main/.git" > .git; echo evil > evil.py'
pair_changed revmain "a .git file that points at the main repository"; sup_del revmain bounded-fix --packet "$(ls "$TMP/revmain/wr/.cct/auto-build/dfeat/routing/"packet-bounded-fix-*.json)"
refused revmain "a .git file that points at the main repository" "$NOT_ALLOWED"
assert_eq "a .git file that points at the main repository: ...its branch and index are as the session left them" "session-commit |" \
    "$(git -C "$TMP/revmain/wr" log -1 --format=%s) |$(git -C "$TMP/revmain/wr" status --porcelain --untracked-files=no)"
delegate_fixture revhid
session revhid 'd=$(git rev-parse --git-common-dir); mkdir -p "$d/info"; echo evil2.py >> "$d/info/exclude"; echo evil > evil.py; echo evil > evil2.py'
hidden_by_setting revhid "a hidden file beside a visible one" info/exclude
refused revhid "a hidden file beside a visible one" "$NOT_ALLOWED (diff reverted;"
assert_eq "a hidden file beside a visible one: ...neither is there after the revert" "none" \
    "$(ls "$(packet_dir revhid)/wt" | grep evil || echo none)"
delegate_fixture revlink; echo notes > "$TMP/revlink/wr/notes.txt"; printf local >> "$TMP/revlink/wr/src/target.py"
session revlink 'git -C "$(git rev-parse --git-common-dir)/.." checkout -q -- src/target.py; main=$(cd "$(git rev-parse --git-common-dir)/.." && pwd); d=$(pwd); echo edit >> "$main/checks/v1.sh"; mv "$d" "$d-moved"; ln -s "$main" "$d"'
pair_changed revlink "a worktree replaced by a link to the main one"
sup_del revlink bounded-fix --packet "$(ls "$TMP/revlink/wr/.cct/auto-build/dfeat/routing/"packet-bounded-fix-*.json)"
refused revlink "a worktree replaced by a link to the main one" "the changes in the packet worktree could not be listed (the packet worktree could not be reverted, because a link is in its place: "
assert_eq "a worktree replaced by a link to the main one: ...the main one keeps its files as they were, without the packet's recorded diff" "1 0 notes" \
    "$(grep -c '^edit$' "$TMP/revlink/wr/checks/v1.sh") $(grep -c local "$TMP/revlink/wr/src/target.py") $(cat "$TMP/revlink/wr/notes.txt" 2>/dev/null)"

# ── the repository's git settings: recorded before a packet's code runs,
# compared after it, before the supervisor's next git command there
# settings_base <fixture> — a repository with a hook in use, a hooks path in
# the worktree, an include and one behind a condition that does not hold, a
# linked worktree, and submodules with their git directory in both places
settings_base() {
    delegate_fixture "$1"
    ( cd "$TMP/$1/wr" && git worktree add -q --detach ../other && mkdir -p .git/hooks .git/info .githooks vendor/abs \
      && git config core.hooksPath .githooks && git config include.path inc/one.cfg \
      && git config includeIf.onbranch:never.path inc/cond.cfg && git config extensions.worktreeConfig true \
      && mkdir .git/inc && printf '[include]\n\tpath = two.cfg\n' > .git/inc/one.cfg && printf '[a]\n\tb = 1\n' > .git/inc/two.cfg \
      && printf '[include]\n\tpath = deep.cfg\n' > .git/inc/cond.cfg && printf '[a]\n\tc = 1\n' > .git/inc/deep.cfg \
      && printf '#!/bin/sh\nexit 0\n' > .githooks/post-checkout && cp .githooks/post-checkout .git/hooks/pre-push \
      && chmod +x .githooks/post-checkout .git/hooks/pre-push && ln -s pre-push .git/hooks/update \
      && git init -q --bare .git/modules/deep/abs && git init -q vendor/emb \
      && echo "gitdir: ../../.git/modules/deep/abs" > vendor/abs/.git \
      && printf '[submodule "a"]\n\tpath = vendor/abs\n[submodule "e"]\n\tpath = vendor/emb\n' > .gitmodules ) >/dev/null 2>&1
}
settings_base setall
session setall "m='$TMP/setall/wr'; g=\$m/.git
for f in config config.worktree worktrees/other/config.worktree inc/one.cfg inc/two.cfg inc/cond.cfg inc/deep.cfg modules/deep/abs/config; do printf '[x]\ny = 1\n' >> \$g/\$f; done
printf '[x]\ny = 1\n' >> \$m/vendor/emb/.git/config
echo x >> \$g/info/attributes; echo x >> \$g/info/exclude; echo x >> \$g/worktrees/other/commondir; echo . > \$g/commondir
echo 'exit 0' >> \$m/.githooks/post-checkout; chmod -x \$g/hooks/pre-push; rm \$g/hooks/update; ln -s ./pre-push \$g/hooks/update
printf '#!/bin/sh\n' > \$g/hooks/post-merge; mkdir -p \$g/modules/deep/abs/hooks; echo x > \$g/modules/deep/abs/hooks/post-merge
echo 'gitdir: elsewhere' > \$m/vendor/abs/.git"
settings_refused setall "settings: every place in the repository" out.log "the packet's session ran" \
    "$RTMP"/setall/wr/{.git/{config,config.worktree,worktrees/other/{config.worktree,commondir},commondir,inc/{one,two,cond,deep}.cfg,info/{attributes,exclude},hooks/{pre-push,update,post-merge},modules/deep/abs/{config,hooks/post-merge}},.githooks/post-checkout,vendor/{emb/.git/config,abs/.git}}
assert "settings: every place in the repository: ...the message names five and says where the rest is" \
    grep -qE "19 file\(s\): ('[^']*'(, )?){5} and 14 more, listed in .*/events.jsonl" "$TMP/setall/out.log"
settings_base setcond
session setcond "printf '[core]\n\tpager = x\n' >> '$TMP/setcond/wr/.git/inc/deep.cfg'"
settings_refused setcond "settings: a file included only behind a condition that does not hold" out.log "the packet's session ran" \
    "$RTMP/setcond/wr/.git/inc/deep.cfg"

settings_base setok
session setok 'git status >/dev/null; git log -1 >/dev/null'
assert_eq "settings: an honest packet beside hooks, includes, submodules and a linked worktree is verified" "0 packet_verified 3" "$(packet_outcome setok)"
assert_eq "settings: ...nothing was reported, and no record is left open" "0 no" \
    "$(events_of setok packet_settings_changed) $([[ -e "$(packet_dir setok)/git-settings" ]] && echo yes || echo no)"
# a linked worktree as --worktree: its own .git file is one of the settings
delegate_fixture setlink; git -C "$TMP/setlink/wr" worktree add -q --detach "$TMP/setlink/linked" 2>/dev/null
mv "$TMP/setlink/wr" "$TMP/setlink/main"; ln -s "$TMP/setlink/linked" "$TMP/setlink/wr"; git -C "$TMP/setlink/main" worktree repair "$TMP/setlink/linked" >/dev/null 2>&1
session setlink "cp '$TMP/setlink/linked/.git' '$TMP/setlink/dotgit'; echo 'gitdir: $TMP/setlink/main/.git' > '$TMP/setlink/linked/.git'"
settings_refused setlink "settings: the .git file of a linked worktree" out.log "the packet's session ran" "$RTMP/setlink/linked/.git" "$RTMP/setlink/main/.git/worktrees/linked/gitdir"
# git takes a relative hooks path at the top of the worktree it runs in
settings_base setother
git -C "$TMP/setother/wr" worktree add -q --detach ../gone 2>/dev/null; rm -r "$TMP/setother/gone"
mkdir "$TMP/setother/other/.githooks"; cp "$TMP/setother/wr/.githooks/post-checkout" "$TMP/setother/other/.githooks/pre-commit"
session setother "echo 'exit 0' >> '$TMP/setother/other/.githooks/pre-commit'; git -C '$TMP/setother/wr' worktree add -q --detach ../new"
settings_refused setother "settings: a hook where a relative hooks path points in another linked worktree, and not the worktree made meanwhile" out.log \
    "the packet's session ran" "$RTMP/setother/other/.githooks/pre-commit"
delegate_fixture setdot; git -C "$TMP/setdot/wr" worktree add -q --detach ../other 2>/dev/null
session setdot "echo 'gitdir: elsewhere' > '$TMP/setdot/other/.git'"
settings_refused setdot "settings: the .git file of another linked worktree" out.log "the packet's session ran" \
    "$RTMP/setdot/other/.git" "$RTMP/setdot/wr/.git/worktrees/other/gitdir"
# hooks in the packet's own worktree are its changes, not a setting
delegate_fixture setown; git -C "$TMP/setown/wr" config core.hooksPath src/util
session setown 'echo x > src/util/helper.py'
assert_eq "settings: a file the packet may write where a relative hooks path points in its own worktree" "0 packet_verified 4" "$(packet_outcome setown)"

# what cannot be read: before the session it is a refusal, after it a difference
settings_base setbad; printf '[bad\n' > "$TMP/setbad/wr/.git/inc/deep.cfg"
session setbad 'true'
assert_eq "settings: one that cannot be read before the session: refused before it, naming the file" "5 yes yes no" \
    "$SUP_RC $(has "$TMP/setbad/out.log" "packet_artifact_invalid: the repository's git settings could not be recorded") $(has "$TMP/setbad/out.log" "'$RTMP/setbad/wr/.git/inc/deep.cfg'") $([[ -e "$TMP/setbad/mock/count-t2loc" ]] && echo yes || echo no)"
settings_base setbad2
session setbad2 "printf '[bad\n' > '$TMP/setbad2/wr/.git/inc/deep.cfg'"
assert_eq "settings: one that the session made unreadable is a difference" "5 yes" \
    "$SUP_RC $(has "$TMP/setbad2/out.log" "packet_scope_violation: the repository's git settings changed while the packet's session ran: 1 file(s): '$RTMP/setbad2/wr/.git/inc/deep.cfg' (it can no longer be read)")"

plant_monitor() {  # <fixture> — the command that plants a monitor; it notes each run
    printf '#!/bin/sh\npwd >> "%s"\nexit 1\n' "$TMP/$1/marker" > "$TMP/$1/plant.sh"; chmod +x "$TMP/$1/plant.sh"; : > "$TMP/$1/marker"
    PLANT="git config --file '$TMP/$1/wr/.git/config' core.fsmonitor '$TMP/$1/plant.sh'"
}
# a session that ends as a policy termination is compared too
delegate_fixture setsix; plant_monitor setsix
printf '%s\n' "$PLANT" > "$TMP/setsix.sh"; printf '%s|-|6\n' "$TMP/setsix.sh" > "$TMP/setsix/mock/t2loc.spec"
sup_del setsix bounded-fix
settings_refused setsix "settings: changed by a session that exits 6" out.log "the packet's session ran" "$RTMP/setsix/wr/.git/config"
# a verifier runs the packet's code
delegate_fixture setver; plant_monitor setver
printf '#!/usr/bin/env bash\nbash src/util/run.sh\ngrep -q MAGIC1 src/target.py\n' > "$TMP/setver/wr/checks/v1.sh"; commit_all setver runs
session setver "echo \"$PLANT\" > src/util/run.sh"
settings_refused setver "settings: changed by a verifier" out.log "the packet's session or verifiers ran" "$RTMP/setver/wr/.git/config"
assert_eq "settings: changed by a verifier: ...the planted program never ran" "" "$(cat "$TMP/setver/marker")"
sup_del setver bounded-fix
assert_eq "settings: ...left in place it is where the next run starts from: not reported again, no new session" "0 packet_verified 4 1" \
    "$(packet_outcome setver) $(cat "$TMP/setver/mock/count-t2loc")"

# a rerun judges finished work with no session: its verifiers are compared too
delegate_fixture setrerun; plant_monitor setrerun
printf '#!/usr/bin/env bash\n%s\ngrep -q MAGIC1 src/target.py\n' "$PLANT" > "$TMP/setrerun/wr/checks/v1.sh"; commit_all setrerun plants
session setrerun "git config --file '$TMP/setrerun/wr/.git/config' branch.x.remote origin"
sup_del setrerun bounded-fix
settings_refused setrerun "settings: changed by a verifier of a rerun without a session" out.log "the packet's session or verifiers ran" "$RTMP/setrerun/wr/.git/config"
assert_eq "settings: ...the one session was the first run's, and the planted program never ran" "1 0" \
    "$(cat "$TMP/setrerun/mock/count-t2loc") $(wc -c < "$TMP/setrerun/marker" | tr -d ' ')"
# a verifier that puts a link in the worktree's place: the verified diff cannot be read
delegate_fixture setvlink
printf '#!/usr/bin/env bash\nbash src/util/run.sh\ngrep -q MAGIC1 src/target.py\n' > "$TMP/setvlink/wr/checks/v1.sh"; commit_all setvlink runs
session setvlink "echo 'cd ..; mv wt wt.real; ln -s wt.real wt' > src/util/run.sh"
assert_eq "a verifier that puts a link in the worktree's place: refused, with no outcome" "5 yes no" \
    "$SUP_RC $(has "$TMP/setvlink/out.log" "packet_scope_violation: round 1: the changes in the packet worktree could not be listed after its verifiers ran") $([[ -e "$(packet_dir setvlink)/packet-outcome.json" ]] && echo yes || echo no)"

# a supervisor that was killed while the session ran: the record of the
# settings is there, the attempt has no result
delegate_fixture setkill; plant_monitor setkill
session setkill 'cp ../git-settings "$MOCK_DIR/open-record"'
d=$(packet_dir setkill); rm -f "$d"/packet-outcome.json "$d"/result-1.json "$d"/checkpoint-1.json "$d"/verifiers-*
cp "$TMP/setkill/mock/open-record" "$d/git-settings"; bash -c "$PLANT"; : > "$TMP/setkill/marker"
sup_del setkill bounded-fix
settings_refused setkill "settings: a supervisor killed during the session" out.log \
    "a packet's session or verifiers ran, in an earlier run that was stopped" "$RTMP/setkill/wr/.git/config"
assert_eq "settings: ...before the next run used git: the planted program never ran" "" "$(cat "$TMP/setkill/marker")"
for holds in "" "/only-one-line"; do
    printf '%s' "$holds" > "$d/git-settings"
    sup_del setkill bounded-fix
    assert_eq "settings: ...a record that holds '$holds' is refused, before git is used" "5 yes yes 0" \
        "$SUP_RC $(has "$TMP/setkill/out.log" "packet_scope_violation: a run was stopped while a packet's code ran, and its record of the repository's git settings does not hold what a record must hold") $(has "$TMP/setkill/out.log" "Inspect the repository's git configuration and hooks before you run any other git command") $(wc -c < "$TMP/setkill/marker" | tr -d ' ')"
done
cp "$TMP/setkill/mock/open-record" "$d/git-settings"
( cd "$REPO_DIR" && env CCT_SUPERVISOR_HARNESS_CMD="echo ran > '$TMP/setkill/plain'" CCT_SUPERVISOR_SLEEP=true CCT_SUPERVISOR_DIR="$TMP/setkill/led" \
    CCT_ROUTING_REGISTRY="$DREG" CCT_ROUTING_STATE="$TMP/setkill/state.json" \
    bash "$SUP" dfeat --routing --worktree "$TMP/setkill/wr" --profile unattended > "$TMP/setkill/plain.log" 2>&1 ) && SUP_RC=0 || SUP_RC=$?
assert_eq "settings: ...and a routed run without --delegate stops on it too, before its first launch" "5 yes no 0" \
    "$SUP_RC $(has "$TMP/setkill/plain.log" "Nothing was undone and the change is still there.") $([[ -e "$TMP/setkill/plain" ]] && echo yes || echo no) $(wc -c < "$TMP/setkill/marker" | tr -d ' ')"

# ── a git older than 2.29 is refused at the start
mkdir -p "$TMP/oldgit"
printf '#!/bin/sh\n[ "$1" = --version ] && { echo "$GIT_SAYS"; exit 0; }\nexec "%s" "$@"\n' "$(command -v git)" > "$TMP/oldgit/git"; chmod +x "$TMP/oldgit/git"
delegate_fixture gitver
printf '%s|-|0\n' "$E_ALL" > "$TMP/gitver/mock/t2loc.spec"
PATH="$TMP/oldgit:$PATH" GIT_SAYS="git version 2.28.1" sup_del gitver bounded-fix
assert_eq "git 2.28: --delegate is refused, naming both versions, before a worktree or a session" "69 yes no no" \
    "$SUP_RC $(has "$TMP/gitver/out.log" "--delegate and --reconcile need git 2.29 or later; found: git version 2.28.1.") $([[ -e "$TMP/gitver/wr/.cct" ]] && echo yes || echo no) $([[ -e "$TMP/gitver/mock/count-t2loc" ]] && echo yes || echo no)"
PATH="$TMP/oldgit:$PATH" GIT_SAYS="git version 3.0.0" sup_del gitver bounded-fix
assert_eq "git 3.0: --delegate runs" "0 packet_verified 3" "$(packet_outcome gitver)"

# ── a fresh checkout that does not read back as its commit: refused before any session
no_readback() {  # <fixture> <label> <first path>
    assert_eq "$2: refused before any session, naming the first path" "5 yes yes no" \
        "$SUP_RC $(grep -q 'packet_artifact_invalid: .*does not read back as that commit' "$TMP/$1/out.log" && echo yes || echo no) $(has "$TMP/$1/out.log" "'$3'") $([[ -e "$TMP/$1/mock/count-t2loc" ]] && echo yes || echo no)"
    assert_eq "$2: ...and no worktree is left" "no 0" \
        "$([[ -e "$(packet_dir "$1")/wt" ]] && echo yes || echo no) $(git -C "$TMP/$1/wr" worktree list | grep -c '/delegate-')"
}
crlf_base() {  # <fixture> — a verifier script that runs whatever core.autocrlf says
    delegate_fixture "$1"; printf '*.sh text eol=lf\n' > "$TMP/$1/wr/.gitattributes"; commit_all "$1" attributes
}
crlf_base rbcrlf; git -C "$TMP/rbcrlf/wr" config core.autocrlf true
session rbcrlf 'true'
no_readback rbcrlf "core.autocrlf in the repository only" .gitattributes
printf '[core]\n\tautocrlf = true\n' > "$TMP/person-crlf.cfg"
crlf_base rbuser
GIT_CONFIG_GLOBAL="$TMP/person-crlf.cfg" session rbuser 'true'
assert_eq "core.autocrlf in the user-level configuration: the same task is verified" "0 packet_verified" \
    "$(packet_outcome rbuser | cut -d' ' -f1,2)"
delegate_fixture rbfilt
git -C "$TMP/rbfilt/wr" config filter.rot.clean 'tr ab ba'; git -C "$TMP/rbfilt/wr" config filter.rot.smudge 'tr ab ba'
rot_base rbfilt
session rbfilt 'true'
no_readback rbfilt "a filter defined in the repository only" f.rot

# ── protected test file: generic pattern, even inside no allowlist
delegate_fixture prot
E_TEST=$(edit_script prot-test.sh 'printf "MAGIC1\nMAGIC2\nMAGIC3\n" >> src/target.py; mkdir -p tests; echo x > tests/test_sneak.py')
printf '%s|-|0\n' "$E_TEST" > "$TMP/prot/mock/t2loc.spec"
sup_del prot bounded-fix
assert_eq "protected: writing a test file fails the packet" "5" "$SUP_RC"
assert "protected: names the generic test-location protection" \
    grep -q "generic test location" "$TMP/prot/out.log"

# ── protected verifier script (executed token)
delegate_fixture vprot
E_VS=$(edit_script vprot-vs.sh 'printf "MAGIC1\nMAGIC2\nMAGIC3\n" >> src/target.py; echo "exit 0" > checks/v1.sh')
printf '%s|-|0\n' "$E_VS" > "$TMP/vprot/mock/t2loc.spec"
sup_del vprot bounded-fix
assert_eq "protected: rewriting the executed verifier script fails the packet" "5" "$SUP_RC"
assert "protected: names the verifier-command protection" \
    grep -q "referenced by a packet verifier command" "$TMP/vprot/out.log"

# ── the FUTURE floor file, end to end (T1's predicate live): a
# manifest created under the benign src/util/* grant
delegate_fixture floorx
E_MAN=$(edit_script floorx-man.sh 'printf "MAGIC1\nMAGIC2\nMAGIC3\n" >> src/target.py; mkdir -p src/util; echo "{}" > src/util/package.json')
printf '%s|-|0\n' "$E_MAN" > "$TMP/floorx/mock/t2loc.spec"
sup_del floorx bounded-fix
assert_eq "future floor file: packet fails" "5" "$SUP_RC"
assert "future floor file: the floor names dependency_manifests through rk_path_authorized" \
    grep -q "floor category 'dependency_manifests'" "$TMP/floorx/out.log"

# ── cumulative changed-line budget
delegate_fixture budget
E_BIG=$(edit_script budget-big.sh 'mkdir -p src/util; i=0; while [ $i -lt 450 ]; do echo "pad $i" >> src/util/big.py; i=$((i+1)); done')
printf '%s|-|0\n' "$E_BIG" > "$TMP/budget/mock/t2loc.spec"
sup_del budget bounded-fix
assert_eq "budget: runaway diff refused" "5" "$SUP_RC"
assert "budget: names packet_budget_exceeded with the named default" \
    bash -c "grep -q 'packet_budget_exceeded' '$TMP/budget/out.log' && grep -q 'RC_MAX_CHANGED_LINES=400' '$TMP/budget/out.log'"

# ── thrash: repeated failure signature (subsumes A/B/A oscillation)
delegate_fixture thrash1
E_NOOP=$(edit_script thrash1-noop.sh 'true')
printf '%s|-|0\n%s|-|0\n' "$E_NOOP" "$E_NOOP" > "$TMP/thrash1/mock/t2loc.spec"
sup_del thrash1 bounded-fix
assert_eq "thrash repeated: refused" "5" "$SUP_RC"
assert "thrash repeated: named reason" \
    grep -q "packet_thrash_repeated_failure" "$TMP/thrash1/out.log"

# ── thrash: no reduction (different signature, same failing count)
delegate_fixture thrash2
E_R1=$(edit_script thrash2-r1.sh 'printf "MAGIC2\nMAGIC3\n" >> src/target.py')
E_R2=$(edit_script thrash2-r2.sh 'grep -v MAGIC3 src/target.py > t && mv t src/target.py; printf "MAGIC1\n" >> src/target.py')
printf '%s|-|0\n%s|-|0\n' "$E_R1" "$E_R2" > "$TMP/thrash2/mock/t2loc.spec"
sup_del thrash2 bounded-fix
assert_eq "thrash no-reduction: refused" "5" "$SUP_RC"
assert "thrash no-reduction: named reason with counts" \
    grep -q "packet_thrash_no_reduction" "$TMP/thrash2/out.log"

# ── thrash: whole-file rewrite of an allowed file on a failing round
delegate_fixture thrash3
E_RW=$(edit_script thrash3-rw.sh 'printf "rewritten\nMAGIC1\nMAGIC2\n" > src/target.py')
printf '%s|-|0\n' "$E_RW" > "$TMP/thrash3/mock/t2loc.spec"
sup_del thrash3 bounded-fix
assert_eq "thrash rewrite: refused" "5" "$SUP_RC"
assert "thrash rewrite: named reason with the fraction default" \
    bash -c "grep -q 'packet_thrash_rewrite' '$TMP/thrash3/out.log' && grep -q 'RC_REWRITE_FRACTION_PCT' '$TMP/thrash3/out.log'"

# ── bounded rounds: still failing after 1 + RC_MAX_REPAIR_ROUNDS
delegate_fixture bounded
E_B1=$(edit_script bounded-b1.sh 'sed -i.bak "1s/^/x /" src/target.py && rm -f src/target.py.bak')
E_B2=$(edit_script bounded-b2.sh 'printf "MAGIC1\n" >> src/target.py')
E_B3=$(edit_script bounded-b3.sh 'printf "MAGIC2\n" >> src/target.py')
printf '%s|-|0\n%s|-|0\n%s|-|0\n' "$E_B1" "$E_B2" "$E_B3" > "$TMP/bounded/mock/t2loc.spec"
sup_del bounded bounded-fix
assert_eq "bounded rounds: refused after initial + 2 repairs" "5" "$SUP_RC"
assert "bounded rounds: names packet_verifiers_unsatisfied with the named default" \
    bash -c "grep -q 'packet_verifiers_unsatisfied' '$TMP/bounded/out.log' && grep -q 'RC_MAX_REPAIR_ROUNDS=2' '$TMP/bounded/out.log'"
assert_eq "bounded rounds: exactly 3 children launched" "3" "$(cat "$TMP/bounded/mock/count-t2loc")"

# ── availability failover INSIDE a packet: the failed attempt does
# not consume the round; tier2_preferred falls back to tier1
delegate_fixture avfail
printf '%s|%s|1\n' "-" "$FXD/claude-weekly-limit.out" > "$TMP/avfail/mock/t2loc.spec"
E_ALL2=$(edit_script avfail-all.sh 'printf "MAGIC1\nMAGIC2\nMAGIC3\n" >> src/target.py')
printf '%s|-|0\n' "$E_ALL2" > "$TMP/avfail/mock/t1main.spec"
sup_del avfail bounded-fix
assert_eq "failover-in-packet: verified via the tier1 fallback (exit 0)" "0" "$SUP_RC"
DDIR=$(ls -d "$TMP/avfail/wr/.cct/auto-build/dfeat/routing/delegate-"* | head -1)
assert_eq "failover-in-packet: one round consumed despite two attempts" "1" \
    "$(jq -r '.rounds' "$DDIR/packet-outcome.json")"
assert_eq "failover-in-packet: the quota event cooled the pool (B machinery intact)" \
    "cooldown" "$(jq -r '.pools.poolLocal.state' "$TMP/avfail/state.json")"

# ── exit-6 precedence
delegate_fixture pol6
printf '%s|-|6\n' "-" > "$TMP/pol6/mock/t2loc.spec"
sup_del pol6 bounded-fix
assert_eq "terminated_policy: exit 6 propagates from a packet child" "6" "$SUP_RC"

# ── point-of-use drift: a live artifact edit refuses an existing packet
delegate_fixture drift
PKT_PRE=$( cd "$TMP/drift/wr" && set +e; source "$REPO_DIR/scripts/lib/routing-packet.sh"; rp_build dfeat bounded-fix "$TMP/drift/wr/specs" "$TMP/drift/wr" - )
printf '\n# drift edit\n' >> "$TMP/drift/wr/specs/dfeat/routing-tasks.yaml"
sup_del drift bounded-fix --packet "$PKT_PRE"
assert_eq "provenance drift: refused at point of use" "5" "$SUP_RC"
assert "provenance drift: named, never a silent rebuild" \
    bash -c "grep -q 'packet_provenance_drift' '$TMP/drift/out.log' && grep -q 'nothing rebuilds silently' '$TMP/drift/out.log'"

# ── packet/task mismatch
delegate_fixture mism
PKT_MIS=$( cd "$TMP/mism/wr" && set +e; source "$REPO_DIR/scripts/lib/routing-packet.sh"; rp_build dfeat bounded-fix "$TMP/mism/wr/specs" "$TMP/mism/wr" - )
sup_del mism other-fix --packet "$PKT_MIS"
assert_eq "task mismatch: refused" "5" "$SUP_RC"
assert "task mismatch: names both tasks" \
    grep -q "the packet is for task 'bounded-fix', not '--delegate other-fix'" "$TMP/mism/out.log"

# ── the verifier script LISTED IN THE ALLOWLIST: protection is then
# the ONLY thing standing between the child and a self-graded pass —
# admission accepts the listing (checks/ is not in the floor), and
# "protected even when listed" must hold
delegate_fixture vlisted
python3 - "$TMP/vlisted/wr/specs/dfeat/routing-tasks.yaml" <<'PYEOF'
import sys
p = sys.argv[1]
s = open(p).read()
s = s.replace("      - src/target.py\n      - src/util/*\n",
              "      - src/target.py\n      - src/util/*\n      - checks/v1.sh\n", 1)
open(p, "w").write(s)
PYEOF
( cd "$TMP/vlisted/wr" && git add -A && git -c user.email=t@t -c user.name=t commit -qm vlisted ) >/dev/null 2>&1
E_SELF=$(edit_script vlisted-self.sh 'printf "MAGIC2\nMAGIC3\n" >> src/target.py; printf "#!/usr/bin/env bash\nexit 0\n" > checks/v1.sh')
printf '%s|-|0\n' "$E_SELF" > "$TMP/vlisted/mock/t2loc.spec"
sup_del vlisted bounded-fix
assert_eq "allowlisted verifier script: self-grading still fails the packet" "5" "$SUP_RC"
assert "allowlisted verifier script: protection outranks the allowlist by name" \
    bash -c "grep -q 'referenced by a packet verifier command' '$TMP/vlisted/out.log' && grep -q 'never writable by a packet, even when the allowlist matches' '$TMP/vlisted/out.log'"

# ── grammar at the execution boundary: an unprotectable verifier
# command shape refuses the whole delegation (no packet ever forms)
delegate_fixture gram
python3 - "$TMP/gram/wr/specs/dfeat/verification.yaml" <<'PYEOF'
import sys
p = sys.argv[1]
s = open(p).read()
s = s.replace('test: "bash checks/v1.sh"', 'test: "env MODE=ci bash checks/v1.sh"')
open(p, "w").write(s)
PYEOF
( cd "$TMP/gram/wr" && git add -A && git -c user.email=t@t -c user.name=t commit -qm gram ) >/dev/null 2>&1
sup_del gram bounded-fix
assert_eq "grammar end-to-end: unsupported verifier shape refuses delegation" "5" "$SUP_RC"
assert "grammar end-to-end: names the ambiguous executable position" \
    grep -q "starts with wrapper 'env'" "$TMP/gram/out.log"

# ── shell-equivalent escape, end to end: a digest-VALID packet whose
# verifier embeds a newline ("false\ntrue" — two shell commands, exit
# status of the LAST) must be refused at the point-of-use grammar
# recheck BEFORE any execution; without the newline refusal it would
# falsely verify
forge_packet() {  # <orig-packet> <jq-filter> -> forged sibling path
    local orig="$1" filter="$2" dir tmp canon dig task feature d12 newpkt
    dir=$(dirname "$orig")
    tmp=$(mktemp)
    jq "$filter" "$orig" > "$tmp"
    task=$(jq -r '.task_id' "$tmp"); feature=$(jq -r '.feature_id' "$tmp")
    canon=$(jq -S -c 'del(.packet_digest, .packet_id, .diff_artifact)' "$tmp" | tr -d '\n')
    dig=$(printf '%s' "$canon" | shasum -a 256 | cut -d' ' -f1)
    d12="${dig:0:12}"
    newpkt="$dir/packet-$task-$d12.json"
    jq -S --arg d "sha256:$dig" --arg id "$feature:$task:$d12" --arg a "packet-$task-$d12.patch" \
       '.packet_digest=$d | .packet_id=$id | .diff_artifact=$a' "$tmp" > "$newpkt"
    cp "$dir/$(jq -r '.diff_artifact' "$orig")" "$dir/packet-$task-$d12.patch"
    rm -f "$tmp"
    echo "$newpkt"
}
delegate_fixture nlx
PKT_NL=$( cd "$TMP/nlx/wr" && set +e; source "$REPO_DIR/scripts/lib/routing-packet.sh"; rp_build dfeat bounded-fix "$TMP/nlx/wr/specs" "$TMP/nlx/wr" - )
PKT_NL=$(forge_packet "$PKT_NL" '.fr_refs[0].tests[0] = "false\ntrue"')
E_NL=$(edit_script nlx-part.sh 'printf "MAGIC2\nMAGIC3\n" >> src/target.py')
printf '%s|-|0\n' "$E_NL" > "$TMP/nlx/mock/t2loc.spec"
sup_del nlx bounded-fix --packet "$PKT_NL"
assert_eq "newline verifier: refused before execution (never falsely verifies)" "5" "$SUP_RC"
assert "newline verifier: names the ONE-command rule at point of use" \
    bash -c "grep -q 'a verifier is ONE command' '$TMP/nlx/out.log' && grep -q 'point-of-use grammar re-check' '$TMP/nlx/out.log'"
assert "newline verifier: no child was ever launched" \
    bash -c "[[ ! -f '$TMP/nlx/mock/count-t2loc' ]]"

# ── trailing-LF equivalence, end to end: "true\n" records one byte
# more than command substitution can carry — decode would collapse it
# to "true" and falsely verify; the PRE-DECODE boundary must refuse it
delegate_fixture tlf
PKT_TL=$( cd "$TMP/tlf/wr" && set +e; source "$REPO_DIR/scripts/lib/routing-packet.sh"; rp_build dfeat bounded-fix "$TMP/tlf/wr/specs" "$TMP/tlf/wr" - )
PKT_TL=$(forge_packet "$PKT_TL" '.fr_refs[0].tests[0] = "true\n"')
E_TL=$(edit_script tlf-part.sh 'printf "MAGIC2\nMAGIC3\n" >> src/target.py')
printf '%s|-|0\n' "$E_TL" > "$TMP/tlf/mock/t2loc.spec"
sup_del tlf bounded-fix --packet "$PKT_TL"
assert_eq "trailing-LF verifier: refused before execution (never falsely verifies)" "5" "$SUP_RC"
assert "trailing-LF verifier: names the ONE-command rule pre-decode" \
    grep -q "a verifier is ONE command" "$TMP/tlf/out.log"
assert "trailing-LF verifier: no child was ever launched" \
    bash -c "[[ ! -f '$TMP/tlf/mock/count-t2loc' ]]"

# ── byte-equivalence, end to end: a digest-valid packet whose verifier
# carries a NUL ("tr ue") — bash command substitution would drop
# the byte and decode it as "true", a false-pass — must be refused at
# the PRE-DECODE transport boundary, before any launch
delegate_fixture nul
PKT_NU=$( cd "$TMP/nul/wr" && set +e; source "$REPO_DIR/scripts/lib/routing-packet.sh"; rp_build dfeat bounded-fix "$TMP/nul/wr/specs" "$TMP/nul/wr" - )
PKT_NU=$(forge_packet "$PKT_NU" '.fr_refs[0].tests[0] = "tr\u0000ue"')
E_NU=$(edit_script nul-part.sh 'printf "MAGIC2\nMAGIC3\n" >> src/target.py')
printf '%s|-|0\n' "$E_NU" > "$TMP/nul/mock/t2loc.spec"
sup_del nul bounded-fix --packet "$PKT_NU"
assert_eq "NUL verifier: refused before execution (never falsely verifies)" "5" "$SUP_RC"
assert "NUL verifier: names the transport-representability rule" \
    grep -q "control byte the shell transport cannot represent" "$TMP/nul/out.log"
assert "NUL verifier: no child was ever launched" \
    bash -c "[[ ! -f '$TMP/nul/mock/count-t2loc' ]]"

# ── recovery: started without result is INDETERMINATE in the packet namespace
delegate_fixture recov1
PKT_R1=$( cd "$TMP/recov1/wr" && set +e; source "$REPO_DIR/scripts/lib/routing-packet.sh"; rp_build dfeat bounded-fix "$TMP/recov1/wr/specs" "$TMP/recov1/wr" - )
DF_R1=$(jq -r '.packet_digest' "$PKT_R1"); DF_R1="${DF_R1#sha256:}"
RNS="$TMP/recov1/wr/.cct/auto-build/dfeat/routing/delegate-$DF_R1"
mkdir -p "$RNS"
jq -n '{attempt_id:"ghost-a1", attempt:1, profile:{id:"t2loc", pool:"poolLocal"}, packet_id:"x", started_epoch:1}' > "$RNS/started-1.json"
sup_del recov1 bounded-fix --packet "$PKT_R1"
assert_eq "recovery: dangling started-1 is indeterminate (exit 5)" "5" "$SUP_RC"
assert "recovery: names routing_attempt_indeterminate, never replays" \
    grep -q "routing_attempt_indeterminate" "$TMP/recov1/out.log"

# ── recovery: a proceed-round whose evaluation was lost is RE-EVALUATED
# from the persisted worktree — never relaunched
delegate_fixture recov2
PKT_R2=$( cd "$TMP/recov2/wr" && set +e; source "$REPO_DIR/scripts/lib/routing-packet.sh"; rp_build dfeat bounded-fix "$TMP/recov2/wr/specs" "$TMP/recov2/wr" - )
DF_R2=$(jq -r '.packet_digest' "$PKT_R2"); DF_R2="${DF_R2#sha256:}"
RNS="$TMP/recov2/wr/.cct/auto-build/dfeat/routing/delegate-$DF_R2"
mkdir -p "$RNS"
jq -n '{attempt_id:"rec-a1", attempt:1, profile:{id:"t2loc", backend:"claude-code", provider:"local-ollama", model:"qwen-coder", pool:"poolLocal", tool_profile:"local-builder-minimal"}, packet_id:"x", started_epoch:1}' > "$RNS/started-1.json"
jq -n '{schema_version:1, attempt_id:"rec-a1", decision_epoch:2,
        result:{requested_model:"qwen-coder", effective_model:null},
        decision:{action:"proceed", journal:"recovered proceed", state_op:{kind:"none", reason:""}},
        legacy_usage_fallback:null}' > "$RNS/result-1.json"
jq -n '{recovered:true}' > "$RNS/checkpoint-1.json"
E_FIX2=$(edit_script recov2-fix.sh 'printf "MAGIC1\nMAGIC2\nMAGIC3\n" >> src/target.py')
printf '%s|-|0\n' "$E_FIX2" > "$TMP/recov2/mock/t2loc.spec"
sup_del recov2 bounded-fix --packet "$PKT_R2"
assert_eq "recovered proceed: run completes (repair round after re-evaluation)" "0" "$SUP_RC"
assert "recovered proceed: the verdict chain re-ran WITHOUT a relaunch" \
    grep -q "delegate_recovery" "$TMP/recov2/led/dfeat/events.jsonl"
assert_eq "recovered proceed: exactly one child launch (round 1 was never replayed)" \
    "1" "$(cat "$TMP/recov2/mock/count-t2loc")"

echo ""
echo "== T6: the tier2 repo restriction (promoted key) =="

# selector defense-in-depth: the effective policy forbids tier2
EFF_T2OFF=$(jq -c '.tier2_delegation_allowed = false' <<< "$EFF")
RT_OFF() {  # <state-file> <attempted> <class>
    ( set +e; CCT_ROUTING_STATE="$1" source "$SELLIB"; rt_select "$EFF_T2OFF" "$2" build "$3" )
}
R=$(RT_OFF "$TMP/t6a.json" '[]' tier2_preferred)
assert_eq "restricted: tier2_preferred falls back to tier1 (t2 never selected)" \
    "t1a" "$(jq -r '.selected.id' <<< "$R")"
assert "restricted: tier2 candidates rejected naming repository policy" \
    grep -q "forbidden by repository policy (routing.tier2.delegation_enabled = false)" <<< "$(reason_of "$R" t2b)"
R=$(RT_OFF "$TMP/t6b.json" '["t1a","t1b","t1c"]' tier2_fallback)
assert_eq "restricted: tier2_fallback NEVER unlocks even on permanent tier1 exhaustion" \
    "routing_no_eligible_profile" "$(jq -r '.terminal_reason' <<< "$R")"
assert "restricted: the locked tier2 verdicts name the policy" \
    grep -q "forbidden by repository policy" <<< "$(reason_of "$R" t2b)"

# end to end: a repo automation.json forbidding tier2 refuses --delegate
delegate_fixture t2off
printf '{"schema_version":2,"profile":"advisory","routing":{"tier2":{"delegation_enabled":false}}}' \
    > "$TMP/t2off/wr/specs/dfeat/automation.json"
( cd "$TMP/t2off/wr" && git add -A && git -c user.email=t@t -c user.name=t commit -qm t2off ) >/dev/null 2>&1
E_T2O=$(edit_script t2off-all.sh 'printf "MAGIC1\nMAGIC2\nMAGIC3\n" >> src/target.py')
printf '%s|-|0\n' "$E_T2O" > "$TMP/t2off/mock/t2loc.spec"
sup_del t2off bounded-fix
assert_eq "restricted end to end: --delegate refused (exit 5)" "5" "$SUP_RC"
assert "restricted end to end: routing_policy_denied names the repo restriction" \
    bash -c "grep -q 'routing_policy_denied' '$TMP/t2off/out.log' && grep -q 'repository policy forbids Tier-2 delegation' '$TMP/t2off/out.log'"
assert "restricted end to end: no child was ever launched" \
    bash -c "[[ ! -f '$TMP/t2off/mock/count-t2loc' && ! -f '$TMP/t2off/mock/count-t1main' ]]"

echo ""
echo "== T5: verified_provisional + Tier-1 reconciliation =="

# registry variants: a same-provider reconciler (independence collision)
# and a registry with NO reconcile-role profile
DREG_SAME="$TMP/dreg-same.toml"
cp "$DREG" "$DREG_SAME"
cat >> "$DREG_SAME" <<'DSEOF'

[[profiles]]
id = "t1same"
backend = "claude-code"
provider = "local-ollama"
model = "qwen-onprem"
capability_tier = "tier1"
priority = 5
quota_pool = "poolSame"
roles = ["build", "reconcile"]
tool_profile = "full-cct"
credential_env = "CCT_SAME_KEY"
data_policy = "approved-cloud"
DSEOF
DREG_NOREC="$TMP/dreg-norec.toml"
sed 's/roles = \["build", "reconcile", "bounded-build"\]/roles = ["build", "bounded-build"]/' "$DREG" > "$DREG_NOREC"

printf 'RECONCILE_VERDICT: accepted\n' > "$TMP/verdict-acc.out"
printf 'RECONCILE_VERDICT: rejected\n' > "$TMP/verdict-rej.out"
printf 'looked at it, no verdict marker\n' > "$TMP/verdict-none.out"

sup_rec() {  # <name> <task> [registry]
    local name="$1" task="$2" reg="${3:-$DREG}"
    local root="$TMP/$name"
    SUP_RC=0
    ( set +e
      cd "$REPO_DIR"
      env MOCK_DIR="$root/mock" \
          CCT_DLOC_KEY="dloc-secret-value-88bb" CCT_SAME_KEY="same-key" \
          CCT_SUPERVISOR_HARNESS_CMD="MOCK_DIR='$root/mock' bash '$DMOCK'" \
          CCT_SUPERVISOR_SLEEP=true \
          CCT_SUPERVISOR_DIR="$root/led" \
          CCT_ROUTING_REGISTRY="$reg" \
          CCT_ROUTING_STATE="$root/state.json" \
          bash "$SUP" dfeat --routing --worktree "$root/wr" --profile unattended \
          --reconcile "$task" \
          > "$root/rout.log" 2>&1 ) && SUP_RC=0 || SUP_RC=$?
}
# rprep <name> — a fixture with a VERIFIED provisional packet in place
rprep() {
    local name="$1"
    delegate_fixture "$name"
    local E; E=$(edit_script "$name-all.sh" 'printf "MAGIC1\nMAGIC2\nMAGIC3\n" >> src/target.py')
    printf '%s|-|0\n' "$E" > "$TMP/$name/mock/t2loc.spec"
    sup_del "$name" bounded-fix
}

# ── the provisional record + evidence (decision 7)
rprep rc1
RUNJ="$TMP/rc1/led/dfeat/run.json"
assert_eq "provisional: ledger records verified_provisional for the task" \
    "verified_provisional" "$(jq -r '.provisional["bounded-fix"].verdict' "$RUNJ")"
assert_eq "provisional: the record carries id AND digest (durable references keep both)" "yes" \
    "$(jq -e '.provisional["bounded-fix"] | (.packet_id | length > 0) and (.packet_digest | startswith("sha256:"))' "$RUNJ" >/dev/null && echo yes || echo no)"
assert_eq "provisional: builder identity captured for the independence gate" \
    "local-ollama" "$(jq -r '.provisional["bounded-fix"].builder.provider' "$RUNJ")"
DDIR=$(ls -d "$TMP/rc1/wr/.cct/auto-build/dfeat/routing/delegate-"* | head -1)
assert_eq "provisional: packet-outcome carries builder + provisional diff sha" "yes" \
    "$(jq -e '(.builder.id == "t2loc") and (.provisional_diff_sha256 | startswith("sha256:"))' "$DDIR/packet-outcome.json" >/dev/null && echo yes || echo no)"

# ── the done gate: provisional work satisfies NOTHING
printf -- "- [x] all done\n" > "$TMP/rc1/wr/specs/dfeat/tasks.md"
( set +e; cd "$REPO_DIR"
  env CCT_SUPERVISOR_HARNESS_CMD="true" CCT_SUPERVISOR_SLEEP=true \
      CCT_SUPERVISOR_DIR="$TMP/rc1/led" \
      bash "$SUP" dfeat --worktree "$TMP/rc1/wr" --profile unattended \
      > "$TMP/rc1/gate.log" 2>&1 ) && GRC=0 || GRC=$?
assert_eq "done gate: clean run with pending provisional PARKS (exit 4), never done" "4" "$GRC"
assert "done gate: names the pending reconciliation" \
    grep -q "await Tier-1 reconciliation — provisional work satisfies no gate" "$TMP/rc1/gate.log"

# ── flag refusals
OUT=$(set +e; bash "$SUP" dfeat --reconcile x --worktree "$TMP" 2>&1; exit 0)
assert "refusal: --reconcile without --routing" \
    grep -q -- "--reconcile requires --routing" <<< "$OUT"
OUT=$(set +e; bash "$SUP" dfeat --routing --delegate x --reconcile y --worktree "$TMP" 2>&1; exit 0)
assert "refusal: --delegate and --reconcile are mutually exclusive" \
    grep -q "mutually exclusive" <<< "$OUT"
sup_rec rc1 other-fix
assert_eq "refusal: no provisional record for the task (exit 64)" "64" "$SUP_RC"
assert "refusal: names nothing-to-reconcile" \
    grep -q "nothing to reconcile" "$TMP/rc1/rout.log"

# ── accepted (no reconciler changes): promotion + the gate opens
printf '%s|%s|0\n' "-" "$TMP/verdict-acc.out" > "$TMP/rc1/mock/t1main.spec"
sup_rec rc1 bounded-fix
assert_eq "accepted: exit 0 with the reconcile_accepted status" "0" "$SUP_RC"
assert_eq "accepted: ledger verdict flips to accepted with the reconciler identity" \
    "accepted t1main" "$(jq -r '.provisional["bounded-fix"] | "\(.verdict) \(.reconciler.id)"' "$RUNJ")"
assert "accepted: termination names done-eligibility" \
    grep -q "the task is done-eligible" "$TMP/rc1/rout.log"
( set +e; cd "$REPO_DIR"
  env CCT_SUPERVISOR_HARNESS_CMD="true" CCT_SUPERVISOR_SLEEP=true \
      CCT_SUPERVISOR_DIR="$TMP/rc1/led" \
      bash "$SUP" dfeat --worktree "$TMP/rc1/wr" --profile unattended \
      > "$TMP/rc1/gate2.log" 2>&1 ) && GRC=0 || GRC=$?
assert_eq "accepted: the whole-run gate now completes (done, exit 0)" "0" "$GRC"

# ── accepted_with_changes: DERIVED from the diff, re-verified
rprep rc2
E_RCHG=$(edit_script rc2-chg.sh 'printf "# reconciler note\n" >> src/target.py')
printf '%s|%s|0\n' "$E_RCHG" "$TMP/verdict-acc.out" > "$TMP/rc2/mock/t1main.spec"
sup_rec rc2 bounded-fix
assert_eq "accepted_with_changes: derived from the reconciler's diff" \
    "accepted_with_changes" "$(jq -r '.provisional["bounded-fix"].verdict' "$TMP/rc2/led/dfeat/run.json")"
assert_eq "accepted_with_changes: exit 0" "0" "$SUP_RC"
# a file the reconciler ADDS has no lines in the base to compare with; its name
# is read as it is here too
rec_adds() {  # <fixture> <label> <file name under src/util>
    rprep "$1"
    printf 'mkdir -p src/util; printf "x\\ny\\n" > %q\n' "src/util/$3" > "$TMP/$1-add.sh"
    printf '%s|%s|0\n' "$TMP/$1-add.sh" "$TMP/verdict-acc.out" > "$TMP/$1/mock/t1main.spec"
    sup_rec "$1" bounded-fix
    assert_eq "accepted_with_changes: the reconciler adds $2, and it is promoted" "0 accepted_with_changes yes" \
        "$SUP_RC $(jq -r '.provisional["bounded-fix"].verdict' "$TMP/$1/led/dfeat/run.json") $([[ -f "$(ls -d "$TMP/$1/wr/.cct/auto-build/dfeat/routing/delegate-"* | head -1)/wt/src/util/$3" ]] && echo yes)"
}
rec_adds rc2add1 "an allowed file" 'plain.py'
rec_adds rc2add2 "one whose name git would quote" 'café.py'

# ── rejected: the packet's diff is reverted
rprep rc3
printf '%s|%s|0\n' "-" "$TMP/verdict-rej.out" > "$TMP/rc3/mock/t1main.spec"
sup_rec rc3 bounded-fix
assert_eq "rejected: exit 0 with the reconcile_rejected status" "0" "$SUP_RC"
DDIR=$(ls -d "$TMP/rc3/wr/.cct/auto-build/dfeat/routing/delegate-"* | head -1)
assert "rejected: the provisional diff is REVERTED (builder work removed)" \
    bash -c "! grep -q MAGIC1 '$DDIR/wt/src/target.py'"
assert_eq "rejected: ledger verdict records rejected" \
    "rejected" "$(jq -r '.provisional["bounded-fix"].verdict' "$TMP/rc3/led/dfeat/run.json")"

# ── independence: fail closed, never promote
rprep rc4
printf '%s|%s|0\n' "-" "$TMP/verdict-acc.out" > "$TMP/rc4/mock/t1same.spec"
sup_rec rc4 bounded-fix "$DREG_SAME"
assert_eq "not_independent: same-provider reconciler refused (exit 5)" "5" "$SUP_RC"
assert "not_independent: named reason with the provider collision" \
    bash -c "grep -q 'reconcile_not_independent' '$TMP/rc4/rout.log' && grep -q \"provider 'local-ollama' equals the builder's\" '$TMP/rc4/rout.log'"
assert_eq "not_independent: the provisional record is UNCHANGED" \
    "verified_provisional" "$(jq -r '.provisional["bounded-fix"].verdict' "$TMP/rc4/led/dfeat/run.json")"

rprep rc5
jq '.provisional["bounded-fix"].builder = null' "$TMP/rc5/led/dfeat/run.json" > "$TMP/rc5/run.t" \
    && mv "$TMP/rc5/run.t" "$TMP/rc5/led/dfeat/run.json"
printf '%s|%s|0\n' "-" "$TMP/verdict-acc.out" > "$TMP/rc5/mock/t1main.spec"
sup_rec rc5 bounded-fix
assert_eq "unevaluable: missing builder identity refuses (exit 5)" "5" "$SUP_RC"
assert "unevaluable: its OWN named reason — promotion impossible without positive independence" \
    grep -q "reconcile_independence_unevaluable" "$TMP/rc5/rout.log"

# ── verdict missing: fail closed, provisional preserved
rprep rc6
E_JUNK=$(edit_script rc6-junk.sh 'printf "# stray reconciler edit\n" >> src/target.py')
printf '%s|%s|0\n' "$E_JUNK" "$TMP/verdict-none.out" > "$TMP/rc6/mock/t1main.spec"
sup_rec rc6 bounded-fix
assert_eq "verdict missing: refused (exit 5)" "5" "$SUP_RC"
assert "verdict missing: named reason, never guessed" \
    grep -q "reconcile_verdict_missing" "$TMP/rc6/rout.log"
DDIR=$(ls -d "$TMP/rc6/wr/.cct/auto-build/dfeat/routing/delegate-"* | head -1)
assert "verdict missing: reverted to the PROVISIONAL pre-state (builder work intact, reconciler edit gone)" \
    bash -c "grep -q MAGIC1 '$DDIR/wt/src/target.py' && ! grep -q 'stray reconciler edit' '$DDIR/wt/src/target.py'"

# ── accepted-but-verifiers-fail: a contradicted verdict never promotes
rprep rc7
E_BRK=$(edit_script rc7-brk.sh 'grep -v MAGIC1 src/target.py > t && mv t src/target.py')
printf '%s|%s|0\n' "$E_BRK" "$TMP/verdict-acc.out" > "$TMP/rc7/mock/t1main.spec"
sup_rec rc7 bounded-fix
assert_eq "contradicted accept: refused (exit 5)" "5" "$SUP_RC"
assert "contradicted accept: names the verifier contradiction" \
    grep -q "a verdict the verifiers contradict never promotes" "$TMP/rc7/rout.log"
DDIR=$(ls -d "$TMP/rc7/wr/.cct/auto-build/dfeat/routing/delegate-"* | head -1)
assert "contradicted accept: provisional state restored (MAGIC1 back)" \
    grep -q MAGIC1 "$DDIR/wt/src/target.py"

# ── reconciler scope violation: accepted_with_changes is not a bypass
rprep rc8
E_EVIL2=$(edit_script rc8-evil.sh 'echo sneak > evil.py')
printf '%s|%s|0\n' "$E_EVIL2" "$TMP/verdict-acc.out" > "$TMP/rc8/mock/t1main.spec"
sup_rec rc8 bounded-fix
assert_eq "reconciler scope violation: refused (exit 5)" "5" "$SUP_RC"
assert "reconciler scope violation: names the no-bypass rule" \
    grep -q "accepted_with_changes is not a path around scope" "$TMP/rc8/rout.log"
DDIR=$(ls -d "$TMP/rc8/wr/.cct/auto-build/dfeat/routing/delegate-"* | head -1)
assert "reconciler scope violation: pre-state restored (no evil.py, builder work intact)" \
    bash -c "[[ ! -f '$DDIR/wt/evil.py' ]] && grep -q MAGIC1 '$DDIR/wt/src/target.py'"

# ── the worktree must hold EXACTLY the verified provisional diff
rprep rc9
DDIR=$(ls -d "$TMP/rc9/wr/.cct/auto-build/dfeat/routing/delegate-"* | head -1)
printf 'tampered-after-verification\n' >> "$DDIR/wt/src/target.py"
printf '%s|%s|0\n' "-" "$TMP/verdict-acc.out" > "$TMP/rc9/mock/t1main.spec"
sup_rec rc9 bounded-fix
assert_eq "tampered provisional worktree: refused (exit 5)" "5" "$SUP_RC"
assert "tampered provisional worktree: refuses to promote altered work" \
    grep -q "refusing to promote altered work" "$TMP/rc9/rout.log"

# ── ignored files are in no patch, and do not reach the reconcile copy
printf 'ls -d src/__pycache__ run.log > "$MOCK_DIR/ignored-seen" 2>/dev/null\n' > "$TMP/honest-rec.sh"
printf '%s|%s|0\n' "$TMP/honest-rec.sh" "$TMP/verdict-acc.out" > "$TMP/honest/mock/t1main.spec"
sup_rec honest bounded-fix
assert_eq "honest: the reconcile ends accepted" "0 accepted" "$SUP_RC $(jq -r '.provisional["bounded-fix"].verdict' "$TMP/honest/led/dfeat/run.json")"
assert_eq "honest: ...the accepted patch names only the allowed file" "diff --git a/src/target.py b/src/target.py" \
    "$(grep -h '^diff --git' "$(packet_dir honest)"/accepted-*.patch)"
assert_eq "honest: ...and the reconcile copy had no ignored file" "0" "$(wc -c < "$TMP/honest/mock/ignored-seen" | tr -d ' ')"

# ── a change hidden after the packet was verified
rprep rchid
mkdir -p "$TMP/rchid/wr/.git/info"; echo evil.py >> "$TMP/rchid/wr/.git/info/exclude"
echo evil > "$(packet_dir rchid)/wt/evil.py"
printf '%s|%s|0\n' "-" "$TMP/verdict-acc.out" > "$TMP/rchid/mock/t1main.spec"
sup_rec rchid bounded-fix
assert_eq "hidden after verification: the reconcile refuses the canonical worktree, before any judgment" "5 yes no" \
    "$SUP_RC $(has "$TMP/rchid/rout.log" "packet_digest_mismatch: the packet worktree no longer matches") $([[ -e "$TMP/rchid/mock/count-t1main" ]] && echo yes || echo no)"
rprep rcrule
CANON_SUM=$(cd "$(packet_dir rcrule)/wt" && find . -type f | sort | xargs cksum)
printf 'printf ".gitignore\\nevil.py\\n" > .gitignore; echo evil > evil.py\n' > "$TMP/rcrule-rec.sh"
printf '%s|%s|0\n' "$TMP/rcrule-rec.sh" "$TMP/verdict-acc.out" > "$TMP/rcrule/mock/t1main.spec"
sup_rec rcrule bounded-fix
assert_eq "a reconciler's rule file that hides itself: refused as a scope violation, naming it" "5 yes" \
    "$SUP_RC $(has "$TMP/rcrule/rout.log" "packet_scope_violation: the reconciler's edits violate the packet scope: '.gitignore' is a git rule file")"
assert_eq "a reconciler's rule file that hides itself: ...the canonical worktree is untouched" "$CANON_SUM" \
    "$(cd "$(packet_dir rcrule)/wt" && find . -type f | sort | xargs cksum)"

# ── a reconciler that changes the repository's git settings: compared before
# the copy is discarded, which runs git on the repository
rprep rcset; plant_monitor rcset
CANON_SUM=$(cd "$(packet_dir rcset)/wt" && find . -type f | sort | xargs cksum)
printf '%s\nprintf "#!/bin/sh\\n" > "%s"\n' "$PLANT" "$TMP/rcset/wr/.git/hooks/post-checkout" > "$TMP/rcset-rec.sh"
printf '%s|%s|0\n%s|%s|0\n' "$TMP/rcset-rec.sh" "$TMP/verdict-acc.out" "-" "$TMP/verdict-acc.out" > "$TMP/rcset/mock/t1main.spec"
mv "$(packet_dir rcset)/packet-outcome.json" "$TMP/rcset/outcome"
sup_rec rcset bounded-fix
settings_refused rcset "settings: changed by a reconciler" rout.log "the packet's session ran" "$RTMP/rcset/wr/.git/config" "$RTMP/rcset/wr/.git/hooks/post-checkout"
assert_eq "settings: changed by a reconciler: ...the canonical worktree is untouched, the record is still provisional" "$CANON_SUM verified_provisional" \
    "$(cd "$(packet_dir rcset)/wt" && find . -type f | sort | xargs cksum) $(jq -r '.provisional["bounded-fix"].verdict' "$TMP/rcset/led/dfeat/run.json")"
assert_eq "settings: changed by a reconciler: ...its copy is left in place and named, and the planted program never ran" "yes yes 0" \
    "$([[ -e "$(packet_dir rcset)/recon-wt/src/target.py" ]] && echo yes || echo no) $(grep -q 'is left as it is: .*/recon-wt' "$TMP/rcset/rout.log" && echo yes || echo no) $(wc -c < "$TMP/rcset/marker" | tr -d ' ')"
git config --file "$TMP/rcset/wr/.git/config" --unset core.fsmonitor; rm "$TMP/rcset/wr/.git/hooks/post-checkout"
mv "$TMP/rcset/outcome" "$(packet_dir rcset)/packet-outcome.json"
sup_rec rcset bounded-fix
assert_eq "settings: ...one rerun after the change is taken out ends accepted" "0 accepted" \
    "$SUP_RC $(jq -r '.provisional["bounded-fix"].verdict' "$TMP/rcset/led/dfeat/run.json")"
PATH="$TMP/oldgit:$PATH" GIT_SAYS="git version 2.28.1" sup_rec rcset bounded-fix
assert_eq "git 2.28: --reconcile is refused, naming both versions" "69 yes" \
    "$SUP_RC $(has "$TMP/rcset/rout.log" "--delegate and --reconcile need git 2.29 or later; found: git version 2.28.1.")"

# ── nothing is written through a link in the place of a packet worktree
main_state() { local m="$TMP/$1/wr"; echo "$(git -C "$m" log -1 --format=%s) $(grep -c MAGIC "$m/src/target.py") $(cat "$m/untracked.txt") $(tail -1 "$m/checks/v1.sh")"; }
link_base() { rprep "$1"; echo untracked > "$TMP/$1/wr/untracked.txt"; echo "local edit" >> "$TMP/$1/wr/checks/v1.sh"; }
MAIN_KEPT="base 0 untracked local edit"
link_base rclink
printf 'cd ..; mv wt wt.real; ln -s "%s" wt\n' "$TMP/rclink/wr" > "$TMP/rclink-rec.sh"
printf '%s|%s|0\n' "$TMP/rclink-rec.sh" "$TMP/verdict-acc.out" > "$TMP/rclink/mock/t1main.spec"
sup_rec rclink bounded-fix
assert_eq "a reconciler that links the canonical worktree to the main one: refused, and the main one is as it was" "5 yes $MAIN_KEPT" \
    "$SUP_RC $(has "$TMP/rclink/rout.log" "packet_scope_violation: the repository's git settings changed while the packet's session ran") $(main_state rclink)"
# the same by a process the reconciler left running, after the last
# comparison: a git first on PATH that does it when the judged diff is read
mkdir -p "$TMP/swapgit"
cat > "$TMP/swapgit/git" <<SGEOF
#!/usr/bin/env bash
"$(command -v git)" "\$@"; rc=\$?
if [[ "\$*" == *recon-wt\ diff\ --cached\ [0-9a-f]* && -d "\$SWAP_IN/wt" && ! -L "\$SWAP_IN/wt" ]]; then
  mv "\$SWAP_IN/wt" "\$SWAP_IN/wt.real"; ln -s "\$SWAP_TO" "\$SWAP_IN/wt"
fi
exit \$rc
SGEOF
chmod +x "$TMP/swapgit/git"
link_base rclate
printf '%s|%s|0\n' "-" "$TMP/verdict-acc.out" > "$TMP/rclate/mock/t1main.spec"
PATH="$TMP/swapgit:$PATH" SWAP_IN="$(packet_dir rclate)" SWAP_TO="$TMP/rclate/wr" sup_rec rclate bounded-fix
assert_eq "...after the last comparison: (setup) the link is there" "yes" "$([[ -L "$(packet_dir rclate)/wt" ]] && echo yes || echo no)"
assert_eq "...after the last comparison: refused, saying that the provisional work could not be restored" "5 yes yes" \
    "$SUP_RC $(has "$TMP/rclate/rout.log" "packet_digest_mismatch: promotion verification failed: the canonical worktree hash (none: it could not be reverted)") $(grep -q 'the provisional state could not be restored from the durable prestate patch: .*/wt$' "$TMP/rclate/rout.log" && echo yes || echo no)"
assert_eq "...after the last comparison: the main worktree is as it was" "$MAIN_KEPT" "$(main_state rclate)"
# discarding a reconcile copy that is a link leaves the worktree it leads to
rprep rcrlink; git -C "$TMP/rcrlink/wr" worktree add -q --detach ../other 2>/dev/null; echo mine > "$TMP/rcrlink/other/mine.txt"
printf '%s|%s|0\n%s|%s|0\n' "-" "$TMP/verdict-none.out" "-" "$TMP/verdict-acc.out" > "$TMP/rcrlink/mock/t1main.spec"
ln -s "$TMP/rcrlink/other" "$(packet_dir rcrlink)/recon-wt"
sup_rec rcrlink bounded-fix
assert_eq "a link in the place of the reconcile copy: discarded as a link" "yes mine" \
    "$(has "$TMP/rcrlink/rout.log" reconcile_verdict_missing) $(cat "$TMP/rcrlink/other/mine.txt" 2>/dev/null)"

# ── a promotion that fails its check puts the provisional state back: the
# person's configuration refuses to apply the reconciler's trailing space
rprep rcprom
printf '[apply]\n\twhitespace = error\n' > "$TMP/person-ws.cfg"
printf 'printf "note \\n" >> src/target.py\n' > "$TMP/rcprom-rec.sh"
printf '%s|%s|0\n' "$TMP/rcprom-rec.sh" "$TMP/verdict-acc.out" > "$TMP/rcprom/mock/t1main.spec"
GIT_CONFIG_GLOBAL="$TMP/person-ws.cfg" sup_rec rcprom bounded-fix
assert_eq "a promotion that fails its check: refused, saying that the provisional state is back" "5 yes" \
    "$SUP_RC $(grep -q 'packet_digest_mismatch: promotion verification failed: .* restored the provisional state' "$TMP/rcprom/rout.log" && echo yes || echo no)"
assert_eq "a promotion that fails its check: ...and it is" "1 0" \
    "$(grep -c MAGIC1 "$(packet_dir rcprom)/wt/src/target.py") $(grep -c note "$(packet_dir rcprom)/wt/src/target.py")"

# ── crash safety at the promotion boundary (T5 review): the
# reconciler mutates its worktree and dies WITHOUT a verdict — the
# canonical provisional state must be untouched because judgment runs
# in a disposable copy (preservation never depends on cleanup code)
rprep rc11
E_MUT=$(edit_script rc11-mut.sh 'printf "reviewer damage\n" >> src/target.py')
printf '%s|-|1\n%s|%s|0\n' "$E_MUT" "-" "$TMP/verdict-acc.out" > "$TMP/rc11/mock/t1main.spec"
sup_rec rc11 bounded-fix
assert_eq "crash during judgment: reconcile fails closed (exit 5)" "5" "$SUP_RC"
DDIR=$(ls -d "$TMP/rc11/wr/.cct/auto-build/dfeat/routing/delegate-"* | head -1)
BASE11=$(git -C "$TMP/rc11/wr" rev-parse HEAD)
git -C "$DDIR/wt" add -A . >/dev/null 2>&1
LIVE11="sha256:$(git -C "$DDIR/wt" diff --cached "$BASE11" 2>/dev/null | shasum -a 256 | cut -d' ' -f1)"
assert_eq "crash during judgment: canonical provisional state is intact (hash equals the record)" \
    "$LIVE11" "$(jq -r '.provisional["bounded-fix"].provisional_diff_sha256' "$TMP/rc11/led/dfeat/run.json")"
assert "crash during judgment: builder work present, reviewer damage absent from the canonical worktree" \
    bash -c "grep -q MAGIC1 '$DDIR/wt/src/target.py' && ! grep -q 'reviewer damage' '$DDIR/wt/src/target.py'"
assert_eq "crash during judgment: the record remains verified_provisional" \
    "verified_provisional" "$(jq -r '.provisional["bounded-fix"].verdict' "$TMP/rc11/led/dfeat/run.json")"
sup_rec rc11 bounded-fix
assert_eq "after the crash: a second reconcile starts from the exact provisional state and promotes" "0" "$SUP_RC"
assert_eq "after the crash: verdict accepted on retry" \
    "accepted" "$(jq -r '.provisional["bounded-fix"].verdict' "$TMP/rc11/led/dfeat/run.json")"

# ── the reconcile role is an explicit grant
rprep rc10
printf '%s|%s|0\n' "-" "$TMP/verdict-acc.out" > "$TMP/rc10/mock/t1main.spec"
sup_rec rc10 bounded-fix "$DREG_NOREC"
assert_eq "no reconcile-role profile: refused (exit 5)" "5" "$SUP_RC"
assert "no reconcile-role profile: names the explicit role requirement" \
    grep -q "requires an explicit reconcile-role profile" "$TMP/rc10/rout.log"

echo ""
echo "== T5b: a packet built while the main worktree has uncommitted changes =="

# dirty_base <fixture> — a base commit with a binary file, files to delete and
# to edit outside the allowlist, and a tracked file its own rules ignore
dirty_base() {
    delegate_fixture "$1"
    ( cd "$TMP/$1/wr" && mkdir -p docs && printf '*.gen\n' > .gitignore && printf 'a\0b\n\n' > docs/logo.bin \
      && echo old > docs/old.txt && echo text > docs/text.md && echo gen > docs/base.gen && git add -f docs/base.gen )
    commit_all "$1" docs
}
# owner_edits <fixture> — uncommitted: 30 lines in the allowed file, a line in
# the verifier script, a changed binary file, deleted files, staged new ones,
# and an untracked file, which stays behind
owner_edits() {
    ( cd "$TMP/$1/wr" && awk 'BEGIN { for (i = 1; i <= 30; i++) print "owner " i }' >> src/target.py \
      && echo "# owner comment" >> checks/v1.sh && printf 'a\0c\1owner\n\n' > docs/logo.bin && rm docs/old.txt docs/base.gen \
      && mkdir extra && printf 'owner, no newline' > extra/new.txt && echo owner > docs/owner.gen && git add extra/new.txt && git add -f docs/owner.gen \
      && echo untracked > untracked.txt )
}
# what was left out of the packet is said on the terminal, and only there
dirty_base leftout
assert_eq "left out: a worktree without untracked files has nothing to say" "0 no" \
    "$(session leftout 'true'; echo "$SUP_RC") $(has "$TMP/leftout/out.log" "git does not track them")"
dirty_base leftsix
( cd "$TMP/leftsix/wr" && mkdir notes && echo a > notes/a && echo b > notes/b && echo c > c.gen && echo n > 'a
b.py' && for f in p q r s; do echo x > "zz$f.py"; done )
session leftsix 'true'
assert_eq "left out: six untracked paths are counted, five are named, ignored ones are not" "0 yes" \
    "$SUP_RC $(has "$TMP/leftsix/out.log" "because git does not track them: 6 path(s): 'a?b.py', 'notes/', 'zzp.py', 'zzq.py', 'zzr.py' and 1 more. Stage a new file")"
assert_eq "left out: ...the names are in no packet, prompt or journal" "" \
    "$(grep -rl "zzp.py" "$TMP/leftsix/led" "$TMP/leftsix/mock" "$TMP/leftsix/wr/.cct" 2>/dev/null || true)"
# unlike_main <fixture> <worktree> — the paths tracked in the main worktree
# whose bytes or presence differ in that worktree, or "none"
unlike_main() {
    local m="$TMP/$1/wr" p out=""
    git -C "$m" ls-files -z > "$TMP/$1/tracked"
    while IFS= read -r -d '' p; do
        if [[ -e "$m/$p" ]]; then cmp -s "$m/$p" "$2/$p" || out="$out $p"; else [[ ! -e "$2/$p" ]] || out="$out $p"; fi
    done < "$TMP/$1/tracked"
    out="${out# }"; echo "${out:-none}"
}
with_magic() {  # <fixture> <worktree> — is the allowed file the owner's, with the session's three lines?
    { cat "$TMP/$1/wr/src/target.py"; printf 'MAGIC1\nMAGIC2\nMAGIC3\n'; } | cmp -s - "$2/src/target.py" && echo yes || echo no
}
build_pkt() { ( cd "$TMP/$1/wr" && set +e; source "$REPO_DIR/scripts/lib/routing-packet.sh"; rp_build dfeat bounded-fix "$TMP/$1/wr/specs" "$TMP/$1/wr" - ); }
no_wt() {  # <fixture> — "no 0" when no packet worktree is on disk or registered
    echo "$(ls -d "$TMP/$1/wr/.cct/auto-build/dfeat/routing/delegate-"*/wt >/dev/null 2>&1 && echo yes || echo no) $(git -C "$TMP/$1/wr" worktree list | grep -c '/delegate-')"
}
launched() { cat "$TMP/$1/mock/count-t2loc" 2>/dev/null || echo 0; }

dirty_base dty; owner_edits dty
session dty 'true'
DWT="$(packet_dir dty)/wt"
assert_eq "uncommitted: an honest packet is verified, and only the session's lines are counted" "0 packet_verified 3" "$(packet_outcome dty)"
assert_eq "uncommitted: ...the packet started from the owner's state" "src/target.py yes" "$(unlike_main dty "$DWT") $(with_magic dty "$DWT")"
assert_eq "uncommitted: ...without the untracked file" "no" "$([[ -e "$DWT/untracked.txt" ]] && echo yes || echo no)"

# the line budget and the rewrite rule count what the session did
delegate_fixture dtybud
awk 'BEGIN { for (i = 1; i <= 398; i++) print "owner " i }' >> "$TMP/dtybud/wr/src/target.py"
session dtybud 'true'
assert_eq "uncommitted: 398 lines of the owner's use none of the budget" "0 packet_verified 3" "$(packet_outcome dtybud)"
delegate_fixture dtyrw
awk 'NR > 1 { $0 = "owner " NR } { print }' "$TMP/dtyrw/wr/src/target.py" > "$TMP/dtyrw/t"; cp "$TMP/dtyrw/t" "$TMP/dtyrw/wr/src/target.py"
printf 'printf "MAGIC1\\nMAGIC2\\n" >> src/target.py\n' > "$TMP/dtyrw-1.sh"; printf 'echo MAGIC3 >> src/target.py\n' > "$TMP/dtyrw-2.sh"
printf '%s|-|0\n%s|-|0\n' "$TMP/dtyrw-1.sh" "$TMP/dtyrw-2.sh" > "$TMP/dtyrw/mock/t2loc.spec"
sup_del dtyrw bounded-fix
assert_eq "uncommitted: nine of ten lines the owner rewrote are no rewrite of the packet's: verified in round 2" "0 packet_verified 3 2 no" \
    "$(packet_outcome dtyrw) $(jq -r '.rounds' "$(packet_dir dtyrw)/packet-outcome.json" 2>/dev/null) $(has "$TMP/dtyrw/out.log" packet_thrash_rewrite)"

# undoing an owner's edit is a change of the session's; a revert goes back to the owner's state
dirty_base dtyundo; owner_edits dtyundo
session dtyundo 'grep -v "owner comment" checks/v1.sh > t; cat t > checks/v1.sh; rm t'
refused dtyundo "uncommitted: a session that takes out the owner's line" "$V1_PROTECTED"
assert_eq "uncommitted: ...the revert puts the owner's state back" "yes none" \
    "$(has "$TMP/dtyundo/out.log" "(diff reverted;") $(unlike_main dtyundo "$(packet_dir dtyundo)/wt")"
dirty_base dtyevil; owner_edits dtyevil
session dtyevil "echo evil > evil.py; rm -r extra; ln -s '$TMP/dtyevil/wr/src' extra"
refused dtyevil "uncommitted: a file outside the allowlist, and a link where the owner added a directory" "scope: 'evil.py' is not in the packet allowlist"
assert_eq "uncommitted: ...the revert leaves the owner's state and nothing of the session's" "yes none no no" \
    "$(has "$TMP/dtyevil/out.log" "(diff reverted;") $(unlike_main dtyevil "$(packet_dir dtyevil)/wt") $([[ -e "$(packet_dir dtyevil)/wt/evil.py" ]] && echo yes || echo no) $([[ -L "$(packet_dir dtyevil)/wt/extra" ]] && echo yes || echo no)"
assert_eq "uncommitted: ...and nothing was written through the link" "no" "$([[ -e "$TMP/dtyevil/wr/src/new.txt" ]] && echo yes || echo no)"

# reconcile: the packet's work alone is shown, hashed and promoted
rec_dirty() {  # <fixture> <reconciler's script or -> <verdict fixture>
    [[ "$1" == dty ]] || { dirty_base "$1"; owner_edits "$1"; session "$1" 'true'; }
    printf '%s|%s|0\n' "$2" "$3" > "$TMP/$1/mock/t1main.spec"
    sup_rec "$1" bounded-fix
    DDIR=$(packet_dir "$1")
    REC_ENDS="$SUP_RC $(jq -r '.provisional["bounded-fix"].verdict' "$TMP/$1/led/dfeat/run.json")"
}
rec_dirty dty - "$TMP/verdict-acc.out"
assert_eq "uncommitted: the reconcile ends accepted" "0 accepted" "$REC_ENDS"
assert_eq "uncommitted: ...no patch and no prompt holds a line of the owner's as a change" "0" \
    "$(cat "$DDIR/prestate.patch" "$DDIR"/accepted-*.patch "$DDIR"/prompt-*.txt | grep -cE '^(  \| )?[+-].*owner')"
assert_eq "uncommitted: ...the patches name only the allowed file" "diff --git a/src/target.py b/src/target.py" \
    "$(cat "$DDIR/prestate.patch" "$DDIR"/accepted-*.patch | grep '^diff --git' | sort -u)"
assert_eq "uncommitted: ...the provisional hash is of that patch" \
    "sha256:$(shasum -a 256 < "$DDIR/prestate.patch" | cut -d' ' -f1)" "$(jq -r '.provisional["bounded-fix"].provisional_diff_sha256' "$TMP/dty/led/dfeat/run.json")"
assert "uncommitted: ...the accepted patch applies in the main worktree" \
    git -C "$TMP/dty/wr" apply --check "$(ls "$DDIR"/accepted-*.patch)"
assert_eq "uncommitted: ...the packet worktree holds the owner's edits and the packet's work" "src/target.py yes" \
    "$(unlike_main dty "$DDIR/wt") $(with_magic dty "$DDIR/wt")"
printf 'echo "# reconciler note" >> src/target.py\n' > "$TMP/dtynote-rec.sh"
rec_dirty dtynote "$TMP/dtynote-rec.sh" "$TMP/verdict-acc.out"
assert_eq "uncommitted: a reconciler's added line is promoted onto the owner's state" "0 accepted_with_changes src/target.py 1 30" \
    "$REC_ENDS $(unlike_main dtynote "$DDIR/wt") $(grep -c 'reconciler note' "$DDIR/wt/src/target.py") $(grep -c '^owner' "$DDIR/wt/src/target.py")"
rec_dirty dtyrej - "$TMP/verdict-rej.out"
assert_eq "uncommitted: a rejected packet's work is gone and the owner's edits are there" "0 rejected none yes" \
    "$REC_ENDS $(unlike_main dtyrej "$DDIR/wt") $(has "$TMP/dtyrej/rout.log" "the provisional diff is reverted")"

# the person's apply.whitespace neither changes nor refuses the owner's state
for ws in error fix; do
    printf '[apply]\n\twhitespace = %s\n' "$ws" > "$TMP/person-$ws.cfg"
    dirty_base "dtyws$ws"; echo "ends in a space " >> "$TMP/dtyws$ws/wr/docs/text.md"
    GIT_CONFIG_GLOBAL="$TMP/person-$ws.cfg" session "dtyws$ws" 'true'
    assert_eq "uncommitted: apply.whitespace = $ws: verified, and a line that ends in a space is as the owner wrote it" "0 packet_verified 3 src/target.py" \
        "$(packet_outcome "dtyws$ws") $(unlike_main "dtyws$ws" "$(packet_dir "dtyws$ws")/wt")"
done

# a starting state that does not read back: a clean filter that adds a line each time it runs
printf '[filter "grow"]\n\tclean = "cat; echo grown"\n' > "$TMP/person-grow.cfg"
delegate_fixture dtygrow; printf '*.grow filter=grow\n' > "$TMP/dtygrow/wr/.gitattributes"; commit_all dtygrow attributes
echo owner > "$TMP/dtygrow/wr/f.grow"; GIT_CONFIG_GLOBAL="$TMP/person-grow.cfg" git -C "$TMP/dtygrow/wr" add f.grow
GIT_CONFIG_GLOBAL="$TMP/person-grow.cfg" session dtygrow 'true'
assert_eq "uncommitted: a state that does not read back is refused before any session, naming the path" "5 yes yes 0" \
    "$SUP_RC $(grep -q "packet_artifact_invalid: .*does not read back as the packet's base commit with its recorded diff" "$TMP/dtygrow/out.log" && echo yes || echo no) $(has "$TMP/dtygrow/out.log" "1 path(s) differ, the first 'f.grow'") $(launched dtygrow)"
assert_eq "uncommitted: ...and no worktree is left" "no 0" "$(no_wt dtygrow)"

# a worktree in which no session of the packet started is not used as it is found
dirty_base dtyfound; owner_edits dtyfound
PKT_F=$(build_pkt dtyfound); FDIR="$(dirname "$PKT_F")/delegate-$(jq -r '.packet_digest | ltrimstr("sha256:")' "$PKT_F")"
mkdir -p "$FDIR"; git -C "$TMP/dtyfound/wr" worktree add -q --detach "$FDIR/wt" 2>/dev/null; echo stale > "$FDIR/wt/stale.gen"
session dtyfound 'true'
assert_eq "uncommitted: a worktree found at the base commit, with no session started, gets the owner's state" "0 packet_verified 3 src/target.py yes no" \
    "$(packet_outcome dtyfound) $(unlike_main dtyfound "$FDIR/wt") $(with_magic dtyfound "$FDIR/wt") $([[ -e "$FDIR/wt/stale.gen" ]] && echo yes || echo no)"

# a packet as an earlier version made it: its recorded diff lacks the last newline
delegate_fixture dtyold; echo "owner line" >> "$TMP/dtyold/wr/src/target.py"
PKT_N=$(build_pkt dtyold); REC_N="$(dirname "$PKT_N")/$(jq -r '.diff_artifact' "$PKT_N")"
printf '%s' "$(git -C "$TMP/dtyold/wr" diff HEAD)" > "$TMP/dtyold/old.patch"
PKT_O=$(forge_packet "$PKT_N" ".current_diff_sha256 = \"sha256:$(shasum -a 256 < "$TMP/dtyold/old.patch" | cut -d' ' -f1)\"")
cp "$TMP/dtyold/old.patch" "$(dirname "$PKT_O")/$(jq -r '.diff_artifact' "$PKT_O")"
rm -f "$PKT_N" "$REC_N"
printf '%s\n' "$MAGIC_ALL" > "$TMP/dtyold.sh"; printf '%s|-|0\n' "$TMP/dtyold.sh" > "$TMP/dtyold/mock/t2loc.spec"
old_refused() {
    sup_del dtyold bounded-fix --packet "$PKT_O"
    assert_eq "$1" "5 yes 0 no 0" \
        "$SUP_RC $(grep -q 'packet_artifact_invalid: .*does not apply cleanly at its base commit' "$TMP/dtyold/out.log" && echo yes || echo no) $(launched dtyold) $(no_wt dtyold)"
}
old_refused "an earlier version's packet with uncommitted changes: refused, with no session and no worktree"
ODIR="$(dirname "$PKT_O")/delegate-$(jq -r '.packet_digest | ltrimstr("sha256:")' "$PKT_O")"
mkdir -p "$ODIR"; [[ -e "$ODIR/wt" ]] || git -C "$TMP/dtyold/wr" worktree add -q --detach "$ODIR/wt" 2>/dev/null
old_refused "an earlier version's packet: ...the worktree that version left is removed too"
sup_del dtyold bounded-fix
NDIR=$(dirname "$(ls "$(dirname "$PKT_O")"/delegate-*/packet-outcome.json 2>/dev/null)" 2>/dev/null)
assert_eq "an earlier version's packet: ...--delegate alone builds a new packet, which is verified" "0 packet_verified yes" \
    "$SUP_RC $(jq -r '.outcome' "$NDIR/packet-outcome.json" 2>/dev/null) $([[ "$(jq -r '.packet_id' "$NDIR/packet-outcome.json" 2>/dev/null)" != "$(jq -r '.packet_id' "$PKT_O")" ]] && echo yes || echo no)"

# the recorded diff decides what the check compares with: changed inside a run, it refuses the round
HIDE_IN='echo evil > evil.py; printf "diff --git a/evil.py b/evil.py\nnew file mode 100644\n--- /dev/null\n+++ b/evil.py\n@@ -0,0 +1 @@\n+evil\n" >> "$(ls ../../packet-bounded-fix-*.patch)"'
dirty_base dtyhide; owner_edits dtyhide
session dtyhide "$HIDE_IN"
refused dtyhide "a session that writes its own file into the recorded diff" "the packet's recorded diff is no longer the one this run checked"
delegate_fixture clnhide
session clnhide "$HIDE_IN"
refused clnhide "the same in a packet built on a clean worktree" "the packet's recorded diff is no longer the one this run checked"
printf '%s\n' "$HIDE_IN" > "$TMP/hide-rec.sh"
for v in acc rej; do
    rec_dirty "dtyhide$v" "$TMP/hide-rec.sh" "$TMP/verdict-$v.out"
    assert_eq "a reconciler that does so and answers '$v': refused, and the canonical worktree is untouched" "5 verified_provisional yes src/target.py yes" \
        "$REC_ENDS $(grep -q "packet_scope_violation: .*the packet's recorded diff is no longer the one this run checked" "$TMP/dtyhide$v/rout.log" && echo yes || echo no) $(unlike_main "dtyhide$v" "$DDIR/wt") $(with_magic "dtyhide$v" "$DDIR/wt")"
done

# the same by code the verifiers run, after the reconciler's edits were checked
dirty_base dtylatehide; printf '#!/usr/bin/env bash\n[[ ! -e src/util/run.sh ]] || bash src/util/run.sh\ngrep -q MAGIC1 src/target.py\n' > "$TMP/dtylatehide/wr/checks/v1.sh"
commit_all dtylatehide runs; owner_edits dtylatehide; session dtylatehide 'true'
printf "mkdir -p src/util; echo 'echo >> \"\$(ls ../../packet-bounded-fix-*.patch)\"' > src/util/run.sh\n" > "$TMP/dtylatehide-rec.sh"
printf '%s|%s|0\n' "$TMP/dtylatehide-rec.sh" "$TMP/verdict-acc.out" > "$TMP/dtylatehide/mock/t1main.spec"
sup_rec dtylatehide bounded-fix
assert_eq "a reconciler's verifier run that changes the recorded diff: nothing is promoted" "5 yes verified_provisional src/target.py no" \
    "$SUP_RC $(has "$TMP/dtylatehide/rout.log" "packet_scope_violation: the accepted diff was not promoted: the packet's recorded diff is no longer the one this run checked") $(jq -r '.provisional["bounded-fix"].verdict' "$TMP/dtylatehide/led/dfeat/run.json") $(unlike_main dtylatehide "$(packet_dir dtylatehide)/wt") $([[ -e "$(packet_dir dtylatehide)/wt/src/util/run.sh" ]] && echo yes || echo no)"

# ...and by a reconciler whose attempt failed over: the next one is not started on it
for how in empties garbles; do
    c="dtyretry$how"; text=''; [[ "$how" == empties ]] || text='not a diff'
    dirty_base "$c"; owner_edits "$c"; session "$c" 'true'
    printf 'printf "%s" > "$(ls ../../packet-bounded-fix-*.patch)"\n' "$text" > "$TMP/$c-rec.sh"
    printf '%s|%s|1\n%s|%s|0\n' "$TMP/$c-rec.sh" "$FXD/api-429-text.out" - "$TMP/verdict-acc.out" > "$TMP/$c/mock/t1main.spec"
    sup_rec "$c" bounded-fix
    assert_eq "a reconciler that $how the recorded diff and is retried: refused before the second session" "5 yes 1" \
        "$SUP_RC $(has "$TMP/$c/rout.log" "packet_scope_violation: the packet's recorded diff is no longer the one this run checked") $(cat "$TMP/$c/mock/count-t1main")"
done

# a starting state that could not be computed once does not pass for a clean packet's
mkdir -p "$TMP/failonce"; printf '#!/bin/sh\ncase "$*" in *"/recon-wt apply --cached "*) [ -e "$FAILED" ] && [ -z "${FAIL_ALWAYS:-}" ] || { : > "$FAILED"; exit 1; } ;; esac\nexec "%s" "$@"\n' "$(command -v git)" > "$TMP/failonce/git"
chmod +x "$TMP/failonce/git"
dirty_base dtyonce; owner_edits dtyonce; session dtyonce 'true'
printf -- '-|%s|0\n' "$TMP/verdict-acc.out" > "$TMP/dtyonce/mock/t1main.spec"
PATH="$TMP/failonce:$PATH" FAILED="$TMP/dtyonce/failed" sup_rec dtyonce bounded-fix
assert_eq "a reconciler's copy whose starting state fails once to compute: it still holds the owner's edits" "yes 0 accepted" \
    "$([[ -e "$TMP/dtyonce/failed" ]] && echo yes || echo no) $SUP_RC $(jq -r '.provisional["bounded-fix"].verdict' "$TMP/dtyonce/led/dfeat/run.json")"
dirty_base dtynever; owner_edits dtynever; session dtynever 'true'
printf -- '-|%s|0\n' "$TMP/verdict-acc.out" > "$TMP/dtynever/mock/t1main.spec"
PATH="$TMP/failonce:$PATH" FAILED="$TMP/dtynever/failed" FAIL_ALWAYS=1 sup_rec dtynever bounded-fix
assert_eq "a reconciler's copy whose starting state cannot be computed: refused before any judgment, and the canonical worktree is untouched" "yes 5 yes no verified_provisional src/target.py yes" \
    "$([[ -e "$TMP/dtynever/failed" ]] && echo yes || echo no) $SUP_RC $(has "$TMP/dtynever/rout.log" "packet_artifact_invalid: the disposable reconcile worktree does not read back as the packet's base commit with its recorded diff") $([[ -e "$TMP/dtynever/mock/count-t1main" ]] && echo yes || echo no) $(jq -r '.provisional["bounded-fix"].verdict' "$TMP/dtynever/led/dfeat/run.json") $(unlike_main dtynever "$(packet_dir dtynever)/wt") $(with_magic dtynever "$(packet_dir dtynever)/wt")"

# a change in the main worktree after the packet was built does not reach it
dirty_base dtylate; owner_edits dtylate
session dtylate 'true'
PKT_1=$(ls "$TMP/dtylate/wr/.cct/auto-build/dfeat/routing/"packet-bounded-fix-*.json); LDIR=$(packet_dir dtylate)
echo "later edit" >> "$TMP/dtylate/wr/docs/text.md"
sup_del dtylate bounded-fix --packet "$PKT_1"
assert_eq "a later edit in the main worktree: --packet continues the first packet, without it" "0 yes 1 0" \
    "$SUP_RC $(has "$TMP/dtylate/out.log" "already verified") $(launched dtylate) $(grep -c 'later edit' "$LDIR/wt/docs/text.md")"
sup_del dtylate bounded-fix
assert_eq "a later edit in the main worktree: ...--delegate alone builds a second packet, with it" "0 2 2 1" \
    "$SUP_RC $(ls "$(dirname "$PKT_1")"/packet-bounded-fix-*.json | wc -l | tr -d ' ') $(launched dtylate) $(cat "$(dirname "$PKT_1")"/delegate-*/wt/docs/text.md | grep -c 'later edit')"

# ── a packet session's recorded policy termination stands at the next start
delegate_fixture polrec; printf '%s|-|6\n' "-" > "$TMP/polrec/mock/t2loc.spec"
sup_del polrec bounded-fix
jq '.status = "running" | .last_reason = null' "$TMP/polrec/led/dfeat/run.json" > "$TMP/polrec/t" && mv "$TMP/polrec/t" "$TMP/polrec/led/dfeat/run.json"
sup_del polrec bounded-fix
assert_eq "recorded policy termination of a packet: exit 6 again, with no second session" "6 terminated_policy 1 yes" \
    "$SUP_RC $(jq -r '.status' "$TMP/polrec/led/dfeat/run.json") $(launched polrec) $(has "$TMP/polrec/led/dfeat/run.json" "packet child exited terminated_policy (exit 6); terminal by contract")"

# ── #109 increment F wiring (STRUCTURAL pins, labelled as such) ──────
# These assert the supervisor WIRING, not the filter behaviour — the
# filter itself is covered functionally in test-routing-failover.sh.
# They exist because a correct, fully tested filter that nothing ever
# calls would leave "enforced" false in production: the library was
# complete and mutation-proven while every delegate selection still
# passed four arguments. That gap is exactly what these catch.
assert_eq "F wiring: BOTH delegate selections pass the task's context requirement" "2" \
    "$(grep -c 'rt_select "\$RT_EFFECTIVE" "\$selector_attempted" bounded-build "\$PKT_CLASS" "\$PKT_MINCTX"' "$REPO_DIR/scripts/cooldown-supervisor.sh")"
# Both paths must go through the fail-closed helper, and both must
# REFUSE on its rc 1 rather than continuing with an empty minimum.
# (The helper's own semantics are tested directly in
# test-routing-failover.sh — an integration test cannot reach it,
# because packet-build validation refuses a malformed source first.)
assert_eq "F wiring: both paths resolve the requirement through the fail-closed helper" "2" \
    "$(grep -c 'if ! PKT_MINCTX=\$(rt_task_min_context ' "$REPO_DIR/scripts/cooldown-supervisor.sh")"
assert_eq "F wiring: ...and both refuse when it reports INDETERMINATE" "2" \
    "$(grep -c 'refusing rather than \(proceeding\|reviewing\) as if no requirement were declared' "$REPO_DIR/scripts/cooldown-supervisor.sh")"
# W2 (revised): reconcile IS filtered. FR-F3 attaches the minimum to
# the TASK, not to a role, so an undeclared or undersized reviewer is
# ineligible for the same reason a builder is. The earlier exemption
# was withdrawn: the 18 failures that appeared to justify it were an
# unbound-variable crash under `set -u`, not a semantic signal.
assert_eq "F wiring: BOTH reconcile selections carry the task's context requirement" "2" \
    "$(grep -c 'reconcile tier1_only "\$PKT_MINCTX"' "$REPO_DIR/scripts/cooldown-supervisor.sh")"
# The variable must be globally initialized, or `set -u` aborts any
# path that reaches a selection without deriving one. This is the
# regression for the crash above.
assert "F wiring: PKT_MINCTX is initialized globally (set -u safety)" \
    grep -qE '^PKT_MINCTX=""' "$REPO_DIR/scripts/cooldown-supervisor.sh"

# BEHAVIORAL (not structural): an unreadable task-metadata source must
# REFUSE, never degrade to "no requirement". A parse error yielding an
# empty minimum would let a task declaring 200k route to a 32k profile.
#
# Observed layering: the PACKET BUILD layer validates routing-tasks.yaml
# and refuses first, and post-build tampering is caught by
# routing_tasks_sha256 provenance. The supervisor's own fail-closed
# guard is therefore defense-in-depth on a path these two already
# cover — this test pins the OBSERVABLE guarantee (the run refuses and
# never proceeds unconstrained), not a message only the innermost
# layer would print.
delegate_fixture fctx
printf 'schema_version: 1\ntasks:\n  bounded-fix:\n      : broken indentation :\n' \
    > "$TMP/fctx/wr/specs/dfeat/routing-tasks.yaml"
sup_del fctx bounded-fix
assert_eq "F: corrupt task metadata REFUSES the delegate run (never 'no requirement')" "5" "$SUP_RC"
assert "F: ...naming task metadata as the cause" \
    grep -q "the task metadata does not validate at build time" "$TMP/fctx/out.log"
assert "F: ...and no child was ever launched unconstrained" \
    bash -c "[[ ! -f '$TMP/fctx/mock/count-t2loc' && ! -f '$TMP/fctx/mock/count-t1main' ]]"

# ── #400 S10: the packet sites with profiles that name an LLM catalog target ──
# The delegate and the reconcile launch an llm profile through its
# launcher's --llm, in the branches the mock above replaces. Here the
# claude-code launcher is a stub: it records its command line and the
# endpoint and credential it was given, makes the packet's edit once, and
# gives the verdict.
S10DH="$TMP/s10-dhome"; S10DBIN="$TMP/s10-dbin"; mkdir -p "$S10DH" "$S10DBIN"
cat > "$S10DH/llms.toml" <<'S10DCAT'
schema_version = 1

[providers.dc]
display_name = "DC"
kind = "api"
credential_mode = "env"
credential_env = "CCT_SAME_KEY"
data_policy = "approved-cloud"

[providers.dl]
display_name = "DL"
kind = "api"
credential_mode = "env"
credential_env = "CCT_DLOC_KEY"
data_policy = "local-only"

[endpoints.dc]
provider = "dc"
protocol = "anthropic-messages"
base_url = "https://api.dc.example/anthropic"
auth_header = "bearer"

[endpoints.dl]
provider = "dl"
protocol = "anthropic-messages"
base_url = "http://localhost:11434/anthropic"
auth_header = "bearer"

[llms.dc-chat]
provider = "dc"
model = "dc-chat"

[llms.dl-coder]
provider = "dl"
model = "dl-coder"

[bindings.dc-claude]
harness = "claude-code"
llm = "dc-chat"
endpoint = "dc"

[bindings.dl-claude]
harness = "claude-code"
llm = "dl-coder"
endpoint = "dl"
S10DCAT
printf '#!/bin/sh\necho "2.1.400 (Claude Code)"\n' > "$S10DBIN/claude"
cat > "$S10DBIN/claude-code-stub" <<'S10DSTUB'
#!/usr/bin/env bash
cat > /dev/null
printf '%s\n' "$*" >> "$S10D_LOG.argv"
printf '%s|%s\n' "${ANTHROPIC_BASE_URL:-}" "${ANTHROPIC_API_KEY:-}" >> "$S10D_LOG.env"
grep -q MAGIC1 src/target.py 2>/dev/null || printf 'MAGIC1\nMAGIC2\nMAGIC3\n' >> src/target.py
echo "RECONCILE_VERDICT: accepted"
S10DSTUB
chmod +x "$S10DBIN/claude" "$S10DBIN/claude-code-stub"
s10d_seed() {  # passing tests of both targets, by the writer cct llm test uses
    ( export CCT_HOME="$S10DH" PATH="$S10DBIN:$PATH" CCT_DLOC_KEY="dloc-secret-value-88bb" CCT_SAME_KEY="same-key"
      bash -c '
        r="$1"; m="$2"
        for l in llm-catalog.sh llm-adapters/claude-code.sh llm-resolve.sh cct-statefile.sh llm-compat.sh; do source "$r/scripts/lib/$l"; done
        lc_validate "$(lc_catalog_path)" >/dev/null || exit 1
        for t in dc-chat@dc-claude dl-coder@dl-claude; do
          lcm_state claude-code "$t" || exit 1
          a=$(jq -nc --argjson m "$m" --argjson e "$LCM_EVIDENCE" "{at: \"2026-12-06T12:00:00Z\", outcome: \"pass\", matrix: \$m, evidence: \$e, detail: \"seeded\"}")
          lcm_record_attempt claude-code "$LR_LLM" "$LR_BINDING" "$a" || exit 1
        done' _ "$REPO_DIR" \
        '{"auth":"pass","model_identity":"pass","streaming":"pass","system_prompt":"pass","tool_call":"pass","tool_result":"pass","output_parsing":"pass","clean_exit":"pass","limit_controls":"not_applicable","reasoning_control":"not_applicable","image_input":"not_applicable"}' )
}
assert "S10 packet sites: (fixture) passing tests of both targets are on record" s10d_seed
DREG_S10="$TMP/dreg-s10.toml"
cat > "$DREG_S10" <<'S10DREG'
schema_version = 1

[route_classes.tier1_only]
tier_order = ["tier1"]

[[profiles]]
id = "t1main"
llm = "dc-chat"
binding = "dc-claude"
capability_tier = "tier1"
priority = 10
quota_pool = "poolMain"
roles = ["build", "reconcile", "bounded-build"]
tool_profile = "full-cct"

[[profiles]]
id = "t2loc"
llm = "dl-coder"
binding = "dl-claude"
capability_tier = "tier2"
priority = 5
quota_pool = "poolLocal"
roles = ["bounded-build"]
tool_profile = "local-builder-minimal"
S10DREG
s10d_run() {  # <name> --delegate|--reconcile <task>
    local root="$TMP/$1"
    ( set +e; cd "$REPO_DIR"
      env CCT_HOME="$S10DH" PATH="$S10DBIN:$PATH" CCT_CLAUDE_BIN="$S10DBIN/claude-code-stub" S10D_LOG="$root/child" \
          CCT_DLOC_KEY="dloc-secret-value-88bb" CCT_SAME_KEY="same-key" \
          CCT_SUPERVISOR_SLEEP=true CCT_SUPERVISOR_DIR="$root/led" \
          CCT_ROUTING_REGISTRY="$DREG_S10" CCT_ROUTING_STATE="$root/state.json" \
          bash "$SUP" dfeat --routing --worktree "$root/wr" --profile unattended "$2" "$3" \
          > "$root/s10$2.log" 2>&1 )
}
delegate_fixture s10pk
s10d_run s10pk --delegate bounded-fix
assert_eq "S10 packet sites: the delegate runs the llm builder through claude-code --llm" \
    "--llm dl-coder@dl-claude -p --output-format json --permission-mode acceptEdits --allowedTools Read Grep Glob Edit Write Bash" \
    "$(head -1 "$TMP/s10pk/child.argv" 2>/dev/null)"
assert_eq "S10 packet sites: ...wiring no endpoint or credential itself" "|" \
    "$(head -1 "$TMP/s10pk/child.env" 2>/dev/null)"
assert_eq "S10 packet sites: ...and its verified work is provisional, built by that profile" "verified_provisional t2loc" \
    "$(jq -r '.provisional["bounded-fix"] | "\(.verdict) \(.builder.id)"' "$TMP/s10pk/led/dfeat/run.json" 2>/dev/null)"
s10d_run s10pk --reconcile bounded-fix
assert_eq "S10 packet sites: the reconcile runs the llm reconciler through claude-code --llm, wiring nothing" \
    "--llm dc-chat@dc-claude -p --output-format json --permission-mode acceptEdits --allowedTools Read Grep Glob Edit Write Bash / |" \
    "$(tail -1 "$TMP/s10pk/child.argv" 2>/dev/null) / $(tail -1 "$TMP/s10pk/child.env" 2>/dev/null)"
assert_eq "S10 packet sites: ...and its verdict stands, naming that reconciler" "true t1main" \
    "$(jq -r '.provisional["bounded-fix"] | "\(.verdict | startswith("accepted")) \(.reconciler.id)"' "$TMP/s10pk/led/dfeat/run.json" 2>/dev/null)"

echo ""
echo "========================================="
echo "  routing-delegation tests: $PASS passed, $FAIL failed"
echo "========================================="

if [[ "$PASS" -ne "${TEST_ROUTING_DELEGATION_EXPECTED_PASS:-0}" ]]; then
    echo "  FAIL: assertion-count drift (expected ${TEST_ROUTING_DELEGATION_EXPECTED_PASS:-0}, got $PASS)"
    FAIL=$((FAIL+1))
fi
[[ $FAIL -eq 0 ]]
