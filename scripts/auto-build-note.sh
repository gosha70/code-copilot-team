#!/usr/bin/env bash
# auto-build-note.sh — leave a note for a running auto-build (#575).
#
#   auto-build-note.sh <feature-id> "<text>"      (what `cct run note` runs)
#
# Writes one note into the run's guidance inbox,
# <project>/<CCT_AUTOBUILD_DIR, default .cct/auto-build>/<feature-id>/inbox/.
# The driver reads it when the next phase's build session starts, and gives
# it to that phase's sessions and reviewers as advice. This starts no session
# and calls no launcher. The project is CCT_PROJECT_DIR, else the git top
# level of the current directory.
#
# Exit 0 written, 1 refused, 2 usage. A refusal writes nothing.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=lib/run-guidance.sh
source "$SCRIPT_DIR/lib/run-guidance.sh"

USAGE='usage: cct run note <feature-id> "<text>"'
refuse() { echo "cct run note: $1" >&2; exit 1; }

if [[ $# -ne 2 || -z "$1" ]]; then
    echo "$USAGE$([[ $# -gt 2 ]] && echo " (the note is one argument: quote it)")" >&2
    exit 2
fi
FEATURE_ID="$1" TEXT="$2"

[[ "$FEATURE_ID" =~ ^[A-Za-z0-9._-]+$ && "$FEATURE_ID" != "." && "$FEATURE_ID" != ".." ]] \
    || refuse "'$FEATURE_ID' is not a plain feature id (letters, digits, '.', '_', '-')"

if [[ -n "${CCT_PROJECT_DIR:-}" ]]; then
    PROJECT_DIR="$CCT_PROJECT_DIR"
else
    PROJECT_DIR=$(git rev-parse --show-toplevel 2>/dev/null) \
        || refuse "not inside a git project; run it from the project or set CCT_PROJECT_DIR"
fi
[[ -d "$PROJECT_DIR" ]] || refuse "the project $PROJECT_DIR is not a directory"

[[ -d "$PROJECT_DIR/specs/$FEATURE_ID" || -d "$PROJECT_DIR/specs/pitches/$FEATURE_ID" ]] \
    || refuse "no feature '$FEATURE_ID' in $PROJECT_DIR (neither specs/$FEATURE_ID/ nor specs/pitches/$FEATURE_ID/)"

[[ -n "${TEXT//[[:space:]]/}" ]] || refuse "the note is empty or only whitespace"

# The same ledger root as the driver.
AUTOBUILD_ROOT="${CCT_AUTOBUILD_DIR:-.cct/auto-build}"
LEDGER_DIR="$PROJECT_DIR/$AUTOBUILD_ROOT/$FEATURE_ID"
INBOX_REL="$AUTOBUILD_ROOT/$FEATURE_ID/$RG_INBOX_DIR"

# A note git does not ignore shows in the worktree, and a build commit could
# stage it. Both the temporary name and the note's name must be ignored.
for probe in "$INBOX_REL/.note.probe" "$INBOX_REL/probe$RG_NOTE_SUFFIX"; do
    rc=0; git -C "$PROJECT_DIR" check-ignore -q -- "$probe" 2>/dev/null || rc=$?
    if [[ "$rc" -eq 1 ]]; then
        refuse "git does not ignore $INBOX_REL/ in $PROJECT_DIR, so a note could be committed; ignore .cct/ (or $AUTOBUILD_ROOT/) first"
    elif [[ "$rc" -ne 0 ]]; then
        refuse "git cannot say whether $INBOX_REL/ is ignored in $PROJECT_DIR"
    fi
done

# The driver does not follow an inbox that is a symlink or not a directory,
# so a note written there would never be read.
case "$(rg_inbox_kind "$LEDGER_DIR")" in
    missing|directory) ;;
    *) refuse "$INBOX_REL is not a directory (a symlink or a file); the driver does not read it" ;;
esac

if [[ "$(jq -r '.guidance.enabled' "$LEDGER_DIR/state.json" 2>/dev/null || true)" == "false" ]]; then
    echo "cct run note: warning: this run does not read the inbox (its state.json records guidance.enabled: false)." >&2
    echo "The note is written, and waits for a run that reads the inbox." >&2
fi

NOTE=$(rg_write_note "$LEDGER_DIR" "$TEXT") || refuse "could not write the note into $INBOX_REL/"
echo "$NOTE"
echo "The driver reads it when the next phase's build session starts."
