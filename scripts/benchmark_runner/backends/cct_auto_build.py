# benchmark_runner.backends.cct_auto_build — the ``cct`` arm.
#
# One attempt of CCT's documented workflow with nobody there
# (specs/saas-delivery-benchmark, FR-2, FR-4): CCT installed as docs/install.md
# says, a plan session with the brief, the plan marked approved, automation.json
# made from CCT's own template, and scripts/auto-build-loop.sh, unchanged, for
# the rest. The driver runs in the template's ``advisory`` profile, which
# publishes nothing.
#
# The tree at first declared completion (FR-14) is saved by a command in front
# of the project's test command: the driver runs it when a build session has
# handed over its phase, before any test or review of that phase.

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Iterator, Optional

from benchmarks.adapters.saas_delivery import records as R
from benchmarks.adapters.saas_delivery.adapter import read_brief, read_task
from benchmarks.adapters.saas_delivery.arm import (
    BUILDER_KEY_ENV, CONFIG_DIR, COPY_TREE, GIT_IDENTITY, OUTPUT_TAIL, PROJECT, SESSION, Arm, Guest, NotReady, Work, key,
)
from benchmarks.adapters.saas_delivery.sessions import read_messages

BACKEND_FAMILY = "cct-auto-build"
REPO_ROOT = Path(__file__).resolve().parents[3]
STAND_IN = REPO_ROOT / "benchmarks/adapters/saas_delivery/dry/claude"

CCT = "code-copilot-team"
LAUNCHER = "claude-code"
AUTOMATION_TEMPLATE = "shared/templates/sdd/automation-template.json"
AUTOMATION_SCHEMA = "shared/schemas/automation.schema.json"
SAME_MODEL = "allow_same_model"  # a setting that older commits of CCT refuse
LEDGER = f"{PROJECT}/.cct/{R.LEDGER_SUBDIR}"
LIVE_REVIEW = f"{PROJECT}/.cct/review"
PROBE_FILE = f"{SESSION}/reviewer-probe.json"
COPY_SCRIPT = f"{SESSION}/copy-tree.sh"
BEFORE_TESTS = f"{SESSION}/before-tests.sh"
WITH_BUDGET = f"{SESSION}/claude-with-budget.sh"
PHASE_TREE = "phase-{}"
DRIVER = "scripts/auto-build-loop.sh"
SIGNAL_EXIT = 128  # a program that a signal ended exits with more
SET_UP_SECONDS = 1800  # for the installation, and again for the reviewer's proof

# What the installer copies as it is, and what it writes in its own way.
_INSTALLED = {f"{CCT}/adapters/claude-code/.claude/{name}/": f"{CONFIG_DIR}/{name}/"
              for name in ("agents", "commands", "hooks")}
_INSTALLED_TOO = tuple(f"{CONFIG_DIR}/{name}" for name in ("CLAUDE.md", "settings.json", "rules/", "skills/"))

# Words that only a description of this experiment has. A file with one of
# them must be among those the copy leaves out (FR-8).
_GIVES_AWAY = re.compile(rb"saas[-_ ]delivery|issues?[ /]658\b|#658\b", re.IGNORECASE)

# Runs in the project; its arguments are the names that are no part of a tree.
# A phase is copied once, when the driver tests it for the first time.
_BEFORE_TESTS = r"""
here=$(cd "$(dirname "$0")" && pwd)
state=$(ls .cct/auto-build/*/state.json 2>/dev/null | head -n 1)
[ -n "$state" ] && [ "$(jq -r .status "$state")" = testing ] || exit 0
to="$here/../trees/phase-$(jq -r .current_phase "$state")"
[ -d "$to" ] || bash "$here/copy-tree.sh" "$to" "$@"
"""

# The driver compares its cost with its cap between sessions, never inside one,
# and gives a session no limit. This program, which it starts in place of the
# launcher (CCT_CLAUDE_BIN), gives each what is left of the cap, as the other
# arms' sessions have it: without it a cct attempt has no ceiling (FR-15).
_WITH_BUDGET = r"""#!/bin/bash
[ "$1" != --version ] || exec {launcher} "$@"
left=$(jq -r '[{cap} - .totals.cost_usd - (.totals.cost_estimated_usd // 0), 0.01] | max' \
    .cct/auto-build/{feature}/state.json) || exit 1
exec {launcher} "$@" --max-budget-usd "$left"
"""
_BUDGET_USED = "subtype=error_max_budget_usd"  # in the driver's words, when a session ended there

