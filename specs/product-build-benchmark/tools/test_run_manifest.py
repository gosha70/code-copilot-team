import argparse, importlib.util, json, os, pathlib, tempfile, unittest
from unittest import mock

SPEC = importlib.util.spec_from_file_location("run_manifest", pathlib.Path(__file__).with_name("run_manifest.py"))
run_manifest = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(run_manifest)


class RunManifest(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.config = self.tmp / "claude"; (self.config / "agents").mkdir(parents=True)
        (self.config / "settings.json").write_text('{"permissions": {"allow": ["Bash"]}}')
        (self.config / "agents" / "build.md").write_text("---\nmodel: sonnet\neffort: medium\n---\nbuild\n")
        self.project = self.tmp / "product"; self.project.mkdir()

    def record(self, arm="cct-robust", **env):
        args = argparse.Namespace(arm=arm, builder_model="claude-sonnet-5", builder_effort="medium", reviewer_model="r",
                                  stand_in_model="s", cct_commit="c", project=str(self.project), automation="", claude="true")
        clean = {k: v for k, v in os.environ.items() if k not in run_manifest.MODEL_VARIABLES}
        with mock.patch.dict(os.environ, dict(clean, CLAUDE_CONFIG_DIR=str(self.config), CCT_HOME=str(self.tmp / "cct"), **env), clear=True):
            return run_manifest.make(args)

    def test_every_frozen_file_and_tool_is_hashed_the_plan_too(self):
        files = run_manifest.frozen_files()
        for name in ("plan.md", "request.md", "stand-in.md", "arms.md", "tools/effort_ledger.py", "tools/save-trees.sh", "tools/claude-guard"):
            self.assertIn(name, files)
        self.assertFalse([n for n in files if "test_" in n])

    def test_two_attempts_on_the_same_set_up_match(self):
        self.assertEqual(run_manifest.compare(self.record(), self.record()), [])

    def test_a_default_model_in_the_settings_is_seen(self):
        before = self.record()
        (self.config / "settings.json").write_text('{"permissions": {"allow": ["Bash"]}, "model": "claude-opus-5"}')
        diff = run_manifest.compare(before, self.record())
        self.assertTrue(any(d.endswith("settings.json.model") for d in diff), diff)

    def test_a_model_variable_a_project_setting_and_an_agent_file_are_seen(self):
        before = self.record()
        self.assertIn("model_variables.ANTHROPIC_MODEL", run_manifest.compare(before, self.record(ANTHROPIC_MODEL="x")))
        (self.project / ".claude").mkdir(); (self.project / ".claude" / "settings.local.json").write_text('{"effortLevel": "high"}')
        self.assertTrue(run_manifest.compare(before, self.record()))
        (self.project / ".claude" / "settings.local.json").unlink()
        (self.config / "agents" / "build.md").write_text("---\nmodel: opus\neffort: medium\n---\nbuild\n")
        self.assertIn("agents.build.md.model", run_manifest.compare(before, self.record()))

    def test_different_arms_are_compared_on_what_they_share(self):
        plain, robust = self.record(arm="plain"), self.record()
        (self.config / "agents" / "build.md").unlink()
        self.assertEqual(run_manifest.compare(self.record(arm="plain"), robust), [])
        self.assertIn("model_variables.ANTHROPIC_MODEL", run_manifest.compare(self.record(arm="plain", ANTHROPIC_MODEL="x"), robust))
        changed = json.loads(json.dumps(plain)); changed["declared"]["builder_effort"] = "high"
        self.assertEqual(run_manifest.compare(changed, robust), ["declared.builder_effort"])

    def test_the_models_that_really_answered_are_read_and_compared(self):
        sessions = self.tmp / "sessions" / "p"; sessions.mkdir(parents=True)
        def answer(i, model):
            return json.dumps({"type": "assistant", "message": {"role": "assistant", "id": i, "model": model}})
        (sessions / "a.jsonl").write_text("\n".join([answer("1", "claude-sonnet-5"), answer("1", "claude-sonnet-5"), answer("2", "claude-sonnet-5")]))
        self.assertEqual(run_manifest.observed(self.tmp / "sessions"), {"claude-sonnet-5": 2})
        a = dict(self.record(), observed_models={"claude-sonnet-5": 2})
        self.assertEqual(run_manifest.compare(a, dict(self.record(), observed_models={"claude-sonnet-5": 9})), [])
        self.assertEqual(run_manifest.compare(a, dict(self.record(), observed_models={"claude-opus-5": 2})), ["observed_models"])

    def test_same_as_a_command(self):
        (self.tmp / "a").write_text('{"x": 1, "made_at": "1"}'); (self.tmp / "b").write_text('{"x": 1, "made_at": "2"}'); (self.tmp / "c").write_text('{"x": 2}')
        self.assertEqual(run_manifest.main(["same", str(self.tmp / "a"), str(self.tmp / "b")]), 0)
        self.assertEqual(run_manifest.main(["same", str(self.tmp / "a"), str(self.tmp / "c")]), 1)


if __name__ == "__main__":
    unittest.main()
