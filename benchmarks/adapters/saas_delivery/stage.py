# benchmarks.adapters.saas_delivery.stage — freeze a stage and run it.
#
# ``freeze`` writes the manifest (FR-19): everything the stage fixes, with the
# hashes. ``run_stage`` starts the attempts one after another in the
# manifest's order (FR-17), keeps every one of them (FR-16) and stops for the
# owner by the rules of FR-18. It never looks at a result: nothing is graded
# until the stage has ended (FR-8).
#
# Every attempt gets a fresh machine whose probe must pass first. A stage
# marked as a fixture runs stand-ins only and needs no isolation. Running a
# real arm inside the machine is P3 of the feature and refused here.

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Callable, Iterable, Optional

from benchmark_runner.compare import _patched_env
from benchmark_runner.run import run_benchmark

from . import records as R
from .adapter import BENCHMARK_ID, BRIEF_FILE, TASK_FILE, tasks_dir
from .machine import Machine
from .seal import Evaluator, sha256_file

DEFAULTS_FILE = Path(__file__).with_name("stage-defaults.json")
MANIFEST_SCHEMA = Path(__file__).parent / "schema" / "manifest.schema.json"
STAND_IN_BACKEND = "saas-delivery-stand-in"

STAGE_ENDED = "ended"
STAGE_PAUSED = "paused"
STARTS_PER_CELL = 2  # a void attempt's cell is run once more (FR-16)

_STARTING_DIR = "attempt-starting"

PAUSE_BUDGET = "budget"
PAUSE_VOID = "void attempts in a row"
PAUSE_QUOTA = "provider refused for quota"

MachineFor = Callable[[str], Machine]


class StageError(RuntimeError):
    """The stage may not start or continue."""


# ── The manifest ───────────────────────────────────────────────────────


def freeze(plan: dict, evaluator: Evaluator) -> dict:
    """The manifest of a stage: the plan, the defaults, the hashes, the order."""
    defaults = json.loads(DEFAULTS_FILE.read_text(encoding="utf-8"))
    tasks = [_frozen_task(task_id, evaluator) for task_id in plan["tasks"]]
    order = random.Random(plan["seed"])
    blocks = []
    for repetition in range(1, plan["repetitions"] + 1):
        for task in plan["tasks"]:
            arms = [arm["name"] for arm in plan["arms"]]
            order.shuffle(arms)
            blocks.append({"task": task, "repetition": repetition, "arms": arms})
    settings = {group: {**values, **plan.get(group, {})} for group, values in defaults.items()}
    manifest = {"schema_version": R.SCHEMA_VERSION, **plan, **settings, "tasks": tasks, "blocks": blocks}
    required = json.loads(MANIFEST_SCHEMA.read_text(encoding="utf-8"))["required"]
    missing = [key for key in required if key not in manifest]
    if missing:
        raise StageError(f"the plan of the stage does not fix {', '.join(missing)}")
    return manifest


def _frozen_task(task_id: str, evaluator: Evaluator) -> dict:
    folder = tasks_dir() / task_id
    task = json.loads((folder / TASK_FILE).read_text(encoding="utf-8"))
    return {"id": task_id, "requirements": task["requirements"],
            "brief_sha256": sha256_file(folder / BRIEF_FILE),
            "archive_sha256": sha256_file(evaluator.archive(task_id))}


def manifest_sha256(stage: Path) -> str:
    return sha256_file(stage / R.MANIFEST_FILE)


def create_stage(stage: Path, manifest: dict) -> None:
    (stage / R.ATTEMPTS_DIR).mkdir(parents=True)
    R.write_json(stage / R.MANIFEST_FILE, manifest)


# ── Running ────────────────────────────────────────────────────────────


def run_stage(stage: Path, evaluator: Evaluator, machine_for: MachineFor,
              resume: Optional[str] = None) -> str:
    """Start every attempt that is still to run; return how it stopped.

    ``resume`` is the owner's reason to go on after a pause. It is logged as
    an operator action and lifts the pause it answers.
    """
    manifest = R.read_json(stage / R.MANIFEST_FILE)
    if R.stage_ended(stage):
        raise StageError("the stage has ended; nothing more runs in it")
    _check_manifest(stage, manifest)
    if _last_event(stage) == R.EVENT_PAUSED:
        if not resume:
            raise StageError("the stage is paused; give a reason to go on")
        R.log_event(stage, R.ACTOR_OPERATOR, R.EVENT_RESUMED, resume,
                    after_attempts=len(R.load_attempts(stage)))
    while True:
        attempts = R.load_attempts(stage)
        cell = _next_cell(manifest, attempts)
        if cell is None:
            return _end(stage, "every cell was run")
        if spending(attempts, manifest) >= manifest["budget"]["ceiling_usd"]:
            return _end(stage, "the stage's budget is used")
        reason = _pause_reason(stage, manifest, attempts)
        if reason:
            R.log_event(stage, R.ACTOR_RUNNER, R.EVENT_PAUSED, reason)
            return STAGE_PAUSED
        _refuse_beside_readable_copy(stage, evaluator)
        _run_attempt(stage, manifest, cell, len(attempts) + 1, machine_for)


def _end(stage: Path, reason: str) -> str:
    R.log_event(stage, R.ACTOR_RUNNER, R.EVENT_ENDED, reason)
    return STAGE_ENDED


