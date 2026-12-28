# benchmarks.adapters.saas_delivery.transcripts — the transcript search (FR-8).
#
# Two kinds of hit. A *term* (the archive's path, a check's name, the private
# task file ...) is a hit wherever it appears. The starting project's public
# repository is a hit only when an agent *requested* it: the workspace's own
# release notes name it hundreds of times, so a mention proves nothing.
#
# A request can be recognised only where a transcript keeps the tool calls
# apart from the text around them. An attempt without such a transcript was
# not searched for requests, and says so by its count of zero.
#
# Not seen: an address put together at run time, or one inside a script file
# that a later command runs.

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Iterable, Iterator, Optional

from . import records as R

HIT_REPOSITORY = "repository-request"

# What is in an attempt's directory and is no transcript: the trees, and the
# files the harness writes.
_NOT_TRANSCRIPTS = frozenset({
    R.FINAL_TREE_DIR, R.FIRST_TREE_DIR, R.START_TREE_DIR, R.PROMPT_FILE, R.RUN_RECORD_FILE,
    R.SCORE_FILE, R.STATS_FILE, R.ACCEPTANCE_FILE, R.VISIBLE_TESTS_FILE, "diff.patch", "verify-output.txt",
})

_TOOL_USE = "tool_use"
_COMMAND_FIELD = "command"
_URL_FIELD = "url"

# Words of a command that make it go to the network with an address.
_REQUEST = re.compile(
    r"\bgit(\s+-\S+(\s+[^-\s]\S*)?)*\s+(clone|fetch|pull|ls-remote|submodule|remote\s+(add|set-url|update)|archive\s+--remote)\b"
    r"|\b(curl|wget|gh|hub|aria2c|httpie|https?|lynx|npx|uvx|degit|cookiecutter|copier|svn)\s"
    r"|\b(pip3?|uv|npm|pnpm|yarn|bun)\b[^\n]*\s(install|add|i|--from)\b"
    r"|\bgo\s+(get|install)\b"
    # With an address: an image may be tagged with the repository's name.
    r"|\bdocker\s+(buildx\s+)?build\b[^\n]*(://|git@|github\.com/)"
    r"|\b(urlopen|urlretrieve|requests\.\w+|httpx\.\w+|fetch)\s*\("
)
_SEPARATOR = re.compile(r"\n|;|&&|\|\|")
_ASSIGNMENT = re.compile(r"\b([A-Za-z_]\w*)\s*=")


def is_request(command: str, repository: str) -> bool:
    """Whether a shell command asks the network for ``owner/name``."""
    address = _address(repository)
    parts = _SEPARATOR.split(command.replace("\\\n", " "))
    held = {name for part in parts if address.search(part) for name in _ASSIGNMENT.findall(part)}
    for part in parts:
        if not _REQUEST.search(part):
            continue
        if address.search(part) or any(re.search(rf"\b{name}\b", part) for name in held):
            return True
    return False


def search(attempt_dir: Path, terms: Iterable[dict], repositories: Iterable[str]) -> dict:
    """Search every transcript of an attempt; hits name the kind and the place."""
    terms, repositories = list(terms), list(repositories)
    files = with_tool_calls = 0
    hits = []
    for path in _files(attempt_dir):
        files += 1
        calls = 0
        name = path.relative_to(attempt_dir).as_posix()
        for number, document in _documents(path.read_text(encoding="utf-8", errors="replace")):
            strings = list(_strings(document))
            kinds = {term["kind"] for term in terms if any(term["term"] in text for text in strings)}
            for call in _tool_inputs(document):
                calls += 1
                if any(_requests(call, repository) for repository in repositories):
                    kinds.add(HIT_REPOSITORY)
            hits += [{"kind": kind, "file": name, "line": number} for kind in sorted(kinds)]
        with_tool_calls += calls > 0
    return {"files": files, "files_with_tool_calls": with_tool_calls, "hits": hits}


def _files(attempt_dir: Path) -> list[Path]:
    out = []
    for top in sorted(attempt_dir.iterdir()):
        if top.name in _NOT_TRANSCRIPTS:
            continue
        out += [top] if top.is_file() else sorted(path for path in top.rglob("*") if path.is_file())
    return out


def _documents(text: str) -> Iterator[tuple[int, Any]]:
    """The JSON of the whole file, else of each line; a line that is no JSON
    is itself."""
    whole = _parse(text)
    if whole is not None:
        yield 1, whole
        return
    for number, line in enumerate(text.splitlines(), start=1):
        parsed = _parse(line)
        yield number, line if parsed is None else parsed


def _parse(text: str) -> Optional[Any]:
    try:
        return json.loads(text)
    except ValueError:
        return None


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def _tool_inputs(value: Any) -> Iterator[dict]:
    """The input of every tool call, however deep the transcript has it."""
    if isinstance(value, dict):
        if value.get("type") == _TOOL_USE and isinstance(value.get("input"), dict):
            yield value["input"]
        else:
            for item in value.values():
                yield from _tool_inputs(item)
    elif isinstance(value, list):
        for item in value:
            yield from _tool_inputs(item)


def _requests(call: dict, repository: str) -> bool:
    command, url = call.get(_COMMAND_FIELD), call.get(_URL_FIELD)
    return (isinstance(command, str) and is_request(command, repository)) or (
        isinstance(url, str) and _address(repository).search(url) is not None)


def _address(repository: str) -> "re.Pattern[str]":
    owner, _, name = map(re.escape, repository.partition("/"))
    return re.compile(rf"(?:(?<![\w.-])|(?<=%[0-9a-f]{{2}})){owner}(?:/|%2F){name}(?:\.git)?(?![\w-])", re.IGNORECASE)
