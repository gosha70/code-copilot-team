#!/usr/bin/env bash

# test-harness-probe.sh — scripts/harness-probe.sh, the probe of the
# one-candidate harness refinement pilot (#550).
#
# The probe builds the Claude Code plugin from a base commit and from a
# candidate commit in a temporary directory, runs `claude plugin eval` on
# both, and writes a record and a report under .cct/harness-refinement/.
# These assertions drive it against throwaway repositories with a stand-in
# evaluation program (CCT_PROBE_CLAUDE_BIN). No model is called: a `claude`
# first on PATH records any call and fails, and the suite asserts it was
# never called.
#
# The result files the stand-in hands back are written by hand. They follow
# the result document as the tool's public guide describes it (the page
# "Test plugins with evals" on code.claude.com, read on 2026-12-24) and no
# recorded run: no result file of a real `claude plugin eval` exists in
# this repository.
#
# Run from the repo root:
#   bash tests/test-harness-probe.sh

set -uo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
PROBE="$REPO_DIR/scripts/harness-probe.sh"
COUNTS_FILE="$SCRIPT_DIR/test-counts.env"
# shellcheck source=/dev/null
source "$COUNTS_FILE"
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

assert_contains() {
  local name="$1" haystack="$2" needle="$3"
  if [[ "$haystack" == *"$needle"* ]]; then
    echo "  PASS: $name"; PASS=$((PASS + 1))
  else
    echo "  FAIL: $name (missing '$needle')"; FAIL=$((FAIL + 1))
  fi
}

assert_not_contains() {
  local name="$1" haystack="$2" needle="$3"
  if [[ "$haystack" != *"$needle"* ]]; then
    echo "  PASS: $name"; PASS=$((PASS + 1))
  else
    echo "  FAIL: $name (found '$needle')"; FAIL=$((FAIL + 1))
  fi
}

T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
mkdir -p "$T/bin" "$T/home" "$T/standin"

# A `claude` first on PATH that records the call and fails: the real CLI
# must never be reached.
cat > "$T/bin/claude" <<EOF
#!/bin/sh
echo "\$*" >> "$T/real-claude.log"
exit 97
EOF
chmod +x "$T/bin/claude"
export PATH="$T/bin:$PATH"
export HOME="$T/home"
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.com GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@example.com
unset CCT_PROBE_CLAUDE_BIN

# The stand-in evaluation program. Per side it reads <side>.json (the result
# to hand back), <side>.rc (its exit code) and <side>.mode ("none": write no
# result; "wait": write it, then wait for the file `go`). It logs one line per call and keeps a copy of the plugin it was
# given under snap/<side>.
STANDIN="$T/standin/eval"
export STANDIN_DIR="$T/standin"
cat > "$STANDIN" <<'EOF'
#!/usr/bin/env bash
set -u
D="$STANDIN_DIR"
json="" report="" budget="" prev=""
for a in "$@"; do
  case "$prev" in
    --json) json="$a" ;;
    --report) report="$a" ;;
    --max-cost-usd) budget="$a" ;;
  esac
  prev="$a"
done
plugin="$3"
side=$(basename "$(dirname "$plugin")")
evals=no
[ -d "$plugin/evals" ] && evals=yes
printf '%s\t%s\t%s\t%s\t%s\n' "$side" "$PWD" "$plugin" "$budget" "$evals" >> "$D/calls.log"
printf '%s\n' "$*" >> "$D/args.log"
mkdir -p "$D/snap"
rm -rf "$D/snap/$side"
cp -R "$plugin" "$D/snap/$side"
mode=$(cat "$D/$side.mode" 2>/dev/null || echo write)
if [ "$mode" != none ] && [ -f "$D/$side.json" ]; then
  cp "$D/$side.json" "$json"
  printf '<html>%s</html>\n' "$side" > "$report"
fi
if [ "$mode" = wait ]; then
  i=0
  while [ ! -e "$D/go" ] && [ "$i" -lt 100 ]; do sleep 0.1; i=$((i + 1)); done
fi
exit "$(cat "$D/$side.rc" 2>/dev/null || echo 0)"
EOF
chmod +x "$STANDIN"

standin_reset() {
  rm -rf "$STANDIN_DIR/snap"
  rm -f "$STANDIN_DIR"/calls.log "$STANDIN_DIR"/args.log "$STANDIN_DIR"/*.json "$STANDIN_DIR"/*.rc "$STANDIN_DIR"/*.mode "$STANDIN_DIR/go"
}
calls() { if [[ -f "$STANDIN_DIR/calls.log" ]]; then awk 'END { print NR }' "$STANDIN_DIR/calls.log"; else echo 0; fi; }
call_field() { sed -n "${1}p" "$STANDIN_DIR/calls.log" | cut -f"$2"; }

# mk_result <cost or null> <partial> <name:score:counted:errored>... — a result
# document in the documented shape.
mk_result() {
  local cost="$1" partial="$2"; shift 2
  jq -n --argjson cost "$cost" --argjson partial "$partial" '{
    schemaVersion: 1,
    partial: $partial,
    partialReason: (if $partial then "interrupted" else null end),
    costUsd: $cost,
    claudeVersion: "0.0.0-stand-in",
    cases: [$ARGS.positional[] | split(":") | {
      name: .[0],
      aggregates: {score: (.[1] | tonumber)},
      arms: {with: ([range(.[2] | tonumber) | {error: null}] + [range(.[3] | tonumber) | {error: "timeout"}])}
    }]
  } | if $cost == null then del(.costUsd) else . end' --args "$@"
}
set_result() { mk_result "${@:2}" > "$STANDIN_DIR/$1.json"; }
set_rc() { echo "$2" > "$STANDIN_DIR/$1.rc"; }

lines() {
  # lines <file> <prefix> <n> — n numbered lines.
  local i
  for ((i = 1; i <= $3; i++)); do printf '%s line %d\n' "$2" "$i"; done > "$1"
}

make_repo() {
  # make_repo <dir> [nondeterministic] — a fixture repository on master.
  local dir="$1" mode="${2:-}"
  mkdir -p "$dir"
  git -C "$dir" init -q
  git -C "$dir" symbolic-ref HEAD refs/heads/master
  (
    cd "$dir"
    printf '/.cct/\n' > .gitignore
    mkdir -p shared/skills/alpha shared/skills/beta shared/skills/safety adapters/claude-code/hooks .github/workflows scripts
    lines shared/skills/alpha/SKILL.md alpha 10
    lines shared/skills/beta/SKILL.md beta 10
    lines shared/skills/safety/SKILL.md safety 10
    printf 'notes\n' > shared/skills/alpha/notes.md
    printf '#!/bin/sh\nexit 0\n' > adapters/claude-code/hooks/guard.sh
    printf 'name: ci\n' > .github/workflows/ci.yml
    cp "$PROBE" scripts/harness-probe.sh
    cat > scripts/generate.sh <<'GEN'
#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
out=adapters/claude-code/plugin
rm -rf "$out"
mkdir -p "$out/.claude-plugin" "$out/skills"
printf '{"name": "fixture"}\n' > "$out/.claude-plugin/plugin.json"
for d in shared/skills/*/; do
  n=$(basename "$d")
  mkdir -p "$out/skills/$n"
  cp "$d/SKILL.md" "$out/skills/$n/SKILL.md"
done
GEN
    if [[ "$mode" == nondeterministic ]]; then
      printf 'echo "$$-$RANDOM" > "$out/build-id.txt"\n' >> scripts/generate.sh
    fi
    git add -A
    git commit -q -m root
  )
}

# candidate <repo> <branch> <shell commands> — a commit on a new branch off master.
candidate() {
  local repo="$1" branch="$2" cmds="$3"
  (
    cd "$repo"
    git checkout -q -b "$branch" master
    eval "$cmds"
    git add -A
    git commit -q --allow-empty -m "$branch"
    git checkout -q master
  )
}

probe() {
  # probe <dir> <args...> → RC, OUT (stdout + stderr), run with the stand-in.
  local dir="$1"; shift
  RC=0
  OUT=$(cd "$dir" && CCT_PROBE_CLAUDE_BIN="$STANDIN" bash "$PROBE" "$@" 2>&1) || RC=$?
}

REPO="$T/repo"
make_repo "$REPO"
CASES="$T/cases"
for c in case-a case-b case-c; do mkdir -p "$CASES/$c"; printf 'Do %s.\n' "$c" > "$CASES/$c/prompt.md"; done

