#!/usr/bin/env bash
# test-routing-packet.sh — #254 (increment C of #109) T2: the immutable
# delegation packet. Content-addressed identity (id+digest travel
# together), canonical-serialization digests, byte-identical
# regeneration, point-of-use envelope/digest/provenance validation,
# build refusals, and the closed packet-reason enum.
#
# Run from the repo root: bash tests/test-routing-packet.sh

set -uo pipefail
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
# shellcheck source=/dev/null
source "$SCRIPT_DIR/test-counts.env"
LIB="$REPO_DIR/scripts/lib/routing-packet.sh"
TMP="$(mktemp -d "${TMPDIR:-/tmp}/cct-rpkt.XXXXXX")"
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
rp() { ( set +e; source "$LIB"; "$@" ); }
assert_refuse() {  # <name> <needle> <fn> <args>...
    local name="$1" needle="$2" out rc=0; shift 2
    out="$(rp "$@" 2>&1)" || rc=$?
    if [[ $rc -eq 1 && "$out" == *"$needle"* ]]; then PASS=$((PASS+1)); echo "  PASS: $name";
    else FAIL=$((FAIL+1)); echo "  FAIL: $name (rc=$rc)"; echo "$out" | sed 's/^/    /'; fi
}

# ── fixture project: a git repo with the two artifacts ───────────────
ROOT="$TMP/proj"
mkdir -p "$ROOT/specs/featx" "$ROOT/src"
cd "$ROOT"
git init -q .
cat > specs/featx/verification.yaml <<'EOF'
status: finalized
FR-7:
  statement_sha: "sha256:aaaa"
  verifiers:
    - kind: deterministic
      test: "pytest  -q tests/test_scorer.py"
    - kind: deterministic
      test: "ruff check src/scorer.py"
FR-8:
  statement_sha: "sha256:bbbb"
  verifiers:
    - kind: deterministic
      test: "make check"
EOF
cat > specs/featx/routing-tasks.yaml <<'EOF'
schema_version: 1
tasks:
  scorer-edge:
    route_class: tier2_preferred
    outcome: "Implement scorer edge cases"
    reorderable: true
    allowed_files:
      - src/scorer.py
    fr_refs:
      - FR-7
      - FR-8
    depends_on:
      - base
    forbidden_categories:
      - public_api
  solo:
    route_class: tier2_fallback
    outcome: independent bounded task
    reorderable: false
    allowed_files:
      - src/solo.py
    fr_refs:
      - FR-8
  base:
    route_class: tier1_only
    outcome: base setup
EOF
printf 'x = 1\n' > src/scorer.py
git add -A && git -c user.email=t@t -c user.name=t commit -qm init
BASE_SHA=$(git rev-parse HEAD)
printf 'base\n' > "$TMP/done.txt"

echo "== T2.1: build =="

PKT=$(rp rp_build featx scorer-edge "$ROOT/specs" "$ROOT" "$TMP/done.txt") && rc=0 || rc=$?
assert_eq "build succeeds" "0" "$rc"
assert_eq "packet lands under .cct/auto-build/<feature>/routing/" "yes" \
    "$( [[ "$PKT" == "$ROOT/.cct/auto-build/featx/routing/packet-scorer-edge-"*.json ]] && echo yes || echo no )"
assert_eq "schema_version 1" "1" "$(jq -r '.schema_version' "$PKT")"

DIG=$(jq -r '.packet_digest' "$PKT")
PID=$(jq -r '.packet_id' "$PKT")
D12="${DIG#sha256:}"; D12="${D12:0:12}"
assert_eq "packet_id is content-addressed feature:task:digest12" "featx:scorer-edge:$D12" "$PID"
assert_eq "filename embeds the digest (id and digest travel together)" "yes" \
    "$( [[ "$PKT" == *"packet-scorer-edge-$D12.json" ]] && echo yes || echo no )"
assert_eq "verifier command VERBATIM (interior double space preserved)" \
    "pytest  -q tests/test_scorer.py" "$(jq -r '.fr_refs[0].tests[0]' "$PKT")"
assert_eq "second verifier of the same FR carried" \
    "ruff check src/scorer.py" "$(jq -r '.fr_refs[0].tests[1]' "$PKT")"
assert_eq "statement_sha carried per fr_ref" "sha256:aaaa" "$(jq -r '.fr_refs[0].statement_sha' "$PKT")"
assert_eq "second fr_ref bound" "FR-8" "$(jq -r '.fr_refs[1].id' "$PKT")"
assert_eq "base_commit is HEAD" "$BASE_SHA" "$(jq -r '.base_commit' "$PKT")"
assert_eq "route_class recorded" "tier2_preferred" "$(jq -r '.route_class' "$PKT")"
assert_eq "dependencies_complete computed true" "true" "$(jq -r '.dependencies_complete' "$PKT")"
assert_eq "prior_evidence defaults to []" "[]" "$(jq -c '.prior_evidence' "$PKT")"
assert_eq "effective forbidden_categories = floor ∪ declared (all nine, sorted)" \
    '["architecture","auth","ci_verification_tooling","crypto","db_migrations","dependency_manifests","public_api","routing_artifacts","security_policy"]' \
    "$(jq -c '.forbidden_categories' "$PKT")"

