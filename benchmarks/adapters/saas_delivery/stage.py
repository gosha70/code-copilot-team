# benchmarks.adapters.saas_delivery.stage — freeze a stage and run it.
#
# ``freeze`` writes the manifest (FR-19): everything the stage fixes, with the
# hashes. ``run_stage`` starts the attempts one after another in the
# manifest's order (FR-17), keeps every one of them (FR-16) and stops for the
# owner by the rules of FR-18. It never looks at a result: nothing is graded
# until the stage has ended (FR-8).
#
# Every attempt gets a fresh machine whose probe must pass first. There are
# four kinds of stage:
#   fixture  stand-in arms that replay scripted ends; needs no isolated machine
#   dry      the real arms in real machines, with a stand-in for Claude Code;
#            no key is given and the real program is refused
#   trial    the real arms, model and reviewer on a toy task, to show that they
#            work together; spends money, has a small budget and no gate
#   none of these  a paid stage: its manifest must be on the default branch, and the
#            stand-in is refused

from __future__ import annotations

import hashlib
import json
import os
import random
import subprocess
import tempfile
from pathlib import Path
from typing import Callable, Iterable, Optional

from benchmark_runner.backends import cct_auto_build, claude_code_recheck
from benchmark_runner.compare import _patched_env
from benchmark_runner.run import run_benchmark

from . import records as R
from .adapter import BENCHMARK_ID, BRIEF_FILE, FIXTURE_TASKS, START_COMMIT_KEY, TASK_FILE, read_task, tasks_dir
from .arm import BUILDER_KEY_ENV, Guest, Job, NotReady, running
from .machine import Machine, MachineError
from .seal import Evaluator, sha256_file

DEFAULTS_FILE = Path(__file__).with_name("stage-defaults.json")
VALIDATION_DIR = Path(__file__).resolve().parents[2] / "evidence" / "saas-delivery" / "validation"
MANIFEST_SCHEMA = Path(__file__).parent / "schema" / "manifest.schema.json"
STAND_IN_BACKEND = "saas-delivery-stand-in"
STAND_IN_VERSION = "0.0.0-stand-in"  # what the stand-in for Claude Code calls itself
ARM_BACKENDS = {R.ARM_PLAIN: claude_code_recheck.PLAIN_FAMILY, R.ARM_RECHECK: claude_code_recheck.RECHECK_FAMILY,
                R.ARM_CCT: cct_auto_build.BACKEND_FAMILY}
REMOTE = "origin"
DRY_KEY = "no-key-in-a-dry-stage"  # CCT's reviewer adapter wants one that is not empty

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


def freeze(plan: dict, evaluator: Evaluator, pilot: Optional[dict] = None) -> dict:
    """The manifest of a stage: the plan, the defaults, the hashes, the order.

    ``pilot`` is the manifest of a stage whose attempts are to count as this
    one's first repetitions (FR-20): its cells are left out here.
    """
    defaults = json.loads(DEFAULTS_FILE.read_text(encoding="utf-8"))
    paid = is_paid(plan)
    tasks = [_frozen_task(task_id, evaluator, paid) for task_id in plan["tasks"]]
    order = random.Random(plan["seed"])
    blocks = []
    ran = {(block["task"], block["repetition"]) for block in (pilot or {"blocks": []})["blocks"]}
    for repetition in range(1, plan["repetitions"] + 1):
        for task in plan["tasks"]:
            arms = [arm["name"] for arm in plan["arms"]]
            order.shuffle(arms)
            if (task, repetition) not in ran:
                blocks.append({"task": task, "repetition": repetition, "arms": arms})
    settings = {group: {**values, **plan.get(group, {})} for group, values in defaults.items()}
    manifest = {"schema_version": R.SCHEMA_VERSION, **plan, **settings, "tasks": tasks, "blocks": blocks}
    required = json.loads(MANIFEST_SCHEMA.read_text(encoding="utf-8"))["required"]
    missing = [key for key in required if key not in manifest]
    if missing:
        raise StageError(f"the plan of the stage does not fix {', '.join(missing)}")
    differences = pooling_differences(pilot, manifest) if pilot else []
    if differences:
        raise StageError(f"the pilot's attempts cannot count here; different: {', '.join(differences)}")
    if paid and any(arm["name"] == R.ARM_CCT for arm in manifest["arms"]):
        try:
            counted, spent = cct_auto_build.cost_of_resumed_sessions(manifest)
        except (NotReady, subprocess.SubprocessError) as exc:
            raise StageError(str(exc)) from exc
        if abs(counted - spent) > 0.005:
            raise StageError(f"the driver of CCT {manifest['cct_commit'][:12]} counts resumed sessions twice: "
                             f"{counted:.2f} US dollars for {spent:.2f}. Its cost cap would stop cct too early")
    return manifest


