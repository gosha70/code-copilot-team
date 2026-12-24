#!/usr/bin/env bash
# test-ui-harness.sh — #239 (increment C3 of #190 §6) T4: the harness
# answers the driver's frozen criteria.
#
# Two layers, both asserting the artifact the runner REALLY writes:
#   1. feedback.ts composition rules, exercised directly (the browser
#      paths cannot run without Playwright, so the composition is where
#      their artifact shape is provable).
#   2. End-to-end runs of runner.ts under tsx for every path reachable
#      WITHOUT Playwright — which is precisely the degraded family this
#      increment exists to fix, plus the agent-critic refusal.
#
# Run from the repo root: bash tests/test-ui-harness.sh

set -uo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=/dev/null
source "$SCRIPT_DIR/test-counts.env"
SRC="$REPO_DIR/shared/templates/ui-harness/harness/src"

PASS=0; FAIL=0
assert_eq() {
    local name="$1" expected="$2" actual="$3"
    if [[ "$expected" == "$actual" ]]; then PASS=$((PASS+1)); echo "  PASS: $name";
    else FAIL=$((FAIL+1)); echo "  FAIL: $name (expected '$expected', got '$actual')"; fi
}
assert_contains() {
    local name="$1" haystack="$2" needle="$3"
    if echo "$haystack" | grep -qF "$needle"; then PASS=$((PASS+1)); echo "  PASS: $name";
    else FAIL=$((FAIL+1)); echo "  FAIL: $name (expected to contain '$needle')"; fi
}

if ! command -v npx >/dev/null 2>&1 || ! npx tsx --version >/dev/null 2>&1; then
    echo "  SKIP: tsx unavailable — the harness suite needs node/tsx"
    echo "ui-harness tests: 0 passed, 0 failed (skipped)"
    exit 0
fi

echo "=== ui-harness tests (#239 C3 T4) ==="

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

# The driver's frozen request: two criteria with their statement_sha.
cat > "$TMP/request.json" << 'JSON'
{
  "criteria": [
    {"fr": "FR-12", "statement_sha": "sha256:aaaa", "criterion": "The empty state renders a single primary CTA."},
    {"fr": "FR-13", "statement_sha": "sha256:bbbb", "criterion": "The nav collapses below 768px."}
  ],
  "url": "http://127.0.0.1:8781/",
  "designMdPath": "DESIGN.md"
}
JSON

# ── 1. Composition rules ──────────────────────────────────────
run_unit() {  # <ts-body> -> stdout
    cat > "$TMP/unit.ts" << TSEOF
import { loadRequest, uniformCriteria, adoptCriticVerdicts, composeFeedback } from '$SRC/feedback.ts';
const req = loadRequest('$TMP/request.json')!;
$1
TSEOF
    ( cd "$TMP" && npx tsx "$TMP/unit.ts" 2>&1 )
}

OUT=$(run_unit "console.log(JSON.stringify(uniformCriteria(req, 'skip', 'why')));")
assert_eq "uniformCriteria answers every frozen criterion" "2" "$(jq 'length' <<< "$OUT")"
assert_eq "…echoing the driver's fr" "FR-12" "$(jq -r '.[0].fr' <<< "$OUT")"
assert_eq "…and its statement_sha" "sha256:aaaa" "$(jq -r '.[0].statement_sha' <<< "$OUT")"
assert_eq "…with the caller's verdict" "skip" "$(jq -r '.[1].verdict' <<< "$OUT")"

# Identity is the HARNESS's: a critic's invented fr/sha is discarded.
OUT=$(run_unit "console.log(JSON.stringify(adoptCriticVerdicts(req, [{verdict:'pass',evidence:'e1',fr:'FR-999',statement_sha:'sha256:forged',criterion:'invented'},{verdict:'fail',evidence:'e2'}])));")
assert_eq "critic verdicts are adopted positionally" "pass" "$(jq -r '.[0].verdict' <<< "$OUT")"
assert_eq "a critic-supplied fr is DISCARDED" "FR-12" "$(jq -r '.[0].fr' <<< "$OUT")"
assert_eq "a critic-supplied statement_sha is DISCARDED" "sha256:aaaa" "$(jq -r '.[0].statement_sha' <<< "$OUT")"
assert_eq "a critic-supplied criterion text is DISCARDED" "The empty state renders a single primary CTA." "$(jq -r '.[0].criterion' <<< "$OUT")"

# Cardinality is EXACT in both directions: a short answer must not be
# padded and a long one must not be truncated or have extras ignored.
for bad in "[{verdict:'pass',evidence:'e'}]" \
           "[{verdict:'pass',evidence:'e'},{verdict:'pass',evidence:'e'},{verdict:'pass',evidence:'e'}]" \
           "[]" \
           "[{verdict:'pass',evidence:'e'},{verdict:'skip',evidence:'e'}]" \
           "'not-an-array'" \
           "[{verdict:'pass',evidence:'e'},{verdict:'unreached',evidence:'e'}]"; do
    OUT=$(run_unit "console.log(JSON.stringify(adoptCriticVerdicts(req, $bad)));")
    assert_eq "a critic answer that does not line up is refused: $bad" "null" "$OUT"
done

OUT=$(run_unit "console.log(JSON.stringify(adoptCriticVerdicts(req, [{verdict:'pass',evidence:'e1'},{verdict:'fail',evidence:'e2'}])!.length));")
assert_eq "an exactly-sized answer is adopted (2 for 2)" "2" "$OUT"

# passed is DERIVED, never taken from the caller.
OUT=$(run_unit "console.log(JSON.stringify(composeFeedback({passed:true, mode:'degraded', skipped:['critic'], source:'s', critiqueSummary:'c', criteria: uniformCriteria(req,'skip','why')})));")
assert_eq "a claimed pass beside skipped criteria is derived to false" "false" "$(jq -r '.passed' <<< "$OUT")"
OUT=$(run_unit "console.log(JSON.stringify(composeFeedback({passed:true, mode:'full', source:'s', critiqueSummary:'c', criteria: uniformCriteria(req,'unreached','why')})));")
assert_eq "a claimed pass beside unreached criteria is derived to false" "false" "$(jq -r '.passed' <<< "$OUT")"
OUT=$(run_unit "console.log(JSON.stringify(composeFeedback({passed:false, mode:'full', source:'s', critiqueSummary:'c', criteria: uniformCriteria(req,'pass','ok')})));")
assert_eq "all-pass criteria derive passed=true" "true" "$(jq -r '.passed' <<< "$OUT")"

# Cross-field rules the driver's gate also enforces.
OUT=$(run_unit "try { composeFeedback({passed:true, mode:'full', skipped:['critic'], source:'s', critiqueSummary:'c'}); } catch (e) { console.log((e as Error).message); }")
assert_contains "full mode cannot declare skipped checks" "$OUT" "cannot declare skipped checks"
OUT=$(run_unit "try { composeFeedback({passed:true, mode:'degraded', source:'s', critiqueSummary:'c'}); } catch (e) { console.log((e as Error).message); }")
assert_contains "degraded mode must name what was skipped" "$OUT" "must name what was skipped"
OUT=$(run_unit "try { composeFeedback({passed:false, mode:'full', source:'s', critiqueSummary:'c', criteria: uniformCriteria(req,'skip','why')}); } catch (e) { console.log((e as Error).message); }")
assert_contains "a skip verdict is illegal in full mode" "$OUT" "only legal when the run is degraded"

# A malformed request is an ERROR, not a silent fallback to "no criteria".
echo '{"criteria": []}' > "$TMP/empty.json"
OUT=$( cd "$TMP" && npx tsx -e "import {loadRequest} from '$SRC/feedback.ts'; try { loadRequest('$TMP/empty.json'); } catch (e) { console.log((e as Error).message); }" 2>&1 )
assert_contains "an empty request is refused" "$OUT" "carries no criteria"
echo '{"criteria": [{"fr": 12}]}' > "$TMP/bad.json"
OUT=$( cd "$TMP" && npx tsx -e "import {loadRequest} from '$SRC/feedback.ts'; try { loadRequest('$TMP/bad.json'); } catch (e) { console.log((e as Error).message); }" 2>&1 )
assert_contains "a malformed criterion entry is refused" "$OUT" "malformed criterion entry"

# ── 2. End-to-end runs (no Playwright on this host — the degraded family) ──
mk_project() {  # -> dir
    local d="$TMP/proj$RANDOM"
    mkdir -p "$d"
    printf '# Design\n\nAccent #0b5cff; one primary CTA per empty state.\n' > "$d/DESIGN.md"
    echo "$d"
}
run_harness_at() {  # <runner.ts> <dir> <extra-env...> ; sets RC and ART
    local runner="$1" d="$2"; shift 2
    RC=0
    ( cd "$d" && env OUT_DIR="$d/out" DESIGN_MD="$d/DESIGN.md" "$@" \
        npx tsx "$runner" > "$d/stdout.log" 2>&1 ) || RC=$?
    ART="$d/out/critique-feedback.json"
}
run_harness() {  # <dir> <extra-env...>
    local d="$1"; shift
    run_harness_at "$SRC/runner.ts" "$d" "$@"
}

# Serve a page so the degraded HTTP smoke can PASS.
node -e 'require("http").createServer((_,r)=>{r.writeHead(200);r.end("ok")}).listen(8781)' &
SMOKE_PID=$!
sleep 1

D=$(mk_project)
run_harness "$D" CRITIC=vision DEV_URL=http://127.0.0.1:8781 CCT_VISUAL_REQUEST="$TMP/request.json"
assert_eq "degraded run (no Playwright) writes an artifact" "yes" "$([[ -f "$ART" ]] && echo yes || echo no)"
assert_eq "the HTTP-smoke pass no longer reports passed:true" "false" "$(jq -r '.passed' "$ART")"
assert_eq "it declares degraded mode" "degraded" "$(jq -r '.mode' "$ART")"
assert_contains "and names what it skipped" "$(jq -c '.skipped' "$ART")" "screenshots"
assert_eq "every frozen criterion is answered" "2" "$(jq '.criteria | length' "$ART")"
assert_eq "…as skip, not pass" "skip" "$(jq -r '.criteria[0].verdict' "$ART")"
assert_eq "…keeping the driver's identity" "sha256:bbbb" "$(jq -r '.criteria[1].statement_sha' "$ART")"
assert_contains "…with the reason as evidence" "$(jq -r '.criteria[0].evidence' "$ART")" "no browser available"
assert_contains "the remedy is actionable" "$(jq -r '.actionableFixes[0]' "$ART")" "harness:init"

kill "$SMOKE_PID" 2>/dev/null; wait "$SMOKE_PID" 2>/dev/null

# Same path with a DEAD server: degraded AND the smoke fails.
D=$(mk_project)
run_harness "$D" CRITIC=vision DEV_URL=http://127.0.0.1:8799 CCT_VISUAL_REQUEST="$TMP/request.json"
assert_eq "degraded + dead server exits non-zero" "1" "$RC"
assert_eq "…and reports passed:false" "false" "$(jq -r '.passed' "$ART")"
assert_eq "…answering criteria unreached (the run aborted)" "unreached" "$(jq -r '.criteria[0].verdict' "$ART")"

# CRITIC=agent under a driver request: a capability gap. It refuses BY
# NAME and writes NO artifact — the ABSENCE of evidence is the honest
# signal, because this mode never evaluates anything. A red artifact
# would imply it did; T7 owns how the driver reads artifacts from
# non-zero exits, and this boundary must stay unmistakable.
D=$(mk_project)
run_harness "$D" CRITIC=agent DEV_URL=http://127.0.0.1:8799 CCT_VISUAL_REQUEST="$TMP/request.json"
assert_eq "agent critic under a driver request exits non-zero" "1" "$RC"
assert_eq "…and writes NO feedback artifact" "absent" "$([[ -f "$ART" ]] && echo present || echo absent)"
assert_contains "…refusing by name" "$(cat "$D/stdout.log")" "CRITIC=agent cannot satisfy a driver-owned visual gate"
assert_contains "…explaining why it cannot satisfy the gate" "$(cat "$D/stdout.log")" "never writes a verdict"
assert_contains "…and naming the remedy" "$(cat "$D/stdout.log")" "CRITIC=vision"

