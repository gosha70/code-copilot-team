#!/usr/bin/env python3
"""Sort the steps of a Claude Code session file into kinds of work (see ../effort-record.md).

    python3 effort_ledger.py SESSION.jsonl [--role review]

Prints one line per kind: seconds, output tokens, steps. Reads only; calls nothing.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import PurePosixPath

KINDS = ("a person", "understanding", "checking", "repairing", "testing", "hand-over", "deciding", "building")
TEST_COMMAND = re.compile(
    r"(^|[\s;&|(])(pytest|vitest|jest|playwright|rspec|phpunit|"
    r"(npm|pnpm|yarn)\s+(run\s+)?test|go\s+test|cargo\s+test|mvn\s+.*\btest\b|gradlew?\s+.*\btest\b|"
    r"dotnet\s+test|make\s+test|python3?\s+-m\s+(pytest|unittest))"
)
TEST_NAME = re.compile(r"(^test_.*|.*_test\.[^.]+|.*\.(test|spec)\.[^.]+)$")
DOCUMENT = {".md", ".rst", ".txt", ".adoc"}
CHANGING = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


def is_test_file(path: str) -> bool:
    p = PurePosixPath(path)
    return bool({"test", "tests", "spec", "__tests__"} & set(p.parts[:-1])) or bool(TEST_NAME.match(p.name))


def kind_of_file(path: str) -> str:
    p = PurePosixPath(path)
    upper = p.name.upper()
    if is_test_file(path):
        return "testing"
    if upper.startswith(("README", "DEPLOY", "INSTALL")) or "deploy" in p.parts[:-1]:
        return "hand-over"
    if p.suffix.lower() in DOCUMENT or {"specs", ".cct", "docs"} & set(p.parts[:-1]):
        return "deciding"
    return "building"


def when(entry: dict) -> datetime | None:
    stamp = entry.get("timestamp")
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")) if stamp else None


def ledger(entries: list[dict], role: str = "") -> dict[str, dict[str, float]]:
    """Seconds, output tokens and steps per kind."""
    steps: list[dict] = []  # {kind or None, start, tokens, id}
    answers: dict[str, tuple[datetime | None, bool]] = {}
    for entry in entries:
        content = (entry.get("message") or {}).get("content")
        if entry.get("type") == "user" and isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and part.get("type") == "tool_result":
                    answers[part.get("tool_use_id", "")] = (when(entry), bool(part.get("is_error")))
    prompts: list[datetime] = []  # messages of a person, not answers of tools
    for entry in entries:
        content = (entry.get("message") or {}).get("content")
        told = isinstance(content, str) or (isinstance(content, list) and not any(
            isinstance(part, dict) and part.get("type") == "tool_result" for part in content))
        if entry.get("type") == "user" and told and when(entry):
            prompts.append(when(entry))
    red = False
    for entry in entries:
        if entry.get("type") != "assistant":
            continue
        message = entry.get("message") or {}
        calls = [p for p in message.get("content") or [] if isinstance(p, dict) and p.get("type") == "tool_use"]
        tokens = ((message.get("usage") or {}).get("output_tokens") or 0) / max(len(calls), 1)
        if not calls:
            steps.append({"kind": "checking" if role == "review" else None, "start": when(entry), "tokens": tokens})
            continue
        for call in calls:
            name, given = call.get("name", ""), call.get("input") or {}
            command = str(given.get("command", ""))
            path = str(given.get("file_path") or given.get("notebook_path") or "")
            answered, failed = answers.get(call.get("id", ""), (None, False))
            kind: str | None = None
            if role == "review":
                kind = "checking"
            elif name == "Bash" and re.search(r"(^|[\s;&|(])ask-customer\b", command):
                kind = "understanding"
                steps.append({"kind": kind, "start": when(entry), "tokens": tokens, "wait_until": answered})
                continue
            elif name == "Bash" and TEST_COMMAND.search(command):
                kind = "testing"
                red = failed
            elif name in CHANGING and path:
                kind = kind_of_file(path)
                if red and kind in ("building", "testing"):
                    kind = "repairing"
            elif name == "Bash":
                kind = "repairing" if red else "building"
            steps.append({"kind": kind, "start": when(entry), "tokens": tokens})
    result = {k: {"seconds": 0.0, "tokens": 0.0, "steps": 0} for k in KINDS}
    last = max((t for t in (when(e) for e in entries) if t), default=None)
    following = "hand-over"
    for index in range(len(steps) - 1, -1, -1):
        step = steps[index]
        if step["kind"] is None:
            step["kind"] = following
        following = step["kind"]
    for index, step in enumerate(steps):
        end = steps[index + 1]["start"] if index + 1 < len(steps) else last
        seconds = (end - step["start"]).total_seconds() if end and step["start"] else 0.0
        wait = step.get("wait_until")
        told = next((t for t in prompts if step["start"] and end and step["start"] < t <= end), None)
        if told:  # the agent had stopped and a person spoke: the wait is theirs, the rest is the next step's
            result["a person"]["seconds"] += (told - step["start"]).total_seconds()
            result["a person"]["steps"] += 1
            later = steps[index + 1]["kind"] if index + 1 < len(steps) else step["kind"]
            result[later]["seconds"] += (end - told).total_seconds()
            seconds = 0.0
        elif wait and step["start"] and end and step["start"] <= wait <= end:
            waited = (wait - step["start"]).total_seconds()
            result["a person"]["seconds"] += waited
            result["a person"]["steps"] += 1
            seconds -= waited
        result[step["kind"]]["seconds"] += max(seconds, 0.0)
        result[step["kind"]]["tokens"] += step["tokens"]
        result[step["kind"]]["steps"] += 1
    return result


def read(path: str) -> list[dict]:
    entries = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if line:
                entries.append(json.loads(line))
    return entries


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("session")
    parser.add_argument("--role", default="", help="'review' makes every step checking")
    args = parser.parse_args(argv)
    for kind, row in ledger(read(args.session), args.role).items():
        print(f"{kind:14} {row['seconds']:9.1f} s  {row['tokens']:9.0f} tokens  {row['steps']:4d} steps")
    return 0


if __name__ == "__main__":
    sys.exit(main())
