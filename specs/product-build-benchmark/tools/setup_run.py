#!/usr/bin/env python3
"""The set-up run without spend: does the machinery of an attempt work, before any model is called?

    setup_run.py rehearse [--work DIR]     the machinery, with a fake Claude. About half a minute
    setup_run.py account [--claude PATH] [--statement FILE --operator NAME]
                                           the real account: how it is logged in, and whether usage credits are off

`rehearse` makes two machines in a new folder, one as the arm `plain` gets it and one as `cct-robust` gets it, and
goes through an attempt with tools/fake-claude in the place of Claude Code: the installer, the settings, the billing
check, the run record, a session in a terminal for both arms (through CCT's launcher in the second), the reviewer's
probe, and CCT's driver over three phases with a review that fails once, a test that fails once and a milestone pause.
Then it compares what arrived with what was sent, byte by byte, and the run records with each other.
NO MODEL CAN BE CALLED: every `claude` on the path is the guard in front of the fake, the environment is built from
nothing, and every proxy points to a closed port. The folder is kept, so that every file can be looked at.

`account` runs `claude auth status` on this machine and shows the four fields that say how it is logged in, and
nothing else of the answer: no name, no address, no organisation. That command calls no model. Whether usage credits
are off is on a page of the account that no command shows, so a person has to look; with --statement this script asks
what they saw and writes the statement no-billing-check.sh wants. Run it where the attempts will run.

What neither shows: which model really answers, and whether the real Claude Code takes model and effort from the
settings file. That needs a real call, and the owner approves the first one.

Exit 0: every check passed. Exit 1: at least one did not; it is named. Standard library only.
"""
from __future__ import annotations
import argparse, datetime, hashlib, importlib.util, json, os, pathlib, pty, select, shutil, subprocess, sys, tempfile, time

TOOLS = pathlib.Path(__file__).resolve().parent
BENCH = TOOLS.parent
REPO = BENCH.parent.parent
BUILDER, EFFORT = "claude-sonnet-5-6", "medium"        # the owner's decision
REVIEWER, REVIEWER_EFFORT = "claude-opus-5-6", "high"  # the owner's decision
STAND_IN = "claude-rehearsal-stand-in"                 # a made-up name: it is chosen on the day of the freeze
PITCH = "rehearsal"
NEEDED = ("bash", "git", "jq", "python3", "node", "timeout", "shasum", "sha256sum", "uuidgen", "tmux")


class Report:
    def __init__(self):
        self.failed = []

    def title(self, text):
        print("\n" + text, flush=True)

    def check(self, text, ok, detail=""):
        print("  %s  %s" % ("ok  " if ok else "FAIL", text), flush=True)
        if not ok:
            self.failed.append(text)
            if detail:
                print("        " + str(detail).strip()[-1500:].replace("\n", "\n        "), flush=True)
        return ok


def quoted_request() -> str:
    lines = [l for l in (BENCH / "request.md").read_text().splitlines() if l.startswith(">")]
    return "\n".join(l[1:].strip() for l in lines) + "\n"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def lines_of(path: pathlib.Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text().splitlines()] if path.exists() else []


