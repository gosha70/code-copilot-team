# tests/test_routing_eval_refresh.py — #574 refresh glue for routing-eval:
# the live harness child, registry/task-set/harness derivation, the budget
# hooks on publish_evidence_set and the attempt guard on run_benchmark.
from __future__ import annotations

import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time as _time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from benchmark_runner import _register
from benchmark_runner.routing_eval import live_harness
from session_analytics.refresh import BudgetExceeded
from benchmark_runner.routing_eval.refresh_runner import (
    derive_evaluation_params,
    derive_task_set_revision,
    harness_identity,
    live_harness_command,
    prepare_baseline_worktree,
    toolchain_digest_of,
)
from benchmark_runner.routing_eval.supervisor_runner import RunnerError, SupervisorRunner

REPO_ROOT = Path(__file__).resolve().parents[3]

_REGISTRY = """\
schema_version = 1
[policy]
enabled = true
preferred_profile = "preferred"
[route_classes.tier2_preferred]
tier_order = ["tier2", "tier1"]
[[profiles]]
id = "preferred"
backend = "claude-code"
provider = "anthropic-subscription"
model = "sonnet"
capability_tier = "tier1"
priority = 10
quota_pool = "poolA"
roles = ["build", "reconcile"]
tool_profile = "full-cct"
data_policy = "approved-cloud"
credential_env = "HYBRID_KEY"
base_url_env = "HYBRID_URL"
[[profiles]]
id = "t2loc"
backend = "claude-code"
provider = "local-ollama"
model = "qwen-coder"
capability_tier = "tier2"
priority = 5
quota_pool = "poolLocal"
roles = ["bounded-build"]
tool_profile = "local-builder-minimal"
data_policy = "local-only"
credential_env = "HYBRID_KEY"
base_url_env = "HYBRID_URL"
"""


def _git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(list(args), capture_output=True, text=True)


