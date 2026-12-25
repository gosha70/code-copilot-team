#!/usr/bin/env bash

# test-release-map.sh — the release map generator and its drift check (#576).
#
# Run from the repo root:
#   bash tests/test-release-map.sh
#
# The fixture release 9.9.0 in tests/fixtures/release-map/ carries its
# expected page. After a change to the template or the library, regenerate it
# and review the page diff:
#   F=tests/fixtures/release-map
#   CCT_RELEASE_MAP_NOTES_DIR=$F/notes CCT_RELEASE_MAP_CHANGELOG=$F/CHANGELOG.md \
#   CCT_RELEASE_MAP_CATALOG=$F/catalog.yaml CCT_RELEASE_MAP_OUT_DIR=$F \
#     scripts/generate-release-map.sh 9.9.0
#
# No network. Its own writes run on a copy of the fixture in its temporary
# directory, and the hand-built pages are compared with git at the end. The
# gate it runs, scripts/check-doc-accuracy.sh, also restages the docs site's
# content under site/, which git ignores.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
GEN="$REPO_DIR/scripts/generate-release-map.sh"
FIX="$REPO_DIR/tests/fixtures/release-map"
PAGE_NAME="cct-9.9.0-release-map.html"
HAND_BUILT=(docs/visual/cct-2.1.0-release-map.html docs/visual/cct-2.2.0-release-map.html)
PASS=0
FAIL=0
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

assert() {
  local name="$1" condition="$2"
  if eval "$condition"; then
    echo "  PASS: $name"; PASS=$((PASS + 1))
  else
    echo "  FAIL: $name"; FAIL=$((FAIL + 1))
  fi
}

# A copy of the fixture release in its own directory.
fresh() {
  local d; d="$(mktemp -d "$TMP/fixture.XXXXXX")"
  cp -R "$FIX"/. "$d"/
  echo "$d"
}

# The generator with all four inputs and outputs pointed at a directory laid
# out as the fixture is. Sets RC and OUT.
run_on() {
  local d="$1"; shift
  RC=0
  OUT="$(CCT_RELEASE_MAP_NOTES_DIR="$d/notes" CCT_RELEASE_MAP_CHANGELOG="$d/CHANGELOG.md" \
    CCT_RELEASE_MAP_CATALOG="$d/catalog.yaml" CCT_RELEASE_MAP_OUT_DIR="$d" \
    bash "$GEN" "$@" 2>&1)" || RC=$?
}

# Replace the first occurrence of a string in a file; fail loudly when it is not there.
edit() {
  python3 - "$@" <<'PY'
import sys
path, old, new = sys.argv[1:4]
text = open(path, encoding="utf-8").read()
if old not in text:
    sys.exit(f"edit: {old!r} not in {path}")
open(path, "w", encoding="utf-8").write(text.replace(old, new, 1))
PY
}

no_temp_left() { ! compgen -G "$1/.cct-*" >/dev/null; }

echo "=== Release map generator ==="

# ── the fixture ─────────────────────────────────────────────
echo "--- the fixture"
assert "generator is executable" "[[ -x '$GEN' ]]"
run_on "$FIX" --check
assert "the fixture page is current" "[[ $RC -eq 0 ]]"
assert "--check says how many pages it compared" "grep -qF 'compared 1 page, 0 frozen' <<<\"\$OUT\""

D="$(fresh)"
cat >>"$D/catalog.yaml" <<'YAML'

  - id: delta
    title: Delta, added after the page
    problem: >-
      A feature the page does not show yet.
    maturity: beta
    since: v9.9.0
    adapters:
      claude-code: enforced
      pi: advisory
      codex: advisory
YAML
run_on "$D" --check
assert "an added catalog feature fails --check" "[[ $RC -eq 1 ]]"
assert "  and the message names the page and the command" \
  "grep -qF '[STALE]' <<<\"\$OUT\" && grep -qF '$PAGE_NAME' <<<\"\$OUT\" && grep -qF 'generate-release-map.sh 9.9.0' <<<\"\$OUT\""
CATALOG_CHANGED="$D"