class Machine:
    """One attempt's machine: a home folder, a path with nothing on it but what is needed, and an environment."""

    def __init__(self, work: pathlib.Path, arm: str):
        self.arm, self.root = arm, work / arm
        self.home, self.bin, self.product = self.root / "home", self.root / "bin", self.root / "product"
        self.fake_dir, self.calls = self.root / "fake", self.root / "calls.jsonl"
        for folder in (self.home / ".claude", self.bin, self.product, self.fake_dir, self.root / "tmp"):
            folder.mkdir(parents=True)
        for name in NEEDED:
            found = shutil.which(name)
            if found:
                (self.bin / name).symlink_to(found)
        (self.bin / "claude").symlink_to(TOOLS / "claude-guard")
        (self.bin / "ask-customer").symlink_to(TOOLS / "ask-customer")
        self.statement = self.root / "credits-off.txt"
        self.statement.write_text("%s rehearsal: made up, says nothing about the real account\n" % today())
        dead = "http://127.0.0.1:9"
        self.env = {
            "HOME": str(self.home), "PATH": "%s:%s:/usr/bin:/bin:/usr/sbin:/sbin" % (self.bin, self.home / ".local" / "bin"),
            "LANG": "C.UTF-8", "TERM": "xterm", "USER": "operator", "TMPDIR": str(self.root / "tmp"),
            "HTTP_PROXY": dead, "HTTPS_PROXY": dead, "ALL_PROXY": dead, "http_proxy": dead, "https_proxy": dead,
            "PIP_NO_INDEX": "1", "PIP_RETRIES": "0", "PIP_DISABLE_PIP_VERSION_CHECK": "1",
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0",
            "BENCH_CLAUDE": str(TOOLS / "fake-claude"), "BENCH_CALLS": str(self.calls),
            "BENCH_CREDITS_OFF": str(self.statement), "FAKE_DIR": str(self.fake_dir)}
        for key, value in (("user.name", "operator"), ("user.email", "operator@example.invalid"), ("init.defaultBranch", "master")):
            self.run("git", "config", "--global", key, value)

    def run(self, *cmd, cwd=None, timeout=300, **env):
        return subprocess.run([str(c) for c in cmd], cwd=cwd or self.root, env=dict(self.env, **env), text=True,
                              capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout)

    def claudes(self) -> list[str]:
        """Every `claude` on this machine's path, the first one first."""
        return [str(p / "claude") for p in map(pathlib.Path, self.env["PATH"].split(":")) if (p / "claude").exists()]

    def fake_calls(self, kind=None) -> list[dict]:
        return [c for c in lines_of(self.fake_dir / "calls.jsonl") if kind in (None, c["kind"])]

    def settings(self):
        """Merge common-settings.json into the machine's settings, with the command arms.md gives. The rest stays."""
        path = self.home / ".claude" / "settings.json"
        if not path.exists():
            path.write_text("{}\n")
        r = self.run("jq", "-s", ".[0] * .[1]", path, TOOLS / "common-settings.json")
        if r.returncode:
            raise RuntimeError(r.stderr)
        path.write_text(r.stdout)

    def record(self, name: str, commit: str) -> pathlib.Path:
        out = self.root / name
        r = self.run("python3", TOOLS / "run_manifest.py", "make", "--arm", self.arm, "--out", out, "--builder-model", BUILDER,
                     "--builder-effort", EFFORT, "--reviewer-model", REVIEWER, "--reviewer-effort", REVIEWER_EFFORT,
                     "--stand-in-model", STAND_IN, "--cct-commit", commit, "--calls", self.calls, "--project", self.product)
        if r.returncode:
            raise RuntimeError(r.stderr)
        return out

    def manifest(self, *args):
        return self.run("python3", TOOLS / "run_manifest.py", *args)

    def terminal(self, cmd: list[str], text: str, timeout=60, shown=None) -> tuple[int, str]:
        """Run a command in a terminal of its own, wait until the session is there, type the text, leave. With shown,
        (what to do, what to type then): the text ends the plan; when the session shows it, do it, type the rest."""
        main, side = pty.openpty()
        p = subprocess.Popen(cmd, cwd=self.product, env=self.env, stdin=side, stdout=side, stderr=side, start_new_session=True)
        os.close(side)
        out, typed, end = b"", False, time.time() + timeout
        while time.time() < end:
            if select.select([main], [], [], 0.1)[0]:
                try:
                    piece = os.read(main, 65536)
                except OSError:   # the other side is closed: the session has ended
                    break
                if not piece:
                    break
                out += piece
            elif p.poll() is not None:
                break
            if not typed and b"READY" in out:
                typed = True
                os.write(main, (text if shown else text + "/exit\n").encode())
            if shown and b"PLAN SHOWN" in out:
                then, rest = shown
                shown = None
                then()
                os.write(main, (rest + "/exit\n").encode())
        if p.poll() is None:
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.terminate()   # our own child
                p.wait()
        os.close(main)
        return p.returncode, out.decode(errors="replace")


