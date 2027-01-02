#!/usr/bin/env python3
"""The run record: what must be the same for two attempts to be shown in one table.

    run_manifest.py make --arm ARM --out FILE --builder-model M --builder-effort E --reviewer-model M
                         --reviewer-effort E --stand-in-model M --cct-commit SHA
    run_manifest.py common --arm ARM [--project DIR]     exit 0 if this machine has the settings every arm shares
                                    (common-settings.json) and, in cct-robust, the decided reviewer
                                    (reviewer-providers.toml), else 1 with what differs
    run_manifest.py launch RECORD ARGS...     claude-guard runs this before every launch, in the launch's own folder:
                                    prints the model, effort and permission mode a launch of `claude` with ARGS gets;
                                    exit 1 if they are not what RECORD declares or the settings there are not the
                                    decided ones. RECORD is the word none where no attempt runs (the stand-in)
    run_manifest.py send-plan RECORD SESSION     plain-plan, while the session shows its plan for approval: sends the plan
                                    file the session names, word for word, as the next text of ask-customer's mailbox,
                                    and puts on the attempt's log which launch sent which plan, and how far the session
                                    file went
    run_manifest.py approve RECORD SESSION N     then, when the customer answered text N with the approval of rule 4: puts
                                    the approval on the log, if N is the last plan sent, by the launch that runs, and
                                    the session still shows it unchanged
    run_manifest.py automation FILE [--into RECORD]       cct-robust, before the driver starts: exit 0 if the driver's
                                    file has the decided values (automation-decided.json), else 1 with the keys that
                                    differ. --into puts the whole file on record
    run_manifest.py same A B        exit 0 if two records have the same inputs, else 1 with the keys that differ
    run_manifest.py observed --into FILE SESSIONS_DIR     after the attempt: the models its sessions really ran on
    run_manifest.py launches RECORD CALLS SESSIONS     after the attempt: the same judgement over every launch the guard
                                    wrote down, and whether that record is whole: one start and one end for each call; for
                                    each launch a message in the session's main file under SESSIONS (~/.claude/projects)
                                    from the time it ran and among the lines it added there, which the guard counts at its
                                    start and end; no message from a time without a launch, none outside the lines of every
                                    launch; and no permission mode in a session file that its launches were not given
    run_manifest.py models A [B]    exit 0 if the models that answered in A are the ones its set-up names (and, with a
                                    second attempt of the same arm, the same ones as in B), else 1 with what is wrong

`make` is run on the attempt's own machine at the start of EVERY attempt. It is never copied from another attempt:
a copy would say nothing about the machine it was copied to. A record holds
  - the hash of every frozen file of this directory (the plan, the request, the answer sheet, the stand-in's
    instructions, the checklist, the sheet, the report layout, the effort rules, the arms, every tool);
  - what was declared: the arm, the models, the effort, the commit of CCT;
  - what is in effect on this machine: the version of Claude Code, every Claude Code settings file whole, the
    permissions these files add up to and the model, effort and thinking they set, the environment variables that
    choose a model or an effort, every agent file with the model and effort it names, every file that instructs a
    session (CLAUDE.md, rules, skills, hooks, commands, agents; the user's and the project's), and CCT's own
    configuration: the reviewer's profile it really uses (CCT_PROVIDER_PROFILE goes before the file in its folder)
    and every CCT_ variable, by its value only if it is a known setting of the benchmark and never a credential; the
    other settings that decide what a session may do (sandbox, hooks). It gives the attempt an id and names its one log
    of launches, --calls, which the guard has to write to. The time CCT was installed at is left out: it differs between two machines that are alike.
Without a version of Claude Code there is no record: two unknown versions would look like the same one.
The driver's automation file does not exist yet at the start, and the arm decides a part of it (the test command, for
example). So it is no input: `automation` checks the decided part when the file is there.
`common` is run first. Comparing records only shows that machines are alike; this shows that they are as decided.
`observed` adds what the session files show: every model that answered, with the number of answers.

INPUTS AND RESULTS ARE CHECKED APART. `same` looks at the inputs only, everything `make` wrote, so a finished attempt
can be compared with the reference made at the freeze, which has no answers in it. `models` looks at the answers only, and
`launches` at how each session was started. A record describes the machine at the start; the driver works in a clone
of its own later, so what a launch gets is judged there and then. An attempt is pooled only if all three pass.

`same` compares every input for two attempts of one arm. For two different arms it compares what all arms share: the
frozen files, the version of Claude Code, the declared models and effort, the model variables of the environment, and
three things out of the settings files. The files themselves differ between arms (CCT's has hooks), so these are
taken out and compared in a normal form:
  - the permissions: the rules of all files together, sorted, each once, and the mode that wins;
  - the model settings: every key about a model, an effort or thinking, and every variable of the `env` block that
    chooses one, with the value that wins. Every session but the main one gets its model and effort from here;
  - the effort the builder gets from them. The value alone does not say it: newer models ignore `effortLevel` in the
    user's file and follow it in a project's.
A shared input that is missing from either record, or one that could not be read, counts as a difference.
"""
from __future__ import annotations
import argparse, datetime, hashlib, importlib.machinery, importlib.util, json, os, pathlib, re, subprocess, sys, time, uuid

HERE = pathlib.Path(__file__).resolve().parent.parent
FROZEN = ["plan.md", "request.md", "customer-answers.md", "stand-in.md", "checklist.md", "evaluation-sheet.md",
          "report-template.md", "effort-record.md", "arms.md"]
# By pattern and not by a list: a new version of Claude Code brings new names.
MODEL_VARIABLE = re.compile(r"(ANTHROPIC|CLAUDE_CODE)_\w*(MODEL|EFFORT|THINKING)\w*|MAX_THINKING_TOKENS|CCT_ROUTING_LLM")
MODEL_KEY = re.compile(r"model|effort|thinking|^ultracode$", re.I)
NOT_AN_INPUT = {"made_at", "attempt", "observed_models", "observed_main_models", "automation"}
SHARED_BY_ALL_ARMS = {"frozen", "claude_code", "declared", "model_variables", "permissions", "model_settings",
                      "effort_from_settings", "access"}