# Missing DESIGN.md — a config error before any browser exists.
D=$(mk_project); rm -f "$D/DESIGN.md"
run_harness "$D" CRITIC=vision DEV_URL=http://127.0.0.1:8799 CCT_VISUAL_REQUEST="$TMP/request.json"
assert_eq "missing DESIGN.md exits non-zero" "1" "$RC"
assert_contains "…names the steering file" "$(jq -r '.critiqueSummary' "$ART")" "Missing steering file"
assert_eq "…and answers criteria unreached" "unreached" "$(jq -r '.criteria[0].verdict' "$ART")"

# ── 3. The three fail-fast sites, EXECUTED ────────────────────
# These abort in a run that DID launch a browser, so they are the paths
# where `unreached` (not `skip`) is the honest answer. Playwright is not
# installed here, so the run gets a STUB one: enough of the surface the
# runner and audit/rubric touch to drive each fail() site independently.
# Without this the three sites have no execution coverage at all —
# removing an `unreached` from one of them would break nothing.
mk_browser_project() {  # <goto|axe|rubric> -> dir
    local mode="$1" d="$TMP/browser-$mode$RANDOM"
    mkdir -p "$d/node_modules/playwright" "$d/node_modules/@axe-core/playwright" "$d/src"
    printf '# Design\n\nAccent #0b5cff; one primary CTA per empty state.\n' > "$d/DESIGN.md"
    # Node resolves bare specifiers from the IMPORTING module's directory,
    # so the harness sources must live inside the fixture for its
    # node_modules stubs to be found at all.
    cp "$SRC"/*.ts "$d/src/"
    cat > "$d/node_modules/playwright/index.js" << STUBEOF
import * as fs from 'node:fs';
const MODE = '$mode';
let currentUrl = 'about:blank';
const page = {
  setViewportSize: async () => {},
  // #573: every URL asked for is logged, so a test can prove nothing was
  // requested from the phase base. STUB_MISSING (csv of URLs) answers
  // STUB_STATUS, 404 unless set; a URL under STUB_DEAD_PREFIX cannot be
  // reached at all; STUB_REDIRECT ('<from> <to>') lands on another URL,
  // which page.url() then reports, as Playwright's does.
  goto: async (url) => {
    fs.appendFileSync('$d/goto.log', url + '\n');
    if (MODE === 'goto') throw new Error('stub: navigation refused');
    if (process.env.STUB_DEAD_PREFIX && url.startsWith(process.env.STUB_DEAD_PREFIX)) throw new Error('stub: unreachable');
    const [from, to] = (process.env.STUB_REDIRECT || '').split(' ');
    currentUrl = from === url ? to : url;
    const missing = (process.env.STUB_MISSING || '').split(',').filter(Boolean);
    return { status: () => (missing.includes(url) ? Number(process.env.STUB_STATUS || 404) : 200) };
  },
  url: () => currentUrl,
  waitForTimeout: async () => {},
  // Real Playwright WRITES the file; the runner then reads it back to
  // build the critic payload, so a no-op stub would crash the run before
  // the critic paths are reached.
  // #572: STUB_SHOT_PNG names a real PNG to copy, so parity can decode it.
  screenshot: async ({ path }) => {
    if (process.env.STUB_SHOT_PNG) fs.copyFileSync(process.env.STUB_SHOT_PNG, path);
    else fs.writeFileSync(path, 'stub-png');
  },
  // NO-LANDMARKS is one of the rubric's two HARD fails (LEFT-STRIP and
  // friends are advisory and would not abort the run).
  evaluate: async () => (MODE === 'rubric'
    ? ['NO-LANDMARKS: missing semantic landmarks (main/nav/header/aside).']
    : []),
};
export const chromium = { launch: async () => {
  fs.appendFileSync('$d/launch.log', 'launched\n');
  return { newPage: async () => page, close: async () => {} };
} };
export default { chromium };
STUBEOF
    printf '{"name":"playwright","version":"0.0.0-stub","type":"module","main":"index.js"}\n' \
        > "$d/node_modules/playwright/package.json"
    cat > "$d/node_modules/@axe-core/playwright/index.js" << STUBEOF
const MODE = '$mode';
class AxeBuilder {
  constructor() {}
  withTags() { return this; }
  async analyze() {
    return MODE === 'axe'
      ? { violations: [{ id: 'color-contrast', impact: 'critical', help: 'Elements must have sufficient contrast',
                         helpUrl: 'https://x/', nodes: [{ target: ['.cta'] }] }] }
      : { violations: [] };
  }
}
export default AxeBuilder;
STUBEOF
    printf '{"name":"@axe-core/playwright","version":"0.0.0-stub","type":"module","main":"index.js"}\n' \
        > "$d/node_modules/@axe-core/playwright/package.json"
    echo "$d"
}

for case in "goto:would not load:" \
            "axe:the a11y gate failed:color-contrast" \
            "rubric:the anti-slop rubric failed:NO-LANDMARKS"; do
    mode="${case%%:*}"; rest="${case#*:}"; want="${rest%%:*}"; detail="${rest#*:}"
    D=$(mk_browser_project "$mode")
    run_harness_at "$D/src/runner.ts" "$D" CRITIC=vision DEV_URL=http://127.0.0.1:8799 CCT_VISUAL_REQUEST="$TMP/request.json"
    assert_eq "fail-fast [$mode]: exits non-zero" "1" "$RC"
    assert_eq "fail-fast [$mode]: mode is honestly full (a browser ran)" "full" "$(jq -r '.mode' "$ART")"
    assert_eq "fail-fast [$mode]: declares nothing skipped" "0" "$(jq '.skipped | length' "$ART")"
    assert_eq "fail-fast [$mode]: every criterion is unreached" "unreached" "$(jq -r '.criteria[0].verdict' "$ART")"
    assert_eq "fail-fast [$mode]: …all of them" "2" "$(jq '[.criteria[] | select(.verdict == "unreached")] | length' "$ART")"
    assert_eq "fail-fast [$mode]: passed is false" "false" "$(jq -r '.passed' "$ART")"
    assert_contains "fail-fast [$mode]: evidence names the abort" "$(jq -r '.criteria[0].evidence' "$ART")" "$want"
    # …and the CONCRETE failure travels with it: a generic "the gate
    # failed" tells the operator nothing, and the driver's park message
    # reads per-criterion evidence (FR-7).
    [[ -n "$detail" ]] && assert_contains "fail-fast [$mode]: evidence carries the actual failure detail" \
        "$(jq -r '.criteria[0].evidence' "$ART")" "$detail"
    assert_eq "fail-fast [$mode]: identity is still the driver's" "sha256:aaaa" "$(jq -r '.criteria[0].statement_sha' "$ART")"
    rm -rf "$D"
done

# The driver's request OUTRANKS ambient env: an operator's stale DEV_URL
# or DESIGN_MD must not redirect a driver-owned run (FR-11/FR-12).
cat > "$TMP/request-alt.json" << JSONEOF
{
  "criteria": [{"fr": "FR-12", "statement_sha": "sha256:aaaa", "criterion": "The empty state renders a single primary CTA."}],
  "url": "http://127.0.0.1:8781/",
  "designMdPath": "$TMP/driver-design.md"
}
JSONEOF
printf '# Driver-owned design bar\n' > "$TMP/driver-design.md"

node -e 'require("http").createServer((_,r)=>{r.writeHead(200);r.end("ok")}).listen(8781)' &
SMOKE_PID=$!
sleep 1
D=$(mk_project)
# Ambient DEV_URL points at a DEAD port and DESIGN_MD at a file that does
# not exist; the request points both at live/real ones. If env won, the
# smoke would fail and the run would abort on the missing design file.
run_harness "$D" CRITIC=vision DEV_URL=http://127.0.0.1:8799 DESIGN_MD="$D/nope.md" \
    CCT_VISUAL_REQUEST="$TMP/request-alt.json"
assert_eq "the request's url wins over ambient DEV_URL" "skip" "$(jq -r '.criteria[0].verdict' "$ART")"
assert_contains "…so the smoke reached the live server" "$(jq -r '.critiqueSummary' "$ART")" "HTTP smoke PASS"
assert_contains "…and the request's designMdPath was used, not the missing ambient one" \
    "$(cat "$D/stdout.log")" "HTTP smoke PASS"
rm -rf "$D"
kill "$SMOKE_PID" 2>/dev/null; wait "$SMOKE_PID" 2>/dev/null

# (3) The agent refusal must never leave a STALE PASS behind: a previous
# run's artifact is cleared before anything else happens.
D=$(mk_project)
mkdir -p "$D/out"
cat > "$D/out/critique-feedback.json" << 'STALEEOF'
{"passed": true, "mode": "full", "skipped": [], "source": "PREVIOUS RUN", "critiqueSummary": "stale pass", "actionableFixes": [], "criteria": []}
STALEEOF
run_harness "$D" CRITIC=agent DEV_URL=http://127.0.0.1:8799 CCT_VISUAL_REQUEST="$TMP/request.json"
assert_eq "agent refusal REMOVES a stale PASS rather than leaving it readable" "absent" \
    "$([[ -f "$ART" ]] && echo present || echo absent)"
assert_eq "…so no previous verdict survives the refusal" "0" \
    "$(ls "$D/out" 2>/dev/null | grep -c 'critique-feedback.json' || true)"
rm -rf "$D"

# ── 4. The critic-side skips, reached through a CLEAN browser run ──
# These need a browser to reach at all (screenshots and the rubric run
# first), so without the stub they have no execution coverage — and both
# used to report `passed: true` for a critique that never happened.
D=$(mk_browser_project clean)
run_harness_at "$D/src/runner.ts" "$D" CRITIC=vision DEV_URL=http://127.0.0.1:8799 CCT_VISUAL_REQUEST="$TMP/request.json"
assert_eq "no API key: exits 0 (the gate, not the harness, decides)" "0" "$RC"
assert_eq "no API key: passed is NOT true (the critique never ran)" "false" "$(jq -r '.passed' "$ART")"
assert_eq "no API key: mode is degraded" "degraded" "$(jq -r '.mode' "$ART")"
assert_eq "no API key: only the critic is skipped" "critic" "$(jq -r '.skipped[0]' "$ART")"
assert_eq "no API key: criteria are skip, not pass" "skip" "$(jq -r '.criteria[0].verdict' "$ART")"
assert_contains "no API key: the remedy names the key" "$(jq -r '.actionableFixes[0]' "$ART")" "ANTHROPIC_API_KEY"
rm -rf "$D"

# A failing vision CALL is the same class of hole — it also reported a
# pass. Point the critic at a dead endpoint with a key present.
D=$(mk_browser_project clean)
run_harness_at "$D/src/runner.ts" "$D" CRITIC=vision DEV_URL=http://127.0.0.1:8799 \
    ANTHROPIC_API_KEY=stub-key VISION_API_URL=http://127.0.0.1:8798/dead \
    CCT_VISUAL_REQUEST="$TMP/request.json"
assert_eq "vision call failure: passed is NOT true" "false" "$(jq -r '.passed' "$ART")"
assert_eq "vision call failure: mode is degraded" "degraded" "$(jq -r '.mode' "$ART")"
assert_eq "vision call failure: criteria are skip" "skip" "$(jq -r '.criteria[0].verdict' "$ART")"
assert_contains "vision call failure: names the failure" "$(jq -r '.critiqueSummary' "$ART")" "Vision call failed"
rm -rf "$D"

# WITHOUT a request the harness stays usable standalone: well-formed
# artifact, no criteria, and `passed` is then the caller's own claim.
D=$(mk_project)
run_harness "$D" CRITIC=vision DEV_URL=http://127.0.0.1:8799
assert_eq "standalone (no request) still writes an artifact" "yes" "$([[ -f "$ART" ]] && echo yes || echo no)"
assert_eq "…with an empty criteria list" "0" "$(jq '.criteria | length' "$ART")"
assert_eq "…and still declares a mode" "degraded" "$(jq -r '.mode' "$ART")"

# ── 5. Local consistency (#573) ───────────────────────────────
# 5a. The composition rules, directly on feedback.ts.
run_lc_unit() {  # <ts-body> -> stdout
    cat > "$TMP/lc-unit.ts" << TSEOF
import { adoptLocalFindings, composeFeedback } from '$SRC/feedback.ts';
const routes = [{ route: '/', state: 'compared' as const, before: 'b.png', after: 'a.png' }, { route: '/new', state: 'new' as const }];
const lc = (status: any, findings: any[] = []) => ({ status, reason: 'r', routes, findings });
const base = { passed: true, mode: 'full' as const, source: 's', critiqueSummary: 'c' };
$1
TSEOF
    ( cd "$TMP" && npx tsx "$TMP/lc-unit.ts" 2>&1 )
}

OUT=$(run_lc_unit "console.log(JSON.stringify(adoptLocalFindings(routes, [{route:'/', severity:'High', finding:'f', designChange:false, extra:'x'}])));")
assert_eq "local findings: a well-formed answer is adopted" "1" "$(jq 'length' <<< "$OUT")"
assert_eq "local findings: …keeping only the four fields" '["designChange","finding","route","severity"]' "$(jq -c '.[0] | keys' <<< "$OUT")"
OUT=$(run_lc_unit "console.log(JSON.stringify(adoptLocalFindings(routes, [])));")
assert_eq "local findings: an empty list is adopted (no inconsistency)" "[]" "$OUT"
for bad in "'not-a-list'" "{}" "[null]" \
           "[{route:'/nope', severity:'High', finding:'f', designChange:false}]" \
           "[{route:'/new', severity:'High', finding:'f', designChange:false}]" \
           "[{route:'/', severity:'Critical', finding:'f', designChange:false}]" \
           "[{route:'/', severity:'High', finding:'  ', designChange:false}]" \
           "[{route:'/', severity:'High', finding:'f', designChange:'true'}]"; do
    OUT=$(run_lc_unit "console.log(JSON.stringify(adoptLocalFindings(routes, $bad)));")
    assert_eq "local findings: an answer that cannot be placed is refused: $bad" "null" "$OUT"
done

OUT=$(run_lc_unit "console.log(JSON.stringify(composeFeedback(base)));")
assert_eq "compose: no localConsistency given → no key written" "false" "$(jq 'has("localConsistency")' <<< "$OUT")"
OUT=$(run_lc_unit "console.log(JSON.stringify(composeFeedback({...base, localConsistency: lc('checked')})));")
assert_eq "compose: checked with no finding keeps passed" "true" "$(jq -r '.passed' <<< "$OUT")"
OUT=$(run_lc_unit "console.log(JSON.stringify(composeFeedback({...base, localConsistency: lc('checked', [{route:'/', severity:'High', finding:'f', designChange:false}])})));")
assert_eq "compose: a High finding fails the run" "false" "$(jq -r '.passed' <<< "$OUT")"
assert_eq "compose: …and is in actionableFixes with its severity and route" "[High] Local consistency /: f" "$(jq -r '.actionableFixes[0]' <<< "$OUT")"
OUT=$(run_lc_unit "console.log(JSON.stringify(composeFeedback({...base, localConsistency: lc('checked', [{route:'/', severity:'Blocker', finding:'f', designChange:false}])})));")
assert_eq "compose: a Blocker finding fails the run" "false" "$(jq -r '.passed' <<< "$OUT")"
OUT=$(run_lc_unit "console.log(JSON.stringify(composeFeedback({...base, localConsistency: lc('checked', [{route:'/', severity:'High', finding:'f', designChange:true}])})));")
assert_eq "compose: a High designChange does not fail the run" "true" "$(jq -r '.passed' <<< "$OUT")"
assert_eq "compose: …and stays out of actionableFixes" "0" "$(jq '.actionableFixes | length' <<< "$OUT")"
OUT=$(run_lc_unit "console.log(JSON.stringify(composeFeedback({...base, localConsistency: lc('checked', [{route:'/', severity:'Medium', finding:'m', designChange:false},{route:'/', severity:'Nitpick', finding:'n', designChange:false}])})));")
assert_eq "compose: Medium and Nitpick findings do not fail the run" "true" "$(jq -r '.passed' <<< "$OUT")"
assert_eq "compose: …and both reach actionableFixes" "2" "$(jq '.actionableFixes | length' <<< "$OUT")"
OUT=$(run_lc_unit "console.log(JSON.stringify(composeFeedback({...base, localConsistency: lc('unjudged')})));")
assert_eq "compose: an unjudged item fails the run" "false" "$(jq -r '.passed' <<< "$OUT")"
OUT=$(run_lc_unit "console.log(JSON.stringify(composeFeedback({...base, localConsistency: lc('skipped')})));")
assert_eq "compose: a skipped item keeps passed" "true" "$(jq -r '.passed' <<< "$OUT")"
OUT=$(run_lc_unit "try { composeFeedback({...base, localConsistency: lc('checked'), criteria: [{fr:'FR-1', statement_sha:'s', criterion:'c', verdict:'pass', evidence:'e'}]}); } catch (e) { console.log((e as Error).message); }")
assert_contains "compose: localConsistency beside driver criteria is refused" "$OUT" "beside driver criteria"
OUT=$(run_lc_unit "try { composeFeedback({...base, localConsistency: lc('pending')}); } catch (e) { console.log((e as Error).message); }")
assert_contains "compose: a pending item is refused in the feedback artifact" "$OUT" "belongs in the request"
for st in skipped not-applicable unjudged; do
    OUT=$(run_lc_unit "try { composeFeedback({...base, localConsistency: lc('$st', [{route:'/', severity:'High', finding:'f', designChange:false}])}); } catch (e) { console.log((e as Error).message); }")
    assert_contains "compose: a $st item carrying a finding is refused" "$OUT" "cannot carry findings"
done

# 5b. End to end: the stub browser, and a local stub of the vision endpoint
# that saves each request body and answers with the text in VISION_ANSWER.
VISION_BODY="$TMP/vision-body.json"
VISION_ANSWER="$TMP/vision-answer.txt"
BASE=http://127.0.0.1:8783   # never dialled: the stub browser answers it
node -e '
const fs = require("fs"); const [body, answer] = process.argv.slice(1);
require("http").createServer((q, r) => {
  let b = ""; q.on("data", (c) => (b += c));
  q.on("end", () => {
    fs.writeFileSync(body, b);
    r.writeHead(200, { "content-type": "application/json" });
    r.end(JSON.stringify({ content: [{ type: "text", text: fs.readFileSync(answer, "utf8") }] }));
  });
}).listen(8782, "127.0.0.1");' "$VISION_BODY" "$VISION_ANSWER" &
VISION_PID=$!
sleep 1

set_answer() { printf '%s' "$1" > "$VISION_ANSWER"; }
run_local() {  # <dir> <extra-env...> — vision critic against the stub endpoint
    local d="$1"; shift
    rm -f "$VISION_BODY"
    run_harness_at "$d/src/runner.ts" "$d" CRITIC=vision DEV_URL=http://127.0.0.1:8799 \
        ANTHROPIC_API_KEY=stub-key VISION_API_URL=http://127.0.0.1:8782/v1/messages "$@"
}
images_sent() { jq '[.messages[0].content[] | select(.type == "image")] | length' "$VISION_BODY"; }
texts_sent() { jq -r '.messages[0].content[] | select(.type == "text") | .text' "$VISION_BODY"; }
PASS_ANSWER='{"passed": true, "critiqueSummary": "ok", "actionableFixes": []}'
local_answer() {  # <findings-json> -> a passing answer carrying those findings
    printf '{"passed": true, "critiqueSummary": "ok", "actionableFixes": [], "localConsistency": %s}' "$1"
}

# FR-2: without CHANGED_ROUTES the run is the one made before #573.
D=$(mk_browser_project clean)
set_answer "$PASS_ANSWER"
run_local "$D"
assert_eq "FR-2: exits 0" "0" "$RC"
assert_eq "FR-2: no before/ directory" "absent" "$([[ -e "$D/out/before" ]] && echo present || echo absent)"
assert_eq "FR-2: the artifact has today's keys only" \
    '["actionableFixes","criteria","critiqueSummary","mode","passed","skipped","source"]' "$(jq -c 'keys' "$ART")"
IMAGES_TODAY=$(images_sent)
assert_eq "FR-2: the request carries today's images (one per after shot)" "3" "$IMAGES_TODAY"
assert_eq "FR-2: …and no label text beside the prompt" "1" "$(jq '[.messages[0].content[] | select(.type == "text")] | length' "$VISION_BODY")"
assert_eq "FR-2: …and no local-consistency instructions" "0" "$(texts_sent | grep -c 'LOCAL CONSISTENCY' || true)"
rm -rf "$D"

# FR-2, FR-4: a run that does not use the item leaves before/ as it found it,
# even a file under a name the harness itself would write.
D=$(mk_browser_project clean)
mkdir -p "$D/out/before"; echo mine > "$D/out/before/mine.png"; echo mine > "$D/out/before/___1440.png"
run_local "$D"
assert_eq "FR-2: before/ is left alone when CHANGED_ROUTES is unset" "___1440.png mine.png" "$(ls "$D/out/before" 2>/dev/null | LC_ALL=C sort | xargs)"
rm -rf "$D"
D=$(mk_browser_project clean)
mkdir -p "$D/out/before"; echo mine > "$D/out/before/mine.png"; echo mine > "$D/out/before/___1440.png"
run_harness_at "$D/src/runner.ts" "$D" CRITIC=vision DEV_URL=http://127.0.0.1:8799 \
    CHANGED_ROUTES=/ BASE_URL="$BASE" CCT_VISUAL_REQUEST="$TMP/request.json"
assert_eq "FR-4: before/ is left alone in a driver run" "___1440.png mine.png" "$(ls "$D/out/before" 2>/dev/null | LC_ALL=C sort | xargs)"
rm -rf "$D"

D=$(mk_browser_project clean)
run_harness_at "$D/src/runner.ts" "$D" CRITIC=agent DEV_URL=http://127.0.0.1:8799
assert_eq "FR-2: the agent request has today's keys only" '["advisoryFlags","designMdPath","screenshots"]' \
    "$(jq -c 'keys' "$D/out/critique-request.json")"
rm -rf "$D"

# FR-3: each refusal stops the run before a browser is launched.
for case in "CHANGED_ROUTES=/reports BASE_URL=$BASE|CHANGED_ROUTES names /reports|ROUTES" \
            "CHANGED_ROUTES=/|BASE_URL is empty|BASE_URL" \
            "PHASE_SCOPE=restyle|PHASE_SCOPE=restyle|PHASE_SCOPE=redesign"; do
    envs="${case%%|*}"; rest="${case#*|}"; want="${rest%%|*}"; remedy="${rest#*|}"
    D=$(mk_browser_project clean)
    # shellcheck disable=SC2086
    run_local "$D" $envs
    assert_eq "FR-3 [$envs]: exits non-zero" "1" "$RC"
    assert_contains "FR-3 [$envs]: names the variable" "$(jq -r '.critiqueSummary' "$ART")" "$want"
    assert_contains "FR-3 [$envs]: names the remedy" "$(jq -r '.actionableFixes[0]' "$ART")" "$remedy"
    assert_eq "FR-3 [$envs]: no browser was launched" "absent" "$([[ -f "$D/launch.log" ]] && echo present || echo absent)"
    rm -rf "$D"
done

# FR-4: a driver run ignores the three, says so once, and writes today's artifact.
D=$(mk_browser_project clean)
run_harness_at "$D/src/runner.ts" "$D" CRITIC=vision DEV_URL=http://127.0.0.1:8799 \
    CHANGED_ROUTES=/ BASE_URL="$BASE" PHASE_SCOPE=bogus CCT_VISUAL_REQUEST="$TMP/request.json"
assert_eq "FR-4: the driver run proceeds as today (no API key → exit 0)" "0" "$RC"
assert_eq "FR-4: one warning line names the ignored variables" "1" "$(grep -c 'ignored under a driver request' "$D/stdout.log")"
assert_eq "FR-4: the artifact has today's keys only" \
    '["actionableFixes","criteria","critiqueSummary","mode","passed","skipped","source"]' "$(jq -c 'keys' "$ART")"
assert_eq "FR-4: nothing was requested from the base" "0" "$(grep -c "$BASE" "$D/goto.log" || true)"
rm -rf "$D"

# A compared route; a stale before/ image from an earlier run is removed (FR-7).
D=$(mk_browser_project clean)
mkdir -p "$D/out/before"; echo stale > "$D/out/before/_old__1440.png"
echo mine > "$D/out/before/mine.png"; echo mine > "$D/out/before/notes.md"
set_answer "$(local_answer '[]')"
run_local "$D" CHANGED_ROUTES=/ BASE_URL="$BASE"
assert_eq "compared: exits 0 with no finding" "0" "$RC"
assert_eq "compared: the before image exists" "yes" "$([[ -f "$D/out/before/___1440.png" ]] && echo yes || echo no)"
assert_eq "FR-7: a stale before/ image is removed" "absent" "$([[ -e "$D/out/before/_old__1440.png" ]] && echo present || echo absent)"
assert_eq "FR-7: …and only the harness's own files are" "___1440.png mine.png notes.md" "$(ls "$D/out/before" | LC_ALL=C sort | xargs)"
assert_eq "compared: the base was rendered at the widest breakpoint" "1" "$(grep -c "^$BASE/\$" "$D/goto.log")"
assert_eq "compared: the request holds one more image than without CHANGED_ROUTES" "$((IMAGES_TODAY + 1))" "$(images_sent)"
assert_contains "compared: the before image is labelled" "$(texts_sent)" "route / @ 1440px — BEFORE"
assert_contains "compared: the after image is labelled" "$(texts_sent)" "route / @ 1440px — AFTER"
assert_contains "compared: the critic is asked to compare with the neighbours" "$(texts_sent)" "spacing rhythm"
assert_eq "compared: the item is checked" "checked" "$(jq -r '.localConsistency.status' "$ART")"
assert_eq "compared: the route is recorded compared" "compared" "$(jq -r '.localConsistency.routes[0].state' "$ART")"
assert_eq "compared: passed is true" "true" "$(jq -r '.passed' "$ART")"
rm -rf "$D"

# FR-10: more compared routes than the after-image limit — every pair is
# sent and no other after image is.
D=$(mk_browser_project clean)
set_answer "$(local_answer '[]')"
MANY=/a,/b,/c,/d,/e,/f,/g
run_local "$D" ROUTES="$MANY" CHANGED_ROUTES="$MANY" BASE_URL="$BASE"
assert_eq "seven compared: exits 0" "0" "$RC"
assert_eq "seven compared: the request holds the seven pairs only" "14" "$(images_sent)"
assert_eq "seven compared: each pair is labelled" "7" "$(texts_sent | grep -c -- '— BEFORE' || true)"
rm -rf "$D"

# A route the base answers with 404 is new: no before image, today's request.
D=$(mk_browser_project clean)
set_answer "$PASS_ANSWER"
run_local "$D" ROUTES=/,/reports CHANGED_ROUTES=/reports BASE_URL="$BASE" STUB_MISSING="$BASE/reports"
assert_eq "new route: exits 0" "0" "$RC"
assert_eq "new route: the item is not-applicable" "not-applicable" "$(jq -r '.localConsistency.status' "$ART")"
assert_eq "new route: the route is recorded new" "new" "$(jq -r '.localConsistency.routes[0].state' "$ART")"
assert_eq "new route: no before image" "0" "$(find "$D/out" -path '*/before/*' -type f | wc -l | tr -d ' ')"
assert_eq "new route: the request is today's (no added image)" "6" "$(images_sent)"
rm -rf "$D"

# 410 says the same as 404.
D=$(mk_browser_project clean)
run_local "$D" ROUTES=/,/reports CHANGED_ROUTES=/reports BASE_URL="$BASE" STUB_MISSING="$BASE/reports" STUB_STATUS=410
assert_eq "new route (410): exits 0" "0" "$RC"
assert_eq "new route (410): the route is recorded new" "new" "$(jq -r '.localConsistency.routes[0].state' "$ART")"
rm -rf "$D"

# Any other error status is a base that did not answer: the run fails, it
# does not call the route new and pass with nothing compared.
for status in 401 403 500 503; do
    D=$(mk_browser_project clean)
    set_answer "$PASS_ANSWER"
    run_local "$D" CHANGED_ROUTES=/ BASE_URL="$BASE" STUB_MISSING="$BASE/" STUB_STATUS="$status"
    assert_eq "base answers $status: exits non-zero" "1" "$RC"
    assert_eq "base answers $status: passed is false" "false" "$(jq -r '.passed' "$ART")"
    assert_contains "base answers $status: names BASE_URL" "$(jq -r '.critiqueSummary' "$ART")" "BASE_URL=$BASE"
    assert_contains "base answers $status: names the status" "$(jq -r '.critiqueSummary' "$ART")" "HTTP $status"
    rm -rf "$D"
done

# A base that lands on another address was not asked about the route: another
# path (a sign-in page) or another origin (the app's own configured address).
for target in "$BASE/login" "http://127.0.0.1:8799/private"; do
    D=$(mk_browser_project clean)
    set_answer "$(local_answer '[]')"
    run_local "$D" ROUTES=/private CHANGED_ROUTES=/private BASE_URL="$BASE" STUB_REDIRECT="$BASE/private $target"
    assert_eq "redirect to $target: exits non-zero" "1" "$RC"
    assert_contains "redirect to $target: names BASE_URL" "$(jq -r '.critiqueSummary' "$ART")" "BASE_URL=$BASE"
    assert_contains "redirect to $target: names where it landed" "$(jq -r '.critiqueSummary' "$ART")" "$target"
    rm -rf "$D"
done
# A trailing slash or a query the base adds is still the route.
D=$(mk_browser_project clean)
set_answer "$(local_answer '[]')"
run_local "$D" ROUTES=/private CHANGED_ROUTES=/private BASE_URL="$BASE" STUB_REDIRECT="$BASE/private $BASE/private/?tab=1"
assert_eq "redirect to a trailing slash: exits 0" "0" "$RC"
assert_eq "redirect to a trailing slash: the route is compared" "compared" "$(jq -r '.localConsistency.routes[0].state' "$ART")"
rm -rf "$D"

# A base that cannot be reached at all fails the run and names BASE_URL.
D=$(mk_browser_project clean)
run_local "$D" CHANGED_ROUTES=/ BASE_URL="$BASE" STUB_DEAD_PREFIX="$BASE"
assert_eq "unreachable base: exits non-zero" "1" "$RC"
assert_contains "unreachable base: names BASE_URL" "$(jq -r '.critiqueSummary' "$ART")" "BASE_URL=$BASE"
assert_eq "unreachable base: passed is false" "false" "$(jq -r '.passed' "$ART")"
rm -rf "$D"

# PHASE_SCOPE=redesign: nothing is asked of the base.
D=$(mk_browser_project clean)
set_answer "$PASS_ANSWER"
run_local "$D" CHANGED_ROUTES=/ BASE_URL="$BASE" PHASE_SCOPE=redesign
assert_eq "redesign: exits 0" "0" "$RC"
assert_eq "redesign: nothing was requested from the base" "0" "$(grep -c "$BASE" "$D/goto.log" || true)"
assert_eq "redesign: the item is skipped" "skipped" "$(jq -r '.localConsistency.status' "$ART")"
assert_contains "redesign: …with the reason" "$(jq -r '.localConsistency.reason' "$ART")" "redesign scope"
assert_eq "redesign: the request is today's" "$IMAGES_TODAY" "$(images_sent)"
rm -rf "$D"

# A High finding fails the run and reaches actionableFixes.
D=$(mk_browser_project clean)
set_answer "$(local_answer '[{"route": "/", "severity": "High", "finding": "the new card has a shadow its neighbours do not", "designChange": false}]')"
run_local "$D" CHANGED_ROUTES=/ BASE_URL="$BASE"
assert_eq "High finding: exits 1" "1" "$RC"
assert_eq "High finding: passed is false" "false" "$(jq -r '.passed' "$ART")"
assert_contains "High finding: it is in actionableFixes" "$(jq -r '.actionableFixes[]' "$ART")" \
    "[High] Local consistency /: the new card has a shadow its neighbours do not"
assert_eq "High finding: …and under findings" "1" "$(jq '.localConsistency.findings | length' "$ART")"
rm -rf "$D"

# A High designChange and a Medium finding are reported, not failed.
D=$(mk_browser_project clean)
set_answer "$(local_answer '[{"route": "/", "severity": "High", "finding": "new accent per DESIGN.md", "designChange": true}, {"route": "/", "severity": "Medium", "finding": "gap is 12px, neighbours use 16px", "designChange": false}]')"
run_local "$D" CHANGED_ROUTES=/ BASE_URL="$BASE"
assert_eq "designChange + Medium: exits 0" "0" "$RC"
assert_eq "designChange + Medium: passed is true" "true" "$(jq -r '.passed' "$ART")"
assert_eq "designChange + Medium: both are under findings" "2" "$(jq '.localConsistency.findings | length' "$ART")"
assert_eq "designChange + Medium: the designChange is not in actionableFixes" "0" \
    "$(jq '[.actionableFixes[] | select(startswith("[High]"))] | length' "$ART")"
assert_eq "designChange + Medium: the Medium is" "1" \
    "$(jq '[.actionableFixes[] | select(startswith("[Medium] Local consistency /"))] | length' "$ART")"
rm -rf "$D"

# A findings answer that cannot be placed, or none at all, is unjudged.
for answer in "$(local_answer '[{"route": "/nope", "severity": "High", "finding": "x", "designChange": false}]')" \
              "$PASS_ANSWER"; do
    D=$(mk_browser_project clean)
    set_answer "$answer"
    run_local "$D" CHANGED_ROUTES=/ BASE_URL="$BASE"
    assert_eq "refused findings answer: exits 1" "1" "$RC"
    assert_eq "refused findings answer: the item is unjudged" "unjudged" "$(jq -r '.localConsistency.status' "$ART")"
    assert_eq "refused findings answer: passed is false" "false" "$(jq -r '.passed' "$ART")"
    rm -rf "$D"
done

# No API key with a compared route: unjudged, never a pass.
D=$(mk_browser_project clean)
run_harness_at "$D/src/runner.ts" "$D" CRITIC=vision DEV_URL=http://127.0.0.1:8799 CHANGED_ROUTES=/ BASE_URL="$BASE"
assert_eq "no API key: the item is unjudged" "unjudged" "$(jq -r '.localConsistency.status' "$ART")"
assert_eq "no API key: passed is false" "false" "$(jq -r '.passed' "$ART")"
rm -rf "$D"

# FR-9: the agent critic's request file carries the pairs.
D=$(mk_browser_project clean)
run_harness_at "$D/src/runner.ts" "$D" CRITIC=agent DEV_URL=http://127.0.0.1:8799 CHANGED_ROUTES=/ BASE_URL="$BASE"
REQ="$D/out/critique-request.json"
assert_eq "agent request: exits 0" "0" "$RC"
assert_eq "agent request: the item is pending" "pending" "$(jq -r '.localConsistency.status' "$REQ")"
assert_eq "agent request: the route is compared" "compared" "$(jq -r '.localConsistency.routes[0].state' "$REQ")"
assert_eq "agent request: the before path is the captured file" "yes" "$([[ -f "$(jq -r '.localConsistency.routes[0].before' "$REQ")" ]] && echo yes || echo no)"
assert_eq "agent request: the after path is the after shot at the same breakpoint" \
    "$(jq -r '.screenshots[] | select(.label == "___1440") | .file' "$REQ")" "$(jq -r '.localConsistency.routes[0].after' "$REQ")"
rm -rf "$D"

# ── 6. Parity mode (#572) ─────────────────────────────────────
# 6a. The PNG reader, the writer and the pixel rule, directly on parity.ts.
# The fixtures were written by encoders that are not the harness's own
# (Pillow, and a hand-built one with all five scanline filters and two IDAT
# chunks); each pixel is checked against the formula that produced it.
FX="$TMP/parity-fixtures"
mkdir -p "$FX"
printf '%s' 'iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAYAAADED76LAAAAOklEQVR4nGNkYGBoUGAVqFdgFWBQYBVoRGezsCsI1LOzCjCwswo0srNiskEKcEqC2CAFOCVB7MFgBQCrBh3sNS/A3QAAAABJRU5ErkJggg==' | base64 -d > "$FX/rgba8.png"
printf '%s' 'iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAWklEQVR4nG3LMQqDQBCG0VdME8TWPhCwsbfOYmth7TlyDr2GR8hxcpMgCMuq8PgZ+Bh48GJi5cfAl6BWuQra/WrOgvcRnoVgzqHLgk8RetK+wVKEdAi2m4/RH2M1C6A29pePAAAAAElFTkSuQmCC' | base64 -d > "$FX/rgb8.png"
printf '%s' 'iVBORw0KGgoAAAANSUhEUgAAAAYAAAAFCAYAAABmWJ3mAAAAFElEQVR4nGNgYGD4r8HO8DqAj+F6hSjD4fjdvcEAAABMSURBVAUyDOtPKDPMZmQ2AkkIvkHHTEAJBmYjQSBWAmJjIHYB4lAGZrYUhgYxWaVvYrLaQGwMxDZA7PKNBayDHaiDHaiDHaiD3QWMAVcyGfPvel3lAAAAAElFTkSuQmCC' | base64 -d > "$FX/allfilters.png"
printf '%s' 'iVBORw0KGgoAAAANSUhEUgAAAAIAAAACEAAAAAAHTY67AAAAC0lEQVR4nGNggAEAAAoAAX+AdF4AAAAASUVORK5CYII=' | base64 -d > "$FX/grey16.png"
printf '%s' 'iVBORw0KGgoAAAANSUhEUgAAAAQAAAAEAgMAAADUn3btAAAADFBMVEX/AAAA/wAAAP/////7AGD2AAAAEElEQVR4nGOQZgpkcmUSBQADVgDNicrGRAAAAABJRU5ErkJggg==' | base64 -d > "$FX/palette.png"
# Files the reader must refuse. Each starts from a 1x13 RGB image Pillow wrote;
# the altered chunks were rebuilt by hand in Python, with a correct checksum
# except in the two checksum cases. trns, ancillary, wide (8193x1) and tall
# (1x8193) are Pillow's own output; bomb declares 1x1 and inflates to 64 MiB
# (stored gzipped).
printf '%s' 'iVBORw0KGgoAAAANSUhEUgAAABEAAAABCAIAAADntZOlAAAAEklEQVR4nGNgYPjPJMz+lRQMAFnKDcwTEo20AAAAAElFTkSuQmCC' | base64 -d > "$FX/bad-ihdr-crc.png"
printf '%s' 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAANCAIAAADntZOlAAAAEklEQVR4nGNgYPjPJMz+lRQMAFnKDcwSEo20AAAAAElFTkSuQmCC' | base64 -d > "$FX/bad-idat-crc.png"
printf '%s' 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAANCAIAAADntZOlAAAADUlIRFIAAAARAAAAAQgCAAAAt9nSNgAAABJJREFUeJxjYGD4zyTM/pUUDABZyg3MExKNtAAAAABJRU5ErkJggg==' | base64 -d > "$FX/two-ihdr.png"
printf '%s' 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAANCAIBAADmd/mSAAAAEklEQVR4nGNgYPjPJMz+lRQMAFnKDcwTEo20AAAAAElFTkSuQmCC' | base64 -d > "$FX/compression.png"
printf '%s' 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAANCAIAAQD+rqLkAAAAEklEQVR4nGNgYPjPJMz+lRQMAFnKDcwTEo20AAAAAElFTkSuQmCC' | base64 -d > "$FX/filter-method.png"
printf '%s' 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAANCAIAAADntZOlAAAAAUNSSVR4RzfFvAAAABJJREFUeJxjYGD4zyTM/pUUDABZyg3MExKNtAAAAABJRU5ErkJggg==' | base64 -d > "$FX/critical.png"
printf '%s' 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAANCAIAAAGQsqMzAAAAEklEQVR4nGNgYPjPJMz+lRQMAFnKDcwTEo20AAAAAElFTkSuQmCC' | base64 -d > "$FX/interlaced.png"
printf '%s' 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAANCAIAAADntZOlAAAABnRSTlMAEwAHAPT2ecpDAAAAEklEQVR4nGNgYPjPJMz+lRQMAFnKDcwTEo20AAAAAElFTkSuQmCC' | base64 -d > "$FX/trns.png"
printf '%s' 'iVBORw0KGgoAAAANSUhEUgAAIAEAACAACAIAAAASCjYwAAAADElEQVR4nGNgYGAAAAAEAAH2FzhVAAAAAElFTkSuQmCC' | base64 -d > "$FX/too-many-pixels.png"
printf '%s' 'iVBORw0KGgoAAAANSUhEUgAAIAAAACAACAIAAAD9yF0OAAAADElEQVR4nGNgYGAAAAAEAAH2FzhVAAAAAElFTkSuQmCC' | base64 -d > "$FX/at-the-limit.png"
printf '%s' 'H4sIAAAAAAACE+3cvy5DYRjA4a9U0lRKDRaWTq6hg4ZW0RqahppxAUZh0xCDrZM7sDJJrDZX4N8gLkAMIiZp9ZzLON/zJOecnJyc5R3ffPlddjubpeJCMYRQarea2+NnLrkKE+P74HjnPYThU7tZ7528fT7kkk/9wfD2q5D8AAAAAGRa//V8MlkGhMroeaO7CwAAAGTdwexMPl0K/O0t1o0DAAAAMu+iVi2nJwS+Tw/zxgEAAACZN//7sZruAh5Hd3M98wAAAIDMexEMAAAAgKgIBgAAAEBcBAMAAAAgLoIBAAAAEBnBAAAAAIiLYAAAAADERTAAAAAA4iIYAAAAAJERDAAAAIC4CAYAAABAXK5r1UpyMKD8MzpaaUwFAAAAYnI/vRxCbmtp7Sp5a693mjeN/bN/2hiM8w//AAA=' | base64 -d | gunzip -c > "$FX/bomb.png"
printf '%s' 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAANCAIAAADntZOlAAAACXRFWHRUaXRsZQByZWbd0QaMAAAACXBIWXMAAAsTAAALEwEAmpwYAAAAEklEQVR4nGNgYPjPJMz+lRQMAFnKDcwTEo20AAAAAElFTkSuQmCC' | base64 -d > "$FX/ancillary.png"
printf '%s' 'iVBORw0KGgoAAAANSUhEUgAAIAEAAAABCAIAAAAW69wJAAAAL0lEQVR42u3BMQEAAADCoPVPbQlPoAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgIcBYAQAAUjRz2kAAAAASUVORK5CYII=' | base64 -d > "$FX/wide.png"
printf '%s' 'iVBORw0KGgoAAAANSUhEUgAAAAEAACABCAIAAABfympCAAAANUlEQVR42u3BAQEAAACAkP6v7ggKAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAKgagAQAAa+1/sQAAAAASUVORK5CYII=' | base64 -d > "$FX/tall.png"

run_parity_unit() {  # <ts-body> -> stdout
    cat > "$TMP/parity-unit.ts" << TSEOF
import * as fs from 'node:fs';
import { decodePng, encodePng, diffPixels, referenceName, PIXEL_TOLERANCE, PngError, type Rgba } from '$SRC/parity.ts';
const read = (n: string) => decodePng(fs.readFileSync('$FX/' + n));
// Pixels of the image that do not equal the formula, counted per channel.
const off = (img: Rgba, f: (x: number, y: number) => number[]) => {
  let bad = 0;
  for (let y = 0; y < img.height; y++) for (let x = 0; x < img.width; x++) {
    const want = f(x, y);
    for (let c = 0; c < 4; c++) if (img.data[(y * img.width + x) * 4 + c] !== want[c]) bad++;
  }
  return bad;
};
const refusal = (bytes: Uint8Array) => {
  try { decodePng(bytes); return 'accepted'; }
  catch (e) { return (e instanceof PngError ? 'PngError' : 'other') + '|' + (e as Error).message; }
};
const img = (w: number, h: number, px: number[][]): Rgba => ({ width: w, height: h, data: Uint8Array.from(px.flat()) });
const px = (d: Rgba, x: number, y: number) => Array.from(d.data.slice((y * d.width + x) * 4, (y * d.width + x) * 4 + 4)).join(',');
const lighten = (c: number) => c + (((255 - c) * 3) >> 2);
$1
TSEOF
    ( cd "$TMP" && npx tsx "$TMP/parity-unit.ts" 2>&1 )
}

OUT=$(run_parity_unit "const i = read('rgba8.png'); console.log(i.width + 'x' + i.height, off(i, (x, y) => [(x*32+y*7)%256, (y*32+x*5)%256, ((x+y)*16)%256, (x+y)%3 ? 255 : 128]));")
assert_eq "png: an 8-bit RGBA image (Sub, Paeth) decodes to every pixel of its formula" "8x8 0" "$OUT"
OUT=$(run_parity_unit "const i = read('rgb8.png'); console.log(i.width + 'x' + i.height, off(i, (x, y) => [(x*x*9)%256, (x*y*11)%256, (y*y*13)%256, 255]));")
assert_eq "png: an 8-bit RGB image (None, Paeth) decodes with alpha 255" "8x8 0" "$OUT"
OUT=$(run_parity_unit "const i = read('allfilters.png'); console.log(i.width + 'x' + i.height, off(i, (x, y) => [(x*40+y*3)%256, (y*50+x*7)%256, (x*y*17)%256, 255-x*20]));")
assert_eq "png: all five filters and two IDAT chunks decode" "6x5 0" "$OUT"

OUT=$(run_parity_unit "console.log(refusal(fs.readFileSync('$FX/grey16.png')));")
assert_contains "png: a 16-bit greyscale image is a PngError" "$OUT" "PngError|"
assert_contains "png: …naming what was found" "$OUT" "16-bit greyscale"
assert_contains "png: …and the remedy" "$OUT" "save it as an 8-bit RGB or RGBA PNG without interlacing"
OUT=$(run_parity_unit "console.log(refusal(fs.readFileSync('$FX/palette.png')));")
assert_contains "png: a palette image is a PngError" "$OUT" "PngError|"
assert_contains "png: …naming what was found" "$OUT" "palette"
OUT=$(run_parity_unit "console.log(refusal(Buffer.from('this is not an image')));")
assert_contains "png: a text file is a PngError" "$OUT" "PngError|"
assert_contains "png: …naming what was found" "$OUT" "not a PNG"
OUT=$(run_parity_unit "console.log(refusal(fs.readFileSync('$FX/rgba8.png').subarray(0, 40)));")
assert_contains "png: a PNG cut short is a PngError" "$OUT" "PngError|"
assert_contains "png: …naming what was found" "$OUT" "cut short"
OUT=$(run_parity_unit "console.log(refusal(fs.readFileSync('$FX/interlaced.png')));")
assert_contains "png: an interlaced PNG is a PngError" "$OUT" "PngError|"
assert_contains "png: …naming what was found" "$OUT" "interlaced"
OUT=$(run_parity_unit "const i = read('ancillary.png'); console.log(i.width + 'x' + i.height, off(i, (x, y) => [y*19, y*7, 255-y*11, 255]));")
assert_eq "png: ancillary chunks (tEXt, pHYs) are skipped" "1x13 0" "$OUT"
OUT=$(run_parity_unit "console.log(refusal(fs.readFileSync('$FX/at-the-limit.png')));")
assert_contains "png: 8192x8192 is within the pixel limit (its missing data is what is refused)" "$OUT" "image data is 4 bytes"

OUT=$(run_parity_unit "const a = read('allfilters.png'); const b = decodePng(encodePng(a)); console.log(b.width + 'x' + b.height, Buffer.from(a.data).equals(Buffer.from(b.data)));")
assert_eq "png: encodePng then decodePng returns the same pixels" "6x5 true" "$OUT"

OUT=$(run_parity_unit "console.log(PIXEL_TOLERANCE);")
assert_eq "diff: the pixel tolerance is 16 of 255" "16" "$OUT"
OUT=$(run_parity_unit "const a = read('rgba8.png'); const r = diffPixels(a, read('rgba8.png'), PIXEL_TOLERANCE); let m = 0; for (let p = 0; p < 64; p++) if (px(r.diff, p % 8, p >> 3) === '255,0,255,255') m++; console.log(r.pixelScore, r.sizeMismatch, m);")
assert_eq "diff: identical images score 100 with no magenta pixel" "100 false 0" "$OUT"
SHOT="[[10,20,30,255],[40,50,60,255],[70,80,90,255],[100,110,120,255]]"
OUT=$(run_parity_unit "const r = diffPixels(img(2, 2, $SHOT), img(2, 2, [[26,4,46,255],[56,34,76,255],[86,64,106,255],[116,94,136,239]]), PIXEL_TOLERANCE); console.log(r.pixelScore);")
assert_eq "diff: a difference of exactly the tolerance still matches" "100" "$OUT"
OUT=$(run_parity_unit "const r = diffPixels(img(2, 2, $SHOT), img(2, 2, [[26,4,46,255],[40,50,60,255],[70,80,90,255],[100,110,137,255]]), PIXEL_TOLERANCE); console.log(r.pixelScore, px(r.diff, 1, 1), px(r.diff, 0, 0), px(r.diff, 1, 0));")
assert_eq "diff: one pixel of a 2x2 one over the tolerance scores 75" "75" "$(cut -d' ' -f1 <<< "$OUT")"
assert_eq "diff: …that pixel is magenta" "255,0,255,255" "$(cut -d' ' -f2 <<< "$OUT")"
# Pixel (0,0) differs from the reference within the tolerance, so a diff
# built from the reference would show a different colour here (FR-9).
assert_eq "diff: …a matching pixel is the SCREENSHOT's pixel lightened" "$(run_parity_unit "console.log([10,20,30].map(lighten).join(',') + ',255');")" "$(cut -d' ' -f3 <<< "$OUT")"
assert_eq "diff: …every matching pixel is" "$(run_parity_unit "console.log([40,50,60].map(lighten).join(',') + ',255');")" "$(cut -d' ' -f4 <<< "$OUT")"
OUT=$(run_parity_unit "const r = diffPixels(img(2, 2, $SHOT), img(2, 3, [...$SHOT, [0,0,0,255], [0,0,0,255]]), PIXEL_TOLERANCE); console.log(r.pixelScore, r.sizeMismatch, r.diff.width + 'x' + r.diff.height, px(r.diff, 0, 2));")
assert_eq "diff: 2x2 against 2x3 scores 66.67 and reports the size mismatch" "66.67 true" "$(cut -d' ' -f1,2 <<< "$OUT")"
assert_eq "diff: …the diff covers the compared area (2x3)" "2x3" "$(cut -d' ' -f3 <<< "$OUT")"
assert_eq "diff: …a pixel only one image has does not match" "255,0,255,255" "$(cut -d' ' -f4 <<< "$OUT")"
OUT=$(run_parity_unit "const k = (v) => img(200, 200, Array.from({ length: 40000 }, () => [v,v,v,255])); const a = k(0); const one = k(0); one.data[0] = 255; const only = k(255); only.data.set([0,0,0,255], 0); console.log(diffPixels(a, one, PIXEL_TOLERANCE).pixelScore, diffPixels(a, only, PIXEL_TOLERANCE).pixelScore, diffPixels(a, k(255), PIXEL_TOLERANCE).pixelScore);")
assert_eq "diff: one mismatch in 200x200 scores 99.99, one match 0.01, none 0" "99.99 0.01 0" "$OUT"
OUT=$(run_parity_unit "const r = diffPixels(img(2, 2, $SHOT), img(2, 2, $SHOT), 0); console.log(decodePng(encodePng(r.diff)).width);")
assert_eq "diff: the diff image is a PNG the reader takes back" "2" "$OUT"

OUT=$(run_parity_unit "console.log(['/', '/reports', '/admin/users/', '/a-b.c//d'].map((r) => referenceName(r, 1440)).join(' '));")
assert_eq "names: / /reports /admin/users/ /a-b.c//d" "root@1440.png reports@1440.png admin_users@1440.png a_b_c_d@1440.png" "$OUT"

# 6b. The artifact rules, directly on feedback.ts.
run_parity_fb_unit() {  # <ts-body> -> stdout
    cat > "$TMP/parity-fb-unit.ts" << TSEOF
import { adoptParityScores, composeFeedback } from '$SRC/feedback.ts';
const cmp = (route: string, width: number, judged: boolean) => ({
  route, width, reference: 'r.png', screenshot: 's.png', diff: 'd.png', pixelScore: 90,
  referenceSize: { width, height: 900 }, screenshotSize: { width, height: 900 }, sizeMismatch: false, judged,
});
const comparisons = [cmp('/', 1440, true), cmp('/', 375, false), cmp('/reports', 1440, true), cmp('/old', 375, false)];
const sc = (route: string, structuralScore: any, differences: any = [], tokenConflicts: any = []) => ({ route, structuralScore, differences, tokenConflicts });
const good = [sc('/reports', 90, ['d'], ['t']), sc('/', 80)];
const parity = (status: any, scores: any[] = [], threshold = 80) =>
  ({ status, reason: 'r', threshold, pixelTolerance: 16, comparisons, scores });
const base = { passed: true, mode: 'full' as const, source: 's', critiqueSummary: 'c' };
const lc = (status: any, findings: any[] = []) => ({ status, reason: 'r', routes: [{ route: '/', state: 'compared' as const, before: 'b', after: 'a' }], findings });
$1
TSEOF
    ( cd "$TMP" && npx tsx "$TMP/parity-fb-unit.ts" 2>&1 )
}

OUT=$(run_parity_fb_unit "console.log(JSON.stringify(adoptParityScores(comparisons, [{...good[0], extra: 'x'}, good[1]])));")
assert_eq "parity scores: a well-formed answer is adopted" "2" "$(jq 'length' <<< "$OUT")"
assert_eq "parity scores: …in the order of the judged comparisons" "/,/reports" "$(jq -r 'map(.route) | join(",")' <<< "$OUT")"
assert_eq "parity scores: …keeping only the four fields" '["differences","route","structuralScore","tokenConflicts"]' "$(jq -c '.[1] | keys' <<< "$OUT")"
for bad in "'not-a-list'" \
           "[good[0]]" \
           "[good[0], good[0]]" \
           "[good[0], sc('/nope', 80)]" \
           "[good[0], good[1], sc('/old', 80)]" \
           "[good[0], sc('/', 80.5)]" \
           "[good[0], sc('/', 101)]" \
           "[good[0], sc('/', -1)]" \
           "[good[0], sc('/', '80')]" \
           "[good[0], sc('/', 80, 'one difference')]" \
           "[good[0], sc('/', 80, [], [''])]"; do
    OUT=$(run_parity_fb_unit "console.log(JSON.stringify(adoptParityScores(comparisons, $bad)));")
    assert_eq "parity scores: an answer that cannot be placed is refused: $bad" "null" "$OUT"
done
OUT=$(run_parity_fb_unit "console.log(JSON.stringify(adoptParityScores(comparisons, [sc('/old', 80), sc('/', 80)])));")
assert_eq "parity scores: a route whose comparisons are not judged is refused" "null" "$OUT"

OUT=$(run_parity_fb_unit "console.log(JSON.stringify(composeFeedback(base)));")
assert_eq "compose: no parity given → no key written" "false" "$(jq 'has("parity")' <<< "$OUT")"
OUT=$(run_parity_fb_unit "console.log(JSON.stringify(composeFeedback({...base, parity: parity('checked', [sc('/', 80, ['x'], ['accent is #0b5cff, the reference uses #ff0000'])])})));")
assert_eq "compose: a score at the threshold passes" "true" "$(jq -r '.passed' <<< "$OUT")"
assert_eq "compose: …its differences and token conflicts stay out of actionableFixes" "0" "$(jq '.actionableFixes | length' <<< "$OUT")"
assert_eq "compose: …and are reported under parity" "1" "$(jq '.parity.scores[0].tokenConflicts | length' <<< "$OUT")"
OUT=$(run_parity_fb_unit "console.log(JSON.stringify(composeFeedback({...base, parity: parity('checked', [sc('/', 79, ['the sidebar is missing', 'the table has no header'], ['t'])])})));")
assert_eq "compose: one below the threshold fails the run" "false" "$(jq -r '.passed' <<< "$OUT")"
assert_eq "compose: …each difference is in actionableFixes with the route, score and threshold" \
    "Parity / (structural score 79, threshold 80): the sidebar is missing|Parity / (structural score 79, threshold 80): the table has no header" \
    "$(jq -r '.actionableFixes | join("|")' <<< "$OUT")"
OUT=$(run_parity_fb_unit "console.log(JSON.stringify(composeFeedback({...base, parity: parity('checked', [sc('/', 40)])})));")
assert_eq "compose: below the threshold with no difference listed gets one entry" \
    "Parity /: structural score 40 is below the threshold 80." "$(jq -r '.actionableFixes | join("|")' <<< "$OUT")"
OUT=$(run_parity_fb_unit "console.log(JSON.stringify(composeFeedback({...base, parity: parity('checked', [sc('/', 60)], 50)})));")
assert_eq "compose: the threshold given moves the line" "true" "$(jq -r '.passed' <<< "$OUT")"
OUT=$(run_parity_fb_unit "console.log(JSON.stringify(composeFeedback({...base, parity: parity('unjudged')})));")
assert_eq "compose: an unjudged parity fails the run" "false" "$(jq -r '.passed' <<< "$OUT")"
OUT=$(run_parity_fb_unit "console.log(JSON.stringify(composeFeedback({...base, localConsistency: lc('unjudged'), parity: parity('checked', [sc('/', 95)])})));")
assert_eq "compose: Local consistency failing with parity passing is false" "false" "$(jq -r '.passed' <<< "$OUT")"
assert_eq "compose: …and both keys are written" "true true" "$(jq -r '[has("localConsistency"), has("parity")] | map(tostring) | join(" ")' <<< "$OUT")"
OUT=$(run_parity_fb_unit "try { composeFeedback({...base, parity: parity('checked'), criteria: [{fr:'FR-1', statement_sha:'s', criterion:'c', verdict:'pass', evidence:'e'}]}); } catch (e) { console.log((e as Error).message); }")
assert_contains "compose: parity beside driver criteria is refused" "$OUT" "parity cannot be reported beside driver criteria"
OUT=$(run_parity_fb_unit "try { composeFeedback({...base, parity: parity('pending')}); } catch (e) { console.log((e as Error).message); }")
assert_contains "compose: a pending parity is refused in the feedback artifact" "$OUT" "belongs in the request"
OUT=$(run_parity_fb_unit "try { composeFeedback({...base, parity: parity('unjudged', [sc('/', 90)])}); } catch (e) { console.log((e as Error).message); }")
assert_contains "compose: an unjudged parity carrying scores is refused" "$OUT" "cannot carry scores"

# 6c. End to end: the stub browser copies STUB_SHOT_PNG as each screenshot,
# and the vision stub of section 5b answers. The images below are written
# with encodePng, which 6a tied to the independent fixtures.
PX="$TMP/parity-e2e"
mkdir -p "$PX"
run_parity_unit "
const fill = (w: number, h: number, f: (x: number, y: number) => number[]) =>
  img(w, h, Array.from({ length: w * h }, (_, p) => f(p % w, Math.floor(p / w))));
const grey = () => [200, 200, 200, 255];
fs.writeFileSync('$PX/shot.png', encodePng(fill(10, 10, grey)));
// 25 of 100 pixels black: a pixel score of 75 against shot.png.
fs.writeFileSync('$PX/ref75.png', encodePng(fill(10, 10, (x, y) => (x < 5 && y < 5 ? [0, 0, 0, 255] : grey()))));
// Twice as tall: a size mismatch, 100 of 200 pixels in common, 50.
fs.writeFileSync('$PX/ref-tall.png', encodePng(fill(10, 20, grey)));
" > /dev/null
mk_refs() {  # <file-name=source-path>... -> a new reference directory
    local r="$TMP/refs$RANDOM" pair
    mkdir -p "$r"
    for pair in "$@"; do cp "${pair#*=}" "$r/${pair%%=*}"; done
    echo "$r"
}
parity_answer() {  # <parity-json> [<local-consistency-json>] -> a passing answer carrying them
    if [[ -n "${2:-}" ]]; then
        printf '{"passed": true, "critiqueSummary": "ok", "actionableFixes": [], "localConsistency": %s, "parity": %s}' "$2" "$1"
    else
        printf '{"passed": true, "critiqueSummary": "ok", "actionableFixes": [], "parity": %s}' "$1"
    fi
}
score_answer() {  # <score> [<differences-json>] [<token-conflicts-json>] -> an answer for route /
    parity_answer "[{\"route\": \"/\", \"structuralScore\": $1, \"differences\": ${2:-[]}, \"tokenConflicts\": ${3:-[]}}]"
}
run_parity() {  # <dir> <extra-env...>
    local d="$1"; shift
    run_local "$d" STUB_SHOT_PNG="$PX/shot.png" "$@"
}
TODAY_KEYS='["actionableFixes","criteria","critiqueSummary","mode","passed","skipped","source"]'
REF75=$(mk_refs "root@1440.png=$PX/ref75.png")

# FR-2: without REFERENCE_DIR the run is the one made before #572.
D=$(mk_browser_project clean)
set_answer "$PASS_ANSWER"
run_parity "$D"
assert_eq "parity FR-2: exits 0" "0" "$RC"
assert_eq "parity FR-2: no parity/ directory" "absent" "$([[ -e "$D/out/parity" ]] && echo present || echo absent)"
assert_eq "parity FR-2: the artifact has today's keys only" "$TODAY_KEYS" "$(jq -c 'keys' "$ART")"
assert_eq "parity FR-2: the request carries today's images" "$IMAGES_TODAY" "$(images_sent)"
assert_eq "parity FR-2: …today's answer budget" "1024" "$(jq '.max_tokens' "$VISION_BODY")"
assert_eq "parity FR-2: …and no parity instructions" "0" "$(texts_sent | grep -c '=== PARITY' || true)"
rm -rf "$D"

# FR-4: each refusal stops the run before a browser is launched.
EMPTY_REFS=$(mk_refs)
BAD_REFS=$(mk_refs "root@1440.png=$FX/grey16.png")
for case in "REFERENCE_DIR=$TMP/no-such-dir|REFERENCE_DIR=$TMP/no-such-dir is not an existing directory|unset REFERENCE_DIR" \
            "REFERENCE_DIR=$REF75 PARITY_THRESHOLD=80.5|PARITY_THRESHOLD=80.5 is not a whole number|whole number from 0 to 100" \
            "REFERENCE_DIR=$REF75 PARITY_THRESHOLD=101|PARITY_THRESHOLD=101 is not a whole number|whole number from 0 to 100" \
            "REFERENCE_DIR=$REF75 ROUTES=/a-b,/a_b|ROUTES /a-b and /a_b give the same reference name|separate runs" \
            "REFERENCE_DIR=$REF75 ROUTES=/x/,/x-|ROUTES /x/ and /x- give the same screenshot name|separate runs" \
            "REFERENCE_DIR=$EMPTY_REFS|holds no reference for any route|root@1440.png" \
            "REFERENCE_DIR=$BAD_REFS|$BAD_REFS/root@1440.png cannot be used: a 16-bit greyscale PNG|8-bit RGB or RGBA PNG without interlacing"; do
    envs="${case%%|*}"; rest="${case#*|}"; want="${rest%%|*}"; remedy="${rest#*|}"
    D=$(mk_browser_project clean)
    # shellcheck disable=SC2086
    run_parity "$D" $envs
    assert_eq "parity FR-4 [${envs##*/}]: exits non-zero" "1" "$RC"
    assert_contains "parity FR-4 [${envs##*/}]: names the variable or the file" "$(jq -r '.critiqueSummary' "$ART")" "$want"
    assert_contains "parity FR-4 [${envs##*/}]: names the remedy" "$(jq -r '.actionableFixes[0]' "$ART")" "$remedy"
    assert_eq "parity FR-4 [${envs##*/}]: no browser was launched" "absent" "$([[ -f "$D/launch.log" ]] && echo present || echo absent)"
    rm -rf "$D"