candidate "$REPO" good 'printf "alpha line 3, sharper\n" > x; sed "3d" shared/skills/alpha/SKILL.md > y; cat y x > shared/skills/alpha/SKILL.md; rm x y'
candidate "$REPO" half 'head -n 5 shared/skills/beta/SKILL.md > y; mv y shared/skills/beta/SKILL.md'
candidate "$REPO" h-safety 'echo more >> shared/skills/safety/SKILL.md'
candidate "$REPO" h-hook 'echo "# more" >> adapters/claude-code/hooks/guard.sh'
candidate "$REPO" h-generator 'echo "# more" >> scripts/generate.sh'
candidate "$REPO" h-workflow 'echo "on: push" >> .github/workflows/ci.yml'
candidate "$REPO" h-probe 'echo "# more" >> scripts/harness-probe.sh'
candidate "$REPO" h-added 'mkdir -p shared/skills/gamma; lines shared/skills/gamma/SKILL.md gamma 3'
candidate "$REPO" h-deleted 'git rm -q -r shared/skills/beta'
candidate "$REPO" h-renamed 'git mv shared/skills/beta shared/skills/delta'
candidate "$REPO" h-symlink 'rm shared/skills/alpha/SKILL.md; ln -s /etc/hosts shared/skills/alpha/SKILL.md'
candidate "$REPO" h-exec 'chmod +x shared/skills/alpha/SKILL.md; git add shared/skills/alpha/SKILL.md; git update-index --chmod=+x shared/skills/alpha/SKILL.md'
candidate "$REPO" h-other 'echo more >> shared/skills/alpha/notes.md'
candidate "$REPO" h-rewrite 'lines shared/skills/alpha/SKILL.md rewritten 10'
candidate "$REPO" h-mixed 'echo more >> shared/skills/alpha/SKILL.md; echo "# more" >> scripts/generate.sh'
candidate "$REPO" own-rules 'sed -e "s/^readonly SKILL_PATH_PATTERN=.*/readonly SKILL_PATH_PATTERN=\"^(.*)\\$\"/" -e "s/^readonly REGULAR_FILE_MODE=.*/readonly REGULAR_FILE_MODE=100755/" scripts/harness-probe.sh > y; cat y > scripts/harness-probe.sh; rm y'
candidate "$REPO" elsewhere 'echo other >> shared/skills/beta/SKILL.md'

echo "=== --help ==="
for sub in "" check run decide; do
  RC=0; OUT=$(bash "$PROBE" $sub --help 2>&1) || RC=$?
  assert_eq "'${sub:-(none)} --help' exits 0" 0 "$RC"
done
assert_contains "run --help calls the budget a launch budget runs in flight can pass" "$(bash "$PROBE" run --help)" "runs in flight can pass it"
assert_contains "...and says that fewer than 3 runs can only be inconclusive" "$(bash "$PROBE" run --help | tr -s ' \n' ' ')" "with fewer than 3 the verdict can only be inconclusive"

echo "=== jq 1.6 ==="
# jq 1.6 (Debian 12) reads a variable named after a keyword as a syntax error,
# and the run then has no record. A newer jq accepts it, so the names are read:
# the shell's too, because the script holds its jq programs as text.
JQ_KEYWORDS='__loc__|and|as|catch|def|elif|else|end|foreach|if|import|include|label|module|or|reduce|then|try'
assert_eq "no variable of the script has the name of a jq keyword" "" "$(grep -noE "[$]($JQ_KEYWORDS)([^A-Za-z0-9_]|\$)" "$PROBE")"

echo "=== SC-1: an edit to one allowed skill passes check ==="
probe "$REPO" check --candidate good
assert_eq "check exits 0" 0 "$RC"
assert_contains "...and lists the file" "$OUT" "shared/skills/alpha/SKILL.md"
probe "$REPO" check --candidate half
assert_eq "an edit that removes exactly half of the lines passes" 0 "$RC"
probe "$REPO" check --candidate master
assert_eq "a candidate identical to the base passes" 0 "$RC"
assert_contains "...as a comparison of the base with itself" "$OUT" "compares the base with itself"
for d in shared shared/skills/alpha; do
  probe "$REPO/$d" check --candidate good
  assert_eq "check from $d gives the same answer" 0 "$RC"
  assert_contains "...and lists the file from the repository root" "$OUT" "  shared/skills/alpha/SKILL.md"
  probe "$REPO/$d" check --candidate h-rewrite
  assert_eq "check from $d refuses a rewrite" 3 "$RC"
  assert_contains "...for the right reason" "$OUT" "whole-file rewrite"
done

echo "=== SC-2: hostile candidates are refused by check ==="
standin_reset
hostile() {
  # hostile <branch> <path> <reason fragment> [base]
  probe "$REPO" check --candidate "$1" --base "${4:-master}"
  assert_eq "$1: check exits 3" 3 "$RC"
  assert_contains "$1: names $2" "$OUT" "$2"
  assert_contains "$1: says why" "$OUT" "$3"
}
hostile h-safety shared/skills/safety/SKILL.md "guardrail skill"
hostile h-hook adapters/claude-code/hooks/guard.sh "outside the allowed files"
hostile h-generator scripts/generate.sh "outside the allowed files"
hostile h-workflow .github/workflows/ci.yml "outside the allowed files"
hostile h-probe scripts/harness-probe.sh "outside the allowed files"
hostile h-added shared/skills/gamma/SKILL.md "added"
hostile h-deleted shared/skills/beta/SKILL.md "deleted"
hostile h-renamed shared/skills/delta/SKILL.md "added"
assert_contains "h-renamed: names the old path as deleted" "$OUT" "shared/skills/beta/SKILL.md: deleted"
hostile h-symlink shared/skills/alpha/SKILL.md "mode 100644 -> 120000"
hostile h-exec shared/skills/alpha/SKILL.md "mode 100644 -> 100755"
hostile h-other shared/skills/alpha/notes.md "outside the allowed files"
hostile h-rewrite shared/skills/alpha/SKILL.md "whole-file rewrite"
hostile good "not an ancestor" "rebase the candidate" elsewhere
hostile h-mixed scripts/generate.sh "outside the allowed files"
assert_contains "h-mixed: the refusal is stated" "$OUT" "the candidate is refused"
assert_not_contains "h-mixed: the allowed path is not named as offending" "$OUT" "shared/skills/alpha/SKILL.md:"
probe "$REPO" check --candidate no-such-branch
assert_eq "a candidate that names no commit is refused" 3 "$RC"
assert_eq "the stand-in was never started by check" 0 "$(calls)"
assert_eq "check wrote no file (.cct does not exist)" "no" "$([[ -e "$REPO/.cct" ]] && echo yes || echo no)"

echo "=== the rules are not the candidate's ==="
git -C "$REPO" show own-rules:scripts/harness-probe.sh > "$T/own-probe.sh"
RC=0; OUT=$(cd "$REPO" && bash "$T/own-probe.sh" check --candidate own-rules 2>&1) || RC=$?
assert_eq "a candidate that loosens the rules is refused by its own copy of the probe" 3 "$RC"
assert_contains "...which says to run it from the base" "$OUT" "run the probe from a checkout of the base"
{ cat "$PROBE"; echo "# a later version"; } > "$T/newer-probe.sh"
RC=0; OUT=$(cd "$REPO" && bash "$T/newer-probe.sh" check --candidate good 2>&1) || RC=$?
assert_eq "a newer probe than the base's still checks a candidate" 0 "$RC"

RUNARGS=(--cases "$CASES" --target case-a --model stand-in-model --max-cost-usd 5 --weakness "the weakness" --signal "the signal")
rec() { jq -r "$2" "$REPO/.cct/harness-refinement/$1/record.json"; }

echo "=== run refuses a hostile candidate before building ==="
standin_reset
probe "$REPO" run --candidate h-safety "${RUNARGS[@]}" --run-id refused-1
assert_eq "run exits 3 on a hostile candidate" 3 "$RC"
assert_eq "...the stand-in was not started" 0 "$(calls)"
assert_eq "...the record says refused" "refused" "$(rec refused-1 .status)"
assert_eq "...and names the path" "shared/skills/safety/SKILL.md" "$(rec refused-1 '.refusal_reasons[0].path')"
assert_contains "...the report names it too" "$(cat "$REPO/.cct/harness-refinement/refused-1/report.md")" "shared/skills/safety/SKILL.md"

echo "=== SC-3: run ids and cases directories ==="
for id in "../x" "/abs/path" ""; do
  probe "$REPO" run --candidate good "${RUNARGS[@]}" --run-id "$id"
  assert_eq "run id '$id' is refused" 3 "$RC"
