# benchmarks.adapters.saas_delivery.dry_run — the real arms with a stand-in for
# Claude Code and for the reviewer.
#
# Everything else is what a paid stage uses: the machines, the installation of
# CCT, its driver and reviews, the arm records, the saved trees and grading. It
# spends nothing and calls no model. A trial takes the same way with the real
# program, model and reviewer.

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
from .stage import STAGE_ENDED, MachineFor, _end, create_stage, freeze, run_stage
from .stand_in import fixture_evaluator

_DRY = Path(__file__).parent / "dry"
_REVIEWER = "session/reviewer.py"


def install_stand_ins(machine: Machine, manifest: dict) -> None:
    """In front of the real program on the sessions' PATH, and the reviewer running."""
    machine.put(_DRY / "claude", ".local/bin/claude")
    machine.put(_DRY / "reviewer.py", _REVIEWER)
    port = urlsplit(manifest["reviewer_profile"]["base_url"]).port
    done = machine.run(["bash", "-c", f"chmod +x .local/bin/claude && python3 {_REVIEWER} {port}"])
    if done.returncode != 0:
        raise MachineError(done.stderr.strip())


def toy_plan(name: str, cct_commit: str, machine_image_sha256: str) -> dict:
    """The plan of the ``dry`` stage or of the ``trial``."""
    plan = json.loads(Path(__file__).with_name(name).joinpath("plan.json").read_text(encoding="utf-8"))
    return {**plan, "cct_commit": cct_commit, "machine_image_sha256": machine_image_sha256}


def run_dry(out: Path, plan: dict, machine_for: MachineFor) -> str:
    """Seal, freeze, run, grade and report a stage on the toy tasks below ``out``."""
    out = out.resolve()
    passphrase = secrets.token_hex(16)
    stage = out / "stage"
    register_all()
    with _patched_env({TASKS_DIR_ENV: str(FIXTURE_TASKS)}):
        evaluator = fixture_evaluator(out / "evaluator", passphrase)
        create_stage(stage, freeze(plan, evaluator))
        if run_stage(stage, evaluator, machine_for) != STAGE_ENDED:
            _end(stage, "paused; a stage on the toy tasks does not go on")
        grade_stage(stage, evaluator, machine_for, passphrase)
    return render(stage)