done

# FR-7: a file that is damaged, that the reader would have to guess about, or
# that would inflate without a bound is refused the same way.
for case in "bad-ihdr-crc|the checksum of the IHDR chunk does not match|8-bit RGB" \
            "bad-idat-crc|the checksum of the IDAT chunk does not match|8-bit RGB" \
            "two-ihdr|a second IHDR chunk|8-bit RGB" \
            "compression|unknown compression method 1|8-bit RGB" \
            "filter-method|unknown filter method 1|8-bit RGB" \
            "critical|unknown critical chunk CRIT|8-bit RGB" \
            "trns|a transparent colour key (a tRNS chunk)|8-bit RGBA PNG, or without transparency" \
            "too-many-pixels|8193x8192 pixels, more than the 67108864|capture it at the breakpoint width" \
            "bomb|more than the 4 bytes its header needs|8-bit RGB"; do
    f="${case%%|*}"; rest="${case#*|}"; want="${rest%%|*}"; remedy="${rest#*|}"
    D=$(mk_browser_project clean)
    R=$(mk_refs "root@1440.png=$FX/$f.png")
    run_parity "$D" REFERENCE_DIR="$R"
    assert_eq "parity FR-7 [$f]: exits non-zero" "1" "$RC"
    assert_contains "parity FR-7 [$f]: names the file" "$(jq -r '.critiqueSummary' "$ART")" "$R/root@1440.png cannot be used"
    assert_contains "parity FR-7 [$f]: …what was found" "$(jq -r '.critiqueSummary' "$ART")" "$want"
    assert_contains "parity FR-7 [$f]: …and the remedy" "$(jq -r '.critiqueSummary' "$ART")" "$remedy"
    assert_eq "parity FR-7 [$f]: no browser was launched" "absent" "$([[ -f "$D/launch.log" ]] && echo present || echo absent)"
    rm -rf "$D"
