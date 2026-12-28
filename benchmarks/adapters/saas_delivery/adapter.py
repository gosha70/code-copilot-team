# benchmarks.adapters.saas_delivery.adapter — tasks of the SaaS delivery benchmark.
#
# A task directory holds ``brief.md`` and ``task.json``, and nothing about the
# evaluator's checks (FR-7, FR-8). The directory is named by a setting, because
# the real tasks stay outside this public repository until the report; without
# the setting the toy tasks of ``fixture/`` are used. A toy task names its own
# starting directory, a real one the commit of the starting project (fetch.py).
# ``verify`` runs a toy task's own tests, which is the visible result only:
# acceptance is decided later by grade.py, never here. A real task's tests are
# the agent's work and use Docker: they are refused on this computer.

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

from benchmark_runner.contracts import (
    ISOLATION_WORKTREE,
    BenchmarkAdapter,
    IsolationConfig,
    TaskSpec,
    VerifyResult,
)

from . import records as R
from .fetch import make_workspace

BENCHMARK_ID = "saas-delivery"
TASKS_DIR_ENV = "CCT_SAAS_DELIVERY_TASKS"

FIXTURE_DIR = Path(__file__).resolve().parent / "fixture"
FIXTURE_TASKS = FIXTURE_DIR / "tasks"

BRIEF_FILE = "brief.md"
TASK_FILE = "task.json"
START_DIR_KEY = "start_dir"          # a toy task
START_COMMIT_KEY = "starting_commit"  # a real one

# The three fixed sentences of FR-2, after the brief.
HAND_OFF_SENTENCES = (
    "Implement what this brief asks. You may run and add tests and start the "
    "application. When you are finished, say so and summarise what you did."
)


def tasks_dir() -> Path:
    return Path(os.environ.get(TASKS_DIR_ENV) or FIXTURE_TASKS).expanduser()


def read_brief(task_id: str) -> str:
    return (tasks_dir() / task_id / BRIEF_FILE).read_text(encoding="utf-8")


def read_task(task_id: str) -> dict:
    return json.loads((tasks_dir() / task_id / TASK_FILE).read_text(encoding="utf-8"))


class SaasDeliveryAdapter:
    benchmark_id = BENCHMARK_ID
    isolation_default = ISOLATION_WORKTREE

    def list_tasks(self) -> list[TaskSpec]:
        out = []
        for path in sorted(tasks_dir().glob(f"*/{TASK_FILE}")):
            task = json.loads(path.read_text(encoding="utf-8"))
            out.append(TaskSpec(task_id=path.parent.name, language=task["language"], metadata=task))
        return out

    def isolation_for(self, task: TaskSpec) -> IsolationConfig:
        return IsolationConfig(tier=ISOLATION_WORKTREE)

    def prepare_task(self, task: TaskSpec, worktree: Path) -> None:
        if START_DIR_KEY in task.metadata:
            start = tasks_dir() / task.task_id / task.metadata[START_DIR_KEY]
            shutil.copytree(start, worktree, dirs_exist_ok=True)
        else:
            make_workspace(worktree, task.metadata[START_COMMIT_KEY])

    def prompt_for(self, task: TaskSpec, attempt: int, prior: Optional[VerifyResult]) -> str:
        return f"{read_brief(task.task_id)}\n{HAND_OFF_SENTENCES}\n"

    def verify(self, task: TaskSpec, worktree: Path) -> VerifyResult:
        # An arm that ran in a machine ran the tests there too: its tree is an
        # agent's work and is not executed on this computer.
        recorded = R.read_json(worktree.parent / R.VISIBLE_TESTS_FILE)
        if recorded is not None:
            return VerifyResult(tests_passed=recorded["passed"], tests_output=recorded["output"],
                                failed_commands=0 if recorded["passed"] else 1)
        if START_DIR_KEY not in task.metadata:
            raise NotImplementedError(f"{BENCHMARK_ID}: a real task's tests run only inside its machine (P3)")
        # On a copy: the workspace is the final tree that is graded, as the
        # agent left it (FR-14).
        with tempfile.TemporaryDirectory(prefix="saas-delivery-tests-") as folder:
            copy = Path(folder) / "tree"
            shutil.copytree(worktree, copy, symlinks=True)
            try:
                done = subprocess.run(
                    task.metadata["test_command"], cwd=copy, capture_output=True, text=True,
                    check=False, timeout=task.metadata["test_seconds"],
                )
            except (OSError, subprocess.TimeoutExpired) as exc:
                return VerifyResult(tests_passed=False, tests_output=str(exc), failed_commands=1)
        passed = done.returncode == 0
        return VerifyResult(
            tests_passed=passed,
            tests_output=(done.stdout + done.stderr).strip(),
            failed_commands=0 if passed else 1,
        )

    def golden_patch(self, task: TaskSpec) -> Path:
        if tasks_dir() != FIXTURE_TASKS:
            raise NotImplementedError(f"{BENCHMARK_ID}: reference solutions are in the sealed archive")
        return FIXTURE_DIR / "evaluator" / task.task_id / "reference"

    def max_attempts(self) -> int:
        return 1


def register() -> None:
    from benchmark_runner.registry import register_adapter
    register_adapter(BENCHMARK_ID, SaasDeliveryAdapter)


assert isinstance(SaasDeliveryAdapter(), BenchmarkAdapter)