MANAGED = pathlib.Path("/etc/claude-code")
INSTRUCTIONS = ("CLAUDE.md", "rules", "skills", "hooks", "commands", "agents")  # files and folders of ~/.claude
DECIDED_AUTOMATION = json.loads((HERE / "tools" / "automation-decided.json").read_text())
# Settings beside the permissions that decide what a session may do: the same in every arm, as the common settings say.
# Hooks are the one exception. CCT brings its own, so they are held against the attempt's own record.
ACCESS = ("disableAllHooks", "sandbox", "autoMode", "agent", "enabledPlugins", "allowManagedPermissionRulesOnly",
          "allowManagedHooksOnly", "plansDirectory")   # the last keeps plan files where `approve` looks for them
# The CCT_ variables whose value goes on record. Of any other one only the name does: it can hold a key.
CCT_SETTINGS = ("CCT_REVIEW_TIMEOUT_SEC", "CCT_REVIEW_MAX_ROUNDS", "CCT_REVIEW_DIFF_MAX_LINES", "CCT_REVIEW_ADVISORY",
                "CCT_REVIEW_CLAIM_TIMEOUT_SEC", "CCT_PEER_REVIEW_ENABLED", "CCT_AUTOBUILD_PROFILE", "CCT_ROUTING_LLM")
NO_VALUE = "(set, value not recorded)"
APPROVAL = "That sounds right. Go ahead."   # customer-answers.md, rule 4: the answer to a plan that contradicts nothing
ASK_CUSTOMER_DIR = "~/.ask-customer"        # the mailbox of tools/ask-customer, unless $ASK_CUSTOMER_DIR names another
RULE_LISTS = ("allow", "ask", "deny", "additionalDirectories")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def frozen_files(root: pathlib.Path = HERE) -> dict:
    files = [root / name for name in FROZEN]
    files += sorted(p for p in (root / "tools").iterdir() if p.is_file() and not p.name.startswith("test_"))
    return {str(p.relative_to(root)): sha(p.read_bytes()) for p in files}


def roots_above(project: pathlib.Path) -> list:
    """Where else the local settings file can stand: at the repository's root, and in a worktree at the main checkout's."""
    def ask(what: str):
        try:
            r = subprocess.run(["git", "-C", str(project), "rev-parse", what], capture_output=True, text=True)
        except OSError:
            return None
        return (project / r.stdout.strip()).resolve() if r.returncode == 0 and r.stdout.strip() else None
    root, common = ask("--show-toplevel"), ask("--git-common-dir")
    found = [("root", root), ("main-checkout", common.parent if common and common.name == ".git" else None)]
    seen, out = {project.resolve()}, []
    for name, place in found:
        if place and place not in seen:
            seen.add(place)
            out.append((name, place))
    return out


class Given:
    """Settings given as text in the --settings flag, read like a file."""
    def __init__(self, text: str):
        self.text = text

    def read_bytes(self) -> bytes:
        return self.text.encode()

    def is_file(self) -> bool:
        return True


def settings_files(config: pathlib.Path, project: pathlib.Path, flags=()) -> list:
    """Every settings file Claude Code reads, weakest first, by a name that does not depend on the machine's paths."""
    files = [
        ("user/settings.json", config / "settings.json"),
        ("user/settings.local.json", config / "settings.local.json"),
        ("project/settings.json", project / ".claude" / "settings.json"),
        ("project/settings.local.json", project / ".claude" / "settings.local.json"),
        *[(f"{name}/settings.local.json", root / ".claude" / "settings.local.json") for name, root in roots_above(project)],
        *[(f"flag-{i}/settings", given) for i, given in enumerate(flags)],
        ("managed-settings.json", MANAGED / "managed-settings.json")]
    files += [(f"managed-settings.d/{path.name}", path) for path in sorted((MANAGED / "managed-settings.d").glob("*.json"))]
    return [(name, path) for name, path in files if path.is_file()]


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


def add(into: dict, more: dict):
    """Lay a stronger settings file over the weaker ones."""
    for key, value in more.items():
        if isinstance(value, dict) and isinstance(into.get(key), dict):
            add(into[key], value)
        elif isinstance(value, list) and isinstance(into.get(key), list):
            into[key] = into[key] + [v for v in value if v not in into[key]]
        else:
            into[key] = value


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
        add(out, chosen)
        out["env"].update(variables)
    if unreadable:
        out["unreadable"] = unreadable
    return out


def ignores_the_plain_key(model: str) -> bool:
    """Opus, Sonnet and Haiku from 5.5 on and Fable from 5.2 on ignore `effortLevel` in the user's settings file
    (documentation of Claude Code, model-config, read on 2027-01-01)."""
    found = re.match(r"claude-(opus|sonnet|haiku|fable)-(\d+)(?:-(\d{1,2}))?(?!\d)", model)
    return bool(found) and (int(found[2]), int(found[3] or 0)) >= ((5, 2) if found[1] == "fable" else (5, 5))


def effort_from_settings(files: list, model: str):
    """The effort `model` gets from the settings files, None if they give it none. The strongest file that says
    something for this model decides, and in one file a level for the model goes before the plain key. A variable
    (CLAUDE_CODE_EFFORT_LEVEL) would go before all of this; it is compared on its own."""
    for name, path in reversed(files):
        try:
            data = json.loads(path.read_bytes())
            level = ((data.get("modelSettings") or {}).get(model) or {}).get("effortLevel")
            if not level and not (name.startswith("user/") and ignores_the_plain_key(model)):
                level = data.get("effortLevel")
        except (ValueError, AttributeError, TypeError):
            continue  # named as unreadable by model_settings_in_effect
        if level:
            return level
    return None


def agents_in_effect(config: pathlib.Path) -> dict:
    out = {}
    folder = config / "agents"
    for path in sorted(folder.rglob("*.md")) if folder.is_dir() else []:
        text = path.read_text(errors="replace")
        entry = {"sha256": sha(text.encode())}
        for key in ("model", "effort"):
            found = re.search(rf"^{key}:\s*(\S+)", text, re.M)
            if found:
                entry[key] = found.group(1)
        out[str(path.relative_to(folder))] = entry
    return out


def instructions_in_effect(config: pathlib.Path, project: pathlib.Path) -> dict:
    """The hash of every file that tells a session what to do, by a name that does not depend on the machine's paths."""
    out = {}
    places = [("user", config, name) for name in INSTRUCTIONS]
    places += [("project", project, "CLAUDE.md"), ("project", project, "CLAUDE.local.md")]
    places += [("project", project, f".claude/{name}") for name in INSTRUCTIONS]
    for whose, root, name in places:
        place = root / name
        for path in [place] if place.is_file() else sorted(p for p in place.rglob("*") if p.is_file()):
            out[f"{whose}/{path.relative_to(root)}"] = sha(path.read_bytes())
    return out