# What may differ between a pilot and the full run for the pilot's attempts to
# count in it (FR-20): the block list, the budget, and what these two are made
# from. A task that is in both must be the same task.
_MAY_DIFFER = {"stage", "blocks", "repetitions", "seed", "budget", "tasks"}


def is_paid(manifest: dict) -> bool:
    """Whether the stage's results are meant to count, so that its gates hold."""
    return not (manifest["fixture"] or manifest["dry"] or manifest.get("trial"))


def pooling_differences(pilot: dict, full: dict) -> list[str]:
    """What keeps the pilot's attempts out of the full run; empty when nothing does."""
    if pilot.get("trial") or full.get("trial"):
        return ["a trial counts nowhere"]
    different = [key for key in sorted(set(pilot) | set(full))
                 if key not in _MAY_DIFFER and pilot.get(key) != full.get(key)]
    tasks = {task["id"]: task for task in full["tasks"]}
    different += [f"task {task['id']}" for task in pilot["tasks"] if tasks.get(task["id"]) != task]
    cells = {(block["task"], block["repetition"]) for block in full["blocks"]}
    different += [f"{block['task']} r{block['repetition']} is in both" for block in pilot["blocks"]
                  if (block["task"], block["repetition"]) in cells]
    return different


def _frozen_task(task_id: str, evaluator: Evaluator, paid: bool) -> dict:
    frozen = {"id": task_id, "requirements": read_task(task_id)["requirements"],
              "brief_sha256": sha256_file(tasks_dir() / task_id / BRIEF_FILE),
              "archive_sha256": sha256_file(evaluator.archive(task_id))}
    return {**frozen, "evaluator_sha256": _validated(task_id)} if paid else frozen


def _validated(task_id: str) -> str:
    """The hash of the evaluator's files that the owner signed (FR-12, SC-2)."""
    record = R.read_json(VALIDATION_DIR / f"{task_id}.json") or {}
    now = {"brief_sha256": sha256_file(tasks_dir() / task_id / BRIEF_FILE),
           "task_sha256": sha256_file(tasks_dir() / task_id / TASK_FILE)}
    if not record.get("valid") or any(record[key] != value for key, value in now.items()):
        raise StageError(f"{task_id} has no valid record of its present files in {VALIDATION_DIR}")
    by_hand = (*record["owner_signature"].values(), *record["public_overlap"].values())
    if any(value is None for value in by_hand):
        raise StageError(f"the record of {task_id} is not signed, or the overlap check is not filled in")
    return record["evaluator_sha256"]


def manifest_sha256(stage: Path) -> str:
    return sha256_file(stage / R.MANIFEST_FILE)


def create_stage(stage: Path, manifest: dict) -> None:
    (stage / R.ATTEMPTS_DIR).mkdir(parents=True)
    R.write_json(stage / R.MANIFEST_FILE, manifest)


def start_stage(stage: Path, frozen: Path) -> None:
    """Make the directory of a stage from its frozen manifest file. A paid
    stage starts only from a manifest that is public already (FR-19)."""
    data = frozen.read_bytes()
    manifest = json.loads(data)
    if manifest.get("trial"):
        raise StageError("a trial is started by its own command")
    published = published_commit(frozen) if is_paid(manifest) else ""
    (stage / R.ATTEMPTS_DIR).mkdir(parents=True)
    (stage / R.MANIFEST_FILE).write_bytes(data)
    R.log_event(stage, R.ACTOR_OPERATOR, R.EVENT_STARTED, published or "not a paid stage", published=published,
                manifest_sha256=manifest_sha256(stage))