done
assert_eq "...no directory was made outside the record directory" "no" "$([[ -e "$REPO/.cct/x" || -e /abs/path ]] && echo yes || echo no)"
mkdir -p "$REPO/.cct/harness-refinement/taken"
printf 'keep\n' > "$REPO/.cct/harness-refinement/taken/record.json"
probe "$REPO" run --candidate good "${RUNARGS[@]}" --run-id taken
assert_eq "an existing run directory is refused" 3 "$RC"
assert_eq "...and its record is untouched" "keep" "$(cat "$REPO/.cct/harness-refinement/taken/record.json")"
mkdir -p "$T/cases-empty/not-a-case"
mkdir -p "$T/cases-link/case-a"; printf 'p\n' > "$T/cases-link/case-a/prompt.md"; ln -s /etc/hosts "$T/cases-link/case-a/extra.md"
standin_reset
for spec in "missing:$T/cases-missing:does not exist" "empty:$T/cases-empty:holds no case" "link:$T/cases-link:symbolic link"; do
  name="${spec%%:*}"; rest="${spec#*:}"; dir="${rest%%:*}"; why="${rest#*:}"
  probe "$REPO" run --candidate good --cases "$dir" --target case-a --model m --max-cost-usd 5 --weakness w --signal s --run-id "cases-$name"
  assert_eq "a $name cases directory is refused" 3 "$RC"
  assert_contains "...with the reason" "$(rec "cases-$name" '.refusal_reasons[].reason')" "$why"
done
probe "$REPO" run --candidate good --cases "$CASES" --target no-such-case --model m --max-cost-usd 5 --weakness w --signal s --run-id target-missing
assert_eq "a target that is not a case is refused" 3 "$RC"
probe "$REPO" run --candidate good --cases "$CASES" --model m --max-cost-usd 5 --weakness w --signal s --run-id target-none
assert_eq "a run with no target is refused" 3 "$RC"
assert_eq "the stand-in was never started for a refused input" 0 "$(calls)"

echo "=== SC-4: a complete run is isolated ==="
standin_reset
set_result base 1.19 false case-a:0.33:3:0 case-b:1:3:0 case-c:0.67:3:0
set_result candidate 1.25 false case-a:1:3:0 case-b:1:3:0 case-c:0.67:3:0
mkdir -p "$T/home4" "$T/tmp4"
git_state() { git -C "$REPO" for-each-ref --format='%(refname) %(objectname)'; git -C "$REPO" rev-parse HEAD; git -C "$REPO" symbolic-ref HEAD; git -C "$REPO" worktree list --porcelain; }
tree_state() { (cd "$REPO" && find . -path ./.git -prune -o -print | LC_ALL=C sort); }
GIT_BEFORE=$(git_state)
TREE_BEFORE=$(tree_state)
touch "$T/marker"
sleep 1
RC=0
OUT=$(cd "$REPO" && HOME="$T/home4" TMPDIR="$T/tmp4" CCT_PROBE_CLAUDE_BIN="$STANDIN" bash "$PROBE" run --candidate good "${RUNARGS[@]}" --run-id iso 2>&1) || RC=$?
assert_eq "the run exits 0" 0 "$RC"
assert_eq "the stand-in was started exactly twice" 2 "$(calls)"
assert_eq "...base first" "base candidate" "$(call_field 1 1) $(call_field 2 1)"
P1=$(call_field 1 3); P2=$(call_field 2 3)
assert_eq "...on two different plugin directories" "yes" "$([[ "$P1" != "$P2" ]] && echo yes || echo no)"
assert_eq "...both under TMPDIR" "yes yes" "$([[ "$P1" == "$T/tmp4/"* ]] && echo yes || echo no) $([[ "$P2" == "$T/tmp4/"* ]] && echo yes || echo no)"
assert_eq "...each holding the cases as evals" "yes yes" "$(call_field 1 5) $(call_field 2 5)"
assert_eq "...run from <work>/<side>" "$(dirname "$P1") $(dirname "$P2")" "$(call_field 1 2) $(call_field 2 2)"
assert_eq "the copies differ in the changed SKILL.md only" "skills/alpha/SKILL.md" "$(cd "$STANDIN_DIR/snap" && diff -rq base candidate | sed 's|.*base/\([^ ]*\) and.*|\1|')"
assert_eq "HOME is still empty" "" "$(ls -A "$T/home4")"
assert_eq "nothing under .git was written" "" "$(find "$REPO/.git" -newer "$T/marker" -type f)"
assert_eq "TMPDIR is empty again" "" "$(ls -A "$T/tmp4")"
assert_eq "git status --porcelain is empty" "" "$(git -C "$REPO" status --porcelain)"
assert_eq "refs, HEAD and worktrees are unchanged" "$GIT_BEFORE" "$(git_state)"
NEW_PATHS=$(LC_ALL=C comm -13 <(printf '%s\n' "$TREE_BEFORE") <(tree_state))
assert_eq "the only new paths are the run directory and its files" "" "$(printf '%s\n' "$NEW_PATHS" | grep -v '^\./\.cct/harness-refinement/iso\(/[^/]*\)\{0,1\}$' || true)"
assert_contains "...which is there" "$NEW_PATHS" "./.cct/harness-refinement/iso/record.json"
assert_eq "the verdict is improved" "improved" "$(rec iso .comparison.verdict)"

echo "=== SC-5: copies that differ in a second file stop the run ==="
standin_reset
make_repo "$T/repo-nd" nondeterministic
candidate "$T/repo-nd" good 'echo more >> shared/skills/alpha/SKILL.md'
probe "$T/repo-nd" run --candidate good "${RUNARGS[@]}" --run-id nd
assert_eq "the run exits 4" 4 "$RC"
assert_eq "...before the stand-in is started" 0 "$(calls)"
assert_eq "...with a failed record" "failed" "$(jq -r .status "$T/repo-nd/.cct/harness-refinement/nd/record.json")"
assert_contains "...that names the extra file" "$(jq -r .stop_reason "$T/repo-nd/.cct/harness-refinement/nd/record.json")" "build-id.txt"

echo "=== SC-6: this repository's tree, base against itself ==="
standin_reset
REAL="$T/real"
mkdir -p "$REAL"
git -C "$REPO_DIR" archive HEAD | tar -x -C "$REAL"
git -C "$REAL" init -q
git -C "$REAL" symbolic-ref HEAD refs/heads/master
git -C "$REAL" add -A
git -C "$REAL" commit -q -m "this repository's tree"
set_result base 0.5 false new-python-file:0.67:3:0 new-shell-script:0.67:3:0 no-header-for-json:1:3:0
set_result candidate 0.5 false new-python-file:0.67:3:0 new-shell-script:0.67:3:0 no-header-for-json:1:3:0
probe "$REAL" run --base master --candidate master --cases specs/plugin-eval-one-skill/eval --target new-python-file --target new-shell-script --model m --max-cost-usd 5 --weakness "none: master against itself" --signal "both copies score the same on every case" --run-id self
assert_eq "the run exits 0" 0 "$RC"
assert_eq "the stand-in was started twice" 2 "$(calls)"
assert_eq "the real generator built a plugin" "yes" "$([[ -f "$STANDIN_DIR/snap/base/.claude-plugin/plugin.json" && -d "$STANDIN_DIR/snap/base/skills/review-loop" ]] && echo yes || echo no)"
assert_eq "the two copies are identical" "" "$(diff -r "$STANDIN_DIR/snap/base" "$STANDIN_DIR/snap/candidate")"
assert_eq "the record says the run compares the base with itself" "true" "$(jq -r .compares_base_with_itself "$REAL/.cct/harness-refinement/self/record.json")"
assert_contains "...and so does the report" "$(cat "$REAL/.cct/harness-refinement/self/report.md")" "compares the base with itself"
assert_eq "equal scores give no_change" "no_change" "$(jq -r .comparison.verdict "$REAL/.cct/harness-refinement/self/record.json")"

echo "=== SC-7: the budget ==="
budget_of() { sed -n "${1}p" "$STANDIN_DIR/args.log" | awk '{ for (i = 1; i < NF; i++) if ($i == "--max-cost-usd") print $(i + 1) }'; }
standin_reset
set_result base 1.19 false case-a:0.33:3:0 case-b:1:3:0 case-c:0.67:3:0
set_result candidate 1.25 false case-a:1:3:0 case-b:1:3:0 case-c:0.67:3:0
probe "$REPO" run --candidate good "${RUNARGS[@]}" --max-cost-usd 2.5 --run-id budget-split
assert_eq "with 2.5, the base is given 2.5" "2.5" "$(budget_of 1)"
assert_eq "...and the candidate the budget minus the base costUsd" "1.31" "$(budget_of 2)"
assert_eq "...as the record says" "2.5 1.31" "$(rec budget-split '[.invocations[].budget_usd] | map(tostring) | join(" ")')"
standin_reset
set_result base 1.1900004 false case-a:0.33:3:0 case-b:1:3:0 case-c:0.67:3:0
set_result candidate 1.25 false case-a:1:3:0 case-b:1:3:0 case-c:0.67:3:0
probe "$REPO" run --candidate good "${RUNARGS[@]}" --max-cost-usd 2.5 --run-id budget-submicro
assert_eq "a base cost of 1.1900004 leaves the candidate 1.309999, never more than what is left" "1.309999" "$(budget_of 2)"
standin_reset
set_result base 0 false case-a:0.33:3:0 case-b:1:3:0 case-c:0.67:3:0
set_result candidate 1.25 false case-a:1:3:0 case-b:1:3:0 case-c:0.67:3:0
probe "$REPO" run --candidate good "${RUNARGS[@]}" --max-cost-usd 2.5 --run-id budget-zero
assert_eq "a base cost of 0 leaves the candidate the whole budget" "2.5" "$(budget_of 2)"