# the diff artifact: recorded name exists and its BYTES hash to the
# recorded current_diff_sha256 (clean tree -> empty diff)
ART=$(jq -r '.diff_artifact' "$PKT")
assert "diff artifact exists at its recorded name" test -f "$ROOT/.cct/auto-build/featx/routing/$ART"
assert_eq "clean tree: recorded diff sha is sha256 of empty bytes" \
    "sha256:$(printf '' | shasum -a 256 | cut -d' ' -f1)" "$(jq -r '.current_diff_sha256' "$PKT")"

echo ""
echo "== T2.2: regeneration + immutable identity =="

PKT2=$(rp rp_build featx scorer-edge "$ROOT/specs" "$ROOT" "$TMP/done.txt")
assert_eq "regeneration from unchanged inputs returns the SAME path" "$PKT" "$PKT2"
assert_eq "exactly one packet file for the task" "1" \
    "$(ls "$ROOT/.cct/auto-build/featx/routing"/packet-scorer-edge-*.json | wc -l | tr -d ' ')"
cp "$PKT" "$TMP/before.json"
PKT2=$(rp rp_build featx scorer-edge "$ROOT/specs" "$ROOT" "$TMP/done.txt")
assert "regeneration is byte-identical" cmp -s "$TMP/before.json" "$PKT2"

# a dirty worktree changes the diff -> new digest, new id, old packet
# untouched and still valid
printf 'x = 2\n' > src/scorer.py
PKT3=$(rp rp_build featx scorer-edge "$ROOT/specs" "$ROOT" "$TMP/done.txt")
assert_eq "changed input (worktree diff) -> NEW packet id/file" "yes" \
    "$( [[ "$PKT3" != "$PKT" ]] && echo yes || echo no )"
assert "old packet is untouched and still validates" rp rp_validate "$PKT"
D3=$(jq -r '.current_diff_sha256' "$PKT3"); A3=$(jq -r '.diff_artifact' "$PKT3")
assert_eq "dirty tree: patch artifact bytes hash to the recorded diff sha (same single capture)" \
    "$D3" "sha256:$(shasum -a 256 "$ROOT/.cct/auto-build/featx/routing/$A3" | cut -d' ' -f1)"
git checkout -q -- src/scorer.py

# id-reuse: an in-place edit that keeps id+digest fields is refused,
# never overwritten
jq '.outcome = "sneaky"' "$PKT" > "$PKT.t" && mv "$PKT.t" "$PKT"
assert_refuse "packet_id reuse with different content refused (tamper evidence)" \
    "packet_id_reuse" rp_build featx scorer-edge "$ROOT/specs" "$ROOT" "$TMP/done.txt"
rm -f "$PKT"
PKT=$(rp rp_build featx scorer-edge "$ROOT/specs" "$ROOT" "$TMP/done.txt")

echo ""
echo "== T2.2b: a worktree with uncommitted changes: the recorded diff is the capture's bytes =="

