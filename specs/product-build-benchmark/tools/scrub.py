#!/usr/bin/env python3
"""Make the copy of a product that an evaluator gets in pass 1 (rules: ../evaluation-sheet.md, "The scrub").

    scrub.py HANDED_OVER_DIR COPY_DIR

Copies the tree without what shows how it was made, and prints every file it left out and every line that still
names an arm or the harness. It changes no line: a person decides what to do with those.
"""
from __future__ import annotations

import fnmatch
import os
import re
import shutil
import sys

DIRECTORIES = {".git", ".claude", ".cct", ".cursor", ".codex", ".aider", "specs", "doc_internal", ".agents"}
FILES = ("CLAUDE.md", "CLAUDE.local.md", "AGENTS.md", "GEMINI.md", ".cursorrules", ".mcp.json")
# Documents only: "spec_helper.rb" and "spectrum.py" are code and stay.
DOCUMENTS = re.compile(r"^(plan|tasks|spec|review|notes|todo)([-_. ][^/]*)?(\.(md|txt|rst|adoc))?$", re.IGNORECASE)
CODE = re.compile(r"\.(?!md$|txt$|rst$|adoc$)[a-z0-9]+$", re.IGNORECASE)
NAMES = re.compile(r"\b(cct|code[- ]copilot[- ]team|claude|anthropic|plain-plan|cct-light|cct-robust|"
                   r"phase\s*\d+|task\s*[A-Z]?\d+(\.\d+)?|review round)\b", re.IGNORECASE)
NOT_BUILT = {"node_modules", ".venv", "venv", "__pycache__", "dist", "build", "target", ".next"}


def left_out(name: str, is_dir: bool) -> bool:
    if is_dir:
        return name in DIRECTORIES
    if any(fnmatch.fnmatchcase(name.upper(), pattern.upper()) for pattern in FILES):
        return True
    return bool(DOCUMENTS.match(name)) and not CODE.search(name)


def scrub(source: str, copy: str) -> tuple[list[str], list[str]]:
    """Returns the paths left out and the lines to look at, as "path:line: text"."""
    removed, mentions = [], []
    for folder, directories, files in os.walk(source):
        here = os.path.relpath(folder, source)
        for name in list(directories):
            if left_out(name, True):
                removed.append(os.path.normpath(os.path.join(here, name)) + "/")
                directories.remove(name)
            elif name in NOT_BUILT:
                directories.remove(name)  # built again from the copy; not listed
        os.makedirs(os.path.join(copy, here), exist_ok=True)
        for name in files:
            path = os.path.normpath(os.path.join(here, name))
            if left_out(name, False):
                removed.append(path)
                continue
            target = os.path.join(copy, path)
            shutil.copy2(os.path.join(folder, name), target, follow_symlinks=False)
            if os.path.islink(target):
                continue
            try:
                with open(target, encoding="utf-8") as handle:
                    for number, line in enumerate(handle, 1):
                        if NAMES.search(line):
                            mentions.append(f"{path}:{number}: {line.strip()[:120]}")
            except (UnicodeDecodeError, OSError):
                pass
    return sorted(removed), mentions


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        print(__doc__)
        return 2
    source, copy = argv
    if os.path.exists(copy) and os.listdir(copy):
        print(f"{copy} is not empty")
        return 2
    removed, mentions = scrub(source, copy)
    print(f"left out ({len(removed)}):")
    print("\n".join(f"  {path}" for path in removed))
    print(f"lines that name an arm or the harness, for a person to look at ({len(mentions)}):")
    print("\n".join(f"  {line}" for line in mentions))
    return 0


if __name__ == "__main__":
    sys.exit(main())