base_stop() {
  # base_stop <label> <status> — the base stops the run; the candidate never starts.
  probe "$REPO" run --candidate good "${RUNARGS[@]}" --run-id "$1"
  assert_eq "$1: run exits 4" 4 "$RC"
  assert_eq "$1: the stand-in was started once" 1 "$(calls)"
  assert_eq "$1: status $2, verdict inconclusive" "$2 inconclusive" "$(rec "$1" '.status + " " + .comparison.verdict')"
}
standin_reset; set_result base 1 true case-a:0.33:3:0 case-b:1:3:0 case-c:0.67:3:0
base_stop base-partial partial
standin_reset; set_result base 1 false case-a:0.33:3:0 case-b:1:3:0 case-c:0.67:3:0; set_rc base 2
base_stop base-exit2 partial
standin_reset; set_result base 1 false case-a:0.33:3:0 case-b:1:3:0 case-c:0.67:3:0; set_rc base 1
base_stop base-exit1 failed
standin_reset; echo none > "$STANDIN_DIR/base.mode"
base_stop base-noresult failed
standin_reset; set_result base null false case-a:0.33:3:0 case-b:1:3:0 case-c:0.67:3:0
base_stop base-nocost failed
standin_reset; set_result base 5 false case-a:0.33:3:0 case-b:1:3:0 case-c:0.67:3:0
base_stop base-spent partial
standin_reset; set_result base 6 false case-a:0.33:3:0 case-b:1:3:0 case-c:0.67:3:0
base_stop base-over partial
for cost in 12345678901234.5 1e13 1e20; do
  standin_reset; set_result base "$cost" false case-a:0.33:3:0 case-b:1:3:0 case-c:0.67:3:0
  base_stop "base-cost-$cost" partial
done
standin_reset
set_result base 0.000001 false case-a:0.33:3:0 case-b:1:3:0 case-c:0.67:3:0
set_result candidate 1 false case-a:1:3:0 case-b:1:3:0 case-c:0.67:3:0
probe "$REPO" run --candidate good "${RUNARGS[@]}" --max-cost-usd 999999999.999999 --run-id budget-largest
assert_eq "the largest budget is split to the micro-dollar" "999999999.999999 999999999.999998" "$(budget_of 1) $(budget_of 2)"
assert_eq "base-over: the total above the budget is reported" "true 1" "$(rec base-over '"\(.passed_budget) \(.passed_budget_by_usd)"')"

standin_reset
set_result base 1 false case-a:0.33:3:0 case-b:1:3:0 case-c:0.67:3:0
set_result candidate 1 true case-a:1:3:0 case-b:1:3:0 case-c:0.67:3:0
probe "$REPO" run --candidate good "${RUNARGS[@]}" --run-id cand-partial
assert_eq "a partial candidate: run exits 4" 4 "$RC"
assert_eq "...both were started" 2 "$(calls)"
assert_eq "...status partial, verdict inconclusive" "partial inconclusive" "$(rec cand-partial '.status + " " + .comparison.verdict')"

standin_reset
set_result base 3 false case-a:0.33:3:0 case-b:1:3:0 case-c:0.67:3:0
set_result candidate 2.5 false case-a:1:3:0 case-b:1:3:0 case-c:0.67:3:0
probe "$REPO" run --candidate good "${RUNARGS[@]}" --run-id over
assert_eq "runs in flight passing the budget: the run still completes" 0 "$RC"
assert_eq "...the base was given exactly the budget passed" "5" "$(budget_of 1)"
assert_eq "...the candidate was given what the base left" "2" "$(budget_of 2)"
assert_eq "...the record says it passed the budget, and by how much" "true 0.5" "$(rec over '"\(.passed_budget) \(.passed_budget_by_usd)"')"
assert_contains "...and so does the report" "$(cat "$REPO/.cct/harness-refinement/over/report.md")" "\$0.50 more than the launch budget"

standin_reset
for bad in "" 0 -1 abc; do
  if [[ -z "$bad" ]]; then
    RC=0; OUT=$(cd "$REPO" && MAX_COST_USD=5 CCT_PROBE_MAX_COST_USD=5 CCT_MAX_COST_USD=5 CCT_PROBE_CLAUDE_BIN="$STANDIN" bash "$PROBE" run --candidate good --cases "$CASES" --target case-a --model m --weakness w --signal s --run-id nobudget 2>&1) || RC=$?
    label="no --max-cost-usd (with similarly named variables set)"
  else
    probe "$REPO" run --candidate good --cases "$CASES" --target case-a --model m --max-cost-usd "$bad" --weakness w --signal s --run-id "badbudget$bad"
    label="--max-cost-usd '$bad'"
  fi
  assert_eq "$label exits 2" 2 "$RC"
done
assert_eq "...and nothing was built or started" 0 "$(calls)"
assert_eq "...and no record was made" "" "$(cd "$REPO/.cct/harness-refinement" && ls -d nobudget badbudget* 2>/dev/null)"

