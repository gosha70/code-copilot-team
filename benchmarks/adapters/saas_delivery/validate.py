# benchmarks.adapters.saas_delivery.validate — show that a task's checks can
# tell right from wrong, before any arm runs (FR-12).
#
# Grades, with the grader of a real stage, the reference solution, the
# starting state and each wrong solution, and writes one record per task. What
# is not as it must be is a defect, and a record with a defect is not valid.
# The record is published: it names checks by identifier and category only, and
# what the grader logged stays out of it. Two parts are filled in by a person,
# and are kept as long as the task's files do not change. While a validation
# runs, and after one that broke off, the record on disk is not valid.
#
# A solution is a directory of files, *.patch files, or both. The reference is
# laid over the starting state, a wrong solution over the reference: it is the
# reference with one mistake.

from __future__ import annotations

import datetime
import hashlib
import json
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path

from benchmark_runner.contracts import TaskSpec

from . import records as R
from .adapter import BRIEF_FILE, START_DIR_KEY, TASK_FILE, SaasDeliveryAdapter, tasks_dir
from .fetch import FetchError, run_git
from .grade import CHECKS_FILE, REFERENCE_DIR, WRONG_DIR, _grade_tree
from .machine import TEMPLATE
from .seal import sha256_file
from .stage import DEFAULTS_FILE, MachineFor

WRONG_SOLUTIONS_MIN = 2  # FR-6
REQUIREMENT = r"R\d+"
START = "start"
REFERENCE = "reference"
PATCH_SUFFIX = ".patch"
UNFINISHED = "the validation did not finish"
CHANGED = "the task's files changed while it was validated"

# What the parts filled in by hand belong to.
_HASHES = ("brief_sha256", "task_sha256", "evaluator_sha256")

# To be filled in by a person; None is "not done".
BY_HAND = {
    "public_overlap": {"newest_version": None, "looked_at": None, "overlap": None},
    "owner_signature": {"name": None, "date": None},
}


class ValidationError(RuntimeError):
    """The task's files cannot be used as they are."""


def validate(task_id: str, evaluator: Path, out: Path, machine_for: MachineFor) -> dict:
    """Validate one task, write ``out/<task>.json`` and return the record."""
    adapter = SaasDeliveryAdapter()
    task = next((task for task in adapter.list_tasks() if task.task_id == task_id), None)
    if task is None:
        raise ValidationError(f"no task {task_id} in {tasks_dir()}")
    path = out / f"{task_id}.json"
    old = R.read_json(path) or {}
    out.mkdir(parents=True, exist_ok=True)
    # First of all, so that whatever goes wrong below leaves no valid record.
    # The old hashes and the parts filled in by hand stay for the next run.
    R.write_json(path, {"schema_version": R.SCHEMA_VERSION, "task": task_id, "valid": False, "defects": [UNFINISHED],
                        **{key: old[key] for key in (*_HASHES, *BY_HAND) if key in old}})
    files = evaluator / task_id
    hashes = _hashes(task_id, files)
    checks = json.loads((files / CHECKS_FILE).read_text(encoding="utf-8"))["checks"]
    wrong = sorted(path.name for path in (files / WRONG_DIR).iterdir() if path.is_dir())
    runs = json.loads(DEFAULTS_FILE.read_text(encoding="utf-8"))["grading"]["runs"]

    defects = _file_defects(task, checks, wrong)
    published: list[dict] = []
    trees: dict[str, dict] = {}
    began = time.monotonic()
    if not defects:
        # Only now: until then a name or a value may tell what a check looks for.
        published = [{key: check[key] for key in ("id", "requirement", "kind", "category")} for check in checks]
        with tempfile.TemporaryDirectory(prefix="saas-delivery-validate-") as folder:
            for name, tree in _trees(adapter, task, files, wrong, Path(folder)):
                since = time.monotonic()
                graded = _grade_tree(tree, Path(folder) / START, files, task.metadata["requirements"], runs,
                                     lambda which, name=name: machine_for(f"{task_id}-{name}-{which}".lower()))
                trees[name] = _summary(graded, runs)
                found = _tree_defects(name, graded, runs)
                defects += found
                print(f"{task_id} {name}: {', '.join(graded['tries'])}, accepted {graded['verdict']['accepted']}, "
                      f"{time.monotonic() - since:.0f} s", file=sys.stderr)
                if found:
                    print(graded["log"], file=sys.stderr)

    if _hashes(task_id, files) != hashes:
        defects.append(CHANGED)
    record = {
        "schema_version": R.SCHEMA_VERSION,
        "task": task_id,
        "valid": not defects,
        "defects": defects,
        "validated_on": datetime.date.today().isoformat(),
        "seconds": round(time.monotonic() - began),
        "grading_runs": runs,
        **hashes,
        "machine_template_sha256": sha256_file(TEMPLATE) if is_real(task) else None,
        "checks": published,
        "trees": trees,
    }
    same = all(old.get(key) == hashes[key] for key in _HASHES)
    record |= {key: old[key] if same else dict(blank) for key, blank in BY_HAND.items()}
    R.write_json(path, record)
    return record


def is_real(task: TaskSpec) -> bool:
    return START_DIR_KEY not in task.metadata


