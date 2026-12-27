#!/usr/bin/env bash
# check-doc-accuracy.sh — drift gate #1 (#211): documented counts must
# equal their sources, and doc links must resolve.
#
# Checks:
#   1. README skill/agent counts against the real trees:
#      - shared skills        = find shared/skills -name SKILL.md
#      - always rules         = the for-loop list in adapters/claude-code/setup.sh
#      - installed on-demand  = shared - always
#      - installed agents     = adapters/claude-code/.claude/agents/*.md
#      - codex skills         = find adapters/codex -name SKILL.md
#   2. The docs site's content step (site/build-content.mjs --check), which
#      fails on a link in a published document that it cannot resolve. It
#      runs in every mode, needs node 16 or later and nothing else, and
#      with --check deletes and writes nothing. Without a usable node it
#      is a printed SKIPPED, repeated on the last line; with CI set, that
#      is a tooling error instead.
#   3. Lychee link check over README.md + docs/ (linkedin.com and
#      openai.com excluded: both block non-browser clients, so they can
#      only false-positive here). A link that times out after the retries is
#      a warning, repeated on the last line; more than five are a failure.
#
# Usage: scripts/check-doc-accuracy.sh [--counts-only]
#   --counts-only  skip the link check (explicit; lychee otherwise REQUIRED);
#                  the site content step still runs
#
# Exit codes: 0 clean; 1 drift, broken links or a failed site content step;
# 2 usage/tooling error (no lychee without --counts-only; no usable node
# with CI set).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

COUNTS_ONLY=0
case "${1:-}" in
    "") ;;
    --counts-only) COUNTS_ONLY=1 ;;
    *) echo "usage: $0 [--counts-only]" >&2; exit 2 ;;
esac

FAILURES=0
fail() { echo "  DRIFT: $1" >&2; FAILURES=$((FAILURES + 1)); }
ok()   { echo "  ok: $1"; }

# grab <pattern> <file> — prints the numeric claim the pattern pins.
# EVERY occurrence of the wording must agree: disagreeing occurrences
# print CONFLICTING(...) and a pattern that stops matching prints
# MISSING — both compare unequal to the source count, so either IS
# drift (the gate must fail when a pinned wording is rewritten or when
# two copies of the same fact diverge).
grab() {
    local pattern="$1" file="$2" vals
    # `|| true` keeps a no-match grep local to this function: under the
    # script's set -euo pipefail, a vanished wording would otherwise
    # abort the whole run instead of printing the advertised MISSING.
    vals=$(grep -oE "$pattern" "$file" | grep -oE '[0-9]+' | sort -u || true)
    if [[ -z "$vals" ]]; then
        printf 'MISSING'
    elif [[ "$(wc -l <<< "$vals" | tr -d ' ')" -gt 1 ]]; then
        printf 'CONFLICTING(%s)' "$(paste -sd, - <<< "$vals")"
    else
        printf '%s' "$vals"
    fi
}

echo "check-doc-accuracy: generated README blocks"
if bash "$ROOT/scripts/generate-readme-inserts.sh" --check >/dev/null 2>&1; then
    ok "README generated blocks are current"
else
    fail "README generated blocks are stale — run scripts/generate-readme-inserts.sh"
fi

echo "check-doc-accuracy: llms.txt (experimental)"
if bash "$ROOT/scripts/generate-llms-txt.sh" --check >/dev/null 2>&1; then
    ok "llms.txt is current"
else
    fail "llms.txt is stale — run scripts/generate-llms-txt.sh"
fi

# A release map with a notes file is generated from the CHANGELOG and the
# feature catalog, which keep changing while the release is prepared (#576).
# The generator's tagged lines name each stale page and its command; its diff
# is left out here.
echo "check-doc-accuracy: release maps"
if release_map_out=$(bash "$ROOT/scripts/generate-release-map.sh" --check 2>&1); then
    ok "release maps are current ($(sed -n 's/^\[OK\] release maps: //p' <<< "$release_map_out"))"
else
    grep -E '^\[(STALE|MISSING|UNREADABLE|ERROR|FAIL)\]' <<< "$release_map_out" | sed 's/^/    /' >&2 || true
    fail "release maps are stale — run scripts/generate-release-map.sh <version>"
fi

echo "check-doc-accuracy: counts"