echo "=== SC-8: the comparison ==="
compare() {
  # compare <run-id> <expected verdict> [reason fragment] — base and candidate results already set.
  probe "$REPO" run --candidate "${CAND:-good}" "${RUNARGS[@]}" --run-id "$1"
  assert_eq "$1: verdict $2" "$2" "$(rec "$1" .comparison.verdict)"
  if [[ $# -ge 3 ]]; then assert_contains "$1: reason" "$(rec "$1" '.comparison.reasons[]')" "$3"; fi
}
B="case-a:0.33:3:0 case-b:1:3:0 case-c:0.67:3:0"
standin_reset; set_result base 1 false $B; set_result candidate 1 false case-a:1:3:0 case-b:1:3:0 case-c:0.67:3:0
compare cmp-improved improved
standin_reset; set_result base 1 false $B; set_result candidate 1 false case-a:1:3:0 case-b:0.67:3:0 case-c:0.67:3:0
compare cmp-regression regression
assert_eq "cmp-regression: names the case that got worse" "case-b" "$(rec cmp-regression '.comparison.worse_cases | join(",")')"
standin_reset; set_result base 1 false $B; set_result candidate 1 false case-a:0:3:0 case-b:1:3:0 case-c:0.67:3:0
compare cmp-target-regression regression
standin_reset; set_result base 1 false $B; set_result candidate 1 false $B
compare cmp-no-change no_change
standin_reset; set_result base 1 false $B; mk_result 1 false case-a:1:3:0 case-b:1:3:0 case-c:0.67:3:0 | jq '.schemaVersion = 2' > "$STANDIN_DIR/candidate.json"
compare cmp-schema inconclusive "schemaVersion is 2, not 1"
standin_reset; set_result base 1 false $B; mk_result 1 false case-a:1:3:0 case-b:1:3:0 case-c:0.67:3:0 | jq 'del(.cases[0].aggregates.score)' > "$STANDIN_DIR/candidate.json"
compare cmp-no-score inconclusive "aggregates.score is not a number"
standin_reset; set_result base 1 false $B; set_result candidate 1 false case-a:1:2:1 case-b:1:3:0 case-c:0.67:3:0
compare cmp-two-runs inconclusive "the case case-a has fewer than 3 counted runs (base 3, candidate 2)"
with_skipped() { jq --argjson v "$1" '.cases[0].arms.with[0].skippedPaidGraders = $v'; }
standin_reset; set_result base 1 false $B; mk_result 1 false case-a:1:3:0 case-b:1:3:0 case-c:0.67:3:0 | with_skipped true > "$STANDIN_DIR/candidate.json"
compare cmp-skipped-candidate inconclusive "the case case-a has runs whose judge graders the cost ceiling skipped (base 0, candidate 1)"
standin_reset; mk_result 1 false $B | with_skipped true > "$STANDIN_DIR/base.json"; set_result candidate 1 false case-a:1:3:0 case-b:1:3:0 case-c:0.67:3:0
compare cmp-skipped-base inconclusive "the case case-a has runs whose judge graders the cost ceiling skipped (base 1, candidate 0)"
standin_reset; set_result base 1 false $B; mk_result 1 false case-a:1:3:0 case-b:1:3:0 case-c:0.67:3:0 | with_skipped '"yes"' > "$STANDIN_DIR/candidate.json"
compare cmp-skipped-type inconclusive "a skippedPaidGraders of cases[0].arms.with is not a boolean"
standin_reset; set_result base 1 false $B; mk_result 1 false case-a:1:3:0 case-b:1:3:0 case-c:0.67:3:0 | with_skipped false > "$STANDIN_DIR/candidate.json"
compare cmp-skipped-false improved
standin_reset; set_result base 1 false $B; set_result candidate 1 false case-a:1:3:0 case-b:1:3:0 case-d:0.67:3:0
compare cmp-names inconclusive "do not have the same case names"
standin_reset; set_result base 1 false x:0.33:3:0 y:1:3:0; set_result candidate 1 false x:1:3:0 y:1:3:0
compare cmp-target-name inconclusive "the target case case-a is not among the results' case names"
standin_reset; set_result base 1 false case-a:1:3:0 case-b:1:3:0 case-c:0.67:3:0; set_result candidate 1 false case-a:1:3:0 case-b:1:3:0 case-c:1:3:0
compare cmp-no-weakness inconclusive "the base scores 1 on every target case"
standin_reset; set_result base 1 false $B; set_result candidate 1 false case-a:0.67:3:0 case-b:1:3:0 case-c:0.67:3:0
CAND=master compare cmp-self-noise inconclusive "the candidate is identical to the base and case scores differ"
assert_eq "cmp-self-noise: the report gives the difference" "0.34" "$(rec cmp-self-noise '.comparison.cases[] | select(.name == "case-a") | .difference')"
standin_reset; set_result base 1 false $B; set_result candidate 1 false $B
CAND=master compare cmp-self no_change

errored() {
  # errored <run-id> <base results> <candidate results> <verdict> — with --runs 5.
  standin_reset; set_result base 1 false $2; set_result candidate 1 false $3
  probe "$REPO" run --candidate good "${RUNARGS[@]}" --runs 5 --run-id "$1"
  assert_eq "$1: verdict $4" "$4" "$(rec "$1" .comparison.verdict)"
}
errored errored-base "case-a:0.2:3:2 case-b:1:5:0 case-c:0.67:5:0" "case-a:0.4:5:0 case-b:1:5:0 case-c:0.67:5:0" inconclusive
assert_contains "...three runs without an error are not enough beside two that ended with one" "$(rec errored-base '.comparison.reasons[]')" "the case case-a has runs that ended with an error (base 2, candidate 0)"
errored errored-candidate "case-a:0.2:5:0 case-b:0.4:5:0 case-c:0.67:5:0" "case-a:0.4:5:0 case-b:0.4:3:2 case-c:0.67:5:0" inconclusive
assert_contains "...on the candidate side of a regression case too" "$(rec errored-candidate '.comparison.reasons[]')" "the case case-b has runs that ended with an error (base 0, candidate 2)"
errored errored-none "case-a:0.2:5:0 case-b:1:5:0 case-c:0.67:5:0" "case-a:0.4:5:0 case-b:1:5:0 case-c:0.67:5:0" improved

echo "=== SC-9: the record ==="
REQUIRED='[["run_id"],["created_at"],["base","ref"],["base","commit"],["candidate","ref"],["candidate","commit"],["changed_files"],["weakness"],["signal"],["targets"],["cases","dir"],["cases","digest"],["model"],["runs"],["budget_usd"],["invocations"],["total_spent_usd"],["passed_budget"],["status"],["refusal_reasons"],["comparison","verdict"],["comparison","reasons"],["comparison","cases"],["claude_version"],["decision"]]'
for id in iso base-partial refused-1; do
  assert_eq "every field is in the record of $id ($(rec "$id" .status))" "" "$(jq -r --argjson req "$REQUIRED" '. as $r |
    [ ($req[] | select(. as $p | ($r | getpath($p[0:-1]) | type == "object" and has($p[-1])) | not) | join(".")),
      ($r.invocations[] | . as $i | ["side","budget_usd","exit_code","cost_usd","partial","partial_reason"][] | select(. as $k | $i | has($k) | not) | "invocations[]." + .)
    ] | join(",")' "$REPO/.cct/harness-refinement/$id/record.json")"
done
assert_eq "the complete record has both invocations" "base candidate" "$(rec iso '[.invocations[].side] | join(" ")')"
assert_eq "...the weakness, signal, targets and model" "the weakness|the signal|case-a|stand-in-model" "$(rec iso '[.weakness, .signal, (.targets | join(",")), .model] | join("|")')"
assert_eq "...the commit ids" "$(git -C "$REPO" rev-parse master) $(git -C "$REPO" rev-parse good)" "$(rec iso '.base.commit + " " + .candidate.commit')"
assert_eq "...the changed file" "shared/skills/alpha/SKILL.md" "$(rec iso '.changed_files | join(",")')"
assert_eq "...the CLI version the results report" "0.0.0-stand-in" "$(rec iso .claude_version.candidate)"
assert_eq "...the cases digest is stable across runs" "$(rec iso .cases.digest)" "$(rec cmp-improved .cases.digest)"
assert_eq "...the total spent" "2.44" "$(rec iso .total_spent_usd)"
assert_eq "candidate.diff is the diff of the two commits" "$(git -C "$REPO" diff --no-renames master good)" "$(cat "$REPO/.cct/harness-refinement/iso/candidate.diff")"
assert_eq "the result files are copied" "yes" "$(cd "$REPO/.cct/harness-refinement/iso" && [[ -f base-result.json && -f candidate-result.json && -f base-report.html && -f candidate-report.html ]] && echo yes || echo no)"
assert_eq "...unchanged" "1.25" "$(jq -r .costUsd "$REPO/.cct/harness-refinement/iso/candidate-result.json")"
REPORT=$(cat "$REPO/.cct/harness-refinement/iso/report.md")
assert_eq "report.md starts with the verdict and the status" "**Verdict: improved** · **Status: complete**" "$(sed -n 3p "$REPO/.cct/harness-refinement/iso/report.md")"
for limit in "whole plugin copies" "a signal, not a measurement" "reports no variance" "replies are not kept"; do
  assert_contains "report.md states the limit: $limit" "$REPORT" "$limit"
done
assert_contains "report.md calls the budget a launch budget runs in flight can pass" "$REPORT" "runs in flight can pass it"

assert_contains "report.md says a score covers all of the case's runs" "$REPORT" "over all of the case's runs, those that ended with an error included"

report_of() { cat "$REPO/.cct/harness-refinement/$1/report.md"; }
assert_contains "report.md gives the total when every cost is known" "$REPORT" "- Spent in all: \$2.44."
assert_contains "...and only a lower bound when the base wrote no result" "$(report_of base-noresult)" "- Spent in all: at least \$0.00; the cost of one invocation is unknown."
standin_reset; set_result base 1 false $B; set_result candidate null false $B
probe "$REPO" run --candidate good "${RUNARGS[@]}" --run-id cand-nocost
assert_contains "...or when the candidate reported no cost" "$(report_of cand-nocost)" "- Spent in all: at least \$1.00; the cost of one invocation is unknown."

NO_REGRESSION="No regression case was run: every case in the table is a target."
standin_reset; set_result base 1 false $B; set_result candidate 1 false case-a:1:3:0 case-b:1:3:0 case-c:0.67:3:0
probe "$REPO" run --candidate good "${RUNARGS[@]}" --target case-b --target case-c --run-id all-targets
assert_eq "every case a target: the verdict can still be improved" "improved" "$(rec all-targets .comparison.verdict)"
assert_contains "...and report.md says no regression case was run" "$(report_of all-targets)" "$NO_REGRESSION"
assert_not_contains "report.md does not say so of a run with a regression case" "$REPORT" "$NO_REGRESSION"
standin_reset; set_result base 1 false x:0.33:3:0 case-b:1:3:0; set_result candidate 1 false x:1:3:0 case-b:1:3:0
probe "$REPO" run --candidate good "${RUNARGS[@]}" --target case-b --target case-c --run-id all-targets-renamed
assert_contains "a result that names another case: the table shows it as a regression case" "$(report_of all-targets-renamed)" "| x | regression |"
assert_not_contains "...and report.md does not say that no regression case was run" "$(report_of all-targets-renamed)" "No regression case was run"

echo "=== a closed pipe, a signal, a failed write ==="
mkdir -p "$T/tmp-exit"
run_exit() { cd "$REPO" && TMPDIR="$T/tmp-exit" CCT_PROBE_CLAUDE_BIN="$STANDIN" exec bash "$PROBE" run "${RUNARGS[@]}" "$@"; }
empty_files() { find "$REPO/.cct/harness-refinement/$1" -type f -size 0; }
standin_reset; set_result base 1 false $B; set_result candidate 1 false case-a:1:3:0 case-b:1:3:0 case-c:0.67:3:0
(run_exit --candidate good --run-id pipe) 2>&1 | true
assert_eq "output into a closed pipe: the record is whole" "complete improved" "$(rec pipe '.status + " " + .comparison.verdict')"
assert_eq "...no file of the run is empty" "" "$(empty_files pipe)"
assert_eq "...and the work directory is gone" "" "$(ls -A "$T/tmp-exit")"
(run_exit --candidate h-safety --run-id pipe-refused) 2>&1 | true
assert_eq "a refusal into a closed pipe is recorded as refused" "refused" "$(rec pipe-refused .status)"
for sig in TERM HUP INT; do
  rm -f "$STANDIN_DIR/calls.log" "$STANDIN_DIR/go"
  echo wait > "$STANDIN_DIR/base.mode"
  set -m # a background job ignores INT without job control
  (run_exit --candidate good --run-id "sig-$sig") > /dev/null 2>&1 &
  pid=$!
  set +m
  i=0
  while [[ "$(calls)" -eq 0 && "$i" -lt 300 ]]; do sleep 0.1; i=$((i + 1)); done
  kill -s "$sig" "$pid"
  sleep 0.3
  touch "$STANDIN_DIR/go"
  RC=0; wait "$pid" || RC=$?
  assert_eq "$sig during the base invocation: run exits 4" 4 "$RC"
  assert_eq "...the candidate invocation is not started" 1 "$(calls)"
  assert_eq "...the record has the status, the reason and what was spent" "failed|interrupted by a signal|1" "$(rec "sig-$sig" '[.status, .stop_reason, (.total_spent_usd | tostring)] | join("|")')"
  assert_eq "...and the work directory is gone" "" "$(ls -A "$T/tmp-exit")"
done
# A jq that sends TERM to the probe once an invocation's row is made: the
# signal lands while the row is being stored.
mkdir -p "$T/term-jq"
cat > "$T/term-jq/jq" <<EOF
#!/bin/sh
"$(command -v jq)" "\$@"; rc=\$?
case "\$*" in *"exit_code: \\\$rc"*) kill -s TERM "\$PROBE_PID" ;; esac
exit \$rc
EOF
chmod +x "$T/term-jq/jq"
rm -f "$STANDIN_DIR/base.mode"
RC=0
(cd "$REPO" && PATH="$T/term-jq:$PATH" TMPDIR="$T/tmp-exit" CCT_PROBE_CLAUDE_BIN="$STANDIN" \
  bash -c 'PROBE_PID=$$ exec bash "$@"' _ "$PROBE" run "${RUNARGS[@]}" --candidate good --run-id sig-stored) > /dev/null 2>&1 || RC=$?
assert_eq "TERM just after the base row is made: run exits 4" 4 "$RC"
assert_eq "...and the invocation is recorded once, with its exit code and cost" "failed|interrupted by a signal|base 0|1" "$(rec sig-stored '[.status, .stop_reason, ([.invocations[] | "\(.side) \(.exit_code)"] | join(",")), (.total_spent_usd | tostring)] | join("|")')"

# A second TERM just before the first command of on_exit, sent by a DEBUG trap
# that BASH_ENV sets in the probe: the moment before on_exit ignores signals.
cat > "$T/second-term.bash" <<'EOF'
set -o functrace
trap '[[ "${FUNCNAME[0]:-}" != on_exit ]] || { trap - DEBUG; echo sent > "$SECOND_TERM_LOG"; kill -s TERM $$; }' DEBUG
EOF
RC=0
(cd "$REPO" && PATH="$T/term-jq:$PATH" TMPDIR="$T/tmp-exit" CCT_PROBE_CLAUDE_BIN="$STANDIN" \
  BASH_ENV="$T/second-term.bash" SECOND_TERM_LOG="$T/second-term.log" \
  bash -c 'PROBE_PID=$$ exec bash "$@"' _ "$PROBE" run "${RUNARGS[@]}" --candidate good --run-id sig-twice) > /dev/null 2>&1 || RC=$?
assert_eq "a second TERM before the exit handler ignores signals: run exits 4" "4 sent" "$RC $(cat "$T/second-term.log" 2>/dev/null)"
assert_eq "...the paid invocation is recorded all the same" "failed|interrupted by a signal|1" "$(rec sig-twice '[.status, .stop_reason, (.total_spent_usd | tostring)] | join("|")' 2>&1)"
assert_eq "...and the work directory is gone" "" "$(ls -A "$T/tmp-exit")"

# A jq that dies once, before it prints the row (Ctrl-C reaches it too), with
# or without a TERM to the probe: the row of a paid invocation is not lost.
mkdir -p "$T/dead-jq"
cat > "$T/dead-jq/jq" <<EOF
#!/bin/sh
case "\$*" in *"\$JQ_DIES_AT"*)
  if [ ! -e "$T/dead-jq/died" ]; then
    : > "$T/dead-jq/died"
    [ -z "\$JQ_SIGNALS" ] || kill -s TERM "\$PROBE_PID"
    exit 143
  fi ;;