done

# FR-4: references kept where the harness writes and removes its own images
# are refused, however the path is spelled, and nothing there is removed.
for case in "out/parity|out/parity" "out/parity/old|out/parity/old" "out/before|out/before" \
            "out/../out/parity|out/parity" "link|out/parity" "design/reference|design/reference"; do
    ref="${case%%|*}"; real="${case#*|}"
    D=$(mk_browser_project clean)
    mkdir -p "$D/$real"; cp "$PX/ref75.png" "$D/$real/root@1440.png"; echo old > "$D/$real/___1440.diff.png"
    [[ "$ref" == link ]] && ln -s "$D/out/parity" "$D/link"
    # The other way round: parity/ itself is a link to the references.
    [[ "$ref" == design/reference ]] && mkdir -p "$D/out" && ln -s "$D/design/reference" "$D/out/parity"
    run_parity "$D" REFERENCE_DIR="$D/$ref"
    assert_eq "parity FR-4 [$ref]: exits non-zero" "1" "$RC"
    assert_contains "parity FR-4 [$ref]: names the variable and why" "$(jq -r '.critiqueSummary' "$ART")" "where the harness writes and removes its own images"
    assert_contains "parity FR-4 [$ref]: names the remedy" "$(jq -r '.actionableFixes[0]' "$ART")" "a directory of their own"
    assert_eq "parity FR-4 [$ref]: nothing was removed" "___1440.diff.png root@1440.png" "$(ls "$D/$real" 2>/dev/null | LC_ALL=C sort | xargs)"
    assert_eq "parity FR-4 [$ref]: no browser was launched" "absent" "$([[ -f "$D/launch.log" ]] && echo present || echo absent)"
    rm -rf "$D"