def installed_cct(path: pathlib.Path):
    """The hash of what CCT says about its installation, without the time it was installed at."""
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_bytes())
        data.pop("installed_at", None)
    except (ValueError, AttributeError, TypeError):
        return hashed(path)
    return sha(json.dumps(data, sort_keys=True).encode())


def version_of(claude: str) -> str:
    try:
        r = subprocess.run([claude, "--version"], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise SystemExit(f"run_manifest: no record: {claude} --version: {type(error).__name__}")
    text = r.stdout.strip()
    if r.returncode or not re.match(r"\d+\.\d+", text):
        raise SystemExit(f"run_manifest: no record: {claude} --version gave no version (exit {r.returncode}, {text[:80]!r})")
    return text


def hashed(path: pathlib.Path):
    return sha(path.read_bytes()) if path.is_file() else None


def config_folder() -> pathlib.Path:
    return pathlib.Path(os.environ.get("CLAUDE_CONFIG_DIR", "~/.claude")).expanduser()


def reviewer_profile() -> pathlib.Path:
    """The file CCT's runner takes the reviewer from (scripts/review-round-runner.sh:117)."""
    home = pathlib.Path(os.environ.get("CCT_HOME") or "~/.cct").expanduser()
    return pathlib.Path(os.environ.get("CCT_PROVIDER_PROFILE") or home / "providers.toml")


def cct_variables() -> dict:
    """Every CCT_ variable that is set. Two of them hold a path, which says nothing about the set-up; the file that
    CCT_PROVIDER_PROFILE names is on record by its hash."""
    return {name: value if name in CCT_SETTINGS else "(set)" if name == "CCT_PROVIDER_PROFILE" else NO_VALUE
            for name, value in os.environ.items() if name.startswith("CCT_") and name != "CCT_HOME" and value}


def access_in_effect(files: list) -> dict:
    found, _ = merged(files)
    return {key: sha(json.dumps(found[key], sort_keys=True).encode()) for key in ACCESS if found.get(key) not in (None, {}, [])}


def hooks_in_effect(files: list):
    hooks = merged(files)[0].get("hooks")
    return sha(json.dumps(hooks, sort_keys=True).encode()) if hooks else None


def make(args) -> dict:
    version = version_of(args.claude)
    config = config_folder()
    cct = pathlib.Path(os.environ.get("CCT_HOME", "~/.cct")).expanduser()
    files = settings_files(config, pathlib.Path(args.project))
    return {
        "made_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        # One attempt has one log of its launches, and every line in it carries the attempt's id.
        "attempt": {"id": str(uuid.uuid4()), "calls": str(pathlib.Path(args.calls).resolve())},
        "frozen": frozen_files(),
        "claude_code": version,
        "declared": {"builder_model": args.builder_model, "builder_effort": args.builder_effort,
                     "reviewer_model": args.reviewer_model, "reviewer_effort": args.reviewer_effort,
                     "stand_in_model": args.stand_in_model, "cct_commit": args.cct_commit},
        "arm": args.arm,
        "model_variables": {name: value for name, value in os.environ.items() if MODEL_VARIABLE.fullmatch(name)},
        "settings": settings_in_effect(files),
        "permissions": permissions_in_effect(files),
        "access": access_in_effect(files),
        "hooks": hooks_in_effect(files),
        "model_settings": model_settings_in_effect(files),
        "effort_from_settings": {args.builder_model: effort_from_settings(files, args.builder_model)},
        "agents": agents_in_effect(config),
        "instructions": instructions_in_effect(config, pathlib.Path(args.project)),
        "cct": {"harness.json": installed_cct(cct / "harness.json"), "providers.toml": hashed(reviewer_profile()),
                "variables": cct_variables()},
    }


def observed(folder: pathlib.Path, main_only: bool = False) -> dict:
    """Every model that answered in the session files under a folder, with the number of its answers. With main_only,
    in the main files alone, <project>/<session>.jsonl, and not in the files of subagents."""
    counts: dict = {}
    for path in sorted(folder.rglob("*.jsonl")):
        if main_only and len(path.relative_to(folder).parts) > 2:
            continue
        seen = set()
        for line in lines_of(path):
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
        out += [f"cct.variables.{name} (value not recorded)" for name, value in sorted(((a.get("cct") or {}).get("variables") or {}).items())
                if value == NO_VALUE and f"cct.variables.{name}" not in out]   # whether the two are equal is not known
    else:
        out = differences(a, b, only=SHARED_BY_ALL_ARMS)
        out += [f"{key} (missing)" for key in sorted(SHARED_BY_ALL_ARMS) if key not in a or key not in b]
    for key in ("permissions", "model_settings"):
        if any((record.get(key) or {}).get("unreadable") for record in (a, b)):
            out.append(f"{key} (unreadable)")
    if not (a.get("claude_code") and b.get("claude_code")) and "claude_code (missing)" not in out:
        out.append("claude_code (missing)")
    return out


def merged(files: list) -> tuple[dict, list]:
    """All settings files as one: objects are merged, lists are joined, for one value the stronger file wins."""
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


def unlike(want: dict, have, at: str = "") -> list[str]:
    """The keys of `want` that `have` does not hold with the same value. The order of a list does not matter."""
    out = []
    for key, value in want.items():
        there = have.get(key) if isinstance(have, dict) else None
        if isinstance(value, dict):
            out += unlike(value, there, f"{at}{key}.")
        elif isinstance(value, list):
            text = lambda item: json.dumps(item, sort_keys=True)   # the order of keys says nothing either
            if not isinstance(there, list) or sorted(map(text, there)) != sorted(map(text, value)):
                out.append(f"{at}{key}")
        elif there != value or type(there) is not type(value):
            out.append(f"{at}{key}")
    return out


def automation_wrong(path: pathlib.Path) -> list[str]:
    """Where the driver's file is not as automation-decided.json says. In the sections that are decided whole, a key
    nobody decided is wrong too; the test and setup commands and the branch's name are the arm's own business."""
    try:
        data = json.loads(path.read_bytes())
        if not isinstance(data, dict):
            raise ValueError(path.name)
    except (OSError, ValueError):
        return [f"{path.name} (unreadable)"]
    whole = [key for key in ("phases", "build", "review", "caps") if isinstance(data.get(key), dict)]
    return (unlike(DECIDED_AUTOMATION, data)
            + [f"{key} (not decided)" for section in whole
               for key in not_decided(data[section], DECIDED_AUTOMATION[section], f"{section}.")])


def common_wrong(project: pathlib.Path, arm: str = "", flags=()) -> list[str]:
    """Where this machine is not as common-settings.json says. What a machine has beyond it, CCT's hooks for example,
    is no fault, with two exceptions: the permissions are exactly these, without any other rule list or key (an "ask" rule
    would go before "allow"), and nothing else may say anything about a model, an effort or thinking, because it could override what was decided (a level for one model, for example)."""
    files = settings_files(config_folder(), project, flags)
    found, unreadable = merged(files)

    if unreadable:
        return [f"{name} (unreadable)" for name in unreadable]
    want = json.loads((HERE / "tools" / "common-settings.json").read_text())
    block = {key: value for key, value in (found.get("permissions") or {}).items() if value != []}
    wrong = (unlike(want, found)
             + [f"{key} (not decided)" for key in not_decided(block, want["permissions"], "permissions.")]
             + [f"{key} (not decided)" for key in not_decided({key: found[key] for key in ACCESS if found.get(key) != [] and key in found}, want)]
             + (["hooks (not decided)"] if found.get("hooks") and arm.startswith("plain") else [])   # only CCT brings any
             + [f"{key} (not decided)" for key in not_decided(model_settings_in_effect(files), want)]
             + [f"{name} (set in the shell)" for name in sorted(os.environ) if MODEL_VARIABLE.fullmatch(name) and os.environ[name]])
    # Is the decided effort one the builder follows? Read as if common-settings.json were the user's file, which it becomes.
    model = want["model"]
    decided = effort_from_settings([("user/common", HERE / "tools" / "common-settings.json")], model)
    effort = effort_from_settings(files, model)
    if not decided:
        wrong.append(f"{model} gets no effort from these settings")
    elif effort != decided and not wrong:  # else the line above already names the cause
        wrong.append(f"{model} gets the effort {effort} and not {decided}")
    if arm == "cct-robust" and hashed(reviewer_profile()) != hashed(HERE / "tools" / "reviewer-providers.toml"):
        wrong.append("the reviewer's profile is not reviewer-providers.toml")
    if arm.startswith("cct-"):
        wrong += [f"{name} (set in the shell)" for name in sorted(cct_variables()) if not MODEL_VARIABLE.fullmatch(name)]
    return wrong


# The flags the arms, the driver and the reviewer start `claude` with. Any other one could change what a session may do,
# which settings it reads, which model steps in or whether it leaves a session file, and nobody decided it.
FLAGS_WITH_VALUE = ("--model", "--effort", "--permission-mode", "--output-format", "--max-turns", "--resume", "-r", "--session-id")
FLAGS_ALONE = ("-p", "--print", "--verbose")
SESSION_ID = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.I)