# ── Sources of truth ──
SHARED_SKILLS=$(find shared/skills -name SKILL.md | wc -l | tr -d ' ')
ALWAYS_RULES=$(sed -n 's/^ALWAYS_RULES="\([^"]*\)".*/\1/p' adapters/claude-code/setup.sh | head -1 | wc -w | tr -d ' ')
INSTALLED_SKILLS=$((SHARED_SKILLS - ALWAYS_RULES))
AGENTS=$(ls adapters/claude-code/.claude/agents/*.md | wc -l | tr -d ' ')
CODEX_SKILLS=$(find adapters/codex -name SKILL.md | wc -l | tr -d ' ')
[[ "$ALWAYS_RULES" -gt 0 ]] || { echo "could not read the ALWAYS_RULES assignment in adapters/claude-code/setup.sh" >&2; exit 2; }

# ── README claims ──
# The repo-layout tree moved to docs/repo-structure.md in #214 Phase 3.1;
# the claim is pinned wherever it lives, not wherever it used to.
r_shared=$(grab '[0-9]+ skills \(SKILL\.md format, open Agent Skills spec\)' docs/repo-structure.md)
# #214 Phase 3.2 moved these claims out of the README's prose: the counts now
# live in the generated configuration-layers tree (docs/configuration-layers.md)
# and in the install guide's per-adapter table. Each is pinned where it lives.
r_rules=$(grab 'always loaded, [0-9]+ files' docs/configuration-layers.md)
r_ondemand=$(grab 'SKILL\.md format, [0-9]+ skills' docs/configuration-layers.md)
r_agents=$(grab 'utility agents \([0-9]+ files\)' docs/configuration-layers.md)
r_codex=$(grab 'AGENTS\.md` \+ [0-9]+ skills' docs/install.md)

check() {  # <label> <claimed> <actual>
    if [[ "$2" == "$3" ]]; then ok "$1 = $3"; else fail "$1: README says '$2', source says '$3'"; fi
}
check "shared skills (repo-layout tree)"        "$r_shared"        "$SHARED_SKILLS"
check "global rules (configuration layers)"     "$r_rules"         "$ALWAYS_RULES"
check "on-demand skills (configuration layers)" "$r_ondemand"      "$INSTALLED_SKILLS"
check "agents (configuration layers)"           "$r_agents"        "$AGENTS"
check "codex skills (install guide)"            "$r_codex"         "$CODEX_SKILLS"

# ── The install guide's clone pin ──
# The first instruction a new user follows is `git clone --branch vX.Y.Z`.
# Nothing kept it in step with the release: it sat at v1.1.0 while v2.0.0
# was being prepared, which would have handed every new reader the
# superseded release. The version source is adapters/pi/package.json, the
# same carrier the release checks treat as authoritative.
PINNED_CLONE=$(grep -oE 'git clone --branch v[0-9]+\.[0-9]+\.[0-9]+' docs/install.md | head -1 | grep -oE 'v[0-9]+\.[0-9]+\.[0-9]+' || true)
REPO_VERSION="v$(python3 -c "import json;print(json.load(open('adapters/pi/package.json'))['version'])" 2>/dev/null)"
if [[ -z "$PINNED_CLONE" ]]; then
    fail "install guide: no 'git clone --branch vX.Y.Z' line found to check"
else
    check "install guide clone pin" "$PINNED_CLONE" "$REPO_VERSION"
fi
# The update line names the release too (`git fetch origin tag vX.Y.Z`, then
# `git switch --detach vX.Y.Z`). Left at an old tag, it would move a checkout
# to the previous release instead of this one.
PINNED_UPDATE=$(grep -oE '(fetch origin tag|switch --detach) v[0-9]+\.[0-9]+\.[0-9]+' docs/install.md | grep -oE 'v[0-9]+\.[0-9]+\.[0-9]+' || true)
if [[ -z "$PINNED_UPDATE" ]]; then
    fail "install guide: no 'git fetch origin tag vX.Y.Z' update line found to check"
else
    while IFS= read -r pin; do check "install guide update pin" "$pin" "$REPO_VERSION"; done <<< "$PINNED_UPDATE"
fi

# ── Documentation index completeness ──
# lychee proves every link resolves; nothing proved the reverse, so a guide
# could ship unlisted (agent-teams.md and hooks-test-cases.md both did until
# #214 Phase 2.2). The index itself stays hand-curated — its one-line
# descriptions are editorial — but every file has to appear in it.
# Every guide under docs/ must be reachable from the landing page, which is
# rendered from the Learn registry — so an unregistered guide is invisible in
# both the docs tree and the Studio (#214 Phase 3.3).
echo "check-doc-accuracy: docs landing page"
while IFS= read -r doc; do
    [[ "$doc" == "docs/README.md" ]] && continue
    name="${doc#docs/}"
    if grep -qF "($name)" docs/README.md; then
        ok "listed on the landing page: $doc"
    else
        fail "$doc ships but the docs landing page does not list it — add it to the Learn registry"
    fi
done < <(find docs -type f -name '*.md' | sort)

# Every documentation file the repository ships must reach the published site
# (#214 Phase 4.3). The site stages what the Learn registry lists, so a guide
# outside the registry is invisible on the site, on the landing page and in
# the Studio at once — three surfaces, one omission.
echo "check-doc-accuracy: published site coverage"
site_registry="scripts/session_analytics/config_data/learn-sections.json"
# find, not a shell glob: a glob matches immediate children only, and the three
# guides under docs/dgx-spark/ sat outside this check entirely.
while IFS= read -r doc; do
    dir="${doc%/*}"
    if grep -qF "\"$doc\"" "$site_registry" || grep -qF "\"$dir/*.md\"" "$site_registry"; then
        ok "reaches the site: $doc"
    else
        fail "$doc ships but the Learn registry does not list it, so the site, the landing page and the Studio all omit it"
    fi
done < <(find docs shared/docs adapters/*/docs -type f -name '*.md' 2>/dev/null | sort)

