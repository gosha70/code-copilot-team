#!/usr/bin/env bash
# Save an arm's working tree every ten minutes, where the arm cannot see it.
#
#   save-trees.sh WORK_DIR STORE_DIR [SECONDS]
#
# Run by the harness, as another user than the arm, from the start of an attempt to its end. Every state is a commit
# in a bare repository under STORE_DIR; the working tree gets no file and its own .git is not touched. The report's
# section 3 looks through these states for the first one in which a checklist item holds.
#
# What a state holds: the product's source, as a person would commit it. Left out, in every arm alike:
#   - what the tree's own .gitignore leaves out;
#   - .git, dependency and build directories (node_modules, .venv, venv, __pycache__, target, dist, build);
#   - settings with real values (.env, .env.local, .env.*.local, .env.dev*, .env.prod*, .env.stag*, .env.test*;
#     .env.example and the like stay);
#   - databases and logs (*.db, *.sqlite, *.sqlite3, *.log).
#
# An interval that could not be saved is never passed off as saved: the store gets a commit "FAILED ..." that changes
# no file, a line in STORE_DIR/failed.log, and the command ends with status 1 when it is stopped.
set -uo pipefail

work=${1:?the arm\'s working directory}
store=${2:?a directory outside it}
every=${3:-600}

case "$(realpath -m "$store")/" in
  "$(realpath "$work")"/*) echo "the store must be outside the working directory" >&2; exit 2 ;;
esac

git init --quiet --bare "$store/states.git" || exit 2
failed=0
g() { GIT_DIR="$store/states.git" GIT_WORK_TREE="$work" git -c user.name=harness -c user.email=harness@localhost "$@"; }
leave_out=()
for name in .git node_modules .venv venv __pycache__ target dist build \
            .env .env.local '.env.*.local' '.env.dev*' '.env.prod*' '.env.stag*' '.env.test*' \
            '*.db' '*.sqlite' '*.sqlite3' '*.log'; do
  leave_out+=(":(exclude,glob)**/$name" ":(exclude,glob)**/$name/**")
done
save() {
  local now err
  now=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  if err=$(g add --all -- . "${leave_out[@]}" 2>&1) && err=$(g commit --quiet --allow-empty -m "state $now" 2>&1); then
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