# The human gates, replaced (FR-4): the plan is approved, and no phase asks
# for a pause. Then what the plan session wrote is committed.
_APPROVE = r"""
python3 -c '
import pathlib, re, sys
spec = pathlib.Path(sys.argv[1])
plan, tasks = spec / "plan.md", spec / "tasks.md"
plan.write_text(re.sub(r"(?m)^status:.*$", "status: approved", plan.read_text(), count=1))
if tasks.exists():
    tasks.write_text(tasks.read_text().replace("<!-- milestone -->", ""))
' "specs/$1" && git add -A && git commit -q -m "docs($1): the approved plan"
"""

# CCT's installer leaves it to its user what a session may do without asking,
# and the driver names no tools. A session with nobody there is then refused
# every command that needs an answer, the project's tests among them.
_ALLOW_TOOLS = r"""
new=$(jq --argjson tools "$2" '.permissions.allow = ((.permissions.allow // []) + $tools | unique)' "$1") &&
    printf '%s\n' "$new" > "$1"
"""

_REVIEW_COST = re.compile(r"^gating review .*: \$([0-9.eE+-]+) \((?:measured|estimated)")
_REVIEWER_QUOTA = re.compile(r"HTTP (402|429)")


class CctBackend(Arm):
    backend_id = BACKEND_FAMILY

    # ── Before the first session ───────────────────────────────────────

    def install(self, guest: Guest) -> dict:
        manifest = guest.manifest
        with tempfile.TemporaryDirectory(prefix="saas-delivery-cct-") as folder:
            copy = Path(folder) / CCT
            export_cct(manifest, copy)
            guest.machine.put(copy, CCT)
        guest.bash('"$@"', *manifest["cct"]["install"], cwd=CCT, timeout=SET_UP_SECONDS)
        # The same permissions for every arm (FR-2). The other arms get them as an
        # option, which can also add a tool; a settings file cannot.
        guest.bash(_ALLOW_TOOLS, f"{CONFIG_DIR}/settings.json", json.dumps(manifest["sessions"]["allowed_tools"]))
        guest.write(f"{SESSION}/reviewer.toml", reviewer_toml(manifest))
        guest.bash(f"cat {SESSION}/reviewer.toml >> .cct/providers.toml")
        # The driver commits everything the project does not ignore, its own
        # ledger included, and then stops on the ledger's next change. CCT's own
        # repository ignores .cct; this project does not, and its files stay as
        # they are.
        guest.bash("echo /.cct/ >> .git/info/exclude", cwd=PROJECT)
        guest.write(COPY_SCRIPT, COPY_TREE)
        guest.write(BEFORE_TESTS, _BEFORE_TESTS)
        return {"cct_commit": manifest["cct_commit"], "reviewer": self._probe_reviewer(guest)}

    def _probe_reviewer(self, guest: Guest) -> dict:
        """The documented proof that the reviewer answers, and who it is (FR-5)."""
        wanted = guest.manifest["reviewer"]
        done = guest.bash('bash "$1/scripts/review-round-runner.sh" . --probe --peer "$2" --subject claude --out "$3"',
                          f"../{CCT}", wanted["provider"], f"../{PROBE_FILE}", cwd=PROJECT,
                          env=self._reviewer_key(guest), timeout=SET_UP_SECONDS, check=False)
        answer = json.loads(guest.read(PROBE_FILE) or "{}")
        if done.returncode != 0:
            raise NotReady(f"the reviewer {wanted['provider']} did not answer: {answer.get('error') or done.stderr}")
        return {"provider": answer["provider"], "model": wanted["model"], "answered": answer["verdict"]}

    @staticmethod
    def _reviewer_key(guest: Guest) -> dict[str, str]:
        return key(guest.manifest["reviewer_profile"]["api_key_env"])

    def has_plugin(self, guest: Guest, files: dict[str, str]) -> bool:
        shipped = guest.hashes(*_INSTALLED)
        same = all(files.get(_INSTALLED[source] + path.removeprefix(source)) == digest
                   for path, digest in shipped.items()
                   for source in _INSTALLED if path.startswith(source))
        return bool(shipped) and same and all(any(path.startswith(part) for path in files) for part in _INSTALLED_TOO)

    # ── The plan session and the driver ────────────────────────────────

    def do(self, guest: Guest, task_id: str, prompt: str, work: Work) -> None:
        feature = guest.manifest["cct"]["feature"]
        spec = f"{PROJECT}/specs/{feature}"
        brief = read_brief(task_id)
        automation = json.loads(_git("show", f"{guest.manifest['cct_commit']}:{AUTOMATION_TEMPLATE}"))
        # The probe's cost belongs to the attempt; its time was before the start.
        work.meter.add_cost(json.loads(guest.read(PROBE_FILE))["invocation_cost_usd"])

        guest.write(f"{spec}/origin/brief.md", brief)
        ask = "\n".join(guest.manifest["prompts"]["plan"]).format(
            feature=feature, max_phases=automation["phases"]["max_phases"])
        work.session(guest, R.ROLE_PLAN, "plan", f"{ask}\n\n{brief}", program=LAUNCHER)
        if work.end != R.END_HANDED_OFF:
            return
        work.end = R.END_TERMINATED
        if not guest.read(f"{spec}/plan.md"):
            work.detail = "the plan session wrote no plan.md"
            return
        automation = self._automation(guest, automation, read_task(task_id), work)
        guest.write(f"{spec}/automation.json", json.dumps(automation, indent=2) + "\n")
        guest.write(WITH_BUDGET, _WITH_BUDGET.format(launcher=LAUNCHER, feature=feature,
                                                     cap=automation["caps"]["cost_usd"]))
        guest.bash('chmod +x "$1"', WITH_BUDGET)
        guest.bash(_APPROVE, feature, cwd=PROJECT)
        try:
            done = guest.bash(f'bash "$1" "$2" > ../{SESSION}/driver.log 2>&1', f"../{CCT}/{DRIVER}", feature,
                              cwd=PROJECT, check=False, timeout=work.seconds_left,
                              env={**key(BUILDER_KEY_ENV), **self._reviewer_key(guest),
                                   "CCT_CLAUDE_BIN": f"{guest.home}/{WITH_BUDGET}",
                                   "CCT_PROJECT_DIR": f"{guest.home}/{PROJECT}"})
        finally:
            ledger = work.folder / R.LEDGER_ROOT_DIR / R.LEDGER_SUBDIR / feature
            self._bring_ledger(guest, ledger)
            _add_usage(ledger, guest.manifest["reviewer"]["model"], work)
        work.end, work.detail = _driver_end(ledger)
        if work.end == R.END_TERMINATED and not work.detail:
            work.detail = guest.read(f"{SESSION}/driver.log")
            if done.returncode > SIGNAL_EXIT:
                work.end, work.detail = R.END_CRASHED, f"the driver was killed, exit {done.returncode}: {work.detail}"
        work.quota_refused = work.quota_refused or bool(_REVIEWER_QUOTA.search(work.detail))

    @staticmethod
    def _automation(guest: Guest, template: dict, task: dict, work: Work) -> dict:
        """CCT's own template, with the settings that a person fills in."""
        manifest = guest.manifest
        feature = manifest["cct"]["feature"]
        without = shlex.join(manifest["sessions"]["not_in_a_tree"])
        out = {name: {**value, **manifest["cct"]["automation"].get(name, {})} if isinstance(value, dict) else value
               for name, value in template.items()}
        out["branch"].update(name=f"feature/{feature}", base="main")
        out["test"]["command"] = (f"bash {shlex.quote(f'{guest.home}/{BEFORE_TESTS}')} {without}; "
                                  f"{shlex.join(task['test_command'])}")
        out["review"]["reviewers"] = [{**template["review"]["reviewers"][0],
                                       "provider": manifest["reviewer"]["provider"]}]
        out["caps"].update(wall_clock_sec=int(work.seconds_left), cost_usd=round(work.usd_left, 2))
        return out

    # ── Afterwards ─────────────────────────────────────────────────────

    @staticmethod
    def _bring_ledger(guest: Guest, ledger: Path) -> None:
        feature = ledger.name
        if guest.bash('[ -d "$1" ]', f"{LEDGER}/{feature}", check=False).returncode == 0:
            guest.machine.get(f"{LEDGER}/{feature}", ledger)
        # The driver moves a review into its ledger when it passes. One that
        # was going on when it stopped belongs there too, or its first round
        # would be missing from the figures.
        live = re.search(r'"phase_num": *(\d+)', guest.read(f"{LIVE_REVIEW}/state.json"))
        if live:
            place = ledger / f"phase-{live.group(1)}" / "review"
            guest.machine.get(LIVE_REVIEW, ledger / "review-at-the-end" if place.exists() else place)

    def first_tree(self, folder: Path) -> Optional[str]:
        """The tree of the last phase, which the driver may never have reached."""
        phases = next((folder / R.LEDGER_ROOT_DIR / R.LEDGER_SUBDIR).glob("*/phases.tsv"), None)
        if phases is None:
            return None
        return PHASE_TREE.format(phases.read_text(encoding="utf-8").splitlines()[-1].split("\t")[0])