D="$(fresh)"
edit "$D/CHANGELOG.md" "**A second highlight.**" "**A changed highlight.**"
run_on "$D" --check
assert "a changed highlight fails --check, naming the page" "[[ $RC -eq 1 ]] && grep -qF '$PAGE_NAME' <<<\"\$OUT\""

D="$(fresh)"
edit "$D/notes/9.9.0.md" "It starts Claude Code in a cmux workspace." "It starts Claude Code somewhere else."
run_on "$D" --check
assert "a changed notes box fails --check, naming the page" "[[ $RC -eq 1 ]] && grep -qF '$PAGE_NAME' <<<\"\$OUT\""

D="$(fresh)"
edit "$D/$PAGE_NAME" "<h2>Release status</h2>" "<h2>Release status, edited by hand</h2>"
run_on "$D" --check
assert "a hand-edited page fails --check, naming the page" "[[ $RC -eq 1 ]] && grep -qF '$PAGE_NAME' <<<\"\$OUT\""

D="$(fresh)"
printf '\xff\xfe' >>"$D/$PAGE_NAME"
run_on "$D" --check
assert "a page that is not UTF-8 fails --check as unreadable, naming the page" \
  "[[ $RC -eq 1 ]] && grep -qF '[UNREADABLE]' <<<\"\$OUT\" && grep -qF '$PAGE_NAME' <<<\"\$OUT\" && ! grep -qF '[STALE]' <<<\"\$OUT\""

D="$(fresh)"
rm "$D/$PAGE_NAME"
run_on "$D" --check
assert "a missing page fails --check, naming the page" \
  "[[ $RC -eq 1 ]] && grep -qF '[MISSING]' <<<\"\$OUT\" && grep -qF '$PAGE_NAME' <<<\"\$OUT\""

D="$(fresh)"
run_on "$D" 9.9.0
assert "writing the fixture again gives the committed page" "[[ $RC -eq 0 ]] && cmp -s '$D/$PAGE_NAME' '$FIX/$PAGE_NAME'"
assert "  and leaves no temporary file" "no_temp_left '$D'"

# ── a frozen release ────────────────────────────────────────
echo "--- a frozen release"
D="$CATALOG_CHANGED"
edit "$D/notes/9.9.0.md" "frozen: false" "frozen: true"
run_on "$D" --check
assert "a frozen page passes --check with the catalog changed" "[[ $RC -eq 0 ]]"
assert "  and --check counts it as frozen, comparing no page" "grep -qF 'compared no page, 1 frozen' <<<\"\$OUT\""
cp "$D/$PAGE_NAME" "$TMP/frozen.bak"
run_on "$D" 9.9.0
assert "writing a frozen page is refused, naming the flag" "[[ $RC -eq 1 ]] && grep -qF 'frozen: true' <<<\"\$OUT\""
assert "  and the page is as it was" "cmp -s '$D/$PAGE_NAME' '$TMP/frozen.bak' && no_temp_left '$D'"
rm "$D/$PAGE_NAME"
run_on "$D" --check
assert "a frozen release with no page fails --check, naming it" "[[ $RC -eq 1 ]] && grep -qF '$PAGE_NAME' <<<\"\$OUT\""

# ── real data ───────────────────────────────────────────────
echo "--- real data: 2.2.0 from the repository's CHANGELOG and catalog"
R="$(mktemp -d "$TMP/real.XXXXXX")"
mkdir -p "$R/notes" "$R/out"
sed 's/^version: 9\.9\.0$/version: 2.2.0/' "$FIX/notes/9.9.0.md" >"$R/notes/2.2.0.md"
RC=0
OUT="$(CCT_RELEASE_MAP_NOTES_DIR="$R/notes" CCT_RELEASE_MAP_CHANGELOG="$REPO_DIR/CHANGELOG.md" \
  CCT_RELEASE_MAP_CATALOG="$REPO_DIR/shared/features/catalog.yaml" CCT_RELEASE_MAP_OUT_DIR="$R/out" \
  bash "$GEN" 2.2.0 2>&1)" || RC=$?
