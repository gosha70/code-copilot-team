#!/usr/bin/env python3
"""The run manifest: everything that must be the same for two attempts to be shown in one table.

    run_manifest.py make --out FILE --builder-model M --builder-effort E --reviewer-model M --stand-in-model M
                         --cct-commit SHA --auth-method METHOD [--settings ~/.claude/settings.json]
    run_manifest.py same A B        exit 0 if the two manifests match, else 1 with the keys that differ

A manifest holds the hash of every frozen file of this directory (the request, the answer sheet, the stand-in's
instructions, the checklist, the sheet, the report layout, the effort rules, the arms, every tool), the version of
Claude Code, the models and effort, the hash of the permissions block, the commit of CCT under test and the way Claude
Code is logged in. It is made once, before the first attempt. An attempt is pooled with others only if `same` says so.
"""
import argparse, hashlib, json, pathlib, subprocess, sys, time

HERE = pathlib.Path(__file__).resolve().parent.parent
FROZEN = ["request.md", "customer-answers.md", "stand-in.md", "checklist.md", "evaluation-sheet.md",
          "report-template.md", "effort-record.md", "arms.md"]
NOT_COMPARED = {"made_at"}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def frozen_files(root: pathlib.Path = HERE) -> dict:
    files = [root / name for name in FROZEN]
    files += sorted(p for p in (root / "tools").iterdir() if p.is_file() and not p.name.startswith("test_"))
    return {str(p.relative_to(root)): sha(p.read_bytes()) for p in files}


def make(args) -> dict:
    version = subprocess.run([args.claude, "--version"], capture_output=True, text=True).stdout.strip()
    settings = pathlib.Path(args.settings).expanduser()
    permissions = json.loads(settings.read_text()).get("permissions") if settings.exists() else None
    return {
        "made_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "frozen": frozen_files(),
        "claude_code": version,
        "builder": {"model": args.builder_model, "effort": args.builder_effort},
        "reviewer_model": args.reviewer_model,
        "stand_in_model": args.stand_in_model,
        "cct_commit": args.cct_commit,
        "auth_method": args.auth_method,
        "permissions_sha256": sha(json.dumps(permissions, sort_keys=True).encode()),
    }


def differences(a: dict, b: dict, at: str = "") -> list[str]:
    out = []
    for key in sorted(set(a) | set(b)):
        if not at and key in NOT_COMPARED:
            continue
        x, y = a.get(key), b.get(key)
        if isinstance(x, dict) and isinstance(y, dict):
            out += differences(x, y, f"{at}{key}.")
        elif x != y:
            out.append(f"{at}{key}")
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="what", required=True)
    m = sub.add_parser("make")
    for flag in ("--out", "--builder-model", "--builder-effort", "--reviewer-model", "--stand-in-model", "--cct-commit", "--auth-method"):
        m.add_argument(flag, required=True)
    m.add_argument("--settings", default="~/.claude/settings.json")
    m.add_argument("--claude", default="claude")
    s = sub.add_parser("same")
    s.add_argument("a"); s.add_argument("b")
    args = parser.parse_args(argv)
    if args.what == "make":
        pathlib.Path(args.out).write_text(json.dumps(make(args), indent=2, sort_keys=True) + "\n")
        return 0
    diff = differences(json.loads(pathlib.Path(args.a).read_text()), json.loads(pathlib.Path(args.b).read_text()))
    for key in diff:
        print(key)
    return 1 if diff else 0


if __name__ == "__main__":
    sys.exit(main())