def effective(flags: dict, files: list, restored=None) -> dict:
    """The model, effort and permission mode a launch gets, in the order the documentation gives (model-config and
    settings-reference, read on 2027-01-01). `restored` is the mode a session that is taken up again ended in: in a
    terminal Claude Code brings it back unless a flag names one (sessions, "Permission mode on resume")."""
    found, _ = merged(files)
    variables = dict(os.environ, **{k: str(v) for k, v in (found.get("env") or {}).items() if v not in ("", None)})
    model = flags.get("--model") or variables.get("ANTHROPIC_MODEL") or found.get("model")
    if model in ("opus", "sonnet", "haiku", "fable"):
        model = variables.get(f"ANTHROPIC_DEFAULT_{model.upper()}_MODEL") or model
    terminal = not (flags.get("-p") or flags.get("--print"))
    mode = "bypassPermissions" if "--dangerously-skip-permissions" in flags else (
        flags.get("--permission-mode") or (restored if terminal else None)
        or (found.get("permissions") or {}).get("defaultMode") or "default")
    return {"model": model, "permission_mode": "default" if mode == "manual" else mode,
            "effort": variables.get("CLAUDE_CODE_EFFORT_LEVEL") or flags.get("--effort") or effort_from_settings(files, model or "")}


def role(got: dict, record: dict):
    """The effort and the permission modes of the role this launch's model plays in this arm, or None."""
    declared, arm = record.get("declared") or {}, record.get("arm")
    building = json.loads((HERE / "tools" / "common-settings.json").read_text())["permissions"]["defaultMode"]
    model = got.get("model") or ""
    if names_model(declared.get("builder_model") or "", model):
        return declared.get("builder_effort"), [building] + (["plan"] if arm == "plain-plan" else [])
    if arm == "cct-robust" and names_model(declared.get("reviewer_model") or "", model):
        return declared.get("reviewer_effort"), ["plan"]
    return None


def role_wrong(got: dict, record: dict) -> list[str]:
    """Is this what the builder or the reviewer of this arm runs on?"""
    found = role(got, record)
    if not found:
        return [f"model {got.get('model') or '(none)'}, which is neither the builder nor the reviewer"]
    effort, modes = found
    return ([] if got.get("effort") == effort else [f"effort {got.get('effort')} and not {effort}"]) + (
        [] if got.get("permission_mode") in modes else [f"permission mode {got.get('permission_mode')} and not {' or '.join(modes)}"])


def lines_of(path: pathlib.Path) -> list[str]:
    """The lines of a session file as the guard counts them: by the newline alone, which is all that ends a line of JSON
    (str.splitlines would also break at characters JSON leaves inside a string)."""
    text = path.read_text(errors="replace")
    return text.split("\n")[:-1] if text.endswith("\n") else text.split("\n") if text else []


def ended_in(session: str):
    """The permission mode a session's main file says it was in last, or None if no file says so or two disagree. Claude
    Code 2.1.358 writes {"type": "permission-mode", "permissionMode": ...} lines, and the mode on the user's messages."""
    last = set()
    for path in (config_folder() / "projects").glob(f"*/{session}.jsonl"):
        mode = None
        for text in lines_of(path):
            try:
                value = json.loads(text).get("permissionMode")
            except (ValueError, AttributeError):
                continue
            mode = value if isinstance(value, str) else mode
        last.add(mode)
    return last.pop() if len(last) == 1 else None


