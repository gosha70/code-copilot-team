#!/usr/bin/env bash

# test-doc-gates.sh — the documentation gates in check-doc-accuracy.sh
# (#214 Phases 3.3 and 4.3).
#
# These gates answer "does every shipped guide reach its readers?" — the
# landing page, the published site, and the README's index. They are tested
# by planting a file the registry does not know about and asserting each gate
# names it, then removing it.
#
# The gate also runs the docs site's content step (#629). Guides planted in
# adapters/pi/docs/, which a registry glob covers, are among the documents it
# reads. While one is planted the README's generated blocks may be stale, so
# those cases look at the content step's own lines, not at a clean exit. The
# gate writes nothing; staged copies are read from a temporary tree of links
# to this one with its own site/, so the suite does not touch site/ here. The
# cases with no usable node put a stub first on PATH. The rest need node 16 or
# later.
#
# Run from the repo root:
#   bash tests/test-doc-gates.sh

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
GATE="$REPO_DIR/scripts/check-doc-accuracy.sh"
PASS=0
FAIL=0
PLANTED=()
TMP=$(mktemp -d)
TREE="$TMP/tree"
STAGED="$TREE/site/src/content/docs"

# Planted guides go, also when an assertion fails.
cleanup() {
  local f
  for f in "${PLANTED[@]:-}"; do [[ -n "$f" ]] && rm -f "$f"; done
  rm -rf "$TMP"
}
trap cleanup EXIT

assert() {
  local name="$1" condition="$2"
  if eval "$condition"; then
    echo "  PASS: $name"; PASS=$((PASS + 1))
  else
    echo "  FAIL: $name"; FAIL=$((FAIL + 1))
  fi
}

plant() {  # <path> — a guide no registry lists
  printf '# Unregistered\n\nPlanted by tests/test-doc-gates.sh.\n' > "$REPO_DIR/$1"
  PLANTED+=("$REPO_DIR/$1")
}

plant_guide() {  # <path> — a guide, its text on stdin
  PLANTED+=("$REPO_DIR/$1")
  cat > "$REPO_DIR/$1"
}

content_step() { (cd "$TREE/site" && node build-content.mjs "$@" 2>&1); }

site_files() { (cd "$TREE/site" && find . -type d -print -o -type f -exec cksum {} + | sort); }

echo "=== documentation gates ==="

cd "$REPO_DIR"
mkdir -p "$TREE/site"
for entry in "$REPO_DIR"/* "$REPO_DIR"/.[!.]*; do
  [[ "${entry##*/}" == site ]] || ln -s "$entry" "$TREE/"
done
cp site/build-content.mjs "$TREE/site/"

STATUS_BEFORE=$(git status --porcelain)
CLEAN_OUT=$(bash "$GATE" --counts-only 2>&1) || true
STATUS_AFTER=$(git status --porcelain)
assert "the tree as committed passes the gates" "grep -q 'check-doc-accuracy: clean' <<<\"\$CLEAN_OUT\""
assert "the site content step runs under --counts-only and checks the documents" \
  "grep -qE '^  ok: site content step: checked [0-9]+ documents' <<<\"\$CLEAN_OUT\""
assert "the gate leaves git status as it found it" "[[ \"\$STATUS_BEFORE\" == \"\$STATUS_AFTER\" ]]"

# ── the gate's content step writes nothing ───────────────────
SITE_BEFORE=$(site_files)
RC=0; content_step --check >/dev/null || RC=$?
assert "the check mode passes where nothing is staged, and creates nothing" \
  "[[ $RC -eq 0 && ! -e '$STAGED' && \"\$SITE_BEFORE\" == \"\$(site_files)\" ]]"
content_step >/dev/null || true
echo "a page the real step would delete" > "$STAGED/zz-left.md"
SITE_BEFORE=$(site_files)
PIDS=()
for i in 1 2 3 4 5 6; do
  bash "$TREE/scripts/check-doc-accuracy.sh" --counts-only > "$TMP/gate.$i" 2>&1 &
  PIDS+=("$!")
done
for pid in "${PIDS[@]}"; do wait "$pid" || true; done
assert "the content step passes in six gates started together in one checkout" \
  "[[ \$(cat '$TMP'/gate.? | grep -cE '^  ok: site content step: checked') -eq 6 ]]"
assert "  and they leave the staged site byte for byte as it was" \
  "[[ \"\$SITE_BEFORE\" == \"\$(site_files)\" ]]"

# ── the home page keeps the comments of its install example ──
COMMENT=$(grep -m1 '^# ' README.md)
assert "the home page keeps the first shell comment of the README's install example" \
  "grep -qxF \"\$COMMENT\" '$STAGED/index.md'"