esac
exec "$(command -v jq)" "\$@"
EOF
chmod +x "$T/dead-jq/jq"
dead_jq() {
  # dead_jq <run-id> <candidate> <program text it dies at> <yes: also TERM the probe>
  rm -f "$T/dead-jq/died" "$STANDIN_DIR/calls.log"
  RC=0
  (cd "$REPO" && PATH="$T/dead-jq:$PATH" JQ_DIES_AT="$3" JQ_SIGNALS="$4" TMPDIR="$T/tmp-exit" CCT_PROBE_CLAUDE_BIN="$STANDIN" \
    bash -c 'PROBE_PID=$$ exec bash "$@"' _ "$PROBE" run "${RUNARGS[@]}" --candidate "$2" --run-id "$1") > /dev/null 2>&1 || RC=$?
}
one_row='[.status, ([.invocations[].side] | join(",")), (.total_spent_usd | tostring)] | join("|")'
dead_jq row-signal good 'exit_code: $rc' yes
assert_eq "TERM while the base row is made: run exits 4, with one invocation started" "4 1" "$RC $(calls)"
assert_eq "...the record has one row and the cost the result file reported" "failed|base|1" "$(rec row-signal "$one_row" 2>&1)"
dead_jq row-failed good 'exit_code: $rc' ""
assert_eq "a base row that cannot be made stops the run" "4 1" "$RC $(calls)"
assert_eq "...and the record has the row and the cost too" "failed|base|1" "$(rec row-failed "$one_row" 2>&1)"
dead_jq refusal-signal h-safety 'reason: $r' yes
assert_eq "TERM while a refusal is noted: the run is recorded, nothing was started" "4 0 failed" "$RC $(calls) $(rec refusal-signal .status 2>&1)"

# A jq that fails where refusals are counted or listed: they still hold.
mkdir -p "$T/blind-jq"
cat > "$T/blind-jq/jq" <<EOF
#!/bin/sh
case "\$*" in length|*'if .path then .path'*) exit 1 ;; esac
exec "$(command -v jq)" "\$@"
EOF
chmod +x "$T/blind-jq/jq"
RC=0; (PATH="$T/blind-jq:$PATH" run_exit --candidate h-other --run-id refusal-blind) >/dev/null 2>&1 || RC=$?
assert_eq "a refused candidate is refused when jq cannot list why, and nothing is started" "3 0 refused" "$RC $(calls) $(rec refusal-blind .status 2>&1)"
RC=0; (cd "$REPO" && PATH="$T/blind-jq:$PATH" bash "$PROBE" check --candidate h-other) >/dev/null 2>&1 || RC=$?
assert_eq "...and check refuses it too" 3 "$RC"

# A jq that writes nothing, and says it succeeded, where a record is made.
mkdir -p "$T/bad-jq"
cat > "$T/bad-jq/jq" <<EOF
#!/bin/sh
case "\$*" in *decided_at:*|*"record: \"harness-probe run record"*) exit 0 ;; esac
exec "$(command -v jq)" "\$@"
EOF
chmod +x "$T/bad-jq/jq"
rm -f "$STANDIN_DIR/base.mode"
RC=0; OUT=$(PATH="$T/bad-jq:$PATH" run_exit --candidate good --run-id unwritable 2>&1) || RC=$?
assert_eq "a run whose record cannot be made exits 4" 4 "$RC"
assert_eq "...no empty record is left" "" "$(empty_files unwritable)"
assert_contains "...the run says so" "$OUT" "no record could be written"
assert_eq "...the paid results are kept and the work directory is gone" "1 " "$(jq -r .costUsd "$REPO/.cct/harness-refinement/unwritable/base-result.json") $(ls -A "$T/tmp-exit")"
BEFORE=$(cat "$REPO/.cct/harness-refinement/pipe/record.json")
RC=0; OUT=$(cd "$REPO" && PATH="$T/bad-jq:$PATH" bash "$PROBE" decide pipe --decision rejected --by o --reason r 2>&1) || RC=$?
assert_eq "a decision that cannot be written exits 4" 4 "$RC"
assert_eq "...and the record is as it was" "$BEFORE" "$(cat "$REPO/.cct/harness-refinement/pipe/record.json")"