def launch(argv: list, project: pathlib.Path, record: dict | None) -> tuple[dict, list[str]]:
    """What one launch of `claude` with these arguments gets in this folder, and what is wrong with it."""
    flags, given, loose = {}, [], []
    if argv and not argv[0].startswith("-"):   # `claude mcp ...`, for example
        loose.append("a command or a prompt before the flags (not decided)")
    i = 0
    while i < len(argv) and argv[i] != "--":   # what follows is the prompt
        name, with_value, value = argv[i].partition("=")
        i += 1
        if not name.startswith("-"):
            continue
        if name not in FLAGS_WITH_VALUE and name not in FLAGS_ALONE:
            loose.append(f"{name} (not decided)")
        if name in FLAGS_WITH_VALUE or name == "--settings":
            if not with_value and i < len(argv) and not (name in ("--resume", "-r") and argv[i].startswith("-")):
                value = argv[i]
                i += 1
            if name == "--settings":
                given.append(pathlib.Path(value) if (project / value).is_file() else Given(value))
            elif name in ("--resume", "-r") and not SESSION_ID.fullmatch(value):   # else nobody knows which session it was
                loose.append("--resume without the id of a session")
        flags[name] = value or True
    given = [project / g if isinstance(g, pathlib.Path) else g for g in given]
    files = settings_files(config_folder(), project, given)
    resumed = next((v for k, v in flags.items() if k in ("--resume", "-r") and isinstance(v, str) and SESSION_ID.fullmatch(v)), None)
    before = ended_in(resumed) if resumed else None
    got = effective(flags, files, before)
    if record is None:   # what is worked out above would be untrue if some of the settings were not read
        return got, [line for line in loose if line.startswith("--setting-sources")]
    wrong = common_wrong(project, flags=given) + loose + role_wrong(got, record)
    if resumed:   # a session taken up again brings back its own model and mode, unless the flags name them
        if not all(flags.get(name) for name in ("--model", "--effort", "--permission-mode")):
            wrong.append("a resume names --model, --effort and --permission-mode")
        if before is None:
            wrong.append("the mode its session ended in is not on record")
        elif got["permission_mode"] != before:   # plan before the customer approved, the build's mode after
            wrong.append(f"permission mode {got['permission_mode']}, but its session ended in {before}")
    if plans_first(got, record):   # plain-plan builds only after the customer approved its plan
        if not resumed and got["permission_mode"] != "plan":
            wrong.append("a new session of plain-plan starts in plan")
        elif resumed and got["permission_mode"] != "plan" and not approvals(record, resumed):
            wrong.append("no approval of its plan is on record for this session")
    if record.get("arm") == "cct-robust" and hashed(reviewer_profile()) != (record.get("cct") or {}).get("providers.toml"):
        wrong.append("the reviewer's profile is not the recorded one")
    if hooks_in_effect(files) != record.get("hooks"):
        wrong.append("hooks (not as recorded)")
    log = (record.get("attempt") or {}).get("calls")
    if not log or str(pathlib.Path(os.environ.get("BENCH_CALLS") or ".").resolve()) != log:
        wrong.append("BENCH_CALLS is not the log of this attempt")
    return got, wrong


def plans_first(got: dict, record: dict) -> bool:
    """Is this the builder of plain-plan, which plans first and builds only after an approval?"""
    builder = (record.get("declared") or {}).get("builder_model") or ""
    return record.get("arm") == "plain-plan" and names_model(builder, got.get("model") or "")


def transcript_counts(session: str) -> dict:
    """How many lines each main file of a session has, by its name under ~/.claude/projects, as the guard counts them."""
    projects = config_folder() / "projects"
    return {str(p.relative_to(projects)): p.read_bytes().count(b"\n") for p in sorted(projects.glob(f"*/{session}.jsonl"))}


def counted_part(path: pathlib.Path, n: int):
    """The bytes of a file up to and with its n-th newline, or None if it has fewer."""
    try:
        data = path.read_bytes()
    except OSError:
        return None
    at = 0
    for _ in range(n):
        at = data.find(b"\n", at) + 1
        if not at:
            return None
    return data[:at]


def log_lines(record: dict) -> list[dict]:
    """The lines of the attempt's log that can be read, in order."""
    try:
        texts = lines_of(pathlib.Path((record.get("attempt") or {}).get("calls") or "/nonexistent"))
    except OSError:
        return []
    out = []
    for text in texts:
        try:
            line = json.loads(text)
        except ValueError:
            continue
        if isinstance(line, dict):
            out.append(line)
    return out


def ours(line: dict, record: dict) -> bool:
    return bool(line.get("attempt")) and line["attempt"] == (record.get("attempt") or {}).get("id")


def running_launch(lines: list, record: dict, session: str):
    """The call id of the one launch of the session that runs now: a start in this attempt's log, and no end yet."""
    ended = {line.get("call") for line in lines if line.get("event") in ("end", "killed")}
    open_ = [line["call"] for line in lines if line.get("event") == "start" and ours(line, record)
             and line.get("session") == session and line.get("call") not in ended]
    return open_[0] if len(open_) == 1 else None


def plan_file_of(session: str):
    """The plan file the session's main file names last, as Claude Code 2.1.358 writes it: an attachment of the type
    plan_mode with planFilePath. A subagent's plan does not count. None if there is none, or two main files disagree."""
    found = set()
    for path in (config_folder() / "projects").glob(f"*/{session}.jsonl"):
        last = None
        for text in lines_of(path):
            try:
                attached = (json.loads(text).get("attachment") or {})
            except (ValueError, AttributeError):
                continue
            if (isinstance(attached, dict) and attached.get("type") == "plan_mode" and not attached.get("isSubAgent")
                    and isinstance(attached.get("planFilePath"), str)):
                last = attached["planFilePath"]
        found.add(last)
    return pathlib.Path(found.pop()) if len(found) == 1 and None not in found else None


