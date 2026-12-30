#!/usr/bin/env python3
# Lines that each arm added, average per task, from the diff.patch files here.
# Only the six tasks that every arm attempted. Generated files (the front end's
# API client, openapi.json, CCT's automation.json) are not counted.

import collections
from pathlib import Path

TASKS = ("T7", "T10", "T8", "T1", "T4", "T9")
GENERATED = ("/src/client/", "openapi.json", "automation.json")


def kind(path: str) -> str:
    if path.endswith(".md"):
        return "documents"
    if "/tests/" in path or ".spec." in path:
        return "tests"
    return "generated" if any(part in path for part in GENERATED) else "product code"


added: dict = collections.defaultdict(collections.Counter)
for patch in sorted(Path(__file__).parent.glob("attempts/*/run/*/*/*/diff.patch")):
    _, task, _, arm = patch.relative_to(Path(__file__).parent / "attempts").parts[0].rsplit("-s", 1)[0].split("-", 3)
    if task not in TASKS:
        continue
    current = ""
    for line in patch.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("+++ "):
            current = kind(line[4:].split("\t")[0])
        elif line.startswith("+"):
            added[arm][current] += 1

for name in ("product code", "tests", "documents"):
    print(name + ": " + ", ".join(f"{arm} {added[arm][name] / len(TASKS):.0f}" for arm in ("plain", "plain-recheck", "cct")))
