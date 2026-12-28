# benchmarks.adapters.saas_delivery.dry_run — the real arms with a stand-in for
# Claude Code and for the reviewer.
#
# Everything else is what a paid stage uses: the machines, the installation of
# CCT, its driver and reviews, the arm records, the saved trees and grading. It
# spends nothing and calls no model.

from __future__ import annotations

import json
import secrets
from pathlib import Path
from urllib.parse import urlsplit

from benchmark_runner._register import register_all
from benchmark_runner.compare import _patched_env

from . import records as R
from .adapter import FIXTURE_TASKS, TASKS_DIR_ENV
from .grade import grade_stage
from .machine import Machine, MachineError
from .report import render
from .stage import STAGE_ENDED, MachineFor, StageError, create_stage, freeze, run_stage
from .stand_in import fixture_evaluator

_DRY = Path(__file__).parent / "dry"
_PLAN = _DRY / "plan.json"
_REVIEWER = "session/reviewer.py"


def install_stand_ins(machine: Machine, manifest: dict) -> None:
    """In front of the real program on the sessions' PATH, and the reviewer running."""
    machine.put(_DRY / "claude", ".local/bin/claude")
    machine.put(_DRY / "reviewer.py", _REVIEWER)
    port = urlsplit(manifest["reviewer_profile"]["base_url"]).port
    done = machine.run(["bash", "-c", f"chmod +x .local/bin/claude && python3 {_REVIEWER} {port}"])
    if done.returncode != 0:
        raise MachineError(done.stderr.strip())


def dry_plan(cct_commit: str, machine_image_sha256: str) -> dict:
    return {**json.loads(_PLAN.read_text(encoding="utf-8")),
            "cct_commit": cct_commit, "machine_image_sha256": machine_image_sha256}


def run_dry(out: Path, plan: dict, machine_for: MachineFor) -> str:
    """Seal, freeze, run, grade and report a dry stage on the toy tasks below ``out``."""
    out = out.resolve()
    passphrase = secrets.token_hex(16)
    stage = out / "stage"
    register_all()
    with _patched_env({TASKS_DIR_ENV: str(FIXTURE_TASKS)}):
        evaluator = fixture_evaluator(out / "evaluator", passphrase)
        create_stage(stage, freeze(plan, evaluator))
        if run_stage(stage, evaluator, machine_for) != STAGE_ENDED:
            raise StageError("the dry stage paused")
        grade_stage(stage, evaluator, machine_for, passphrase)
    return render(stage)
