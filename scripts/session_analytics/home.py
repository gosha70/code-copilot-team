"""The one place in Python that knows where CCT keeps a user's files (#411).

The home is ``${CCT_HOME:-~/.cct}``, and nothing else is read or written. An
entry left in the old home ``~/.code-copilot-team`` and absent from the home
is UNMIGRATED (#594): a command that needs it, or would create it, stops with
``unmigrated_note`` instead, so a new file never shadows the old one. Nothing
here moves a file: ``cct home migrate`` is the only mover.

Mirrors ``scripts/lib/cct-home.sh`` (bash) and
``adapters/pi/runtime/config/home.ts`` (TypeScript) rule for rule.
"""
from __future__ import annotations

import os
from pathlib import Path

ENV_HOME = "CCT_HOME"
HOME_DEFAULT_REL = ".cct"
MIGRATE_ASIDE_PREFIX = ".cct-migrate-aside."  # an entry `cct home migrate` set aside; reported there, never listed here
MIGRATE_STAGE_PREFIX = ".cct-migrate."  # a staging directory `cct home migrate` creates in the home
HOME_LEGACY_REL = ".code-copilot-team"  # no longer read: named in messages, and moved by `cct home migrate`


def cct_home() -> Path:
    """The home directory; it may not exist yet."""
    override = os.environ.get(ENV_HOME)
    return Path(override) if override else Path.home() / HOME_DEFAULT_REL


def legacy_home() -> Path:
    return Path.home() / HOME_LEGACY_REL


def _present(path: Path) -> bool:
    """True if the entry exists, a dangling symlink included (lexists)."""
    return os.path.lexists(path)


def cct_home_path(relative: str) -> Path:
    """The path to read, write or create ``relative`` at."""
    return cct_home() / relative


def unmigrated(path: Path) -> Path | None:
    """The old path of the entry ``path`` belongs to, while that entry is
    unmigrated; else None.

    The TOP-LEVEL entry decides: ``pi/audit.log`` is unmigrated while ``pi/``
    is only in the old home. A path outside the home (a ``CCT_*`` override)
    is never unmigrated.
    """
    if os.environ.get(ENV_HOME):
        return None
    home = cct_home()
    try:
        # Compare canonical paths: a relative path (resolved against the
        # working directory) or a symlinked temp root names the same entry.
        parts = Path(os.path.realpath(Path(path))).relative_to(
            Path(os.path.realpath(home))).parts
    except ValueError:
        return None
    if not parts or _present(home / parts[0]):
        return None
    old = legacy_home() / parts[0]
    return old if _present(old) else None


def unmigrated_note(path: Path) -> str | None:
    """The one message for an unmigrated entry, else None."""
    old = unmigrated(path)
    if old is None:
        return None
    return (f"{old.name} is still in the old home, at {old}, which CCT no longer reads. "
            f"Move it with: cct home migrate")


def legacy_hits() -> list[str]:
    """The unmigrated entries."""
    if os.environ.get(ENV_HOME):
        return []
    legacy = legacy_home()
    if not legacy.is_dir():
        return []
    home = cct_home()
    return sorted(
        p.name for p in legacy.iterdir()
        if not p.name.startswith(MIGRATE_ASIDE_PREFIX) and not _present(home / p.name)
    )
