# benchmarks.adapters.saas_delivery — command line.
#
#   PYTHONPATH=scripts:. python3 -m benchmarks.adapters.saas_delivery fixture --out DIR
#   PYTHONPATH=scripts:. python3 -m benchmarks.adapters.saas_delivery report STAGE_DIR
#   PYTHONPATH=scripts:. python3 -m benchmarks.adapters.saas_delivery seal SOURCE_DIR ARCHIVE
#   PYTHONPATH=scripts:. python3 -m benchmarks.adapters.saas_delivery note STAGE_DIR TEXT [--attempt ID]
#
# Starting, resuming and grading a paid stage have no command yet: they come
# with the arms that can run inside the machine (P3).

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="saas_delivery")
    commands = parser.add_subparsers(dest="command", required=True)
    fixture = commands.add_parser("fixture", help="the no-spend run on the toy tasks, with stand-ins")
    fixture.add_argument("--out", type=Path, required=True, help="a new directory for the run")
    report = commands.add_parser("report", help="print a stage's report from its records")
    report.add_argument("stage", type=Path)
    seal = commands.add_parser("seal", help="encrypt one task's evaluator directory; asks for the passphrase")
    seal.add_argument("source", type=Path)
    seal.add_argument("archive", type=Path)
    note = commands.add_parser("note", help="log an action you took by hand while the stage ran (measure 13)")
    note.add_argument("stage", type=Path)
    note.add_argument("text")
    note.add_argument("--attempt", help="the attempt it belongs to")
    args = parser.parse_args(argv)

    if args.command == "fixture":
        from .stand_in import run_fixture
        if args.out.exists():
            parser.error(f"{args.out} already exists")
        print(run_fixture(args.out), end="")
    elif args.command == "report":
        from .report import render
        print(render(args.stage), end="")
    elif args.command == "note":
        from . import records as R
        if args.attempt and not (args.stage / R.ATTEMPTS_DIR / args.attempt).is_dir():
            parser.error(f"no attempt {args.attempt} in {args.stage}")
        R.log_event(args.stage, R.ACTOR_OPERATOR, R.EVENT_NOTE, args.text, args.attempt)
    else:
        from .seal import seal as seal_directory
        if args.archive.exists():
            parser.error(f"{args.archive} already exists")
        passphrase = getpass.getpass("Passphrase: ")
        if passphrase != getpass.getpass("Again: "):
            parser.error("the two passphrases differ")
        print(seal_directory(args.source, args.archive, passphrase))
        print(f"{args.source} is still readable: remove it, and list it under readable_copies "
              f"so that no attempt starts beside it.", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
