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
INPUT_FIELDS = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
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
    # One answer of the model is one unit, however many entries the session file spreads it over: its calls share
    # its tokens and its time equally, so the result does not depend on how the file was written.
    answers_of_model: list[dict] = []
    by_id: dict = {}
    for entry in entries:
        if entry.get("type") != "assistant":
            continue
        message = entry.get("message") or {}
        key = message.get("id")
        group = by_id.get(key) if key else None
        if group is None:
            group = {"start": when(entry), "usage": message.get("usage") or {}, "calls": []}
            answers_of_model.append(group)
            if key:
                by_id[key] = group
        else:  # a later entry of the same answer may carry the usage, or a fuller count of it
            for field, value in (message.get("usage") or {}).items():
                if isinstance(value, (int, float)) and value > (group["usage"].get(field) or 0):
                    group["usage"][field] = value
        group["calls"] += [p for p in message.get("content") or [] if isinstance(p, dict) and p.get("type") == "tool_use"]
    for number, group in enumerate(answers_of_model):
        calls, usage, start = group["calls"], group["usage"], group["start"]
        share = max(len(calls), 1)
        tokens = (usage.get("output_tokens") or 0) / share
        read_in = {field: (usage.get(field) or 0) / share for field in INPUT_FIELDS}
        common = {"start": start, "tokens": tokens, "answer": number, "share": share, **read_in}
        if not calls:
            steps.append({"kind": "checking" if role == "review" else None, **common})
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
                steps.append({"kind": "understanding", "wait_until": answered, **common})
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
            steps.append({"kind": kind, **common})
    result = {k: {"seconds": 0.0, "tokens": 0.0, "steps": 0, **{f: 0.0 for f in INPUT_FIELDS}} for k in KINDS}
    last = max((t for t in (when(e) for e in entries) if t), default=None)
    following = "hand-over"
    for index in range(len(steps) - 1, -1, -1):
        step = steps[index]
        if step["kind"] is None:
            step["kind"] = following
        following = step["kind"]
    starts = [group["start"] for group in answers_of_model]
    waits: list[tuple] = []  # times a person was waited for; overlapping ones are counted once
    for index, step in enumerate(steps):
        # the answer's time runs to the next answer of the model, and is shared among the answer's calls
        end = starts[step["answer"] + 1] if step["answer"] + 1 < len(starts) else last
        whole = (end - step["start"]).total_seconds() if end and step["start"] else 0.0
        seconds = whole / step["share"]
        wait = step.get("wait_until")
        told = next((t for t in prompts if step["start"] and end and step["start"] < t <= end), None)
        if told:  # the agent had stopped and a person spoke: the wait is theirs, the rest is the next step's
            waits.append((step["start"], told))
            later = next((s["kind"] for s in steps[index + 1:] if s["answer"] > step["answer"]), step["kind"])
            result[later]["seconds"] += (end - told).total_seconds() / step["share"]
            seconds = 0.0
        elif wait and step["start"] and end and step["start"] <= wait <= end:
            waits.append((step["start"], wait))
            asking = [s.get("wait_until") for s in steps if s["answer"] == step["answer"] and s.get("wait_until")]
            # several questions in one answer wait side by side: the answer's own time starts when the last is answered
            seconds = max((end - max(asking)).total_seconds(), 0.0) / step["share"]
        result[step["kind"]]["seconds"] += max(seconds, 0.0)
        result[step["kind"]]["tokens"] += step["tokens"]
        for field in INPUT_FIELDS:
            result[step["kind"]][field] += step.get(field, 0.0)
        result[step["kind"]]["steps"] += 1
    covered_until = None
    for begin, finish in sorted(waits):
        if covered_until is None or begin > covered_until:
            result["a person"]["seconds"] += (finish - begin).total_seconds()
            covered_until = finish
        elif finish > covered_until:
            result["a person"]["seconds"] += (finish - covered_until).total_seconds()
            covered_until = finish
        result["a person"]["steps"] += 1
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
        print(f"{kind:14} {row['seconds']:9.1f} s  {row['steps']:5d} steps  tokens: {row['tokens']:9.0f} written, "
              f"{row['input_tokens']:9.0f} read, {row['cache_creation_input_tokens']:10.0f} cache written, "
              f"{row['cache_read_input_tokens']:11.0f} cache read")
    return 0


if __name__ == "__main__":
    sys.exit(main())