# ── a guide directly under docs/ ─────────────────────────────
plant "docs/zz-unregistered-guide.md"
OUT=$(bash "$GATE" --counts-only 2>&1) || true
assert "an unregistered guide fails the site-coverage gate" \
  "grep -q 'docs/zz-unregistered-guide.md ships but the Learn registry' <<<\"\$OUT\""
assert "an unregistered guide fails the landing-page gate" \
  "grep -q 'docs/zz-unregistered-guide.md ships but the docs landing page' <<<\"\$OUT\""
rm -f "$REPO_DIR/docs/zz-unregistered-guide.md"

# ── a guide in a SUBDIRECTORY ────────────────────────────────
# The gates globbed docs/*.md, which matches immediate children only: all
# three guides under docs/dgx-spark/ were outside the checks entirely, and a
# new one there passed silently (#359 review).
plant "docs/dgx-spark/zz-unregistered-nested.md"
OUT=$(bash "$GATE" --counts-only 2>&1) || true
assert "a nested unregistered guide fails the site-coverage gate" \
  "grep -q 'docs/dgx-spark/zz-unregistered-nested.md ships but the Learn registry' <<<\"\$OUT\""
assert "a nested unregistered guide fails the landing-page gate" \
  "grep -q 'docs/dgx-spark/zz-unregistered-nested.md ships but the docs landing page' <<<\"\$OUT\""
rm -f "$REPO_DIR/docs/dgx-spark/zz-unregistered-nested.md"

# ── the nested guides that DO exist are checked, not skipped ──
OUT=$(bash "$GATE" --counts-only 2>&1) || true
for existing in docs/dgx-spark/setup-cookbook.md docs/dgx-spark/vllm-qwen38.md docs/dgx-spark/runbook-qwen38.md; do
  assert "checked, not skipped: $existing" "grep -q 'reaches the site: $existing' <<<\"\$OUT\""
done

# ── an adapter guide, which lives two directories down ───────
plant "adapters/pi/docs/zz-unregistered-adapter-guide.md"
OUT=$(bash "$GATE" --counts-only 2>&1) || true
# adapters/*/docs is registered as a glob, so this one is covered by the glob
# and must PASS — the gate's job is to catch what no registry entry covers.
assert "a guide inside a globbed directory is covered by that glob" \
  "grep -q 'reaches the site: adapters/pi/docs/zz-unregistered-adapter-guide.md' <<<\"\$OUT\""
rm -f "$REPO_DIR/adapters/pi/docs/zz-unregistered-adapter-guide.md"

# ── the site content step: a dead link fails the gate ────────
# A stub lychee stands in for the link check, so the full mode runs offline.
mkdir -p "$TMP/lychee"
printf '#!/bin/sh\nexit 0\n' > "$TMP/lychee/lychee"
chmod +x "$TMP/lychee/lychee"
plant_guide "adapters/pi/docs/zz-dead-link.md" <<'EOF'
# Dead link

Planted by tests/test-doc-gates.sh: [a dead link](zz-missing-target.md), and
[a page an earlier run staged](../../../site/src/content/docs/zz-left.md).
EOF
CHECK_RC=0; CHECK_OUT=$(content_step --check) || CHECK_RC=$?
REAL_RC=0; REAL_OUT=$(content_step) || REAL_RC=$?
assert "the check mode fails on the same dead links as the real step, with the same output" \
  "[[ $CHECK_RC -eq 1 && $REAL_RC -eq 1 && \"\$CHECK_OUT\" == \"\$REAL_OUT\" ]] && grep -q '2 unresolved' <<<\"\$REAL_OUT\""
for mode in --counts-only full; do
  RC=0
  if [[ "$mode" == full ]]; then
    OUT=$(PATH="$TMP/lychee:$PATH" bash "$GATE" 2>&1) || RC=$?
  else
    OUT=$(bash "$GATE" --counts-only 2>&1) || RC=$?
  fi
  assert "a dead link in a published guide fails the gate ($mode), with a DRIFT line for the site content step" \
    "[[ $RC -eq 1 ]] && grep -q 'DRIFT: site content step' <<<\"\$OUT\""
  assert "  and the step's output names the guide and the target ($mode)" \
    "grep -qF 'adapters/pi/docs/zz-dead-link.md links to adapters/pi/docs/zz-missing-target.md' <<<\"\$OUT\""
done
rm -f "$REPO_DIR/adapters/pi/docs/zz-dead-link.md"

# ── the site content step leaves code alone ──────────────────
# Every link below is dead, and every one sits inside code.
plant_guide "adapters/pi/docs/zz-code-examples.md" <<'EOF'
# Code examples