done

# FR-2, FR-6, FR-10: a run without parity leaves parity/ as it found it, even a
# file under a name the harness itself would write.
for envs in "" "REFERENCE_DIR=$REF75 CCT_VISUAL_REQUEST=$TMP/request.json"; do
    D=$(mk_browser_project clean)
    mkdir -p "$D/out/parity"; echo mine > "$D/out/parity/mine.png"; echo mine > "$D/out/parity/___1440.diff.png"
    set_answer "$PASS_ANSWER"
    # shellcheck disable=SC2086
    run_parity "$D" $envs
    assert_eq "parity off${envs:+ (driver run)}: parity/ is left alone" "___1440.diff.png mine.png" "$(ls "$D/out/parity" 2>/dev/null | LC_ALL=C sort | xargs)"
    rm -rf "$D"
done

# FR-5: a PNG that is no configured reference is named in one warning line.
D=$(mk_browser_project clean)
R=$(mk_refs "root@1440.png=$PX/ref75.png" "stray.png=$PX/shot.png" "reports@1440.png=$PX/shot.png")
echo notes > "$R/notes.txt"
set_answer "$(score_answer 90)"
run_parity "$D" REFERENCE_DIR="$R"
WARN=$(grep 'reference of no configured route' "$D/stdout.log")
assert_eq "parity FR-5: the run goes on (exit 0)" "0" "$RC"
assert_eq "parity FR-5: one warning line" "1" "$(grep -c 'reference of no configured route' "$D/stdout.log")"
assert_contains "parity FR-5: …naming each unused PNG" "$WARN" "stray.png"
assert_contains "parity FR-5: …the reference of an unconfigured route too" "$WARN" "reports@1440.png"
assert_eq "parity FR-5: …and neither the used reference nor a file that is no PNG" "0" "$(grep -cE 'root@1440|notes.txt' <<< "$WARN" || true)"
rm -rf "$D"