def approval_sentence() -> str:
    """The customer's answer to a plan that contradicts nothing (customer-answers.md, rule 4), as run_manifest.py knows it."""
    spec = importlib.util.spec_from_file_location("run_manifest", TOOLS / "run_manifest.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.APPROVAL


def today() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")


def write_pitch(m: Machine):
    """A tiny shaped and approved pitch with three phases, in the form arms.md describes for cct-robust."""
    folder = m.product / "specs" / "pitches" / PITCH
    (folder / "origin").mkdir(parents=True)
    (folder / "origin" / "request.md").write_text("Three small files, to try the machinery.\n")
    (folder / "plan.md").write_text(
        "---\nspec_mode: full\nfeature_id: %s\nstatus: approved\ndate: %s\norigin:\n  transcripts:\n    - specs/pitches/%s/origin/request.md\n"
        "  origin_claim: |\n    Three small files, to try the machinery.\n---\n\n# Plan: rehearsal\n" % (PITCH, today(), PITCH))
    (folder / "spec.md").write_text("# Spec: rehearsal\n\n## User Scenarios\n\n- The operator sees three files.\n\n## Requirements\n\n"
                                    "- FR-1: app/one.txt exists.\n- FR-2: app/two.txt exists.\n- FR-3: app/three.txt exists.\n\n"
                                    "## Constraints\n\n- None.\n\n## Success Criteria\n\n- SC-1: check.sh passes.\n")
    (folder / "pitch.md").write_text('---\npitch_id: %s\ntitle: "Rehearsal"\nappetite: 2w\nbet_status: building\ncycle: "01"\ncircuit_breaker: "none"\n'
                                     'shaped_by: "setup_run"\nshaped_date: %s\n---\n# Rehearsal\n\n## Scopes\n\n### S1: One\n### S2: Two\n### S3: Three\n' % (PITCH, today()))
    names = ("one", "two", "three")
    (folder / "tasks.md").write_text("# Tasks: rehearsal\n\n" + "\n".join(
        "## US%d: Part %s (S%d)\n\n| # | Task | File(s) |\n|---|------|---------|\n| %d | Write app/%s.txt | app/%s.txt |\n" % (i, n, i, i, n, n)
        for i, n in enumerate(names, 1)))
    stamp = today() + "T00:00:00Z"
    (folder / "hill.json").write_text(json.dumps({"pitch_id": PITCH, "cycle": "01", "updated_at": stamp, "scopes": [
        {"id": "S%d" % i, "name": n, "status": "uphill", "last_updated": stamp} for i, n in enumerate(names, 1)]}, indent=2) + "\n")
    config = json.loads((REPO / "shared/templates/sdd/automation-template.json").read_text())
    config["branch"].update(name="feature/" + PITCH, base="master")
    for key, value in json.loads((TOOLS / "automation-decided.json").read_text()).items():   # the fixed values of arms.md
        config[key] = dict(config[key], **value) if isinstance(value, dict) else value
    config["test"]["command"], config["setup"]["command"] = "bash ./check.sh", "true"
    (folder / "automation.json").write_text(json.dumps(config, indent=2) + "\n")
    (m.product / "check.sh").write_text("#!/usr/bin/env bash\ntest ! -e app/BROKEN\n")
    (folder / ("origin-alignment-%s.md" % datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d-%H%M"))).write_text(
        "# Origin alignment check: %s\n\nVerdict: aligned\nConfidence: high\n" % PITCH)
    m.run("git", "add", "-A", cwd=m.product)
    m.run("git", "commit", "-q", "-m", "the approved pitch", cwd=m.product)


def new_repository(m: Machine):
    for cmd in (("init", "-q", "-b", "master"), ("commit", "-q", "--allow-empty", "-m", "start")):
        m.run("git", *cmd, cwd=m.product)
    with open(m.product / ".git" / "info" / "exclude", "a") as f:
        f.write(".cct/\n")


def rehearse(args) -> int:
    say = Report()
    work = pathlib.Path(args.work).resolve() if args.work else pathlib.Path(tempfile.mkdtemp(prefix="setup-run-"))
    work.mkdir(parents=True, exist_ok=True)
    if any(work.iterdir()):
        print("setup_run: %s is not empty; name a new folder" % work, file=sys.stderr)
        return 1
    missing = [t for t in ("bash", "git", "jq", "python3") if not shutil.which(t)]
    if missing:
        print("setup_run: not on this machine: %s" % ", ".join(missing), file=sys.stderr)
        return 1
    print("Rehearsal with a fake Claude. No model is called. Everything is kept in %s" % work)
    plain, robust = Machine(work, "plain"), Machine(work, "cct-robust")

    say.title("The machines")
    for m in (plain, robust):
        found = m.claudes()
        if not say.check("%s: the only claude on the path is the guard, in front of the fake" % m.arm,
                         found == [str(m.bin / "claude")] and m.env["BENCH_CLAUDE"].endswith("/fake-claude"), found):
            return 1   # never go on with a real claude in reach
    cct = work / "cct"
    r = robust.run("git", "clone", "-q", "--no-local", REPO, cct)
    commit = robust.run("git", "rev-parse", "HEAD", cwd=cct).stdout.strip()
    say.check("CCT is cloned at its commit %s" % commit[:7], r.returncode == 0 and len(commit) == 40, r.stderr)
    r = robust.run("bash", cct / "scripts/setup.sh", "--claude-code")
    (robust.root / "install.log").write_text(r.stdout + r.stderr)
    installed = [robust.home / p for p in (".local/bin/claude-code", ".local/bin/cct", ".claude/agents/build.md", ".claude/settings.json", ".cct/providers.toml")]
    if not say.check("CCT's installer runs without a terminal", r.returncode == 0 and all(p.exists() for p in installed), r.stdout[-800:] + r.stderr[-800:]):
        return 1
    second = Machine(work / "second", "cct-robust")   # another attempt of the same arm, on a machine of its own
    r = second.run("bash", cct / "scripts/setup.sh", "--claude-code")
    say.check("and on a second machine of the same arm", r.returncode == 0, r.stdout[-800:] + r.stderr[-800:])
    for m in (plain, robust, second):
        m.settings()
        new_repository(m)
    for m in (robust, second):
        shutil.copy(TOOLS / "reviewer-providers.toml", m.home / ".cct" / "providers.toml")

    say.title("Nothing billed")
    check = TOOLS / "no-billing-check.sh"
    for m in (plain, robust):
        r = m.run("bash", check, cwd=m.product)
        say.check("%s: the check passes on a plan login" % m.arm, r.returncode == 0, r.stderr)
    for what, env in (("a Console login", {"FAKE_LOGIN": '{"loggedIn": true, "authMethod": "console", "apiProvider": "firstParty"}'}),
                      ("an answer it does not recognise", {"FAKE_LOGIN": "[]"}), ("a key in the environment", {"DEEPSEEK_API_KEY": "made-up"}), ("a switch to another provider", {"CLAUDE_CODE_USE_MANTLE": "1"})):
        say.check("the check refuses %s" % what, robust.run("bash", check, cwd=robust.product, **env).returncode == 1)
    before = len(robust.fake_calls())
    r = robust.run("claude", "-p", "hello", cwd=robust.product, ANTHROPIC_API_KEY="made-up")
    say.check("the guard stops a call with a key before it reaches claude", r.returncode == 97 and len(robust.fake_calls()) == before, r.stderr)

    say.title("The run records, before the attempt")
    for m in (plain, robust):
        r = m.manifest("common", "--arm", m.arm, "--project", m.product)
        say.check("%s: the machine has the settings every arm shares" % m.arm, r.returncode == 0, r.stdout + r.stderr)
    kept = json.loads((robust.home / ".claude" / "settings.json").read_text())
    say.check("cct-robust: CCT's own hooks and variables are still there", bool(kept.get("hooks")) and "HOOK_STOP_BLOCK" in kept["env"], list(kept))
    reference = robust.record("reference.json", commit)
    records = {m: m.record("attempt.json", commit) for m in (plain, robust)}
    r = plain.run("claude", "-p", "hello", cwd=plain.product)
    say.check("the guard starts no model while it knows no run record", r.returncode == 98 and not plain.fake_calls(), r.stderr)
    for m in (plain, robust):
        m.env["BENCH_RECORD"] = str(records[m])
    r = robust.manifest("same", records[robust], reference)
    say.check("the attempt has the inputs of the reference", r.returncode == 0, r.stdout + r.stderr)
    other = second.root / "other-providers.toml"
    other.write_text((TOOLS / "reviewer-providers.toml").read_text().replace("600", "60"))
    second.env["CCT_PROVIDER_PROFILE"] = str(other)
    r = second.manifest("same", second.record("other-reviewer.json", commit), reference)
    del second.env["CCT_PROVIDER_PROFILE"]
    say.check("an attempt with another reviewer's profile, named by a variable, is told apart",
              r.returncode == 1 and r.stdout.split() == ["cct.providers.toml", "cct.variables.CCT_PROVIDER_PROFILE"], r.stdout + r.stderr)
    r = second.manifest("same", second.record("attempt.json", commit), reference)
    say.check("so has another attempt of the same arm, on a machine installed at another time", r.returncode == 0, r.stdout + r.stderr)
    skill = next((second.home / ".claude").glob("skills/*/SKILL.md"))
    skill.write_text(skill.read_text() + "\nanother line\n")
    r = second.manifest("same", second.record("other-skill.json", commit), reference)
    say.check("an attempt with another skill file is told apart", r.returncode == 1 and r.stdout.split() == ["instructions.user/" + str(skill.relative_to(second.home / ".claude"))], r.stdout + r.stderr)
    r = plain.manifest("same", records[plain], reference)
    say.check("the plain arm shares what all arms share, the permissions and the model settings among them", r.returncode == 0, r.stdout + r.stderr)

    say.title("A session in a terminal")
    request = quoted_request()
    flags = ["--model=" + BUILDER, "--effort=" + EFFORT]
    starts = {plain: ["claude", "--model", BUILDER, "--effort", EFFORT],
              robust: ["cct", "start", "--peer-review-off", "--shell", "direct", *flags, str(robust.product)]}
    for m, cmd in starts.items():
        code, out = m.terminal(cmd, request)
        got = m.fake_calls("terminal")
        name = "%s, by `%s`" % (m.arm, " ".join(cmd[:2]) if m is robust else "claude")
        say.check("%s: the session starts, in a terminal" % name, code == 0 and len(got) == 1 and got[0]["terminal"], out[-1000:])
        say.check("%s: the whole request arrives" % name, bool(got) and got[0]["sha256"] == sha(request.encode()), got)
        say.check("%s: with the builder's model and effort" % name, bool(got) and (got[0]["model"], got[0]["effort"]) == (BUILDER, EFFORT), got)

    say.title("The reviewer, on its own")
    out = robust.root / "probe.json"
    r = robust.run("bash", cct / "scripts/review-round-runner.sh", ".", "--probe", "--peer", "claude", "--subject", "claude", "--out", out, cwd=robust.product)
    probe = robust.fake_calls("review")
    say.check("CCT's probe of the reviewer gets a verdict", r.returncode == 0 and len(probe) == 1, r.stdout + r.stderr)
    (robust.fake_dir / "review.count").unlink(missing_ok=True)   # the play starts with the driver's first review

    say.title("The driver")
    write_pitch(robust)
    file = robust.product / "specs" / "pitches" / PITCH / "automation.json"
    r = robust.manifest("automation", file, "--into", records[robust])
    say.check("the driver's file has the decided values and goes on record", r.returncode == 0 and "automation" in json.loads(records[robust].read_text()), r.stdout + r.stderr)
    r = robust.run("cct", "build", PITCH, "--dry-run", cwd=robust.product)
    say.check("the dry run accepts the plan and the fixed values, and calls no session", r.returncode == 0 and not robust.fake_calls("build"), r.stdout + r.stderr)
    r = robust.run("cct", "build", PITCH, cwd=robust.product)
    (robust.root / "driver-1.log").write_text(r.stdout + r.stderr)
    paused = say.check("it builds two phases and stops at the milestone (exit 3)", r.returncode == 3, r.stdout[-1500:] + r.stderr[-1500:])
    clones = sorted((robust.home / ".cct" / "auto-build-isolated").glob("*/%s/clone" % PITCH))
    say.check("it works in a clone of its own", len(clones) == 1 and not (robust.product / "app").exists(), clones)
    if paused and clones:
        r = robust.run("cct", "build", PITCH, "--resume", cwd=robust.product)
        say.check("it does not go on without the sign-off, and says so", r.returncode == 1 and "approved-by:" in r.stdout + r.stderr, r.stdout + r.stderr)
        with open(clones[0] / "specs" / "pitches" / PITCH / "automation-summary.md", "a") as f:
            f.write("\napproved-by: stand-in %s\n" % today())
        before = len(robust.fake_calls("build"))
        own = clones[0] / ".claude" / "settings.local.json"
        own.parent.mkdir(exist_ok=True)
        with open(clones[0] / ".git" / "info" / "exclude", "a") as f:   # Claude Code keeps this file out of git when it writes it
            f.write("**/.claude/settings.local.json\n")
        own.write_text(json.dumps({"modelSettings": {BUILDER: {"effortLevel": "low"}}}))
        r = robust.run("cct", "build", PITCH, "--resume", cwd=robust.product)
        refused = [c["effective"]["effort"] for c in lines_of(robust.calls) if c["event"] == "refused"]
        say.check("a build at another effort, set in the clone alone, is refused, and the driver parks (exit 4)",
                  r.returncode == 4 and refused == ["low"] and len(robust.fake_calls("build")) == before, (r.returncode, refused, r.stdout[-800:] + r.stderr[-800:]))
        driver = ("claude", "-p", "--output-format", "json", "--verbose", "--permission-mode", "acceptEdits", "--max-turns", "1")
        own.write_text(json.dumps({"permissions": {"ask": ["Bash(make test)"]}}))
        r = robust.run(*driver, cwd=clones[0])
        say.check("so is one for which the clone alone has another permission rule, by the driver's command line",
                  r.returncode == 98 and "permissions.ask" in r.stderr and len(robust.fake_calls("build")) == before, r.stderr)
        own.unlink()
        r = robust.run(*driver, "--setting-sources", "user", cwd=clones[0])
        say.check("and one with a flag nobody decided", r.returncode == 98 and len(robust.fake_calls("build")) == before, r.stderr)
        r = robust.run(*driver, cwd=clones[0], BENCH_CALLS=str(robust.root / "not-there" / "calls.jsonl"))
        say.check("and one whose start cannot be written down", r.returncode == 98 and len(robust.fake_calls("build")) == before, r.stderr)
        r = robust.run(*driver, cwd=clones[0], BENCH_CALLS=str(robust.root / "other-calls.jsonl"))
        say.check("and one that would be written down in another log", r.returncode == 98 and "not the log of this attempt" in r.stderr and len(robust.fake_calls("build")) == before, r.stderr)
        robust.run("git", "commit", "-q", "-am", "the hill chart as the parked driver left it", cwd=clones[0])   # CCT asks for a clean tree
        r = robust.run("cct", "build", PITCH, "--resume", cwd=robust.product)
        (robust.root / "driver-2.log").write_text(r.stdout + r.stderr)
        say.check("without that file and after the sign-off it builds the last phase and lands (exit 0)", r.returncode == 0, r.stdout[-1500:] + r.stderr[-1500:])
        say.check("the clone holds all three parts", all((clones[0] / "app" / (n + ".txt")).exists() for n in ("one", "two", "three")))

    say.title("What arrived")
    ledger = robust.product / ".cct" / "auto-build" / PITCH
    sent = {sha(p.read_bytes()): p for p in sorted(ledger.glob("phase-*/*prompt*.md"))}
    builds, reviews = robust.fake_calls("build"), robust.fake_calls("review")[len(probe):]
    say.check("the driver started 5 build and repair sessions (3 phases, 1 failed review, 1 failed test)", len(builds) == 5, [b["n"] for b in builds])
    say.check("each got exactly one of the prompts the driver wrote, whole", len(sent) == len(builds) and {b["sha256"] for b in builds} == set(sent),
              {"written": [str(p.relative_to(ledger)) for p in sent.values()], "arrived": [(b["n"], b["bytes"]) for b in builds]})
    say.check("the reviewer was called at least once for each phase and once more after the failed review", len(reviews) >= 4, len(reviews))
    say.check("each review request arrived whole", bool(reviews) and all(c["bytes"] == c["stdin_file_bytes"] > 0 for c in probe + reviews), reviews)
    say.check("every build session was given the builder's model and effort by the settings file",
              bool(builds) and {(b["model"], b["effort"]) for b in builds} == {(BUILDER, EFFORT)}, builds)
    say.check("every review was given the reviewer's own model and effort, and not those of the settings file",
              bool(reviews) and {(c["model"], c["effort"]) for c in probe + reviews} == {(REVIEWER, REVIEWER_EFFORT)}, reviews)

    say.check("every build session was started in the mode of the other arms, and every review in plan mode",
              {b["permission_mode"] for b in builds} == {"acceptEdits"} == {t["permission_mode"] for m in (plain, robust) for t in m.fake_calls("terminal")}
              and {c["permission_mode"] for c in probe + reviews} == {"plan"}, [c["permission_mode"] for c in builds + reviews])

    say.title("What is on record")
    for m in (plain, robust):
        calls = lines_of(m.calls)
        started = {c["call"]: c for c in calls if c["event"] == "start"}
        ended = [c for c in calls if c["event"] == "end"]
        say.check("%s: every call has a start and an end" % m.arm, bool(started) and sorted(started) == sorted(c["call"] for c in ended))
        sessions = m.home / ".claude" / "projects"
        ran, files = {c["session"] for c in m.fake_calls()}, {p.stem for p in sessions.rglob("*.jsonl")}
        say.check("%s: no session ran past the guard, and each has its session file" % m.arm,
                  ran == files == {c["session"] for c in started.values() if c["model_call"]}, ran)

        got = {c["session"]: c for c in m.fake_calls()}
        flagged = [(c[key], got.get(c["session"], {}).get(key)) for c in started.values() for key in ("model", "effort") if c[key]]
        arrived = [(c["effective"], {k: got.get(c["session"], {}).get(k) for k in c["effective"]}) for c in started.values() if c["model_call"]]
        say.check("%s: what the guard worked out for each launch is what arrived" % m.arm, bool(arrived) and all(a == b for a, b in arrived), arrived)
        r = m.manifest("launches", records[m], m.calls, sessions)
        say.check("%s: every launch got what the run record declares, and the guard's record is whole" % m.arm, r.returncode == 0, r.stdout + r.stderr)
        short = m.root / "short-calls.jsonl"   # the same record without its last session
        last = [c for c in started.values() if c["model_call"]][-1]
        short.write_text("".join(json.dumps(c) + "\n" for c in calls if c["call"] != last["call"]))
        r = m.manifest("launches", records[m], short, sessions)
        say.check("%s: a record that lacks one launch is found by its session file" % m.arm,
                  r.returncode == 1 and "%s: a session file without a launch" % last["session"] in r.stdout, r.stdout + r.stderr)
        say.check("%s: the model and effort the guard wrote down are the ones that arrived" % m.arm, bool(flagged) and all(a == b for a, b in flagged), flagged)

    say.title("A session taken up again")
    session = plain.fake_calls("terminal")[0]["session"]
    before = len(plain.fake_calls())
    resume = ["claude", "--resume", session]
    code, out = plain.terminal(resume, "more\n")
    say.check("a resume that does not name model, effort and mode is refused: the session would bring back its own",
              code == 98 and "a resume names --model" in out and len(plain.fake_calls()) == before, out[-800:])
    named = resume + ["--model", BUILDER, "--effort", EFFORT, "--permission-mode"]
    code, out = plain.terminal(named + ["plan"], "more\n")
    say.check("so is one in another mode than the one its session ended in",
              code == 98 and "but its session ended in acceptEdits" in out and len(plain.fake_calls()) == before, out[-800:])
    code, out = plain.terminal(named + ["acceptEdits"], "more\n")
    got = plain.fake_calls()[before:]
    say.check("one that names them, in the mode it ended in, goes on as decided", code == 0 and len(got) == 1 and
              (got[0]["session"], got[0]["model"], got[0]["effort"], got[0]["permission_mode"]) == (session, BUILDER, EFFORT, "acceptEdits"), (code, got, out[-800:]))
    r = plain.manifest("launches", records[plain], plain.calls, plain.home / ".claude" / "projects")
    say.check("the guard's record of both launches of that session is whole, each held to the lines it added", r.returncode == 0, r.stdout + r.stderr)

    say.title("plain-plan: a plan, the customer's approval, the build")
    pp = Machine(work, "plain-plan")
    pp.settings()
    new_repository(pp)
    pp.env.update(ASK_CUSTOMER_DIR=str(pp.root / "mailbox"), ASK_CUSTOMER_WAIT="0")
    r = pp.manifest("common", "--arm", "plain-plan", "--project", pp.product)
    say.check("plain-plan: the machine has the settings every arm shares", r.returncode == 0, r.stdout + r.stderr)
    pp.env["BENCH_RECORD"] = str(pp.record("attempt.json", commit))
    fresh = ["claude", "--model", BUILDER, "--effort", EFFORT]
    code, out = pp.terminal(fresh, request)
    say.check("a new session in the build's mode is refused: plain-plan starts in plan", code == 98 and "starts in plan" in out and not pp.fake_calls(), out[-800:])
    code, out = pp.terminal(fresh + ["--permission-mode", "plan"], request)
    planned = pp.fake_calls("terminal")
    say.check("one in plan starts, and the whole request arrives", code == 0 and len(planned) == 1 and planned[0]["permission_mode"] == "plan"
              and planned[0]["sha256"] == sha(request.encode()), (code, planned, out[-800:]))
    session = planned[0]["session"] if planned else "none"
    resume = ["claude", "--resume", session, "--model", BUILDER, "--effort", EFFORT, "--permission-mode"]
    code, out = pp.terminal(resume + ["acceptEdits"], "go on\n")
    say.check("its session is not taken up again to build: it ended in plan, and no approval is on record",
              code == 98 and "but its session ended in plan" in out and "no approval of its plan" in out, out[-800:])
    desk = lambda n, answer: pp.run("python3", TOOLS / "customer-desk", str(n), answer)
    seen = {}
    def first_showing():   # the plan goes out, the customer corrects it, and an approval of another text is no use
        seen["other"] = pp.run("ask-customer", "I will keep the data in PostgreSQL.", cwd=pp.product)   # text 1, a statement
        desk(1, approval_sentence())
        seen["sent"] = pp.manifest("send-plan", pp.env["BENCH_RECORD"], session)                    # text 2, the plan
        desk(2, "Please change the roles.")
        seen["one"] = pp.manifest("approve", pp.env["BENCH_RECORD"], session, "1")
        seen["two"] = pp.manifest("approve", pp.env["BENCH_RECORD"], session, "2")
    code, out = pp.terminal(resume + ["plan"], "/show-plan\n", shown=(first_showing, ""))
    say.check("taken up again in plan, it shows its plan; the plan goes to the customer from its file, and neither the answer to "
              "another text nor a correction approves it", code == 0 and seen.get("other") and seen["other"].returncode == 3
              and seen["sent"].returncode == 0 and seen["one"].returncode == seen["two"].returncode == 1
              and "is not the last plan sent" in seen["one"].stdout and "not the approval of rule 4" in seen["two"].stdout,
              {k: (v.returncode, v.stdout + v.stderr) for k, v in seen.items()} or out[-800:])
    def second_showing():
        seen["old"] = pp.manifest("approve", pp.env["BENCH_RECORD"], session, "2")                  # sent by a launch that has ended
        seen["again"] = pp.manifest("send-plan", pp.env["BENCH_RECORD"], session)                   # text 3
        desk(3, approval_sentence())
        seen["yes"] = pp.manifest("approve", pp.env["BENCH_RECORD"], session, "3")
    code, out = pp.terminal(resume + ["plan"], "/show-plan\n", shown=(second_showing, "/approve-plan\ngo on\n"))
    say.check("shown again, sent again and approved by the customer, the approval goes on the attempt's log",
              code == 0 and seen.get("yes") and seen["old"].returncode == 1 and seen["again"].returncode == 0 and seen["yes"].returncode == 0
              and '"event": "approval"' in pp.calls.read_text(), {k: (v.returncode, v.stdout + v.stderr) for k, v in seen.items()} or out[-800:])
    resumed = pp.fake_calls("terminal")[1:]
    say.check("then its plan is approved in the dialog, and it builds in acceptEdits",
              code == 0 and [c["permission_mode"] for c in resumed] == ["plan", "plan"] and pp.fake_calls() and
              [json.loads(l).get("permissionMode") for l in next((pp.home / ".claude" / "projects").glob("*/%s.jsonl" % session)).read_text().splitlines()][-3] == "acceptEdits",
              (code, resumed, out[-800:]))
    sessions = pp.home / ".claude" / "projects"
    r = pp.manifest("launches", pp.env["BENCH_RECORD"], pp.calls, sessions)
    say.check("every launch is as decided, and the switch to building comes after the approval on record", r.returncode == 0, r.stdout + r.stderr)
    for event in ("approval", "plan-sent"):
        bare = pp.root / ("calls-without-%s.jsonl" % event)
        bare.write_text("".join(l for l in pp.calls.read_text().splitlines(True) if '"event": "%s"' % event not in l))
        r = pp.manifest("launches", pp.env["BENCH_RECORD"], bare, sessions)
        say.check("the same attempt without the line %s fails" % event, r.returncode == 1 and "without an approval of its plan on record" in r.stdout, r.stdout + r.stderr)

    copy = plain.root / "copy-of-claude"   # what happens here must not touch the attempt's own files
    shutil.copytree(plain.home / ".claude", copy)
    (plain.root / "fake-2").mkdir()
    session = plain.fake_calls("terminal")[0]["session"]
    plain.run(TOOLS / "fake-claude", "-p", "--resume", session, "and one more thing", cwd=plain.product, CLAUDE_CONFIG_DIR=str(copy), FAKE_DIR=str(plain.root / "fake-2"))
    r = plain.manifest("launches", records[plain], plain.calls, copy / "projects")
    # Within a second of the last launch the time cannot tell it apart; the lines it wrote can.
    say.check("a session that was taken up again past the guard is found by the time of its messages or by the lines it wrote",
              r.returncode == 1 and r.stdout.startswith((session + ": its session file has entries from a time without a launch",
                                                         session + ": its session file has lines written outside every launch")), r.stdout + r.stderr)
    main = next((copy / "projects").glob("*/%s.jsonl" % session))
    (main.with_suffix("") / "subagents").mkdir(parents=True)
    main.rename(main.with_suffix("") / "subagents" / "agent-1.jsonl")
    r = plain.manifest("launches", records[plain], plain.calls, copy / "projects")
    say.check("so is a session of which only a subagent's file is left", r.returncode == 1 and "its session file %s is missing" % session in r.stdout, r.stdout + r.stderr)

    say.title("The run records, after the attempt")
    for m in (plain, robust):
        r = m.manifest("observed", "--into", records[m], m.home / ".claude" / "projects")
        same = m.manifest("same", records[m], reference)
        say.check("%s: the finished attempt still has the inputs of the reference" % m.arm, r.returncode == same.returncode == 0, r.stderr + same.stdout + same.stderr)
        r = m.manifest("models", records[m])
        say.check("%s: the models on record are the ones the set-up names" % m.arm, r.returncode == 0, r.stdout)
    path = plain.home / ".claude" / "settings.json"
    changed = json.loads(path.read_text())
    path.write_text(json.dumps(dict(changed, sandbox={"enabled": True})))
    r = plain.manifest("same", plain.record("other-sandbox.json", commit), reference)
    both = plain.manifest("common", "--arm", "plain", "--project", plain.product)
    say.check("an arm with its sandbox switched on is told apart, and refused before the attempt",
              (r.returncode, r.stdout.split(), both.returncode, both.stdout.split()) == (1, ["access.sandbox"], 1, ["sandbox.enabled"]), r.stdout + both.stdout)
    changed["permissions"]["deny"] = []
    path.write_text(json.dumps(changed))
    r = plain.manifest("same", plain.record("other-permissions.json", commit), reference)
    say.check("an arm with other permissions is told apart", r.returncode == 1 and r.stdout.split() == ["permissions.deny"], r.stdout + r.stderr)
    changed["permissions"] = json.loads((robust.home / ".claude" / "settings.json").read_text())["permissions"]
    changed["model"], changed["modelSettings"][BUILDER]["effortLevel"] = "claude-other", "high"
    path.write_text(json.dumps(changed))
    r = plain.manifest("same", plain.record("other-settings.json", commit), reference)
    say.check("an arm with another model and effort in its settings is told apart",
              r.returncode == 1 and r.stdout.split() == ["effort_from_settings." + BUILDER, "model_settings.model", "model_settings.modelSettings." + BUILDER + ".effortLevel"], r.stdout + r.stderr)
    r = plain.manifest("common", "--arm", "plain", "--project", plain.product)
    say.check("and so is a machine that is not as decided", r.returncode == 1 and r.stdout.split() == ["model", "modelSettings." + BUILDER + ".effortLevel"], r.stdout + r.stderr)
    own = robust.product / ".claude" / "settings.local.json"
    own.parent.mkdir(exist_ok=True)
    own.write_text(json.dumps({"modelSettings": {BUILDER: {"effortLevel": "high"}}}))
    r = robust.manifest("common", "--arm", "cct-robust", "--project", robust.product)
    say.check("and so is a project that overrides the decided effort", r.returncode == 1 and r.stdout.strip() == "modelSettings." + BUILDER + ".effortLevel", r.stdout + r.stderr)
    own.unlink()
    robust.env["ANTHROPIC_MODEL"] = "claude-other"
    r = robust.manifest("same", robust.record("other-model.json", commit), reference)
    say.check("an attempt with another default model is told apart", r.returncode == 1 and r.stdout.split() == ["model_variables.ANTHROPIC_MODEL"], r.stdout + r.stderr)

    print("\n%s. Files: %s" % ("%d FAILED: %s" % (len(say.failed), "; ".join(say.failed)) if say.failed else "Every check passed", work))
    print("Not shown by a rehearsal: which model really answers, and that the real Claude Code takes model and effort from")
    print("the settings file. That belongs to the first real call, which the owner approves.")
    return 1 if say.failed else 0


def stored_copy_of_credits() -> object:
    """Claude Code keeps a copy of the account's data in ~/.claude.json. It can be old. True, False or None (not there)."""
    folder = os.environ.get("CLAUDE_CONFIG_DIR")
    path = pathlib.Path(folder) / ".claude.json" if folder else pathlib.Path.home() / ".claude.json"
    try:
        value = json.loads(path.read_text())["oauthAccount"]["hasExtraUsageEnabled"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return value if isinstance(value, bool) else None


def real_claude(named: str) -> str | None:
    """The claude that was named, or the first one on the path, that is not the guard. Asked through the guard, the
    billing check would have the guard call itself."""
    places = [os.path.join(p, named) for p in os.environ.get("PATH", "").split(os.pathsep)] if os.sep not in named else [named]
    there = [p for p in places if os.access(p, os.X_OK) and os.path.isfile(p)]
    return next((p for p in there if pathlib.Path(p).resolve().name != "claude-guard"), None)


def account(args) -> int:
    say = Report()
    print("The real account on this machine. No model is called.")
    found = real_claude(args.claude)
    if not found:
        say.check("the real claude is on this machine", False, "%s is not there, or only the guard is. Name it with --claude" % args.claude)
        return 1
    args.claude = found
    say.title("How Claude Code is logged in")
    try:
        r = subprocess.run([args.claude, "auth", "status", "--json"], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
        answer = json.loads(r.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        say.check("`claude auth status` gives an answer", False, type(error).__name__)
        answer = None
    if isinstance(answer, dict):
        for name in ("loggedIn", "authMethod", "apiProvider", "subscriptionType"):
            print("        %-17s %s" % (name, json.dumps(answer.get(name)) if name in answer else "(not in the answer)"))
    with tempfile.NamedTemporaryFile("w", suffix=".txt") as note:   # the login is judged by the real check; the statement is judged below
        note.write(today() + "\n")
        note.flush()
        r = subprocess.run(["bash", str(TOOLS / "no-billing-check.sh")], capture_output=True, text=True, stdin=subprocess.DEVNULL,
                           env=dict(os.environ, BENCH_CLAUDE=args.claude, BENCH_CREDITS_OFF=note.name))
    found = [l.replace("no-billing-check: ", "", 1) for l in r.stderr.splitlines() if l.startswith("no-billing-check: ")]
    login = [l for l in found if l.lower().startswith("claude ")]   # "Claude Code: ..." and "claude auth status failed"
    others = [l for l in found if l not in login]
    judged = r.returncode in (0, 1) and (r.returncode == 0 or bool(found))   # a check that broke off has judged nothing
    say.check("the login is a plan's", judged and not login and isinstance(answer, dict), "\n".join(login) or r.stderr)
    say.check("no key, gateway or keyed reviewer is in reach on this machine", judged and not others, "\n".join(others) or r.stderr)

    say.title("Usage credits")
    copy = stored_copy_of_credits()
    print("        Claude Code's stored copy of the account says: %s. It can be old and is only a hint."
          % {True: "switched ON", False: "switched off", None: "nothing"}[copy])
    print("        Look yourself: claude.ai, Settings, Usage. The switch for paying beyond the plan must be off.")
    confirmed = False
    if args.statement and sys.stdin.isatty():
        confirmed = input("        Type  off  if you have just seen that it is off: ").strip().lower() == "off"
    if copy is True:
        say.check("usage credits are off", False, "the stored copy says they are on. Switch them off, start Claude Code once so that it renews its copy, and run this again")
    elif confirmed:
        pathlib.Path(args.statement).write_text("%s %s: saw on claude.ai, Settings, Usage, that usage credits are switched off\n" % (today(), args.operator))
        say.check("usage credits are off, by %s's own look today; written to %s" % (args.operator, args.statement), True)
    else:
        say.check("usage credits are off", False, "nobody has confirmed it. Run this in a terminal with --statement FILE --operator NAME")
    print("\n%s" % ("NOT CLEARED: no attempt may start" if say.failed else "Cleared for today"))
    return 1 if say.failed else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="what", required=True)
    r = sub.add_parser("rehearse")
    r.add_argument("--work", default="")
    a = sub.add_parser("account")
    a.add_argument("--claude", default=os.environ.get("BENCH_CLAUDE", "claude"))
    a.add_argument("--statement", default="")
    a.add_argument("--operator", default="the operator")
    args = parser.parse_args(argv)
    return rehearse(args) if args.what == "rehearse" else account(args)


if __name__ == "__main__":
    sys.exit(main())
