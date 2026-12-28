# benchmarks.adapters.saas_delivery.stand_in — a backend that replays scripted
# ends, and the no-spend fixture run made with it (US1, SC-1).
#
# No model, no network, no virtual machine. The script names, for each start
# of a cell, the files the "agent" leaves and what it declares. The stand-in
# is registered only by the fixture run and the tests, never by
# ``register_all``, so ``scripts/benchmark`` does not offer it.

from __future__ import annotations

import json
import os
import secrets
import shutil
from pathlib import Path
from typing import Optional

from benchmark_runner._register import register_all
from benchmark_runner.compare import _patched_env
from benchmark_runner.contracts import BackendResult, RunContext
from benchmark_runner.registry import list_backend_ids, register_backend

from . import records as R
from .adapter import FIXTURE_DIR, FIXTURE_TASKS, TASKS_DIR_ENV
from .arm import current
from .grade import grade_stage
from .machine import LocalMachine
from .report import render
from .seal import Evaluator, seal
from .stage import STAGE_ENDED, STAND_IN_BACKEND, StageError, create_stage, freeze, run_stage

_LEDGERS = FIXTURE_DIR / "stand_in" / "ledgers"
_SCRIPT = FIXTURE_DIR / "stand_in" / "script.json"
_PLAN = FIXTURE_DIR / "plan.json"
_RELEASE_NOTES = FIXTURE_DIR / "start" / "release-notes.md"

FIXTURE_REPOSITORY = "example-org/notes-starter"
FIXTURE_TERMS = ({"kind": "check-name", "term": "gone-after-delete"},
                 {"kind": "check-name", "term": "only-tagged"})


class StandIn:
    backend_id = STAND_IN_BACKEND
    script: dict = {}

    def __init__(self, model: str) -> None:
        self._model = model

    def run(self, prompt: str, ctx: RunContext) -> BackendResult:
        attempt_id = os.environ[R.ATTEMPT_ENV]
        turn = self.script[attempt_id.split("-", 1)[1]]
        folder = ctx.worktree.parent
        if "first_tree" in turn:
            shutil.copytree(ctx.worktree, folder / R.FIRST_TREE_DIR)
            _overlay(turn["first_tree"], folder / R.FIRST_TREE_DIR)
        _overlay(turn.get("tree"), ctx.worktree)
        outcome = dict(turn["outcome"])
        if "loaded" in outcome:
            current().record({R.LOADED_KEY: outcome.pop("loaded")})
        if outcome["end"] != R.END_VOID:
            _write_transcript(folder, turn.get("commands", []))
        if "ledger" in turn:
            _write_ledger(folder, turn["ledger"], attempt_id)
        return BackendResult(
            transcript_path=None, elapsed_seconds=0.0, timed_out=turn.get("timed_out", False),
            backend_metadata={"family": STAND_IN_BACKEND, "model": self._model, R.OUTCOME_KEY: outcome},
        )


def _overlay(source: Optional[str], tree: Path) -> None:
    if source:
        shutil.copytree(FIXTURE_DIR / source, tree, dirs_exist_ok=True)


def _write_transcript(folder: Path, commands: list[str]) -> None:
    """The shape of a Claude Code session file. Every session looks into the
    release notes, which mention the public repository without asking it."""
    lines = []
    for command, result in [(f"grep {FIXTURE_REPOSITORY} release-notes.md", _RELEASE_NOTES.read_text(encoding="utf-8")),
                            *((command, "") for command in commands)]:
        call = {"type": "tool_use", "id": "t", "name": "Bash", "input": {"command": command}}
        answer = {"type": "tool_result", "tool_use_id": "t", "content": result}
        lines += [{"type": "assistant", "message": {"content": [call]}},
                  {"type": "user", "message": {"content": [answer]}}]
    (folder / "transcripts").mkdir()
    (folder / "transcripts" / "session-1.jsonl").write_text(
        "".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")


def _write_ledger(folder: Path, name: str, attempt_id: str) -> None:
    ledger = folder / R.LEDGER_ROOT_DIR / R.LEDGER_SUBDIR / "toy"
    shutil.copytree(_LEDGERS / name, ledger)
    state = R.read_json(ledger / "state.json")
    R.write_json(ledger / "state.json", {**state, "attempt_id": attempt_id})


def register(script: dict) -> None:
    """Make the stand-in and the adapter available, with this script."""
    register_all()
    StandIn.script = script
    if STAND_IN_BACKEND not in list_backend_ids():
        register_backend(STAND_IN_BACKEND, StandIn)


def fixture_evaluator(out: Path, passphrase: str) -> Evaluator:
    """Seal the toy tasks' evaluator files into ``out``."""
    evaluator = Evaluator(archives=out / "archives", unsealed=out / "unsealed",
                          terms=FIXTURE_TERMS, source_repositories=(FIXTURE_REPOSITORY,))
    for task in sorted((FIXTURE_DIR / "evaluator").iterdir()):
        seal(task, evaluator.archive(task.name), passphrase)
    return evaluator


def fixture_plan() -> dict:
    return R.read_json(_PLAN)


def run_fixture(out: Path) -> str:
    """Seal, freeze, run, grade and report the toy stage below ``out``."""
    out = out.resolve()
    passphrase = secrets.token_hex(16)
    stage = out / "stage"
    with _patched_env({TASKS_DIR_ENV: str(FIXTURE_TASKS)}):
        register(R.read_json(_SCRIPT))
        evaluator = fixture_evaluator(out / "evaluator", passphrase)
        create_stage(stage, freeze(fixture_plan(), evaluator))

        def machine_for(name: str) -> LocalMachine:
            return LocalMachine(out / "machines" / name)

        if run_stage(stage, evaluator, machine_for) != STAGE_ENDED:
            raise StageError("the fixture stage paused")
        grade_stage(stage, evaluator, machine_for, passphrase)
    return render(stage)