A single-backtick span: `[one](zz-missing-1.md)` ends here.

A double-backtick span: ``[two](zz-missing-2.md) holds a ` inside`` ends here.

A span over a line break: `it starts here and
[three](zz-missing-3.md) ends here` and that is all.

```text
[four](zz-missing-4.md)
```

~~~
[five](zz-missing-5.md)
~~~

- a list item

  ```
  [six](zz-missing-6.md)
  ```

> ```
> [seven](zz-missing-7.md)
> ```

````markdown
```
[eight](zz-missing-8.md)
```
````

An image in a span: `<img src="/docs/images/zz-missing-9.png">` ends here.

~~~
```
[ten](zz-missing-10.md)
~~~

```
~~~
[eleven](zz-missing-11.md)
```
EOF
# Every link below is real, and none sits inside code.
plant_guide "adapters/pi/docs/zz-real-links.md" <<'EOF'
# Real links

Beside a span: `code` and [a](../../../docs/install.md#sc3-beside).

[`a code span as the text`](../../../docs/install.md#sc3-code-text)

After a stray ` backtick: [b](../../../docs/install.md#sc3-after-stray)

- an item with a stray ` backtick
- the next item [c](../../../docs/install.md#sc3-list) and a later ` backtick

| Column | Other |
|--------|-------|
| a stray ` backtick | x |
| [d](../../../docs/install.md#sc3-row) | a later ` backtick |
| a stray ` | [e](../../../docs/install.md#sc3-cell) | a later ` |

A paragraph with a stray ` backtick.

The next paragraph [f](../../../docs/install.md#sc3-paragraph) and a later ` backtick.

Escaped: \` [g](../../../docs/install.md#sc3-escaped) \` and done.

```
a closed fence
```

After the fence [h](../../../docs/install.md#sc3-after-fence) and a stray ` backtick.

> ```
> a fence in a block quote, never closed

After the quote [i](../../../docs/install.md#sc3-after-unclosed)

```
another fence
```

  ~~~
  a fence closed by a line indented less than its first
~~~

After it [j](../../../docs/install.md#sc3-closed-outside)

~~~
another fence
~~~

  ~~~
a fence whose body is indented less too
~~~

After it [k](../../../docs/install.md#sc3-body-outside)

~~~
another fence
~~~

````
a fence that holds a deeper run
    ````
````

After it [n](../../../docs/install.md#sc3-deeper-run)

````
another fence
````

A title with a stray ` backtick
---
Under it [l](../../../docs/install.md#sc3-setext) and a later ` backtick.

- an item with a fence that the next unindented line ends

  ```
Outside the item [m](../../../docs/install.md#sc3-left-list)
```
EOF
# The first "# " line is a comment in a code block, and the title is below it.
plant_guide "adapters/pi/docs/zz-late-title.md" <<'EOF'
```bash
# a comment, not the title
```

# The late title
EOF
OUT=$(bash "$GATE" --counts-only 2>&1) || true
assert "dead links inside code leave the site content step ok" \
  "grep -qE '^  ok: site content step: checked' <<<\"\$OUT\""
content_step >/dev/null || true
LATE="$STAGED/pi/zz-late-title.md"
assert "a comment in a code block is neither removed nor taken as the title; the title below it is" \
  "grep -qxF '# a comment, not the title' '$LATE' && grep -qxF 'title: \"The late title\"' '$LATE' && ! grep -qxF '# The late title' '$LATE'"
EXAMPLES="$STAGED/pi/zz-code-examples.md"
for n in 1 2 3 4 5 6 7 8 10 11; do
  assert "  the example link $n is staged as written" "grep -qF '](zz-missing-$n.md)' '$EXAMPLES'"
done
assert "  the <img> in a span is staged as written" \
  "grep -qF '<img src=\"/docs/images/zz-missing-9.png\">' '$EXAMPLES'"
# Past its frontmatter, the staged copy is the guide less its H1 (line 1),
# byte for byte: no link and no <img> in it was rewritten.
assert "  the whole guide is staged as written, past its frontmatter" \
  "diff <(sed 1d '$REPO_DIR/adapters/pi/docs/zz-code-examples.md' | sed '/./,\$!d') <(awk 'f >= 2; /^---\$/ { f++ }' '$EXAMPLES') >/dev/null"
REAL="$STAGED/pi/zz-real-links.md"
for anchor in beside code-text after-stray list row cell paragraph escaped after-fence after-unclosed \
    closed-outside body-outside deeper-run setext left-list; do
  assert "the real link sc3-$anchor is rewritten" \
    "grep -qF 'install/#sc3-$anchor)' '$REAL' && ! grep -qF 'docs/install.md#sc3-$anchor' '$REAL'"
done
rm -f "$REPO_DIR/adapters/pi/docs/zz-code-examples.md" "$REPO_DIR/adapters/pi/docs/zz-real-links.md" \
  "$REPO_DIR/adapters/pi/docs/zz-late-title.md"

# ── no usable node ───────────────────────────────────────────
# A node that reports version 14, and one that cannot run. Locally that is a
# printed skip, and the gate stays clean; with CI set it is a tooling error.
mkdir -p "$TMP/old-node" "$TMP/broken-node"
printf '#!/bin/sh\necho v14.21.3\n' > "$TMP/old-node/node"
printf '#!/bin/sh\necho "node: cannot execute" >&2\nexit 126\n' > "$TMP/broken-node/node"
chmod +x "$TMP/old-node/node" "$TMP/broken-node/node"
for stub in old-node broken-node; do
  RC=0
  OUT=$(env -u CI PATH="$TMP/$stub:$PATH" bash "$GATE" --counts-only 2>&1) || RC=$?
  assert "$stub, CI unset: the site content step is a printed SKIPPED, and the gate exits 0" \
    "[[ $RC -eq 0 ]] && grep -q 'site content step SKIPPED' <<<\"\$OUT\""
  assert "  and the last line starts with 'check-doc-accuracy: clean' and names the skip" \
    "tail -n 1 <<<\"\$OUT\" | grep -qE '^check-doc-accuracy: clean.*site content step SKIPPED'"
  RC=0
  OUT=$(CI=true PATH="$TMP/$stub:$PATH" bash "$GATE" --counts-only 2>&1) || RC=$?
  assert "$stub, CI=true: exit 2, and the message names node" \
    "[[ $RC -eq 2 ]] && grep -q 'needs node' <<<\"\$OUT\""
done

# ── the link check: a slow link is a warning, a dead one fails ─
# The stub prints what lychee prints and exits as it does with the option
# that accepts timeouts, which it must have been given.
links_gate() {  # <timeouts> <errors> [marker] -> OUT, RC
  mkdir -p "$TMP/links"
  { echo '#!/bin/sh'
    echo 'case " $* " in *" --accept-timeouts "*) ;; *) exit 64 ;; esac'
    # each link in two places; with a third argument, coloured
    echo "i=0; while [ \$i -lt $1 ]; do for at in 1 2; do printf '%b https://slow.example/%s (at %s:1) | Request timed out\\n' '${3:-[TIMEOUT]}' \$i \$at; done; i=\$((i + 1)); done"
    echo "[ $2 -eq 0 ] || { echo '[404] https://gone.example/ (at 2:1) | Rejected status code: 404 Not Found'; exit 2; }"
  } > "$TMP/links/lychee"
  chmod +x "$TMP/links/lychee"
  RC=0; OUT=$(PATH="$TMP/links:$PATH" bash "$GATE" 2>&1) || RC=$?
}
links_gate 1 0
assert "one link that times out does not fail the gate" "[[ $RC -eq 0 ]]"
assert "  it is named, and the last line says that it was not checked" \
  "grep -qF '[TIMEOUT] https://slow.example/0' <<<\"\$OUT\" && tail -1 <<<\"\$OUT\" | grep -qF 'clean; 1 link(s) timed out and were NOT checked'"
links_gate 1 1
assert "a dead link beside a slow one still fails the gate" "[[ $RC -eq 1 ]] && grep -q 'DRIFT: broken links' <<<\"\$OUT\""
links_gate 5 0
assert "five timeouts are still a warning" "[[ $RC -eq 0 ]]"
links_gate 6 0
assert "six fail the gate, because the links could not be checked" \
  "[[ $RC -eq 1 ]] && grep -q 'DRIFT: 6 links timed out' <<<\"\$OUT\""
links_gate 6 0 '\033[38;5;11m[TIMEOUT]\033[0m'
assert "  in colour too" "[[ $RC -eq 1 ]] && grep -q 'DRIFT: 6 links timed out' <<<\"\$OUT\""
links_gate 0 0
assert "no timeout: no warning" "[[ $RC -eq 0 ]] && ! grep -q 'timed out' <<<\"\$OUT\""

# ── the tree is left as it was found ─────────────────────────
FINAL=$(bash "$GATE" --counts-only 2>&1) || true
assert "the gates are clean again afterwards" "grep -q 'check-doc-accuracy: clean' <<<\"\$FINAL\""

echo ""
echo "========================================="
printf "  Results: %d passed, %d failed\n" "$PASS" "$FAIL"
echo "========================================="
[[ $FAIL -gt 0 ]] && exit 1
exit 0