REAL="$R/out/cct-2.2.0-release-map.html"
assert "a page for 2.2.0 is generated from the real sources" "[[ $RC -eq 0 && -f '$REAL' ]]"
HAND="$REPO_DIR/docs/visual/cct-2.2.0-release-map.html"
for count in "13 Added" "4 Security" "12 Changed" "12 Fixed"; do
  assert "it counts $count, as the hand-built page does" \
    "grep -qF '<span class=\"pill\">$count</span>' '$REAL' && grep -qF '<span class=\"pill\">$count</span>' '$HAND'"
done
assert "it has 10 highlight boxes and 12 upgrade steps, as the hand-built page says" \
  "[[ \$(grep -c 'class=\"box highlight\"' '$REAL') -eq 10 && \$(grep -c '<div class=\"box step\">' '$REAL') -eq 12 ]] && grep -qF '10 highlights and 12 upgrade notes' '$HAND'"
FEATURES="$("$REPO_DIR/scripts/cct" features --json | python3 -c 'import json, sys; print(len(json.load(sys.stdin)))')"
assert "it has one matrix row per feature of the real catalog ($FEATURES)" \
  "[[ \$(grep -c '<tr tabindex=\"0\" data-select=\"tools-feature-' '$REAL') -eq $FEATURES ]]"

# ── the page ────────────────────────────────────────────────
echo "--- the page"
PAGE="$FIX/$PAGE_NAME"
for p in "$PAGE" "$REAL"; do
  n="$(basename "$p")"
  assert "$n: no stylesheet link, script source, @import or url()" \
    "! grep -qiE '<link|<script[^>]*src=|@import|url\\(' '$p'"
  assert "$n: no absolute path of this machine" "! grep -qF '$REPO_DIR' '$p' && ! grep -qF '$TMP' '$p'"
  RC=0
  STRUCT="$(python3 - "$p" <<'PY' 2>&1
import re
import sys
from html.parser import HTMLParser

WATCH = {"section", "table", "ul", "button"}


class Walk(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack, self.errors, self.ids, self.selects, self.tabs = [], [], [], [], []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.append(a["id"])
        if "data-select" in a:
            self.selects.append(a["data-select"])
        if "data-tab" in a:
            self.tabs.append(a["data-tab"])
        if tag in WATCH:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in WATCH:
            if not self.stack or self.stack[-1] != tag:
                self.errors.append(f"</{tag}> closes {self.stack[-1] if self.stack else 'nothing'}")
            else:
                self.stack.pop()


w = Walk()
w.feed(open(sys.argv[1], encoding="utf-8").read())
w.close()
if w.stack:
    w.errors.append(f"unclosed: {w.stack}")
dupes = sorted({i for i in w.ids if w.ids.count(i) > 1})
if dupes:
    w.errors.append(f"duplicate ids: {dupes}")
ids = set(w.ids)
for s in w.selects:
    if f"detail-{s}" not in ids:
        w.errors.append(f"box {s} names no detail")
for t in w.tabs:
    if f"view-{t}" not in ids:
        w.errors.append(f"tab {t} has no view")
if not w.tabs:
    w.errors.append("no tabs")
print("\n".join(w.errors))
sys.exit(1 if w.errors else 0)
PY
)" || RC=$?
  assert "$n: every section, table, list and button is closed; ids unique; every box and tab has its part" "[[ $RC -eq 0 ]]"
  [[ $RC -eq 0 ]] || echo "$STRUCT" | sed 's/^/    /'
done
A="$(fresh)"; B="$(fresh)"
rm "$A/$PAGE_NAME" "$B/$PAGE_NAME"
run_on "$A" 9.9.0; run_on "$B" 9.9.0
assert "two runs in two places give the same bytes" "cmp -s '$A/$PAGE_NAME' '$B/$PAGE_NAME'"
assert "the page holds every tab of the notes, in order" \
  "[[ \"\$(grep -o 'data-tab=\"[a-z-]*\"' '$PAGE' | tr '\n' ' ')\" == 'data-tab=\"status\" data-tab=\"whats-new\" data-tab=\"parts\" data-tab=\"first-session\" data-tab=\"upgrade\" data-tab=\"commands\" data-tab=\"tools\" data-tab=\"next\" ' ]]"
