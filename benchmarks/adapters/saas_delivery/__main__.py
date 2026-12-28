# benchmarks.adapters.saas_delivery — command line.
#
# PYTHONPATH=scripts:. python3 -m benchmarks.adapters.saas_delivery COMMAND ...
#
# Without spending anything:
#   fixture --out DIR                                    scripted ends, no virtual machine
#   dry --out DIR                                        the real arms in virtual machines, no model
#   validate [TASK ...] --out DIR [--evaluator DIR]
#   seal SOURCE_DIR ARCHIVE
#   freeze PLAN --settings FILE --out MANIFEST [--pilot MANIFEST]
#   report STAGE_DIR [--pilot STAGE_DIR]
#   note STAGE_DIR TEXT [--attempt ID]
# The first use of the real model and reviewer, on a toy task; spends money:
#   trial --out DIR --budget-usd N                       N is the budget of trial/plan.json
# A stage. ``start`` and ``resume`` of a stage that is not dry spend money:
#   start STAGE_DIR --manifest MANIFEST --settings FILE
#   resume STAGE_DIR --settings FILE [--reason TEXT]     after a pause (needs a reason) or a kill
#   end STAGE_DIR --reason TEXT                          what did not run is reported as not run
#   grade STAGE_DIR --settings FILE                      after the stage ended; asks for the passphrase
#
# The settings file is private: where the archives and the readable copies are,
# and what the transcripts are searched for (seal.load_evaluator).

from __future__ import annotations

import argparse
import getpass
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path

from .adapter import FIXTURE_DIR, SaasDeliveryAdapter


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="saas_delivery")
    commands = parser.add_subparsers(dest="command", required=True)
    def command(name: str, text: str, *, stage: bool = False, settings: bool = False) -> argparse.ArgumentParser:
        added = commands.add_parser(name, help=text)
        if stage:
            added.add_argument("stage", type=Path)
        if settings:
            added.add_argument("--settings", type=Path, required=True, help="the operator's private settings file")
        return added

    for name, text in (("fixture", "the no-spend run on the toy tasks, with stand-in arms"),
                       ("dry", "the real arms in virtual machines, with a stand-in for the model")):
        command(name, text).add_argument("--out", type=Path, required=True, help="a new directory for the run")
    trial = command("trial", "the real arms, model and reviewer on a toy task; spends up to the budget")
    trial.add_argument("--out", type=Path, required=True, help="a new directory for the run")
    trial.add_argument("--budget-usd", type=float, required=True, help="the budget of the trial's plan, to confirm it")
    report = command("report", "print a stage's report from its records", stage=True)
    report.add_argument("--pilot", type=Path, help="a stage whose attempts count as first repetitions, if they may")
    validate = command("validate", "show that the tasks' checks tell right from wrong (FR-12)")
    validate.add_argument("tasks", nargs="*", metavar="TASK", help="default: every task")
    validate.add_argument("--evaluator", type=Path, default=FIXTURE_DIR / "evaluator",
                          help="the directory with one evaluator directory per task; default: the toy tasks'")
    validate.add_argument("--out", type=Path, required=True, help="where the records go, one per task")
    seal = command("seal", "encrypt one task's evaluator directory; asks for the passphrase")
    seal.add_argument("source", type=Path)
    seal.add_argument("archive", type=Path)
    note = command("note", "log an action you took by hand while the stage ran (measure 13)", stage=True)
    note.add_argument("text")
    note.add_argument("--attempt", help="the attempt it belongs to")
    freeze = command("freeze", "write the manifest of a stage from its plan", settings=True)
    freeze.add_argument("plan", type=Path)
    freeze.add_argument("--out", type=Path, required=True, help="a new file, to be committed and pushed")
    freeze.add_argument("--pilot", type=Path, help="the manifest of a pilot whose attempts are to count here")
    start = command("start", "run a new stage from its manifest", stage=True, settings=True)
    start.add_argument("--manifest", type=Path, required=True)
    resume = command("resume", "go on with a stage that was paused or killed", stage=True, settings=True)
    resume.add_argument("--reason", help="why it may go on after a pause")
    end = command("end", "end a stage before every cell was run", stage=True)
    end.add_argument("--reason", required=True)
    command("grade", "grade the saved trees of a stage that has ended", stage=True, settings=True)
    args = parser.parse_args(argv)

    # A validation adds its records to what is there.
    for path in (getattr(args, "out", None) if args.command != "validate" else None, getattr(args, "archive", None),
                 args.stage if args.command == "start" else None):
        if path is not None and path.exists():
            parser.error(f"{path} already exists")

    if args.command == "fixture":
        from .stand_in import run_fixture
        print(run_fixture(args.out), end="")
    elif args.command in ("dry", "trial"):
        from .dry_run import run_dry, toy_plan
        from .machine import machine_for, prepare
        from .stage import StageError, check_trial
        commit = subprocess.run(["git", "-C", str(Path(__file__).parent), "rev-parse", "HEAD"],
                                capture_output=True, text=True, check=True).stdout.strip()
        try:
            if args.command == "trial":
                check_trial(toy_plan(args.command, commit, ""), args.budget_usd)
            print(run_dry(args.out, toy_plan(args.command, commit, prepare()["image_sha256"]), machine_for), end="")
        except StageError as exc:
            parser.error(str(exc))
    elif args.command == "report":
        from .report import render
        print(render(args.stage, args.pilot), end="")
    elif args.command == "validate":
        return _validate(args)
    elif args.command == "note":
        from . import records as R
        if args.attempt and not (args.stage / R.ATTEMPTS_DIR / args.attempt).is_dir():
            parser.error(f"no attempt {args.attempt} in {args.stage}")
        R.log_event(args.stage, R.ACTOR_OPERATOR, R.EVENT_NOTE, args.text, args.attempt)
    elif args.command == "seal":
        from . import records as R
        from .seal import ARCHIVE_SUFFIX, directory_sha256
        from .seal import seal as seal_directory
        from .stage import VALIDATION_DIR
        task_id = args.archive.name.removesuffix(ARCHIVE_SUFFIX)
        record = R.read_json(VALIDATION_DIR / f"{task_id}.json")
        if record and record["evaluator_sha256"] != directory_sha256(args.source):
            # Grading would refuse the archive, after the stage was paid for.
            parser.error(f"{args.source} is not what the record of {task_id} validated; look for a stray file")
        passphrase = getpass.getpass("Passphrase: ")
        if passphrase != getpass.getpass("Again: "):
            parser.error("the two passphrases differ")
        print(seal_directory(args.source, args.archive, passphrase))
        print(f"{args.source} is still readable: remove it, and list it under readable_copies "
              f"so that no attempt starts beside it.", file=sys.stderr)
    else:
        return _stage_command(args)
    return 0