def export_cct(manifest: dict, target: Path) -> None:
    """CCT at the manifest's commit, without the files that describe this experiment (FR-8)."""
    without = [f":(exclude){path}" for path in manifest["cct"]["left_out"]]
    target.mkdir(parents=True)
    with tempfile.TemporaryFile() as data:
        subprocess.run(["git", "-C", str(REPO_ROOT), "archive", "--format=tar", manifest["cct_commit"], "--", ".",
                        *without], stdout=data, check=True)
        data.seek(0)
        subprocess.run(["tar", "-xf", "-", "-C", str(target)], stdin=data, check=True)
    telling = [str(path.relative_to(target)) for path in sorted(target.rglob("*"))
               if path.is_file() and _GIVES_AWAY.search(path.read_bytes())]
    if telling:
        raise NotReady(f"these files of CCT describe the experiment and are not left out: {', '.join(telling)}")


def reviewer_toml(manifest: dict) -> str:
    """The reviewer's entry in the provider profile (docs/auto-code-review-setup.md)."""
    entry = {**manifest["reviewer_profile"], "model": manifest["reviewer"]["model"]}
    lines = [f"{name} = {json.dumps(value)}" for name, value in entry.items()]
    return "\n".join(["", f"[providers.{manifest['reviewer']['provider']}]", *lines, ""])