assert "a fenced block has a Copy button" "grep -qF '</code></pre><button class=\"copy\" type=\"button\">Copy</button>' '$PAGE'"
assert "a relative link points at the tag on GitHub" "grep -qF 'href=\"https://github.com/gosha70/code-copilot-team/blob/v9.9.0/docs/releasing.md\"' '$PAGE'"
assert "an issue number links to the issue" "grep -qF 'href=\"https://github.com/gosha70/code-copilot-team/issues/201\"' '$PAGE'"
assert "an issue number inside code stays text" "grep -qF '<code>code #7</code>' '$PAGE'"
# One line of text through the library's inline renderer; a second argument
# of 0 renders it as inside a box's button (links=False).
render() {
  python3 - "$REPO_DIR/scripts/lib" "$1" "${2:-1}" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import release_map
print(release_map.inline(sys.argv[2], release_map.Context("https://github.com/o/r", "9.9.0"), links=sys.argv[3] == "1"))
PY
}
assert "a link whose label starts with code is a link holding the code" \
  "[[ \"\$(render '[\`code\`](docs/a.md)')\" == '<a href=\"https://github.com/o/r/blob/v9.9.0/docs/a.md\" target=\"_blank\" rel=\"noopener\"><code>code</code></a>' ]]"
assert "a refused link shows its target as written and its label read" \
  "[[ \"\$(render '[**b** <i>](javascript:x)')\" == '[<b>b</b> &lt;i&gt;](javascript:x)' ]]"
assert "inside a button a link shows its label, as a button holds no link" \
  "[[ \"\$(render 'see [the **steps**](docs/a.md) and #5' 0)\" == 'see the <b>steps</b> and #5' ]]"
assert "inside a button a refused link shows its label alone too" \
  "[[ \"\$(render '[x](javascript:y)' 0)\" == 'x' ]]"
assert "a feature new in the release is marked" "grep -qF '<span class=\"tag new\">v9.9.0</span>' '$PAGE'"

# ── escaping ────────────────────────────────────────────────
echo "--- escaping"
for src in notes changelog catalog; do
  assert "text with <script>, & and \" from the $src arrives escaped" \
    "grep -qF '&lt;script&gt;alert(&quot;$src&quot;)&lt;/script&gt;' '$PAGE'"
done
assert "an & from each source is escaped" \
  "grep -qF 'ships &amp; sails' '$PAGE' && grep -qF 'an ampersand &amp; a &quot;quote&quot;' '$PAGE' && grep -qF 'Alpha &amp; &quot;omega&quot;' '$PAGE'"
assert "the page has no <script> beyond the template's one" "[[ \$(grep -oi '<script' '$PAGE' | wc -l | tr -d ' ') -eq 1 ]]"
assert "no source text reaches the page unescaped" "! grep -qF 'alert(\"' '$PAGE'"

# ── refusals ────────────────────────────────────────────────
echo "--- refusals"
D="$(fresh)"; cp "$D/$PAGE_NAME" "$TMP/page.bak"
page_kept() { cmp -s "$D/$PAGE_NAME" "$TMP/page.bak" && no_temp_left "$D"; }

cp "$D/notes/9.9.0.md" "$TMP/notes.bak"
printf '\n## Extras\n\nNot a section.\n' >>"$D/notes/9.9.0.md"
run_on "$D" 9.9.0
assert "an unknown ## section is refused (exit 1), naming the notes file" \
  "[[ $RC -eq 1 ]] && grep -qF 'notes/9.9.0.md' <<<\"\$OUT\" && grep -qF '## Extras' <<<\"\$OUT\""
assert "  and the page is as it was" "page_kept"
run_on "$D" --check
assert "  and --check stops on it too" "[[ $RC -eq 1 ]] && grep -qF '## Extras' <<<\"\$OUT\""
cp "$TMP/notes.bak" "$D/notes/9.9.0.md"