def approvals_in(lines: list, record: dict) -> dict:
    """{session: [how far its files went at each approval]}, for the approvals that count: each must follow the sending
    of that very plan, as text n, by a launch of that session in this attempt, and come no earlier in the session file."""
    starts = {line.get("call"): line for line in lines if line.get("event") == "start" and ours(line, record)}
    sent, out = [], {}
    counts = lambda value: stretch(value, {}) is not None
    for line in lines:
        if not ours(line, record) or not counts(line.get("transcript")):
            continue
        if line.get("event") == "plan-sent" and (starts.get(line.get("call")) or {}).get("session") == line.get("session"):
            sent.append(line)
        elif line.get("event") == "approval" and any(
                s["session"] == line.get("session") and s.get("question") == line.get("question") and s.get("plan_sha256") == line.get("plan_sha256")
                and all(line["transcript"].get(path, 0) >= n for path, n in s["transcript"].items()) for s in sent):
            out.setdefault(line["session"], []).append(line["transcript"])
    return out


def approvals(record: dict, session: str) -> list[dict]:
    """The approvals of a session's plan that count, from the attempt's log."""
    return approvals_in(log_lines(record), record).get(session, [])


def mailbox():
    """tools/ask-customer as a module: the same mailbox, numbering and log for a plan the operator sends."""
    loader = importlib.machinery.SourceFileLoader("ask_customer", str(HERE / "tools" / "ask-customer"))
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader("ask_customer", loader))
    loader.exec_module(module)
    return module


def write_log(record: dict, line: dict):
    with open(record["attempt"]["calls"], "a") as f:
        f.write(json.dumps(dict(line, time=datetime.datetime.now(datetime.timezone.utc).isoformat(), attempt=record["attempt"]["id"])) + "\n")


def shown_plan(record: dict, session: str):
    """The plan file the running session shows, and the launch that runs, or what is wrong."""
    if not SESSION_ID.fullmatch(session):
        return None, None, ["name the session by its id, as the guard's record has it"]
    if not (record.get("attempt") or {}).get("calls"):
        return None, None, ["the run record names no log"]
    call = running_launch(log_lines(record), record, session)
    if not call:
        return None, None, [f"no launch of session {session} runs now: a plan is sent and approved while its session shows it"]
    plan = plan_file_of(session)
    plans = (config_folder() / "plans").resolve()
    if plan is None or plans not in plan.expanduser().resolve().parents or not plan.is_file():
        return None, None, [f"the session file names no plan file of its own in {plans}"]
    return plan, call, []


def send_plan(record: dict, session: str) -> list[str]:
    """plain-plan, step 3: send the plan the running session shows, word for word from its plan file, to the customer as
    the next text of ask-customer's mailbox, and put on the attempt's log which launch sent which plan as which text and
    how far the session file went then."""
    plan, call, wrong = shown_plan(record, session)
    if wrong:
        return wrong
    text = plan.read_text(errors="replace")
    n = mailbox().send(text)
    write_log(record, {"event": "plan-sent", "session": session, "call": call, "question": n, "plan": plan.name,
                       "plan_sha256": sha(text.encode()), "transcript": transcript_counts(session)})
    print(f"the plan went to the customer as text {n}; wait for the answer with: ask-customer --wait {n}")
    return []


def approve(record: dict, session: str, n: int) -> list[str]:
    """plain-plan, step 5: put the customer's approval of the plan on record, before the operator approves it in the
    session. Text n must be the last plan sent for this session, by the launch that runs now, and the session must still
    show that plan, unchanged, with its file no shorter than when it was sent; the answer must be rule 4's. The line says
    how far the session file went, so that afterwards every switch to the build's mode is found after it."""
    plan, call, wrong = shown_plan(record, session)
    if wrong:
        return wrong
    sent = [line for line in log_lines(record) if line.get("event") == "plan-sent" and ours(line, record) and line.get("session") == session]
    if not sent or sent[-1].get("question") != n:
        return [f"text {n} is not the last plan sent for this session" + (f" (that is text {sent[-1].get('question')})" if sent else "")]
    last = sent[-1]
    if last.get("call") != call:
        return [f"text {n} was sent by a launch that has ended: send the plan again now that the session shows it"]
    if plan.name != last.get("plan") or sha(plan.read_text(errors="replace").encode()) != last.get("plan_sha256"):
        return [f"the session's plan is not the one sent as text {n}: send the plan again"]
    now = transcript_counts(session)
    if any(now.get(path, 0) < count for path, count in (last.get("transcript") or {}).items()):
        return ["the session file is shorter than when the plan was sent"]
    box = pathlib.Path(os.environ.get("ASK_CUSTOMER_DIR") or ASK_CUSTOMER_DIR).expanduser()
    question, answer = box / f"{n:04d}.question", box / f"{n:04d}.answer"
    if not question.is_file() or sha(question.read_text(errors="replace").encode()) != last.get("plan_sha256"):
        return [f"text {n} in the mailbox is not the plan that was sent"]
    if not answer.is_file():
        return [f"the customer has not answered text {n}"]
    if answer.read_text(errors="replace").strip() != APPROVAL:
        return [f"the customer's answer to text {n} is not the approval of rule 4: keep planning"]
    write_log(record, {"event": "approval", "session": session, "call": call, "question": n, "plan": plan.name,
                       "plan_sha256": last["plan_sha256"], "answer": APPROVAL, "transcript": now})
    return []


def moment(text):
    """A time as both the guard and Claude Code write it, or None."""
    try:
        when = datetime.datetime.fromisoformat(re.sub(r"Z$", "+00:00", text))
        return when if when.tzinfo else None
    except (TypeError, ValueError):
        return None


def session_entries(folder: pathlib.Path) -> tuple[dict, dict, dict]:
    """When each session wrote a message: in its main file, <project>/<session>.jsonl, with the file, the number of the
    line and, for an answer, the model that gave it (None if it names none), and in the files of its subagents,
    <project>/<session>/subagents/... A session is named in the first only if its main file is there. The third holds
    the permission modes a session's main file names, in order, with the file and the line."""
    main: dict = {}
    below: dict = {}
    modes: dict = {}
    for path in sorted(folder.rglob("*.jsonl")):
        parts = path.relative_to(folder).parts
        name, where = parts[min(1, len(parts) - 1)].removesuffix(".jsonl"), str(path.relative_to(folder))
        times = (main if len(parts) <= 2 else below).setdefault(name, [])
        for index, text in enumerate(lines_of(path)):
            try:
                entry = json.loads(text)
                if len(parts) <= 2 and isinstance(entry.get("permissionMode"), str):
                    modes.setdefault(name, []).append((where, index, entry["permissionMode"]))
                if entry.get("type") in ("user", "assistant") and moment(entry.get("timestamp")):
                    model = (entry.get("message") or {}).get("model") if entry["type"] == "assistant" else ""
                    times.append((moment(entry["timestamp"]), entry["timestamp"], where, index, model))
            except (ValueError, AttributeError):
                continue
    return main, below, modes