# FR-6: a driver run ignores both variables, says so once, writes today's artifact.
D=$(mk_browser_project clean)
run_harness_at "$D/src/runner.ts" "$D" CRITIC=vision DEV_URL=http://127.0.0.1:8799 STUB_SHOT_PNG="$PX/shot.png" \
    REFERENCE_DIR="$TMP/no-such-dir" PARITY_THRESHOLD=bogus CCT_VISUAL_REQUEST="$TMP/request.json"
assert_eq "parity FR-6: the driver run proceeds as today (no API key → exit 0)" "0" "$RC"
assert_eq "parity FR-6: one warning line of its own" "1" "$(grep -c 'REFERENCE_DIR and PARITY_THRESHOLD are ignored under a driver request' "$D/stdout.log")"
assert_eq "parity FR-6: #573's line is not printed for them" "0" "$(grep -c 'CHANGED_ROUTES, BASE_URL and PHASE_SCOPE' "$D/stdout.log" || true)"
assert_eq "parity FR-6: the artifact has today's keys only" "$TODAY_KEYS" "$(jq -c 'keys' "$ART")"
assert_eq "parity FR-6: no parity/ directory" "absent" "$([[ -e "$D/out/parity" ]] && echo present || echo absent)"
rm -rf "$D"

# A comparison end to end; a stale parity/ file is removed (FR-10).
D=$(mk_browser_project clean)
R=$(mk_refs "root@1440.png=$PX/ref75.png" "root@375.png=$PX/ref-tall.png")
mkdir -p "$D/out/parity"; echo stale > "$D/out/parity/_old__1440.diff.png"
echo mine > "$D/out/parity/mine.png"; echo mine > "$D/out/parity/notes.md"
set_answer "$(score_answer 90 '["the header is taller"]')"
run_parity "$D" REFERENCE_DIR="$R"
assert_eq "parity: exits 0 at a score above the threshold" "0" "$RC"
assert_eq "parity FR-10: a stale parity/ file is removed" "absent" "$([[ -e "$D/out/parity/_old__1440.diff.png" ]] && echo present || echo absent)"
assert_eq "parity FR-10: …and only the harness's own files are" "___1440.diff.png ___375.diff.png mine.png notes.md" \
    "$(ls "$D/out/parity" | LC_ALL=C sort | xargs)"