edit "$D/notes/9.9.0.md" "version: 9.9.0" "version: 9.9.1"
run_on "$D" 9.9.0
assert "a version that is not the file's name is refused, naming the file" \
  "[[ $RC -eq 1 ]] && grep -qF 'notes/9.9.0.md' <<<\"\$OUT\" && grep -qF 'file' <<<\"\$OUT\""
assert "  and the page is as it was" "page_kept"
cp "$TMP/notes.bak" "$D/notes/9.9.0.md"

sed 's/^version: 9\.9\.0$/version: 9.9.1/' "$TMP/notes.bak" >"$D/notes/9.9.1.md"
run_on "$D" 9.9.1
assert "a release with no CHANGELOG section is refused, naming the CHANGELOG" \
  "[[ $RC -eq 1 ]] && grep -qF 'CHANGELOG.md' <<<\"\$OUT\" && grep -qF '## [9.9.1]' <<<\"\$OUT\""
assert "  and leaves no page" "[[ ! -e '$D/cct-9.9.1-release-map.html' ]] && no_temp_left '$D'"
rm "$D/notes/9.9.1.md"

cp "$D/CHANGELOG.md" "$TMP/changelog.bak"
edit "$D/CHANGELOG.md" "- **A second highlight.** It" "- A second highlight. It"
run_on "$D" 9.9.0
assert "a highlight without a bold lead is refused, naming the CHANGELOG and its line" \
  "[[ $RC -eq 1 ]] && grep -qE 'CHANGELOG\\.md:[0-9]+: .*bold lead' <<<\"\$OUT\""
assert "  and the page is as it was" "page_kept"
cp "$TMP/changelog.bak" "$D/CHANGELOG.md"

edit "$D/CHANGELOG.md" "- **A second highlight.** It" "* **A second highlight.** It"
run_on "$D" 9.9.0
assert "a * bullet in a CHANGELOG group is refused, naming the CHANGELOG and its line" \
  "[[ $RC -eq 1 ]] && grep -qE 'CHANGELOG\\.md:[0-9]+: .*only - bullets' <<<\"\$OUT\""
assert "  and the page is as it was" "page_kept"
cp "$TMP/changelog.bak" "$D/CHANGELOG.md"

edit "$D/CHANGELOG.md" "and #101." "and #101.

* A star bullet in the summary."
run_on "$D" 9.9.0
assert "a * bullet in the CHANGELOG summary is refused, naming the CHANGELOG and its line" \
  "[[ $RC -eq 1 ]] && grep -qE 'CHANGELOG\\.md:[0-9]+: .*summary.*only - bullets' <<<\"\$OUT\""
assert "  and the page is as it was" "page_kept"
cp "$TMP/changelog.bak" "$D/CHANGELOG.md"

edit "$D/CHANGELOG.md" "- **Three.** An added entry.
" "- **Three.** An added entry.