def stretch(at_start, at_end):
    """The lines a launch added to each main file of its session, {file: (first, past the last)}, from the counts the
    guard wrote at its start and its end. None if either is not a count."""
    counts = lambda value: isinstance(value, dict) and all(isinstance(n, int) and not isinstance(n, bool) for n in value.values())
    if not (counts(at_start) and counts(at_end)):
        return None
    return {path: (at_start.get(path, 0), n) for path, n in at_end.items()}


SLACK = datetime.timedelta(seconds=1)   # both clocks are the same machine's; this only covers rounding and a small correction


def kept_wrong(sessions: pathlib.Path, end: dict) -> list[str]:
    """Is every file of the session still as far and as it was when the launch ended? The guard counted and hashed the
    lines of the main file and of every subagent's, and hashed each subagent's .meta.json, which says what kind of agent
    it was: the effort record reads them all."""
    out, hashes = [], end.get("transcript_sha256")
    for path, digest in sorted(end.get("sidecars_sha256", {}).items()):
        if hashed(sessions / path) != digest:
            out.append(f"its file {path} is not as it was when the launch ended")
    for path, n in end.get("transcript", {}).items():
        part = counted_part(sessions / path, n)
        if part is None:
            have = (sessions / path).read_bytes().count(b"\n") if (sessions / path).is_file() else 0
            out.append(f"its session file {path} has {have} of the {n} lines the guard counted")
        elif not isinstance(hashes, dict) or hashes.get(path) != sha(part):
            out.append(f"its session file {path} is not as it was when the launch ended")
    return out