def _check_manifest(stage: Path, manifest: dict) -> None:
    unknown = {arm["name"] for arm in manifest["arms"]} - set(R.ARMS)
    if unknown:
        raise StageError(f"unknown arms: {sorted(unknown)}")
    if manifest["fixture"] and any(arm["backend"] != STAND_IN_BACKEND for arm in manifest["arms"]):
        raise StageError("a fixture stage runs stand-ins only")
    if any(a.arm_record["manifest_sha256"] != manifest_sha256(stage) for a in R.load_attempts(stage)):
        raise StageError("the manifest was changed after attempts ran; that is a new stage")
    for task in manifest["tasks"]:
        if sha256_file(tasks_dir() / task["id"] / BRIEF_FILE) != task["brief_sha256"]:
            raise StageError(f"the brief of {task['id']} is not the one of the manifest")


def _next_cell(manifest: dict, attempts: Iterable[R.Attempt]) -> Optional[tuple[str, int, str, int]]:
    """The first cell without a final attempt, and the number of its start."""
    ends: dict[tuple, list[str]] = {}
    for attempt in attempts:
        ends.setdefault(attempt.cell, []).append(R.end_state(attempt, manifest["ceilings"]))
    for block in manifest["blocks"]:
        for arm in block["arms"]:
            seen = ends.get((block["task"], block["repetition"], arm), [])
            if all(end == R.END_VOID for end in seen) and len(seen) < STARTS_PER_CELL:
                return block["task"], block["repetition"], arm, len(seen) + 1
    return None


def spending(attempts: Iterable[R.Attempt], manifest: dict) -> float:
    """Dollars so far for the stopping rules. A cost that was not recorded
    counts as the attempt's ceiling, a void attempt's as nothing: no model
    answered it."""
    total = 0.0
    for attempt in attempts:
        cost = attempt.outcome.get("cost_usd")
        if cost is None and R.end_state(attempt, manifest["ceilings"]) != R.END_VOID:
            cost = manifest["ceilings"]["cost_usd"]
        total += cost or 0
    return total


def _pause_reason(stage: Path, manifest: dict, attempts: list[R.Attempt]) -> Optional[str]:
    """Why the owner must look first (FR-18), or None. Results play no part."""
    log = R.read_jsonl(stage / R.STAGE_LOG_FILE)
    resumed_after = max((row["after_attempts"] for row in log if row["event"] == R.EVENT_RESUMED), default=0)
    since = attempts[resumed_after:]
    if any(attempt.outcome.get("quota_refused") for attempt in since):
        return PAUSE_QUOTA
    in_a_row = manifest["pause"]["void_in_a_row"]
    ends = [R.end_state(attempt, manifest["ceilings"]) for attempt in since[-in_a_row:]]
    if ends == [R.END_VOID] * in_a_row:
        return PAUSE_VOID
    budget = manifest["budget"]
    paused_before = any(row["event"] == R.EVENT_PAUSED and row["detail"] == PAUSE_BUDGET for row in log)
    if not paused_before and spending(attempts, manifest) >= budget["pause_share"] * budget["ceiling_usd"]:
        return PAUSE_BUDGET
    return None


def _refuse_beside_readable_copy(stage: Path, evaluator: Evaluator) -> None:
    readable = evaluator.readable()
    if readable:
        reason = f"a readable copy of the evaluator's files exists: {', '.join(map(str, readable))}"
        R.log_event(stage, R.ACTOR_RUNNER, R.EVENT_REFUSED, reason)
        raise StageError(reason)


def _run_attempt(stage: Path, manifest: dict, cell: tuple[str, int, str, int], number: int,
                 machine_for: MachineFor) -> None:
    task, repetition, arm_name, start = cell
    arm = next(arm for arm in manifest["arms"] if arm["name"] == arm_name)
    attempt_id = f"{number:03d}-{task}-r{repetition}-{arm_name}-s{start}"
    machine = machine_for(attempt_id)
    try:
        machine.start()
        probe = machine.probe()
        if not manifest["fixture"]:
            reason = ("running an arm inside the machine is not built yet (P3)" if probe["passed"]
                      else "the isolation probe did not pass")
            R.log_event(stage, R.ACTOR_RUNNER, R.EVENT_REFUSED, reason, attempt_id, probe=probe)
            raise StageError(reason)
        folder = stage / R.ATTEMPTS_DIR / attempt_id
        # The attempt appears with its record in one step, so a kill leaves
        # either a whole attempt or none. What it left here is written over.
        starting = stage / _STARTING_DIR
        starting.mkdir(exist_ok=True)
        R.write_json(starting / R.ARM_RECORD_FILE, {
            "schema_version": R.SCHEMA_VERSION, "manifest_sha256": manifest_sha256(stage),
            "task": task, "repetition": repetition, "arm": arm_name, "start": start,
            "isolated": machine.isolated, "probe": probe,
        })
        starting.rename(folder)
        env = {R.ATTEMPT_ENV: attempt_id, R.COST_CEILING_ENV: str(manifest["ceilings"]["cost_usd"])}
        try:
            with _patched_env(env):
                run_benchmark(BENCHMARK_ID, arm["backend"], arm["model"], runs=1,
                              runs_root=folder / R.RUN_DIR, task_filter=[task],
                              attempt_timeout_seconds=manifest["ceilings"]["wall_clock_minutes"] * 60)
        except Exception as exc:  # noqa: BLE001 — the attempt is kept; its files say how far it came
            R.log_event(stage, R.ACTOR_RUNNER, R.EVENT_ERROR, f"{type(exc).__name__}: {exc}", attempt_id)
    finally:
        machine.destroy()


def _last_event(stage: Path) -> Optional[str]:
    log = [row for row in R.read_jsonl(stage / R.STAGE_LOG_FILE) if row["event"] != R.EVENT_NOTE]
    return log[-1]["event"] if log else None
