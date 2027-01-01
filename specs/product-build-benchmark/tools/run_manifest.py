#!/usr/bin/env python3
"""The run record: what must be the same for two attempts to be shown in one table.

    run_manifest.py make --arm ARM --out FILE --builder-model M --builder-effort E --reviewer-model M
                         --reviewer-effort E --stand-in-model M --cct-commit SHA [--automation automation.json]
    run_manifest.py common [--project DIR]     exit 0 if this machine has the settings every arm shares
                                    (common-settings.json), else 1 with the keys that differ
    run_manifest.py same A B        exit 0 if two records have the same inputs, else 1 with the keys that differ
    run_manifest.py observed --into FILE SESSIONS_DIR     after the attempt: the models its sessions really ran on
    run_manifest.py models A [B]    exit 0 if the models that answered in A are the ones its set-up names (and, with a
                                    second attempt of the same arm, the same ones as in B), else 1 with what is wrong

`make` is run on the attempt's own machine at the start of EVERY attempt. It is never copied from another attempt:
a copy would say nothing about the machine it was copied to. A record holds
  - the hash of every frozen file of this directory (the plan, the request, the answer sheet, the stand-in's
    instructions, the checklist, the sheet, the report layout, the effort rules, the arms, every tool);
  - what was declared: the arm, the models, the effort, the commit of CCT;
  - what is in effect on this machine: the version of Claude Code, every Claude Code settings file whole, the
    permissions these files add up to and the model, effort and thinking they set, the environment variables that
    choose a model or an effort, every agent file with the model and effort it names, CCT's own configuration, and the
    driver's automation file.
`common` is run first. Comparing records only shows that machines are alike; this shows that they are as decided.
`observed` adds what the session files show: every model that answered, with the number of answers.

INPUTS AND RESULTS ARE CHECKED APART. `same` looks at the inputs only, everything `make` wrote, so a finished attempt
can be compared with the reference made at the freeze, which has no answers in it. `models` looks at the answers only.
An attempt is pooled only if both pass.

`same` compares every input for two attempts of one arm. For two different arms it compares what all arms share: the
frozen files, the version of Claude Code, the declared models and effort, the model variables of the environment, and
two things out of the settings files. The files themselves differ between arms (CCT's has hooks), so these two are
taken out and compared in a normal form:
  - the permissions: the rules of all files together, sorted, each once, and the mode that wins;
  - the model settings: every key about a model, an effort or thinking, and every variable of the `env` block that
    chooses one, with the value that wins. Every session but the main one gets its model and effort from here.
A shared input that is missing from either record, or one that could not be read, counts as a difference.
"""
from __future__ import annotations
import argparse, hashlib, json, os, pathlib, re, subprocess, sys, time

HERE = pathlib.Path(__file__).resolve().parent.parent
FROZEN = ["plan.md", "request.md", "customer-answers.md", "stand-in.md", "checklist.md", "evaluation-sheet.md",
          "report-template.md", "effort-record.md", "arms.md"]
# By pattern and not by a list: a new version of Claude Code brings new names.
MODEL_VARIABLE = re.compile(r"(ANTHROPIC|CLAUDE_CODE)_\w*(MODEL|EFFORT|THINKING)\w*|MAX_THINKING_TOKENS|CCT_ROUTING_LLM")
MODEL_KEY = re.compile(r"model|effort|thinking|^ultracode$", re.I)
NOT_AN_INPUT = {"made_at", "observed_models"}
SHARED_BY_ALL_ARMS = {"frozen", "claude_code", "declared", "model_variables", "permissions", "model_settings"}
RULE_LISTS = ("allow", "ask", "deny", "additionalDirectories")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def frozen_files(root: pathlib.Path = HERE) -> dict:
    files = [root / name for name in FROZEN]
    files += sorted(p for p in (root / "tools").iterdir() if p.is_file() and not p.name.startswith("test_"))
    return {str(p.relative_to(root)): sha(p.read_bytes()) for p in files}


def settings_files(config: pathlib.Path, project: pathlib.Path) -> list:
    """Every settings file Claude Code reads, weakest first, by a name that does not depend on the machine's paths."""
    return [(name, path) for name, path in (
        ("user/settings.json", config / "settings.json"),
        ("user/settings.local.json", config / "settings.local.json"),
        ("project/settings.json", project / ".claude" / "settings.json"),
        ("project/settings.local.json", project / ".claude" / "settings.local.json"),
        ("managed-settings.json", pathlib.Path("/etc/claude-code/managed-settings.json"))) if path.is_file()]


def settings_in_effect(files: list) -> dict:
    out = {}
    for name, path in files:
        raw = path.read_bytes()
        entry = {"sha256": sha(raw)}
        try:
            data = json.loads(raw)
            for key in ("model", "effortLevel", "alwaysThinkingEnabled"):
                if key in data:
                    entry[key] = data[key]
            entry["env_names"] = sorted((data.get("env") or {}).keys())
        except (ValueError, AttributeError, TypeError):
            entry["unreadable"] = True
        out[name] = entry
    return out


