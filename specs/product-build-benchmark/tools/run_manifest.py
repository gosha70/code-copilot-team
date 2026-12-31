#!/usr/bin/env python3
"""The run record: what must be the same for two attempts to be shown in one table.

    run_manifest.py make --arm ARM --out FILE --builder-model M --builder-effort E --reviewer-model M
                         --stand-in-model M --cct-commit SHA [--automation automation.json]
    run_manifest.py observed --into FILE SESSIONS_DIR     after the attempt: the models its sessions really ran on
    run_manifest.py same A B        exit 0 if the two records match, else 1 with the keys that differ

`make` is run on the attempt's own machine at the start of EVERY attempt. It is never copied from another attempt:
a copy would say nothing about the machine it was copied to. A record holds
  - the hash of every frozen file of this directory (the plan, the request, the answer sheet, the stand-in's
    instructions, the checklist, the sheet, the report layout, the effort rules, the arms, every tool);
  - what was declared: the arm, the models, the effort, the commit of CCT;
  - what is in effect on this machine: the version of Claude Code, every Claude Code settings file whole, the
    environment variables that choose a model or an effort, every agent file with the model and effort it names,
    CCT's own configuration, and the driver's automation file.
`observed` adds what the session files show: every model that answered, with the number of answers.

`same` compares everything for two attempts of one arm. For two different arms it compares what all arms share: the
frozen files, the version of Claude Code, the declared models and effort, and the model variables of the environment.
The record made at the freeze is the reference; an attempt is pooled only if `same` passes against it and against the
other attempts of its arm.
"""
import argparse, hashlib, json, os, pathlib, re, subprocess, sys, time

HERE = pathlib.Path(__file__).resolve().parent.parent
FROZEN = ["plan.md", "request.md", "customer-answers.md", "stand-in.md", "checklist.md", "evaluation-sheet.md",
          "report-template.md", "effort-record.md", "arms.md"]
MODEL_VARIABLES = ["ANTHROPIC_MODEL", "ANTHROPIC_DEFAULT_OPUS_MODEL", "ANTHROPIC_DEFAULT_SONNET_MODEL",
                   "ANTHROPIC_DEFAULT_HAIKU_MODEL", "ANTHROPIC_SMALL_FAST_MODEL", "CLAUDE_CODE_SUBAGENT_MODEL",
                   "CLAUDE_CODE_EFFORT_LEVEL", "MAX_THINKING_TOKENS", "CCT_ROUTING_LLM"]
NOT_COMPARED = {"made_at"}
SHARED_BY_ALL_ARMS = {"frozen", "claude_code", "declared", "model_variables"}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def frozen_files(root: pathlib.Path = HERE) -> dict:
    files = [root / name for name in FROZEN]
    files += sorted(p for p in (root / "tools").iterdir() if p.is_file() and not p.name.startswith("test_"))
    return {str(p.relative_to(root)): sha(p.read_bytes()) for p in files}


def settings_in_effect(config: pathlib.Path, project: pathlib.Path) -> dict:
    out = {}
    for path in (config / "settings.json", config / "settings.local.json", project / ".claude" / "settings.json",
                 project / ".claude" / "settings.local.json", pathlib.Path("/etc/claude-code/managed-settings.json")):
        if not path.is_file():
            continue
        raw = path.read_bytes()
        entry = {"sha256": sha(raw)}
        try:
            data = json.loads(raw)
            for key in ("model", "effortLevel", "alwaysThinkingEnabled"):
                if key in data:
                    entry[key] = data[key]
            entry["env_names"] = sorted((data.get("env") or {}).keys())
        except ValueError:
            entry["unreadable"] = True
        out[str(path)] = entry
    return out


def agents_in_effect(config: pathlib.Path) -> dict:
    out = {}
    folder = config / "agents"
    for path in sorted(folder.glob("*.md")) if folder.is_dir() else []:
        text = path.read_text(errors="replace")
        entry = {"sha256": sha(text.encode())}
        for key in ("model", "effort"):
            found = re.search(rf"^{key}:\s*(\S+)", text, re.M)
            if found:
                entry[key] = found.group(1)
        out[path.name] = entry
    return out


