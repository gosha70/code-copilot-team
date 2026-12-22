#!/usr/bin/env bash
# cct-home.sh — the one place that knows where CCT keeps a user's files (#411).
#
# The home is ${CCT_HOME:-~/.cct}, and nothing else is read or written. An
# entry left in the old home ~/.code-copilot-team and absent from the home is
# UNMIGRATED (#594): a command that needs it, or would create it, stops with
# cct_home_unmigrated_note instead, so a new file never shadows the old one.
# Nothing here moves a file: `cct home migrate` is the only mover, and it
# never overwrites.
#
# Installed scripts that run without a checkout (the harness-stamp hook,
# the claude-code launcher, pi-code) carry a verbatim copy of the block between the markers below;
# tests/test-shared-structure.sh keeps every copy identical to this file.
#
# bash 3.2; no dependencies.

# >>> cct-home resolver (verbatim copies: adapters/claude-code/.claude/hooks/harness-stamp.sh, adapters/claude-code/claude-code, adapters/pi/bin/pi-code)
CCT_HOME_DEFAULT_REL=".cct"
CCT_HOME_LEGACY_REL=".code-copilot-team"   # no longer read: named in messages, and moved by `cct home migrate`

cct_home() {  # -> the home directory (it may not exist yet)
  printf '%s\n' "${CCT_HOME:-$HOME/$CCT_HOME_DEFAULT_REL}"
}

_cct_home_present() {  # <path>: true if the entry exists, a dangling symlink included
  [[ -e "$1" || -L "$1" ]]
}

cct_home_path() {  # <relative> -> the path to read, write, or create
  printf '%s\n' "$(cct_home)/$1"
}

cct_home_unmigrated() {  # <path> -> the old path of the entry it belongs to; 1 and no output if that entry needs no migrate
  # The TOP-LEVEL ENTRY decides: pi/audit.log is unmigrated while pi/ is only
  # in the old home, so nothing may create ~/.cct/pi and shadow it. A path
  # outside the home (a CCT_* override) is never unmigrated.
  local home entry
  [[ -z "${CCT_HOME:-}" ]] || return 1
  home="$(cct_home)"
  [[ "$1" == "$home"/?* ]] || return 1
  entry="${1#"$home"/}"; entry="${entry%%/*}"
  _cct_home_present "$home/$entry" && return 1
  _cct_home_present "$HOME/$CCT_HOME_LEGACY_REL/$entry" || return 1
  printf '%s\n' "$HOME/$CCT_HOME_LEGACY_REL/$entry"
}

cct_home_unmigrated_note() {  # <path> -> the one message for an unmigrated entry; 1 and no output otherwise
  local old
  old="$(cct_home_unmigrated "$1")" || return 1
  printf '%s\n' "${old##*/} is still in the old home, at $old, which CCT no longer reads. Move it with: cct home migrate"
}

cct_home_legacy_hits() {  # -> the unmigrated entries, one per line
  [[ -z "${CCT_HOME:-}" && -d "$HOME/$CCT_HOME_LEGACY_REL" ]] || return 0
  local entry name
  for entry in "$HOME/$CCT_HOME_LEGACY_REL"/* "$HOME/$CCT_HOME_LEGACY_REL"/.[!.]* "$HOME/$CCT_HOME_LEGACY_REL"/..?*; do
    _cct_home_present "$entry" || continue
    name="${entry##*/}"
    case "$name" in .cct-migrate-aside.*) continue ;; esac   # set aside by an interrupted migrate; cct home reports it
    _cct_home_present "$HOME/$CCT_HOME_DEFAULT_REL/$name" || printf '%s\n' "$name"
  done
  return 0
}
# <<< cct-home resolver