# build_dirty [VAR=value ...] — the packet of task solo in $DROOT
DROOT="$TMP/dirty"
build_dirty() { ( set +e; [[ $# -eq 0 ]] || export "$@"; source "$LIB"; rp_build featx solo "$DROOT/specs" "$DROOT" - ); }
recorded() { echo "$(dirname "$1")/$(jq -r '.diff_artifact' "$1")"; }  # <packet> -> its recorded diff
file_sha() { shasum -a 256 < "$1" | cut -d' ' -f1; }
# round_trip <root> <packet> — the recorded diff applied to the base commit, in
# an index of the test's own: "same" when every tracked path then has the
# bytes and the mode the worktree has, else the first difference
round_trip() {
    local root="$1" pkt="$2" own rec path mode want
    own=$(mktemp -d "$TMP/own.XXXXXX"); mkdir "$own/wt"
    (
        export GIT_CONFIG_GLOBAL=/dev/null GIT_DIR="$own/git" GIT_WORK_TREE="$own/wt"
        git init -q "$own/wt" && echo "$root/.git/objects" > "$own/git/objects/info/alternates"
        cd "$own/wt" && git read-tree "$(jq -r '.base_commit' "$pkt")" || { echo "no index"; exit 0; }
        git apply --cached --whitespace=nowarn "$(recorded "$pkt")" 2>/dev/null || { echo "does not apply"; exit 0; }
        git ls-files -s -z > "$own/index"
        : > "$own/have"
        while IFS= read -r -d '' rec; do
            path="${rec#*$'\t'}"; mode="${rec%% *}"
            [[ "$mode" != 160000 ]] || continue
            printf '%s\0' "$path" >> "$own/have"
            rec="${rec#* }"
            git cat-file blob "${rec%% *}" > "$own/blob"
            cmp -s "$own/blob" "$root/$path" || { echo "'$path' differs"; exit 0; }
            want=100644; [[ ! -x "$root/$path" ]] || want=100755
            [[ "$mode" == "$want" ]] || { echo "'$path' has mode $mode, not $want"; exit 0; }
        done < "$own/index"
        env -u GIT_DIR -u GIT_WORK_TREE git -C "$root" ls-files -s -z > "$own/tracked"
        : > "$own/want"
        while IFS= read -r -d '' rec; do
            path="${rec#*$'\t'}"
            [[ "$rec" != "160000 "* && -e "$root/$path" ]] && printf '%s\0' "$path" >> "$own/want"
        done < "$own/tracked"
        cmp -s "$own/have" "$own/want" || { echo "other paths than the worktree's"; exit 0; }
        echo same
    )
}

mkdir -p "$DROOT"; cp -R "$ROOT/specs" "$ROOT/src" "$DROOT/"
( cd "$DROOT" && git init -q . && printf '*.py diff=person\n' > .gitattributes \
  && i=0 && while [ $i -lt 40 ]; do i=$((i + 1)); echo "line $i"; done > src/long.py \
  && printf 'a\0b\1\2\n\n' > src/bin.dat && echo gone > src/gone.txt && echo "#!/bin/sh" > src/run.sh \
  && cp src/long.py "src/café note.py" \
  && git add -A && git -c user.email=t@t -c user.name=t commit -qm init ) >/dev/null 2>&1

# one appended line: today's capture dropped the diff's last newline
CLEANPKT=$(build_dirty)
echo "one more" >> "$DROOT/src/long.py"
ONEPKT=$(build_dirty)
assert_eq "one line: the recorded diff ends with a newline" "0a" \
    "$(tail -c 1 "$(recorded "$ONEPKT")" | od -An -tx1 | tr -d ' ')"
assert_eq "one line: its bytes hash to current_diff_sha256" "$(jq -r '.current_diff_sha256' "$ONEPKT")" \
    "sha256:$(file_sha "$(recorded "$ONEPKT")")"
git clone -q "$DROOT" "$TMP/baseclone" 2>/dev/null
assert "one line: git apply --check takes it in a checkout of the base commit" \
    git -C "$TMP/baseclone" apply --check "$(recorded "$ONEPKT")"
cp "$ONEPKT" "$TMP/one-before.json"
assert_eq "one line: a second build returns the same packet" "$ONEPKT" "$(build_dirty)"
assert "one line: ...and leaves it byte-identical" cmp -s "$TMP/one-before.json" "$ONEPKT"
assert_eq "one line: another packet than the clean worktree's" "yes" "$([[ -n "$CLEANPKT" && "$ONEPKT" != "$CLEANPKT" ]] && echo yes || echo no)"

# the recorded diff is checked by its bytes, final newlines included
REC="$(recorded "$ONEPKT")"; cp "$REC" "$TMP/rec.orig"
echo >> "$REC"
assert_refuse "a recorded diff with one newline appended is refused" "packet_digest_mismatch" rp_artifact_check "$ONEPKT"
head -c $(( $(wc -c < "$TMP/rec.orig") - 1 )) "$TMP/rec.orig" > "$REC"
assert_refuse "a recorded diff without its last newline is refused" "packet_digest_mismatch" rp_artifact_check "$ONEPKT"
# as an earlier version made it: the diff without its last newline, and the hash of those bytes
cp "$REC" "$TMP/old.patch"; cp "$TMP/rec.orig" "$REC"
jq --arg s "sha256:$(file_sha "$TMP/old.patch")" '.current_diff_sha256 = $s' "$ONEPKT" > "$TMP/old.json"
OLDDIG=$(rp rp_digest_of_file "$TMP/old.json"); mkdir -p "$TMP/oldpkt"; OLDPKT="$TMP/oldpkt/packet-solo-${OLDDIG:0:12}.json"
OLDART=$(rp rp_derived_artifact solo "$OLDDIG"); cp "$TMP/old.patch" "$TMP/oldpkt/$OLDART"
jq --arg d "sha256:$OLDDIG" --arg id "featx:solo:${OLDDIG:0:12}" --arg a "$OLDART" \
    '.packet_digest = $d | .packet_id = $id | .diff_artifact = $a' "$TMP/old.json" > "$OLDPKT"
assert "a packet as an earlier version made it still validates" rp rp_validate "$OLDPKT"
assert "...and so does its recorded diff" rp rp_artifact_check "$OLDPKT"

# every kind of uncommitted change, and an untracked file
( cd "$DROOT" && printf 'x\0y\2\1z\n\n' > src/bin.dat && rm src/gone.txt && printf 'staged, no newline' > src/staged.txt \
  && git add src/staged.txt && echo intended > src/intent.txt && git add -N src/intent.txt && chmod +x src/run.sh \
  && awk 'NR == 20 { print "changed"; next } { print }' src/long.py > "src/café note.py" && echo secret > src/untracked.txt ) >/dev/null 2>&1
ALLPKT=$(build_dirty)
assert_eq "every kind of change: the recorded diff gives every tracked path its bytes and its mode" "same" "$(round_trip "$DROOT" "$ALLPKT")"
assert_eq "every kind of change: the untracked file is not in it" "0" "$(grep -c -e untracked.txt -e secret "$(recorded "$ALLPKT")")"

# the person's configuration and environment neither break it nor run a program
for prog in extdiff textconv drvcmd envdiff; do
    printf '#!/bin/sh\necho %s >> "%s"\necho converted\n' "$prog" "$TMP/ran" > "$TMP/$prog.sh"; chmod +x "$TMP/$prog.sh"
done
cat > "$TMP/hostile.cfg" <<HEOF
[color]
	ui = always
	diff = always
[core]
	quotePath = false
[diff]
	noprefix = true
	mnemonicPrefix = true
	srcPrefix = x/
	dstPrefix = y/
	context = 0
	interHunkContext = 5
	renames = copies
	relative = true
	submodule = log
	algorithm = histogram
	suppressBlankEmpty = true
	external = $TMP/extdiff.sh
[diff "person"]
	textconv = $TMP/textconv.sh
	command = $TMP/drvcmd.sh
HEOF
rm -f "$(recorded "$ALLPKT")" "$ALLPKT"
HOSTPKT=$(build_dirty GIT_CONFIG_GLOBAL="$TMP/hostile.cfg" GIT_EXTERNAL_DIFF="$TMP/envdiff.sh" GIT_DIFF_OPTS=-u0)
assert_eq "a person's configuration: the recorded diff gives the same content" "same" "$(round_trip "$DROOT" "$HOSTPKT")"
assert_eq "a person's configuration: no program it names ran" "none" "$(cat "$TMP/ran" 2>/dev/null || echo none)"

# changes that cannot be read refuse the build: never the packet of a clean worktree
mkdir -p "$TMP/nodiff"
cat > "$TMP/nodiff/git" <<NEOF
#!/bin/sh
for a in "\$@"; do [ "\$a" != diff ] || exit 128; done
exec "$(command -v git)" "\$@"
NEOF
chmod +x "$TMP/nodiff/git"
echo "another line" >> "$DROOT/src/long.py"
rm -f "$(recorded "$CLEANPKT")" "$CLEANPKT"
ls "$(dirname "$ONEPKT")" > "$TMP/ls.before"
assert_eq "a capture that fails: refused by name, saying what could not be read" "yes yes" \
    "$(OUT=$(build_dirty PATH="$TMP/nodiff:$PATH"); [[ $? -eq 1 && "$OUT" == "packet_artifact_invalid: "* ]] && printf 'yes ' || printf 'no '; [[ "$OUT" == *"uncommitted changes"*"could not be read"* ]] && echo yes || echo no)"
assert_eq "a capture that fails: no packet and no recorded diff are written" "" \
    "$(ls "$(dirname "$ONEPKT")" | comm -13 "$TMP/ls.before" -)"

# a submodule: neither a moved pointer nor an edit inside it travels
( git init -q "$TMP/subsrc" && cd "$TMP/subsrc" && echo s > inside.txt && git add -A && git -c user.email=t@t -c user.name=t commit -qm s
  cd "$DROOT" && git add -A && git -c protocol.file.allow=always submodule add -q "$TMP/subsrc" vendored \
  && git -c user.email=t@t -c user.name=t commit -qm sub \
  && cd vendored && echo t > inside2.txt && git add -A && git -c user.email=t@t -c user.name=t commit -qm moved && echo edit >> inside.txt \
  && cd .. && echo "beside the submodule" >> src/long.py ) >/dev/null 2>&1
SUBPKT=$(build_dirty)
assert_eq "submodule: (setup) git sees the moved pointer" "1" "$(git -C "$DROOT" diff --raw HEAD -- vendored | wc -l | tr -d ' ')"
assert_eq "submodule: the recorded diff names no path of it" "diff --git a/src/long.py b/src/long.py" "$(grep '^diff --git' "$(recorded "$SUBPKT")")"

echo ""
echo "== T2.3: build refusals =="

assert_refuse "incomplete dependency refused by name" \
    "packet_dependencies_incomplete: task 'scorer-edge' depends on incomplete task(s): base" \
    rp_build featx scorer-edge "$ROOT/specs" "$ROOT" -
SOLO=$(rp rp_build featx solo "$ROOT/specs" "$ROOT" -) && rc=0 || rc=$?
assert_eq "task without depends_on builds with no completed list" "0" "$rc"
assert_refuse "tier1_only task never becomes a packet" \
    "packet_route_class_ineligible: task 'base' has route class 'tier1_only'" \
    rp_build featx base "$ROOT/specs" "$ROOT" -
assert_refuse "undeclared task resolves tier1_only — no packet" \
    "packet_route_class_ineligible: task 'ghost' is not declared" \
    rp_build featx ghost "$ROOT/specs" "$ROOT" -
assert_refuse "missing routing-tasks.yaml refused (nothing is delegable)" \
    "packet_artifact_invalid" rp_build nosuch task "$ROOT/specs" "$ROOT" -

# the floor re-check at build (SC-C2, build half): a violation
# introduced AFTER admission would have passed is refused at build
cp specs/featx/routing-tasks.yaml "$TMP/tasks.orig"
python3 - "$ROOT/specs/featx/routing-tasks.yaml" <<'PYEOF'
import sys
p = sys.argv[1]
s = open(p).read()
s = s.replace("      - src/scorer.py\n", "      - src/scorer.py\n      - package.json\n", 1)
open(p, "w").write(s)
PYEOF
assert_refuse "post-admission floor violation refused at packet build" \
    "floor category 'dependency_manifests'" \
    rp_build featx scorer-edge "$ROOT/specs" "$ROOT" "$TMP/done.txt"
cp "$TMP/tasks.orig" specs/featx/routing-tasks.yaml
assert_refuse "grammar-invalid artifact refused at build" \
    "packet_artifact_invalid" \
    bash -c "printf '    bogus: x\n' >> '$ROOT/specs/featx/routing-tasks.yaml'; source '$LIB'; rp_build featx scorer-edge '$ROOT/specs' '$ROOT' '$TMP/done.txt'"
cp "$TMP/tasks.orig" specs/featx/routing-tasks.yaml

echo ""
echo "== T2.4: point-of-use envelope + digest validation =="

PKT=$(rp rp_build featx scorer-edge "$ROOT/specs" "$ROOT" "$TMP/done.txt")
assert "built packet validates (steps 1-2)" rp rp_validate "$PKT"

printf 'not json' > "$TMP/bad.json"
assert_refuse "non-JSON refused" "packet_envelope_invalid" rp_validate "$TMP/bad.json"
assert_refuse "unreadable path refused" "packet_envelope_invalid" rp_validate "$TMP/nope.json"
jq '.schema_version = 2' "$PKT" > "$TMP/v2.json"
assert_refuse "unknown schema_version refused" "schema_version must be 1" rp_validate "$TMP/v2.json"
jq '. + {surprise: true}' "$PKT" > "$TMP/extra.json"
assert_refuse "unknown key refused by name (closed envelope)" "unknown key 'surprise'" rp_validate "$TMP/extra.json"
jq 'del(.base_commit)' "$PKT" > "$TMP/missing.json"
assert_refuse "missing key refused by name" "missing key 'base_commit'" rp_validate "$TMP/missing.json"
jq '.fr_refs[0] += {note: "x"}' "$PKT" > "$TMP/frextra.json"
assert_refuse "fr_refs element key set is closed" "non-closed key set" rp_validate "$TMP/frextra.json"
jq '.dependencies_complete = false' "$PKT" > "$TMP/depsf.json"
assert_refuse "dependencies_complete=false never validates" "must be true in a built packet" rp_validate "$TMP/depsf.json"

# digest coverage: ANY covered field change flips verification
jq '.outcome = "edited"' "$PKT" > "$TMP/tamper1.json"
assert_refuse "tampered outcome -> digest mismatch" "packet_digest_mismatch" rp_validate "$TMP/tamper1.json"
jq '.allowed_files += ["src/extra.py"]' "$PKT" > "$TMP/tamper2.json"
assert_refuse "tampered allowlist -> digest mismatch" "packet_digest_mismatch" rp_validate "$TMP/tamper2.json"
jq '.base_commit = "0000000000000000000000000000000000000000"' "$PKT" > "$TMP/tamper3.json"
assert_refuse "tampered base commit -> digest mismatch" "packet_digest_mismatch" rp_validate "$TMP/tamper3.json"

# canonical serialization: semantically identical bytes-in-different-
# shape STILL verify (the digest is over jq -S -c canonical form)
jq 'to_entries | reverse | from_entries' "$PKT" > "$TMP/reordered.json"
assert "semantically identical re-serialization still validates (canonical digest)" \
    rp rp_validate "$TMP/reordered.json"
assert_eq "reordered file is byte-different (the case is real)" "yes" \
    "$(cmp -s "$PKT" "$TMP/reordered.json" && echo no || echo yes)"

# id/digest binding: an id not bound to the digest refuses
jq '.packet_id = "featx:scorer-edge:000000000000"' "$TMP/reordered.json" > "$TMP/unbound.json"
assert_refuse "packet_id unbound from digest refused" "id and digest travel together" rp_validate "$TMP/unbound.json"

# ── ONE-PASS identity (no fixed point): canonicalizing the FINAL
# semantic envelope yields exactly the recorded digest, and every
# derived field (id, diff_artifact locator) binds to that one digest.
IND=$(jq -S -c 'del(.packet_digest, .packet_id, .diff_artifact)' "$PKT" | tr -d '\n' | shasum -a 256 | cut -d' ' -f1)
assert_eq "one recomputation of the final semantic envelope IS packet_digest" \
    "sha256:$IND" "$(jq -r '.packet_digest' "$PKT")"
assert_eq "packet_id derives from that same digest" \
    "featx:scorer-edge:${IND:0:12}" "$(jq -r '.packet_id' "$PKT")"
assert_eq "diff_artifact derives from that same digest" \
    "packet-scorer-edge-${IND:0:12}.patch" "$(jq -r '.diff_artifact' "$PKT")"

# a retargeted locator refuses even though the locator is outside the
# digest — it is independently re-derived and compared
jq '.diff_artifact = "packet-scorer-edge-000000000000.patch"' "$PKT" > "$TMP/retarget.json"
assert_refuse "retargeted diff_artifact refused (locators derived, never chosen)" \
    "not the canonical derived locator" rp_validate "$TMP/retarget.json"

# ── artifact BYTES verification (rp_artifact_check)
assert "artifact bytes verify against the recorded diff hash" rp rp_artifact_check "$PKT"
PDIR="$ROOT/.cct/auto-build/featx/routing"
PART=$(jq -r '.diff_artifact' "$PKT")
cp "$PDIR/$PART" "$TMP/patch.orig"
printf 'sneaky hunk\n' >> "$PDIR/$PART"
assert_refuse "tampered patch bytes refused" "altered after capture" rp_artifact_check "$PKT"
rm -f "$PDIR/$PART"
assert_refuse "missing patch artifact refused" "missing beside the packet" rp_artifact_check "$PKT"
cp "$TMP/patch.orig" "$PDIR/$PART"
assert "artifact check passes again after restoration" rp rp_artifact_check "$PKT"

echo ""
echo "== T2.5: point-of-use provenance (step 4) =="

assert "unchanged artifacts pass provenance" rp rp_provenance_check "$PKT" "$ROOT/specs"
printf '\n# drift\n' >> specs/featx/routing-tasks.yaml
assert_refuse "routing-tasks.yaml drift refused (never a silent rebuild)" \
    "packet_provenance_drift: routing-tasks.yaml has changed" rp_provenance_check "$PKT" "$ROOT/specs"
cp "$TMP/tasks.orig" specs/featx/routing-tasks.yaml
printf '\n# drift\n' >> specs/featx/verification.yaml
assert_refuse "verification.yaml drift refused" \
    "packet_provenance_drift: verification.yaml has changed" rp_provenance_check "$PKT" "$ROOT/specs"
git checkout -q -- specs/featx/verification.yaml
mv specs/featx/routing-tasks.yaml "$TMP/hidden.yaml"
assert_refuse "vanished source artifact refused" \
    "packet_provenance_drift: routing-tasks.yaml for 'featx' is gone" rp_provenance_check "$PKT" "$ROOT/specs"
mv "$TMP/hidden.yaml" specs/featx/routing-tasks.yaml
assert "provenance passes again after restoration" rp rp_provenance_check "$PKT" "$ROOT/specs"

echo ""
echo "== T2.7: the constrained verifier-command grammar (T4 review) =="

# gcase <verifier-command> — a fresh feature whose single FR carries
# the command; build either refuses (grammar) or succeeds
mkdir -p "$ROOT/specs/featg"
gcase() {
    cat > "$ROOT/specs/featg/verification.yaml" <<GEOF
status: finalized
FR-1:
  statement_sha: "sha256:gggg"
  verifiers:
    - kind: deterministic
      test: "$1"
GEOF
    cat > "$ROOT/specs/featg/routing-tasks.yaml" <<'GEOF'
schema_version: 1
tasks:
  gtask:
    route_class: tier2_preferred
    outcome: grammar probe
    reorderable: true
    allowed_files:
      - src/g.py
    fr_refs:
      - FR-1
GEOF
}
gcase 'env MODE=ci bash checks/v1.sh'
assert_refuse "grammar: env prefix refused at build (executable position ambiguous)" \
    "starts with wrapper 'env'" rp_build featg gtask "$ROOT/specs" "$ROOT" -
gcase 'timeout 30 ./verify.sh'
assert_refuse "grammar: timeout wrapper refused at build" \
    "starts with wrapper 'timeout'" rp_build featg gtask "$ROOT/specs" "$ROOT" -
gcase 'python -u scripts/verify.py'
assert_refuse "grammar: interpreter flag refused (script position ambiguous)" \
    "must be followed directly by its script" rp_build featg gtask "$ROOT/specs" "$ROOT" -
gcase 'pytest -q | tee out.log'
assert_refuse "grammar: pipeline refused (a verifier is one command)" \
    "shell metacharacters" rp_build featg gtask "$ROOT/specs" "$ROOT" -
gcase 'MODE=ci ./verify.sh'
assert_refuse "grammar: assignment prefix refused" \
    "environment assignment" rp_build featg gtask "$ROOT/specs" "$ROOT" -
gcase 'bash checks/v1.sh'
assert "grammar: interpreter + script accepted" rp rp_build featg gtask "$ROOT/specs" "$ROOT" -
gcase './verify.sh --strict'
assert "grammar: direct script path accepted" rp rp_build featg gtask "$ROOT/specs" "$ROOT" -
gcase 'grep -q MAGIC src/g.py'
assert "grammar: bare PATH tool accepted" rp rp_build featg gtask "$ROOT/specs" "$ROOT" -

# shell-equivalent spellings: the grammar reasons about the word the
# shell would see, not raw whitespace tokens
gcase '\"env\" MODE=ci bash checks/v1.sh'
assert_refuse "grammar: double-quoted wrapper spelling refused at build" \
    "must be unquoted and unescaped" rp_build featg gtask "$ROOT/specs" "$ROOT" -
gcase "'env' MODE=ci bash checks/v1.sh"
assert_refuse "grammar: single-quoted wrapper spelling refused at build" \
    "must be unquoted and unescaped" rp_build featg gtask "$ROOT/specs" "$ROOT" -
gcase 'bash \"checks/v1.sh\"'
assert_refuse "grammar: quoted script word refused (protected token must equal the executed path)" \
    "unquoted project-relative path" rp_build featg gtask "$ROOT/specs" "$ROOT" -
gcase 'en\\v MODE=ci'
assert_refuse "grammar: escaped command word refused" \
    "must be unquoted and unescaped" rp_build featg gtask "$ROOT/specs" "$ROOT" -
# a literal newline cannot ride the line-based verification.yaml, but
# the grammar chokepoint itself must refuse it (the point-of-use
# recheck guards handcrafted packets; end-to-end in the delegation suite)
assert_refuse_direct() {  # <name> <needle> <cmd>
    local name="$1" needle="$2" cmd="$3" out rc=0
    out="$( set +e; source "$LIB"; rp_verifier_grammar_check "$cmd" )" || rc=$?
    if [[ $rc -eq 1 && "$out" == *"$needle"* ]]; then PASS=$((PASS+1)); echo "  PASS: $name";
    else FAIL=$((FAIL+1)); echo "  FAIL: $name (rc=$rc: $out)"; fi
}
assert_refuse_direct "grammar: embedded newline refused (two commands are not one verifier)" \
    "a verifier is ONE command" $'false\ntrue'
assert_refuse_direct "grammar: embedded carriage return refused" \
    "a verifier is ONE command" $'false\rtrue'

# the PRE-DECODE transport boundary: bytes bash variables cannot carry
# must be refused while still JSON (NUL collapses "tr ue" into
# "true" during decode — recorded bytes would differ from executed)
assert_transport() {  # <name> <expect: ok|refuse> <json-element>
    local name="$1" want="$2" elem="$3" out rc=0
    out="$( set +e; source "$LIB"; rp_verifier_transport_check "$elem" )" || rc=$?
    if [[ "$want" == "refuse" && $rc -eq 1 && "$out" == *"cannot represent"* ]]; then
        PASS=$((PASS+1)); echo "  PASS: $name"
    elif [[ "$want" == "ok" && $rc -eq 0 ]]; then
        PASS=$((PASS+1)); echo "  PASS: $name"
    else
        FAIL=$((FAIL+1)); echo "  FAIL: $name (rc=$rc: $out)"
    fi
}
assert_transport "transport: NUL-bearing element refused pre-decode" refuse '"tr\u0000ue"'
assert_transport "transport: other C0 control refused pre-decode" refuse '"a\u0001b"'
assert_transport "transport: tab is ordinary word whitespace (accepted)" ok '"grep\t-q X f"'
assert_transport_lf() {  # <name> <json-element> — expects the ONE-command diagnostic
    local name="$1" elem="$2" out rc=0
    out="$( set +e; source "$LIB"; rp_verifier_transport_check "$elem" )" || rc=$?
    if [[ $rc -eq 1 && "$out" == *"a verifier is ONE command"* ]]; then
        PASS=$((PASS+1)); echo "  PASS: $name"
    else
        FAIL=$((FAIL+1)); echo "  FAIL: $name (rc=$rc: $out)"
    fi
}
assert_transport_lf "transport: TRAILING LF refused pre-decode (command substitution would strip it)" '"true\n"'
assert_transport_lf "transport: trailing CR refused pre-decode (symmetry)" '"true\r"'
assert_transport_lf "transport: embedded LF refused pre-decode too" '"false\ntrue"'

# THE single protected-script derivation (build and executor share it)
assert_eq "derivation: interpreter form protects the script" \
    "checks/v1.sh" "$(rp rp_verifier_script 'bash checks/v1.sh')"
assert_eq "derivation: direct path form protects the path" \
    "./verify.sh" "$(rp rp_verifier_script './verify.sh --strict')"
assert_eq "derivation: bare tool protects nothing (checked targets stay workable)" \
    "" "$(rp rp_verifier_script 'grep -q MAGIC src/g.py')"

echo ""
echo "== T2.8: only kind 'deterministic' becomes a packet command =="

# The schema's three kinds (shared/schemas/verification.schema.json):
# `deterministic` carries an executable `test:`, while
# runtime_conformance and visual carry a judged `criterion:`. A packet's
# tests[] is EXECUTED by the driver, so it must carry the first kind and
# only the first kind — matching any other kind name would either strip
# every real verifier (a packet verified without running anything) or
# hand the executor a criterion sentence to run as a command.
mkdir -p "$ROOT/specs/featk"
cat > "$ROOT/specs/featk/verification.yaml" <<'KEOF'
status: finalized
FR-1:
  statement_sha: "sha256:kkkk"
  verifiers:
    - kind: deterministic
      test: "bash checks/k1.sh"
    - kind: runtime_conformance
      criterion: "the endpoint responds 200 under load"
    - kind: visual
      criterion: "the panel matches DESIGN.md"
KEOF
cat > "$ROOT/specs/featk/routing-tasks.yaml" <<'KEOF'
schema_version: 1
tasks:
  ktask:
    route_class: tier2_preferred
    outcome: mixed-kind probe
    reorderable: true
    allowed_files:
      - src/k.py
    fr_refs:
      - FR-1
KEOF
KPKT=$(rp rp_build featk ktask "$ROOT/specs" "$ROOT" -)
assert_eq "the schema's deterministic kind IS carried (packets are not empty for real artifacts)" \
    "bash checks/k1.sh" "$(jq -r '.fr_refs[0].tests[0] // "MISSING"' "$KPKT" 2>/dev/null)"
assert_eq "exactly one command for an FR with one deterministic + two judged verifiers" \
    "1" "$(jq -r '.fr_refs[0].tests | length' "$KPKT" 2>/dev/null)"
assert_eq "no judged criterion anywhere in the packet (a criterion is never a command)" \
    "no" "$(grep -q "responds 200 under load\|matches DESIGN.md" "$KPKT" && echo yes || echo no)"

echo ""
echo "== T2.6: the closed packet-reason enum =="

for r in packet_envelope_invalid packet_digest_mismatch packet_provenance_drift \
         packet_id_reuse packet_artifact_invalid packet_route_class_ineligible \
         packet_dependencies_incomplete packet_scope_violation \
         packet_thrash_repeated_failure packet_thrash_rewrite \
         packet_thrash_no_reduction packet_budget_exceeded \
         packet_verifiers_unsatisfied \
         reconcile_not_independent reconcile_independence_unevaluable \
         reconcile_verdict_missing; do
    assert "enum member valid: $r" rp rp_reason_valid "$r"
done
assert "unknown reason refused" bash -c "source '$LIB'; ! rp_reason_valid packet_novel_reason"
assert "prefix junk refused (no dynamic assembly)" bash -c "source '$LIB'; ! rp_reason_valid packet_"
assert_eq "enum is exactly sixteen members (the three reconcile_* dispositions arrived with T5)" "16" \
    "$(bash -c "source '$LIB'; printf '%s\n' \$RP_PACKET_REASONS | wc -l | tr -d ' '")"

echo ""
echo "========================================="
echo "  routing-packet tests: $PASS passed, $FAIL failed"
echo "========================================="

if [[ "$PASS" -ne "${TEST_ROUTING_PACKET_EXPECTED_PASS:-0}" ]]; then
    echo "  FAIL: assertion-count drift (expected ${TEST_ROUTING_PACKET_EXPECTED_PASS:-0}, got $PASS)"
    FAIL=$((FAIL+1))
fi
[[ $FAIL -eq 0 ]]