assert_eq "parity FR-9: a diff image per comparison" "yes yes" \
    "$([[ -f "$D/out/parity/___1440.diff.png" ]] && echo yes || echo no) $([[ -f "$D/out/parity/___375.diff.png" ]] && echo yes || echo no)"
assert_eq "parity FR-9: …and none for a breakpoint without a reference" "absent" "$([[ -e "$D/out/parity/___768.diff.png" ]] && echo present || echo absent)"
assert_eq "parity FR-9: the diff image covers the compared area" "10x20" \
    "$(run_parity_unit "const i = decodePng(fs.readFileSync('$D/out/parity/___375.diff.png')); console.log(i.width + 'x' + i.height);")"
assert_eq "parity FR-17: the item is checked" "checked" "$(jq -r '.parity.status' "$ART")"
assert_eq "parity FR-17: one comparison per reference" "2" "$(jq '.parity.comparisons | length' "$ART")"
assert_eq "parity: only the widest comparison of the route is judged" "1440" "$(jq -r '[.parity.comparisons[] | select(.judged) | .width] | map(tostring) | join(",")' "$ART")"
assert_eq "parity FR-8: the pixel score of the judged comparison" "75" "$(jq -r '.parity.comparisons[] | select(.width == 1440) | .pixelScore' "$ART")"
assert_eq "parity FR-8: a reference of another size is compared and reported" "50 true 20" \
    "$(jq -r '.parity.comparisons[] | select(.width == 375) | "\(.pixelScore) \(.sizeMismatch) \(.referenceSize.height)"' "$ART")"
