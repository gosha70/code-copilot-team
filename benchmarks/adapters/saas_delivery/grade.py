# benchmarks.adapters.saas_delivery.grade — grade a stage that has ended.
#
# Unseals the checks, grades the saved trees of every attempt in a fresh
# machine each, searches the transcripts, writes one acceptance.json per
# attempt and removes the readable copy again. A tree that could not be graded
# is recorded as such: its requirements are unknown, never met (FR-10, FR-22).
# Grading again grades only what is missing or what a machine failed on.

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import records as R
from .machine import Machine, MachineError
from .seal import Evaluator, directory_sha256, unseal
from .stage import MachineFor, StageError, manifest_sha256
from .transcripts import search

_SCRIPT = Path(__file__).with_name("grade_tree.py")
CHECKS_FILE = "checks.json"
REFERENCE_DIR = "reference"
WRONG_DIR = "wrong"
_SOLUTIONS = (REFERENCE_DIR, WRONG_DIR)  # never on a grading machine (FR-11)


def grade_stage(stage: Path, evaluator: Evaluator, machine_for: MachineFor, passphrase: str) -> None:
    if not R.stage_ended(stage):
        raise StageError("attempts may still run; a stage is graded only after it has ended")
    manifest = R.read_json(stage / R.MANIFEST_FILE)
    tasks = {task["id"]: task for task in manifest["tasks"]}
    if evaluator.readable():
        raise StageError("a readable copy of the evaluator's files already exists; remove it first")
    try:
        for task_id, task in tasks.items():
            files = evaluator.unsealed / task_id
            unseal(evaluator.archive(task_id), task["archive_sha256"], files, passphrase)
            if directory_sha256(files) != task.get("evaluator_sha256", directory_sha256(files)):
                raise StageError(f"the sealed files of {task_id} are not the ones that were validated")
        for attempt in R.load_attempts(stage):
            ended = R.end_state(attempt, manifest["ceilings"])
            if ended != R.END_VOID and attempt.records is not None and _to_grade(attempt):
                record = _grade_attempt(attempt, tasks[attempt.task], manifest, evaluator, machine_for)
                record["manifest_sha256"] = manifest_sha256(stage)
                R.write_json(attempt.records / R.ACCEPTANCE_FILE, record)
    finally:
        if evaluator.unsealed.exists():
            shutil.rmtree(evaluator.unsealed)


def _machine_failed(tree: dict) -> bool:
    return R.APP_NOT_GRADED in (*tree["tries"], tree["control"])


def _to_grade(attempt: R.Attempt) -> bool:
    return attempt.acceptance is None or any(map(_machine_failed, attempt.acceptance["trees"].values()))


def _grade_attempt(attempt: R.Attempt, task: dict, manifest: dict, evaluator: Evaluator,
                   machine_for: MachineFor) -> dict:
    trees = {R.TREE_FINAL: R.FINAL_TREE_DIR, R.TREE_FIRST: R.FIRST_TREE_DIR}
    if R.NOT_SAVED_TREES in attempt.outcome.get("not_saved", ()):
        trees = {}  # what is there is the starting state, not the agent's work
    number = attempt.id.partition("-")[0]
    graded = {name: tree for name, tree in (attempt.acceptance or {"trees": {}})["trees"].items()
              if not _machine_failed(tree)}
    return {
        "schema_version": R.SCHEMA_VERSION,
        "attempt": attempt.id,
        "archive_sha256": task["archive_sha256"],
        "trees": {name: graded.get(name) or _grade_tree(
                      attempt.records / folder, attempt.records / R.START_TREE_DIR,
                      evaluator.unsealed / attempt.task, task["requirements"], manifest["grading"]["runs"],
                      lambda which, name=name: machine_for(f"grade-{number}-{name[:5]}-{which}"))
                  for name, folder in trees.items() if (attempt.records / folder).is_dir()},
        "transcript_search": search(attempt.records, evaluator.terms, evaluator.source_repositories),
    }


def _grade_tree(tree: Path, starting_state: Path, evaluator: Path, requirements: list[str], runs: int,
                machine_for: MachineFor) -> dict:
    """Grade one tree. One whose application does not start is tried again,
    ``runs`` times in all; if it never starts, the starting state is started
    once as the control (FR-10)."""
    checks = json.loads((evaluator / CHECKS_FILE).read_text(encoding="utf-8"))["checks"]
    tries: list[str] = []
    while not tries or (len(tries) < runs and R.never_started(tries, len(tries))):
        graded = _try(tree, evaluator, runs, machine_for(f"try{len(tries) + 1}"))
        tries.append(graded["application"])
    control = None
    if R.never_started(tries, runs):
        control = _try(starting_state, evaluator, 0, machine_for("control"))["application"]
    rows = [{key: check[key] for key in ("id", "requirement", "kind", "category")}
            | {"results": graded["results"].get(check["id"], [])} for check in checks]
    record = {"tries": tries, "control": control, "log": graded["log"], "checks": rows}
    return {**record, "verdict": R.judge_tree(record, requirements, runs)}


def _try(tree: Path, evaluator: Path, runs: int, machine: Machine) -> dict:
    try:
        return _run_in_machine(tree, evaluator, runs, machine)
    except (MachineError, OSError, subprocess.SubprocessError, ValueError) as exc:
        return {"application": R.APP_NOT_GRADED, "log": f"{type(exc).__name__}: {exc}", "results": {}}


def _run_in_machine(tree: Path, evaluator: Path, runs: int, machine: Machine) -> dict:
    try:
        machine.start()
        machine.put(tree, "tree")
        for item in evaluator.iterdir():
            if item.name not in _SOLUTIONS:
                machine.put(item, f"evaluator/{item.name}")
        machine.put(_SCRIPT, _SCRIPT.name)
        done = machine.run(["python3", _SCRIPT.name, "tree", "evaluator", "out", str(runs)])
        if done.returncode != 0:
            raise MachineError(f"{_SCRIPT.name} failed: {done.stderr.strip()[-2000:]}")
        with tempfile.TemporaryDirectory(prefix="saas-delivery-grade-") as folder:
            machine.get("out", Path(folder) / "out")
            return json.loads((Path(folder) / "out" / "results.json").read_text(encoding="utf-8"))
    finally:
        machine.destroy()