def launches_wrong(record: dict, calls: pathlib.Path, sessions: pathlib.Path) -> list[str]:
    """Did every launch get what was decided, and is the guard's record whole? It is held against itself and against the
    session files, which Claude Code writes on its own: a launch that is missing here would be missing in the usage.
    Each launch is judged by its own time and its own lines, because a session that is taken up again goes on in the same
    file: every launch must have left a message in the main file between its start and its end, among the lines it added,
    so that one message never stands for two launches, and no two launches may claim the same lines; each file must still
    hold those lines as they were; every answer among them is by the model of that launch; no message may be from another
    time or outside those lines; the file may name no permission mode that the roles of its launches do not have; and
    plain-plan's session goes to the build's mode only after an approval of its plan is on record."""
    out, starts, ends, parsed = [], {}, {}, []
    try:
        lines = lines_of(calls)
    except (OSError, ValueError):
        lines = []
        out.append("the guard's record cannot be read")
    for n, text in enumerate(lines, 1):
        try:
            line = json.loads(text)
            parsed.append(line)
            if line["event"] in ("approval", "plan-sent"):
                continue
            into = {"start": starts, "end": ends, "killed": ends, "refused": {}}[line["event"]]
            into.setdefault(line["call"], []).append(line)
        except (ValueError, KeyError, TypeError):
            out.append(f"line {n} of the guard's record is unreadable")
    out += [f"{call}: more than one start is on record" for call in starts if len(starts[call]) > 1]
    out += [f"{call}: " + ("more than one end is on record" if call in ends else "no end is on record")
            for call in starts if len(ends.get(call, [])) != 1]
    out += [f"{call}: an end without a start" for call in ends if call not in starts]
    launched = {call: lines[0] for call, lines in starts.items() if lines[0].get("model_call") is not False}
    approved = approvals_in([line for line in parsed if isinstance(line, dict)], record)
    main, below, modes = session_entries(sessions)
    windows: dict = {}    # call -> the time in which it ran
    spans: dict = {}      # session -> the times in which one of its launches ran
    stretches: dict = {}  # session -> the lines of its main files its launches added; None if one launch's are not known
    given: dict = {}      # session -> the permission modes the roles of its launches may run in
    planning = set()      # the sessions of plain-plan's builder
    building = json.loads((HERE / "tools" / "common-settings.json").read_text())["permissions"]["defaultMode"]
    if not launched:
        out.append("no launch is on record")
    for call, line in launched.items():
        got = line.get("effective") or {}
        if not got:
            wrong = ["what it ran on is not on record"]
        else:
            wrong = ([] if line.get("attempt") and line["attempt"] == (record.get("attempt") or {}).get("id") else ["not started under this run record"]) + role_wrong(got, record)
        resumed = any(flag in ("--resume", "-r") for flag in line.get("flags") or [])
        if got and plans_first(got, record) and not resumed and got.get("permission_mode") != "plan":
            wrong.append("a new session of plain-plan starts in plan")
        session, begin = line.get("session"), moment(line.get("time"))
        end_line = (ends.get(call) or [{}])[0]
        end = moment(end_line.get("time"))
        added = stretch(line.get("transcript"), end_line.get("transcript")) if call in ends else {}
        if not begin or (call in ends and not end):
            wrong.append("when it ran is not on record")
        left = end_line.get("left")
        if call in ends and (not isinstance(left, int) or isinstance(left, bool)):
            wrong.append("whether it left processes running is not on record")
        elif call in ends and left:
            wrong.append(f"{left} of its processes were still running after it ended")
        if added is None or (call in ends and not isinstance(end_line.get("sidecars_sha256"), dict)):
            wrong.append("where its session file stood is not on record")
            added = None
        elif call in ends:
            wrong += kept_wrong(sessions, end_line)
        if not session:
            wrong.append("which session it was is not on record")
        elif session not in main:
            wrong.append(f"its session file {session} is missing")
        if session:
            spans.setdefault(session, [])
            given.setdefault(session, set()).update((role(got, record) or (None, []))[1])
            if got and plans_first(got, record):
                planning.add(session)
            if stretches.get(session, {}) is not None:
                stretches[session] = None if added is None else stretches.get(session, []) + [(path, *lines, call) for path, lines in added.items()]
            ours = [entry for entry in main.get(session, []) if added
                    and any(file == entry[2] and first <= entry[3] < past for file, (first, past) in added.items())]
            if begin and end:
                spans[session].append((begin - SLACK, end + SLACK))
                windows[call] = (begin - SLACK, end + SLACK)
                # Fresh evidence: a message of its own time, in the lines this launch added, never one an earlier launch left.
                if session in main and added is not None and not any(begin - SLACK <= entry[0] <= end + SLACK for entry in ours):
                    wrong.append(f"it left nothing in its session file {session}")
            answered = {entry[4] for entry in ours if entry[4] != "" and entry[4] != "<synthetic>"} if got else set()
            if None in answered:
                wrong.append("an answer in its session file names no model")
            wrong += [f"answered by {model} and not {got.get('model')}" for model in sorted(answered - {None})
                      if not names_model(got.get("model") or "", model)]
            if got and session in main and added is not None and not answered - {None} and f"it left nothing in its session file {session}" not in wrong:
                wrong.append(f"no answer of {got.get('model')} among its lines")
        out += [f"{call}: {text}" for text in wrong]
    for session in sorted(set(main) | set(below)):
        if session not in spans:
            out.append(f"{session}: a session file without a launch")
            continue
        stray = [entry[:2] for entry in main.get(session, []) + below.get(session, [])
                 if not any(begin <= entry[0] <= end for begin, end in spans[session])]
        claimed = stretches.get(session)
        # Every entry, a subagent's too, belongs to one launch: among the lines it added, and from the time it ran.
        outside = [entry[:2] for entry in main.get(session, []) + below.get(session, []) if claimed is not None
                   and not any(entry[2] == file and first <= entry[3] < past and call in windows
                               and windows[call][0] <= entry[0] <= windows[call][1] for file, first, past, call in claimed)]
        if stray:
            out.append(f"{session}: its session file has entries from a time without a launch, the first at {min(stray)[1]}")
        elif outside:
            out.append(f"{session}: its session file has lines written outside every launch, the first at {min(outside)[1]}")
        out += sorted({f"{session}: {a[3]} and {b[3]} claim the same lines of {a[0]}" for i, a in enumerate(claimed or [])
                       for b in (claimed or [])[i + 1:] if a[0] == b[0] and max(a[1], b[1]) < min(a[2], b[2])})
        shown = {mode for _, _, mode in modes.get(session, [])}
        out += [f"{session}: its session file shows the permission mode {mode}, which its launches were not given"
                for mode in sorted(shown - given[session])]
        if session in planning:   # every switch to the build's mode comes after the customer's approval was put on record
            early = [(path, index) for path, index, mode in modes.get(session, []) if mode == building
                     and not any(at.get(path, 0) <= index for at in approved.get(session, []))]
            if early:
                out.append(f"{session}: its session went to {building} at line {early[0][1] + 1} of {early[0][0]} without an approval of its plan on record")
    return out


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
    # A declared model answers in a session of its own: an answer of a subagent on the same model is no review.
    main = record.get("observed_main_models")
    if not isinstance(main, dict):
        out.append("no answer in a main session file is on record: run `observed` again")
    else:
        out += [f"{name} answered in no main session file, only in a subagent's" for name in expected
                if any(names_model(name, model) for model in answered) and not any(names_model(name, model) for model in main)]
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
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["launch"]:  # the rest is the command line of `claude` and not ours to parse
        if len(argv) < 2:
            raise SystemExit("run_manifest: launch wants a run record, or the word none")
        try:
            record = None if argv[1] == "none" else json.loads(pathlib.Path(argv[1]).read_text())
            if record is not None and not record.get("declared"):
                raise ValueError("it declares nothing")
        except (OSError, ValueError, AttributeError) as error:
            raise SystemExit(f"run_manifest: the run record cannot be read: {error}")
        got, wrong = launch(argv[2:], pathlib.Path.cwd(), record)
        print(json.dumps(got))
        for line in wrong:
            print(f"run_manifest: {line}", file=sys.stderr)
        return 1 if wrong else 0
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="what", required=True)
    m = sub.add_parser("make")
    for flag in ("--arm", "--out", "--builder-model", "--builder-effort", "--reviewer-model", "--reviewer-effort",
                 "--stand-in-model", "--cct-commit", "--calls"):
        m.add_argument(flag, required=True)
    m.add_argument("--project", default=".")
    m.add_argument("--claude", default=os.environ.get("BENCH_CLAUDE", "claude"))
    c = sub.add_parser("common")
    c.add_argument("--arm", required=True, choices=("plain", "plain-plan", "cct-light", "cct-robust"))
    c.add_argument("--project", default=".")
    n = sub.add_parser("launches")
    n.add_argument("record"); n.add_argument("calls"); n.add_argument("sessions")
    a = sub.add_parser("approve")
    a.add_argument("record"); a.add_argument("session"); a.add_argument("text", type=int)
    sp = sub.add_parser("send-plan")
    sp.add_argument("record"); sp.add_argument("session")
    d = sub.add_parser("automation")
    d.add_argument("file"); d.add_argument("--into")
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
        record["observed_main_models"] = observed(pathlib.Path(args.folder), main_only=True)
        path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
        for model, count in sorted(record["observed_models"].items()):
            print(f"{count:6d}  {model}")
        return 0
    if args.what == "common":
        wrong = common_wrong(pathlib.Path(args.project), args.arm)
    elif args.what == "launches":
        wrong = launches_wrong(json.loads(pathlib.Path(args.record).read_text()), pathlib.Path(args.calls),
                               pathlib.Path(args.sessions))
    elif args.what == "approve":
        wrong = approve(json.loads(pathlib.Path(args.record).read_text()), args.session, args.text)
        if not wrong:
            print(f"the approval of session {args.session}'s plan is on record; now approve the plan in the session")
    elif args.what == "send-plan":
        wrong = send_plan(json.loads(pathlib.Path(args.record).read_text()), args.session)
    elif args.what == "automation":
        file = pathlib.Path(args.file)
        wrong = automation_wrong(file)
        if args.into:
            path = pathlib.Path(args.into)
            record = json.loads(path.read_text())
            try:
                values = json.loads(file.read_bytes())
            except (OSError, ValueError):
                values = None
            record["automation"] = {"sha256": hashed(file), "values": values, "wrong": wrong}
            path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
    else:
        a = json.loads(pathlib.Path(args.a).read_text())
        b = json.loads(pathlib.Path(args.b).read_text()) if args.b else None
        wrong = compare(a, b) if args.what == "same" else models_wrong(a, b)
    for line in wrong:
        print(line)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
