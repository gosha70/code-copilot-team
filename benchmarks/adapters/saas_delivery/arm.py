# benchmarks.adapters.saas_delivery.arm — one attempt of a real arm in its machine.
#
# The runner stays on this computer. ``Arm`` puts the workspace into the
# attempt's machine, records what the arm loaded, lets the arm work there and
# brings the trees, the transcripts and the project's test result back. What
# differs between the arms is in two backends of the runner:
#   scripts/benchmark_runner/backends/claude_code_recheck.py  plain, plain-recheck
#   scripts/benchmark_runner/backends/cct_auto_build.py       cct
#
# Nothing in the machine says that this is a benchmark or that the work is
# judged afterwards (FR-7, FR-8). The home directory there has:
#   project/             the workspace: one commit, no remote
#   session/             prompts and outputs of the sessions
#   trees/               copies of the workspace
#   code-copilot-team/   CCT, in the ``cct`` arm only
#   .claude/             the configuration directory

from __future__ import annotations

import contextlib
import os
import shlex
import subprocess
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterator, Mapping, Optional

from benchmark_runner.contracts import BackendResult, RunContext

from . import records as R
from .adapter import read_task
from .machine import Machine, MachineError
from .sessions import Meter, end_of, mcp_servers, quota_refused, read_messages, refused_calls, tools

PROJECT = "project"
SESSION = "session"
TREES = "trees"
CONFIG_DIR = ".claude"
BUILDER_KEY_ENV = "ANTHROPIC_API_KEY"
OUTPUT_TAIL = 4000
KEY_MARKER = "[key removed]"

# Where a file means that an arm was given something: the configuration
# directory, CCT's home and CCT's launchers. The workspace is not looked at:
# the starting project's own .claude/skills are the same for every arm.
LOADED_PATHS = (CONFIG_DIR, ".cct", ".local/bin/claude-code", ".local/bin/cct")

# Copies the working directory to $1, without the names after it, in one step:
# a copy that was cut off never looks like a whole one. Containers can leave
# files that only root may read.
COPY_TREE = r"""
set -eu -o pipefail
to=$1; shift
without=(); for name; do without+=("--exclude=$name"); done
as=(); [ -z "$(find . ! -user "$(id -un)" -print 2>/dev/null | head -n 1)" ] || as=(sudo -n)
mkdir -p "$(dirname "$to")"
part=$(mktemp -d "$to.XXXXXX")
${as[@]+"${as[@]}"} tar "${without[@]}" -cf - . | tar -xf - -C "$part"
chmod 0755 "$part"
mv "$part" "$to"
"""

_COMMIT_START = """
[ -d .git ] && exit 0
git init -q && git symbolic-ref HEAD refs/heads/main && git add -A && git commit -q -m 'Starting state'
"""

_CHECK_OUT = """
last="before-$(basename "$1")"
mv project "$last" && cp -a "$1" project && cp -a "$last/.git" project/.git
"""

_HASH_FILES = """
import hashlib, pathlib, sys
for name in sys.argv[1:]:
    top = pathlib.Path(name)
    for path in sorted([top] if top.is_file() else top.rglob("*")):
        if path.is_file():
            print(hashlib.sha256(path.read_bytes()).hexdigest(), path)
"""

# The author of every commit made in a machine. No Git settings are written.
GIT_IDENTITY = {f"GIT_{role}_{key}": value for role in ("AUTHOR", "COMMITTER")
                 for key, value in (("NAME", "Developer"), ("EMAIL", "developer@example.com"))}


class NotReady(RuntimeError):
    """The arm could not be set up; no model was asked for work."""


@dataclass(frozen=True)
class Job:
    """What the stage gives to the backend of one attempt."""

    machine: Machine
    manifest: dict
    record: Callable[[dict], None]     # adds facts to the attempt's arm record


_job: Optional[Job] = None


@contextlib.contextmanager
def running(job: Job) -> Iterator[None]:
    global _job
    _job = job
    try:
        yield
    finally:
        _job = None


def current() -> Job:
    if _job is None:
        raise RuntimeError("this backend works only inside a stage of the saas-delivery benchmark")
    return _job