assert_eq "parity FR-17: the critic's score is recorded" "90" "$(jq -r '.parity.scores[0].structuralScore' "$ART")"
assert_eq "parity FR-17: …with the threshold and the tolerance" "80 16" "$(jq -r '"\(.parity.threshold) \(.parity.pixelTolerance)"' "$ART")"
assert_eq "parity: passed is true" "true" "$(jq -r '.passed' "$ART")"
assert_eq "parity FR-19: a passing route's differences stay out of actionableFixes" "0" "$(jq '.actionableFixes | length' "$ART")"
assert_eq "parity FR-14: the request holds one more image than without REFERENCE_DIR" "$((IMAGES_TODAY + 1))" "$(images_sent)"
assert_contains "parity FR-13: the reference is labelled" "$(texts_sent)" "Parity — route / @ 1440px — REFERENCE (the screen to match)"
assert_contains "parity FR-13: the render is labelled" "$(texts_sent)" "Parity — route / @ 1440px — RENDER (this run)"
assert_eq "parity FR-13: a comparison that is not judged is not sent" "0" "$(texts_sent | grep -c '@ 375px — REFERENCE' || true)"
assert_contains "parity FR-15: the prompt gives the pixel score" "$(texts_sent)" "/ @ 1440px: pixel score 75"
assert_contains "parity FR-15: …as a signal fonts and renderers disturb" "$(texts_sent)" "fonts and renderers disturb"
assert_contains "parity FR-15: …and says the tokens win" "$(texts_sent)" "the token is right"
assert_eq "parity: the answer budget with parity" "2048" "$(jq '.max_tokens' "$VISION_BODY")"
rm -rf "$D"

# FR-18, FR-19: below the threshold fails, and the difference reaches actionableFixes.
D=$(mk_browser_project clean)
set_answer "$(score_answer 70 '["the filter bar is missing"]')"
run_parity "$D" REFERENCE_DIR="$REF75"
assert_eq "below the threshold: exits 1" "1" "$RC"
assert_eq "below the threshold: passed is false" "false" "$(jq -r '.passed' "$ART")"
assert_contains "below the threshold: the difference is in actionableFixes" "$(jq -r '.actionableFixes[]' "$ART")" \
    "Parity / (structural score 70, threshold 80): the filter bar is missing"
rm -rf "$D"

# At the threshold with a token conflict: passes, the conflict only under parity.
D=$(mk_browser_project clean)
set_answer "$(score_answer 80 '[]' '["the reference accent is #ff0000; DESIGN.md says #0b5cff"]')"
run_parity "$D" REFERENCE_DIR="$REF75"
assert_eq "at the threshold: exits 0" "0" "$RC"
assert_eq "at the threshold: passed is true" "true" "$(jq -r '.passed' "$ART")"
assert_contains "at the threshold: the token conflict is under parity" "$(jq -r '.parity.scores[0].tokenConflicts[0]' "$ART")" "#ff0000"
assert_eq "at the threshold: …and not in actionableFixes" "0" "$(jq '[.actionableFixes[] | select(contains("#ff0000"))] | length' "$ART")"
rm -rf "$D"

# PARITY_THRESHOLD moves the line, both ways.
D=$(mk_browser_project clean)
set_answer "$(score_answer 70)"
run_parity "$D" REFERENCE_DIR="$REF75" PARITY_THRESHOLD=60
assert_eq "PARITY_THRESHOLD=60: a score of 70 passes" "0 true" "$RC $(jq -r '.passed' "$ART")"
assert_eq "PARITY_THRESHOLD=60: …and is recorded" "60" "$(jq -r '.parity.threshold' "$ART")"
rm -rf "$D"
D=$(mk_browser_project clean)
set_answer "$(score_answer 90)"
run_parity "$D" REFERENCE_DIR="$REF75" PARITY_THRESHOLD=95
assert_eq "PARITY_THRESHOLD=95: a score of 90 fails" "1 false" "$RC $(jq -r '.passed' "$ART")"
rm -rf "$D"

# FR-16: an answer without parity, or with a score that is no whole number, is unjudged.
for answer in "$PASS_ANSWER" "$(score_answer '"80"')"; do
    D=$(mk_browser_project clean)
    set_answer "$answer"
    run_parity "$D" REFERENCE_DIR="$REF75"
    assert_eq "refused parity answer: exits 1" "1" "$RC"
    assert_eq "refused parity answer: parity is unjudged" "unjudged" "$(jq -r '.parity.status' "$ART")"
    assert_eq "refused parity answer: passed is false" "false" "$(jq -r '.passed' "$ART")"
    rm -rf "$D"
done

# No API key: unjudged, never a pass, and the pixel scores are still there.
D=$(mk_browser_project clean)
run_harness_at "$D/src/runner.ts" "$D" CRITIC=vision DEV_URL=http://127.0.0.1:8799 STUB_SHOT_PNG="$PX/shot.png" REFERENCE_DIR="$REF75"
assert_eq "parity, no API key: exits 0 as today" "0" "$RC"
assert_eq "parity, no API key: unjudged" "unjudged" "$(jq -r '.parity.status' "$ART")"
assert_eq "parity, no API key: passed is false" "false" "$(jq -r '.passed' "$ART")"
assert_eq "parity, no API key: the pixel score is present" "75" "$(jq -r '.parity.comparisons[0].pixelScore' "$ART")"
assert_eq "parity, no API key: no score" "0" "$(jq '.parity.scores | length' "$ART")"
rm -rf "$D"

# A screenshot the reader cannot take fails the run by name.
D=$(mk_browser_project clean)
run_local "$D" REFERENCE_DIR="$REF75"
assert_eq "unreadable screenshot: exits 1" "1" "$RC"
assert_contains "unreadable screenshot: names it" "$(jq -r '.critiqueSummary' "$ART")" "___1440.png cannot be compared with its reference"
rm -rf "$D"

# FR-8: two small files whose compared area would be past the pixel limit.
D=$(mk_browser_project clean)
R=$(mk_refs "root@1440.png=$FX/tall.png")
run_local "$D" STUB_SHOT_PNG="$FX/wide.png" REFERENCE_DIR="$R"
assert_eq "compared area past the limit: exits 1" "1" "$RC"
assert_contains "compared area past the limit: names the reference" "$(jq -r '.critiqueSummary' "$ART")" "its reference $R/root@1440.png"
assert_contains "compared area past the limit: names the area" "$(jq -r '.critiqueSummary' "$ART")" "together cover 8193x8193 pixels, more than the 67108864"
assert_eq "compared area past the limit: no diff image" "absent" "$([[ -e "$D/out/parity/___1440.diff.png" ]] && echo present || echo absent)"
rm -rf "$D"

# FR-12: the agent critic's request file.
D=$(mk_browser_project clean)
run_harness_at "$D/src/runner.ts" "$D" CRITIC=agent DEV_URL=http://127.0.0.1:8799 STUB_SHOT_PNG="$PX/shot.png" REFERENCE_DIR="$REF75"
REQ="$D/out/critique-request.json"
assert_eq "parity agent request: exits 0" "0" "$RC"
assert_eq "parity agent request: pending, threshold, tolerance" "pending 80 16" \
    "$(jq -r '"\(.parity.status) \(.parity.threshold) \(.parity.pixelTolerance)"' "$REQ")"
assert_eq "parity agent request: the reference path" "$REF75/root@1440.png" "$(jq -r '.parity.comparisons[0].reference' "$REQ")"
assert_eq "parity agent request: the screenshot path is the screenshot's" \
    "$(jq -r '.screenshots[] | select(.label == "___1440") | .file' "$REQ")" "$(jq -r '.parity.comparisons[0].screenshot' "$REQ")"
assert_eq "parity agent request: the diff path is the written diff image" "yes" "$([[ -f "$(jq -r '.parity.comparisons[0].diff' "$REQ")" ]] && echo yes || echo no)"
assert_eq "parity agent request: score, sizes, judged" "75 false 10x10 10x10 true" \
    "$(jq -r '.parity.comparisons[0] | "\(.pixelScore) \(.sizeMismatch) \(.referenceSize.width)x\(.referenceSize.height) \(.screenshotSize.width)x\(.screenshotSize.height) \(.judged)"' "$REQ")"
rm -rf "$D"

# Parity and Local consistency on the same route: the screenshot goes once.
D=$(mk_browser_project clean)
set_answer "$(parity_answer '[{"route": "/", "structuralScore": 90, "differences": [], "tokenConflicts": []}]' '[]')"
run_parity "$D" REFERENCE_DIR="$REF75" CHANGED_ROUTES=/ BASE_URL="$BASE"
assert_eq "parity + Local consistency: exits 0" "0" "$RC"
assert_eq "parity + Local consistency: both are checked" "checked checked" "$(jq -r '"\(.localConsistency.status) \(.parity.status)"' "$ART")"
assert_eq "parity + Local consistency: one image more than the pair alone (the reference)" "$((IMAGES_TODAY + 2))" "$(images_sent)"
assert_contains "parity + Local consistency: the render label points to the AFTER image" "$(texts_sent)" \
    "Parity — route / @ 1440px — RENDER: the Local consistency AFTER image of this route above"
assert_eq "parity + Local consistency: …which is not sent again" "0" "$(texts_sent | grep -c 'RENDER (this run)' || true)"
rm -rf "$D"

# FR-14: more judged comparisons than the limit — every pair, no other screenshot.
D=$(mk_browser_project clean)
SEVEN=(a b c d e f g)
R=$(mk_refs $(for r in "${SEVEN[@]}"; do printf '%s ' "$r@1440.png=$PX/ref75.png"; done))
set_answer "$(parity_answer "[$(for r in "${SEVEN[@]}"; do printf '{"route": "/%s", "structuralScore": 90, "differences": [], "tokenConflicts": []},' "$r"; done | sed 's/,$//')]")"
run_parity "$D" ROUTES=/a,/b,/c,/d,/e,/f,/g REFERENCE_DIR="$R"
assert_eq "seven judged: exits 0" "0" "$RC"
assert_eq "seven judged: the request holds the seven pairs only" "14" "$(images_sent)"
assert_eq "seven judged: each reference is labelled" "7" "$(texts_sent | grep -c -- '— REFERENCE' || true)"
assert_eq "seven judged: seven scores" "7" "$(jq '.parity.scores | length' "$ART")"
rm -rf "$D"

kill "$VISION_PID" 2>/dev/null; wait "$VISION_PID" 2>/dev/null

echo ""
echo "========================================="
echo "  ui-harness tests: $PASS passed, $FAIL failed"
echo "========================================="

if [[ "$PASS" -ne "${TEST_UI_HARNESS_EXPECTED_PASS:-0}" ]]; then
    echo "  FAIL: assertion-count drift (expected ${TEST_UI_HARNESS_EXPECTED_PASS:-0}, got $PASS)"
    FAIL=$((FAIL+1))
fi
[[ $FAIL -eq 0 ]]
