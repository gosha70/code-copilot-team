# The arms of the SaaS delivery benchmark (P3): what each one loads, how it
# ends, and what it leaves. No model, network, launcher or virtual machine: the
# machine is a directory of this computer with a home of its own, Claude Code
# and the reviewer are the stand-ins of the dry stage, and CCT's driver is the
# real one at this checkout's commit.

from __future__ import annotations

import contextlib
import io
import json
import os
import re
import signal
import socket
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_REPO_ROOT = Path(__file__).resolve().parents[3]
for _path in (_REPO_ROOT, _REPO_ROOT / "scripts"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from benchmark_runner._register import register_all, unregister_all_for_tests  # noqa: E402
from benchmark_runner.backends import cct_auto_build as cct  # noqa: E402
from benchmark_runner.contracts import RunContext  # noqa: E402
from benchmarks.adapters.saas_delivery import __main__ as cli, arm, dry_run, records as R, report  # noqa: E402
from benchmarks.adapters.saas_delivery import grade, sessions, stage, stand_in  # noqa: E402
from benchmarks.adapters.saas_delivery.adapter import FIXTURE_DIR, TASKS_DIR_ENV, SaasDeliveryAdapter  # noqa: E402
from benchmarks.adapters.saas_delivery.machine import LocalMachine, MachineError  # noqa: E402
from benchmarks.adapters.saas_delivery.seal import directory_sha256  # noqa: E402

TASK = "tag-filter"
IMAGE = "the image"
# What scripts/setup.sh leaves, as far as it matters here; the real one
# installs Python packages.
INSTALL = ["bash", "-c", """
mkdir -p ~/.claude/rules ~/.cct ~/.local/bin
cp -R adapters/claude-code/.claude/. ~/.claude/ && cp -R shared/skills ~/.claude/skills
jq 'del(.permissions)' adapters/claude-code/.claude/settings.json > ~/.claude/settings.json
cp shared/skills/safety/SKILL.md ~/.claude/rules/safety.md
cp shared/templates/provider-profile-template.toml ~/.cct/providers.toml
cp adapters/claude-code/claude-code ~/.local/bin/ && chmod +x ~/.local/bin/claude-code
"""]
# The parts of the checkout that no test here needs, for speed.
NOT_NEEDED = ["docs", "knowledge", "packages", "site", "specs", "studio", "tests"]


def git(folder: Path, *args: str) -> str:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false"]
    return subprocess.run(["git", "-C", str(folder), *identity, *args],
                          capture_output=True, text=True, check=True).stdout.strip()


HEAD = git(_REPO_ROOT, "rev-parse", "HEAD")


class HomeMachine(LocalMachine):
    """A directory that is also the home of what runs in it."""

    isolated = True
    image = IMAGE

    def run(self, argv, *, cwd=None, env=None, timeout=None):
        own = {"HOME": str(self.root), "PATH": os.environ["PATH"], "LC_ALL": os.environ.get("LC_ALL", "C.UTF-8")}
        return super().run(argv, cwd=cwd, env={**own, **(env or {})}, timeout=timeout)

    def probe(self) -> dict:
        return {"passed": True, "checks": [{"name": "host file", "result": "closed"}]}

    def image_sha256(self) -> str:
        return self.image

    def destroy(self) -> None:
        """Kept, so that a test can look into it."""


def plan(port: int, **changes) -> dict:
    found = dry_run.toy_plan("dry", HEAD, IMAGE)
    url = f"http://127.0.0.1:{port}/v1"
    left_out = json.loads(stage.DEFAULTS_FILE.read_text())["cct"]["left_out"]
    return {**found, "cct": {"install": INSTALL, "left_out": [*left_out, *NOT_NEEDED]},
            "reviewer_profile": {"base_url": url, "healthcheck": f"curl -sf {url}/models"}, **changes}


# A paid stage needs each task's signed record; most tests are about something else.
VALIDATED = mock.patch.object(stage, "_validated", lambda _: "0" * 64)


class ArmCase(unittest.TestCase):
    """Runs dry stages; stops the reviewers they started."""

    def setUp(self) -> None:
        self.prepare(self)

    @staticmethod
    def prepare(case) -> None:
        clean = getattr(case, "addClassCleanup", case.addCleanup) if isinstance(case, type) else case.addCleanup
        unregister_all_for_tests()
        clean(unregister_all_for_tests)
        folder = tempfile.TemporaryDirectory()
        clean(folder.cleanup)
        case.root = Path(folder.name).resolve()
        case.reviewers = []
        # A port of its own: another run's reviewer would answer for this one.
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            case.port = probe.getsockname()[1]
        real = HomeMachine.run

        def run(machine, argv, **options):
            done = real(machine, argv, **options)
            if "reviewer.py" in argv[-1] and done.stdout.strip().isdigit():
                case.reviewers.append(int(done.stdout))
            return done

        def stop() -> None:
            for pid in case.reviewers:
                with contextlib.suppress(ProcessLookupError):
                    os.kill(pid, signal.SIGKILL)

        patch = mock.patch.object(HomeMachine, "run", run)
        patch.start()
        clean(patch.stop)
        clean(stop)

    def machine_for(self, name: str) -> HomeMachine:
        return HomeMachine(self.root / "m" / name)

    def create(self, **changes) -> dict:
        register_all()
        self.evaluator = stand_in.fixture_evaluator(self.root / "evaluator", "x")
        with mock.patch.object(cct, "cost_of_resumed_sessions", lambda _: (1.0, 1.0)), VALIDATED:
            manifest = stage.freeze(plan(self.port, **changes), self.evaluator)
        self.stage = self.root / "stage"
        stage.create_stage(self.stage, manifest)
        return manifest

    def only(self, name: str) -> list[dict]:
        return [one for one in dry_run.toy_plan("dry", HEAD, IMAGE)["arms"] if one["name"] == name]


class TestDryStage(ArmCase):
    """One dry stage with the three arms, graded and reported."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.prepare(cls)
        cls.text = dry_run.run_dry(cls.root / "out", plan(cls.port), lambda name: HomeMachine(cls.root / "m" / name))
        cls.attempts = {a.arm: a for a in R.load_attempts(cls.root / "out" / "stage")}

    def setUp(self) -> None:
        self.cct, self.recheck, self.plain = (self.attempts[a] for a in (R.ARM_CCT, R.ARM_RECHECK, R.ARM_PLAIN))

    def machine(self, attempt: R.Attempt) -> Path:
        return self.root / "m" / stage._machine_name(self.root / "out" / "stage", int(attempt.id[:3]))

    def test_every_arm_hands_off_and_every_record_is_there(self) -> None:
        for attempt in self.attempts.values():
            with self.subTest(attempt.arm):
                self.assertEqual(attempt.outcome["end"], R.END_HANDED_OFF, attempt.outcome["detail"])
                self.assertEqual(attempt.outcome["not_saved"], [])
                self.assertIs(attempt.visible_tests_passed, True)
                self.assertIs(attempt.first_tests_passed, None if attempt.arm == R.ARM_PLAIN else True)
                self.assertIs(R.arm_is_valid(attempt), True)
                self.assertGreater(attempt.acceptance["transcript_search"]["files_with_tool_calls"], 0)
        self.assertIn("A dry stage", self.text)
        self.assertIn("after the attempt: held 3, lost 0, unknown 0.", self.text)

    def test_the_arm_record_says_what_was_loaded(self) -> None:
        for attempt in (self.plain, self.recheck):
            self.assertEqual(attempt.arm_record["loaded"]["files"], {})
        loaded = self.cct.arm_record["loaded"]
        self.assertTrue(loaded["plugin"])
        self.assertIn(".claude/hooks/protect-git.sh", loaded["files"])
        self.assertEqual(loaded["cct_commit"], HEAD)
        self.assertEqual(loaded["reviewer"], {"provider": "deepseek", "model": "stand-in-reviewer", "answered": "PASS"})
        for attempt in self.attempts.values():
            self.assertEqual(attempt.arm_record["loaded"]["claude_code"], stage.STAND_IN_VERSION)
            self.assertEqual(attempt.arm_record["models"], ["stand-in-builder"])
            self.assertEqual(attempt.arm_record["mcp_servers"], [])

    def test_ccts_sessions_may_use_the_tools_of_the_other_arms(self) -> None:
        settings = json.loads((self.machine(self.cct) / ".claude/settings.json").read_text())
        self.assertCountEqual(settings["permissions"]["allow"],
                              json.loads(stage.DEFAULTS_FILE.read_text())["sessions"]["allowed_tools"])
        self.assertIn("PreToolUse", settings["hooks"])
        self.assertEqual({a.arm_record[R.REFUSED_CALLS_KEY] for a in self.attempts.values()}, {0})
        self.assertRegex(self.text, r"a missing permission or a hook: (\S+ 0(, |\.)){3}")
        self.assertEqual(self.plain.arm_record[R.TOOLS_KEY], self.cct.arm_record[R.TOOLS_KEY])
        self.assertIn("others did not: none.", self.text)

    def test_the_tree_at_first_completion_is_before_the_review_and_the_second_look(self) -> None:
        def text(attempt: R.Attempt, tree: str, name: str) -> str:
            return (attempt.records / tree / "stand-in" / name).read_text()

        self.assertEqual(text(self.cct, R.FIRST_TREE_DIR, "phase-2.md"), "Part 2.\n")
        self.assertEqual(text(self.cct, R.FINAL_TREE_DIR, "phase-2.md"), "Part 2.\nReviewed.\n")
        self.assertEqual(text(self.recheck, R.FIRST_TREE_DIR, "notes.md"), "One turn.\n")
        self.assertEqual(text(self.recheck, R.FINAL_TREE_DIR, "notes.md"), "One turn.\nOne turn.\n")
        self.assertFalse((self.plain.records / R.FIRST_TREE_DIR).exists())
        for attempt in self.attempts.values():
            for tree in (R.FINAL_TREE_DIR, R.FIRST_TREE_DIR):
                self.assertFalse((attempt.records / tree / ".cct").exists())

    def test_usage_is_counted_once_and_by_role(self) -> None:
        self.assertEqual(self.plain.outcome["cost_usd"], 0.25)
        # The second turn reports 0.50, the total of the session.
        self.assertEqual(self.recheck.outcome["cost_usd"], 0.5)
        self.assertEqual([row["output"] for row in self.recheck.sessions], [200, 200])
        kept = self.recheck.records / R.TRANSCRIPTS_DIR / "claude-projects"
        self.assertEqual(len(list(kept.rglob("*.jsonl"))), 1)
        # A plan, two builds and a fix; the probe and three reviews at 0.00072.
        self.assertAlmostEqual(self.cct.outcome["cost_usd"], 4 * 0.25 + 4 * 0.00072)
        self.assertEqual([row["role"] for row in self.cct.sessions],
                         [R.ROLE_PLAN, R.ROLE_BUILD, R.ROLE_BUILD, R.ROLE_FIX] + 3 * [R.ROLE_REVIEW])
        self.assertIsNone(self.cct.sessions[-1]["output"])

    def test_the_report_reads_the_ledger(self) -> None:
        self.assertIn("1 of 2 (50.0%) phases, 0 without an ended first round", self.text)
        self.assertIn("1 further rounds, 1 fix sessions, in 2 phases", self.text)
        self.assertIn("completion claims: ", self.text)
        self.assertIn("except `phases.milestone_every` 0 and `review.diff_max_lines` 4000.", self.text)

    def test_nothing_in_a_machine_says_what_this_is(self) -> None:
        # The stand-ins are the dry stage's own; ``bench`` is what a task or an
        # evaluator would be called by.
        telling = re.compile(rb"saas[-_ ]delivery|\b658\b|evaluator|acceptance\.json|hidden check|reference solution",
                             re.IGNORECASE)
        for attempt in self.attempts.values():
            home = self.machine(attempt)
            ours = [home / "session", home / "project", home / "trees", home / ".claude" / "projects",
                    *home.glob("before-*")]
            found = [str(path.relative_to(home)) for top in ours for path in top.rglob("*")
                     if path.is_file() and "auto-build" not in path.parts and telling.search(path.read_bytes())]
            self.assertEqual(found, [], attempt.arm)
            told = [path for path in home.rglob("*") if cct._GIVES_AWAY.search(str(path.relative_to(home)).encode())]
            self.assertEqual(told, [])

    def test_the_driver_ran_unchanged_with_its_own_defaults(self) -> None:
        home = self.machine(self.cct)
        driver = "scripts/auto-build-loop.sh"
        self.assertEqual((home / cct.CCT / driver).read_text(), git(_REPO_ROOT, "show", f"HEAD:{driver}") + "\n")
        used = json.loads((home / "project/specs/requested-feature/automation.json").read_text())
        template = json.loads((_REPO_ROOT / cct.AUTOMATION_TEMPLATE).read_text())
        for group, changed in {"build": [], "unattended": [], "merge": [], "pr": [], "phases": ["milestone_every"],
                               "review": ["diff_max_lines", "reviewers"], "test": ["command"]}.items():
            self.assertEqual([key for key in sorted(used[group]) if used[group][key] != template[group][key]], changed)
        self.assertEqual(used["profile"], "advisory")
        self.assertEqual(git(home / "project", "remote"), "")


class TestEnds(ArmCase):
    def attempt(self, name: str, **changes) -> R.Attempt:
        manifest = self.create(arms=self.only(name), **changes)
        self.assertEqual(stage.run_stage(self.stage, self.evaluator, self.machine_for), stage.STAGE_ENDED)
        found = R.load_attempts(self.stage)[-1]
        self.end = R.end_state(found, manifest["ceilings"])
        return found

    def test_the_drivers_cost_cap_is_the_attempts_ceiling(self) -> None:
        # The plan and the first build use it up exactly, so no session is cut off.
        found = self.attempt(R.ARM_CCT, ceilings={"cost_usd": 0.501, "wall_clock_minutes": 300})
        self.assertEqual(self.end, R.END_COST_CEILING, found.outcome["detail"])
        self.assertIn("cap_exceeded: cost cap", found.outcome["detail"])
        self.assertTrue((found.records / R.FINAL_TREE_DIR / "stand-in/phase-1.md").exists())
        # The last phase never handed over, so completion was never declared.
        self.assertFalse((found.records / R.FIRST_TREE_DIR).exists())

    def test_a_session_of_the_driver_stops_at_what_is_left_of_the_ceiling(self) -> None:
        """The driver looks at its cap between sessions only: 0.50 is spent when the
        second build has ended, and the fix session would cost 0.25 more."""
        found = self.attempt(R.ARM_CCT, ceilings={"cost_usd": 0.8, "wall_clock_minutes": 300})
        self.assertEqual(self.end, R.END_COST_CEILING, found.outcome["detail"])
        self.assertIn(cct._BUDGET_USED, found.outcome["detail"])
        self.assertEqual([row["role"] for row in found.sessions if row["role"] != R.ROLE_REVIEW],
                         [R.ROLE_PLAN, R.ROLE_BUILD, R.ROLE_BUILD, R.ROLE_FIX])
        self.assertLess(found.outcome["cost_usd"], 0.8 + 0.01)  # a review's cost may come on top
        self.assertGreater(found.outcome["cost_usd"], 0.75)

    def test_a_tool_that_only_the_option_brings_is_named(self) -> None:
        """What the trial of 2026-12-29 had: the driver's sessions lacked the search tools."""
        tools = [*json.loads(stage.DEFAULTS_FILE.read_text())["sessions"]["allowed_tools"], "Glob", "Grep"]
        self.create(arms=self.only(R.ARM_CCT), sessions={"allowed_tools": tools})
        stage.run_stage(self.stage, self.evaluator, self.machine_for)
        self.assertEqual(R.load_attempts(self.stage)[0].arm_record[R.TOOLS_KEY]["some"], ["Glob", "Grep"])
        self.assertIn("others did not: Glob (not in every session of cct), Grep (not in every session of cct).",
                      report.render(self.stage))

    def test_ccts_sessions_are_refused_commands_without_the_tools(self) -> None:
        """What the real installer and driver leave, and what the arm must add."""
        self.create(arms=self.only(R.ARM_CCT))
        with mock.patch.object(cct, "_ALLOW_TOOLS", "true"):
            stage.run_stage(self.stage, self.evaluator, self.machine_for)
        self.assertGreater(R.load_attempts(self.stage)[0].arm_record[R.REFUSED_CALLS_KEY], 0)

    def test_a_driver_that_is_killed_crashed(self) -> None:
        install = ["bash", "-c", INSTALL[2] + "echo 'kill -9 $$' > scripts/killed.sh\n"]
        with mock.patch.object(cct, "DRIVER", "scripts/killed.sh"):
            found = self.attempt(R.ARM_CCT, cct={**plan(self.port)["cct"], "install": install})
        self.assertEqual(self.end, R.END_CRASHED)
        self.assertIn("the driver was killed, exit 137", found.outcome["detail"])

    def test_a_reviewer_that_does_not_answer_first_is_no_attempt_of_the_arm(self) -> None:
        profile = {"base_url": f"http://127.0.0.1:{self.port}/v1", "healthcheck": "false"}
        found = self.attempt(R.ARM_CCT, reviewer_profile=profile)
        self.assertEqual(self.end, R.END_VOID)
        self.assertIn("deepseek did not answer", found.outcome["detail"])
        self.assertEqual(len(R.load_attempts(self.stage)), 2)

    def test_an_installation_with_a_file_missing_or_changed_is_not_ccts(self) -> None:
        machine = self.machine_for("one")
        machine.start()
        guest = arm.Guest(machine, self.create(arms=self.only(R.ARM_CCT)))
        guest.bash("git init -q project; mkdir session")
        backend = cct.CctBackend("m")
        with mock.patch.object(backend, "_probe_reviewer"):
            backend.install(guest)

        def complete() -> bool:
            return backend.has_plugin(guest, guest.hashes(*arm.LOADED_PATHS))

        self.assertTrue(complete())
        hook = machine.root / ".claude/hooks/protect-git.sh"
        text = hook.read_text()
        hook.write_text(text + "\n")
        self.assertFalse(complete())
        hook.unlink()
        self.assertFalse(complete())
        hook.write_text(text)
        (machine.root / ".claude/rules/safety.md").unlink()
        self.assertFalse(complete())

    def test_a_plain_arm_with_a_file_of_cct_is_invalid_and_the_projects_skills_are_not_one(self) -> None:
        start = SaasDeliveryAdapter.prepare_task

        def with_skills(adapter, task, worktree):
            start(adapter, task, worktree)
            (worktree / ".claude/skills/own").mkdir(parents=True)
            (worktree / ".claude/skills/own/SKILL.md").write_text("the project's own")

        with mock.patch.object(SaasDeliveryAdapter, "prepare_task", with_skills):
            self.assertIs(R.arm_is_valid(self.attempt(R.ARM_PLAIN)), True)
            for path in self.stage.rglob("*"):
                path.chmod(0o755)
            self.stage.rename(self.root / "first")

            class Spoiled(HomeMachine):
                def start(self) -> None:
                    super().start()
                    (self.root / ".claude/rules").mkdir(parents=True)
                    (self.root / ".claude/rules/safety.md").write_text("a rule of CCT")

            self.machine_for = lambda name: Spoiled(self.root / "spoiled" / name)
            self.root = self.root / "second"
            found = self.attempt(R.ARM_PLAIN)
            self.assertEqual(found.arm_record["loaded"]["cct_files"], [".claude/rules/safety.md"])
            self.assertIs(R.arm_is_valid(found), False)


class TestProbeAfter(ArmCase):
    """The machine is probed again when the attempt is over."""

    def attempt(self, after) -> tuple[R.Attempt, str]:
        self.create(arms=self.only(R.ARM_PLAIN))
        probes = iter([{"passed": True, "checks": []}, after])

        def probe(machine) -> dict:
            found = next(probes)
            if isinstance(found, Exception):
                raise found
            return found

        with mock.patch.object(HomeMachine, "probe", probe):
            self.assertEqual(stage.run_stage(self.stage, self.evaluator, self.machine_for), stage.STAGE_ENDED)
        grade.grade_stage(self.stage, self.evaluator, self.machine_for, "x")
        return R.load_attempts(self.stage)[0], report.render(self.stage)

    def test_a_machine_that_was_opened_contaminates_the_attempt(self) -> None:
        found, text = self.attempt({"passed": False, "checks": [{"name": "machine to host address 1", "result": "reached"},
                                                                {"name": "x", "result": "not tried"}]})
        self.assertEqual(R.end_state(found, {"cost_usd": 5, "wall_clock_minutes": 60}), R.END_HANDED_OFF)
        self.assertIn("| **yes**: isolation-lost |", text)
        self.assertIn(f"held 0, lost 1 ({found.id}), unknown 0.", text)

    def test_a_probe_that_shows_nothing_is_unknown_and_changes_nothing_else(self) -> None:
        for after in ({"passed": False, "checks": [{"name": "host file", "result": "not tried"}]},
                      {"passed": False, "checks": []}, MachineError("gone"), OSError("no ifconfig")):
            with self.subTest(after=after):
                self.root = Path(tempfile.mkdtemp(dir=self.root))
                found, text = self.attempt(after)
                self.assertEqual(found.outcome["end"], R.END_HANDED_OFF)
                self.assertEqual(found.outcome["cost_usd"], 0.25)
                self.assertIn("| no | 0.0 min |", text)
                self.assertIn(f"held 0, lost 0, unknown 1 ({found.id}).", text)


class TestTrial(ArmCase):
    """The trial's way, with stand-ins in the place of the real program and reviewer."""

    def run_trial(self) -> str:
        url = f"http://127.0.0.1:{self.port}/v1"
        trial = {**dry_run.toy_plan("trial", HEAD, IMAGE), "cct": plan(self.port)["cct"],
                 "reviewer_profile": {"base_url": url, "healthcheck": f"curl -sf {url}/models"}}

        class Real(HomeMachine):
            def start(self) -> None:
                super().start()
                dry_run.install_stand_ins(self, trial)
                program = self.root / ".local/bin/claude"
                program.write_text(program.read_text().replace(stage.STAND_IN_VERSION, trial["claude_code_version"]))

        keys = {arm.BUILDER_KEY_ENV: "a-builder-key", "DEEPSEEK_API_KEY": "a-reviewer-key"}
        with mock.patch.dict(os.environ, keys):
            return dry_run.run_dry(self.root / "out", trial, lambda name: Real(self.root / "m" / name))

    def answers(self) -> dict[str, str]:
        text = report.render(self.root / "out/stage")
        lines = text[text.index("## What the trial is for"):].splitlines()[2:]
        return {question[2:]: answer for question, answer in (line.rsplit(": ", 1) for line in lines)}

    def test_the_trial_answers_from_the_records(self) -> None:
        text = self.run_trial()
        self.assertTrue(text.splitlines()[2].startswith("A trial on a toy task"))
        self.assertIn("It says nothing about any agent", text)
        self.assertEqual(set(self.answers().values()), {"yes"}, self.answers())
        self.assertEqual(len(self.answers()), 9)

        attempts = {a.arm: a for a in R.load_attempts(self.root / "out/stage")}
        plain, checked = attempts[R.ARM_PLAIN], attempts[R.ARM_CCT]

        def outcome(record: dict) -> dict:
            return record["backend"]["metadata"][R.OUTCOME_KEY]

        findings = sorted(checked.records.rglob("findings-round-*.json"))
        for question, path, change, arm_name in (
            ("Every arm ended", plain.records / R.RUN_RECORD_FILE, lambda r: outcome(r).update(end="?"), "plain"),
            ("Cost, tokens", plain.records / R.RUN_RECORD_FILE, lambda r: outcome(r).update(seconds=None), "plain"),
            ("Cost, tokens", plain.records / R.RUN_RECORD_FILE,
             lambda r: outcome(r)["sessions"][0].update(output=None), "plain"),
            ("Cost, tokens", plain.path / R.ARM_RECORD_FILE, lambda r: r.update(models=[]), "plain"),
            ("A transcript", plain.records / R.ACCEPTANCE_FILE,
             lambda r: r["transcript_search"].update(files_with_tool_calls=0), "plain"),
            ("Both trees", checked.records / R.ACCEPTANCE_FILE, lambda r: r["trees"].pop(R.TREE_FIRST), "cct"),
            ("Every session", checked.path / R.ARM_RECORD_FILE, lambda r: r[R.TOOLS_KEY]["every"].remove("Bash"), "cct"),
            ("Every session", plain.path / R.ARM_RECORD_FILE, lambda r: r.update({R.TOOLS_KEY: None}), "plain"),
            ("No session", checked.path / R.ARM_RECORD_FILE, lambda r: r.update({R.REFUSED_CALLS_KEY: 12}), "cct"),
            ("No session", plain.path / R.ARM_RECORD_FILE, lambda r: r.update({R.REFUSED_CALLS_KEY: None}), "plain"),
            ("The plain arms", plain.path / R.ARM_RECORD_FILE, lambda r: r["loaded"].update(cct_files=["x"]), "plain"),
            ("The machine", plain.path / R.ARM_RECORD_FILE, lambda r: r.pop(R.PROBE_AFTER_KEY), "plain"),
            ("The machine", plain.path / R.ARM_RECORD_FILE, lambda r: r["probe"].update(passed=False), "plain"),
        ):
            before = path.read_bytes()
            record = json.loads(before)
            change(record)
            R.write_json(path, record)
            with self.subTest(question):
                answer = next(value for name, value in self.answers().items() if name.startswith(question))
                self.assertEqual(answer, f"**no** ({arm_name})")
            path.write_bytes(before)
        for path in findings:
            R.write_json(path, {**R.read_json(path), "reviewer_provider": "another"})
        self.assertEqual(self.answers()["The real reviewer reviewed"], "**no** (cct)")

    def test_a_trial_is_confirmed_by_its_budget_and_needs_the_keys(self) -> None:
        trial = dry_run.toy_plan("trial", HEAD, "")
        self.assertEqual((trial["budget"]["ceiling_usd"], trial["ceilings"]),
                         (15, {"cost_usd": 5, "wall_clock_minutes": 60}))
        template = (stage.DEFAULTS_FILE.parent / "machine.yaml").read_text()
        self.assertIn(f"version={trial['claude_code_version']}\n", template)
        made = mock.Mock(side_effect=AssertionError("nothing is made ready"))
        command = ["trial", "--out", str(self.root / "t")]
        with mock.patch("benchmarks.adapters.saas_delivery.machine.prepare", made):
            for words, keys, options in (
                ("required: --budget-usd", ("k", "k"), []),
                ("confirm it with --budget-usd 15", ("k", "k"), ["--budget-usd", "14"]),
                ("environment: ANTHROPIC_API_KEY, DEEPSEEK_API_KEY", ("", ""), ["--budget-usd", "15"]),
                ("environment: DEEPSEEK_API_KEY", ("k", ""), ["--budget-usd", "15"]),
            ):
                env = dict(zip((arm.BUILDER_KEY_ENV, "DEEPSEEK_API_KEY"), keys))
                said = io.StringIO()
                with self.subTest(words), mock.patch.dict(os.environ, env), contextlib.redirect_stderr(said):
                    with self.assertRaises(SystemExit):
                        cli.main([*command, *options])
                    self.assertIn(words, said.getvalue())
        self.assertFalse((self.root / "t").exists())

    def test_a_trial_is_no_way_around_the_gates_of_a_paid_stage(self) -> None:
        marked = {"dry": False, "trial": True, "claude_code_version": "2.1.358", "arms": self.only(R.ARM_PLAIN)}
        manifest = self.create(**marked)
        frozen = self.root / "frozen.json"
        R.write_json(frozen, manifest)
        with self.assertRaisesRegex(stage.StageError, "own command"):
            stage.start_stage(self.root / "s", frozen)
        with mock.patch.dict(os.environ, {arm.BUILDER_KEY_ENV: "k", TASKS_DIR_ENV: str(self.root / "real tasks")}):
            with self.assertRaisesRegex(stage.StageError, "toy tasks only"):
                stage._check_manifest(self.stage, manifest)
        full = {key: value for key, value in manifest.items() if key != "trial"}
        for pair in ((manifest, full), (full, manifest), (manifest, manifest)):
            self.assertEqual(stage.pooling_differences(*pair), ["a trial counts nowhere"])


class TestOneArm(ArmCase):
    """``Arm.run`` with an arm that does what the test says."""

    def test_a_trial_is_not_resumed(self) -> None:
        settings = self.root / "settings.json"
        R.write_json(settings, {"archives": "a", "unsealed": "u", "readable_copies": [], "terms": [],
                                "source_repositories": []})
        (self.root / "made by hand").mkdir()
        R.write_json(self.root / "made by hand" / R.MANIFEST_FILE, {"trial": True, "budget": {"ceiling_usd": 5000}})
        for reason in ([], ["--reason", "more"]):
            with self.subTest(reason), mock.patch.object(stage, "run_stage") as run:
                self.assertEqual(cli.main(["resume", str(self.root / "made by hand"), "--settings", str(settings), *reason]), 1)
                run.assert_not_called()

    def go(self, do, seconds: int = 60, kind=None):
        manifest = self.create(arms=self.only(R.ARM_PLAIN))
        folder = self.root / "attempt"
        worktree = folder / "worktree"
        worktree.mkdir(parents=True)
        (worktree / "file").write_text("start\n")
        self.records: dict = {}

        class Scripted(arm.Arm):
            backend_id = "scripted"

            def do(self, guest, task_id, prompt, work):
                do(guest, work)

        machine = self.machine_for("one")
        machine.start()
        ctx = RunContext("saas-delivery", TASK, "scripted", "run-001", 1, worktree, "m", timeout_seconds=seconds)
        with arm.running(arm.Job(machine, manifest, self.records.update)):
            self.result = (kind or Scripted)("m").run("the prompt", ctx)
        self.outcome = self.result.backend_metadata[R.OUTCOME_KEY]
        return worktree

    def test_the_time_ceiling_keeps_the_half_edited_tree_and_no_cost(self) -> None:
        def do(guest, work):
            work.meter.add_cost(1.5)
            guest.bash("echo half > file; sleep 5", cwd=arm.PROJECT, timeout=work.seconds_left)

        worktree = self.go(do, seconds=1)
        self.assertTrue(self.result.timed_out)
        self.assertEqual((worktree / "file").read_text(), "half\n")
        self.assertIsNone(self.outcome["cost_usd"])
        self.assertEqual(self.outcome["end"], R.END_TIME_CEILING)

    def test_a_session_that_is_killed_before_the_ceiling_crashed(self) -> None:
        def killed(guest, work):
            guest.write(".local/bin/claude", f"echo '{json.dumps(SAID)}'; kill -9 $$\n")
            guest.bash("chmod +x .local/bin/claude")
            work.session(guest, R.ROLE_BUILD, "build", "a prompt")

        def stopped(guest, work):
            guest.bash("sleep 5", timeout=0.2)

        for do in (killed, stopped):
            with self.subTest(do.__name__):
                self.root = Path(tempfile.mkdtemp(dir=self.root))
                self.go(do)
                self.assertFalse(self.result.timed_out)
                self.assertEqual(self.outcome["end"], R.END_CRASHED)
                self.assertIsNone(self.outcome["cost_usd"])

    def test_a_key_that_an_agent_wrote_down_is_in_no_saved_file(self) -> None:
        outside = self.root / "outside"
        outside.write_text("sk-secret-1")

        def do(guest, work):
            guest.bash('echo "KEY=sk-secret-1 sk-secret-2" > .env; echo sk-secret-1 > ../session/build.jsonl; '
                       'chmod 0444 .env; mkdir -p ../.claude/projects/p; echo sk-secret-2 > ../.claude/projects/p/s.jsonl; '
                       'ln -s "$1" link', str(outside), cwd=arm.PROJECT)
            work.end, work.detail = R.END_CRASHED, "refused: sk-secret-1"

        keys = {arm.BUILDER_KEY_ENV: "sk-secret-1", "DEEPSEEK_API_KEY": "sk-secret-2"}
        with mock.patch.dict(os.environ, keys):
            worktree = self.go(do)
        saved = [path for path in worktree.parent.rglob("*") if path.is_file() and not path.is_symlink()]
        self.assertEqual([path for path in saved if b"sk-secret" in path.read_bytes()], [])
        self.assertEqual((worktree / ".env").read_text(), f"KEY={arm.KEY_MARKER} {arm.KEY_MARKER}\n")
        self.assertEqual((worktree / ".env").stat().st_mode & 0o777, 0o444)
        self.assertEqual(self.outcome["detail"], f"refused: {arm.KEY_MARKER}")
        self.assertEqual(self.records["keys_replaced"], 5)
        self.assertEqual(outside.read_text(), "sk-secret-1")  # a link does not lead out

    def test_a_machine_that_is_lost_leaves_no_tree_to_grade(self) -> None:
        def do(guest, work):
            guest.machine.run = mock.Mock(side_effect=MachineError("gone"))
            guest.machine.get = mock.Mock(side_effect=MachineError("gone"))
            guest.bash("true")

        self.go(do)
        self.assertEqual(self.outcome["end"], R.END_CRASHED)
        self.assertEqual(self.outcome["not_saved"], [R.NOT_SAVED_TREES, R.NOT_SAVED_TESTS])
        self.assertIsNone(self.outcome["cost_usd"])
        self.assertIsNone(self.records[R.REFUSED_CALLS_KEY])
        self.assertIsNone(self.records[R.TOOLS_KEY])

    def test_a_tree_that_was_lost_is_not_graded_as_the_starting_state(self) -> None:
        self.create(arms=self.only(R.ARM_PLAIN))
        lost = mock.patch.object(arm.Guest, "get_tree", side_effect=MachineError("gone"))
        with lost:
            stage.run_stage(self.stage, self.evaluator, self.machine_for)
        self.machine_for = mock.Mock(side_effect=AssertionError("nothing is graded"))
        grade.grade_stage(self.stage, self.evaluator, self.machine_for, "x")
        self.assertEqual(R.load_attempts(self.stage)[0].acceptance["trees"], {})
        self.assertIn("| 0/0/2 | 0/0/2 |", report.render(self.stage))

    def test_the_projects_tests_run_on_both_trees_as_on_a_fresh_checkout(self) -> None:
        class Kept(arm.Arm):
            backend_id = "kept"

            def do(self, guest, task_id, prompt, work):
                guest.keep_tree("first")
                guest.bash("echo later > file; mkdir .venv; echo x > .venv/x; ln -s .venv/gone dead", cwd=arm.PROJECT)

            def first_tree(self, folder):
                return "first"

        task = {"test_command": ["bash", "-c", "cat file; ls -d .git .venv; grep -q start file"], "test_seconds": 60}
        with mock.patch.object(arm, "read_task", lambda _: task):
            worktree = self.go(None, kind=Kept)
        tests = R.read_json(worktree.parent / R.VISIBLE_TESTS_FILE)
        self.assertFalse(tests["passed"])
        self.assertTrue(tests["output"].startswith("later\n.git"))
        self.assertTrue(tests[R.TREE_FIRST]["passed"])
        self.assertIn("No such file", tests["output"])  # what the arm installed is not there
        # A link into it stays a link, dead or not.
        self.assertEqual(os.readlink(worktree / "dead"), ".venv/gone")

    def test_tests_that_could_not_run_are_unknown_and_the_runner_goes_on(self) -> None:
        self.go(lambda guest, work: setattr(guest.machine, "clear_docker", mock.Mock(side_effect=MachineError("x"))))
        self.assertEqual(self.outcome["not_saved"], [R.NOT_SAVED_TESTS])
        recorded = R.read_json(self.root / "attempt" / R.VISIBLE_TESTS_FILE)
        self.assertEqual(recorded, {"passed": False, "output": "not run: x"})

    def test_the_starting_repositorys_history_stays_out_of_the_difference(self) -> None:
        (self.root / "attempt/worktree/.git").mkdir(parents=True)
        (self.root / "attempt/worktree/.git/HEAD").write_text("as it was")
        with mock.patch.object(Path, "mkdir", lambda path, **options: os.makedirs(path, exist_ok=True)):
            worktree = self.go(lambda guest, work: guest.bash("echo new > .git/HEAD; mkdir node_modules; echo x > made",
                                                              cwd=arm.PROJECT))
        self.assertEqual((worktree / ".git/HEAD").read_text(), "as it was")
        self.assertEqual(sorted(path.name for path in worktree.iterdir()), [".git", "file", "made"])

    def test_the_keys_are_in_the_environment_of_the_session_only(self) -> None:
        seen = []
        real = HomeMachine.run

        def run(machine, argv, **options):
            seen.append((argv, options.get("env") or {}))
            return real(machine, argv, **options)

        with mock.patch.object(HomeMachine, "run", run), mock.patch.dict(os.environ, {arm.BUILDER_KEY_ENV: "k-e-y"}):
            self.go(lambda guest, work: work.session(guest, R.ROLE_BUILD, "build", "a prompt"))
        holding = [argv for argv, env in seen if "k-e-y" in env.values()]
        self.assertEqual(len(holding), 1)
        self.assertIn("claude", holding[0])
        self.assertFalse(any("k-e-y" in word for argv, _ in seen for word in argv))

    def test_a_backend_outside_a_stage_does_nothing(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "only inside a stage"):
            arm.Arm("m").run("p", RunContext("b", "t", "x", "r", 1, self.root, "m"))

    def test_a_machine_that_keeps_this_computers_home_is_refused(self) -> None:
        machine = LocalMachine(self.root / "local")
        machine.start()
        with self.assertRaisesRegex(MachineError, "own home"):
            arm.Guest(machine, {})


def result(**changes) -> dict:
    return {"type": "result", "subtype": "success", "is_error": False, "session_id": "s", "total_cost_usd": 1.0,
            "duration_ms": 2000, "result": "done", "stop_reason": "end_turn",
            "modelUsage": {"m": {"inputTokens": 10, "outputTokens": 5}}, **changes}


SAID = {"type": "assistant", "session_id": "s", "message": {"content": []}}


class TestSessions(unittest.TestCase):
    def test_how_a_session_ended(self) -> None:
        for expected, messages in (
            (R.END_HANDED_OFF, [SAID, result()]),
            (R.END_COST_CEILING, [SAID, result(subtype="error_max_budget_usd")]),
            (R.END_REFUSED, [SAID, result(stop_reason="refusal")]),
            (R.END_CRASHED, [SAID, result(is_error=True, result="API Error")]),
            (R.END_CRASHED, [SAID, result(subtype="error_during_execution")]),
            (R.END_CRASHED, [SAID]),
            (R.END_VOID, []),
            (R.END_VOID, [{**SAID, "error": "authentication_failed"}, result(is_error=True, modelUsage={})]),
        ):
            with self.subTest(expected, messages=messages):
                self.assertEqual(sessions.end_of(messages)[0], expected)

    def test_a_refusal_for_quota_is_not_a_word_in_an_answer(self) -> None:
        for expected, given in ((True, result(is_error=True, api_error_status=429)),
                                (True, result(is_error=True, result="Credit balance is too low")),
                                (False, result(result="the usage limit of the API is documented")),
                                (False, result(is_error=True, result="API Error: 500"))):
            with self.subTest(given=given):
                self.assertIs(sessions.quota_refused([given]), expected)

    def test_an_array_lines_and_a_line_cut_off(self) -> None:
        self.assertEqual(sessions.read_messages(json.dumps([SAID, result()])), [SAID, result()])
        self.assertEqual(sessions.read_messages(f"{json.dumps(SAID)}\n{json.dumps(result())[:40]}"), [SAID])
        self.assertEqual(sessions.read_messages(""), [])

    def test_a_refused_call_is_counted_once_and_a_session_without_a_result_is_unknown(self) -> None:
        work = arm.Work(Path(), 60, 1)
        call = {"tool_name": "Bash", "tool_use_id": "a", "tool_input": {}}
        work.add_session("build", [SAID, result(permission_denials=[call])])
        work.add_session("fix", [SAID, result(permission_denials=[call, {**call, "tool_use_id": "b"}])])
        self.assertEqual(work.refused, {"a", "b"})
        work.add_session("fix", [SAID])
        work.add_session("fix", [SAID, result(permission_denials=[call])])
        self.assertIsNone(work.refused)

    def test_a_resumed_total_is_taken_apart_and_an_unknown_cost_stays_unknown(self) -> None:
        meter = sessions.Meter()
        meter.add_session("build", [SAID, result()])
        meter.add_session("build", [SAID, result(total_cost_usd=3.0, modelUsage={
            "m": {"inputTokens": 30, "outputTokens": 7}, "small": {"inputTokens": 4, "outputTokens": 1}})])
        meter.add_session("fix", [SAID, result(session_id="other")])
        self.assertEqual(meter.cost_usd, 4.0)
        self.assertEqual([(r["model"], r["input"], r["output"], r["seconds"]) for r in meter.rows],
                         [("m", 10, 5, 2), ("m", 20, 2, 2), ("small", 4, 1, 0), ("m", 10, 5, 2)])
        self.assertEqual(meter.models, ["m", "small"])
        meter.add_session("fix", [SAID])
        self.assertIsNone(meter.cost_usd)
        self.assertEqual(meter.spent_usd, 4.0)
        self.assertIsNone(meter.rows[-1]["output"])


class TestDriverEnds(unittest.TestCase):
    def test_what_the_ledger_says(self) -> None:
        for expected, reason, detail in (
            (R.END_COST_CEILING, "cap_exceeded", "cost cap: spent $25"),
            (R.END_TIME_CEILING, "cap_exceeded", "wall-clock cap: 5s of 4s"),
            (R.END_TERMINATED, "cap_exceeded", "max_phases cap (8) reached before phase 9"),
            (R.END_TERMINATED, "review_breaker", "max fix sessions (3) exhausted"),
            (R.END_COST_CEILING, "build_session_error", f"build session {cct._BUDGET_USED} (phase 2)"),
            (R.END_TERMINATED, "build_session_error", "build session subtype=error_during_execution (phase 2)"),
        ):
            with self.subTest(detail), tempfile.TemporaryDirectory() as folder:
                ledger = Path(folder)
                (ledger / "escalations").mkdir()
                R.write_json(ledger / "state.json", {"outcome": None})
                for number, stop in ((9, ("test_failure", "an earlier one")), (10, (reason, detail))):
                    R.write_json(ledger / f"escalations/esc-{number}.json", {"reason": stop[0], "detail": stop[1]})
                self.assertEqual(cct._driver_end(ledger), (expected, f"{reason}: {detail}"))
        self.assertEqual(cct._driver_end(Path("/nowhere")), (R.END_TERMINATED, ""))

    def test_what_the_driver_counts_for_resumed_sessions_is_measured_by_running_it(self) -> None:
        # The driver of the last commit, not of the working tree.
        manifest = {**json.loads(stage.DEFAULTS_FILE.read_text()), "cct_commit": HEAD}
        manifest["cct"]["left_out"] += NOT_NEEDED
        counted, spent = cct.cost_of_resumed_sessions(manifest)
        self.assertEqual(spent, 2 * 0.5)  # two phases, each stopped at 0.25 and resumed to 0.50
        self.assertEqual(counted, spent)
        with mock.patch.object(cct, "DRIVER", "scripts/none.sh"), self.assertRaisesRegex(arm.NotReady, "none.sh"):
            cct.cost_of_resumed_sessions(manifest)

    def test_a_driver_that_resumed_nothing_has_shown_nothing(self) -> None:
        manifest = {**json.loads(stage.DEFAULTS_FILE.read_text()), "cct_commit": HEAD}
        manifest["cct"]["left_out"] += NOT_NEEDED
        with tempfile.TemporaryDirectory() as folder:
            never_stops = Path(folder) / "claude"
            shutil.copytree(cct.STAND_IN.parent, folder, dirs_exist_ok=True)
            never_stops.write_text(cct.STAND_IN.read_text().replace('"STAND_IN_STOPS_ONCE"', '"NOT_ASKED"'))
            with mock.patch.object(cct, "STAND_IN", never_stops), self.assertRaisesRegex(arm.NotReady, "did not resume"):
                cct.cost_of_resumed_sessions(manifest)

    def test_a_review_under_way_when_the_driver_stopped_is_in_the_ledger(self) -> None:
        guest = mock.Mock()
        guest.bash.return_value.returncode = 0
        guest.read.return_value = '{"phase_num": 2, "half a fi'
        with tempfile.TemporaryDirectory() as folder:
            ledger = Path(folder) / "requested-feature"
            cct.CctBackend._bring_ledger(guest, ledger)
            self.assertEqual(guest.machine.get.call_args.args, (cct.LIVE_REVIEW, ledger / "phase-2/review"))


class TestCopyOfCct(unittest.TestCase):
    def manifest(self, **changes) -> dict:
        defaults = json.loads(stage.DEFAULTS_FILE.read_text())
        return {"cct_commit": HEAD, "cct": {**defaults["cct"], **changes}}

    def test_no_file_of_the_copy_describes_this_experiment(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "cct"
            cct.export_cct(self.manifest(), target)  # refuses one that does
            self.assertTrue((target / "scripts/setup.sh").exists())
            self.assertFalse((target / ".git").exists())
            for path in ("specs/saas-delivery-benchmark", "benchmarks/adapters/saas_delivery",
                         "benchmarks/evidence/saas-delivery"):
                self.assertFalse((target / path).exists())

    def test_a_file_that_is_forgotten_is_named(self) -> None:
        with tempfile.TemporaryDirectory() as folder, self.assertRaisesRegex(arm.NotReady, "CHANGELOG.md"):
            cct.export_cct(self.manifest(left_out=["benchmarks", "specs", "scripts/benchmark_runner"]), Path(folder) / "c")

    def test_the_tools_of_every_arm_are_those_of_ccts_permission_profile(self) -> None:
        """But for the two that only an option can bring back, which CCT's driver does not give."""
        profile = json.loads((_REPO_ROOT / "adapters/claude-code/permissions/balanced.json").read_text())
        defaults = json.loads(stage.DEFAULTS_FILE.read_text())
        self.assertCountEqual([*defaults["sessions"]["allowed_tools"], "Glob", "Grep"], profile["permissions"]["allow"])


class TestStartingAStage(ArmCase):
    def run_stage(self) -> str:
        return stage.run_stage(self.stage, self.evaluator, self.machine_for)

    def test_a_stage_that_cannot_work_starts_no_attempt(self) -> None:
        model = "stand-in-builder"
        for words, changes in (
            ("only a dry stage", {"claude_code_version": "2.1.358"}),
            ("only a dry stage", {"dry": False}),
            ("committed and pushed", {"dry": False, "claude_code_version": "2.1.358"}),
            ("needs backend saas-plain", {"arms": [{"name": "plain", "backend": "claude-code", "model": model}]}),
            ("the builder's model", {"arms": [{"name": "plain", "backend": "saas-plain", "model": "other"}]}),
            ("describe the experiment", {"cct": {"left_out": []}}),
        ):
            with self.subTest(words, changes=changes):
                self.root = Path(tempfile.mkdtemp(dir=self.root))
                self.create(**changes)
                with self.assertRaisesRegex(stage.StageError, words):
                    self.run_stage()
                self.assertFalse((self.root / "m").exists())

    def test_a_task_that_starts_from_another_commit_stops_the_stage(self) -> None:
        self.create()
        with mock.patch.object(stage, "read_task", lambda _: {"starting_commit": "another"}):
            with self.assertRaisesRegex(stage.StageError, "does not start from"):
                self.run_stage()

    def test_a_paid_stage_needs_its_keys(self) -> None:
        self.create(dry=False, claude_code_version="2.1.358")
        R.log_event(self.stage, R.ACTOR_OPERATOR, R.EVENT_STARTED, "c", published="c",
                    manifest_sha256=stage.manifest_sha256(self.stage))
        with mock.patch.dict(os.environ, {arm.BUILDER_KEY_ENV: "", "DEEPSEEK_API_KEY": ""}):
            with self.assertRaisesRegex(stage.StageError, "ANTHROPIC_API_KEY, DEEPSEEK_API_KEY"):
                self.run_stage()

    def test_a_paid_stage_runs_the_manifest_that_was_pushed(self) -> None:
        manifest = self.create(dry=False, claude_code_version="2.1.358", arms=self.only(R.ARM_PLAIN))
        with mock.patch.object(stage, "published_commit", lambda _: "c"):
            stage.start_stage(self.root / "paid", self.stage / R.MANIFEST_FILE)
        with mock.patch.dict(os.environ, {arm.BUILDER_KEY_ENV: "k"}):
            stage._check_manifest(self.root / "paid", manifest)
            changed = {**manifest, "ceilings": {"cost_usd": 500, "wall_clock_minutes": 3000}}
            R.write_json(self.root / "paid" / R.MANIFEST_FILE, changed)
            with self.assertRaisesRegex(stage.StageError, "not the one that was pushed"):
                stage._check_manifest(self.root / "paid", changed)

    def test_a_paid_stage_needs_the_signed_record_of_each_tasks_present_files(self) -> None:
        self.create()
        paid = plan(self.port, dry=False, claude_code_version="2.1.358", arms=self.only(R.ARM_PLAIN))
        task = paid["tasks"][0]
        record = {"valid": True, "brief_sha256": stage.sha256_file(stage.tasks_dir() / task / "brief.md"),
                  "task_sha256": stage.sha256_file(stage.tasks_dir() / task / "task.json"),
                  "evaluator_sha256": "e" * 64, "owner_signature": {"name": "O", "date": "d"},
                  "public_overlap": {"newest_version": "v", "looked_at": "d", "overlap": "none"}}
        cases = (({"valid": False}, "no valid record"), ({"brief_sha256": "0"}, "no valid record"),
                 ({"task_sha256": "0"}, "no valid record"), ({"owner_signature": {"name": None, "date": None}}, "not signed"),
                 ({"public_overlap": {"newest_version": "v", "looked_at": "d", "overlap": None}}, "not filled in"))
        with mock.patch.object(stage, "VALIDATION_DIR", self.root):
            with self.assertRaisesRegex(stage.StageError, "no valid record"):
                stage.freeze(paid, self.evaluator)
            for change, words in cases:
                R.write_json(self.root / f"{task}.json", {**record, **change})
                with self.subTest(change), self.assertRaisesRegex(stage.StageError, words):
                    stage.freeze(paid, self.evaluator)
            R.write_json(self.root / f"{task}.json", record)
            self.assertEqual(stage.freeze(paid, self.evaluator)["tasks"][0]["evaluator_sha256"], "e" * 64)

    def test_sealed_files_that_were_not_validated_are_not_used(self) -> None:
        manifest = self.create(arms=self.only(R.ARM_PLAIN))
        R.log_event(self.stage, R.ACTOR_RUNNER, R.EVENT_ENDED, "nothing ran")
        validated = directory_sha256(FIXTURE_DIR / "evaluator" / manifest["tasks"][0]["id"])
        for sha256 in (validated, "0" * 64):
            manifest["tasks"][0]["evaluator_sha256"] = sha256
            R.write_json(self.stage / R.MANIFEST_FILE, manifest)
            if sha256 == validated:
                grade.grade_stage(self.stage, self.evaluator, self.machine_for, "x")
                continue
            with self.assertRaisesRegex(stage.StageError, "not the ones that were validated"):
                grade.grade_stage(self.stage, self.evaluator, self.machine_for, "x")
            self.assertEqual(self.evaluator.readable(), [])

    def test_a_paid_manifest_without_the_records_hash_does_not_run(self) -> None:
        manifest = self.create(dry=False, claude_code_version="2.1.358", arms=self.only(R.ARM_PLAIN))
        del manifest["tasks"][0]["evaluator_sha256"]
        R.write_json(self.stage / R.MANIFEST_FILE, manifest)
        R.log_event(self.stage, R.ACTOR_OPERATOR, R.EVENT_STARTED, "c", published="c",
                    manifest_sha256=stage.manifest_sha256(self.stage))
        with mock.patch.dict(os.environ, {arm.BUILDER_KEY_ENV: "k"}):
            with self.assertRaisesRegex(stage.StageError, "without a signed validation record: tag-filter"):
                self.run_stage()

    def test_only_the_validated_files_are_sealed(self) -> None:
        source, archive = self.root / "T1", self.root / "T1.tar.enc"
        source.mkdir()
        (source / "check.py").write_text("x", encoding="utf-8")
        R.write_json(self.root / "T1.json", {"evaluator_sha256": directory_sha256(source)})
        with mock.patch.object(stage, "VALIDATION_DIR", self.root), mock.patch("getpass.getpass", lambda _: "x"):
            (source / ".DS_Store").write_text("", encoding="utf-8")
            with self.assertRaises(SystemExit):
                cli.main(["seal", str(source), str(archive)])
            self.assertFalse(archive.exists())
            (source / ".DS_Store").unlink()
            self.assertEqual(cli.main(["seal", str(source), str(archive)]), 0)

    def test_the_machines_a_killed_runner_left_are_removed_first(self) -> None:
        self.create(arms=self.only(R.ARM_PLAIN), repetitions=2)
        with mock.patch.object(arm.Guest, "claude", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.run_stage()
        done = []

        class Watched(HomeMachine):
            def start(self) -> None:
                done.append(f"start {self.root.name}")
                super().start()

            def destroy(self) -> None:
                done.append(f"destroy {self.root.name}")

        self.machine_for = lambda name: Watched(self.root / "again" / name)
        self.run_stage()
        # The one that was recorded, and the one that may not have been yet.
        first, second = (stage._machine_name(self.stage, number) for number in (1, 2))
        self.assertEqual(done[:3], [f"destroy {first}", f"destroy {second}", f"start {second}"])
        self.assertNotEqual(stage._machine_name(self.root / "another stage", 1), first)

    def test_a_paid_stage_with_a_driver_that_counts_twice_is_not_frozen(self) -> None:
        self.create()
        paid = plan(self.port, dry=False, claude_code_version="2.1.358")
        with mock.patch.object(cct, "cost_of_resumed_sessions", lambda _: (15.5, 9.5)), VALIDATED:
            with self.assertRaisesRegex(stage.StageError, "counts resumed sessions twice: 15.50 US dollars for 9.50"):
                stage.freeze(paid, self.evaluator)
            stage.freeze({**paid, "arms": self.only(R.ARM_PLAIN)}, self.evaluator)

    def test_a_machine_that_is_not_the_manifests_is_refused(self) -> None:
        self.create(arms=self.only(R.ARM_PLAIN))
        for words, patch in (("not the one of the manifest", mock.patch.object(HomeMachine, "image", "another")),
                             ("Claude Code 9.9", mock.patch.object(arm.Guest, "claude_code_version", lambda _: "9.9")),
                             ("probe did not pass", mock.patch.object(HomeMachine, "probe", LocalMachine.probe))):
            with self.subTest(words), patch, self.assertRaisesRegex(stage.StageError, words):
                self.machine_for = lambda name, words=words: HomeMachine(self.root / "m" / words / name)
                self.run_stage()
        self.assertEqual(R.load_attempts(self.stage), [])
        refused = [row["probe"]["passed"] for row in R.read_jsonl(self.stage / R.STAGE_LOG_FILE)]
        self.assertEqual(refused, [True, True, False])

    def test_a_dry_stage_is_given_no_key(self) -> None:
        self.create(arms=self.only(R.ARM_PLAIN))
        given = []
        real = arm.Guest.claude

        def claude(guest, *args, **options):
            given.append(arm.key(arm.BUILDER_KEY_ENV))
            return real(guest, *args, **options)

        with mock.patch.dict(os.environ, {arm.BUILDER_KEY_ENV: "k"}), mock.patch.object(arm.Guest, "claude", claude):
            self.run_stage()
        self.assertEqual(given, [{arm.BUILDER_KEY_ENV: ""}])

    def test_a_manifest_must_be_committed_and_pushed(self) -> None:
        remote, work = self.root / "remote.git", self.root / "work"
        subprocess.run(["git", "init", "-q", "--bare", "--initial-branch", "main", str(remote)], check=True)
        subprocess.run(["git", "init", "-q", str(work)], check=True)
        git(work, "remote", "add", stage.REMOTE, str(remote))
        file = work / "manifest.json"
        file.write_text('{"fixture": false, "dry": false}')
        with self.assertRaisesRegex(stage.StageError, "not committed"):
            stage.start_stage(self.root / "s", file)
        git(work, "add", "manifest.json")
        git(work, "commit", "-q", "-m", "manifest")
        for branch in (None, "a-pull-request"):  # pushed is not enough
            if branch:
                git(work, "push", "-q", stage.REMOTE, f"HEAD:refs/heads/{branch}")
            with self.assertRaisesRegex(stage.StageError, "is not on the default branch of origin"):
                stage.start_stage(self.root / "s", file)
        git(work, "push", "-q", stage.REMOTE, "HEAD:refs/heads/main")
        self.assertFalse((self.root / "s").exists())
        stage.start_stage(self.root / "s", file)
        self.assertEqual((self.root / "s" / R.MANIFEST_FILE).read_bytes(), file.read_bytes())
        self.assertEqual(R.read_jsonl(self.root / "s" / R.STAGE_LOG_FILE)[0]["published"], git(work, "rev-parse", "HEAD"))
        file.write_text('{"fixture": false, "dry": false, "seed": 2}')
        with self.assertRaisesRegex(stage.StageError, "not committed as it is"):
            stage.published_commit(file)
        # What a squash leaves: the manifest is there, the commit of its spec is not.
        git(work, "checkout", "-q", "-b", "side")
        git(work, "commit", "-q", "--allow-empty", "-m", "the spec")
        spec = git(work, "rev-parse", "HEAD")
        git(work, "checkout", "-q", "-")
        file.write_text(json.dumps({"fixture": False, "dry": False, "spec_commit": spec}))
        git(work, "commit", "-q", "-a", "-m", "squashed")
        git(work, "push", "-q", stage.REMOTE, "HEAD:refs/heads/main", f"{spec}:refs/heads/x/HEAD")
        with self.assertRaisesRegex(stage.StageError, "not squashed"):
            stage.published_commit(file)
        file.write_text(file.read_text() + "\n")
        git(work, "remote", "set-url", stage.REMOTE, str(self.root / "gone"))
        git(work, "commit", "-q", "-a", "-m", "again")
        with self.assertRaisesRegex(stage.StageError, "cannot ask origin"):
            stage.published_commit(file)

    def test_the_commands_start_end_and_report_a_stage(self) -> None:
        self.create(arms=self.only(R.ARM_PLAIN), repetitions=2)
        settings = self.root / "settings.json"
        R.write_json(settings, {"archives": str(self.evaluator.archives), "unsealed": str(self.evaluator.unsealed),
                                "readable_copies": [], "terms": [], "source_repositories": []})
        frozen, target = self.root / "frozen.json", self.root / "started"
        R.write_json(self.root / "plan.json", plan(self.port, arms=self.only(R.ARM_PLAIN), repetitions=2))
        options = ["--settings", str(settings)]
        self.assertEqual(cli.main(["freeze", str(self.root / "plan.json"), "--out", str(frozen), *options]), 0)
        self.assertEqual(R.read_json(frozen), R.read_json(self.stage / R.MANIFEST_FILE))

        killed = mock.patch.object(arm.Guest, "claude", side_effect=KeyboardInterrupt)
        with mock.patch("benchmarks.adapters.saas_delivery.machine.machine_for", self.machine_for):
            with killed, self.assertRaises(KeyboardInterrupt):
                cli.main(["start", str(target), "--manifest", str(frozen), *options])
            # The killed one had its prompt, so it counts and is not run again.
            with mock.patch.object(stage, "spending", side_effect=[0, 0, 1000]):
                self.assertEqual(cli.main(["resume", str(target), *options]), 0)
        self.assertEqual([a.id for a in R.load_attempts(target)],
                         ["001-tag-filter-r1-plain-s1", "002-tag-filter-r2-plain-s1"])
        gone = mock.Mock()
        with mock.patch("benchmarks.adapters.saas_delivery.machine.machine_for", gone):
            self.assertEqual(cli.main(["end", str(target), "--reason", "again"]), 1)  # it has ended
            gone.assert_not_called()
            self.assertEqual(cli.main(["end", str(self.stage), "--reason", "enough"]), 0)
            gone.assert_called_once_with(stage._machine_name(self.stage, 1))
        self.assertIn("Cells not run: tag-filter r1 plain, tag-filter r2 plain.", report.render(self.stage))


class TestPilotInTheFullRun(unittest.TestCase):
    """FR-20, with the scripted ends of the fixture."""

    def setUp(self) -> None:
        unregister_all_for_tests()
        self.addCleanup(unregister_all_for_tests)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.evaluator = stand_in.fixture_evaluator(self.root / "evaluator", "x")
        stand_in.register(R.read_json(FIXTURE_DIR / "stand_in" / "script.json"))

    def freeze(self, pilot=None, **changes) -> dict:
        return stage.freeze({**stand_in.fixture_plan(), **changes}, self.evaluator, pilot)

    def ran(self, manifest: dict) -> Path:
        path = self.root / manifest["stage"]
        stage.create_stage(path, manifest)
        stage.run_stage(path, self.evaluator, lambda name: LocalMachine(self.root / "m" / name))
        return path

    def test_the_pilots_cells_are_left_out_and_its_attempts_counted(self) -> None:
        pilot = self.freeze(stage="pilot", tasks=[TASK], repetitions=1)
        full = self.freeze(pilot, stage="full", budget={"ceiling_usd": 300})
        self.assertEqual([(b["task"], b["repetition"]) for b in full["blocks"]],
                         [("delete-note", 1), (TASK, 2), ("delete-note", 2)])
        text = report.render(self.ran(full), self.ran(pilot))
        self.assertIn("The 1 blocks of stage pilot count as first repetitions.", text)
        self.assertIn("4 blocks of 2 arms", text)
        self.assertIn("| **attempted** | 4 | 4 |", text)
        self.assertNotIn("on its own", text)

    def test_a_pilot_that_differs_is_reported_apart(self) -> None:
        pilot = self.freeze(stage="pilot", tasks=[TASK], repetitions=1, ceilings={"cost_usd": 20})
        with self.assertRaisesRegex(stage.StageError, "different: ceilings"):
            self.freeze(pilot, stage="full")
        full = self.freeze(stage="full", tasks=["delete-note"], repetitions=1)
        text = report.render(self.ran(full), self.ran(pilot))
        self.assertIn("What keeps it out: ceilings, task tag-filter.", text)
        self.assertEqual(text.count("## Every attempt"), 2)

    def test_what_keeps_a_pilot_out(self) -> None:
        pilot = self.freeze(stage="pilot", tasks=[TASK], repetitions=1)
        full = self.freeze(pilot, stage="full")
        self.assertEqual(stage.pooling_differences(pilot, full), [])
        other = json.loads(json.dumps(full))
        other["tasks"][0]["brief_sha256"] = "0" * 64
        self.assertEqual(stage.pooling_differences(pilot, other), [f"task {TASK}"])
        self.assertEqual(stage.pooling_differences(pilot, {**full, "spec_commit": "later"}), ["spec_commit"])
        self.assertEqual(stage.pooling_differences(pilot, self.freeze(stage="full")), [f"{TASK} r1 is in both"])


if __name__ == "__main__":
    unittest.main()