def published_commit(path: Path) -> str:
    """The commit that has the file as it is now and is on the remote's
    default branch: for a paid stage the owner's merge is the approval."""
    def git(*args: str) -> "subprocess.CompletedProcess[str]":
        return subprocess.run(["git", "-C", str(path.parent), *args], capture_output=True, text=True, check=False)

    commit = git("log", "-1", "--format=%H", "--", path.name).stdout.strip()
    if not commit or git("status", "--porcelain", "--", path.name).stdout.strip():
        raise StageError(f"{path} is not committed as it is; a paid stage needs its manifest committed and pushed")
    remote = git("ls-remote", REMOTE, "HEAD")  # also names a branch that is called x/HEAD
    if remote.returncode != 0:
        raise StageError(f"cannot ask {REMOTE} whether the manifest is pushed: {remote.stderr.strip()}")
    heads = [line.split()[0] for line in remote.stdout.splitlines() if line.split()[1:] == ["HEAD"]]

    def merged(one: str) -> bool:
        return any(git("merge-base", "--is-ancestor", one, head).returncode == 0 for head in heads)

    if not merged(commit):
        raise StageError(f"commit {commit[:12]} with the manifest is not on the default branch of {REMOTE}, or this "
                         f"checkout is behind it; merge the manifest and pull before the stage starts")
    spec = json.loads(path.read_bytes()).get("spec_commit", commit)
    if not merged(spec):
        raise StageError(f"the spec's commit {spec[:12]} is not on the default branch of {REMOTE}: a manifest is "
                         f"merged with a merge commit, not squashed")
    return commit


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
    if not manifest["fixture"]:
        remove_machines(stage, machine_for)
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


def remove_machines(stage: Path, machine_for: MachineFor) -> None:
    """The machines of the stage's attempts. A runner that was killed leaves
    one behind, running and with its keys; it may not have been recorded yet."""
    for number in range(1, len(R.load_attempts(stage)) + 2):
        machine_for(_machine_name(stage, number)).destroy()


def _machine_name(stage: Path, number: int) -> str:
    """The stage's own, so that no stage removes the machine of another one.
    It names neither the task nor the arm."""
    mark = hashlib.sha256(str(stage.resolve()).encode()).hexdigest()[:6]
    return f"attempt-{mark}-{number:03d}"


def end_early(stage: Path, reason: str) -> None:
    """The owner ends the stage; what did not run is reported as not run."""
    if R.stage_ended(stage):
        raise StageError("the stage has ended already")
    R.log_event(stage, R.ACTOR_OPERATOR, R.EVENT_ENDED, reason)


def _check_manifest(stage: Path, manifest: dict) -> None:
    unknown = {arm["name"] for arm in manifest["arms"]} - set(R.ARMS)
    if unknown:
        raise StageError(f"unknown arms: {sorted(unknown)}")
    if manifest["fixture"] and any(arm["backend"] != STAND_IN_BACKEND for arm in manifest["arms"]):
        raise StageError("a fixture stage runs stand-ins only")
    if not manifest["fixture"]:
        _check_arms(stage, manifest)
    if any(a.arm_record["manifest_sha256"] != manifest_sha256(stage) for a in R.load_attempts(stage)):
        raise StageError("the manifest was changed after attempts ran; that is a new stage")
    for task in manifest["tasks"]:
        if sha256_file(tasks_dir() / task["id"] / BRIEF_FILE) != task["brief_sha256"]:
            raise StageError(f"the brief of {task['id']} is not the one of the manifest")
        if read_task(task["id"]).get(START_COMMIT_KEY, manifest["starting_commit"]) != manifest["starting_commit"]:
            raise StageError(f"{task['id']} does not start from the commit of the manifest")


def _check_arms(stage: Path, manifest: dict) -> None:
    """What would otherwise be found out by attempts that are lost."""
    dry = manifest["dry"]
    if manifest.get("trial") and (dry or tasks_dir() != FIXTURE_TASKS):
        raise StageError("a trial has the toy tasks only, and the real Claude Code")
    if (manifest["claude_code_version"] == STAND_IN_VERSION) != dry:
        raise StageError("a dry stage runs the stand-in for Claude Code, and only a dry stage does")
    if is_paid(manifest):
        pushed = [row["manifest_sha256"] for row in R.read_jsonl(stage / R.STAGE_LOG_FILE) if row.get("published")]
        if not pushed:
            raise StageError("the stage was not started from a manifest that is committed and pushed")
        if pushed != [manifest_sha256(stage)]:
            raise StageError("the stage's manifest is not the one that was pushed")
        without = [task["id"] for task in manifest["tasks"] if "evaluator_sha256" not in task]
        if without:
            raise StageError(f"frozen without a signed validation record: {', '.join(without)}")
    for arm in manifest["arms"]:
        if arm["backend"] != ARM_BACKENDS[arm["name"]] or arm["model"] != manifest["builder"]["model"]:
            raise StageError(f"arm {arm['name']} needs backend {ARM_BACKENDS[arm['name']]} and the builder's model")
    if any(arm["name"] == R.ARM_CCT for arm in manifest["arms"]):
        with tempfile.TemporaryDirectory(prefix="saas-delivery-cct-") as folder:
            try:
                cct_auto_build.export_cct(manifest, Path(folder) / "cct")
            except (NotReady, subprocess.CalledProcessError) as exc:
                raise StageError(str(exc)) from exc
    if not dry:
        _check_keys(manifest)