class TestLiveHarness(unittest.TestCase):
    def test_backend_parsing(self) -> None:
        self.assertEqual(live_harness._backend({}), "claude")
        self.assertEqual(live_harness._backend({"CCT_ROUTING_BACKEND": "claude-code"}), "claude")
        self.assertEqual(live_harness._backend({"CCT_ROUTING_BACKEND": "codex"}), "codex")
        self.assertEqual(live_harness._backend({"CCT_ROUTING_BACKEND": "pi"}), "pi")
        with self.assertRaises(live_harness.LiveHarnessError):
            live_harness._backend({"CCT_ROUTING_BACKEND": "kiro"})

    def test_build_argv_mirrors_supervisor_packet_branches(self) -> None:
        env = {}
        claude = live_harness.build_argv("claude", env=env)
        self.assertEqual(claude[0], "claude-code")
        self.assertEqual(claude[1:4], ["-p", "--output-format", "json"])
        self.assertIn("--allowedTools", claude)
        self.assertNotIn("--model", claude)
        claude_model = live_harness.build_argv("claude", model="sonnet", env=env)
        self.assertEqual(claude_model[:3], ["claude-code", "--model", "sonnet"])
        claude_llm = live_harness.build_argv(
            "claude", model="sonnet", llm="target", env=env
        )
        self.assertEqual(claude_llm[:3], ["claude-code", "--llm", "target"])
        self.assertNotIn("--model", claude_llm)

        codex = live_harness.build_argv(
            "codex", model="gpt-5", provider="openai", env=env
        )
        self.assertEqual(codex[:3], ["codex", "exec", "--json"])
        self.assertIn("workspace-write", codex)
        self.assertIn("--skip-git-repo-check", codex)
        i = codex.index("--model")
        self.assertEqual(codex[i:i + 2], ["--model", "gpt-5"])
        j = codex.index("-c")
        self.assertEqual(codex[j:j + 2], ["-c", "model_provider=openai"])
        self.assertEqual(codex[-1], "-")
        codex_llm = live_harness.build_argv(
            "codex", model="gpt-5", provider="openai", llm="target", env=env
        )
        self.assertEqual(
            codex_llm[:4], ["codex-code", "--llm", "target", "exec"]
        )
        self.assertNotIn("--model", codex_llm)
        self.assertNotIn("model_provider=openai", codex_llm)

        pi = live_harness.build_argv("pi", env=env)
        self.assertEqual(pi, ["pi-code", "--mode", "json", "-p"])
        pi_model = live_harness.build_argv("pi", model="qwen", env=env)
        self.assertEqual(pi_model, ["pi-code", "--model", "qwen", "--mode", "json", "-p"])
        pi_llm = live_harness.build_argv("pi", model="qwen", llm="target", env=env)
        self.assertEqual(pi_llm, ["pi-code", "--llm", "target", "--mode", "json", "-p"])

        custom = live_harness.build_argv(
            "claude", env={"CCT_CLAUDE_BIN": "/opt/claude"}
        )
        self.assertEqual(custom[0], "/opt/claude")

    def test_resolve_prompt_file_and_stdin(self) -> None:
        base = Path(tempfile.mkdtemp(prefix="live-harness-prompt."))
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        spec = base / "specs" / "hybrid-t0-trial0"
        spec.mkdir(parents=True)
        (spec / "benchmark-prompt.md").write_text("do the task\n", encoding="utf-8")
        self.assertEqual(
            live_harness.resolve_prompt(stdin=False, cwd=base), "do the task\n"
        )
        empty = base / "empty"
        empty.mkdir()
        with self.assertRaisesRegex(live_harness.LiveHarnessError, "exactly one"):
            live_harness.resolve_prompt(stdin=False, cwd=empty)
        other = base / "specs" / "second"
        other.mkdir()
        (other / "benchmark-prompt.md").write_text("other\n", encoding="utf-8")
        with self.assertRaisesRegex(live_harness.LiveHarnessError, "found 2"):
            live_harness.resolve_prompt(stdin=False, cwd=base)
        with mock.patch.object(sys, "stdin", io.StringIO("stdin prompt")):
            self.assertEqual(
                live_harness.resolve_prompt(stdin=True), "stdin prompt"
            )
        with mock.patch.object(sys, "stdin", io.StringIO("")):
            with self.assertRaises(live_harness.LiveHarnessError):
                live_harness.resolve_prompt(stdin=True)

    def test_main_runs_the_backend_cli_and_prints_the_transcript(self) -> None:
        base = Path(tempfile.mkdtemp(prefix="live-harness-run."))
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        (base / "specs" / "hybrid-t0-trial0").mkdir(parents=True)
        (base / "specs" / "hybrid-t0-trial0" / "benchmark-prompt.md").write_text(
            "solve bowling\n", encoding="utf-8"
        )
        log = base / "argv.txt"
        prompt_log = base / "prompt.txt"
        fake = base / "fake-claude"
        fake.write_text(
            "#!/usr/bin/env bash\n"
            f'printf "%s\\n" "$*" > "{log}"\n'
            f'cat > "{prompt_log}"\n'
            'printf \'{"type":"result","total_cost_usd":99.0}\\n\' >&2\n'
            'printf \'{"type":"result","model":"sonnet","total_cost_usd":0.01}\\n\'\n',
            encoding="utf-8",
        )
        fake.chmod(0o755)
        env = {
            **os.environ,
            "PYTHONPATH": os.pathsep.join([str(REPO_ROOT / "scripts"), str(REPO_ROOT)]),
            "CCT_ROUTING_BACKEND": "claude-code",
            "CCT_ROUTING_MODEL": "sonnet",
            "CCT_CLAUDE_BIN": str(fake),
        }

        def run_child(args, *, stdin_text=None, env_overrides=None):
            return subprocess.run(
                [sys.executable, "-m", "benchmark_runner.routing_eval.live_harness", *args],
                cwd=base, env={**env, **(env_overrides or {})},
                input=stdin_text, capture_output=True, text=True,
            )

        proc = run_child([])
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('"total_cost_usd":0.01', proc.stdout)
        # backend stderr never reaches the transcript or the harness stderr
        self.assertNotIn("99.0", proc.stdout)
        self.assertNotIn("99.0", proc.stderr)
        self.assertIn("--model sonnet", log.read_text(encoding="utf-8"))
        self.assertEqual(prompt_log.read_text(encoding="utf-8"), "solve bowling\n")

        proc = run_child(["--stdin"], stdin_text="packet task")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(prompt_log.read_text(encoding="utf-8"), "packet task")

        # a missing binary is 127, not a traceback
        proc = run_child([], env_overrides={"CCT_CLAUDE_BIN": str(base / "missing")})
        self.assertEqual(proc.returncode, 127)
        self.assertIn("backend binary not found", proc.stderr)

        # an unsupported backend refuses cleanly
        proc = run_child([], env_overrides={"CCT_ROUTING_BACKEND": "kiro"})
        self.assertEqual(proc.returncode, 2)
        self.assertIn("unsupported routed backend", proc.stderr)


    def test_wall_budget_kills_a_hung_backend(self) -> None:
        base = Path(tempfile.mkdtemp(prefix="live-harness-wall."))
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        (base / "specs" / "f").mkdir(parents=True)
        (base / "specs" / "f" / "benchmark-prompt.md").write_text("p\n", encoding="utf-8")
        hung = base / "hung-backend"
        hung.write_text("#!/usr/bin/env bash\nsleep 30\n", encoding="utf-8")
        hung.chmod(0o755)
        env = {
            **os.environ,
            "PYTHONPATH": os.pathsep.join([str(REPO_ROOT / "scripts"), str(REPO_ROOT)]),
            "CCT_ROUTING_BACKEND": "claude-code",
            "CCT_CLAUDE_BIN": str(hung),
            live_harness.WALL_DEADLINE_ENV: f"{_time.time() + 1:.3f}",
        }

        started = _time.monotonic()
        proc = subprocess.run(
            [sys.executable, "-m", "benchmark_runner.routing_eval.live_harness"],
            cwd=base, env=env, capture_output=True, text=True, timeout=15,
        )
        elapsed = _time.monotonic() - started
        self.assertEqual(proc.returncode, 124)
        self.assertLess(elapsed, 6.0)
        self.assertIn("wall budget", proc.stderr)

    def test_past_wall_deadline_never_launches_the_backend(self) -> None:
        base = Path(tempfile.mkdtemp(prefix="live-harness-expired."))
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        (base / "specs" / "f").mkdir(parents=True)
        (base / "specs" / "f" / "benchmark-prompt.md").write_text("p\n", encoding="utf-8")
        marker = base / "launched"
        fake = base / "fake"
        fake.write_text(f"#!/usr/bin/env bash\ntouch '{marker}'\n", encoding="utf-8")
        fake.chmod(0o755)
        env = {
            **os.environ,
            "PYTHONPATH": os.pathsep.join([str(REPO_ROOT / "scripts"), str(REPO_ROOT)]),
            "CCT_ROUTING_BACKEND": "claude-code",
            "CCT_CLAUDE_BIN": str(fake),
            live_harness.WALL_DEADLINE_ENV: f"{_time.time() - 5:.3f}",
        }
        proc = subprocess.run(
            [sys.executable, "-m", "benchmark_runner.routing_eval.live_harness"],
            cwd=base, env=env, capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(proc.returncode, 124)
        self.assertFalse(marker.exists())
        self.assertIn("deadline has already passed", proc.stderr)

    def test_backend_failure_writes_scrubbed_stderr_sidecar(self) -> None:
        base = Path(tempfile.mkdtemp(prefix="live-harness-sidecar."))
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        (base / "specs" / "f").mkdir(parents=True)
        (base / "specs" / "f" / "benchmark-prompt.md").write_text("p\n", encoding="utf-8")
        rt = base / "rt"
        failing = base / "failing-backend"
        failing.write_text(
            "#!/usr/bin/env bash\n"
            "cat >/dev/null\n"
            'printf "auth failed for token super-secret-env-value\n" >&2\n'
            "exit 3\n",
            encoding="utf-8",
        )
        failing.chmod(0o755)
        env = {
            **os.environ,
            "PYTHONPATH": os.pathsep.join([str(REPO_ROOT / "scripts"), str(REPO_ROOT)]),
            "CCT_ROUTING_BACKEND": "claude-code",
            "CCT_CLAUDE_BIN": str(failing),
            "ANTHROPIC_API_KEY": "super-secret-env-value",
            live_harness.RT_DIR_ENV: str(rt),
        }
        proc = subprocess.run(
            [sys.executable, "-m", "benchmark_runner.routing_eval.live_harness"],
            cwd=base, env=env, capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(proc.returncode, 3)
        self.assertIn("stderr saved to", proc.stderr)
        sidecars = list(rt.glob(live_harness.STDERR_SIDECAR_GLOB))
        self.assertEqual(len(sidecars), 1)
        self.assertFalse(sidecars[0].name.startswith("transcript-"))
        content = sidecars[0].read_text(encoding="utf-8")
        self.assertIn("auth failed", content)
        self.assertNotIn("super-secret-env-value", content)
        self.assertNotIn("super-secret-env-value", proc.stderr)
        self.assertEqual(len(list(rt.glob("transcript-*.log"))), 0)

    def test_sigterm_forwards_the_kill_to_the_backend_group(self) -> None:
        base = Path(tempfile.mkdtemp(prefix="live-harness-signal."))
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        (base / "specs" / "f").mkdir(parents=True)
        (base / "specs" / "f" / "benchmark-prompt.md").write_text("p\n", encoding="utf-8")
        pid_file = base / "pids"
        hung = base / "hung"
        hung.write_text(
            "#!/usr/bin/env bash\n"
            "cat >/dev/null\n"
            f"echo $$ > '{pid_file}'\n"
            "sleep 30 &\n"
            f"echo $! >> '{pid_file}'\n"
            "wait\n",
            encoding="utf-8",
        )
        hung.chmod(0o755)
        env = {
            **os.environ,
            "PYTHONPATH": os.pathsep.join([str(REPO_ROOT / "scripts"), str(REPO_ROOT)]),
            "CCT_ROUTING_BACKEND": "claude-code",
            "CCT_CLAUDE_BIN": str(hung),
            live_harness.WALL_DEADLINE_ENV: f"{_time.time() + 30:.3f}",
        }
        proc = subprocess.Popen(
            [sys.executable, "-m", "benchmark_runner.routing_eval.live_harness"],
            cwd=base, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        for _ in range(100):
            if pid_file.is_file() and len(pid_file.read_text().split()) >= 2:
                break
            _time.sleep(0.05)
        pids = [int(x) for x in pid_file.read_text().split()]
        self.assertEqual(len(pids), 2)
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=10)
        _time.sleep(0.2)
        alive = []
        for pid in pids:
            try:
                os.kill(pid, 0)
                alive.append(pid)
            except ProcessLookupError:
                pass
            except PermissionError:
                alive.append(pid)
        self.assertEqual(alive, [], f"backend/child still alive after SIGTERM: {alive}")


class TestRefreshRunnerHelpers(unittest.TestCase):
    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="refresh-runner."))
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        patcher = mock.patch.dict(
            os.environ, {"CCT_HOME": str(self.base / "home")}, clear=False
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_derive_evaluation_params(self) -> None:
        registry = self.base / "routing.toml"
        registry.write_text(_REGISTRY, encoding="utf-8")
        os.environ.setdefault("HYBRID_KEY", "x")
        os.environ.setdefault("HYBRID_URL", "https://example.invalid")
        params = derive_evaluation_params(registry)
        self.assertEqual(params["preferred_profile"], "preferred")
        self.assertEqual(params["tier2_profiles"], frozenset({"t2loc"}))
        self.assertEqual(params["reconciler_id"], "preferred")
        self.assertEqual(params["profiles"]["preferred"]["model"], "sonnet")
        self.assertEqual(params["profiles"]["t2loc"]["capability_tier"], "tier2")

    def test_task_set_revision_is_deterministic_and_revision_aware(self) -> None:
        from benchmarks.adapters.aider_polyglot.adapter import AiderPolyglotAdapter

        adapter = AiderPolyglotAdapter()
        tasks = ["go/bowling", "python/bowling"]
        rev_a = derive_task_set_revision("aider-polyglot", tasks, adapter)
        rev_b = derive_task_set_revision("aider-polyglot", list(reversed(tasks)), adapter)
        self.assertEqual(rev_a, rev_b)
        self.assertTrue(rev_a.startswith("sha256:"))
        rev_c = derive_task_set_revision("aider-polyglot", ["go/bowling"], adapter)
        self.assertNotEqual(rev_a, rev_c)
        revision_file = (
            REPO_ROOT / "benchmarks" / "adapters" / "aider_polyglot" / "REVISION"
        )
        pinned = revision_file.read_text(encoding="utf-8").strip()
        import hashlib

        doc = {"benchmark": "aider-polyglot", "revision": pinned,
               "tasks": sorted(tasks)}
        expected = "sha256:" + hashlib.sha256(
            json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        self.assertEqual(rev_a, expected)

        class PlainAdapter:
            benchmark_id = "plain"

        plain = derive_task_set_revision("plain", ["t1"], PlainAdapter())
        self.assertTrue(plain.startswith("sha256:"))

    def test_harness_identity_prefers_stamp_then_checkout(self) -> None:
        repo = self.base / "repo"
        repo.mkdir()
        (repo / "package.json").write_text('{"version": "9.9.9"}', encoding="utf-8")
        self.assertEqual(_git("git", "init", "-q", str(repo)).returncode, 0)
        _git("git", "-C", str(repo), "config", "user.email", "t@t")
        _git("git", "-C", str(repo), "config", "user.name", "t")
        _git("git", "-C", str(repo), "add", "-A")
        _git("git", "-C", str(repo), "commit", "-qm", "init")
        head = _git("git", "-C", str(repo), "rev-parse", "HEAD").stdout.strip()
        ident = harness_identity(repo)
        self.assertEqual(ident["harness_version"], "9.9.9")
        self.assertEqual(ident["harness_sha"], head)
        # installed stamp wins
        home = self.base / "home"
        home.mkdir(parents=True, exist_ok=True)
        (home / "harness.json").write_text(json.dumps({
            "cct_version": "2.2.0", "cct_sha": "a" * 40,
        }), encoding="utf-8")
        ident2 = harness_identity(repo)
        self.assertEqual(ident2, {"harness_version": "2.2.0", "harness_sha": "a" * 40})
        self.assertNotEqual(
            toolchain_digest_of(ident), toolchain_digest_of(ident2)
        )
        self.assertEqual(
            toolchain_digest_of(ident2, python_version="3.11.0"),
            toolchain_digest_of(ident2, python_version="3.11.0"),
        )
        self.assertNotEqual(
            toolchain_digest_of(ident2, python_version="3.11.0"),
            toolchain_digest_of(ident2, python_version="3.12.0"),
        )

    def test_prepare_baseline_worktree(self) -> None:
        wt = prepare_baseline_worktree(self.base / "baseline")
        self.assertTrue((wt / "README.md").is_file())
        proc = _git("git", "-C", str(wt), "status", "--porcelain")
        self.assertEqual(proc.stdout.strip(), "")
        log = _git("git", "-C", str(wt), "log", "--oneline")
        self.assertEqual(len(log.stdout.strip().splitlines()), 1)

    def test_live_harness_command(self) -> None:
        cmd = live_harness_command(REPO_ROOT)
        self.assertIn("benchmark_runner.routing_eval.live_harness", cmd)
        self.assertNotIn("--stdin", cmd)
        self.assertIn(str(REPO_ROOT / "scripts"), cmd)
        cmd_stdin = live_harness_command(REPO_ROOT, stdin=True)
        self.assertTrue(cmd_stdin.endswith("--stdin"))


class _BudgetStop(Exception):
    pass


class _FakeBudget:
    def __init__(self, stop_on_record=True, stop_on_cell=False):
        self.checks = 0
        self.records = []
        self.cells = []
        self.stop_on_record = stop_on_record
        self.stop_on_cell = stop_on_cell

    def check(self):
        self.checks += 1

    def record_routing_run(self, record):
        self.records.append(record)
        if self.stop_on_record:
            raise _BudgetStop("cost cap")

    def record_cell(self, cell):
        self.cells.append(cell)
        if self.stop_on_cell:
            raise _BudgetStop("cost cap")

    def child_wall_seconds(self):
        return 5

    def remaining_wall_sec(self):
        return 30.0


class TestPublishBudgetHooks(unittest.TestCase):
    def test_budgeted_runner_wraps_and_charges(self) -> None:
        from benchmark_runner.routing_eval.evidence_set import _BudgetedRunner

        class Inner:
            preset_digest = "pdg"
            benchmark_id = "bench"
            registry_path = Path("/r")
            ledger_root = Path("/l")

            def for_trial(self, trial):
                return Inner()

            def run_task(self, *a, **kw):
                return [{"task_id": "t", "cost": {"value": 1.0, "provenance": "measured"}}]

            def delegate_task(self, *a, **kw):
                return {"task_id": "t", "cost": {"value": 0.5, "provenance": "measured"}}

            def reconcile_task(self, *a, **kw):
                return {"task_id": "t", "reconciled": True}

            def tick_probe(self, *a, **kw):
                return "ok"

        budget = _FakeBudget(stop_on_record=False)
        wrapped = _BudgetedRunner(Inner(), budget)
        self.assertEqual(wrapped.preset_digest, "pdg")
        self.assertEqual(wrapped.benchmark_id, "bench")
        trial = wrapped.for_trial(0)
        self.assertIsInstance(trial, _BudgetedRunner)
        recs = trial.run_task("t", 0, 1, [])
        self.assertEqual(len(recs), 1)
        trial.delegate_task("t", 0, 1, None)
        trial.reconcile_task("t", 0, 1, None)
        trial.tick_probe()
        self.assertEqual(len(budget.records), 3)
        self.assertEqual(budget.records[0]["task_id"], "t")
        self.assertGreaterEqual(budget.checks, 4)

    def test_publish_evidence_set_stops_at_budget_and_checks_runner(self) -> None:
        from benchmark_runner.tests.test_routing_eval_evidence_set import (
            _EvidenceFixture,
        )

        class Case(_EvidenceFixture):
            def runTest(self):
                pass

        case = Case()
        case.setUp()
        self.addCleanup(case.doCleanups)
        output_root = case.base / "evidence"
        budget = _FakeBudget(stop_on_record=True)
        from benchmark_runner.routing_eval.evidence_set import publish_evidence_set

        with self.assertRaises(_BudgetStop):
            publish_evidence_set(
                case.config, case.registry, output_root,
                repo_root=REPO_ROOT,
                baseline_worktree=case.wt,
                benchmark_id=case.bench_id,
                preferred_profile="preferred",
                tier2_profiles=frozenset({"t2loc"}),
                task_set_revision="rev-budget",
                toolchain_digest="sha256:tc",
                workdir=case.base / "work",
                reconciler_id="preferred",
                ordinary_harness_cmd=case.arc_cmd,
                delegate_harness_cmd=case.arc_cmd,
                reconcile_harness_cmd=case.arc_cmd,
                sweep_harness_cmd=case.sweep_cmd,
                sweep_delegate_harness_cmd=case.sweep_cmd,
                sweep_reconcile_harness_cmd=case.sweep_recon_cmd,
                budget=budget,
            )
        # the router-arm record was seen by the budget before the stop,
        # and nothing was published into the output root
        self.assertGreaterEqual(len(budget.records), 1)
        self.assertGreaterEqual(budget.checks, 1)
        self.assertFalse(any(output_root.glob("*")) if output_root.exists() else False)

    def test_live_harness_replays_failures_and_passes_through_success(self) -> None:
        from benchmark_runner.routing_eval.scenario_config import InjectedEvent
        from benchmark_runner.routing_eval.supervisor_runner import LiveHarness

        base = Path(tempfile.mkdtemp(prefix="live-harness-replay."))
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        runner = SupervisorRunner(
            repo_root=REPO_ROOT,
            registry_path=Path("/r"),
            worktree=Path("/w"),
            state_path=Path("/s"),
            ledger_root=base / "ledger",
            preset_digest="p",
            task_set_revision="r",
            toolchain_digest="t",
        )
        live = LiveHarness("python3 -m fake.live")
        quota = InjectedEvent(1, "quota_exhausted", "2000-01-01T00:00:00Z", None)
        success = InjectedEvent(1, "success", None, None)
        cmd = runner._ordinary_harness("feat", [quota, success], live)
        self.assertIsInstance(cmd, str)
        self.assertNotEqual(cmd, live.cmd)
        script = Path(cmd.split("bash ", 1)[1].strip("'\""))
        body = script.read_text(encoding="utf-8")
        self.assertIn("fake.live", body)
        self.assertIn("exec bash -c", body)
        replay_dir = base / "ledger" / "replays" / "feat"
        # only the declared failure is replayed; success is the real child
        self.assertEqual((replay_dir / "stream-count").read_text(encoding="utf-8").strip(), "1")
        # no failures => the live command passes straight through
        self.assertEqual(
            runner._ordinary_harness("f1", [success], live), live.cmd
        )
        self.assertEqual(runner._ordinary_harness("f2", [], live), live.cmd)

    def test_bounded_run_kills_a_hung_child_at_the_wall_deadline(self) -> None:
        from benchmark_runner.routing_eval.supervisor_runner import RunnerError

        class Budget:
            def remaining_wall_sec(self):
                return 1.0

            def child_wall_seconds(self):
                return 1

            def check(self):
                pass

        runner = SupervisorRunner(
            repo_root=REPO_ROOT,
            registry_path=Path("/r"),
            worktree=Path("/w"),
            state_path=Path("/s"),
            ledger_root=Path("/l"),
            preset_digest="p",
            task_set_revision="r",
            toolchain_digest="t",
            budget=Budget(),
        )
        import time as _time

        started = _time.monotonic()
        with self.assertRaisesRegex(RunnerError, "wall budget"):
            runner._bounded_run(["bash", "-c", "sleep 30"])
        self.assertLess(_time.monotonic() - started, 6.0)

    def test_bounded_run_kills_child_group_on_interrupt(self) -> None:
        base = Path(tempfile.mkdtemp(prefix="interrupt-bounded."))
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        pidfile = base / "child.pid"

        class Budget:
            def remaining_wall_sec(self):
                return 30.0

            def child_wall_seconds(self):
                return 5

            def check(self):
                pass

        runner = SupervisorRunner(
            repo_root=REPO_ROOT,
            registry_path=Path("/r"),
            worktree=Path("/w"),
            state_path=Path("/s"),
            ledger_root=Path("/l"),
            preset_digest="p",
            task_set_revision="r",
            toolchain_digest="t",
            budget=Budget(),
        )
        real_communicate = subprocess.Popen.communicate
        calls = {"n": 0}

        def interrupt_first(proc, *args, **kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                deadline = _time.time() + 5.0
                while not pidfile.exists() and _time.time() < deadline:
                    _time.sleep(0.02)
                raise KeyboardInterrupt()
            return real_communicate(proc, *args, **kwargs)

        with mock.patch.object(
            subprocess.Popen, "communicate", interrupt_first
        ):
            with self.assertRaises(KeyboardInterrupt):
                runner._bounded_run(
                    ["bash", "-c", f"echo $$ > {pidfile}; sleep 30"]
                )
        pid = int(pidfile.read_text(encoding="utf-8").strip())
        alive = True
        for _ in range(100):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                alive = False
                break
            _time.sleep(0.05)
        self.assertFalse(alive, f"child {pid} survived the interrupt")

    def test_failed_invocation_charges_measured_transcript_cost(self) -> None:
        from session_analytics.refresh import Caps, JobBudget

        base = Path(tempfile.mkdtemp(prefix="charge-failed."))
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        budget = JobBudget.start(Caps(cost_usd=5.0, wall_clock_sec=60.0))
        runner = SupervisorRunner(
            repo_root=REPO_ROOT,
            registry_path=Path("/r"),
            worktree=base / "wt",
            state_path=Path("/s"),
            ledger_root=base / "ledger",
            preset_digest="p",
            task_set_revision="r",
            toolchain_digest="t",
            budget=budget,
        )
        rt = base / "wt" / ".cct" / "auto-build" / "feat" / "routing"
        rt.mkdir(parents=True)
        (rt / "transcript-1.log").write_text(
            '{"type":"result","total_cost_usd":0.25}\n', encoding="utf-8"
        )
        runner._charge_new_transcripts(
            "feat", base / "wt", set(), strict=True
        )
        self.assertAlmostEqual(budget.spent_usd, 0.25)
        self.assertEqual(budget.spend_provenance, "measured")
        # strict with no new transcript => spend_unaccountable (never zero)
        with self.assertRaises(BudgetExceeded):
            runner._charge_new_transcripts(
                "other", base / "wt", set(), strict=True
            )
        # non-strict (wall kill) leaves the wall reason when cost is absent
        runner._charge_new_transcripts(
            "other", base / "wt", set(), strict=False
        )
        self.assertAlmostEqual(budget.spent_usd, 0.25)

    def test_nonzero_supervisor_exit_charges_new_transcript_spend(self) -> None:
        import subprocess as _sp
        from session_analytics.refresh import Caps, JobBudget

        base = Path(tempfile.mkdtemp(prefix="charge-nonzero."))
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        wt = base / "wt"
        wt.mkdir()
        budget = JobBudget.start(Caps(cost_usd=5.0, wall_clock_sec=60.0))
        runner = SupervisorRunner(
            repo_root=REPO_ROOT,
            registry_path=Path("/r"),
            worktree=wt,
            state_path=base / "state.json",
            ledger_root=base / "ledger",
            preset_digest="p",
            task_set_revision="r",
            toolchain_digest="t",
            budget=budget,
        )

        def fake_bounded(self, argv, *, env=None, cwd=None):
            rt = wt / ".cct" / "auto-build" / "hybrid-t-trial0" / "routing"
            rt.mkdir(parents=True, exist_ok=True)
            (rt / "transcript-1.log").write_text(
                '{"type":"result","total_cost_usd":0.4}\n', encoding="utf-8"
            )
            return _sp.CompletedProcess(argv, 1, "", "supervisor failed")

        with mock.patch.object(SupervisorRunner, "_bounded_run", fake_bounded):
            with self.assertRaisesRegex(RunnerError, "supervisor exited 1"):
                runner.run_task("t", 0, 1, [])
        self.assertAlmostEqual(budget.spent_usd, 0.4)
        self.assertEqual(budget.spend_provenance, "measured")

    def test_replay_attempts_bounded_by_stream_count_keeps_real_spend(self) -> None:
        from session_analytics.refresh import Caps, JobBudget

        base = Path(tempfile.mkdtemp(prefix="replay-cost."))
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        wt = base / "wt"
        ledger = base / "ledger"
        budget = JobBudget.start(Caps(cost_usd=5.0, wall_clock_sec=60.0))
        runner = SupervisorRunner(
            repo_root=REPO_ROOT,
            registry_path=Path("/r"),
            worktree=wt,
            state_path=base / "state.json",
            ledger_root=ledger,
            preset_digest="p",
            task_set_revision="r",
            toolchain_digest="t",
            budget=budget,
        )
        rt = wt / ".cct" / "auto-build" / "feat" / "routing"
        rt.mkdir(parents=True)
        # attempt 1 is the replayed quota failure (no cost); attempt 2 is
        # the real backend attempt (0.07)
        (rt / "transcript-1.log").write_text(
            "You have hit your 5-hour limit. Your limit will reset at 2000-01-01T00:00:00Z.\n",
            encoding="utf-8",
        )
        (rt / "transcript-2.log").write_text(
            '{"type":"result","total_cost_usd":0.07}\n', encoding="utf-8"
        )
        replay = ledger / "replays" / "feat"
        replay.mkdir(parents=True)
        (replay / "stream-count").write_text("1\n", encoding="utf-8")
        # the replay script claims an index for EVERY invocation, including
        # the real attempt past the stream (claim-0 and claim-1)
        (replay / "claim-0").write_text("", encoding="utf-8")
        (replay / "claim-1").write_text("", encoding="utf-8")
        self.assertEqual(runner._replay_attempts("feat"), 1)
        cost, _ = runner._measured_cost_from(
            "feat", wt, set(), replay_attempts=runner._replay_attempts("feat")
        )
        self.assertEqual(cost["provenance"], "measured")
        self.assertAlmostEqual(cost["value"], 0.07)
        runner._charge_new_transcripts("feat", wt, set(), strict=True)
        self.assertAlmostEqual(budget.spent_usd, 0.07)

    def test_nonzero_exit_after_wall_deadline_keeps_wall_reason(self) -> None:
        import subprocess as _sp

        base = Path(tempfile.mkdtemp(prefix="charge-wall."))
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        wt = base / "wt"
        wt.mkdir()

        class Budget:
            def __init__(self):
                self.remaining = 30.0
                self.charged = []

            def check(self):
                pass

            def remaining_wall_sec(self):
                return self.remaining

            def child_wall_seconds(self):
                return 5

            def charge(self, value, provenance):
                self.charged.append((value, provenance))
                if provenance not in ("measured", "estimated") or value is None:
                    raise BudgetExceeded("spend_unaccountable")

        budget = Budget()
        runner = SupervisorRunner(
            repo_root=REPO_ROOT,
            registry_path=Path("/r"),
            worktree=wt,
            state_path=base / "state.json",
            ledger_root=base / "ledger",
            preset_digest="p",
            task_set_revision="r",
            toolchain_digest="t",
            budget=budget,
        )

        def fake_bounded(self, argv, *, env=None, cwd=None):
            budget.remaining = 0.0  # the wall deadline passed during the call
            return _sp.CompletedProcess(argv, 1, "", "supervisor failed")

        with mock.patch.object(SupervisorRunner, "_bounded_run", fake_bounded):
            with self.assertRaisesRegex(RunnerError, "supervisor exited 1"):
                runner.run_task("t", 0, 1, [])
        # spend_unaccountable did not replace the wall-clock reason
        self.assertEqual(budget.charged, [])

    def test_supervisor_runner_budget_bounds_wall_and_checks(self) -> None:
        budget = _FakeBudget(stop_on_record=False)
        runner = SupervisorRunner(
            repo_root=REPO_ROOT,
            registry_path=Path("/r"),
            worktree=Path("/w"),
            state_path=Path("/s"),
            ledger_root=Path("/l"),
            preset_digest="p",
            task_set_revision="r",
            toolchain_digest="t",
            budget=budget,
            sleep_cmd="sleep",
        )
        args = runner._budget_wall_args(runner.supervisor_args)
        i = args.index("--max-wall-sec")
        self.assertEqual(args[i + 1], "5")
        runner._check_budget()
        self.assertGreaterEqual(budget.checks, 1)
        # dataclasses.replace preserves the budget and sleep fields
        self.assertEqual(runner.sleep_cmd, "sleep")
        from dataclasses import replace

        cloned = replace(runner, worktree=Path("/w2"))
        self.assertIs(cloned.budget, budget)
        self.assertEqual(cloned.sleep_cmd, "sleep")


class TestRunBenchmarkAttemptGuard(unittest.TestCase):
    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="attempt-guard."))
        self.addCleanup(shutil.rmtree, self.base, ignore_errors=True)
        _register.register_all()

    def test_guard_is_called_around_each_attempt(self) -> None:
        from benchmark_runner.run import run_benchmark

        calls = []

        class Guard:
            def run_started(self, run_dir):
                calls.append(("run_started", Path(run_dir).name))

            def before_attempt(self):
                calls.append(("before",))

            def remaining_wall_seconds(self):
                calls.append(("remaining",))
                return 50.0

            def after_attempt(self, attempt_dir):
                calls.append(("after", Path(attempt_dir).name))

        run_dir = run_benchmark(
            "stub", "stub", "test-model", runs=1, runs_root=self.base,
            task_filter=["hello-world"], attempt_guard=Guard(),
        )
        self.assertTrue(run_dir.is_dir())
        names = [c[0] for c in calls]
        self.assertEqual(names[0], "run_started")
        self.assertEqual(names.count("before"), 1)
        self.assertEqual(names.count("after"), 1)
        self.assertLess(names.index("before"), names.index("after"))

    def test_guard_before_attempt_stops_the_run_and_after_sees_written_records(self) -> None:
        from benchmark_runner.run import run_benchmark

        class Stop(Exception):
            pass

        class StopBefore:
            def run_started(self, run_dir):
                self.run_dir = run_dir

            def before_attempt(self):
                raise Stop("cap before")

        guard = StopBefore()
        with self.assertRaises(Stop):
            run_benchmark("stub", "stub", "m", runs=1, runs_root=self.base,
                          task_filter=["hello-world"], attempt_guard=guard)
        self.assertTrue(Path(guard.run_dir).is_dir())
        self.assertEqual(list(Path(guard.run_dir).rglob("run-record.json")), [])

        class StopAfter:
            def after_attempt(self, attempt_dir):
                self.attempt = Path(attempt_dir)
                raise Stop("cap after")

        guard2 = StopAfter()
        with self.assertRaises(Stop):
            run_benchmark("stub", "stub", "m", runs=1, runs_root=self.base,
                          task_filter=["hello-world"], attempt_guard=guard2)
        self.assertTrue((guard2.attempt / "run-record.json").is_file())
        self.assertTrue((guard2.attempt / "stats.json").is_file())

    def test_remaining_wall_bounds_the_attempt_timeout(self) -> None:
        import benchmark_runner.run as run_module

        captured = []

        def fake_execute(**kwargs):
            captured.append(kwargs.get("attempt_timeout_seconds"))
            return SimpleNamespace(tests_passed=True, failed_commands=0)

        class Guard:
            def __init__(self, remaining):
                self.remaining = remaining

            def before_attempt(self):
                pass

            def remaining_wall_seconds(self):
                return self.remaining

        with mock.patch.object(run_module, "_execute_attempt", fake_execute):
            run_module.run_benchmark(
                "stub", "stub", "m", runs=1, runs_root=self.base,
                task_filter=["hello-world"], attempt_timeout_seconds=30,
                attempt_guard=Guard(7.9),
            )
            run_module.run_benchmark(
                "stub", "stub", "m", runs=1, runs_root=self.base,
                task_filter=["hello-world"], attempt_timeout_seconds=3,
                attempt_guard=Guard(7.9),
            )
            run_module.run_benchmark(
                "stub", "stub", "m", runs=1, runs_root=self.base,
                task_filter=["hello-world"], attempt_timeout_seconds=None,
                attempt_guard=Guard(7.9),
            )
        self.assertEqual(captured, [7, 3, 7])


class TestPublishCalibrationIntegration(unittest.TestCase):
    """The real publish -> calibration path: a valid evidence set with
    provenance and a fresh evaluation report bound to the corpus (the
    stale banner clears). No provider calls: the routing-eval fixture's
    mock harness commands stand in for the backends. History (a second
    set joins the corpus and stales the old report) and idempotent
    republication are covered by the evidence-set and calibration
    suites."""

    def test_publish_valid_set_with_provenance_and_calibration_not_stale(self) -> None:
        from benchmark_runner.routing_eval.evidence_set import publish_evidence_set
        from benchmark_runner.routing_eval.refresh_runner import (
            harness_identity,
            toolchain_digest_of,
        )
        from benchmark_runner.tests.test_routing_eval_evidence_set import _EvidenceFixture
        from session_analytics.routing_calibration import (
            calibration_payload,
            corpus_id,
            evaluation_payload,
            run_evaluation,
        )
        from session_analytics.routing_evidence import (
            LoadedEvidenceSet,
            load_evidence_sets,
        )

        class Case(_EvidenceFixture):
            def runTest(self):
                pass

        case = Case()
        case.setUp()
        self.addCleanup(case.doCleanups)
        output_root = case.base / "evidence-root"
        output_root.mkdir()
        calibration_root = case.base / "calibration-root"
        defaults = json.loads(
            (REPO_ROOT / "scripts/session_analytics/config_data/defaults.json")
            .read_text(encoding="utf-8")
        )
        calib = dict(defaults["routing_calibration"])
        calib["root"] = str(calibration_root)
        analytics = SimpleNamespace(
            routing_evidence_roots=(str(output_root),),
            routing_calibration=calib,
            benchmark_runs_root="",
            dsn="",
            pricing=SimpleNamespace(models={}),
        )
        registry_before = case.registry.read_bytes()

        with mock.patch.dict(os.environ, {"CCT_HOME": str(case.base / "cct-home")},
                             clear=False):
            digest = toolchain_digest_of(harness_identity(REPO_ROOT))
            published = publish_evidence_set(
                case.config, case.registry, output_root,
                repo_root=REPO_ROOT,
                baseline_worktree=case.wt,
                benchmark_id=case.bench_id,
                preferred_profile="preferred",
                tier2_profiles=frozenset({"t2loc"}),
                task_set_revision="rev-1",
                toolchain_digest=digest,
                workdir=case.base / "work",
                reconciler_id="preferred",
                ordinary_harness_cmd=case.arc_cmd,
                delegate_harness_cmd=case.arc_cmd,
                reconcile_harness_cmd=case.arc_cmd,
                sweep_harness_cmd=case.sweep_cmd,
                sweep_delegate_harness_cmd=case.sweep_cmd,
                sweep_reconcile_harness_cmd=case.sweep_recon_cmd,
            )
            self.assertFalse(published.existed)
            entries = load_evidence_sets([output_root])
            valid = [e for e in entries if isinstance(e, LoadedEvidenceSet)]
            self.assertEqual(len(valid), 1)
            manifest = valid[0].manifest
            self.assertEqual(manifest["fingerprint"]["toolchain_digest"], digest)
            self.assertEqual(manifest["fingerprint"]["task_set_revision"], "rev-1")
            identities = {
                e["profile_id"]: e
                for e in manifest["fingerprint"]["execution_identity"]
            }
            self.assertEqual(identities["preferred"]["provider"],
                             "anthropic-subscription")
            self.assertEqual(identities["preferred"]["requested_model"], "sonnet")
            # the fixture's mock transcripts verify one model (fallback's
            # "deepseek"); the others stay honestly null
            self.assertIsNone(identities["preferred"]["effective_model"])
            self.assertEqual(identities["fallback"]["effective_model"], "deepseek")
            self.assertEqual(identities["t2loc"]["requested_model"], "qwen-coder")
            self.assertIsNone(identities["t2loc"]["effective_model"])

            summary = run_evaluation(analytics)
            self.assertTrue(summary["written"])
            current = evaluation_payload(entries, analytics)
            self.assertFalse(current["staleness"]["stale"])
            self.assertEqual(current["report"]["corpus_id"], corpus_id(entries))
            self.assertFalse(
                calibration_payload(entries, analytics)["evaluation"]["stale"]
            )

        # read-only toward live routing: the registry is byte-identical,
        # and no routing state or stray file appeared in the CCT home
        self.assertEqual(case.registry.read_bytes(), registry_before)
        home = case.base / "cct-home"
        self.assertFalse(home.exists())


class TestLiveHarnessEndToEnd(unittest.TestCase):
    """Comment-1 regression: the shipped hybrid-routing preset's exact
    task order and event_stream, with a real (fake) backend binary,
    publishes a valid evidence set through the live harness — including
    the delegate/reconcile legs. Every record's measured spend is the
    real attempt's cost (never 0.0, never backend stderr's 99.0)."""

    def test_shipped_hybrid_preset_shape_publishes_with_live_harness(self) -> None:
        import importlib

        from benchmark_runner.routing_eval.refresh_runner import (
            live_harness_command,
            prepare_baseline_worktree,
            publish_routing_set,
        )
        from benchmark_runner.routing_eval.scenario_config import (
            validate_scenario_config,
        )
        from benchmark_runner.tests.test_routing_eval_evidence_set import (
            _EvidenceFixture,
        )
        from session_analytics.refresh import Caps, JobBudget
        from session_analytics.routing_evidence import (
            LoadedEvidenceSet,
            load_evidence_sets,
        )

        shipped_path = REPO_ROOT / "benchmarks" / "presets" / "hybrid-routing.json"
        shipped_raw = json.loads(shipped_path.read_text(encoding="utf-8"))
        adapter_id = "cct-shipped-shape-fixture"
        plugin_dir = Path(tempfile.mkdtemp(prefix="shipped-shape-adapter."))
        self.addCleanup(shutil.rmtree, plugin_dir, ignore_errors=True)
        (plugin_dir / "cct_shipped_shape_adapter.py").write_text(
            "from pathlib import Path\n"
            "from benchmark_runner import registry\n"
            "from benchmark_runner.contracts import (\n"
            "    ISOLATION_WORKTREE, IsolationConfig, TaskSpec, VerifyResult,\n"
            ")\n"
            f"BENCH_ID = {adapter_id!r}\n"
            f"TASKS = {list(shipped_raw['task'])!r}\n"
            "class ShippedShapeAdapter:\n"
            "    benchmark_id = BENCH_ID\n"
            "    isolation_default = ISOLATION_WORKTREE\n"
            "    def list_tasks(self):\n"
            "        return [TaskSpec(task_id=t, language='text',\n"
            "                         metadata={'solution_files': ['solution.txt']})\n"
            "                for t in TASKS]\n"
            "    def isolation_for(self, task):\n"
            "        return IsolationConfig(tier=ISOLATION_WORKTREE)\n"
            "    def prepare_task(self, task, worktree):\n"
            "        Path(worktree).mkdir(parents=True, exist_ok=True)\n"
            "        (Path(worktree) / 'solution.txt').write_text(\n"
            "            f'# task {task.task_id}\\nstatus: UNSOLVED\\nnotes: none\\n',\n"
            "            encoding='utf-8')\n"
            "    def prompt_for(self, task, attempt, prior):\n"
            "        return f'Task {task.task_id}: replace UNSOLVED with SOLVED in solution.txt'\n"
            "    def verify(self, task, worktree):\n"
            "        solution = Path(worktree) / 'solution.txt'\n"
            "        text = solution.read_text(encoding='utf-8') if solution.exists() else ''\n"
            "        solved = 'status: SOLVED' in text and 'UNSOLVED' not in text\n"
            "        return VerifyResult(tests_passed=solved,\n"
            "            tests_output='verify ' + str(task.task_id) + ': ' + ('SOLVED' if solved else 'UNSOLVED'))\n"
            "    def golden_patch(self, task):\n"
            "        raise NotImplementedError\n"
            "    def max_attempts(self):\n"
            "        return 1\n"
            "if BENCH_ID not in registry.list_adapter_ids():\n"
            "    registry.register_adapter(BENCH_ID, ShippedShapeAdapter)\n",
            encoding="utf-8",
        )
        if str(plugin_dir) not in sys.path:
            sys.path.insert(0, str(plugin_dir))
        importlib.import_module("cct_shipped_shape_adapter")
        self.addCleanup(os.environ.pop, "CCT_EXTRA_ADAPTER_MODULE", None)
        self.addCleanup(os.environ.pop, "CCT_EXTRA_ADAPTER_PATH", None)

        class Case(_EvidenceFixture):
            def runTest(self):
                pass

        case = Case()
        case.setUp()
        self.addCleanup(case.doCleanups)
        # AFTER the fixture's setUp: it registers its own out-of-tree
        # adapter through the same environment seam, and the verify
        # bridge subprocess resolves the shipped-shape adapter by these.
        os.environ["CCT_EXTRA_ADAPTER_MODULE"] = "cct_shipped_shape_adapter"
        os.environ["CCT_EXTRA_ADAPTER_PATH"] = str(plugin_dir)
        output_root = case.base / "evidence-live"
        raw = dict(shipped_raw)
        raw["benchmark"] = adapter_id
        raw["arms"] = [
            ({**a, "registry": str(case.registry)}
             if a.get("kind") == "cct_router" else a)
            for a in shipped_raw["arms"]
        ]
        raw["trials"] = 1
        raw["trial_seeds"] = [1701]
        scenario = validate_scenario_config(
            raw, source=str(shipped_path), source_dir=shipped_path.parent
        )
        fake = case.base / "fake-backend"
        fake.write_text(
            "#!/usr/bin/env bash\n"
            "set -euo pipefail\n"
            'prompt="$(cat)"\n'
            'if [ -f solution.txt ]; then\n'
            '  sed \'s/status: UNSOLVED/status: SOLVED/\' solution.txt > solution.txt.tmp\n'
            '  mv solution.txt.tmp solution.txt\n'
            'fi\n'
            'for f in specs/*/tasks.md; do\n'
            '  [ -f "$f" ] || continue\n'
            '  sed \'s/- \\[ \\]/- [x]/\' "$f" > "$f.tmp" && mv "$f.tmp" "$f"\n'
            'done\n'
            'if printf \'%s\' "$prompt" | grep -qi reconcil; then\n'
            '  printf \'RECONCILE_VERDICT: accepted\\n\'\n'
            'fi\n'
            'printf \'{"type":"result","total_cost_usd":99.0}\\n\' >&2\n'
            'printf \'{"type":"result","total_cost_usd":0.01}\\n\'\n',
            encoding="utf-8",
        )
        fake.chmod(0o755)
        live = live_harness_command(REPO_ROOT, stdin=False)
        baseline = prepare_baseline_worktree(case.base / "baseline")
        budget = JobBudget.start(Caps(cost_usd=50.0, wall_clock_sec=600.0))
        with mock.patch.dict(os.environ, {"CCT_CLAUDE_BIN": str(fake)},
                             clear=False):
            published = publish_routing_set(
                scenario=scenario,
                registry_path=case.registry,
                output_root=output_root,
                repo_root=REPO_ROOT,
                benchmark_id=adapter_id,
                preferred_profile="preferred",
                tier2_profiles=frozenset({"t2loc"}),
                reconciler_id="preferred",
                task_set_revision="rev-live-e2e",
                toolchain_digest="sha256:tc",
                workdir=case.base / "work-live",
                baseline_worktree=baseline,
                ordinary_harness_cmd=live,
                sweep_harness_cmd=live,
                budget=budget,
                sleep_cmd="sleep",
            )
        valid = [
            e for e in load_evidence_sets([output_root])
            if isinstance(e, LoadedEvidenceSet)
        ]
        self.assertEqual(len(valid), 1)
        self.assertEqual(valid[0].set_id, published.set_id)
        self.assertEqual(budget.spend_provenance, "measured")
        self.assertGreater(budget.spent_usd, 0.0)
        records = list(valid[0].records)
        # the quota task's record prices the real fallback attempt (0.01),
        # not the synthetic replay (no cost) and not backend stderr's 99.0
        quota_records = [
            r for r in records
            if any(e.get("outcome") == "quota_exhausted"
                   for e in r.get("injected_events") or [])
        ]
        self.assertTrue(quota_records, "no record saw the injected quota event")
        for record in records:
            self.assertEqual(record["cost"]["provenance"], "measured",
                             record["task_id"])
            self.assertAlmostEqual(record["cost"]["value"], 0.01,
                                   msg=record["task_id"])
        # delegate and reconcile legs ran the live harness too (stderr
        # dropped): their records are among the 0.01-measured records above


if __name__ == "__main__":
    unittest.main()