def _stage_command(args: argparse.Namespace) -> int:
    from benchmark_runner._register import register_all

    from . import records as R
    from . import stage as S
    from .grade import grade_stage
    from .machine import machine_for
    from .seal import SealError, load_evaluator

    register_all()
    try:
        if args.command == "end":
            S.end_early(args.stage, args.reason)
            if not R.read_json(args.stage / R.MANIFEST_FILE)["fixture"]:
                S.remove_machines(args.stage, machine_for)
            return 0
        evaluator = load_evaluator(args.settings)
        if args.command == "freeze":
            pilot = R.read_json(args.pilot) if args.pilot else None
            R.write_json(args.out, S.freeze(R.read_json(args.plan), evaluator, pilot))
        elif args.command == "grade":
            grade_stage(args.stage, evaluator, machine_for, getpass.getpass("Passphrase: "))
        else:
            if args.command == "start":
                S.start_stage(args.stage, args.manifest)
            elif R.read_json(args.stage / R.MANIFEST_FILE).get("trial"):
                raise S.StageError("a trial is not resumed: its budget was confirmed for one run; start a new one")
            print(S.run_stage(args.stage, evaluator, machine_for, resume=getattr(args, "reason", None)))
    except (S.StageError, SealError) as exc:
        print(f"saas_delivery: {exc}", file=sys.stderr)
        return 1
    return 0


def _validate(args: argparse.Namespace) -> int:
    """A real task runs in copies of the prepared machine, a toy one here."""
    from .machine import NAME_PREFIX, LimaMachine, LocalMachine
    from .validate import ValidationError, is_real, validate

    tasks = SaasDeliveryAdapter().list_tasks()
    names = args.tasks or [task.task_id for task in tasks]
    real = any(is_real(task) for task in tasks)
    valid = True
    with tempfile.TemporaryDirectory(prefix="saas-delivery-machines-") as folder:
        def machine_for(name: str):
            if real:
                return LimaMachine(f"{NAME_PREFIX}{name}-{secrets.token_hex(3)}")
            return LocalMachine(Path(folder) / name)

        for name in names:
            try:
                record = validate(name, args.evaluator, args.out, machine_for)
            except ValidationError as error:
                sys.exit(str(error))
            valid = valid and record["valid"]
            print(f"{name}: {'valid' if record['valid'] else 'NOT valid'}, {record['seconds']} s")
            print("".join(f"  {defect}\n" for defect in record["defects"]), end="")
    return 0 if valid else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