def _check_keys(manifest: dict) -> None:
    keys = {BUILDER_KEY_ENV}
    if any(arm["name"] == R.ARM_CCT for arm in manifest["arms"]):
        keys.add(manifest["reviewer_profile"]["api_key_env"])
    missing = sorted(name for name in keys if not os.environ.get(name))
    if missing:
        raise StageError(f"not in the environment: {', '.join(missing)}")


def check_trial(plan: dict, budget_usd: float) -> None:
    """Before anything is made ready: the budget is confirmed, the keys are there."""
    budget = plan["budget"]["ceiling_usd"]
    if budget_usd != budget:
        raise StageError(f"a trial may spend {budget} US dollars; confirm it with --budget-usd {budget}")
    _check_keys({**json.loads(DEFAULTS_FILE.read_text(encoding="utf-8")), **plan})


def _check_machine(machine: Machine, manifest: dict) -> tuple[dict, Optional[str]]:
    """The probe's result, and why no attempt may start in this machine."""
    probe = machine.probe()
    if manifest["fixture"]:
        return probe, None
    if not probe["passed"]:
        return probe, "the isolation probe did not pass"
    if machine.image_sha256() != manifest["machine_image_sha256"]:
        return probe, "the machine is not the one of the manifest"
    if manifest["dry"]:
        from .dry_run import install_stand_ins
        install_stand_ins(machine, manifest)
    version = Guest(machine, manifest).claude_code_version()
    if version != manifest["claude_code_version"]:
        return probe, (f"the machine has Claude Code {version or '(none)'}, "
                       f"the manifest {manifest['claude_code_version']}")
    return probe, None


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
    machine = machine_for(_machine_name(stage, number))
    try:
        machine.start()
        probe, refusal = _check_machine(machine, manifest)
        if refusal:
            R.log_event(stage, R.ACTOR_RUNNER, R.EVENT_REFUSED, refusal, attempt_id, probe=probe)
            raise StageError(refusal)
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
        env = {R.ATTEMPT_ENV: attempt_id}
        if manifest["dry"]:
            env.update({BUILDER_KEY_ENV: "", manifest["reviewer_profile"]["api_key_env"]: DRY_KEY})

        def record(facts: dict) -> None:
            path = folder / R.ARM_RECORD_FILE
            R.write_json(path, {**R.read_json(path), **facts})

        try:
            with _patched_env(env), running(Job(machine, manifest, record)):
                run_benchmark(BENCHMARK_ID, arm["backend"], arm["model"], runs=1,
                              runs_root=folder / R.RUN_DIR, task_filter=[task],
                              attempt_timeout_seconds=manifest["ceilings"]["wall_clock_minutes"] * 60)
        except Exception as exc:  # noqa: BLE001 — the attempt is kept; its files say how far it came
            R.log_event(stage, R.ACTOR_RUNNER, R.EVENT_ERROR, f"{type(exc).__name__}: {exc}", attempt_id)
        if not manifest["fixture"]:
            record({R.PROBE_AFTER_KEY: _probe_again(machine)})
    finally:
        machine.destroy()


def _probe_again(machine: Machine) -> dict:
    """The attempt is over and saved; nothing that happens here changes it."""
    try:
        return machine.probe()
    except (MachineError, OSError, subprocess.SubprocessError) as exc:
        return {"passed": False, "checks": [], "error": f"{type(exc).__name__}: {exc}"}


def _last_event(stage: Path) -> Optional[str]:
    log = [row for row in R.read_jsonl(stage / R.STAGE_LOG_FILE) if row["event"] != R.EVENT_NOTE]
    return log[-1]["event"] if log else None