\`\`\`
- a dash line in a code sample
\`\`\`
"
run_on "$D" 9.9.0
assert "a - line in a fenced block under ### Added is not counted" "[[ $RC -eq 0 ]] && page_kept"
cp "$TMP/changelog.bak" "$D/CHANGELOG.md"

# An unclosed fence turns every heading after it into text (FR-1): the line
# named is the fence's own.
edit "$D/CHANGELOG.md" "indented line.

### Upgrade notes" "indented line.

### Notes

\`\`\`
an unclosed block

### Upgrade notes"
run_on "$D" 9.9.0
assert "an unclosed fence in a ### group before ### Upgrade notes is refused, naming the CHANGELOG and the fence's line" \
  "[[ $RC -eq 1 ]] && grep -qF 'CHANGELOG.md:26: a fenced block is not closed' <<<\"\$OUT\""
assert "  and the page is as it was" "page_kept"
cp "$TMP/changelog.bak" "$D/CHANGELOG.md"

edit "$D/CHANGELOG.md" "- **Security one.** A security entry.
" "- **Security one.** A security entry.

\`\`\`
an unclosed block
"
run_on "$D" 9.9.0
assert "an unclosed fence in the section's last group is refused, naming the CHANGELOG and the fence's line" \
  "[[ $RC -eq 1 ]] && grep -qF 'CHANGELOG.md:52: a fenced block is not closed' <<<\"\$OUT\""
assert "  and the page is as it was" "page_kept"
cp "$TMP/changelog.bak" "$D/CHANGELOG.md"

edit "$D/CHANGELOG.md" "and #101." "and #101.

\`\`\`
an unclosed block"
run_on "$D" 9.9.0
assert "an unclosed fence in the section's summary is refused, naming the CHANGELOG and the fence's line" \
  "[[ $RC -eq 1 ]] && grep -qF 'CHANGELOG.md:18: a fenced block is not closed' <<<\"\$OUT\""
assert "  and the page is as it was" "page_kept"
cp "$TMP/changelog.bak" "$D/CHANGELOG.md"

# A derived group given twice would replace the first (FR-2).
edit "$D/CHANGELOG.md" "### Security" "### Highlights

- **Again.** A second highlights group.

### Security"
run_on "$D" 9.9.0
assert "a second ### Highlights is refused, naming the CHANGELOG and its line" \
  "[[ $RC -eq 1 ]] && grep -qF 'CHANGELOG.md:48: ### Highlights is given twice' <<<\"\$OUT\""
assert "  and the page is as it was" "page_kept"
cp "$TMP/changelog.bak" "$D/CHANGELOG.md"

edit "$D/CHANGELOG.md" "### Security" "### Upgrade notes

- **Again.** A second upgrade notes group.

### Security"
run_on "$D" 9.9.0
assert "a second upgrade notes group is refused, naming the CHANGELOG and its line" \
  "[[ $RC -eq 1 ]] && grep -qF 'CHANGELOG.md:48: ### Upgrade notes is given twice: the section already has upgrade notes' <<<\"\$OUT\""
assert "  and the page is as it was" "page_kept"
cp "$TMP/changelog.bak" "$D/CHANGELOG.md"

printf '\n```\nan unclosed block\n' >>"$D/notes/9.9.0.md"
run_on "$D" 9.9.0
assert "an unclosed fence in the notes is refused, naming the notes file and the fence's line" \
  "[[ $RC -eq 1 ]] && grep -qF 'notes/9.9.0.md:84: a fenced block is not closed' <<<\"\$OUT\""
assert "  and the page is as it was" "page_kept"
cp "$TMP/notes.bak" "$D/notes/9.9.0.md"

edit "$D/notes/9.9.0.md" "It starts Claude Code in a cmux workspace." "* It starts Claude Code in a cmux workspace."
run_on "$D" 9.9.0
assert "a * bullet in the notes is refused, naming the notes file and its line" \
  "[[ $RC -eq 1 ]] && grep -qE 'notes/9\\.9\\.0\\.md:48: .*only - bullets' <<<\"\$OUT\""
assert "  and the page is as it was" "page_kept"
cp "$TMP/notes.bak" "$D/notes/9.9.0.md"

edit "$D/notes/9.9.0.md" "|---|---|---|
| The launcher" "| The launcher"
run_on "$D" 9.9.0
assert "a table with no separator row is refused, naming the notes file and its line" \
  "[[ $RC -eq 1 ]] && grep -qE 'notes/9\\.9\\.0\\.md:39: .*separator' <<<\"\$OUT\""
assert "  and the page is as it was" "page_kept"
cp "$TMP/notes.bak" "$D/notes/9.9.0.md"

edit "$D/notes/9.9.0.md" "| Start a session | \`cct start\` | \`cct start\` |
" ""
run_on "$D" 9.9.0
assert "a table with no rows is refused, naming the notes file and its line" \
  "[[ $RC -eq 1 ]] && grep -qE 'notes/9\\.9\\.0\\.md:71: .*no rows' <<<\"\$OUT\""
assert "  and the page is as it was" "page_kept"
cp "$TMP/notes.bak" "$D/notes/9.9.0.md"

sed 's/^version: 9\.9\.0$/version: foo/' "$TMP/notes.bak" >"$TMP/foo.md"
RC=0
OUT="$(python3 - "$REPO_DIR/scripts/lib" "$TMP/foo.md" 2>&1 <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import release_map
release_map.read_notes(Path(sys.argv[2]))
PY
)" || RC=$?
assert "the library refuses a notes file not named <version>.md, naming it" \
  "[[ $RC -ne 0 ]] && grep -qF 'foo.md is not' <<<\"\$OUT\""