def _file_defects(task: TaskSpec, checks: list[dict], wrong: list[str]) -> list[str]:
    """What can be seen without running anything. A name that may not be
    published is told by its position only."""
    brief = (tasks_dir() / task.task_id / BRIEF_FILE).read_text(encoding="utf-8")
    ids = [check["id"] for check in checks]
    found = _unpublishable("requirement", task.metadata["requirements"], REQUIREMENT)
    if is_real(task):
        found += _unpublishable("check", ids, rf"{re.escape(task.task_id)}-C\d+")
        found += _unpublishable("wrong solution", wrong, r"W\d+")
    requirements = [name for name in task.metadata["requirements"] if re.fullmatch(REQUIREMENT, name)]
    in_brief = set(re.findall(rf"\b{REQUIREMENT}\b", brief))
    tested = {check["requirement"] for check in checks if check["kind"] == R.KIND_NEW}
    found += [f"{name} is not in the brief" for name in requirements if name not in in_brief]
    found += [f"{name} is in the brief and not in {TASK_FILE}" for name in sorted(in_brief - set(requirements))]
    found += [f"{name} has no new-behaviour check" for name in requirements if name not in tested]
    found += [f"check number {number}: unknown requirement, kind or category"
              for number, check in enumerate(checks, start=1)
              if check["requirement"] not in (*requirements, None)
              or check["kind"] not in (R.KIND_NEW, R.KIND_REGRESSION) or check["category"] not in R.CATEGORIES
              or (check["kind"] == R.KIND_NEW and check["requirement"] is None)]
    if len(set(ids)) != len(ids):
        found.append("two checks have the same identifier")
    if len(wrong) < WRONG_SOLUTIONS_MIN:
        found.append(f"{len(wrong)} wrong solutions, at least {WRONG_SOLUTIONS_MIN} are needed")
    return found


def _unpublishable(what: str, names: list[str], allowed: str) -> list[str]:
    """The record is public before the checks are, so a name may not tell."""
    return [f"a {what} has a name that may not be published: number {number} of {len(names)}"
            for number, name in enumerate(names, start=1) if not re.fullmatch(allowed, name)]


def _trees(adapter: SaasDeliveryAdapter, task: TaskSpec, files: Path, wrong: list[str], folder: Path):
    """The trees to grade, by name. The starting state is made first: it is
    also the control of a tree that does not start."""
    start = folder / START
    start.mkdir()
    adapter.prepare_task(task, start)
    reference = _with(files / REFERENCE_DIR, start, folder / REFERENCE)
    yield REFERENCE, reference
    yield START, start
    for name in wrong:
        yield name, _with(files / WRONG_DIR / name, reference, folder / f"wrong-{name}")


def _with(solution: Path, base: Path, tree: Path) -> Path:
    shutil.copytree(base, tree, symlinks=True)
    for item in sorted(solution.iterdir()):
        if item.suffix == PATCH_SUFFIX:
            try:
                run_git("apply", str(item.resolve()), cwd=tree)
            except FetchError as exc:
                raise ValidationError(f"{item} does not apply: {exc}") from exc
        elif item.is_dir():
            shutil.copytree(item, tree / item.name, dirs_exist_ok=True)
        else:
            shutil.copy2(item, tree / item.name)
    return tree


def _verdicts(graded: dict, runs: int) -> dict[str, str]:
    return {check["id"]: R.check_verdict(check["results"], runs) for check in graded["checks"]}


def _summary(graded: dict, runs: int) -> dict:
    verdicts = _verdicts(graded, runs)
    return {"tries": graded["tries"], "control": graded["control"], "accepted": graded["verdict"]["accepted"],
            "failed": [name for name, verdict in verdicts.items() if verdict == R.UNMET],
            "unknown": [name for name, verdict in verdicts.items() if verdict == R.UNKNOWN]}


def _tree_defects(name: str, graded: dict, runs: int) -> list[str]:
    """What is not as FR-12 wants it. An unknown result, runs that disagree
    included, is a defect of every tree, and so is an application that did not
    start at the first try."""
    verdicts = _verdicts(graded, runs)
    found = []
    if graded["tries"] != [R.APP_STARTED]:
        found.append(f"{name}: the application did not start at once ({', '.join(graded['tries'])})")
    found += [f"{name}: {check} is {R.UNKNOWN}" for check, verdict in verdicts.items() if verdict == R.UNKNOWN]
    if name in (REFERENCE, START):
        for check in graded["checks"]:
            fails = name == START and check["kind"] == R.KIND_NEW
            if verdicts[check["id"]] == (R.MET if fails else R.UNMET):
                found.append(f"{name}: {check['id']} {'passes' if fails else 'fails'}")
    elif R.UNMET not in verdicts.values():
        found.append(f"{name}: no check fails")
    return found


def _hashes(task_id: str, files: Path) -> dict[str, str]:
    task_files = tasks_dir() / task_id
    return dict(zip(_HASHES, (sha256_file(task_files / BRIEF_FILE), sha256_file(task_files / TASK_FILE),
                              _directory_sha256(files))))


def _directory_sha256(folder: Path) -> str:
    """One hash over the paths and contents of a directory's files."""
    files = sorted(path for path in folder.rglob("*") if path.is_file())
    lines = [f"{sha256_file(path)}  {path.relative_to(folder).as_posix()}\n" for path in files]
    return hashlib.sha256("".join(lines).encode()).hexdigest()