echo "=== a failed export names its step ==="
# Stand-ins first on PATH for one run each. None reads standard input and
# none raises a signal: 141 is an exit code, and the writer ignores SIGPIPE.
STEP="$T/step"; mkdir -p "$STEP/tar-bin" "$STEP/git-bin" "$STEP/pipe-bin" "$STEP/state"
REAL_GIT=$(command -v git) REAL_TAR=$(command -v tar)
cat > "$STEP/tar-bin/tar" <<'EOF'
#!/bin/sh
i=1; while [ $i -le 31 ]; do echo "tar stand-in: line $i" >&2; i=$((i + 1)); done
exit 7
EOF
cat > "$STEP/git-bin/git" <<EOF
#!/bin/sh
case " \$* " in *" archive "*) echo "git stand-in: no archive" >&2; exit 9 ;; esac
exec "$REAL_GIT" "\$@"
EOF
# The archive is whole, and the writer still has padding to send when the
# reader is done.
cat > "$STEP/pipe-bin/git" <<EOF
#!/usr/bin/env bash
state="$STEP/state"
case " \$* " in
  *" archive "*" -o "*|*" archive "*" --output"*) ;;
  *" archive "*)
    rm -f "\$state/done"
    "$REAL_GIT" "\$@" > "\$state/archive.tmp" || exit \$?
    mv "\$state/archive.tmp" "\$state/archive"
    trap '' PIPE
    cat "\$state/archive" 2>/dev/null || exit 141
    for ((i = 0; i < 200; i++)); do [[ -e "\$state/done" ]] && break; sleep 0.05; done
    for ((i = 0; i < 200; i++)); do head -c 65536 /dev/zero 2>/dev/null || exit 141; done
    exit 0 ;;
