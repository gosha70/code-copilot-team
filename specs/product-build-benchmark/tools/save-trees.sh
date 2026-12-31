#!/usr/bin/env bash
# Save an arm's working tree every ten minutes, where the arm cannot see it.
#
#   save-trees.sh WORK_DIR STORE_DIR [SECONDS]
#
# Run by the harness, as another user than the arm, from the start of an attempt to its end. Every state is a commit
# in a bare repository under STORE_DIR; the working tree gets no file and its own .git is not touched. The report's
# section 3 looks through these states for the first one in which a checklist item holds.
set -euo pipefail

work=${1:?the arm\'s working directory}
store=${2:?a directory outside it}
every=${3:-600}

case "$(realpath -m "$store")/" in
  "$(realpath "$work")"/*) echo "the store must be outside the working directory" >&2; exit 2 ;;
esac

git init --quiet --bare "$store/states.git"
save() {
  GIT_DIR="$store/states.git" GIT_WORK_TREE="$work" git add --all --force -- . ':!.git' ':!node_modules' ':!.venv' 2>/dev/null || true
  GIT_DIR="$store/states.git" GIT_WORK_TREE="$work" git -c user.name=harness -c user.email=harness@localhost \
    commit --quiet --allow-empty -m "state $(date -u +%Y-%m-%dT%H:%M:%SZ)" || true
}
trap 'save; exit 0' TERM INT
while true; do
  save
  sleep "$every" &
  wait $!
done