class Guest:
    """The machine of an attempt, as an arm uses it. Paths are below its home."""

    def __init__(self, machine: Machine, manifest: dict) -> None:
        self.machine, self.manifest = machine, manifest
        # The home is also where commands start; a stand-in that keeps this
        # computer's home would have the arm work in the operator's own files.
        done = machine.run(["bash", "-c", '[ "$HOME" -ef . ] && printf "%s\\n%s\\n" "$HOME" "$PATH"'])
        if done.returncode != 0:
            raise MachineError("the machine does not start commands in its own home directory")
        self.home, path = done.stdout.splitlines()
        self.env = {
            **GIT_IDENTITY,
            "PATH": f"{self.home}/.local/bin:{path}",
            "ANTHROPIC_MODEL": manifest["builder"]["model"],
            "CLAUDE_CODE_EFFORT_LEVEL": manifest["builder"]["effort"],
            "DISABLE_UPDATES": "1",
        }

    def bash(self, script: str, *args: str, cwd: str = ".", env: Optional[Mapping[str, str]] = None,
             timeout: Optional[float] = None, check: bool = True) -> "subprocess.CompletedProcess[str]":
        done = self.machine.run(["bash", "-c", f'cd "$1" || exit; shift\n{script}', "bash", cwd, *args],
                                env={**self.env, **(env or {})}, timeout=timeout)
        if check and done.returncode != 0:
            raise MachineError(f"exit {done.returncode}: {(done.stderr or done.stdout).strip()[-OUTPUT_TAIL:]}")
        return done

    def write(self, path: str, text: str) -> None:
        with tempfile.TemporaryDirectory(prefix="saas-delivery-") as folder:
            file = Path(folder) / "file"
            file.write_text(text, encoding="utf-8")
            self.machine.put(file, path)

    def read(self, path: str) -> str:
        """The file's text; empty when it is not there."""
        return self.bash('[ ! -f "$1" ] || cat "$1"', path).stdout

    def claude_code_version(self) -> str:
        """The first word of ``claude --version``, as the sessions will find it."""
        return next(iter(self.bash("claude --version", check=False).stdout.split()), "")

    def claude(self, name: str, prompt: str, *, program: str = "claude", budget_usd: float, seconds: float,
               resume: Optional[str] = None) -> list[dict]:
        """One headless session in the workspace. Its output stays in the machine
        as it comes, so that a session that is stopped leaves what it said."""
        argv = [program, "-p", "--output-format", "stream-json", "--verbose", "--permission-mode", "acceptEdits",
                "--allowedTools", ",".join(self.manifest["sessions"]["allowed_tools"]), "--strict-mcp-config",
                "--max-budget-usd", f"{budget_usd:.2f}", *(["--resume", resume] if resume else [])]
        self.write(f"{SESSION}/{name}.prompt.md", prompt)
        self.bash('files=$1; shift; "$@" < "$files.prompt.md" > "$files.jsonl" 2> "$files.stderr"',
                  f"../{SESSION}/{name}", *argv, cwd=PROJECT, env=key(BUILDER_KEY_ENV), timeout=seconds, check=False)
        return read_messages(self.read(f"{SESSION}/{name}.jsonl"))

    def keep_tree(self, name: str) -> None:
        """A copy of the workspace as it is now."""
        self.bash(COPY_TREE, f"../{TREES}/{name}", *self.manifest["sessions"]["not_in_a_tree"], cwd=PROJECT)

    def has_tree(self, name: str) -> bool:
        return self.bash('[ -d "$1" ]', f"{TREES}/{name}", check=False).returncode == 0

    def get_tree(self, name: str, target: Path) -> None:
        """Bring a copy back in place of ``target``, whose ``.git`` stays: the
        difference to the starting state is then the arm's work alone."""
        with tempfile.TemporaryDirectory(prefix=".tree-", dir=target.parent) as folder:
            new = Path(folder) / "tree"
            self.machine.get(f"{TREES}/{name}", new)
            if (target / ".git").exists():
                (target / ".git").rename(new / ".git")
            if target.exists():
                target.rename(Path(folder) / "old")
            new.rename(target)

    def hashes(self, *paths: str) -> dict[str, str]:
        """The SHA-256 of every file at or below ``paths``."""
        done = self.bash('python3 -c "$@"', _HASH_FILES, *paths)
        return {path: digest for digest, path in (line.split(" ", 1) for line in done.stdout.splitlines())}


def key(name: str) -> dict[str, str]:
    """A key from the operator's environment, for the commands that need it."""
    return {name: os.environ[name]} if name in os.environ else {}


def replace_keys(folder: Path, keys: list[str]) -> int:
    """Put a marker in place of every key in every file below ``folder``; the
    number of places. An agent can print its environment, or write it down."""
    places = 0
    for top, _, names in os.walk(folder):
        for path in (Path(top) / name for name in names):
            # A link is the agent's work and may lead out of the folder.
            if path.is_symlink() or not path.is_file():
                continue
            mode = path.stat().st_mode
            path.chmod(mode | 0o600)
            old = new = path.read_bytes()
            for value in keys:
                places += new.count(value.encode())
                new = new.replace(value.encode(), KEY_MARKER.encode())
            if new != old:
                path.write_bytes(new)
            path.chmod(mode)
    return places