def permissions_in_effect(files: list) -> dict:
    """The permissions of all settings files in one normal form: order, repetition and the file a rule stands in do
    not matter; a rule, the mode or any other permission key does."""
    out: dict = {key: [] for key in RULE_LISTS}
    out["defaultMode"] = None
    unreadable = []
    for name, path in files:
        try:
            block = json.loads(path.read_bytes()).get("permissions") or {}
            for key, value in block.items():
                if key in RULE_LISTS:
                    if not isinstance(value, list) or not all(isinstance(rule, str) for rule in value):
                        raise ValueError(key)
                    out[key] = sorted(set(out[key]) | {rule.strip() for rule in value})
                else:
                    out[key] = value  # one value: the stronger file wins
        except (ValueError, AttributeError, TypeError):
            unreadable.append(name)
    if unreadable:
        out["unreadable"] = unreadable
    return out


def model_settings_in_effect(files: list) -> dict:
    """What the settings files together say about model, effort and thinking. The stronger file wins, key by key."""
    out: dict = {"env": {}}
    unreadable = []
    for name, path in files:
        try:
            data = json.loads(path.read_bytes())
            chosen = {key: value for key, value in data.items() if MODEL_KEY.search(key)}
            variables = {key: value for key, value in (data.get("env") or {}).items() if MODEL_VARIABLE.fullmatch(key)}
        except (ValueError, AttributeError, TypeError):
            unreadable.append(name)
            continue
        out.update(chosen)
        out["env"].update(variables)
    if unreadable:
        out["unreadable"] = unreadable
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
    files = settings_files(config, pathlib.Path(args.project))
    return {
        "made_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "frozen": frozen_files(),
        "claude_code": version,
        "declared": {"builder_model": args.builder_model, "builder_effort": args.builder_effort,
                     "reviewer_model": args.reviewer_model, "reviewer_effort": args.reviewer_effort,
                     "stand_in_model": args.stand_in_model, "cct_commit": args.cct_commit},
        "arm": args.arm,
        "model_variables": {name: value for name, value in os.environ.items() if MODEL_VARIABLE.fullmatch(name)},
        "settings": settings_in_effect(files),
        "permissions": permissions_in_effect(files),
        "model_settings": model_settings_in_effect(files),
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
            if message["model"] == "<synthetic>":  # written by Claude Code itself, for example for an error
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
        if not at and (key in NOT_AN_INPUT or (only is not None and key not in only)):
            continue
        x, y = a.get(key), b.get(key)
        if isinstance(x, dict) and isinstance(y, dict):
            out += differences(x, y, f"{at}{key}.")
        elif x != y:
            out.append(f"{at}{key}")
    return out


def compare(a: dict, b: dict) -> list[str]:
    """The inputs that differ. What the models answered is no input: see models_wrong."""
    if a.get("arm") == b.get("arm"):
        out = differences(a, b)
    else:
        out = differences(a, b, only=SHARED_BY_ALL_ARMS)
        out += [f"{key} (missing)" for key in sorted(SHARED_BY_ALL_ARMS) if key not in a or key not in b]
    for key in ("permissions", "model_settings"):
        if any((record.get(key) or {}).get("unreadable") for record in (a, b)):
            out.append(f"{key} (unreadable)")
    return out


def merged(files: list) -> tuple[dict, list]:
    """All settings files as one: objects are merged, lists are joined, for one value the stronger file wins."""
    def add(into: dict, more: dict):
        for key, value in more.items():
            if isinstance(value, dict) and isinstance(into.get(key), dict):
                add(into[key], value)
            elif isinstance(value, list) and isinstance(into.get(key), list):
                into[key] = into[key] + [v for v in value if v not in into[key]]
            else:
                into[key] = value
    out: dict = {}
    unreadable = []
    for name, path in files:
        try:
            data = json.loads(path.read_bytes())
            if not isinstance(data, dict):
                raise ValueError(name)
            add(out, data)
        except ValueError:
            unreadable.append(name)
    return out, unreadable


def not_decided(have: dict, want: dict, at: str = "") -> list[str]:
    """The keys of `have` that `want` does not name. What is empty sets nothing."""
    out = []
    for key, value in sorted(have.items()):
        if key not in want:
            out += [] if value is None or value == {} else [f"{at}{key}"]
        elif isinstance(value, dict) and isinstance(want[key], dict):
            out += not_decided(value, want[key], f"{at}{key}.")
    return out


def common_wrong(project: pathlib.Path) -> list[str]:
    """Where this machine is not as common-settings.json says. What a machine has beyond it, CCT's hooks for example,
    is no fault, with two exceptions: the permission lists are exactly these, and nothing else may say anything about a
    model, an effort or thinking, because it could override what was decided (a level for one model, for example)."""
    config = pathlib.Path(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude")).expanduser()
    found, unreadable = merged(settings_files(config, project))

    def look(want: dict, have, at: str) -> list[str]:
        out = []
        for key, value in want.items():
            there = have.get(key) if isinstance(have, dict) else None
            if isinstance(value, dict):
                out += look(value, there, f"{at}{key}.")
            elif isinstance(value, list):
                if not isinstance(there, list) or sorted(map(str, there)) != sorted(value):
                    out.append(f"{at}{key}")
            elif there != value or type(there) is not type(value):
                out.append(f"{at}{key}")
        return out

    if unreadable:
        return [f"{name} (unreadable)" for name in unreadable]
    want = json.loads((HERE / "tools" / "common-settings.json").read_text())
    return (look(want, found, "")
            + [f"{key} (not decided)" for key in not_decided(model_settings_in_effect(settings_files(config, project)), want)]
            + [f"{name} (set in the shell)" for name in sorted(os.environ) if MODEL_VARIABLE.fullmatch(name) and os.environ[name]])


def pinned(record: dict) -> dict:
    """What the aliases mean in this set-up, as far as it says so: {"sonnet": "claude-...", ...}"""
    variables = dict(record.get("model_variables") or {}, **((record.get("model_settings") or {}).get("env") or {}))
    return {alias: variables[name] for alias in ("opus", "sonnet", "haiku", "fable")
            if variables.get(name := f"ANTHROPIC_DEFAULT_{alias.upper()}_MODEL")}


def names_model(declared: str, answered: str) -> bool:
    """Is `answered` the model `declared` names? A full id, with or without its date, or one of the aliases."""
    if declared in ("opus", "sonnet", "haiku", "fable"):
        return answered.startswith(f"claude-{declared}-")
    return re.fullmatch(re.escape(declared) + r"(-\d{8})?", answered) is not None


def models_wrong(record: dict, other: dict | None = None) -> list[str]:
    """What is wrong with the models that answered in an attempt. Nothing recorded is wrong too."""
    answered = record.get("observed_models")
    if not answered:
        return ["no answer of any model is on record: run `observed` first"]
    declared = record.get("declared") or {}
    builder = declared.get("builder_model") or ""
    expected = [builder]
    if record.get("arm") == "cct-robust":  # the only arm with a second model
        expected.append(declared.get("reviewer_model") or "")
    out = [f"{name} is declared and never answered" for name in expected
           if not any(names_model(name, model) for model in answered)]
    pins = pinned(record)
    agents = {entry.get("model") for entry in (record.get("agents") or {}).values()} - {None, "inherit"}
    agents = {pins.get(name, name) for name in agents}
    # Claude Code's own helpers (the one that reads web pages, for example) run on the alias haiku, in every arm and only
    # when they are needed. So the model it is pinned to may answer, and two attempts may differ in it.
    helper = pins.get("haiku")
    agents |= {helper} - {None}
    lasting = lambda models: sorted(m for m in models or {} if not (helper and names_model(helper, m)))
    out += [f"{model} answered and nothing in the set-up names it" for model in sorted(answered)
            if not any(names_model(name, model) for name in [*expected, *agents])]
    if other is not None:
        if other.get("arm") != record.get("arm"):
            out.append("the two attempts are of different arms: their models are not expected to be the same")
        elif lasting(answered) != lasting(other.get("observed_models")):  # how often is the attempt's own business
            out.append("the two attempts were answered by different models")
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="what", required=True)
    m = sub.add_parser("make")
    for flag in ("--arm", "--out", "--builder-model", "--builder-effort", "--reviewer-model", "--reviewer-effort",
                 "--stand-in-model", "--cct-commit"):
        m.add_argument(flag, required=True)
    m.add_argument("--project", default=".")
    m.add_argument("--automation", default="")
    m.add_argument("--claude", default=os.environ.get("BENCH_CLAUDE", "claude"))
    c = sub.add_parser("common")
    c.add_argument("--project", default=".")
    o = sub.add_parser("observed")
    o.add_argument("--into", required=True); o.add_argument("folder")
    s = sub.add_parser("same")
    s.add_argument("a"); s.add_argument("b")
    w = sub.add_parser("models")
    w.add_argument("a"); w.add_argument("b", nargs="?")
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
    if args.what == "common":
        wrong = common_wrong(pathlib.Path(args.project))
    else:
        a = json.loads(pathlib.Path(args.a).read_text())
        b = json.loads(pathlib.Path(args.b).read_text()) if args.b else None
        wrong = compare(a, b) if args.what == "same" else models_wrong(a, b)
    for line in wrong:
        print(line)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