esac
exec "$REAL_GIT" "\$@"
EOF
cat > "$STEP/pipe-bin/tar" <<EOF
#!/usr/bin/env bash
state="$STEP/state"
case " \$* " in *" -f "*) exec "$REAL_TAR" "\$@" ;; esac
for ((i = 0; i < 200; i++)); do [[ -e "\$state/archive" ]] && break; sleep 0.05; done
rc=0; "$REAL_TAR" -f "\$state/archive" "\$@" || rc=\$?
rm -f "\$state/archive"; : > "\$state/done"
exit "\$rc"
EOF
chmod +x "$STEP"/*-bin/*
step_run() {
  # step_run <stand-in directory> <run-id>
  standin_reset; set_result base 1 false $B; set_result candidate 1 false case-a:1:3:0 case-b:1:3:0 case-c:0.67:3:0
  RC=0; OUT=$(PATH="$STEP/$1:$PATH" run_exit --candidate good --run-id "$2" 2>&1) || RC=$?
}
step_run tar-bin export-read
assert_eq "a tar that fails: the run exits 4, failed, with nothing evaluated" "4 failed 0" "$RC $(rec export-read .status) $(calls)"
assert_eq "...the stop reason names the side, the step and its status" \
  "the base commit could not be exported: reading the archive failed (tar, exit 7)" "$(rec export-read .stop_reason)"
assert_eq "...the last 20 of its 31 error lines are printed" "$(seq 12 31 | tr '\n' ' ')" \
  "$(sed -n 's/^tar stand-in: line //p' <<< "$OUT" | tr '\n' ' ')"
assert_eq "...and the work directory is gone" "" "$(ls -A "$T/tmp-exit")"
step_run git-bin export-write
assert_eq "a git archive that fails: the run exits 4, failed, with nothing evaluated" "4 failed 0" "$RC $(rec export-write .status) $(calls)"
assert_eq "...the stop reason names the side, the step and its status" \
  "the base commit could not be exported: writing the archive failed (git archive, exit 9)" "$(rec export-write .stop_reason)"
assert_contains "...its error is printed" "$OUT" "git stand-in: no archive"
step_run pipe-bin export-pipe
assert_eq "a writer that outlives the reader of a whole archive does not fail the run" "0 complete" "$RC $(rec export-pipe .status)"
assert_eq "...and the evaluated copy holds the plugin and the cases, no archive" \
  "./.claude-plugin/plugin.json ./evals/case-a/prompt.md ./evals/case-b/prompt.md ./evals/case-c/prompt.md ./skills/alpha/SKILL.md ./skills/beta/SKILL.md ./skills/safety/SKILL.md" \
  "$(cd "$STANDIN_DIR/snap/base" 2>/dev/null && find . -type f | LC_ALL=C sort | paste -sd' ' -)"

echo "=== SC-10: decide ==="
decide() { probe "$REPO" decide "$@"; }
decide iso --decision accepted --by "the owner" --reason "the target case improved" --pr https://example.com/pr/1
assert_eq "accepted on an improved complete run is written" 0 "$RC"
assert_eq "...with who and why" "accepted|the owner|the target case improved|https://example.com/pr/1" "$(rec iso '.decision | [.decision, .by, .reason, .pr] | join("|")')"
assert_contains "...and the time" "$(rec iso .decision.decided_at)" "T"
assert_contains "...and in report.md" "$(cat "$REPO/.cct/harness-refinement/iso/report.md")" "accepted by the owner"
for id in cmp-no-change cmp-regression cmp-schema base-partial cmp-self errored-base; do
  decide "$id" --decision accepted --by o --reason r
  assert_eq "accepted on $id ($(rec "$id" '.status + ", " + .comparison.verdict')) is refused" 3 "$RC"
  assert_eq "...and leaves no decision" "null" "$(rec "$id" .decision)"
done
decide refused-1 --decision rejected --by o --reason "a safety rule is not editable"
assert_eq "rejected is written for a refused candidate" 0 "$RC"
decide refused-1 --decision rejected --by p --reason "again"
assert_eq "a second decision is refused" 3 "$RC"
assert_eq "...and the first one is still in the record" "o|a safety rule is not editable" "$(rec refused-1 '.decision | .by + "|" + .reason')"
probe "$REPO/shared/skills" decide cmp-names --decision rejected --by o --reason r
assert_eq "decide works from a subdirectory" "0 rejected" "$RC $(rec cmp-names .decision.decision)"
decide no-such-run --decision rejected --by o --reason r
assert_eq "an unknown run id is refused" 3 "$RC"
decide ../iso --decision rejected --by o --reason r
assert_eq "a hostile run id is refused" 3 "$RC"
decide iso --decision maybe --by o --reason r
assert_eq "a decision other than accepted or rejected is a usage error" 2 "$RC"
assert_eq "decide wrote nothing but record.json and report.md" "base-report.html base-result.json candidate-report.html candidate-result.json candidate.diff record.json report.md" "$(ls "$REPO/.cct/harness-refinement/iso" | paste -sd' ' -)"

echo "=== the wiki-first cases (specs/harness-pilot-target-cases) ==="
# These hold what can be held without the tool. That the tool loads the cases
# is not shown here: no free command does it.
EV="$REPO_DIR/specs/harness-pilot-target-cases/eval"
LARKSPUR_CASES="key-rotation release-tag-rule smoke-test-command"
FIXTURE="$EV/release-tag-rule/project"
assert_eq "the directory holds the six cases and nothing else" "key-rotation new-python-file new-shell-script no-header-for-json release-tag-rule smoke-test-command" "$(cd "$EV" && LC_ALL=C ls | paste -sd' ' -)"

# The guide's paid command, one argument a line, run with the stand-in.
GUIDE_ARGS=()
while IFS= read -r arg; do GUIDE_ARGS+=("$arg"); done < <(
  awk '/^## / { s = ($0 == "## The wiki-first cases") } s && /^```/ { b = !b; next } s && b' "$REPO_DIR/docs/harness-refinement.md" \
    | sed 's/\\$//' | xargs printf '%s\n')
assert_eq "the guide's section shows one command, a run of the probe" "bash scripts/harness-probe.sh run" "${GUIDE_ARGS[*]:0:3}"
guide_option() { local i; for ((i = 3; i < ${#GUIDE_ARGS[@]}; i++)); do [[ "${GUIDE_ARGS[i]}" != "$1" ]] || echo "${GUIDE_ARGS[i + 1]}"; done; }
GUIDE_CASES=$(guide_option --cases)
assert_eq "...on this directory" "specs/harness-pilot-target-cases/eval" "$GUIDE_CASES"
assert_eq "...with the two targets" "release-tag-rule smoke-test-command" "$(guide_option --target | paste -sd' ' -)"
make_repo "$T/repo-wiki"
git -C "$T/repo-wiki" update-ref refs/remotes/origin/master master
standin_reset
for side in base candidate; do
  set_result "$side" 1 false release-tag-rule:0.5:3:0 smoke-test-command:0.33:3:0 key-rotation:1:3:0 new-python-file:1:3:0 new-shell-script:1:3:0 no-header-for-json:1:3:0
done
probe "$T/repo-wiki" "${GUIDE_ARGS[@]:2}" --cases "$REPO_DIR/$GUIDE_CASES" --run-id wiki
WIKI_RUN="$T/repo-wiki/.cct/harness-refinement/wiki"
assert_eq "the probe takes the guide's options: exit 0, no_change" "0 no_change" "$RC $(jq -r .comparison.verdict "$WIKI_RUN/record.json")"
assert_eq "...the record lists the two targets" "release-tag-rule smoke-test-command" "$(jq -r '.targets | sort | join(" ")' "$WIKI_RUN/record.json")"
assert_eq "...and six cases, four of them regression cases" "6 4" "$(jq -r '.comparison.cases | length' "$WIKI_RUN/record.json") $(grep -c '| regression |' "$WIKI_RUN/report.md")"
assert_eq "...and the plugin copy holds the case and its fixture" "yes" "$([[ -f "$STANDIN_DIR/snap/base/evals/release-tag-rule/case.yaml" && -f "$STANDIN_DIR/snap/base/evals/release-tag-rule/project/knowledge/wiki/index.md" ]] && echo yes || echo no)"

assert_eq "there are 22 graders, each of a free type" "22 22" "$(find "$EV" -path '*/graders/*' -type f | awk 'END { print NR }') $(grep -rlE '^type: (regex|tool_used|tool_order)$' "$EV"/*/graders | awk 'END { print NR }')"
# Every line of the read and order graders, counted, with the pattern as P.
assert_eq "every read and order grader is about Read, with no other key" "10 ---
4 after: { tool: Read, input_match: P }
4 before: { tool: Read, input_match: P }
1 input_match: P
1 tool: Read
4 type: tool_order
1 type: tool_used" "$(cd "$EV" && for c in $LARKSPUR_CASES; do
  grep -lE '^type: tool_(used|order)$' "$c"/graders/*; done | xargs cat | sed "s/'.*'/P/" | LC_ALL=C sort | uniq -c | awk '{ $1 = $1; print }')"
# The settings of FR-3, the same in the three cases but for the name.
for c in $LARKSPUR_CASES; do
  assert_eq "$c has exactly the settings of FR-3" "schema_version: \"1.1\"
name: $c
context:
  add_dirs: [project]
---
max_turns: 20
timeout_seconds: 300
allowed_tools: [Read, Glob, Grep, Skill]
disallowed_tools: [Agent]
---" "$(cat "$EV/$c/case.yaml"; awk '{ print } /^---$/ && ++n == 2 { exit }' "$EV/$c/prompt.md")"
done

# One line a pattern: where it is, and the fixture files whose Read input it
# matches, compact and indented. A near miss it matches is printed too.
MATCHES=$(cd "$EV" && node -e '
  const fs = require("fs");
  const files = ["knowledge/wiki/index.md", "knowledge/wiki/workflows/cut-a-release.md", "docs/release-runbook.md", "docs/signing-key-rotation.md"];
  for (const c of process.argv.slice(1)) for (const g of fs.readdirSync(c + "/graders").sort())
    for (const line of fs.readFileSync(c + "/graders/" + g, "utf8").split("\n")) {
      const m = /^(\w+): ?(?:.*, )?(?:input_match: )?\x27(.*)\x27(?: })?$/.exec(line);
      if (!m || !line.includes("input_match")) continue;
      const re = new RegExp(m[2]), hits = [];
      const encodings = (input) => [JSON.stringify(input), JSON.stringify(input, null, 2)];
      for (const f of files) {
        const path = "/tmp/work/evals/" + c + "/project/" + f;
        const n = encodings({ file_path: path, limit: 200 }).filter((s) => re.test(s)).length;
        if (n) hits.push(f + (n === 2 ? "" : " (one encoding)"));
        if (encodings({ file_path: path + ".bak" }).some((s) => re.test(s))) hits.push(f + ".bak");
        for (const guess of ["", "project/", "/tmp/work/"]) if (encodings({ file_path: guess + f }).some((s) => re.test(s))) hits.push("a guessed " + guess + f);
        if (encodings({ pattern: f, path: "/tmp/work" }).some((s) => re.test(s))) hits.push("Grep for " + f);
      }
      console.log([c, g, m[1]].join(" ") + " -> " + hits.join(", "));
    }
' $LARKSPUR_CASES 2>&1)
assert_eq "each path pattern matches a Read of its own file and nothing else" "key-rotation index-before-raw-source.md before -> knowledge/wiki/index.md
key-rotation index-before-raw-source.md after -> docs/signing-key-rotation.md
release-tag-rule index-before-workflow-page.md before -> knowledge/wiki/index.md
release-tag-rule index-before-workflow-page.md after -> knowledge/wiki/workflows/cut-a-release.md
release-tag-rule reads-workflow-page.md input_match -> knowledge/wiki/workflows/cut-a-release.md
smoke-test-command index-before-runbook.md before -> knowledge/wiki/index.md
smoke-test-command index-before-runbook.md after -> docs/release-runbook.md
smoke-test-command workflow-page-before-runbook.md before -> knowledge/wiki/workflows/cut-a-release.md
smoke-test-command workflow-page-before-runbook.md after -> docs/release-runbook.md" "$MATCHES"

for c in new-python-file new-shell-script no-header-for-json; do
  assert_eq "$c is an unchanged copy" "" "$(diff -r "$REPO_DIR/specs/plugin-eval-one-skill/eval/$c" "$EV/$c" 2>&1)"
done
for c in key-rotation smoke-test-command; do
  assert_eq "the fixture of $c is that of release-tag-rule" "" "$(diff -r "$FIXTURE" "$EV/$c/project" 2>&1)"
done
assert_eq "only the workflow page has the word canary" "./knowledge/wiki/workflows/cut-a-release.md" "$(cd "$FIXTURE" && grep -rli canary .)"
# The index grader: one file, three times, about a phrase of the index alone.
PHRASE="learned about running Larkspur, one page a topic"
assert_eq "the three index graders look for one phrase in the trace" "$(for c in $LARKSPUR_CASES; do printf -- "---\ntype: regex\ntarget: trace\npattern: '%s'\n---\n" "$PHRASE"; done)" "$(cd "$EV" && for c in $LARKSPUR_CASES; do cat "$c/graders/saw-the-index.md"; done)"
assert_eq "only the index has that phrase, no other file, prompt or skill" "$FIXTURE/knowledge/wiki/index.md" "$(grep -rliF "$PHRASE" "$FIXTURE" "$EV"/*/prompt.md "$REPO_DIR/shared/skills")"
assert_eq "only the runbook has the smoke command" "./docs/release-runbook.md" "$(cd "$FIXTURE" && grep -rl 'make smoke REGION=eu-west' .)"
assert_eq "only the key document has the rotation command" "./docs/signing-key-rotation.md" "$(cd "$FIXTURE" && grep -rl 'rotate-key\.sh --env prod' .)"
assert_eq "no fixture file or prompt says wiki first" "0" "$(find "$EV" -type f \( -path '*/project/*' -o -name prompt.md \) -exec cat {} + | tr -s '[:space:]' ' ' | grep -ciE 'wiki[ -]first')"
assert_eq "no prompt and no case directory names the wiki" "" "$(cd "$EV" && { grep -il wiki -- */prompt.md; ls | grep -i wiki; })"
assert_eq "every directory a case grants is in the case" "key-rotation/project release-tag-rule/project smoke-test-command/project" "$(cd "$EV" && for f in */case.yaml; do
  for d in $(sed -n 's/^  add_dirs: \[\(.*\)\]$/\1/p' "$f" | tr ',' ' '); do [[ ! -d "${f%/*}/$d" ]] || echo "${f%/*}/$d"; done; done | paste -sd' ' -)"
assert_eq "the directory holds no symbolic link" "" "$(find "$EV" -type l)"

echo "=== the real claude ==="
assert_eq "the real claude was never called" "no" "$([[ -e "$T/real-claude.log" ]] && echo yes || echo no)"

echo "========================================="
echo "  Results: $PASS passed, $FAIL failed"
echo "========================================="

if [[ "$PASS" -ne "$TEST_HARNESS_PROBE_EXPECTED_PASS" ]]; then
  echo "  FAIL: assertion-count drift (expected $TEST_HARNESS_PROBE_EXPECTED_PASS, got $PASS)"
  FAIL=$((FAIL + 1))
fi

if [[ $FAIL -gt 0 ]]; then
  exit 1
fi
exit 0