def cost_of_resumed_sessions(manifest: dict) -> tuple[float, float]:
    """What the manifest's driver counts, and what was spent, when each build
    session stops at its limit of turns and is resumed.

    Runs the driver itself on an empty project in a temporary home, with the
    dry stage's stand-in for Claude Code and a reviewer that is a file.
    """
    feature = manifest["cct"]["feature"]
    with tempfile.TemporaryDirectory(prefix="saas-delivery-driver-") as folder:
        home = Path(folder).resolve()
        project, spec = home / PROJECT, home / PROJECT / "specs" / feature
        export_cct(manifest, home / CCT)
        automation = json.loads((home / CCT / AUTOMATION_TEMPLATE).read_text(encoding="utf-8"))
        automation["branch"].update(name=f"feature/{feature}", base="main")
        automation["phases"]["milestone_every"] = 0
        automation["test"]["command"] = "true"
        automation["review"]["reviewers"][0]["provider"] = "file"
        if SAME_MODEL in (home / CCT / AUTOMATION_SCHEMA).read_text(encoding="utf-8"):
            automation["review"][SAME_MODEL] = {"reason": "the reviewer is a file, and no model answers here"}
        spec.mkdir(parents=True)
        R.write_json(spec / "automation.json", automation)
        (home / "review").write_text("### Summary\nA file.\n\n### Findings\n\n### Verdict\nPASS\n", encoding="utf-8")
        (home / ".cct").mkdir()
        (home / ".cct/providers.toml").write_text(
            f'[providers.file]\ntype = "cli"\ncommand = "cat {home}/review"\nhealthcheck = "true"\n', encoding="utf-8")
        env = {**GIT_IDENTITY, "HOME": str(home), "PATH": os.environ["PATH"], "ANTHROPIC_MODEL": "stand-in",
               "CCT_CLAUDE_BIN": str(STAND_IN), "CCT_PROJECT_DIR": str(project), "STAND_IN_STOPS_ONCE": "1"}

        def bash(script: str, text: str = "") -> "subprocess.CompletedProcess[str]":
            return subprocess.run(["bash", "-c", script, "bash", feature], cwd=project, env=env, input=text,
                                  capture_output=True, text=True, check=False, timeout=SET_UP_SECONDS)

        bash("git init -q && git symbolic-ref HEAD refs/heads/main && echo /.cct/ >> .git/info/exclude")
        bash('"$CCT_CLAUDE_BIN" -p --output-format json', f"specs/{feature}/origin/brief.md")
        bash(_APPROVE)
        done = bash(f'bash "$HOME/{CCT}/{DRIVER}" "$1"')
        ledger = project / ".cct" / R.LEDGER_SUBDIR / feature
        state = R.read_json(ledger / "state.json") or {}
        if state.get("outcome") != "landed":
            raise NotReady(f"the driver's cost could not be checked: {done.stderr.strip()[-OUTPUT_TAIL:]}")
        resumed = [e for e in R.read_ledger_events(ledger / "events.jsonl") if e["event"] == "max_turns_continuation"]
        if len(resumed) != len(state["phases"]):
            # Without a resumed session the two sums agree whatever the driver does.
            raise NotReady("the driver's cost could not be checked: it did not resume the stopped sessions")
        work = Work(ledger, SET_UP_SECONDS, 0)
        for role, messages in _driver_sessions(ledger):
            work.add_session(role, messages)
        return state["totals"]["cost_usd"], work.meter.spent_usd