def hashed(path: pathlib.Path):
    return sha(path.read_bytes()) if path.is_file() else None


def make(args) -> dict:
    version = subprocess.run([args.claude, "--version"], capture_output=True, text=True).stdout.strip()
    config = pathlib.Path(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude")).expanduser()
    cct = pathlib.Path(os.environ.get("CCT_HOME", "~/.cct")).expanduser()
    return {
        "made_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "frozen": frozen_files(),
        "claude_code": version,
        "declared": {"builder_model": args.builder_model, "builder_effort": args.builder_effort,
                     "reviewer_model": args.reviewer_model, "stand_in_model": args.stand_in_model,
                     "cct_commit": args.cct_commit},
        "arm": args.arm,
        "model_variables": {name: os.environ.get(name) for name in MODEL_VARIABLES},
        "settings": settings_in_effect(config, pathlib.Path(args.project)),
        "agents": agents_in_effect(config),
        "cct": {"harness.json": hashed(cct / "harness.json"), "providers.toml": hashed(cct / "providers.toml"),
                "automation.json": hashed(pathlib.Path(args.automation)) if args.automation else None},
    }


def observed(folder: pathlib.Path) -> dict:
    """Every model that answered in the session files under a folder, with the number of its answers."""
    counts: dict = {}
    for path in sorted(folder.rglob("*.jsonl")):
        seen = set()
        for line in path.read_text(errors="replace").splitlines():
            try:
                message = (json.loads(line).get("message") or {})
            except ValueError:
                continue
            if message.get("role") != "assistant" or not message.get("model"):
                continue
            key = message.get("id") or len(seen)
            if key in seen:
                continue
            seen.add(key)
            counts[message["model"]] = counts.get(message["model"], 0) + 1
    return counts


def differences(a: dict, b: dict, at: str = "", only=None) -> list[str]:
    out = []
    for key in sorted(set(a) | set(b)):
        if not at and (key in NOT_COMPARED or (only is not None and key not in only)):
            continue
        x, y = a.get(key), b.get(key)
        if isinstance(x, dict) and isinstance(y, dict):
            out += differences(x, y, f"{at}{key}.")
        elif x != y:
            out.append(f"{at}{key}")
    return out


def compare(a: dict, b: dict) -> list[str]:
    if a.get("arm") != b.get("arm"):
        return differences(a, b, only=SHARED_BY_ALL_ARMS)
    x, y = dict(a), dict(b)
    for record in (x, y):  # the same models must have answered; how often is the attempt's own business
        if "observed_models" in record:
            record["observed_models"] = sorted(record["observed_models"])
    return differences(x, y)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="what", required=True)
    m = sub.add_parser("make")
    for flag in ("--arm", "--out", "--builder-model", "--builder-effort", "--reviewer-model", "--stand-in-model", "--cct-commit"):
        m.add_argument(flag, required=True)
    m.add_argument("--project", default=".")
    m.add_argument("--automation", default="")
    m.add_argument("--claude", default=os.environ.get("BENCH_CLAUDE", "claude"))
    o = sub.add_parser("observed")
    o.add_argument("--into", required=True); o.add_argument("folder")
    s = sub.add_parser("same")
    s.add_argument("a"); s.add_argument("b")
    args = parser.parse_args(argv)
    if args.what == "make":
        pathlib.Path(args.out).write_text(json.dumps(make(args), indent=2, sort_keys=True) + "\n")
        return 0
    if args.what == "observed":
        path = pathlib.Path(args.into)
        record = json.loads(path.read_text())
        record["observed_models"] = observed(pathlib.Path(args.folder))
        path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
        for model, count in sorted(record["observed_models"].items()):
            print(f"{count:6d}  {model}")
        return 0
    diff = compare(json.loads(pathlib.Path(args.a).read_text()), json.loads(pathlib.Path(args.b).read_text()))
    for key in diff:
        print(key)
    return 1 if diff else 0


if __name__ == "__main__":
    sys.exit(main())