echo "check-doc-accuracy: documentation index"
for doc in adapters/claude-code/docs/*.md shared/docs/*.md; do
    [[ -e "$doc" ]] || continue
    if grep -qF "($doc)" README.md; then
        ok "listed: $doc"
    else
        fail "$doc ships but is not linked from the README's Documentation index"
    fi
done

# ── The docs site's content step ──
# A guide that showed link syntax in a code span passed every local gate and
# broke the site build on the pull request (#629). The step is what CI runs,
# less its writes (--check), so gates in one checkout do not disturb each
# other: no packages and no network, about a tenth of a second, so it runs
# under --counts-only too.
SITE_NODE_MIN=16
SITE_SKIPPED=""
echo "check-doc-accuracy: site content step"
if ! node_version=$(node --version 2>/dev/null); then node_version=""; fi
node_major=$(sed -n 's/^v\([0-9][0-9]*\).*/\1/p' <<< "$node_version" | head -1)
if [[ -z "$node_major" || "$node_major" -lt "$SITE_NODE_MIN" ]]; then
    if [[ -z "$node_major" ]]; then
        node_reason="no usable node on PATH"
    else
        node_reason="node $node_version is too old"
    fi
    if [[ -n "${CI:-}" ]]; then
        echo "the site content step needs node $SITE_NODE_MIN or later ($node_reason), and CI is set" >&2
        exit 2
    fi
    SITE_SKIPPED="site content step SKIPPED ($node_reason; it needs node $SITE_NODE_MIN or later)"
    echo "check-doc-accuracy: $SITE_SKIPPED"
elif site_out=$(cd "$ROOT/site" && node build-content.mjs --check 2>&1); then
    ok "site content step: $(sed -n 's/^\[OK\] //p' <<< "$site_out")"
else
    sed 's/^/    /' <<< "$site_out" >&2
    fail "site content step (site/build-content.mjs) failed — see its output above"
fi

LINK_TIMEOUTS_MAX=5
LINKS_SLOW=""
if [[ "$COUNTS_ONLY" -eq 1 ]]; then
    echo "check-doc-accuracy: link check SKIPPED (--counts-only)"
elif ! command -v lychee >/dev/null 2>&1; then
    echo "lychee is required (install it, or pass --counts-only to skip links EXPLICITLY)" >&2
    exit 2
else
    echo "check-doc-accuracy: links (lychee)"
    # 429 is accepted: a site throttling the checker (docs.vllm.ai does,
    # PR #317) is not a broken link, and it fails only in CI where the
    # run is fast enough to trip the limit. Retries cover a host that is
    # briefly down — an NVIDIA URL answered 502 during #359 and was fine
    # minutes later; an outage upstream is not drift in this repository.
    # A link that still times out after them is only reported: a slow badge
    # stopped an auto-build run and failed the pull request that came of it.
    # Many at once mean that the links could not be checked at all.
    links_rc=0
    links_out=$(lychee --no-progress --exclude-all-private --root-dir "$ROOT" \
            --accept '200..299,429' --max-retries 3 --retry-wait-time 5 --accept-timeouts \
            --exclude 'linkedin\.com' --exclude 'openai\.com' README.md 'docs/**/*.md' 2>&1) || links_rc=$?
    printf '%s\n' "$links_out"
    [[ "$links_rc" -eq 0 ]] || fail "broken links (see lychee output above)"
    # each link once, and also when the environment forces colours
    timeouts=$(sed $'s/\x1b\\[[0-9;]*m//g' <<< "$links_out" \
        | sed -n 's/^\[TIMEOUT\] \([^ ]*\).*/\1/p' | sort -u | wc -l | tr -d ' ')
    if [[ "$timeouts" -gt "$LINK_TIMEOUTS_MAX" ]]; then
        fail "$timeouts links timed out, more than $LINK_TIMEOUTS_MAX: the links could not be checked"
    elif [[ "$timeouts" -gt 0 ]]; then
        LINKS_SLOW="$timeouts link(s) timed out and were NOT checked"
        echo "check-doc-accuracy: WARNING: $LINKS_SLOW (see lychee output above)"
    fi
fi

if [[ "$FAILURES" -gt 0 ]]; then
    echo "check-doc-accuracy: FAILED ($FAILURES)${SITE_SKIPPED:+; $SITE_SKIPPED}${LINKS_SLOW:+; $LINKS_SLOW}" >&2
    exit 1
fi
echo "check-doc-accuracy: clean${SITE_SKIPPED:+; $SITE_SKIPPED}${LINKS_SLOW:+; $LINKS_SLOW}"