run_on "$D" 9.8.0
assert "a version with no notes file is never written" \
  "[[ $RC -eq 1 ]] && grep -qF 'notes/9.8.0.md' <<<\"\$OUT\" && [[ ! -e '$D/cct-9.8.0-release-map.html' ]]"

for var in CCT_RELEASE_MAP_NOTES_DIR CCT_RELEASE_MAP_CHANGELOG CCT_RELEASE_MAP_CATALOG; do
  for mode in 9.9.0 --check; do
    RC=0
    OUT="$(env "$var=$FIX/x" bash "$GEN" "$mode" 2>&1)" || RC=$?
    assert "$var without CCT_RELEASE_MAP_OUT_DIR is refused for $mode (exit 2), naming both" \
      "[[ $RC -eq 2 ]] && grep -qF '$var' <<<\"\$OUT\" && grep -qF 'CCT_RELEASE_MAP_OUT_DIR' <<<\"\$OUT\""
  done
done
assert "  and no page reached docs/visual" "[[ ! -e '$REPO_DIR/docs/visual/$PAGE_NAME' ]] && no_temp_left '$REPO_DIR/docs/visual'"

for args in "" "9.9" "9.9.0x" "--write" "9.9.0 9.9.1" "--check extra"; do
  RC=0
  # shellcheck disable=SC2086  # the words are the arguments
  bash "$GEN" $args >/dev/null 2>&1 || RC=$?
  assert "usage error for '${args}' (exit 2)" "[[ $RC -eq 2 ]]"
done

# ── the gate ────────────────────────────────────────────────
echo "--- the gate: check-doc-accuracy.sh"
gate_on() {
  local d="$1"
  RC=0
  OUT="$(CCT_RELEASE_MAP_NOTES_DIR="$d/notes" CCT_RELEASE_MAP_CHANGELOG="$d/CHANGELOG.md" \
    CCT_RELEASE_MAP_CATALOG="$d/catalog.yaml" CCT_RELEASE_MAP_OUT_DIR="$d" \
    bash "$REPO_DIR/scripts/check-doc-accuracy.sh" --counts-only 2>&1)" || RC=$?
}
gate_on "$FIX"
assert "the gate reports the current fixture page as current" \
  "grep -qF 'ok: release maps are current (compared 1 page, 0 frozen)' <<<\"\$OUT\""
D="$(fresh)"
edit "$D/CHANGELOG.md" "**A second highlight.**" "**A changed highlight.**"
gate_on "$D"
assert "the gate fails on a stale release map with a DRIFT line for the release maps" \
  "[[ $RC -eq 1 ]] && grep -qF 'DRIFT: release maps are stale' <<<\"\$OUT\""
assert "  and names the page and its command" \
  "grep -qF '[STALE]' <<<\"\$OUT\" && grep -qF '$PAGE_NAME' <<<\"\$OUT\" && grep -qF 'generate-release-map.sh 9.9.0' <<<\"\$OUT\""

# ── the repository and the hand-built pages ─────────────────
echo "--- the repository"
RC=0
OUT="$(bash "$GEN" --check 2>&1)" || RC=$?
assert "--check on the repository passes" "[[ $RC -eq 0 ]] && grep -qF 'release maps: compared' <<<\"\$OUT\""
RC=0
bash "$GEN" 2.2.0 >/dev/null 2>&1 || RC=$?
assert "the hand-built 2.2.0 page, with no notes file, is not written" "[[ $RC -eq 1 ]]"
assert "the hand-built pages are what git has" \
  "git -C '$REPO_DIR' diff --quiet HEAD -- ${HAND_BUILT[*]} && [[ -z \"\$(git -C '$REPO_DIR' status --porcelain -- ${HAND_BUILT[*]})\" ]]"

echo ""
echo "========================================="
printf "  Results: %d passed, %d failed\n" "$PASS" "$FAIL"
echo "========================================="
[[ $FAIL -gt 0 ]] && exit 1
exit 0