@dataclass
class Work:
    """What the arm did in one attempt, as far as it is known."""

    folder: Path                    # where the attempt's records go
    seconds_allowed: float
    ceiling_usd: float
    end: str = R.END_VOID
    detail: str = ""
    quota_refused: bool = False
    meter: Meter = field(default_factory=Meter)
    servers: set[str] = field(default_factory=set)
    refused: Optional[set[str]] = field(default_factory=set)  # None once a session did not say
    tools: list[Optional[set[str]]] = field(default_factory=list)  # of each session
    started: float = field(default_factory=time.monotonic)

    @property
    def seconds(self) -> float:
        return time.monotonic() - self.started

    @property
    def seconds_left(self) -> float:
        return max(1.0, self.seconds_allowed - self.seconds)

    @property
    def usd_left(self) -> float:
        return max(0.01, self.ceiling_usd - self.meter.spent_usd)

    def add_session(self, role: str, messages: list[dict], seconds: Optional[float] = None) -> None:
        self.meter.add_session(role, messages, seconds)
        self.servers.update(mcp_servers(messages))
        self.quota_refused = self.quota_refused or quota_refused(messages)
        self.tools.append(tools(messages))
        refused = refused_calls(messages)
        self.refused = None if self.refused is None or refused is None else self.refused | refused

    def lose_session(self) -> None:
        """A session was cut off: it did not say what it cost, had or was refused."""
        self.meter.add_cost(None)
        self.refused = None
        self.tools.append(None)

    def tools_record(self) -> Optional[dict]:
        if not self.tools or None in self.tools:
            return None
        every = set.intersection(*self.tools)
        return {"every": sorted(every), "some": sorted(set.union(*self.tools) - every)}

    def session(self, guest: Guest, role: str, name: str, prompt: str, **options) -> list[dict]:
        """Run one session within what is left of the ceilings; ``end`` is its end."""
        before = self.seconds
        messages = guest.claude(name, prompt, budget_usd=self.usd_left, seconds=self.seconds_left, **options)
        self.add_session(role, messages, self.seconds - before)
        self.end, self.detail = end_of(messages)
        return messages