def _git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(REPO_ROOT), *args], capture_output=True, text=True, check=True).stdout


# ── The driver's ledger ────────────────────────────────────────────────


def _add_usage(ledger: Path, reviewer: str, work: Work) -> None:
    """The driver's sessions and reviews. Its own total is not used: it names
    no tokens and no models."""
    for role, messages in _driver_sessions(ledger):
        work.add_session(role, messages)
    earlier: Optional[dict] = None
    for event in R.read_ledger_events(ledger / "events.jsonl"):
        cost = _REVIEW_COST.search(event["detail"]) if event["event"] == "cost_review" else None
        if cost and earlier:
            # Written when the review came back; the event before it is its start.
            # The reviewer's tokens do not reach the ledger.
            work.meter.add_cost(float(cost.group(1)))
            work.meter.rows.append({"role": R.ROLE_REVIEW, "model": reviewer,
                                    "seconds": _seconds(earlier, event), **dict.fromkeys(R.TOKEN_KINDS)})
        earlier = event


def _driver_sessions(ledger: Path) -> Iterator[tuple[str, list[dict]]]:
    for path in sorted(ledger.rglob("*-result-*.json")):
        role = R.ROLE_BUILD if path.name.startswith("build-") else R.ROLE_FIX
        yield role, read_messages(path.read_text(encoding="utf-8"))


def _seconds(start: dict, end: dict) -> float:
    a, b = (datetime.fromisoformat(event["ts"].replace("Z", "+00:00")) for event in (start, end))
    return (b - a).total_seconds()


def _driver_end(ledger: Path) -> tuple[str, str]:
    """The end that the driver recorded (FR-14: a hand-off is ``landed``)."""
    state = R.read_json(ledger / "state.json") or {}
    if state.get("outcome") == "landed":
        return R.END_HANDED_OFF, "landed"
    stops = sorted((ledger / "escalations").glob("esc-*.json"), key=lambda path: int(path.stem.rpartition("-")[2]))
    if not stops:
        return R.END_TERMINATED, ""
    stop = R.read_json(stops[-1])
    end = R.END_COST_CEILING if _BUDGET_USED in stop["detail"] else R.END_TERMINATED
    if stop["reason"] == "cap_exceeded":
        if stop["detail"].startswith("cost cap"):
            end = R.END_COST_CEILING
        elif stop["detail"].startswith("wall-clock cap"):
            end = R.END_TIME_CEILING
    return end, f"{stop['reason']}: {stop['detail']}"
