#!/usr/bin/env bash
# Save an arm's working tree every ten minutes, where the arm cannot see it.
#
#   save-trees.sh WORK_DIR STORE_DIR [SECONDS]
#
# Run by the harness, as another user than the arm, from the start of an attempt to its end. Every state is a commit
# in a bare repository under STORE_DIR; the working tree gets no file and its own .git is not touched. The report's
# section 3 looks through these states for the first one in which a checklist item holds.
#
# What a state holds: the product's source, as a person would commit it. The policy, the same in every arm:
#   left out  - what the tree's own .gitignore leaves out;
#             - .git, and dependency and build directories: node_modules, .venv, venv, __pycache__, target, dist,
#               build, .next, .cache, coverage;
#             - every settings file named .env or .env.<anything>;
#             - databases and their side files: *.db, *.db-*, *.sqlite, *.sqlite-*, *.sqlite3, *.sqlite3-*, *-wal,
#               *-shm, *-journal;
#             - what a running product writes: *.log, *.pid, *.sock.
#   kept      - of the .env files only the ones a product ships as a pattern: .env.example, .env.sample,
#               .env.template, .env.dist. They are added back after the rule above;
#             - everything else.
#
# An interval that could not be saved is never passed off as saved: the store gets a commit "FAILED ..." that changes
# no file, a line in STORE_DIR/failed.log, and the command ends with status 1 when it is stopped.
#
# The store must be outside the working tree. If either path cannot be resolved, nothing is written and the command
# ends with status 2.
set -uo pipefail

work=${1:?the arm\'s working directory}
store=${2:?a directory outside it}
every=${3:-600}

resolve() { python3 -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' "$1" 2>/dev/null; }
[ -d "$work" ] || { echo "the working directory does not exist: $work" >&2; exit 2; }
work_real=$(resolve "$work"); store_real=$(resolve "$store")
if [ -z "$work_real" ] || [ -z "$store_real" ]; then
  echo "a path could not be resolved; nothing was written" >&2; exit 2
fi
case "$store_real/" in
  "$work_real"/*) echo "the store must be outside the working directory" >&2; exit 2 ;;
esac
work=$work_real; store=$store_real

git init --quiet --bare "$store/states.git" || exit 2
failed=0
g() { GIT_DIR="$store/states.git" GIT_WORK_TREE="$work" git -c user.name=harness -c user.email=harness@localhost "$@"; }
leave_out=()
for name in .git node_modules .venv venv __pycache__ target dist build .next .cache coverage \
            .env '.env.*' '*.db' '*.db-*' '*.sqlite' '*.sqlite-*' '*.sqlite3' '*.sqlite3-*' '*-wal' '*-shm' '*-journal' \
            '*.log' '*.pid' '*.sock'; do
  leave_out+=(":(exclude,glob)**/$name" ":(exclude,glob)**/$name/**")
done
patterns() {  # the .env files a product ships as a pattern, outside the directories that are left out
  ( cd "$work" && find . \( -name .git -o -name node_modules -o -name .venv -o -name venv \) -prune -o -type f \
      \( -name .env.example -o -name .env.sample -o -name .env.template -o -name .env.dist \) -print0 )
}
save() {
  local now err
  now=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  if err=$(g add --all -- . "${leave_out[@]}" 2>&1) \
     && err=$(patterns | (cd "$work" && GIT_DIR="$store/states.git" GIT_WORK_TREE="$work" xargs -0 -r git add --) 2>&1) \
     && err=$(g commit --quiet --allow-empty -m "state $now" 2>&1); then
    return 0
  fi
  failed=1
  g reset --quiet 2>/dev/null   # nothing half-staged goes into the marker
  g commit --quiet --allow-empty -m "FAILED $now" 2>/dev/null
  printf '%s %s\n' "$now" "$(printf '%s' "$err" | tr '\n' ' ')" >> "$store/failed.log"
}
trap 'save; exit $failed' TERM INT
while true; do
  save
  sleep "$every" &
  wait $!
done