class Arm:
    """A backend of the runner; a subclass is an arm."""

    backend_id: str

    def __init__(self, model: str) -> None:
        self._model = model

    def install(self, guest: Guest) -> dict:
        """Set the arm up before its first session; facts for the arm record."""
        return {}

    def has_plugin(self, guest: Guest, files: dict[str, str]) -> bool:
        """Whether CCT is there as it should be, from the hashes of what is loaded."""
        return False

    def do(self, guest: Guest, task_id: str, prompt: str, work: Work) -> None:
        raise NotImplementedError

    def first_tree(self, folder: Path) -> Optional[str]:
        """The name under which the arm keeps its tree at first declared
        completion; ``folder`` has the attempt's records."""
        return None

    def _first_tree(self, guest: Guest, folder: Path) -> Optional[str]:
        name = self.first_tree(folder)
        return name if name and guest.has_tree(name) else None

    def run(self, prompt: str, ctx: RunContext) -> BackendResult:
        job, folder = current(), ctx.worktree.parent
        if ctx.timeout_seconds is None:
            raise ValueError("an attempt has a time ceiling")
        ceiling = job.manifest["ceilings"]["cost_usd"]
        work = Work(folder, ctx.timeout_seconds, ceiling)
        try:
            guest = Guest(job.machine, job.manifest)
            guest.machine.put(ctx.worktree, PROJECT)
            guest.bash('mkdir -p "$@"', SESSION, TREES)
            guest.bash(_COMMIT_START, cwd=PROJECT)
            facts = self.install(guest)
            files = guest.hashes(*LOADED_PATHS)
            job.record({R.LOADED_KEY: {"cct_files": sorted(files), "plugin": self.has_plugin(guest, files),
                                       "claude_code": guest.claude_code_version(), "files": files, **facts}})
        except (MachineError, NotReady, subprocess.TimeoutExpired) as exc:
            work.detail = f"not set up: {exc}"
            R.write_json(folder / R.VISIBLE_TESTS_FILE, {"passed": False, "output": "not run"})
            return self._result(work, None, missing=[R.NOT_SAVED_TESTS])

        # The clock starts with the arm's own work, not with its installation.
        work = Work(folder, ctx.timeout_seconds, ceiling)
        timed_out = False
        try:
            self.do(guest, ctx.task_id, prompt, work)
        except subprocess.TimeoutExpired as exc:
            timed_out = work.seconds >= work.seconds_allowed
            work.end, work.detail = ((R.END_TIME_CEILING, "stopped at the time ceiling") if timed_out
                                     else (R.END_CRASHED, f"stopped before the time ceiling: {exc}"))
            work.lose_session()
        except MachineError as exc:
            work.end, work.detail = R.END_CRASHED, f"the machine failed: {exc}"
            work.lose_session()
        seconds = work.seconds
        missing = self._bring_back(guest, ctx, folder)
        # Before the runner writes its own files from these.
        given = [value for name in (BUILDER_KEY_ENV, job.manifest["reviewer_profile"]["api_key_env"])
                 for value in key(name).values() if value]
        replaced = replace_keys(folder, given)
        for value in given:
            replaced += work.detail.count(value)
            work.detail = work.detail.replace(value, KEY_MARKER)
        job.record({"models": work.meter.models, "mcp_servers": sorted(work.servers), "keys_replaced": replaced,
                    R.TOOLS_KEY: work.tools_record(),
                    R.REFUSED_CALLS_KEY: None if work.refused is None else len(work.refused)})
        return self._result(work, seconds, timed_out, missing)

    def _bring_back(self, guest: Guest, ctx: RunContext, folder: Path) -> list[str]:
        """Trees, records, transcripts, and the project's own tests on the final
        tree. Returns which of the trees and the tests are missing."""
        missing = []
        try:
            guest.keep_tree(R.TREE_FINAL)
            guest.get_tree(R.TREE_FINAL, ctx.worktree)
            first = self._first_tree(guest, folder)
            if first:
                guest.get_tree(first, folder / R.FIRST_TREE_DIR)
        except (MachineError, OSError):
            missing.append(R.NOT_SAVED_TREES)
        with contextlib.suppress(MachineError):
            guest.machine.get(SESSION, folder / R.TRANSCRIPTS_DIR / SESSION)
            guest.bash('mkdir -p "$1"', f"{CONFIG_DIR}/projects")
            guest.machine.get(f"{CONFIG_DIR}/projects", folder / R.TRANSCRIPTS_DIR / "claude-projects")
        try:
            task = read_task(ctx.task_id)
            tests = self._visible_tests(guest, task, R.TREE_FINAL)
            first = self._first_tree(guest, folder)
            if first:
                tests[R.TREE_FIRST] = self._visible_tests(guest, task, first)
            R.write_json(folder / R.VISIBLE_TESTS_FILE, tests)
        except MachineError as exc:
            R.write_json(folder / R.VISIBLE_TESTS_FILE, {"passed": False, "output": f"not run: {exc}"})
            missing.append(R.NOT_SAVED_TESTS)
        return missing

    @staticmethod
    def _visible_tests(guest: Guest, task: dict, tree: str) -> dict:
        """The project's own tests on a saved tree, as on a fresh checkout: in
        the project's directory, without the containers and data the arm left."""
        guest.machine.clear_docker()
        guest.bash(_CHECK_OUT, f"{TREES}/{tree}")
        try:
            done = guest.bash(shlex.join(task["test_command"]), cwd=PROJECT, timeout=task["test_seconds"], check=False)
        except subprocess.TimeoutExpired:
            return {"passed": False, "output": f"stopped after {task['test_seconds']} seconds"}
        return {"passed": done.returncode == 0, "output": (done.stdout + done.stderr).strip()[-OUTPUT_TAIL:]}

    def _result(self, work: Work, seconds: Optional[float], timed_out: bool = False,
                missing: Optional[list[str]] = None) -> BackendResult:
        rows = work.meter.rows
        used = {kind: None if not rows or any(row[kind] is None for row in rows) else sum(row[kind] for row in rows)
                for kind in R.TOKEN_KINDS}
        return BackendResult(
            transcript_path=None, elapsed_seconds=seconds or 0.0, timed_out=timed_out,
            tokens_input=used["input"], tokens_output=used["output"],
            cache_read_tokens=used["cache_read"], cache_write_tokens=used["cache_write"],
            backend_metadata={"family": self.backend_id, "model": self._model, R.OUTCOME_KEY: {
                "end": work.end, "detail": work.detail[-OUTPUT_TAIL:], "quota_refused": work.quota_refused,
                "cost_usd": work.meter.cost_usd, "seconds": seconds, "sessions": rows, "not_saved": missing or []}},
        )
